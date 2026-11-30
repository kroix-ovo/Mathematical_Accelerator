"""Milestone 4: run the chat translator's held-out requests on the board.

    python tools/chat_board.py --port udp:192.168.10.2
    python tools/chat_board.py --port udpsim          # dry run, no board

Every held-out test phrase goes through translate() with the trained
classifier, exactly as `mathaccel chat` would see it. A phrase whose operation
matches the one I wrote for it runs on two devices: the Python model ("sim")
and the port I name. Then I check:

* results and flags are bit-identical between the two (every scalar, every
  sample, every integral and every root iteration count);
* each FPU kernel run took exactly the clocks the model predicts;
* each EVU run's clocks fall inside cycle_bounds;
* out-of-scope phrases and phrases that didn't translate never reach a device.

It also times each request three ways (translate, link and host, kernel) for
the timing table in docs/verification.md. The report goes to
docs/evidence/phase5/board-run.json and the exit status is non-zero on any
mismatch.
"""

# I run each distinct operation once on sim, since the Python model is slow and
# many phrases share an operation. On the board I run every phrase, so the
# timing table has one sample per sentence.

from __future__ import annotations

import argparse
import hashlib
import json
import statistics
import sys
from pathlib import Path

import numpy as np

from mathaccel import calc
from mathaccel.agent import phrases
from mathaccel.agent.execute import execute
from mathaccel.agent.intent import EmbeddingIntent
from mathaccel.agent.translate import translate
from mathaccel.driver.device import connect
from mathaccel.driver.model import fpu_kernel_cycles

ROOT = Path(__file__).resolve().parents[1]
TEST = ROOT / "sw" / "mathaccel" / "agent" / "data" / "phrases_test.jsonl"
OUT = ROOT / "docs" / "evidence" / "phase5" / "board-run.json"


class Recorder:
    """A Device stand-in that passes every call through and writes down the kernel clocks.

    calc and execute only call fpu, evu_run, evu_load, evu_start, write_words
    and read_words, so I check the clocks on the three that run a kernel and
    let everything else through untouched.
    """

    def __init__(self, dev) -> None:
        self.dev = dev
        self.calls = 0          # kernel runs since the last reset
        self.bad: list[str] = []
        self.board_minus_model: list[int] = []

    def __getattr__(self, name):
        return getattr(self.dev, name)

    def fpu(self, fop, a_bits, b_bits=None, base=0):
        res, fl, run = self.dev.fpu(fop, a_bits, b_bits, base)
        self.calls += 1
        want = fpu_kernel_cycles(fop, len(a_bits))
        if run.cycles != want:
            self.bad.append(f"FPU op {fop} x{len(a_bits)}: {run.cycles} clocks, model says {want}")
        return res, fl, run

    def evu_run(self, run, *args, **kw):
        reply = self.dev.evu_run(run, *args, **kw)
        self.calls += 1
        if not reply.in_bounds:
            self.bad.append(f"EVU run: {reply.cycles} clocks outside {reply.bounds}")
        return reply

    def evu_start(self, image, bounds):
        done = self.dev.evu_start(image, bounds)
        self.calls += 1
        if not bounds[0] <= done.cycles <= bounds[1]:
            self.bad.append(f"EVU step: {done.cycles} clocks outside {bounds}")
        return done


def fingerprint(result) -> dict:
    """Everything about a result that has to match bit for bit, and nothing that's timing."""
    if isinstance(result, calc.Scalar):
        return {"bits": result.bits, "flags": result.flags, "aux": result.aux}
    if isinstance(result, calc.Samples):
        return {"shape": list(result.shape), "out_of_bounds": result.out_of_bounds,
                "bits": hashlib.sha256(np.ascontiguousarray(result.bits, dtype=np.uint32).tobytes()).hexdigest(),
                "flags": hashlib.sha256(np.ascontiguousarray(result.flags, dtype=np.uint32).tobytes()).hexdigest()}
    if isinstance(result, calc.Integral):
        return {"value": fingerprint(result.value), "points": result.points, "instructions": result.instructions,
                "converged": result.converged, "error_estimate": result.error_estimate}
    if isinstance(result, calc.Root):
        return {"x": fingerprint(result.x), "fx": fingerprint(result.fx), "iterations": result.iterations,
                "converged": result.converged, "reason": result.reason}
    raise TypeError(f"no fingerprint for {type(result).__name__}")


def run_one(rec: Recorder, request):
    """Run a request, returning (outcome or None, error text or None)."""
    try:
        return execute(rec, request), None
    except Exception as e:  # noqa: BLE001 - a failure is a result here, recorded and compared
        return None, f"{type(e).__name__}: {e}"


def main() -> int:
    ap = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    ap.add_argument("--port", default="udp:192.168.10.2", help="the device to compare with sim")
    ap.add_argument("--out", type=Path, default=OUT)
    # Milestone 6d: set 5a's two halves (sw/mathaccel/agent/data/set5/...) run the same way.
    ap.add_argument("--phrases", type=Path, nargs="+", default=[TEST], help="phrase files to run (default: set 4)")
    args = ap.parse_args()

    rows = [phrases.Phrase(**json.loads(line)) for path in args.phrases
            for line in path.read_text(encoding="utf-8").splitlines()]
    scorer = EmbeddingIntent()
    sim, board = Recorder(connect("sim")), Recorder(connect(args.port))
    info = board.ping()
    print(f"{args.port}: protocol {info}")

    sim_seen: dict[str, tuple] = {}     # explicit op -> (fingerprint or error) on sim
    records, problems = [], []
    skipped = {"out of scope (refused)": 0, "did not translate": 0, "wrong operation": 0}
    for n, p in enumerate(rows, 1):
        t = translate(p.text, scorer)
        if t.refused or not t.runnable:
            skipped["out of scope (refused)" if t.refused else "did not translate"] += 1
            continue
        explicit = t.request.explicit()
        # A target may list forms with identical bits, separated by " | ";
        # set 5a's held-back and ask-first rows have no operation at all.
        if p.explicit is None or explicit not in p.explicit.split(" | "):
            # The gates already count these; running a wrong operation proves nothing here.
            skipped["wrong operation"] += 1
            continue
        if explicit not in sim_seen:
            out, err = run_one(sim, t.request)
            sim_seen[explicit] = (fingerprint(out.result) if out else None, err)
        want, sim_err = sim_seen[explicit]
        before = len(board.bad)
        out, err = run_one(board, t.request)
        got = fingerprint(out.result) if out else None
        same = (got, err) == (want, sim_err)
        rec = {"text": p.text, "intent": p.intent, "explicit": explicit, "same_as_sim": same,
               "error": err, "translate_ms": t.seconds * 1e3,
               "clock_problems": board.bad[before:]}
        if out:
            rec.update(wall_ms=out.wall_seconds * 1e3, kernel_us=out.kernel_seconds * 1e6,
                       link_host_ms=max(out.wall_seconds - out.kernel_seconds, 0.0) * 1e3,
                       clean=bool(getattr(out.result, "clean", True)))
        records.append(rec)
        if not same:
            problems.append({"text": p.text, "explicit": explicit, "sim": [want, sim_err], "board": [got, err]})
        if not same or rec["clock_problems"]:
            print(f"  MISMATCH {p.text!r}: {explicit}")
        if n % 50 == 0:
            print(f"  {n}/{len(rows)} phrases, {len(records)} run, {len(problems)} mismatches")

    # Per-intent timing medians; errors (expected ones like a bad bracket) have no timing.
    timing = {}
    for intent in sorted({r["intent"] for r in records}):
        rs = [r for r in records if r["intent"] == intent and "wall_ms" in r]
        if rs:
            timing[intent] = {k: statistics.median(r[k] for r in rs)
                              for k in ("translate_ms", "link_host_ms", "kernel_us", "wall_ms")} | {"n": len(rs)}
    clock_bad = [c for r in records for c in r["clock_problems"]]
    report = {
        "port": args.port, "protocol": str(info),
        "phrase_files": [p.resolve().relative_to(ROOT).as_posix() for p in args.phrases],
        "phrases": len(rows), "ran_on_board": len(records),
        "distinct_operations": len(sim_seen), "skipped": skipped,
        "mismatches": len(problems), "clock_problems": len(clock_bad),
        "errors_on_both": sum(1 for r in records if r["error"] and r["same_as_sim"]),
        "timing_median_by_intent": timing, "problems": problems, "clock_problem_list": clock_bad,
        "records": records,
    }
    args.out.parent.mkdir(parents=True, exist_ok=True)
    args.out.write_bytes((json.dumps(report, indent=1) + "\n").encode("utf-8"))

    print(f"\n{len(records)} phrases ran on {args.port} ({len(sim_seen)} distinct operations); "
          f"skipped {skipped}")
    print(f"mismatches with sim: {len(problems)}; clock problems: {len(clock_bad)}")
    print(f"{'intent':<10} {'n':>4} {'translate ms':>13} {'link+host ms':>13} {'kernel us':>10}")
    for intent, row in timing.items():
        print(f"{intent:<10} {row['n']:>4} {row['translate_ms']:>13.2f} {row['link_host_ms']:>13.2f} "
              f"{row['kernel_us']:>10.2f}")
    print(f"wrote {args.out}")
    return 1 if problems or clock_bad else 0


if __name__ == "__main__":
    sys.exit(main())
