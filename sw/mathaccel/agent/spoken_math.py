"""Read the operands of a request: the formula, its limits, points, grid, curve or surface.

The input is text that normalize.py has already cleaned up, and the intent is
already known. Everything here is a fixed rule, so the same sentence always
gives the same operation.

Two things keep this from ever solving anything:

* parse_math only knows the functions the FPU can compute, plus the names of
  variables and constants. SymPy's solvers, integrate, diff and so on aren't in
  its namespace, so "integrate(x, x)" reads as the unknown word "integrate" and
  is rejected.
* Nothing is deleted from the middle of a formula. The request's structure
  comes first: slots (limits, points, grid, curve, surface, bracket), the
  command phrase and, for a root, a variable named in words each become a
  field or leave a separator. What's left is split into runs of math wherever
  an English word sits, exactly one run may be the expression, and only the
  expression and the slot values reach the parser.
"""

# The order is: structure (slots, command, root variable, relation), then
# fields, then math wording turned into symbols inside each field, then parse
# and validate, then the operation in request.py.

from __future__ import annotations

import functools
import re
import warnings
from dataclasses import dataclass, field

import numpy as np
import sympy as sp
from sympy.parsing.sympy_parser import (
    convert_xor,
    implicit_application,
    implicit_multiplication,
    parse_expr,
    standard_transformations,
)

from mathaccel.agent import syntax
from mathaccel.agent.request import Request


class ReadError(ValueError):
    """A request I can't turn into an operation without guessing."""


# ---- the restricted math parser ----------------------------------------------

# Variables: any single letter except e (Euler's number) and a few Greek names.
GREEK = ("theta", "phi", "rho", "psi", "alpha", "beta", "omega", "tau", "sigma", "mu", "nu")
VAR = r"(?:" + "|".join(GREEK) + r"|[a-df-z])"
_FUNCTIONS = {"sin": sp.sin, "cos": sp.cos, "tan": sp.tan, "sec": sp.sec, "csc": sp.csc, "cot": sp.cot,
              "exp": sp.exp, "ln": sp.log, "log": sp.log, "sqrt": sp.sqrt, "atan": sp.atan, "asin": sp.asin,
              "acos": sp.acos, "atan2": sp.atan2, "sinh": sp.sinh, "cosh": sp.cosh, "tanh": sp.tanh, "abs": sp.Abs,
              "min": sp.Min, "max": sp.Max}
FUNCTION_NAMES = frozenset(_FUNCTIONS)
_NAMES = {c: sp.Symbol(c) for c in "abcdfghijklmnopqrstuvwxyz"} | {g: sp.Symbol(g) for g in GREEK}
_NAMES |= {"e": sp.E, "pi": sp.pi}
# Only what the generated parser code itself calls. No builtins, so nothing
# but arithmetic can run.
_GLOBALS = {"Integer": sp.Integer, "Float": sp.Float, "Rational": sp.Rational, "Symbol": sp.Symbol,
            "Function": sp.Function, "Add": sp.Add, "Mul": sp.Mul, "Pow": sp.Pow, "__builtins__": {}}
_TRANSFORMS = standard_transformations + (implicit_multiplication, implicit_application, convert_xor)
# Letters, digits, spaces and arithmetic only. That rules out attribute access,
# brackets for indexing, keywords like lambda, and anything else Python could do.
_ALLOWED = re.compile(r"[a-z0-9\s+\-*/^().,]*")


def parse_math(text: str, evaluate: bool = True):
    """Parse a formula with only the FPU's functions in scope.

    With evaluate=False, nothing is folded: 5/9 stays a division of 5 by 9 and
    2 + 2 stays an addition. The constant path and the no-new-numbers check need
    that form. Unknown words and unknown functions raise ReadError.
    """
    text = text.strip()
    if not text:
        raise ReadError("there's no formula in the request")
    if not _ALLOWED.fullmatch(text) or "__" in text:
        bad = sorted(set(re.sub(r"[a-z0-9\s+\-*/^().,]", "", text)))
        raise ReadError(f"I can't read the character(s) {' '.join(bad)} in {text!r}")
    _check_loose_numbers(text)
    names = dict(_NAMES)
    # SymPy rewrites some functions even with evaluate=False (atan2(1, 2)
    # becomes atan(1/2)), so the unevaluated form calls each with evaluate=False.
    names |= _FUNCTIONS if evaluate else {k: functools.partial(f, evaluate=False) for k, f in _FUNCTIONS.items()}
    try:
        with warnings.catch_warnings():
            warnings.simplefilter("ignore")
            parsed = parse_expr(text, local_dict=names, global_dict=dict(_GLOBALS), transformations=_TRANSFORMS,
                                evaluate=evaluate)
    except Exception as e:  # noqa: BLE001 - any parser failure is a bad request, never a crash
        raise ReadError(f"I can't read {text!r} as a formula ({type(e).__name__})") from e
    parts = parsed if isinstance(parsed, (tuple, sp.Tuple)) else (parsed,)
    for part in parts:
        _check_names(part, text)
    return tuple(parsed) if isinstance(parsed, (tuple, sp.Tuple)) else parsed


# A number with only a space in front of it, after a variable, another number or
# a closing bracket: "x 0", "5 0", "cos(x) 2". SymPy's implicit multiplication
# would read those as x*0, 5*0 and cos(x)*2. A loose number like that is almost
# always a word the rules didn't place ("crosses zero" left a 0 behind), and
# multiplying it in changes the formula without a word, so it's an error.
_NUMBER = r"\d*\.?\d+(?:e[-+]?\d+)?"
_LOOSE_NUMBER = re.compile(rf"(\b[a-z]\w*|{_NUMBER}|\))\s+(?=({_NUMBER}))")


def _check_loose_numbers(text: str) -> None:
    """Refuse a number that only a space separates from what's before it."""
    for m in _LOOSE_NUMBER.finditer(text):
        # "sqrt 2" and "ln 10" are a function and its argument, which is fine.
        if m.group(1) in FUNCTION_NAMES:
            continue
        raise ReadError(f"there's no operator between {m.group(1)} and {m.group(2)} in {text!r}, "
                        "and I won't guess that it means multiply")


def _check_names(expr, text: str) -> None:
    """Reject unknown words, unknown functions and stray vectors inside a formula."""
    if not isinstance(expr, sp.Basic):
        raise ReadError(f"I can't read {text!r} as a formula")
    unknown = sorted(s.name for s in expr.free_symbols if s.name not in _NAMES)
    # A letter with digits stuck to it has three readings, and they give
    # different numbers, so I name them instead of picking one (milestone 6c).
    stuck = next((u for u in unknown if re.fullmatch(r"[a-z]\d+", u)), None)
    if stuck:
        v, n = stuck[0], stuck[1:]
        raise ReadError(f"{stuck!r} could be {v}*{n}, {v}^{n} or a variable named {stuck}; "
                        f"type the one you mean, like {v}^{n}")
    if unknown:
        raise ReadError("I didn't understand " + ", ".join(repr(u) for u in unknown)
                        + " (one-letter variables only; xy and xyz are read as products, other runs aren't)")
    if expr.atoms(sp.Tuple):
        raise ReadError(f"{text!r} has a vector inside a formula")
    undefined = expr.atoms(sp.core.function.AppliedUndef)
    if undefined:
        raise ReadError(f"there's no FPU function called {sorted(str(u.func) for u in undefined)[0]}")


_BARE_CALL = re.compile(r"\b(" + "|".join(sorted(FUNCTION_NAMES, key=len, reverse=True)) + r")\s+(?!\()(\S+)(.*)")


def ambiguous_calls(math_text: str) -> list[str]:
    """Functions written without parentheses whose argument could end in more than one place.

    "sqrt 2" is clear. "sqrt 2 * 3" could be sqrt(2)*3 or sqrt(6), and "sin 2x"
    could be sin(2)*x or sin(2x). SymPy picks one; translate.py asks before
    running, so I can see which.
    """
    found = []
    for m in _BARE_CALL.finditer(math_text):
        token, after = m.group(2), m.group(3).lstrip()
        plain_number = re.fullmatch(r"\d+(?:\.\d*)?(?:e[-+]?\d+)?|pi|e", token)
        if not (plain_number and (not after or after[0] in "+-),")):
            found.append(f"{m.group(1)} {token}{' ' + after if after else ''}".strip())
    return found


# ---- spoken words to math ------------------------------------------------------

# Order matters: longer phrases first, and "square root of" before "root of",
# which the root intent uses.
_SPOKEN = [
    (r"\bsquare root(?: of)?\b", "sqrt "),
    (r"\bnatural log(?:arithm)?(?: of)?\b", "ln "),
    (r"\blog(?:arithm)?(?: of)?\b", "ln "),
    (r"\bln of\b", "ln "),
    (r"\bhyperbolic sine(?: of)?\b", "sinh "),
    (r"\bhyperbolic cosine(?: of)?\b", "cosh "),
    (r"\bhyperbolic tangent(?: of)?\b", "tanh "),
    (r"\b(?:arc ?tangent|inverse tangent|arctan)(?: of)?\b", "atan "),
    (r"\b(?:arc ?sine|inverse sine|arcsin)(?: of)?\b", "asin "),
    (r"\b(?:arc ?cosine|inverse cosine|arccos)(?: of)?\b", "acos "),
    (r"\bsine(?: of)?\b", "sin "),
    (r"\bcosine(?: of)?\b", "cos "),
    (r"\btangent(?: of)?\b", "tan "),
    (r"\bsecant(?: of)?\b", "sec "),
    (r"\bcosecant(?: of)?\b", "csc "),
    (r"\bcotangent(?: of)?\b", "cot "),
    (r"\b(sin|cos|tan|sec|csc|cot|sinh|cosh|tanh|exp|sqrt|abs|atan|asin|acos) of\b", r"\1 "),
    (r"\bexponential(?: of)?\b", "exp "),
    (r"\babsolute value(?: of)?\b", "abs "),
    (r"\be to the power of\b", "e**"),
    (r"\b(?:to the power of|raised to the power of|raised to the|raised to|to the)\b", "**"),
    (r"\bsquared\b", "**2"),
    (r"\bcubed\b", "**3"),
    (r"\bplus\b", "+"),
    (r"\b(?:minus|negative)\b", "-"),
    (r"\b(?:times|multiplied by)\b", "*"),
    (r"\bdivided by\b", "/"),
]


def _two_arguments(text: str) -> str:
    """Two-argument functions said aloud: "atan2 of y and x", "the max of a and b"."""
    return re.sub(r"\b(?:the )?(atan2|min|max|minimum|maximum)\s+(?:of\s+)?([^\s(),]+)\s+and\s+([^\s(),]+)",
                  lambda m: f"{m.group(1)[:3] if m.group(1).startswith(('min', 'max')) else m.group(1)}"
                            f"({m.group(2)}, {m.group(3)})", text)


# A function name followed by one bare variable: "sin u cos v". Without this,
# SymPy reads it as sin(u*cos(v)). A number or a product after the name
# ("sin 2x") is left to SymPy, and translate.py asks before running it.
_ONE_TOKEN = re.compile(r"\b(" + "|".join(sorted(FUNCTION_NAMES, key=len, reverse=True)) + r")\s+(" + VAR
                        + r"|pi)\b(?!\*\*|\s*\^|\s*\()")


# The same bare call with an operator after it: "sin x + 1", "cos x - x". I
# read it the textbook way, sin(x) + 1, but the argument could also run on
# (sin(x + 1)), so chat asks first (decided in milestone 6c).
_ONE_TOKEN_THEN_OP = re.compile(r"\b(" + "|".join(sorted(FUNCTION_NAMES, key=len, reverse=True)) + r")\s+(" + VAR
                                + r"|pi)\b(?!\*\*|\s*\^|\s*\()\s*([-+*/])")


def spoken_to_math(text: str, unbracketed: list[str] | None = None) -> str:
    """Replace the spoken operator and function words with symbols.

    If unbracketed is a list, each bare call followed by an operator is added
    to it, before the brackets go in and hide it.
    """
    text = _two_arguments(text)
    for pattern, becomes in _SPOKEN:
        text = re.sub(pattern, becomes, text)
    # "over" is division unless it introduces a variable's range ("integrate f
    # over x from 0 to 1") or a region ("over the surface").
    text = re.sub(rf"\bover\b(?!\s+(?:{VAR}\s+(?:from|between|=)|the\b|a\b|\[))", "/", text)
    text = re.sub(r"\s+", " ", text).strip()
    if unbracketed is not None:
        unbracketed += [f"{m.group(1)} {m.group(2)} {m.group(3)}" for m in _ONE_TOKEN_THEN_OP.finditer(text)]
    # Run twice, since one match can hide the next: "sin u cos v".
    for _ in range(2):
        text = _ONE_TOKEN.sub(r"\1(\2)", text)
    return text


# ---- slots ---------------------------------------------------------------------

# A value inside a slot runs until the next word that starts something else,
# or until any English word: a limit like "2 pi" can hold pi or a function
# name, but "2 please" ends at "please".
_ENGLISH = r"\b(?!(?:" + "|".join(sorted(FUNCTION_NAMES | set(GREEK) | {"pi"}, key=len, reverse=True)) \
           + r")\b)[a-z']{2,}\b"
# A value also ends where the next variable's range starts: "x from 0 to 1 y from
# 0 to 3" once read the first end as "1 y" (E-97).
_STOP = r"(?=\s*(?:,|;|\band\b|\bfor\b|\bwith\b|\bin\b|\busing\b|\bat\b|\bwhere\b|\bwhen\b|\bover\b|\balong\b" \
        r"|\baround\b|\bthrough\b|\bacross\b|\bfrom\b|\bto\b|\bnear\b|\bstarting\b|" + _ENGLISH + r"|$" \
        r"|\b(?:" + "|".join(GREEK) + r"|[a-df-z])\s+(?:from|between|goes|going)\b))"
_VAL = r"(.+?)" + _STOP
# The word between a range's two ends: "0 to 1", "0 till 1", "-3 through 3".
_TO = r"(?:to|till|until|through)"


@dataclass
class _Span:
    """One slot found in the sentence and the characters it used."""
    start: int
    end: int
    var: sp.Symbol | None = None
    low: str | None = None
    high: str | None = None
    count: int | None = None


@dataclass
class Reader:
    """Pulls slots out of one sentence and keeps every number it parsed.

    atoms collects the numbers from the unevaluated form of every piece, so
    translate.py can check that each one came from my text.
    """
    text: str
    atoms: list[sp.Expr] = field(default_factory=list)
    used: list[tuple[int, int]] = field(default_factory=list)
    ambiguous: list[str] = field(default_factory=list)
    math_texts: list[str] = field(default_factory=list)
    ignored: list[str] = field(default_factory=list)
    # Ask-first notes a slot reader made before the Request existed (milestone 7).
    notes: list[str] = field(default_factory=list)

    # -- parsing pieces --

    def math(self, text: str):
        """One formula or vector. I parse it twice: folded to run it, unfolded to check it."""
        math_text = spoken_to_math(text)
        # A number stuck to a letter after a power or a division has two
        # readings: "e^2x" is e^(2x) or (e^2)*x, "1/2x" is 1/(2x) or x/2 (E-91).
        # A spoken power ("to the", "raised to" leave "** " with a space) followed
        # by a number times a variable: "e to the minus 2x" is e^(-2x) or e^-2 * x (E-97).
        spoken = re.search(r"\*\*\s+-?\s*(\d+(?:\.\d+)?)\s*\*?\s*([a-z])\b", math_text)
        if spoken:
            n, v = spoken.groups()
            raise ReadError(f"I can't tell whether the power is just {n} or {n}{v}; add brackets, like e^(-{n}*{v})")
        stuck = re.search(r"(?:\*\*|\^|/)\s*-?(\d+(?:\.\d+)?)([a-z])\b", math_text)
        if stuck:
            n, v = stuck.groups()
            raise ReadError(f"'{stuck.group(0).strip()}' could mean the {n}{v} together or just the {n}; "
                            f"add brackets, like ({n}*{v})")
        # A fraction I made from number words ("one third" -> (1/3)) right after a
        # function looks like its whole argument, but I added those brackets, not
        # the person typing: "cos of one third pi" isn't cos(1/3)*pi (E-91).
        made = re.search(r"\b(" + "|".join(sorted(FUNCTION_NAMES, key=len, reverse=True))
                         + r")\s*\((\d+/\d+)\)\s*[a-z(]", math_text)
        if made:
            f, frac = made.groups()
            raise ReadError(f"I can't tell whether {f} takes just {frac} or everything after it; "
                            f"add brackets, like {f}({frac} pi)")
        self.math_texts.append(math_text)
        self.ambiguous += ambiguous_calls(math_text)
        literal = parse_math(math_text, evaluate=False)
        for part in literal if isinstance(literal, tuple) else (literal,):
            self.atoms += [a for a in sp.preorder_traversal(part) if isinstance(a, sp.Number)]
        value = parse_math(math_text)
        # A typed 0.5 power is a square root (E-97): (1-x^2)^0.5 is sqrt(1-x^2).
        half = lambda e: sp.Pow(e.base, sp.Rational(int(2 * e.exp), 2))  # noqa: E731
        is_half = lambda e: e.is_Pow and e.exp.is_Float and float(2 * e.exp).is_integer()  # noqa: E731
        value = tuple(v.replace(is_half, half) for v in value) if isinstance(value, tuple) \
            else value.replace(is_half, half)
        return value, literal

    def value(self, text: str) -> sp.Expr:
        """A limit or a coordinate, as an exact SymPy value."""
        value, _ = self.math(text)
        if isinstance(value, tuple):
            raise ReadError(f"{text!r} should be one value, not a vector")
        return value

    def number(self, text: str) -> float:
        """A value with no variables left in it, as a float."""
        value = self.value(text)
        if value.free_symbols:
            raise ReadError(f"{text!r} isn't a number")
        return float(value)

    # -- finding slots --

    def _take(self, start: int, end: int) -> None:
        self.used.append((start, end))

    def _free(self, start: int, end: int) -> bool:
        return all(end <= s or start >= e for s, e in self.used)

    def ranges(self) -> list[_Span]:
        """Every 'x from a to b', 'x between a and b' and 'x=a:b', in the order typed.

        "integrate x from 0 to 1" has one x doing two jobs: it's the integrand
        and it names the range. So unless a word like "for" or "and" (or a
        comma) introduces the range, I only take the part from "from" on and
        leave the variable in the formula.
        """
        intro = r"(?P<intro>\b(?:for|with|as|over|where|when|and)\s+|,\s*)?"
        count = r"(?:\s+(?:in|with|using)\s+(?P<n>\d+)\s+(?:points|steps|samples|values))?"
        stop_val = lambda name: rf"(?P<{name}>.+?)" + _STOP  # noqa: E731 - a tiny pattern builder
        # One end of a range written in symbols: a number, pi, or a short
        # product like 2pi, with no spaces ("0..1", "[0, 2pi]", "0<=x<=1").
        end = lambda name: rf"(?P<{name}>-?(?:\d*\.?\d+|pi)(?:\s*\*?\s*pi)?)"  # noqa: E731
        patterns = [
            rf"{intro}\b(?P<var>{VAR})\s+(?:goes |going |runs |ranges |varies )?(?P<kw>from)\s+{stop_val('lo')}"
            rf"\s+{_TO}\s+{stop_val('hi')}{count}",
            # "from x=0 to x=pi" may repeat the name before the upper end (milestone 7).
            rf"{intro}(?P<kw>from)\s+(?P<var>{VAR})\s*(?:=|equals)\s*{stop_val('lo')}\s+{_TO}\s+"
            rf"(?:(?P=var)\s*=\s*)?{stop_val('hi')}{count}",
            rf"{intro}\b(?P<var>{VAR})\s+(?P<kw>between)\s+(?P<lo>.+?)\s+and\s+{stop_val('hi')}{count}",
            rf"(?P<intro>)(?P<kw>)\b(?P<var>{VAR})\s*=\s*(?P<lo>[^\s:,]+)\s*:\s*(?P<hi>[^\s:,]+)(?:\s*:\s*(?P<n>\d+))?",
            # Milestone 6b. These name their variable inside the range, so the
            # whole match is the slot: "x in [0, 1]", "x=0..1", "0<=x<=1", and
            # "x goes 0 to 1" with no "from".
            # Like "x from 0 to 1", "x in [0, 1]" with no intro word leaves its
            # x behind: in "cos x = x in [0, 1]" that x is the equation's right side.
            rf"{intro}\b(?P<var>{VAR})\s+(?P<kw>in)\s+\[\s*{end('lo')}\s*,\s*{end('hi')}\s*\]",
            rf"(?P<intro>)(?P<kw>)\b(?P<var>{VAR})\s*=\s*{end('lo')}\s*\.\.\s*{end('hi')}",
            rf"(?P<intro>)(?P<kw>){end('lo')}\s*(?:<=|<)\s*(?P<var>{VAR})\s*(?:<=|<)\s*{end('hi')}",
            # Its ends are plain numbers or pi: "x goes 0 to 1 y goes 0 to 2" once
            # read the first end as "1 y" (milestone 7).
            rf"(?P<intro>)(?P<kw>)\b(?P<var>{VAR})\s+(?:goes|going|go|runs|ranges|varies|is)\s+(?:from\s+)?{end('lo')}"
            rf"\s+{_TO}\s+{end('hi')}\b",
            # Milestone 7: "between x=0 and x=1", "between t=0 and 1".
            rf"(?P<intro>)(?P<kw>)\b(?:from|between)\s+(?P<var>{VAR})\s*=\s*{end('lo')}\s+(?:to|and)\s+"
            rf"(?:(?P=var)\s*=\s*)?{end('hi')}",
        ]
        found = []
        # Several variables sharing one range: "for u, v in [0, 1]", "x, y, z all from 0 to 1".
        # These go first, or "v from 0 to 1" would be taken on its own. They
        # need an intro word and different names: in "y from 0 to x and x from
        # 0 to 1" the "x and x" is the end of one range and the start of another.
        shared = (rf"\b(?:for|with|where)\s+(?P<vars>{VAR}(?:\s*(?:,|and)\s*{VAR})+)\s+(?:all\s+|both\s+)?"
                  rf"(?:in\s+\[\s*{end('lo')}\s*,\s*{end('hi')}\s*\]|from\s+{stop_val('lo2')}\s+{_TO}\s+"
                  rf"{stop_val('hi2')})")
        # "x y z all go 0 to 1", "x and y range -1 to 1": the names are part of
        # the range, so they mustn't stay in the formula (milestone 7; once they
        # did and "xyz x y z" became x^2 y^2 z^2).
        # The list can't start inside a product ("x*y*z x y z": not at the last z).
        listed = (rf"(?<![\w*^/])(?P<vars>{VAR}\b(?:\s*(?:,|and)?\s+{VAR}\b|\s*,\s*{VAR}\b)+)\s+(?:all\s+|both\s+)?"
                  rf"(?:go|goes|range|ranges|run|runs)\s+(?:from\s+)?{end('lo')}\s+{_TO}\s+{end('hi')}\b")
        for m in [*re.finditer(shared, self.text), *re.finditer(listed, self.text)]:
            # Whole names only: VAR alone found a, n and d inside "and" (E-94).
            names = re.findall(rf"\b{VAR}\b", m.group("vars"))
            if self._free(m.start(), m.end()) and len(set(names)) == len(names):
                groups = m.groupdict()
                low, high = (groups["lo"], groups["hi"]) if groups.get("lo") else (groups["lo2"], groups["hi2"])
                for name in names:
                    found.append(_Span(m.start(), m.end(), sp.Symbol(name), low, high))
                self._take(m.start(), m.end())
        for i, pattern in enumerate(patterns):
            for m in re.finditer(pattern, self.text):
                # A range said in words without an intro word leaves its variable
                # behind ("integrate x from 0 to 1"), but only when it can be the
                # whole formula or a function's argument. Right after other math,
                # "x squared times y x from 0 to 1", it names the range; leaving
                # it gave x^3 y (E-97).
                before = self.text[:m.start("var")].split() if "var" in m.groupdict() and m.group("var") else []
                last = before[-1] if before else ""
                # Math means a variable, a number, a closing bracket or a power;
                # a word like "equals" or a function name ("sin x") isn't.
                after_math = re.fullmatch(rf"{VAR}|-?\d*\.?\d+|.*\)|.*\*\*\s*\d+|.*\^\d+", last) is not None
                leave = not m.group("intro") and i in (0, 2, 4) and not (i in (0, 2) and after_math)
                start = m.start("kw") if leave else m.start()
                if self._free(start, m.end()):
                    n = m.group("n") if "n" in m.groupdict() else None
                    found.append(_Span(start, m.end(), sp.Symbol(m.group("var")), m.group("lo"), m.group("hi"),
                                       int(n) if n else None))
                    self._take(start, m.end())
        return sorted(found, key=lambda s: s.start)

    def loose_ranges(self) -> list[_Span]:
        """Ranges with no variable: "from 0 to 1", "between 0 and 1", "on [0, 1]", and a bare "0 to 1" at the end.

        Only an integral of one variable can use these, and _integrate checks
        that. The bare form is marked (count = -1) so it asks first: "e to the"
        uses the same "to".
        """
        end = r"-?(?:\d*\.?\d+|pi)(?:\s*\*?\s*pi)?"
        box = rf"\[\s*({end})\s*,\s*({end})\s*\]"
        found = []
        # Milestone 7: a product of intervals, "[0,1]x[0,1]" or "[0,1]^3". The
        # spans come back in order with count -2: _integrate and _flux give them
        # to the variables in alphabetical order and ask first.
        m = re.search(rf"(?:\b(?:on|over|in)\s+)?(?:the\s+)?(?:unit\s+cube\s+)?{box}(?:\s*x\s*{box}){{1,2}}", self.text)
        power = re.search(rf"(?:\b(?:on|over|in)\s+)?(?:the\s+)?(?:unit\s+cube\s+)?{box}\s*\^\s*([23])", self.text)
        for m, ends in ((m, lambda m: [g for g in m.groups() if g]),
                        (power, lambda m: list(m.groups()[:2]) * int(m.group(3)))):
            if m and self._free(m.start(), m.end()):
                values = ends(m)
                for lo, hi in zip(values[::2], values[1::2], strict=True):
                    found.append(_Span(m.start(), m.end(), None, lo, hi, -2))
                self._take(m.start(), m.end())
        patterns = [
            rf"\bfrom\s+(?P<lo>.+?){_STOP}\s+{_TO}\s+(?P<hi>.+?){_STOP}",
            rf"\bbetween\s+(?P<lo>.+?)\s+and\s+(?P<hi>.+?){_STOP}",
            rf"\b(?:on|over|in)\s+(?:the\s+)?(?:interval\s+)?\[\s*(?P<lo>{end})\s*,\s*(?P<hi>{end})\s*\]",
            # Milestone 7: "on 0 to 1", "in the interval 0 to 1", "starting at 0 ending at 1".
            rf"\b(?:on|in)\s+(?:the\s+)?(?:interval\s+)?(?P<lo>{end})\s+{_TO}\s+(?P<hi>{end})\b",
            rf"\bstarting\s+at\s+(?P<lo>{end})\s+(?:and\s+)?ending\s+at\s+(?P<hi>{end})\b",
            # The bare "0 to 1" goes last, so a range with a word in front is read as one.
            rf"(?<![\w^*/])(?<!\bthe\s)(?P<lo>{end})\s+to\s+(?P<hi>{end})\s*$",
        ]
        for i, pattern in enumerate(patterns):
            for m in re.finditer(pattern, self.text):
                if self._free(m.start(), m.end()):
                    bare = i == len(patterns) - 1
                    found.append(_Span(m.start(), m.end(), None, m.group("lo"), m.group("hi"), -1 if bare else None))
                    self._take(m.start(), m.end())
        return sorted(found, key=lambda s: s.start)

    def vector_after(self, words: str) -> tuple[str, int, int] | None:
        """The parenthesised vector after a phrase like 'along the curve'."""
        m = re.search(words + r"\s*\(", self.text)
        if not m or not self._free(m.start(), m.end()):
            return None
        open_at = m.end() - 1
        close_at = _matching(self.text, open_at)
        self._take(m.start(), close_at + 1)
        return self.text[open_at:close_at + 1], m.start(), close_at + 1

    def point(self) -> tuple[list[sp.Symbol] | None, list[float]] | None:
        """'at x = 1, y = 2' (named) or 'at (1, 2)' / 'at the point (1, 2)' (in order)."""
        m = re.search(r"\bat\s+(?:the\s+)?(?:point\s+)?\(", self.text)
        if m and self._free(m.start(), m.end()):
            close_at = _matching(self.text, m.end() - 1)
            inside = self.text[m.end():close_at]
            self._take(m.start(), close_at + 1)
            return None, [self.number(v) for v in _split_top(inside)]
        # Milestone 7: the same point with no brackets, "at 1,2,3" or "at 1 2 3".
        # Two or more plain numbers, and nothing math-like right after them.
        num = r"-?(?:\d*\.\d+|\d+)"
        m = re.search(rf"\bat\s+(?:the\s+)?(?:point\s+)?({num}(?:\s*,\s*{num}|\s+{num})+)(?=\s*(?:$|;|\b[a-z]))",
                      self.text)
        if m and self._free(m.start(), m.end()):
            self._take(m.start(), m.end())
            return None, [self.number(v) for v in re.findall(num, m.group(1))]
        # "plug 1 into x and 2 into y", "plug in one half for x in f": each value
        # names its variable. "plug 3 into f" with one value and no name is the
        # one-variable "at 3" (milestone 7).
        val = r"(\(?-?[\d./]+\)?)"
        m = re.search(rf"\bplug\s+(?:in\s+)?((?:{val}\s+(?:in)?to\s+{VAR}(?:\s*(?:,|and)\s*)?)+)", self.text) \
            or re.search(rf"\bplug\s+(?:in\s+)?({val}\s+for\s+{VAR})\s+(?:in|into)\b", self.text)
        if m and self._free(m.start(), m.end()):
            found = re.findall(rf"{val}\s+(?:(?:in)?to|for)\s+({VAR})", m.group(1))
            self._take(m.start(), m.end())
            names = [sp.Symbol(v) for _, v in found]
            if len(set(names)) != len(names):
                raise ReadError("a variable has two values in the point")
            return names, [self.number(n) for n, _ in found]
        m = re.search(rf"\bplug\s+(?:in\s+)?{val}\s+into\b", self.text)
        if m and self._free(m.start(), m.end()):
            self._take(m.start(), m.end())
            return None, [self.number(m.group(1))]
        # One "name = value". A value ends at a comma, "and", "for", "with", the
        # end, or the next "name =", so "a=2 b=3" is two pairs with only a space
        # between them.
        nxt = rf"\s+{VAR}\s*(?:=|equals\b)"
        pair = rf"({VAR})\s*(?:=|equals|is|being)\s*(.+?)(?=\s*(?:,|\band\b|$|\bfor\b|\bwith\b|\binto\b)|{nxt})"
        pairs = rf"((?:{pair}(?:\s*(?:,|and)\s*|\s+)?)+)"
        m = re.search(rf"\b(?:at|where|when|with|for|if|plug in|plug)\s+{pairs}", self.text)
        if m is None:
            # The calc command's own style, "a + b a=2 b=3": assignments with no
            # word in front. I only take them at the very end of the sentence and
            # only with "=", so an "is" or "equals" in the middle of a sentence
            # still has to be introduced.
            bare = rf"({VAR})\s*=\s*(.+?)(?=\s*(?:,|\band\b|$)|{nxt})"
            m = re.search(rf"(?:^|(?<=[\s,;]))((?:{bare}(?:\s*(?:,|and)\s*|\s+)?)+)$", self.text)
            pair = bare
        if m and self._free(m.start(), m.end()):
            names, values = [], []
            for p in re.finditer(pair, m.group(1)):
                names.append(sp.Symbol(p.group(1)))
                values.append(self.number(p.group(2)))
            if len(set(names)) != len(names):
                raise ReadError("a variable has two values in the point")
            self._take(m.start(), m.end())
            return names, values
        m = re.search(r"\bat\s+" + _VAL, self.text)
        if m and self._free(m.start(), m.end()):
            self._take(m.start(), m.end())
            return None, [self.number(m.group(1))]
        return None

    def options(self) -> dict:
        """Quadrature settings said in words: 'with 4 panels', 'order 32', '32 nodes'."""
        options = {}
        for pattern, key in ((r"\b(?:with|using)?\s*(\d+)\s+panels\b", "panels"),
                             (r"\b(?:order\s+(\d+)|(\d+)\s+nodes)\b", "order")):
            m = re.search(pattern, self.text)
            if m and self._free(m.start(), m.end()):
                options[key] = int(next(g for g in m.groups() if g))
                self._take(m.start(), m.end())
        return options

    def rest(self) -> str:
        """The sentence with every slot cut out, and a ";" where each slot was.

        The ";" keeps the pieces on either side of a slot apart. Joining them
        with a plain space would let "x [at (1, 2)] y" read as x*y.
        """
        keep = []
        last = 0
        for s, e in sorted(self.used):
            keep.append(self.text[last:s])
            last = max(last, e)
        keep.append(self.text[last:])
        return " ".join(f" {_SEP} ".join(keep).split())


def _matching(text: str, open_at: int) -> int:
    """The index of the bracket that closes the one at open_at."""
    depth = 0
    for i in range(open_at, len(text)):
        depth += {"(": 1, ")": -1}.get(text[i], 0)
        if depth == 0:
            return i
    raise ReadError("a bracket is never closed")


def _split_top(text: str) -> list[str]:
    """Split on commas that aren't inside brackets: '(30*pi/180), 2' has two parts."""
    parts, depth, start = [], 0, 0
    for i, ch in enumerate(text):
        depth += {"(": 1, ")": -1}.get(ch, 0)
        if ch == "," and depth == 0:
            parts.append(text[start:i])
            start = i + 1
    parts.append(text[start:])
    return [p.strip() for p in parts if p.strip()]


# ---- the words that say what to do --------------------------------------------

# Where a slot or a command phrase was cut out. It's never math, so the text on
# its two sides can't join into one formula.
_SEP = ";"

# Polite words and question words that carry no math. They're never deleted from
# the sentence; they just aren't math, so they can't be part of a formula. A
# word outside this list is still read the same way, but chat asks first.
_FILLER = r"\b(?:please|can you|could you|would you|i want|i need|i'd like|what is|what's|whats|compute|calculate" \
          r"|evaluate|find|give me|tell me|get|the value of|value of|the result of|result of|me|the function" \
          r"|the vector field|the field|vector field|field)\b"
_KNOWN_WORDS = frozenset(re.findall(r"[a-z']+", _FILLER)) | {
    "the", "of", "is", "and", "over", "to", "for", "what", "an", "does", "do",
    # Milestone 6b: a comma between two ranges, and "on" before one, carry no math.
    ",", "on",
    # Milestone 7: words around a region or a point that carry no number.
    "into", "plug", "rectangle", "region", "box", "domain", "using", "point", "where", "when"}
# Words that put two formulas on either side of an equation.
_RELATIONS = frozenset({"is", "crosses", "cross", "hits", "hit", "reaches", "reach", "becomes"})
_COMMAND = {
    "integrate": r"\b(?:the )?(?:double |triple )?(?:definite )?(?:integral|integrate)(?: of)?\b",
    "line": r"\b(?:the )?line integral(?: of)?\b|\bwork done by\b|\bcirculation of\b|\bintegrate\b",
    # "flux integral" is a name for it too, so "integral" mustn't be left over (E-81).
    "flux": r"\b(?:the )?(?:flux(?: integral)?|surface integral)(?: of)?\b|\bintegrate\b",
    "grad": r"\b(?:the )?(?:gradient|grad|derivative|differentiate)(?: of)?\b",
    "div": r"\b(?:the )?(?:divergence|div)(?: of)?\b",
    "curl": r"\b(?:the )?curl(?: of)?\b",
    "root": r"\b(?:a |the )?(?:roots?|zeros?)(?: of)?\b",
    "evaluate": r"(?!)",
}
# "f(x) =" or "f(x, y) =" before a formula only names it.
_NAMED = re.compile(rf"\b[a-z]\s*\(\s*{VAR}(?:\s*,\s*{VAR})*\s*\)\s*=\s*")


def _strip(text: str, intent: str) -> str:
    """Mark the command phrase and a formula's name ("f(x) =") as separators.

    Nothing is deleted outright: each one becomes a ";", so the words on its
    two sides stay apart.
    """
    # A colon followed by a space is punctuation ("line integral please: ...").
    # Grid colons like x=0:1:5 have a number right after them and stay.
    text = re.sub(r":(?=\s|$)", " ", text)
    text = re.sub(r"[?!]", " ", text)
    text = re.sub(_COMMAND[intent], f" {_SEP} ", text)
    # "r(u, v) = (...)" right after "surface" or "along the curve" names the
    # vector, and the curve and surface slots read it themselves.
    text = _NAMED.sub(lambda m: m.group(0) if re.search(r"\b(?:surface|curve|path|circle|helix|line|along|around"
                                                        r"|through|across|on)\s*$", text[:m.start()])
                      else f" {_SEP} ", text)
    return " ".join(text.split())


# Milestone 7: two or three different letters from x, y, z written together.
# Chat only has one-letter variables, so "xyz" can only mean x*y*z.
_RUN_TOGETHER = re.compile(r"\b([xyz])([xyz])([xyz])?\b")


def _split_run_together(text: str) -> str:
    def split(m: re.Match) -> str:
        letters = [g for g in m.groups() if g]
        return "*".join(letters) if len(set(letters)) == len(letters) else m.group(0)
    return _RUN_TOGETHER.sub(split, text)


# A vector's name right before its brackets, "F=(x,y,z)", "r(t) = (cos t, sin t)",
# names it and is dropped, the way "f(x) =" names a formula (milestone 7).
_VECTOR_NAME = re.compile(rf"\b[efghr]\s*(?:\(\s*{VAR}(?:\s*,\s*{VAR})*\s*\))?\s*=\s*(?=\()")

# A field with no brackets right after "div"/"curl": "divergence of field x,y,z at ...".
_BARE_FIELD = re.compile(r";\s*(?:the\s+)?(?:vector\s+)?(?:field\s+)?(?P<v>[^;()\s]+(?:\s*,\s*[^;()\s]+){1,2})"
                         r"(?=\s+(?:at|where|when|if|for)\b|\s*;|\s*$)")


def read(intent: str, text: str) -> tuple[Request, Reader]:
    """Turn a normalized sentence into a Request for the given intent."""
    text = _VECTOR_NAME.sub("", _split_run_together(text))
    text = _strip(text, intent)
    if intent in ("div", "curl"):
        text = _BARE_FIELD.sub(lambda m: f"; ({m.group('v')})", text, count=1)
    reader = Reader(text)
    reader.text = spoken_operators_only(reader.text)
    handler = {"evaluate": _evaluate, "integrate": _integrate, "line": _line, "flux": _flux, "grad": _field_at,
               "div": _field_at, "curl": _field_at, "root": _root}[intent]
    return handler(intent, reader), reader


def spoken_operators_only(text: str) -> str:
    """Spoken operators become symbols before slots are found, so 'from 0 to pi over 2' reads as pi/2.

    Function words wait until a piece is parsed, because their "of" would
    otherwise merge with slot words.
    """
    # Before anything else strips "of" and "and" from the formula.
    text = _two_arguments(text)
    for pattern, becomes in _SPOKEN:
        if becomes.strip() in ("+", "-", "*", "/", "**", "**2", "**3", "e**"):
            text = re.sub(pattern, becomes, text)
    text = re.sub(rf"\bover\b(?!\s+(?:{VAR}\s+(?:from|between|=)|the\b|a\b|\[))", "/", text)
    # "dx from 0 to 1" names x's range, the same as "for x from 0 to 1".
    text = re.sub(rf"\bd\s?({VAR})\s+(?=from\b|between\b)", r"for \1 ", text)
    return " ".join(text.split())


# Math functions people know that the FPU doesn't have. Dropping one of these
# would change the formula, so they stay an error instead of being left out.
UNSUPPORTED = frozenset({"erf", "erfc", "gamma", "factorial", "floor", "ceil", "ceiling", "round", "sign", "sgn",
                         "mod", "cbrt", "log10", "log2", "bessel", "besselj", "sinc", "heaviside", "delta"})
# Multi-letter words that can be inside a formula once the spoken math has
# become symbols: function names, Greek letters and pi. Any other word of two or
# more letters is English, and English ends a formula.
_MATH_WORDS = FUNCTION_NAMES | set(GREEK) | {"pi"}

# "find x where", "x such that": the unknown of a root, named in words. It's a
# field of its own and never part of the expression.
# "for which x is f zero" is the same thing asked as a question (E-74, fixed in
# milestone 7d once test set 4, where it came from, joined training).
_ROOT_VAR = re.compile(rf"\b(?:for\s+which\s+(?P<q>{VAR})\b"
                       rf"|(?P<b>{VAR})\s+(?:where|such that|so that|when|that makes)\b)")
# "where is f zero", "where does f equal 0", "is f 0": the question form of a
# root, with the value after the formula and the relation word before it.
_ROOT_QUESTION = re.compile(r"(?:^|(?<=;)|\bwhere\b|\bwhen\b)\s*(?:is|does)\s+(?P<f>[^;]+?)\s+"
                            r"(?:(?:equals?|equal|cross(?:es)?|hits?|reach(?:es)?)\s+)?"
                            r"(?P<v>[-+]?\s*(?:\d+(?:\.\d*)?|\.\d+|pi))\s*(?=;|$)")


@dataclass
class _Fields:
    """The parts of a request that aren't slots: the expression and, for a root, its relation and variable."""
    expr: str
    rhs: str | None = None
    var: sp.Symbol | None = None


def _token_kind(token: str) -> str:
    """'sep' for a slot or command boundary, 'rel' for an equals sign, 'word' for English, else 'math'."""
    if token == _SEP:
        return "sep"
    if token == "=":
        return "rel"
    if re.fullmatch(r"[a-z']{2,}", token) and token not in _MATH_WORDS:
        if token in UNSUPPORTED:
            raise ReadError(f"there's no FPU function called {token}")
        return "word"
    return "math"


# Words that change a formula when they're next to it. One of these, or a typo
# of one ("squred", "recipracal"), must stop the read, not be left out.
_MATH_AFTER = ("squared", "cubed", "times", "plus", "minus", "over", "divided", "multiplied", "power",
               "root", "inverse", "reciprocal", "half", "third", "quarter", "factorial", "absolute",
               "magnitude", "negation", "opposite", "double", "triple", "twice", "logarithm")


# Nouns that can come before "of" and the formula without changing it.
_HARMLESS_OF = frozenset("table list values numbers graph plot output printout version".split())

# Words that always mean something for the numbers. If one is left over after
# the slots are read, the request can't be read safely.
_MUST_PLACE = frozenset("""degree degrees deg degs radian radians rad rads points pts steps samples
    ohm ohms kohm kohms ma ua ka mv kv uf nf pf mh uh khz mhz ghz hz
    denominator numerator parentheses brackets bracket inside
    volt volts amp amps ampere amperes farad farads henry hertz second seconds meter meters
    metre metres watt watts""".split())


def _edits(a: str, b: str) -> int:
    """Edit distance with neighbour swaps (Damerau-Levenshtein, restricted)."""
    d = [[i + j if i * j == 0 else 0 for j in range(len(b) + 1)] for i in range(len(a) + 1)]
    for i in range(1, len(a) + 1):
        for j in range(1, len(b) + 1):
            d[i][j] = min(d[i - 1][j] + 1, d[i][j - 1] + 1, d[i - 1][j - 1] + (a[i - 1] != b[j - 1]))
            if i > 1 and j > 1 and a[i - 1] == b[j - 2] and a[i - 2] == b[j - 1]:
                d[i][j] = min(d[i][j], d[i - 2][j - 2] + 1)
    return d[-1][-1]


def _near_math_word(word: str) -> bool:
    """True for a word in _MATH_AFTER or within two edits of one, at least 4 letters long."""
    # Two edits only for longer words: "this" is two from "times" (E-97).
    limit = 1 if len(word) < 6 else 2
    return len(word) >= 4 and any(_edits(word, m) <= limit for m in _MATH_AFTER)


def _formula(reader: Reader, intent: str) -> _Fields:
    """Find the formula field in what's left after the slots, without deleting anything inside it.

    The leftover text is split into runs of math tokens. Any English word, an
    "=", or a slot boundary ends a run. Exactly one run may be the formula; a
    second run of math elsewhere in the sentence is an error, because joining
    it in or dropping it would both change what I typed. A lone "a" or "i"
    run is English (an article or a pronoun) and is left out.
    """
    rest = reader.rest()
    # Differentials at the end of the integrand: "x*y dy dx".
    while True:
        cut = re.sub(rf"\s*\bd\s?{VAR}\b(?=\s*(?:;|$))", " ", rest)
        if cut == rest:
            break
        rest = cut
    # Milestone 7: in an integral, "dx" written together is notation wherever it
    # is ("x^2 dx please", "xy dx dy over ..."). Spaced "d x" stays end-only.
    if intent in ("integrate", "line", "flux"):
        rest = re.sub(rf"\s*\bd{VAR}\b", " ", rest)
    var = None
    if intent == "root":
        m = _ROOT_VAR.search(rest)
        if m:
            var = sp.Symbol(m.group("b") or m.group("q"))
            rest = rest[:m.start()] + f" {_SEP} " + rest[m.end():]
        rest = _ROOT_QUESTION.sub(lambda q: f" {_SEP} {q.group('f')} = {q.group('v')} ", rest)
    # Math wording becomes symbols inside the text that's left, never across a
    # slot, and an "equal to" or "equals" becomes one "=" token.
    unbracketed: list[str] = []
    rest = spoken_to_math(rest, unbracketed)
    # A division right after a bare call is the classic two readings: "cos pi/3"
    # is cos(pi)/3 or cos(pi/3), and "sin x/2" is often meant as sin(x/2). So
    # unlike "sin x + 1" it isn't proposed at all (milestone 7, E-93).
    for u in unbracketed:
        if u.endswith("/"):
            f, arg = u.split()[:2]
            raise ReadError(f"'{f} {arg} / ...' could be {f}({arg}) divided by what follows, or {f} of the whole "
                            f"quotient; add brackets, like {f}({arg}/3) or {f}({arg})/3")
    reader.ambiguous += [u for u in unbracketed if u not in reader.ambiguous]
    rest = re.sub(r"\bequal to\b|\bequals?\b", " = ", rest).replace("=", " = ")
    if intent == "root":
        rest = " ".join(" = " if t in _RELATIONS else t for t in rest.split())

    # Split into runs. A comma outside brackets is punctuation ("x^2 sin(y), at ...").
    runs: list[list[str]] = [[]]
    between: list[list[str]] = [[]]
    depth = 0
    listed = []    # runs that had a comma between two of their tokens (E-97)
    for token in rest.split():
        depth_before = depth
        depth += token.count("(") - token.count(")")
        comma = depth_before == 0 and depth == 0 and token.endswith(",") and token != ","
        if comma:
            token = token[:-1]
        kind = _token_kind(token) if token != "," else "word"
        # Inside brackets everything belongs to the run: "(x y, y z, z x)".
        if kind == "math" or depth_before > 0:
            if comma:
                listed.append((len(runs) - 1, len(runs[-1])))
            runs[-1].append(token)
            continue
        if runs[-1]:
            runs.append([])
            between.append([])
        between[-1].append(token)
        if kind == "word" and token not in _KNOWN_WORDS and token not in reader.ignored:
            reader.ignored.append(token)
    # "add x, y, z at (2,3,4)": a comma inside a run of math is a list, and
    # reading it as one formula made x*y*z. A comma at a run's end is punctuation.
    for k, pos in listed:
        if pos < len(runs[k]) - 1:
            raise ReadError(f"'{' '.join(runs[k])}' was typed as a list with commas, not as one formula; "
                            "write the operation between them")
    pieces = [(" ".join(r), b) for r, b in zip(runs, between, strict=True) if r]
    # pieces[i] = (run, the non-math tokens just before it).
    # The tokens right after each run are the ones before the next run.
    after = [between[i + 1] if i + 1 < len(between) else [] for i, r in enumerate(runs) if r]
    # Milestone 6b: an unknown word touching the math can be part of it.
    # "reciprocal of 1+x^2" or "x squred" would change the formula if the word
    # were left out, so either one is an error, never a word to drop.
    for (run, before), next_words in zip(pieces, after, strict=True):
        if run in ("a", "i"):
            continue
        # A math-looking word right before the formula: "square y" lost its
        # "square" and became y (E-97).
        if before and before[-1] in reader.ignored and _near_math_word(before[-1]):
            raise ReadError(f"I don't know the word '{before[-1]}' right before '{run}', "
                            "and leaving it out could change the formula")
        # A unit or a count word I couldn't place: leaving out "degrees" or
        # "points" changes the answer ("sin of 30 in degrees", "x^2 at five points").
        lost = [w for w in reader.ignored if w in _MUST_PLACE]
        if lost:
            raise ReadError(f"I couldn't tell where '{lost[0]}' belongs, and leaving it out would change the answer")
        # A word that names a different operation ("derivative" while reading an
        # evaluate) means the intent is in doubt; dropping it would run the
        # wrong operation (E-92).
        other = [w for w in reader.ignored for name, rx in _COMMAND.items()
                 if name != intent and re.fullmatch(rx.replace(r"(?: of)?", ""), w)]
        if other:
            raise ReadError(f"'{other[0]}' names a different operation from the one I picked ({intent}), "
                            "so I won't guess; try rephrasing")
        # Any unknown word counts, except a few harmless nouns ("a table of x
        # squared"). Only math-looking words counted at first, and "arcsech of"
        # slipped through as the integral of what followed (E-95).
        if len(before) >= 2 and before[-1] == "of" and before[-2] in reader.ignored \
                and before[-2] not in _HARMLESS_OF:
            raise ReadError(f"I don't know '{before[-2]} of', and leaving it out would change the formula")
        # After the math only a near-miss of a math word matters ("x squred");
        # "5/9 quickly" loses nothing when "quickly" is left out.
        if next_words and next_words[0] in reader.ignored and _near_math_word(next_words[0]):
            raise ReadError(f"I don't know the word '{next_words[0]}' right after '{run}', "
                            "and leaving it out could change the formula")
    # A root's "=" needs something on its other side. "cos x = [x in [0, 1]]"
    # once lost its right side to a slot and found the root of cos x alone.
    if intent == "root" and len(pieces) == 1 and "=" in after[0]:
        raise ReadError(f"there's nothing on the other side of '{pieces[0][0]} ='")
    if len(pieces) > 1:
        pieces = [p for p in pieces if p[0] not in ("a", "i")] or pieces[:1]
    if not pieces:
        raise ReadError("there's no formula in the request")
    if len(pieces) == 1:
        return _Fields(pieces[0][0], None, var)
    if len(pieces) == 2 and "=" in pieces[1][1]:
        if intent != "root":
            raise ReadError(f"'{pieces[0][0]} = {pieces[1][0]}' is an equation; I only compute a formula, "
                            "so leave the other side out")
        return _Fields(pieces[0][0], pieces[1][0], var)
    # An unknown word is the usual cause ("for x form 0 to 2" hides the range),
    # so I name it first: that's the part I'd have to fix.
    unknown = [w for w in reader.ignored if w not in _RELATIONS]
    lead = f"I don't know the word{'s' if len(unknown) > 1 else ''} {', '.join(map(repr, unknown))}, and " \
        if unknown else "I "
    raise ReadError(lead + ("found" if not unknown else "without it I found" if len(unknown) == 1
                            else "without them I found")
                    + " math in more than one place (" + "; ".join(p[0] for p in pieces)
                    + "), so I can't tell which is the formula")


def _limit(reader: Reader, span: _Span) -> tuple:
    return span.var, reader.value(span.low), reader.value(span.high)


def _evaluate(intent: str, reader: Reader) -> Request:
    """A formula at points or on a grid, or a constant with no variables."""
    # The ranges first: "for x from 0 to 1 in 5 points" is a grid already.
    spans = reader.ranges()
    # Milestone 7: a grid said in words, "at 5 evenly spaced points from 0 to 1",
    # "on a 5 point uniform grid over [0,1]". It's read before the point, so
    # "at 5" can't be taken as x = 5.
    words = (r"\b(?:at|for|on|using|with|over|of)?\s*(?:a\s+)?(?P<n>\d+)(?:"
             r"\s+(?:(?:evenly|equally|equaly|uniformly)\s+spaced\s+|uniform\s+|equal\s+)?(?:[a-z]\s+)?"
             r"(?:points|values|samples)|[- ]point\s+(?:uniform\s+)?grid)\b")
    grid = None if any(s.count for s in spans) else re.search(words, reader.text)
    count = None
    if grid and reader._free(grid.start(), grid.end()):
        if re.search(r"\bexclusive\b|\bexcluding\b", reader.text):
            raise ReadError("chat's grids include both ends; leave out 'exclusive' or change the range")
        reader._take(grid.start(), grid.end())
        count = int(grid.group("n"))
    if count is not None and not spans:
        loose = [s for s in reader.loose_ranges() if s.count is None]
        if len(loose) != 1:
            raise ReadError("give the grid's range once, like '5 points from 0 to 1'")
        spans = loose
    if count is not None:
        if len(spans) != 1 or spans[0].count not in (None, count):
            raise ReadError("a grid said in words needs one range, like '5 points from 0 to 1'")
        spans[0].count = count
    where = reader.point() if count is None else None
    expr, literal = reader.math(_formula(reader, intent).expr)
    exprs = expr if isinstance(expr, tuple) else (expr,)
    free = set().union(*(e.free_symbols for e in exprs))
    req = Request(intent, reader.text, expr=expr, literal=literal)
    if not free:
        if spans or where:
            raise ReadError("this formula has no variables, so it doesn't need a point or a range")
        return req
    if spans:
        if any(s.count is None for s in spans):
            raise ReadError("a grid needs a count: 'x from 0 to 1 in 11 points' or 'x=0:1:11'")
        if spans[0].var is None:
            # The grid's range had no variable: it's the formula's one variable.
            if len(free) != 1:
                raise ReadError("name the grid's variable, like 'for x from 0 to 1 in 5 points'")
            spans[0].var = next(iter(free))
        req.coords = [s.var for s in spans]
        req.grid = [np.linspace(reader.number(s.low), reader.number(s.high), s.count) for s in spans]
        req.grid_text = [f"{s.var}={s.low}:{s.high}:{s.count}" for s in spans]
    elif where:
        _place(req, where, free)
    else:
        raise ReadError(f"give values for {', '.join(sorted(map(str, free)))}: 'at x = 1, y = 2' or 'at (1, 2)'")
    missing = free - set(req.coords)
    if missing:
        raise ReadError(f"{', '.join(sorted(map(str, missing)))} has no value")
    return req


def _place(req: Request, where: tuple, free: set) -> None:
    """Coordinates and the point from 'at ...'. A bare tuple uses x, y, z order."""
    names, values = where
    if names is None:
        names = syntax.default_coords(req.expr)
        if not free <= set(names):
            # Variables other than x, y, z have no natural order, so I say
            # which order I used and translate.py asks first.
            names = sorted(free, key=str)
            req.notes.append(f"I took the point's values in the order {', '.join(map(str, names))}")
        if len(values) != len(names):
            raise ReadError(f"the point has {len(values)} values for {len(names)} coordinates "
                            f"({', '.join(map(str, names))})")
    req.coords = list(names)
    req.at = [values]


def _integrate(intent: str, reader: Reader) -> Request:
    """A box integral; inner limits come first, as typed."""
    options = reader.options()
    spans = reader.ranges()
    loose = reader.loose_ranges()
    expr, literal = reader.math(_formula(reader, intent).expr)
    if isinstance(expr, tuple):
        raise ReadError("an integral of a vector needs a curve (line integral) or a surface (flux)")
    notes = []
    free = sorted(expr.free_symbols - {s.var for s in spans}, key=str)
    if loose and all(s.count == -2 for s in loose):
        # A product of intervals, "[0,1]x[0,2]": one interval per variable, in
        # alphabetical order, which I show and ask about (milestone 7).
        if len(loose) != len(free):
            raise ReadError(f"the region has {len(loose)} intervals for {len(free)} variables")
        for span, var in zip(loose, free, strict=True):
            span.var, span.count = var, None
        notes.append(f"I took the intervals in the order {', '.join(map(str, free))}")
        spans, loose = sorted(spans + loose, key=lambda s: s.start), []
    elif len(loose) == 1 and len(free) > 1 and re.search(r"\b(?:both|all|each)\b", reader.text):
        # "both variables from -1 to 1": one range for every variable (milestone 7).
        for var in free:
            spans.append(_Span(loose[0].start, loose[0].end, var, loose[0].low, loose[0].high))
        notes.append(f"I used {loose[0].low} to {loose[0].high} for each of {', '.join(map(str, free))}")
        spans, loose = sorted(spans, key=lambda s: (s.start, str(s.var))), []
    if loose:
        # A range with no variable ("from 0 to 1") can only belong to the
        # formula's one variable. With more than one I won't pick (milestone 6b).
        if len(loose) > 1 or len(free) != 1:
            raise ReadError("I can't tell which variable the limits belong to; "
                            "name it, like 'for x from 0 to 1'")
        loose[0].var = free[0]
        if loose[0].count == -1:
            # The bare "0 to 1" reads like "e to the 1", so I show what I took it to be.
            notes.append(f"read '{loose[0].low} to {loose[0].high}' as the limits of {free[0]}")
        loose[0].count = None
        spans = sorted(spans + loose, key=lambda s: s.start)
    if not spans:
        raise ReadError("give the limits: 'for x from 0 to 1 and y from 0 to 2'")
    req = Request(intent, reader.text, expr=expr, literal=literal, options=options)
    req.notes += notes
    req.limits = [_limit(reader, s) for s in spans]
    covered = {v for v, _, _ in req.limits}
    missing = expr.free_symbols - covered
    if missing:
        raise ReadError(f"{', '.join(sorted(map(str, missing)))} has no limits")
    # A limit for a variable the formula doesn't have means I read the sentence
    # wrong somewhere, so I stop (E-94). An inner limit may use an outer variable.
    limit_vars = {v for _, lo, hi in req.limits for v in sp.sympify(lo).free_symbols | sp.sympify(hi).free_symbols}
    extra = covered - expr.free_symbols - limit_vars
    if extra:
        raise ReadError(f"there are limits for {', '.join(sorted(map(str, extra)))}, which isn't in the formula")
    return req


def _line(intent: str, reader: Reader) -> Request:
    """A field along a curve r(t), with t's range."""
    options = reader.options()
    # Milestone 7: also "over", "through", and a noun before the vector
    # ("over the parabola (t, t^2)", "around unit circle (cos t, sin t)").
    curve = reader.vector_after(r"\b(?:along|around|on|over|through)\s+(?:the\s+|a\s+)?(?:unit\s+)?"
                                r"(?:curve|path|circle|helix|line|parabola)?\s*"
                                r"(?:r\s*\(\s*" + VAR + r"\s*\)\s*=\s*)?")
    if curve is None:
        raise ReadError("give the curve as a vector: 'along (cos t, sin t) for t from 0 to 2 pi'")
    spans = reader.ranges()
    if len(spans) != 1:
        raise ReadError("a line integral needs one parameter range: 'for t from 0 to 1'")
    field, literal = reader.math(_formula(reader, intent).expr)
    path, _ = reader.math(curve[0])
    if not isinstance(path, tuple):
        raise ReadError("the curve has to be a vector like (cos t, sin t)")
    req = Request(intent, reader.text, expr=field, literal=literal, curve=path, options=options)
    req.limits = [_limit(reader, spans[0])]
    return req


def _flux(intent: str, reader: Reader) -> Request:
    """A field through a surface r(u, v), with both parameter ranges."""
    options = reader.options()
    # After "through" or "across", the word "surface" is optional, so
    # "flux of (x, y, z) through (u, v, 0) ..." works (E-80). After "over" or
    # "on" I still want "surface", since "over (...)" alone could be anything.
    named = r"(?:r\s*\(\s*" + VAR + r"\s*,\s*" + VAR + r"\s*\)\s*=\s*)?"
    # Milestone 7: a noun can come before the vector ("thru sphere (...)",
    # "across plane patch (...)"), and "over (...)" right before a vector is
    # fine in a flux, where the field has already been read.
    noun = r"(?:surface|sphere|spherical\s+surface|plane\s+patch|patch|plane|flat\s+square|square)"
    surface = reader.vector_after(rf"(?:\b(?:through|across)\s+(?:the\s+|a\s+)?(?:{noun}\s*)?" + named
                                  + rf"|\b(?:over|on)\s+(?:the\s+|a\s+)?(?:{noun}\s*)?" + named + ")")
    if surface is None:
        raise ReadError("give the surface as a vector: 'through the surface (u, v, 0) for u from 0 to 1 and v ...'")
    spans = reader.ranges()
    if not spans:
        # "on [0,1]x[0,1]" for both parameters, alphabetical (u, v) and asked about.
        product = [s for s in reader.loose_ranges() if s.count == -2]
        params = sorted(parse_math(spoken_to_math(surface[0][1:-1]).replace(",", "+")).free_symbols, key=str) \
            if product else []
        if len(product) == 2 and len(params) == 2:
            for span, var in zip(product, params, strict=True):
                span.var, span.count = var, None
            spans = product
            reader.notes.append(f"I took the intervals in the order {', '.join(map(str, params))}")
    if len(spans) != 2:
        raise ReadError("a surface integral needs two parameter ranges, u's first")
    field, literal = reader.math(_formula(reader, intent).expr)
    shape, _ = reader.math(surface[0])
    if not isinstance(shape, tuple) or len(shape) != 3:
        raise ReadError("the surface has to be a 3-vector like (u, v, 0)")
    req = Request(intent, reader.text, expr=field, literal=literal, surface=shape, options=options)
    req.notes += reader.notes
    req.limits = [_limit(reader, s) for s in spans]
    return req


def _field_at(intent: str, reader: Reader) -> Request:
    """grad, div or curl at points or on a grid."""
    spans = reader.ranges()
    where = reader.point()
    field, literal = reader.math(_formula(reader, intent).expr)
    if intent == "grad" and isinstance(field, tuple):
        raise ReadError("a gradient takes a scalar; for a vector field ask for div or curl")
    if intent in ("div", "curl") and not isinstance(field, tuple):
        raise ReadError(f"{intent} takes a vector field like (x*y, y, z)")
    if intent == "curl" and len(field) != 3:
        raise ReadError("curl needs three components")
    req = Request(intent, reader.text, expr=field, literal=literal)
    exprs = field if isinstance(field, tuple) else (field,)
    free = set().union(*(e.free_symbols for e in exprs))
    if spans:
        if any(s.count is None for s in spans):
            raise ReadError("a grid needs a count: 'x from 0 to 1 in 11 points'")
        req.coords = [s.var for s in spans]
        req.grid = [np.linspace(reader.number(s.low), reader.number(s.high), s.count) for s in spans]
        req.grid_text = [f"{s.var}={s.low}:{s.high}:{s.count}" for s in spans]
    elif where:
        names, values = where
        if names is None:
            names = syntax.default_coords(field)
            if isinstance(field, tuple) and len(names) != len(field):
                raise ReadError("the field and the point have different sizes")
        if len(values) != len(names):
            raise ReadError(f"the point needs {len(names)} values ({', '.join(map(str, names))})")
        req.coords, req.at = list(names), [values]
    else:
        raise ReadError("give a point ('at (1, 2, 3)') or a grid ('x from 0 to 1 in 11 points ...')")
    missing = free - set(req.coords)
    if missing:
        raise ReadError(f"{', '.join(sorted(map(str, missing)))} has no value")
    return req


def _root(intent: str, reader: Reader) -> Request:
    """f(x) = 0 in a bracket (bisection), or from a starting guess (Newton)."""
    spans = reader.ranges()
    start = None
    m = re.search(r"\b(?:near|starting (?:at|from)|from|with a guess of|guess)\s+(?:" + VAR + r"\s*=\s*)?" + _VAL,
                  reader.text)
    if not spans and m and reader._free(m.start(), m.end()):
        reader._take(m.start(), m.end())
        start = reader.number(m.group(1))
    bare = re.search(r"\bbetween\s+(.+?)\s+and\s+" + _VAL, reader.text)
    if not spans and start is None and bare and reader._free(bare.start(), bare.end()):
        reader._take(bare.start(), bare.end())
        spans = [_Span(bare.start(), bare.end(), None, bare.group(1), bare.group(2))]
    if not spans and start is None:
        # Milestone 7: "on [0, 1]", "on 0 to 1", "in the interval 1 to 2" as the bracket.
        loose = [s for s in reader.loose_ranges() if s.count is None]
        if len(loose) == 1:
            spans = loose
    fields = _formula(reader, intent)
    # "cos x = x" asks where the two sides meet, so the root is of their
    # difference. "= 0" ("crosses zero") is what a root is anyway.
    eq = fields.rhs is not None and not re.fullmatch(r"0(?:\.0*)?", fields.rhs)
    expr, literal = reader.math(f"({fields.expr}) - ({fields.rhs})" if eq else fields.expr)
    if isinstance(expr, tuple):
        raise ReadError("a root needs one formula, not a vector")
    free = sorted(expr.free_symbols, key=str)
    # The variable comes from its own field when I named it ("find x where"),
    # then from the bracket ("for x between 0 and 1"), then from the formula.
    named = [v for v in (fields.var, spans[0].var if spans else None) if v is not None]
    if len(set(named)) > 1:
        raise ReadError(f"the root's variable is named as both {named[0]} and {named[1]}")
    var = named[0] if named else (free[0] if len(free) == 1 else None)
    if var is None or set(free) - {var}:
        raise ReadError("a root needs a formula in one variable")
    req = Request(intent, reader.text, expr=expr, literal=literal)
    if eq:
        req.notes.append(f"I'm finding a root of the difference of the two sides: {expr}")
    if spans:
        req.bracket = (var, reader.number(spans[0].low), reader.number(spans[0].high))
        req.method = "bisect"
    elif start is not None:
        req.bracket = (var, start, None)
        req.method = "newton"
    else:
        raise ReadError("give a bracket ('between 0 and 1') or a starting guess ('near 1')")
    return req
