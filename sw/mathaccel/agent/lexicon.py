"""Short forms and fixed synonyms, written out in full before anything reads the sentence.

Milestone 6b. Each entry is an exact word or phrase and what it always means,
so a sentence that only uses these can still run straight away; nothing here
guesses. Every entry came from a sentence I typed in test set 5a's development
half (or from the train split), and each has a test in test_agent_rules.py.

Spelling mistakes aren't here. Those are milestone 6c, and a corrected
sentence always asks first.
"""

# I apply the entries in order, so a longer phrase ("sq root") goes before a
# shorter one that's inside it ("sq"). Each change is recorded the same way a
# unit conversion is, so :why shows what was rewritten.

from __future__ import annotations

import re

# (pattern, replacement, a typed example it came from)
ENTRIES: list[tuple[str, str, str]] = [
    # Operations.
    (r"\bdef(?:inite)? int(?:egral)?\b", "definite integral", "def integral of 1 over (1 + x squared) dx on [0,1]"),
    (r"\bdbl\b", "double", "dbl integral of xy x goes zero to one"),
    (r"\bint\b(?!\s*_)", "integrate", "int reciprocal of 1+x^2 between 0 and 1"),
    (r"\b(?:area|volume) under\b", "integral of", "find area under 1/(1+x^2) for x going from 0 to 1"),
    (r"\bderiv\b", "derivative", "deriv of x cubed evaluated at x=2"),
    (r"\bd/dx(?: of)?\b", "derivative of", "d/dx of x cubed when x is 2"),
    (r"\bslope of\b", "derivative of", "slope of x^3 at x = 2"),
    (r"\b(?:nabla|del) dot\b", "divergence of", "compute nabla dot (x,y,z) at x=1, y=2, z=3"),
    (r"\b(?:nabla|del) cross\b", "curl of", "nabla cross (-y, x, 0) evaluated at (1, 2, 0)"),
    (r"\bnabla\b", "gradient of", "find nabla(x^2 y) at point (1, 2)"),
    (r"\b(?:2|two)[- ]arg(?:ument)? (?:arctan|inverse tangent|atan)\b", "atan2", "two arg arctan y=1 x=2"),
    (r"\blog base e\b", "ln", "log base e of 10"),
    # Wording around the math.
    (r"\bcalc\b", "calculate", "calc x squared over 0 to 1 using 5 equaly spaced points"),
    (r"\beval\b", "evaluate", "eval xyz at the point 1,2,3"),
    (r"\bevaluated at\b", "at", "nabla cross (-y, x, 0) evaluated at (1, 2, 0)"),
    (r"\bfrm\b", "from", "calculate integral of 1 divided by (1+x squared) frm zero to one"),
    (r"\bthru\b", "through", "int exp(-x^2) from -3 thru 3"),
    (r"\bpts\b", "points", "x^2 at 5 evenly spaced pts from 0 to 1"),
    (r"\bpl[sz]\b", "please", "ratio of 5 to 9 plz"),
    # Milestone 7: a vector read aloud, and its components listed.
    (r"\s*\bcomma\b\s*", ", ", "evaluate del dot the vector x comma y comma z where x=1 y=2 z=3"),
    # Math words.
    (r"\bsq root\b", "square root", "sq root of 2"),
    (r"\bsq\b", "squared", "whats x sq times sin of y at 1,2"),
    (r"\bneg(?:ative)?\b", "minus", "calculate e to the neg x times cos(x) for x being 0.5"),
    # Number words are digits by now: "positive three" reaches here as "positive 3".
    (r"\bpositive (?=\d|pi\b)", "", "from negative 3 to positive 3"),
    (r"\beuler'?s number\b", "e", "compute eulers number to the power of 0.5"),
    (r"\braise (\S+) to\b", r"\1 raised to", "raise e to one half"),
    # A function name with a number stuck to it can only mean one thing ("ln10"
    # is ln of 10). A variable with a number stuck to it can't (x2), and stays an error.
    (r"\b(ln|log|exp|sqrt|sin|cos|tan)(\d+(?:\.\d+)?)\b", r"\1 \2", "ln10"),

    # ---- milestone 7: operations said in words ----
    (r"\b[23]d (integral|int)\b", r"\1", "3d integral of xyz on 0<=x<=1, 0<=y<=1, 0<=z<=1"),
    (r"\bdivide (\S+) by (\S+)", r"\1 / \2", "divide 5 by 9"),
    (r"\bmultiply (\S+),? (\S+),? and (\S+)", r"\1*\2*\3", "multiply x y and z where they are 1 2 and 3"),
    (r"\bmultiply (\S+) (?:by|and) (\S+)", r"\1 * \2", "multiply 4.7e3 by 10e-3"),
    (r"\bsubtract (\S+) from (\S+)", r"\2 - \1", "subtract 2.5 from 7"),
    (r"\btake (\S+) away from (\S+)", r"\2 - \1", "take 2.5 away from 7"),
    (r"(\S+) take away (\S+)", r"\1 - \2", "whats 7 take away 2.5"),
    (r"\badd (\S+) to\b", r"\1 +", "add 2 to the product of 3 and 4"),
    (r"\bthen add\b", "+", "3 * 4 then add 2"),
    (r"\b(?:the )?product of (\S+),? (\S+),? and (\S+)", r"(\1*\2*\3)", "product of x y and z when x=1 y=2 z=3"),
    # Not when a power follows: "the product of x and y squared" is (xy)^2 or x*y^2 (E-97).
    (r"\b(?:the )?product of (\S+) and (\S+)(?!\s+(?:squared|cubed|to the|raised|\*\*|\^))", r"(\1*\2)",
     "add 2 to the product of 3 and 4"),
    (r"\b(?:the )?ratio of (\S+) to (\S+)", r"\1 / \2", "ratio of 5 to 9 please"),
    (r"\btwice (\S+)", r"2*\1", "x cubed minus twice x minus 5"),
    (r"\b(?:the )?quantity (.+?)(?= (?:from|between|for|at|on|over|when|where|with)\b|$)", r"(\1)",
     "integrate 1 over the quantity 1 plus x squared from 0 to 1"),
    (r"\b(?:the )?reciprocal of (\S+)(?= (?:from|between|for|at|on|over|when|where|with)\b|$)", r"1/(\1)",
     "integrate reciprocal of 1+x^2 between 0 and 1"),
    # Powers said with "power" at the end: "e to the half power", "2 to the 1/2 power".
    (r"\bto the (\S+) power\b", r"to the (\1)", "whats 2 to the 1/2 power"),
    # "e to minus x" with no "the" is still a power when "minus" follows.
    (r"\be to (?=minus\b)", "e to the ", "integrate e to minus x squared from minus 3 to 3"),
    # atan2 with named arguments, in either order. atan2 takes y first.
    (r"\batan2\s+(?:with\s+|for\s+the\s+point\s+|for\s+)?y\s*(?:=|being|is)?\s*(-?[\d.]+)\s*,?\s*(?:and\s+)?"
     r"x\s*(?:=|being|is)?\s*(-?[\d.]+)", r"atan2(\1, \2)", "atan2 with y being 1 and x being 2"),
    (r"\batan2\s+(?:with\s+|for\s+the\s+point\s+|for\s+)?x\s*(?:=|being|is)?\s*(-?[\d.]+)\s*,?\s*(?:and\s+)?"
     r"y\s*(?:=|being|is)?\s*(-?[\d.]+)", r"atan2(\2, \1)", "atan2 for the point x 2 y 1"),
    (r"\batan2 of \(", "atan2(", "whats the atan2 of (1, 2)"),
    # Root starting guesses.
    (r"\buse (\S+) as (?:a |the |my )?(?:starting|initial) guess\b", r"starting at \1",
     "find where x cubed equals 5 use 2 as starting guess"),
    (r"\b(?:with (?:an |a )?)?initial guess(?: of)? (\S+)", r"starting at \1",
     "newtons method on x^3 with initial guess 2"),
    (r"\b(?:starting (?:from|at) )?x0\s*=\s*", "starting at ", "solve x^3 - 2*x - 5 = 0 starting from x0 = 2"),
    # Notation that carries no number: "dot dr" in a line integral, ds.
    (r"\s*\bdot dr\b", "", "line integral of (-y, x) dot dr around (cos t, sin t)"),
    (r"\s*\bds\b", "", "integrate xy ds along r(t) = (t, t^2)"),
    # Words with no math in them.
    (r"\s*\b(?:numerically|numerical|real quick|including endpoints|inclusive|as a decimal)\b", "",
     "numerical root of x^2 - 2 from 1 to 2"),
]

# Milestone 7: rewrites that are one reading but could be misread, so chat asks first.
ASK_ENTRIES: list[tuple[str, str, str]] = [
    # People also mean the size of the difference, |a - b|.
    (r"\b(?:the )?difference between (\S+) and (\S+)", r"\1 - \2", "difference between 7 and 2.5"),
    # Where a longer argument ends is a guess, and "inverse" can mean the inverse function.
    (r"\b(?:the )?reciprocal of (.+?)(?= (?:from|between|for|at|on|over|when|where|with)\b|$)", r"1/(\1)",
     "reciprocal of x squared for x=3"),
    (r"\b(?:the )?inverse of (.+?)(?= (?:from|between|for|at|on|over|when|where|with)\b|$)", r"1/(\1)",
     "calculate inverse of x squared for x=3"),
]

# Milestone 7: run before units and before lowercasing, since unit symbols are
# case sensitive. (pattern, replacement, example, ask first)
PRE_ENTRIES: list[tuple[str, str, str, bool]] = [
    (r"(\d)\s+in\s+(?:degrees|degs?)\b", r"\1 degrees", "sin of 30 in degrees", False),
    (r"(\d)\s*degs?\b", r"\1 degrees", "whats the sin of 30 degs", False),
    # Radians are what the functions take already, so the word changes nothing.
    (r"(?<=[\w)])\s+(?:radians|rads)\b", "", "calculate cos of pi/3 radians", False),
    # Lowercase unit shorthand: SI says lowercase m is milli, but I typed it in a hurry, so ask.
    (r"(\d)\s*ma\b", r"\1 mA", "4.7 kohm times 10 ma", True),
    (r"(\d)\s*k\s?ohms?\b", r"\1 kOhm", "4.7k ohms * 10 milliamperes", True),
    (r"\bkilohms?\b", "kilo-ohms", "mulitply 4.7 kilohms by 10 milliamps", True),
]

_COMPILED = [(re.compile(p), r, e) for p, r, e in ENTRIES]
_ASK = [(re.compile(p), r, e) for p, r, e in ASK_ENTRIES]
_PRE = [(re.compile(p), r, e, a) for p, r, e, a in PRE_ENTRIES]
# "int_0^2 f dx": the limits move to the end, as "from 0 to 2" (milestone 7).
_SUBSCRIPT = re.compile(r"\bint(?:egral)?_\{?(-?[\w.]+)\}?\^\{?(-?[\w.]+)\}?")

# Every word the entries look for. Spelling runs before this table, so it
# leaves these alone: "cross" mustn't become "across" before "nabla cross" is read.
WORDS = frozenset(w for p, *_ in ENTRIES + ASK_ENTRIES + [e[:3] for e in PRE_ENTRIES]
                  for w in re.findall(r"[a-z]{4,}", p))


def _apply(text: str, compiled, changes: list, ask: bool) -> str:
    for pattern, replacement, *_ in compiled:
        def swap(m: re.Match, replacement=replacement) -> str:
            new = m.expand(replacement)
            changes.append((m.group(0), new, ask))
            return new
        text = pattern.sub(swap, text)
    return text


def expand(text: str) -> tuple[str, list[tuple[str, str, bool]]]:
    """The text with every short form written out, and (typed, became, ask first) for each change."""
    changes: list[tuple[str, str, bool]] = []
    m = _SUBSCRIPT.search(text)
    if m:
        changes.append((m.group(0), f"integrate ... from {m.group(1)} to {m.group(2)}", False))
        text = text[:m.start()] + "integrate" + text[m.end():] + f" from {m.group(1)} to {m.group(2)}"
    text = _apply(text, _COMPILED, changes, False)
    text = _apply(text, _ASK, changes, True)
    return re.sub(r"\s+", " ", text).strip(), changes


def expand_pre(text: str) -> tuple[str, list[tuple[str, str, bool]]]:
    """The milestone 7 rewrites that have to run before units: angle words and lowercase units."""
    changes: list[tuple[str, str, bool]] = []
    for pattern, replacement, _, ask in _PRE:
        text = _apply(text, [(pattern, replacement)], changes, ask)
    return text, changes
