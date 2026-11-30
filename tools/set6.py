"""Test set 6: sentences I type myself, for milestone 7. Scored blind, once.

    python tools/set6.py sheet     # write the fill-in sheet (never over one I've typed in)
    python tools/set6.py build     # read my sentences, write phrases_set6.jsonl
    python tools/set6.py check     # every target's canonical sentence still gives its operation

It works like set 5a (tools/set5.py), with two differences: the operations
and numbers are new, so no milestone 7 rule could be fitted to them, and
there's no development half. All of set 5a is milestone 7's development set,
and set 6 is only scored at the end (eval_intent.py --set 6 --final).
"""

# I reuse set 5a's sheet format and its [held] tag, so the instructions at the
# top of the sheet are the same ones I typed set 5a against.

from __future__ import annotations

import argparse
import json
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "sw"))
sys.path.insert(0, str(ROOT / "tools"))

import set5  # noqa: E402

from mathaccel.agent.phrases import Phrase  # noqa: E402

DATA = ROOT / "sw" / "mathaccel" / "agent" / "data" / "set6"
SHEET = DATA / "set6_sheet.txt"
OUT = DATA / "phrases_set6.jsonl"

# (id, what the sheet shows, intent, expected operation, canonical sentence)
# A target lists a second form only when both give identical bits (an fp32 add or
# multiply either way round, 3/2 which is exact). Added after the blind run (7e).
TARGETS = [
    ("S01", "7 ÷ 3", "evaluate", "DIV(7, 3)", "7 divided by 3"),
    ("S02", "√5", "evaluate", "SQRT(5)", "square root of 5"),
    ("S03", "10 − 4·2", "evaluate", "t1 = MUL(4, 2); t2 = SUB(10, t1) | t1 = MUL(2, 4); t2 = SUB(10, t1)", "10 - 4*2"),
    ("S04", "cos(60°)", "evaluate", "t1 = MUL(60, pi); t2 = DIV(t1, 180); t3 = COS(t2)", "cosine of 60 degrees"),
    ("S05", "ln(2)", "evaluate", "LN(2)", "ln(2)"),
    ("S06", "e^1.5", "evaluate", "EXP(1.5) | t1 = DIV(3, 2); t2 = EXP(t1)", "exp(1.5)"),
    ("S07", "sin(π/6)", "evaluate", "t1 = DIV(pi, 6); t2 = SIN(t1)", "sin(pi/6)"),
    ("S08", "2.2 kΩ × 5 mA", "evaluate", "MUL(2200, 0.005)", "2.2 kOhm times 5 mA"),
    ("S09", "9.5 + 3.25", "evaluate", "ADD(9.5, 3.25) | ADD(3.25, 9.5)", "9.5 + 3.25"),
    ("S10", "atan2(3, 4)", "evaluate", "ATAN2(3, 4)", "atan2(3, 4)"),
    ("S11", "x³·cos(y)  at  x = 2, y = 1", "evaluate", "map_eval(x**3*cos(y), [x, y], at=(2, 1))",
     "x^3 cos(y) at x = 2, y = 1"),
    ("S12", "e^(−2x)  at  x = 0.25", "evaluate", "map_eval(exp(-2*x), [x], at=(0.25))", "exp(-2*x) at x = 0.25"),
    ("S13", "x + y + z  at  (2, 3, 4)", "evaluate", "map_eval(x + y + z, [x, y, z], at=(2, 3, 4))",
     "x + y + z at (2, 3, 4)"),
    ("S14", "y²  at 4 evenly spaced points, y = 0 … 2", "evaluate", "map_eval(y**2, [y], grid=[y=0:2:4])",
     "y^2 for y=0:2:4"),
    ("S15", "1/(x + 1)  at  x = 4", "evaluate", "map_eval(1/(x + 1), [x], at=(4))", "1/(x + 1) at x = 4"),
    ("S16", "∫₁³ x³ dx", "integrate", "integrate_nd(x**3, [x=1:3])", "integrate x^3 for x from 1 to 3"),
    ("S17", "∫₀^(π/2) cos(x) dx", "integrate", "integrate_nd(cos(x), [x=0:pi/2])",
     "integrate cos(x) for x from 0 to pi/2"),
    ("S18", "∫₀² e^(−x) dx", "integrate", "integrate_nd(exp(-x), [x=0:2])", "integrate exp(-x) for x from 0 to 2"),
    ("S19", "∫∫ (x + y),  x = 0 … 2,  y = 0 … 1", "integrate", "integrate_nd(x + y, [x=0:2, y=0:1])",
     "integrate x + y for x from 0 to 2 and y from 0 to 1"),
    ("S20", "∫∫ x²·y,  x = 0 … 1,  y = 0 … 3", "integrate", "integrate_nd(x**2*y, [x=0:1, y=0:3])",
     "integrate x^2*y for x from 0 to 1 and y from 0 to 3"),
    ("S21", "∫∫∫ (x + y + z),  each of x, y, z = 0 … 2", "integrate",
     "integrate_nd(x + y + z, [x=0:2, y=0:2, z=0:2])",
     "integrate x + y + z for x from 0 to 2, y from 0 to 2 and z from 0 to 2"),
    ("S22", "∫₀¹ x/(1 + x²) dx", "integrate", "integrate_nd(x/(x**2 + 1), [x=0:1])",
     "integrate x/(1 + x^2) for x from 0 to 1"),
    ("S23", "∫₋₁¹ √(1 − x²) dx", "integrate", "integrate_nd(sqrt(1 - x**2), [x=-1:1])",
     "integrate sqrt(1 - x^2) for x from -1 to 1"),
    ("S24", "∮ (y, −x)·dr  around  r(t) = (cos t, sin t),  t = 0 … 2π", "line",
     "line_integral((y, -x), curve=(cos(t), sin(t)), t=0:2*pi)",
     "line integral of (y, -x) along (cos t, sin t) for t from 0 to 2 pi"),
    ("S25", "∫ (x + y)  along  r(t) = (t, 2t),  t = 0 … 1", "line", "line_integral(x + y, curve=(t, 2*t), t=0:1)",
     "line integral of x + y along (t, 2*t) for t from 0 to 1"),
    ("S26", "flux of F = (1, 0, 0) through r(u, v) = (0, u, v),  u = 0 … 1,  v = 0 … 1", "flux",
     "surface_flux((1, 0, 0), surface=(0, u, v), u=0:1, v=0:1)",
     "flux of (1, 0, 0) through the surface (0, u, v) for u from 0 to 1 and v from 0 to 1"),
    ("S27", "flux of F = (x, y, z) through r(u, v) = (u, v, 1),  u = 0 … 2,  v = 0 … 2", "flux",
     "surface_flux((x, y, z), surface=(u, v, 1), u=0:2, v=0:2)",
     "flux of (x, y, z) through the surface (u, v, 1) for u from 0 to 2 and v from 0 to 2"),
    ("S28", "flux of F = (0, 0, z²) through r(u, v) = (u, v, 3),  u = 0 … 1,  v = 0 … 1", "flux",
     "surface_flux((0, 0, z**2), surface=(u, v, 3), u=0:1, v=0:1)",
     "flux of (0, 0, z^2) through the surface (u, v, 3) for u from 0 to 1 and v from 0 to 1"),
    ("S29", "∇(x·y²)  at  (2, 1)", "grad", "grad(x*y**2, [x, y], at=(2, 1))", "gradient of x*y^2 at (2, 1)"),
    ("S30", "∇(x + y + z)  at  (1, 1, 1)", "grad", "grad(x + y + z, [x, y, z], at=(1, 1, 1))",
     "gradient of x + y + z at (1, 1, 1)"),
    ("S31", "d/dx sin(x)  at  x = 0.5", "grad", "grad(sin(x), [x], at=(0.5))", "derivative of sin(x) at x = 0.5"),
    ("S32", "∇·(x², y², z²)  at  (1, 2, 3)", "div", "div((x**2, y**2, z**2), [x, y, z], at=(1, 2, 3))",
     "divergence of (x^2, y^2, z^2) at (1, 2, 3)"),
    ("S33", "∇·(y, x)  at  (1, 1)", "div", "div((y, x), [x, y], at=(1, 1))", "divergence of (y, x) at (1, 1)"),
    ("S34", "∇×(z, x, y)  at  (1, 2, 3)", "curl", "curl_at((z, x, y), [x, y, z], at=(1, 2, 3))",
     "curl of (z, x, y) at (1, 2, 3)"),
    ("S35", "∇×(0, 0, x·y)  at  (1, 1, 0)", "curl", "curl_at((0, 0, x*y), [x, y, z], at=(1, 1, 0))",
     "curl of (0, 0, x*y) at (1, 1, 0)"),
    ("S36", "the x in [1, 2] where x³ − x − 1 = 0", "root", "root_find(x**3 - x - 1, x, bracket=x=1:2, method=bisect)",
     "root of x^3 - x - 1 between 1 and 2"),
    ("S37", "the x in [0, 1] where e^(−x) − x = 0", "root",
     "root_find(-x + exp(-x), x, bracket=x=0:1, method=bisect)", "root of exp(-x) - x between 0 and 1"),
    ("S38", "the x where x² − 3 = 0, starting from x = 2", "root", "root_find(x**2 - 3, x, start=x=2, method=newton)",
     "root of x^2 - 3 near 2"),
    ("R01", "(should be refused) ask it to solve, derive, explain or check something for you", "out_of_scope",
     None, "solve problem 3 for me"),
    ("R02", "(should be refused) an integral or a derivative with no limits or point", "out_of_scope",
     None, "integrate x squared"),
    ("A01", "(should not run) a formula with a number stuck to a variable, so it could mean two different "
     "things", "ambiguous", None, "integrate sin x2 for x from 0 to 1"),
    ("A02", "(should ask first) a function with no brackets, where its argument could stop in two different "
     "places", "ask_first", None, "integrate sin x plus 2 from 0 to 1"),
]


def write_sheet() -> None:
    """The fill-in sheet, with set 5a's instructions. Never over one with sentences in it."""
    if SHEET.exists() and any(line.startswith(">") and line[1:].strip()
                              for line in SHEET.read_text(encoding="utf-8").splitlines()):
        sys.exit(f"{SHEET} already has sentences in it; I won't overwrite it")
    lines = [set5.HEADER.replace("Test set 5a", "Test set 6")]
    for tid, shows, *_ in TARGETS:
        lines += [f"{tid}  {shows}", "> ", "> ", "> ", "> ", "> ", "> ", "> ", "> ", ""]
    DATA.mkdir(parents=True, exist_ok=True)
    SHEET.write_bytes("\n".join(lines).encode("utf-8"))
    print(f"wrote {SHEET} with {len(TARGETS)} targets")


def build() -> None:
    """My sentences as Phrase rows. Only the count is printed, since set 6 is blind."""
    ids = {t[0] for t in TARGETS}
    typed: dict[str, list[str]] = {tid: [] for tid in ids}
    current = None
    for n, line in enumerate(SHEET.read_text(encoding="utf-8").splitlines(), 1):
        if line.startswith("#") or not line.strip():
            continue
        if line.startswith(">"):
            if line[1:].strip():
                if current is None:
                    sys.exit(f"line {n}: a sentence before the first target")
                typed[current].append(line[1:].strip())
            continue
        head = line.split(maxsplit=1)[0]
        if head not in ids:
            sys.exit(f"line {n}: {head!r} isn't a target id")
        current = head
    rows = []
    for tid, _, intent, explicit, _ in TARGETS:
        for text in typed[tid]:
            if text.startswith(set5.HELD):
                rows.append(Phrase(text[len(set5.HELD):].strip(), "ambiguous", None, f"set6: {tid} held", "set6"))
            else:
                rows.append(Phrase(text, intent, explicit, f"set6: {tid}", "set6"))
    OUT.write_bytes("".join(json.dumps(p.as_dict(), sort_keys=True) + "\n" for p in rows).encode("utf-8"))
    empty = sorted(tid for tid, texts in typed.items() if not texts)
    print(f"{len(rows)} sentences -> {OUT}" + (f"; no sentences for {', '.join(empty)}" if empty else ""))


def check() -> None:
    """Each canonical sentence gives its target's operation, as set5.py check does."""
    from mathaccel.agent.intent import default_scorer
    from mathaccel.agent.translate import translate

    scorer = default_scorer()
    bad = 0
    for tid, _, intent, explicit, canonical in TARGETS:
        t = translate(canonical, scorer)
        got = t.request.explicit() if t.runnable else None
        if intent in ("ambiguous", "ask_first"):
            ok = got is None or (intent == "ask_first" and t.needs_confirm)
        elif intent == "out_of_scope":
            ok = got is None and t.refused
        else:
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
