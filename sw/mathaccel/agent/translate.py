"""Join the steps: normalize, score the intent, read the operands, check, decide.

translate() never runs anything. It returns a Translation holding either an
explicit Request, a refusal, or the reason it couldn't read the sentence, plus
the list of reasons to ask before running. An empty list means it's safe to run
straight away.
"""

# I keep every check here rather than in the reader, so there's one place that
# says when chat may run a request on its own.

from __future__ import annotations

import re
import time
from dataclasses import dataclass, field

import sympy as sp

from mathaccel.agent import normalize as norm
from mathaccel.agent import spoken_math
from mathaccel.agent.intent import MARGIN_FLOOR, PROBABILITY_FLOOR, IntentScore, KeywordIntent, default_scorer
from mathaccel.agent.request import Request
from mathaccel.agent.syntax import SyntaxRequestError
from mathaccel.compiler.evu_isa import EvuError

# Below either of these, chat shows the operation and waits for Enter. The
# classifier can only make them stricter (intent.py); these are also its floor.
PROBABILITY_MIN = PROBABILITY_FLOOR
MARGIN_MIN = MARGIN_FLOOR

# Why an operation with nothing to compute at is refused, and what to add. An
# integral with no limits is an antiderivative and a derivative with no point is
# a formula, and finding either is my work, not the board's. The refusal stands;
# this only says what was missing, instead of making it sound like I asked for
# something forbidden.
MISSING = {
    "integrate": "I only integrate between limits; with no limits the answer is an antiderivative, and finding "
                 "that is your work. Add the limits, like 'integrate x squared for x from 0 to 2'.",
    "grad": "I only evaluate a derivative or gradient at a point or on a grid; as a formula it's your work. "
            "Add a point, like 'gradient of x^2 y at (1, 2)'.",
    "div": "I only evaluate a divergence at a point or on a grid; as a formula it's your work. "
           "Add a point, like 'divergence of (x y, y z, z x) at (1, 2, 3)'.",
    "curl": "I only evaluate a curl at a point or on a grid; as a formula it's your work. "
            "Add a point, like 'curl of (-y, x, 0) at (1, 2, 0)'.",
    "line": "I only compute a line integral along a curve with a parameter range, like "
            "'line integral of (-y, x) along (cos t, sin t) for t from 0 to 2 pi'.",
    "flux": "I only compute a flux through a surface with two parameter ranges, like "
            "'flux of (x, y, z) through (u, v, 0) for u from 0 to 1 and v from 0 to 1'.",
}
_KEYWORDS = KeywordIntent()

_NUMBER = re.compile(r"(?<![a-z_])(?:\d+(?:\.\d*)?|\.\d+)(?:e[-+]?\d+)?")


@dataclass
class Translation:
    """What one sentence turned into, and whether it may run on its own."""
    typed: str
    normalized: norm.Normalized | None = None
    intent: IntentScore | None = None
    request: Request | None = None
    error: str | None = None
    refused: bool = False
    reasons: list[str] = field(default_factory=list)
    seconds: float = 0.0
    slots_used: list[str] = field(default_factory=list)
    # For a refusal: what was missing, when the words name an operation I do run.
    hint: str | None = None

    @property
    def runnable(self) -> bool:
        return self.request is not None and self.error is None and not self.refused

    @property
    def needs_confirm(self) -> bool:
        return self.runnable and bool(self.reasons)


def _close(a: float, b: float) -> bool:
    return abs(a - b) <= 1e-12 * max(1.0, abs(a), abs(b))


def new_numbers(atoms: list[sp.Expr], math_texts: list[str]) -> list[str]:
    """Numbers in the operation that weren't in the text I typed.

    A -1 that negates, and the 1/2 of a square root, come from words ("minus",
    "square root"), so they're allowed. Every other number has to appear in the
    text the parser read, after units and number words became digits. I compare
    sizes only: the parser folds "- 3" into the number -3, and a sign can only
    come from a minus I typed.
    """
    typed = [float(n) for t in math_texts for n in _NUMBER.findall(t)]
    has_sqrt = any("sqrt" in t for t in math_texts)
    extra = []
    for atom in atoms:
        value = abs(float(atom))
        if value == 1 and atom < 0 or (has_sqrt and value == 0.5):
            continue
        if not any(_close(value, t) for t in typed):
            extra.append(str(atom))
    return extra


def translate(text: str, scorer=None) -> Translation:
    """Turn one typed sentence into a Translation. Nothing runs here."""
    start = time.perf_counter()
    result = Translation(text)
    scorer = scorer or default_scorer()
    try:
        result.normalized = norm.normalize(text)
        result.intent = scorer.classify(result.normalized.text)
        if result.intent.intent == "out_of_scope":
            # A request for a solution or an explanation is refused outright.
            result.refused = True
            # When the keywords alone name an operation I run, the classifier
            # most likely refused because the limits or the point are missing.
            # A request the keyword refusal rule caught ("solve ...") gets no hint.
            named = _KEYWORDS.classify(result.normalized.text).intent
            result.hint = MISSING.get(named)
            return result
        request, reader = spoken_math.read(result.intent.intent, result.normalized.text)
        result.request = request
        result.slots_used = reader.math_texts
        # Lowering a constant can fail (a lone number has nothing to compute),
        # so I build the explicit line now, while I can still report it.
        request.explicit()
        extra = new_numbers(reader.atoms, reader.math_texts)
        if extra:
            # Never expected: it would mean a step made up a number.
            raise spoken_math.ReadError(f"the operation has numbers I didn't type: {', '.join(extra)}")
        result.reasons = _reasons(result, reader, scorer)
    except (norm.UnitError, spoken_math.ReadError, SyntaxRequestError, EvuError, ValueError, TypeError) as e:
        result.request = None
        result.error = str(e)
    finally:
        result.seconds = time.perf_counter() - start
    return result


def _reasons(result: Translation, reader: spoken_math.Reader, scorer) -> list[str]:
    """Everything that makes me want to look before it runs."""
    reasons = []
    score = result.intent
    # The classifier carries thresholds picked by cross-validation in
    # tools/train_intent.py; the keyword scorer uses the defaults above.
    p_min = getattr(scorer, "probability_min", PROBABILITY_MIN)
    m_min = getattr(scorer, "margin_min", MARGIN_MIN)
    if score.probability < p_min or score.margin < m_min:
        reasons.append(f"not sure of the operation: {score}")
    if score.keywords_say:
        reasons.append(f"the words suggest {score.keywords_say}, the classifier chose {score.intent}")
    if reader.ignored:
        reasons.append(f"I left out words I don't know: {', '.join(reader.ignored)}")
    reasons += [f"no parentheses after {call!r}; check how it was grouped" for call in reader.ambiguous]
    reasons += result.request.notes
    reasons += [f"unit shorthand: {c}" for c in result.normalized.unit_conversions
                if c.note.startswith(norm.SHORTHAND)]
    # A spelling fix is my reading of a typo, so it always asks (milestone 6c).
    reasons += [f"read {c.typed!r} as {c.becomes!r}" for c in result.normalized.corrections]
    return reasons
