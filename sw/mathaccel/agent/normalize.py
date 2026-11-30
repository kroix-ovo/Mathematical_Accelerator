"""Turn number words and unit words into plain math text, keeping a record of each change.

"five point two kilo-ohms" becomes "(5.2*10**3)", and the record says what
became what, so the explicit operation can show me every conversion. Nothing
here works anything out: a unit only becomes the scale factor its name means,
written as an expression that the board then computes along with the rest.

The steps run in this order, because each one needs the text the step before
it leaves behind:

1. A few symbols become words or operators (×, ÷, −, ², √, π, °).
2. Ordinal powers ("to the third power") become "to the 3".
3. Number words become digits ("twenty five" is 25, "two point five" is 2.5).
4. Fractions in words ("three quarters") become "(3/4)".
5. Units, on the text as typed, since "mA" and "MA" are a thousand million
   apart and lowercasing first would merge them. This comes after the number
   words, so "thirty degrees" is converted too.
6. Everything else goes to lowercase.

Bare "dB" raises UnitError. 20 dB is 10x as a voltage ratio and 100x as a power
ratio, and I won't guess which one I meant.
"""

# I keep every rule as a regular expression with its own comment, so it's easy
# to see why a sentence came out the way it did. :why in the chat prompt prints
# the conversions recorded here.

from __future__ import annotations

import re
from dataclasses import dataclass, field

from mathaccel.agent import lexicon, spelling

# Notes that start with this word mark a conversion I'm not sure I meant.
SHORTHAND = "shorthand:"


class UnitError(ValueError):
    """A unit I can't convert without guessing."""


@dataclass(frozen=True)
class Conversion:
    """One change: the words I typed and the math text they became."""
    typed: str
    becomes: str
    note: str = ""

    def __str__(self) -> str:
        return f"{self.typed!r} -> {self.becomes}" + (f"  ({self.note})" if self.note else "")


@dataclass
class Normalized:
    """The text after all the steps, with every conversion made on the way."""
    text: str
    conversions: list[Conversion] = field(default_factory=list)
    # Spelling fixes (milestone 6c). Kept apart from the conversions because
    # every one of these makes chat ask first.
    corrections: list[Conversion] = field(default_factory=list)

    @property
    def unit_conversions(self) -> list[Conversion]:
        """Only the unit changes; these get printed beside the explicit operation."""
        return [c for c in self.conversions if c.note]


# ---- step 1: symbols ---------------------------------------------------------

# Characters a phone keyboard or a copied PDF might give me.
_SYMBOLS = {"×": "*", "·": "*", "÷": "/", "−": "-", "–": "-", "²": "**2", "³": "**3", "√": " sqrt ",
            "π": " pi ", "°": " degrees", "µ": "u", "μ": "u"}

# ---- step 2: units -----------------------------------------------------------

# A number as typed: 4, 4.7, .5, 2.5e-3. The look-behind stops it matching the
# 2 inside a name like x2.
_NUM = r"(?<![\w.])(?:\d+(?:\.\d*)?|\.\d+)(?:[eE][-+]?\d+)?"
_PREFIX_POWER = {"p": -12, "n": -9, "u": -6, "m": -3, "k": 3, "M": 6, "G": 9}
_PREFIX_WORDS = {"pico": -12, "nano": -9, "micro": -6, "milli": -3, "kilo": 3, "mega": 6, "giga": 9}
# Unit symbols. A single letter like V or s only counts with a prefix in front
# (mV, ns), because "5 s" could just as well be 5 times a variable s.
_UNIT_SYMBOLS = r"(?:Ω|[oO]hms?|Hz|V|A|F|H|s|W|S|m)"
_UNIT_WORDS = (r"(?:ohms?|volts?|amps?|amperes?|farads?|henry|henries|hertz|seconds?|meters?|metres?"
               r"|watts?|siemens)")


def _scaled(number: str, power: int) -> str:
    """The number with its prefix as a decimal exponent: 4.7 k becomes 4.7e3.

    That keeps it one typed number, rounded once, instead of a chain of
    multiplies by 10. A number that already has an exponent gets a product.
    """
    if "e" in number.lower():
        return f"({number}*10**({power}))"
    return f"{number}e{power}"


def _units(text: str, conversions: list[Conversion]) -> str:
    """Replace every unit I recognise and record it."""

    def record(m: re.Match, becomes: str, note: str) -> str:
        conversions.append(Conversion(m.group(0).strip(), becomes, note))
        return becomes

    # dB first, because "dB" would otherwise look like a prefix d on unit B.
    # dBm is a power relative to 1 mW, so I give it in watts.
    text = re.sub(rf"([-+]?{_NUM})\s*dBm\b",
                  lambda m: record(m, f"(10**({m.group(1)}/10)*10**(-3))", "dBm: power relative to 1 mW, in W"),
                  text)
    text = re.sub(rf"([-+]?{_NUM})\s*dB\s+(power)\b",
                  lambda m: record(m, f"(10**({m.group(1)}/10))", "dB power ratio: 10**(dB/10)"), text, flags=re.I)
    text = re.sub(rf"([-+]?{_NUM})\s*dB\s+(voltage|amplitude|field|current)\b",
                  lambda m: record(m, f"(10**({m.group(1)}/20))", f"dB {m.group(2).lower()} ratio: 10**(dB/20)"),
                  text, flags=re.I)
    if re.search(rf"{_NUM}\s*dB\b", text):
        raise UnitError("dB is ambiguous: write '20 dB power' (10**(dB/10)) or '20 dB voltage' (10**(dB/20))")

    # Degrees become radians, since sin and cos on the board take radians.
    text = re.sub(rf"({_NUM})\s*(?:degrees|degree|deg)\b",
                  lambda m: record(m, f"({m.group(1)}*pi/180)", "degrees to radians: *pi/180"), text, flags=re.I)
    # A prefix word and a unit word: 4.7 kilo-ohms, 10 milliamps.
    prefix_words = "|".join(_PREFIX_WORDS)
    text = re.sub(rf"({_NUM})\s*({prefix_words})-?\s*{_UNIT_WORDS}\b",
                  lambda m: record(m, _scaled(m.group(1), _PREFIX_WORDS[m.group(2).lower()]),
                                   f"{m.group(2).lower()} = 10**{_PREFIX_WORDS[m.group(2).lower()]}"),
                  text, flags=re.I)
    # A prefix letter and a unit symbol: 4.7 kΩ, 10mA, 3 GHz. Case matters here.
    text = re.sub(rf"({_NUM})\s*([pnumkMG]){_UNIT_SYMBOLS}(?![\w])",
                  lambda m: record(m, _scaled(m.group(1), _PREFIX_POWER[m.group(2)]),
                                   f"{m.group(2)} = 10**{_PREFIX_POWER[m.group(2)]}"), text)
    # A unit word with no prefix only drops the word: 5 volts is 5.
    text = re.sub(rf"({_NUM})\s*{_UNIT_WORDS}\b", lambda m: record(m, m.group(1), "unit dropped"), text, flags=re.I)
    text = re.sub(rf"({_NUM})\s*Ω", lambda m: record(m, m.group(1), "unit dropped"), text)
    # A resistor-style shorthand with no unit, straight after the number: 4.7k,
    # 10M, 1G. I leave out m, u, n and p, because "2n" or "3m" is much more likely
    # to mean 2 times n. Even k could be a wavenumber, so this note makes chat
    # ask before running.
    text = re.sub(rf"({_NUM})([kMG])(?![\w])",
                  lambda m: record(m, _scaled(m.group(1), _PREFIX_POWER[m.group(2)]),
                                   f"{SHORTHAND} {m.group(2)} = 10**{_PREFIX_POWER[m.group(2)]}"), text)
    return text


# ---- steps 2 to 4: words for numbers -------------------------------------------

_ONES = {w: i for i, w in enumerate("zero one two three four five six seven eight nine ten eleven twelve thirteen "
                                    "fourteen fifteen sixteen seventeen eighteen nineteen".split())}
_TENS = {w: 10 * (i + 2) for i, w in enumerate("twenty thirty forty fifty sixty seventy eighty ninety".split())}
_SCALES = {"hundred": 100, "thousand": 1000, "million": 10**6}
_ORDINALS = {"second": 2, "third": 3, "fourth": 4, "fifth": 5, "sixth": 6, "seventh": 7, "eighth": 8, "ninth": 9,
             "tenth": 10}
_DENOMINATORS = {"half": 2, "halves": 2, "third": 3, "thirds": 3, "quarter": 4, "quarters": 4}
_DENOMINATORS |= {w: n for w, n in _ORDINALS.items() if n >= 4} | {w + "s": n for w, n in _ORDINALS.items() if n >= 4}

_NUMBER_WORD = "|".join(sorted([*_ONES, *_TENS, *_SCALES, "point"], key=len, reverse=True))
# Every word that can stand for a number, which a spelling fix must leave alone.
_NUMBER_WORDS = frozenset([*_ONES, *_TENS, *_SCALES, *_ORDINALS, *_DENOMINATORS, "point", "zeros"])
# A run of number words, which may have "and" inside ("one hundred and five").
# "the zero of f" names a root, not the number 0, so a run can't start there.
_RUN = re.compile(rf"\b(?!zeros?\s+of\b)(?:{_NUMBER_WORD})(?:\s+(?:{_NUMBER_WORD}|and))*\b", re.I)


def _read_run(words: list[str]) -> list[str]:
    """Turn one run of words into numbers, splitting it where one number ends.

    "one hundred and five" is one number, but "one and two" is two, as in
    "between one and two". So "and" only joins when it follows a scale word.
    Words that don't fit stay as they are.
    """
    out: list[str] = []
    total = current = 0
    started = False
    decimals = ""
    i = 0

    def flush() -> None:
        nonlocal total, current, started, decimals
        if started:
            out.append(f"{total + current}" + (f".{decimals}" if decimals else ""))
        total = current = 0
        started = False
        decimals = ""

    while i < len(words):
        w = words[i]
        if w == "point" and i + 1 < len(words) and words[i + 1] in _ONES and _ONES[words[i + 1]] < 10:
            # Digits after "point" are read one at a time: point two five is .25.
            i += 1
            while i < len(words) and words[i] in _ONES and _ONES[words[i]] < 10:
                decimals += str(_ONES[words[i]])
                i += 1
            started = True
            flush()
            continue
        if w in _ONES or w in _TENS:
            value = _ONES.get(w, _TENS.get(w))
            # "five six" is two numbers; "twenty five" is one.
            if started and not (current % 100 == 0 or (current % 10 == 0 and w in _ONES and value < 10)):
                flush()
            current += value
            started = True
        elif w in _SCALES and started:
            if _SCALES[w] == 100:
                current *= 100
            else:
                total += current * _SCALES[w]
                current = 0
        elif w == "and" and started and i > 0 and words[i - 1] in _SCALES:
            pass  # "one hundred and five": the and belongs to the number
        else:
            flush()
            out.append(w)
        i += 1
    flush()
    return out


def _number_words(text: str, conversions: list[Conversion]) -> str:
    """Number words, ordinal powers and word fractions, in that order."""

    # "x to the third power" is a power, not a fraction. This runs before the
    # fraction rule, which would otherwise read "third" as 1/3.
    def power(m: re.Match) -> str:
        becomes = f"to the {_ORDINALS[m.group(1).lower()]}"
        conversions.append(Conversion(m.group(0), becomes))
        return becomes

    # These rules run before lowercasing (units need the case), so they ignore case.
    text = re.sub(rf"\bto the ({'|'.join(_ORDINALS)})(?: power)?\b", power, text, flags=re.I)

    def run(m: re.Match) -> str:
        becomes = " ".join(_read_run(m.group(0).lower().split()))
        if becomes != m.group(0):
            conversions.append(Conversion(m.group(0), becomes))
        return becomes

    text = _RUN.sub(run, text)

    # "3 quarters", "a half", "one third": a count and a denominator.
    def fraction(m: re.Match) -> str:
        count = m.group(1)
        count = "1" if count is None or count.lower() in ("a", "an") else count
        becomes = f"({count}/{_DENOMINATORS[m.group(2).lower()]})"
        conversions.append(Conversion(m.group(0).strip(), becomes))
        return becomes

    denominators = "|".join(sorted(_DENOMINATORS, key=len, reverse=True))
    text = re.sub(rf"(?:\b(\d+|an?)\s+)?\b({denominators})\b", fraction, text, flags=re.I)
    return text


def normalize(text: str) -> Normalized:
    """Run all the steps on one request."""
    conversions: list[Conversion] = []
    corrections: list[Conversion] = []
    for symbol, word in _SYMBOLS.items():
        text = text.replace(symbol, word)
    # Spelling first (milestone 6c), so "30 degress" reaches the degree rule.
    # Number words are never a fix's target or touched by one, and nor are the
    # words the short-form table looks for ("nabla cross" must reach it intact).
    text, fixes = spelling.correct(text, known=_NUMBER_WORDS | lexicon.WORDS)
    corrections += [Conversion(typed, fixed, "spelling") for typed, fixed in fixes]
    # Number words come before units, so "thirty degrees" reaches the degree
    # rule as "30 degrees". Both run before lowercasing, because unit symbols
    # are case sensitive; the number-word rules ignore case themselves.
    text = _number_words(text, conversions)
    # Milestone 7: angle words and lowercase unit shorthand, before units read them.
    text, changes = lexicon.expand_pre(text)
    conversions += [Conversion(t, b) for t, b, ask in changes if not ask]
    corrections += [Conversion(t, b, "short form") for t, b, ask in changes if ask]
    text = _units(text, conversions)
    text = text.lower()
    # A question mark or full stop at the end isn't part of the math.
    text = re.sub(r"[?!.]+\s*$", "", text.strip())
    text = re.sub(r"\s+", " ", text).strip()
    # Short forms last, on the lowercase text, so the classifier and the reader
    # both see "integrate" where I typed "int" (milestone 6b).
    text, changes = lexicon.expand(text)
    conversions += [Conversion(typed, becomes) for typed, becomes, ask in changes if not ask]
    # A rewrite that could be misread asks first, like a spelling fix (milestone 7).
    corrections += [Conversion(typed, becomes, "short form") for typed, becomes, ask in changes if ask]
    return Normalized(text, conversions, corrections)
