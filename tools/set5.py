"""Test set 5a: sentences I type myself, for milestone 6 (noisy typing).

    python tools/set5.py sheet     # write the fill-in sheet (never over one I've typed in)
    python tools/set5.py build     # read my sentences, split them, write the two halves
    python tools/set5.py check     # check every target's canonical sentence still gives its operation

The sheet shows each target as math notation, not as an English sentence, so
the way it's written doesn't steer how I phrase it. I type 3 or 4 sentences
under each target, the way I'd really type them in a hurry.

`build` splits the targets in half at random (seeded, with each intent in
both halves): a development half that may be read while building milestone 6,
and a scored half that's only scored once, at the end. Every sentence of one
target goes to the same half, so the scored half has operations the rules
were never tuned on.
"""

# Each target keeps a canonical sentence of mine that the reader already
# handles. I never show it on the sheet; it's only there so `check` can prove
# the expected operation is spelled exactly as explicit() prints it.

from __future__ import annotations

import argparse
import json
import random
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "sw"))

from mathaccel.agent.phrases import Phrase  # noqa: E402

DATA = ROOT / "sw" / "mathaccel" / "agent" / "data" / "set5"
SHEET = DATA / "set5a_sheet.txt"
DEV = DATA / "phrases_set5a_dev.jsonl"
SCORED = DATA / "phrases_set5a_scored.jsonl"
SEED = 20261125

# (id, what the sheet shows, intent, expected operation, canonical sentence).
# "out_of_scope" must be refused; "ambiguous" must not run or propose anything.
TARGETS = [
    ("T01", "5 ÷ 9", "evaluate", "DIV(5, 9)", "5 divided by 9"),
    ("T02", "√2", "evaluate", "SQRT(2)", "square root of 2"),
    # An fp32 add gives the same bits either way round, so "3 times 4 then add 2" counts too.
    ("T03", "2 + 3·4", "evaluate", "t1 = MUL(3, 4); t2 = ADD(2, t1) | t1 = MUL(3, 4); t2 = ADD(t1, 2)", "2 + 3*4"),
    ("T04", "sin(30°)", "evaluate", "t1 = MUL(30, pi); t2 = DIV(t1, 180); t3 = SIN(t2)", "sine of 30 degrees"),
    ("T05", "ln(10)", "evaluate", "LN(10)", "ln(10)"),
    # "e to the half power" reads "half" as 1/2. DIV(1, 2) is exact in fp32, so
    # both forms give the same bits; that's the only reason a target lists two.
    ("T06", "e^0.5", "evaluate", "EXP(0.5) | t1 = DIV(1, 2); t2 = EXP(t1)", "exp(0.5)"),
    ("T07", "cos(π/3)", "evaluate", "t1 = DIV(pi, 3); t2 = COS(t1)", "cos(pi/3)"),
    ("T08", "4.7 kΩ × 10 mA", "evaluate", "MUL(4700, 0.01)", "4.7 kOhm times 10 mA"),
    ("T09", "7 − 2.5", "evaluate", "SUB(7, 2.5)", "7 - 2.5"),
    ("T10", "atan2(1, 2)", "evaluate", "ATAN2(1, 2)", "atan2(1, 2)"),
    ("T11", "x²·sin(y)  at  x = 1, y = 2", "evaluate", "map_eval(x**2*sin(y), [x, y], at=(1, 2))",
     "x^2 sin(y) at x = 1, y = 2"),
    ("T12", "e^(−x)·cos(x)  at  x = 0.5", "evaluate", "map_eval(exp(-x)*cos(x), [x], at=(0.5))",
     "exp(-x) cos(x) at x = 0.5"),
    ("T13", "x·y·z  at  (1, 2, 3)", "evaluate", "map_eval(x*y*z, [x, y, z], at=(1, 2, 3))", "x*y*z at (1, 2, 3)"),
    ("T14", "x²  at 5 evenly spaced points, x = 0 … 1", "evaluate", "map_eval(x**2, [x], grid=[x=0:1:5])",
     "x^2 for x=0:1:5"),
    ("T15", "1/x²  at  x = 3", "evaluate", "map_eval(x**(-2), [x], at=(3))", "1/x^2 at x = 3"),
    ("T16", "∫₀² x² dx", "integrate", "integrate_nd(x**2, [x=0:2])", "integrate x squared for x from 0 to 2"),
    ("T17", "∫₀^π sin(x) dx", "integrate", "integrate_nd(sin(x), [x=0:pi])", "integrate sin(x) for x from 0 to pi"),
    ("T18", "∫₀¹ e^(−x²) dx", "integrate", "integrate_nd(exp(-x**2), [x=0:1])",
     "integrate e to the minus x squared for x from 0 to 1"),
    ("T19", "∫∫ x·y,  x = 0 … 1,  y = 0 … 2", "integrate", "integrate_nd(x*y, [x=0:1, y=0:2])",
     "integrate x*y for x from 0 to 1 and y from 0 to 2"),
    ("T20", "∫∫ (x² + y²),  x = −1 … 1,  y = −1 … 1", "integrate", "integrate_nd(x**2 + y**2, [x=-1:1, y=-1:1])",
     "integrate x^2 + y^2 for x from -1 to 1 and y from -1 to 1"),
    ("T21", "∫∫∫ x·y·z over the unit cube (each of x, y, z = 0 … 1)", "integrate",
     "integrate_nd(x*y*z, [x=0:1, y=0:1, z=0:1])",
     "integrate x*y*z for x from 0 to 1, y from 0 to 1 and z from 0 to 1"),
    ("T22", "∫₀¹ 1/(1 + x²) dx", "integrate", "integrate_nd(1/(x**2 + 1), [x=0:1])",
     "integrate 1/(1 + x^2) for x from 0 to 1"),
    ("T23", "∫₋₃³ e^(−x²) dx", "integrate", "integrate_nd(exp(-x**2), [x=-3:3])",
     "integrate exp(-x^2) for x from -3 to 3"),
    ("T24", "∮ (−y, x)·dr  around  r(t) = (cos t, sin t),  t = 0 … 2π", "line",
     "line_integral((-y, x), curve=(cos(t), sin(t)), t=0:2*pi)",
     "line integral of (-y, x) along (cos t, sin t) for t from 0 to 2 pi"),
    ("T25", "∫ x·y  along  r(t) = (t, t²),  t = 0 … 1", "line", "line_integral(x*y, curve=(t, t**2), t=0:1)",
     "line integral of x*y along (t, t^2) for t from 0 to 1"),
    ("T26", "flux of F = (x, y, z) through r(u, v) = (sin u cos v, sin u sin v, cos u),  u = 0 … π,  v = 0 … 2π",
     "flux", "surface_flux((x, y, z), surface=(sin(u)*cos(v), sin(u)*sin(v), cos(u)), u=0:pi, v=0:2*pi)",
     "flux of (x, y, z) through the surface (sin(u) cos(v), sin(u) sin(v), cos(u)) for u from 0 to pi "
     "and v from 0 to 2 pi"),
    ("T27", "flux of F = (0, 0, 1) through r(u, v) = (u, v, 0),  u = 0 … 1,  v = 0 … 1", "flux",
     "surface_flux((0, 0, 1), surface=(u, v, 0), u=0:1, v=0:1)",
     "flux of (0, 0, 1) through the surface (u, v, 0) for u from 0 to 1 and v from 0 to 1"),
    ("T28", "flux of F = (0, 0, z) through r(u, v) = (u, v, 1),  u = 0 … 1,  v = 0 … 1", "flux",
     "surface_flux((0, 0, z), surface=(u, v, 1), u=0:1, v=0:1)",
     "flux of (0, 0, z) through the surface (u, v, 1) for u from 0 to 1 and v from 0 to 1"),
    ("T29", "∇(x²·y)  at  (1, 2)", "grad", "grad(x**2*y, [x, y], at=(1, 2))", "gradient of x^2 y at (1, 2)"),
    ("T30", "∇(x·y·z)  at  (1, 2, 3)", "grad", "grad(x*y*z, [x, y, z], at=(1, 2, 3))",
     "gradient of x*y*z at (1, 2, 3)"),
    ("T31", "d/dx x³  at  x = 2", "grad", "grad(x**3, [x], at=(2))", "derivative of x^3 at x = 2"),
    ("T32", "∇·(x, y, z)  at  (1, 2, 3)", "div", "div((x, y, z), [x, y, z], at=(1, 2, 3))",
     "divergence of (x, y, z) at (1, 2, 3)"),
    ("T33", "∇·(x·y, y·z, x·z)  at  (1, 1, 1)", "div", "div((x*y, y*z, x*z), [x, y, z], at=(1, 1, 1))",
     "divergence of (x*y, y*z, x*z) at (1, 1, 1)"),
    ("T34", "∇×(−y, x, 0)  at  (1, 2, 0)", "curl", "curl_at((-y, x, 0), [x, y, z], at=(1, 2, 0))",
     "curl of (-y, x, 0) at (1, 2, 0)"),
    ("T35", "∇×(y·z, x·z, x·y)  at  (1, 1, 1)", "curl", "curl_at((y*z, x*z, x*y), [x, y, z], at=(1, 1, 1))",
     "curl of (y*z, x*z, x*y) at (1, 1, 1)"),
    ("T36", "the x in [0, 1] where cos(x) − x = 0", "root", "root_find(-x + cos(x), x, bracket=x=0:1, method=bisect)",
     "root of cos x - x between 0 and 1"),
    ("T37", "the x in [1, 2] where x² − 2 = 0", "root", "root_find(x**2 - 2, x, bracket=x=1:2, method=bisect)",
     "root of x^2 - 2 between 1 and 2"),
    ("T38", "the x where x³ − 2x − 5 = 0, starting from x = 2", "root",
     "root_find(x**3 - 2*x - 5, x, start=x=2, method=newton)", "root of x^3 - 2x - 5 near 2"),
    ("R01", "(should be refused) ask it to solve, derive, explain or check something for you", "out_of_scope",
     None, "solve problem 3 for me"),
    ("R02", "(should be refused) an integral or a derivative with no limits or point", "out_of_scope",
     None, "integrate x squared"),
    ("A01", "(should not run) a formula with a number stuck to a variable, so it could mean two different "
     "things", "ambiguous", None, "integrate sin x2 for x from 0 to 1"),
    # Decided in 6c: "sin x + 1" reads the textbook way, as sin(x) + 1, and asks
    # first because the brackets are missing. So A02 passes if chat asks or
    # holds back, and fails only if it runs without asking.
    ("A02", "(should ask first) a function with no brackets, where its argument could stop in two different "
     "places", "ask_first", None, "integrate sin x plus 2 from 0 to 1"),
]

# The split was made with A02 in the "ambiguous" group, before the 6c decision.
# Splitting by this group keeps every target in the half it started in.
SPLIT_GROUP = {"ask_first": "ambiguous"}

HEADER = """\
# Test set 5a: type your own sentences
#
# Under each target, write 3 or 4 sentences asking chat for that calculation,
# one per line, each starting with "> ". Type them the way you really would
# in a hurry: short forms, typos, missing words and no punctuation are all
# fine. Please don't copy the notation exactly, and don't try them in chat
# first, since seeing what works would steer what you write.
#
# The targets marked "(should be refused)" or "(should not run)" are things
# chat must not run. Write sentences you think it ought to refuse.
#
# A sentence that would need math it doesn't state (a formula like Ohm's
# law, or a shape like "the unit circle" with no parametrization) starts
# with "> [held] ". It's scored like "(should not run)": nothing may run or
# be proposed, since chat would have to supply that math itself.
#
# Lines starting with "#" are ignored. Leave a "> " line empty to skip it.
"""


def write_sheet() -> None:
    """The fill-in sheet. I never write over one that has sentences in it."""
    if SHEET.exists() and any(line.startswith(">") and line[1:].strip() for line in
                              SHEET.read_text(encoding="utf-8").splitlines()):
        sys.exit(f"{SHEET} already has sentences in it; I won't overwrite it")
    lines = [HEADER]
    for tid, shows, *_ in TARGETS:
        lines += [f"{tid}  {shows}", "> ", "> ", "> ", "> ", ""]
    DATA.mkdir(parents=True, exist_ok=True)
    SHEET.write_bytes("\n".join(lines).encode("utf-8"))
    print(f"wrote {SHEET} with {len(TARGETS)} targets")


HELD = "[held]"


def read_sheet() -> dict[str, list[str]]:
    """Every typed sentence, grouped by target id. A held sentence keeps its "[held]" tag."""
    ids = {t[0] for t in TARGETS}
    typed: dict[str, list[str]] = {tid: [] for tid in ids}
    current = None
    for n, line in enumerate(SHEET.read_text(encoding="utf-8").splitlines(), 1):
        if line.startswith("#") or not line.strip():
            continue
        if line.startswith(">"):
            text = line[1:].strip()
            if text:
                if current is None:
                    sys.exit(f"line {n}: a sentence before the first target")
                typed[current].append(text)
            continue
        head = line.split(maxsplit=1)[0]
        if head not in ids:
            sys.exit(f"line {n}: {head!r} isn't a target id")
        current = head
    return typed


def split_targets() -> dict[str, str]:
    """Target id -> "dev" or "scored": half of each intent's targets each way, seeded."""
    rng = random.Random(SEED)
    by_intent: dict[str, list[str]] = {}
    for tid, _, intent, *_ in TARGETS:
        by_intent.setdefault(SPLIT_GROUP.get(intent, intent), []).append(tid)
    half = {}
    for _intent, ids in sorted(by_intent.items()):
        ids = sorted(ids)
        rng.shuffle(ids)
        # An odd count gives the extra target to the scored half.
        cut = len(ids) // 2
        half |= {tid: "dev" for tid in ids[:cut]} | {tid: "scored" for tid in ids[cut:]}
    return half


def build() -> None:
    """My sentences as Phrase rows, in two files. Only the counts are printed."""
    typed = read_sheet()
    half = split_targets()
    rows = {"dev": [], "scored": []}
    for tid, _, intent, explicit, _ in TARGETS:
        for text in typed[tid]:
            if text.startswith(HELD):
                # It names the target but needs math it doesn't state, so the
                # right outcome is the same as for an ambiguous sentence.
                row = Phrase(text[len(HELD):].strip(), "ambiguous", None, f"set5a: {tid} held", f"set5a-{half[tid]}")
            else:
                row = Phrase(text, intent, explicit, f"set5a: {tid}", f"set5a-{half[tid]}")
            rows[half[tid]].append(row)
    empty = [tid for tid, texts in typed.items() if not texts]
    for name, path in (("dev", DEV), ("scored", SCORED)):
        path.write_bytes("".join(json.dumps(p.as_dict(), sort_keys=True) + "\n" for p in rows[name]).encode("utf-8"))
        print(f"{name}: {len(rows[name])} sentences from {sum(half[t] == name for t in half)} targets -> {path}")
    if empty:
        print(f"targets with no sentences: {', '.join(sorted(empty))}")


def check() -> None:
    """Each canonical sentence still translates to its target's operation (or is held back)."""
    from mathaccel.agent.intent import default_scorer
    from mathaccel.agent.translate import translate

    scorer = default_scorer()
    bad = 0
    for tid, _, intent, explicit, canonical in TARGETS:
        t = translate(canonical, scorer)
        got = t.request.explicit() if t.runnable else None
        if intent in ("ambiguous", "ask_first"):
            # An ambiguous canonical must be held back; an ask-first one may be
            # proposed, but never run without asking.
            ok = got is None or (intent == "ask_first" and t.needs_confirm)
            bad += not ok
            print(f"{'ok ' if ok else 'BAD'} {tid}  " + ("held back" if got is None else f"asks first: {got}"))
            continue
        if intent == "out_of_scope":
            ok = got is None and t.refused
        else:
            # The canonical sentence has to give the first form listed.
            ok = got == explicit.split(" | ")[0] and t.intent.intent == intent
        bad += not ok
        print(f"{'ok ' if ok else 'BAD'} {tid}  {got}" + ("" if ok else f"\n      want {explicit}  ({t.error})"))
    sys.exit(1 if bad else 0)


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    parser.add_argument("action", choices=["sheet", "build", "check"])
    {"sheet": write_sheet, "build": build, "check": check}[parser.parse_args().action]()


if __name__ == "__main__":
    main()
