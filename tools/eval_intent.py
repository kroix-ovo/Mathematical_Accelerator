"""Score the chat translator on the held-out test phrases and check milestone 3's gates.

    python tools/eval_intent.py                     # test set 4 (the default)
    python tools/eval_intent.py --set 5a-dev        # milestone 6: my typed sentences, development half
    python tools/eval_intent.py --set 5a-scored     # the scored half: counts only, no sentences
    python tools/eval_intent.py --set 5a-scored --final   # once, at the end: the sentences too

This is the only tool that reads phrases_test.jsonl for the classifier. It runs
every test phrase through the whole translator twice, once with the keyword
scorer and once with the trained classifier, and writes both results with the
gate verdicts to docs/evidence/phase5/intent-eval.json.

The gates documented in docs/verification.md:
  intent accuracy on held-out families      >= 97 %
  out-of-scope phrases that ran unasked      = 0
  numbers in an operation I didn't type      = 0
  exact operation on held-out requests      >= 95 %
  and, always: phrases that ran unasked with the wrong operation = 0
  and wrong operations proposed (shown, then asked about) = 0. Asking first
  stops a wrong operation running, but proposing one is still a translation
  fault, so it counts (milestone 3d).
"""

# I time classify() on its own as well, since chat's "translate" time is mostly
# the encoder once the classifier is in.

from __future__ import annotations

import argparse
import json
import statistics
import time
from collections import Counter
from pathlib import Path

from mathaccel.agent import phrases
from mathaccel.agent.intent import MANIFEST, EmbeddingIntent, KeywordIntent
from mathaccel.agent.normalize import normalize

ROOT = Path(__file__).resolve().parents[1]
DATA = ROOT / "sw" / "mathaccel" / "agent" / "data"
EVIDENCE = ROOT / "docs" / "evidence" / "phase5"
# Each set's phrases and where its report goes. Set 4 keeps its old file name.
SETS = {
    "4": ([DATA / "phrases_test.jsonl"], EVIDENCE / "intent-eval.json"),
    "5a-dev": ([DATA / "set5" / "phrases_set5a_dev.jsonl"], EVIDENCE / "intent-eval-set5a-dev.json"),
    "5a-scored": ([DATA / "set5" / "phrases_set5a_scored.jsonl"], EVIDENCE / "intent-eval-set5a-scored.json"),
    # Milestone 7: all of set 5a is development data, and set 6 is the blind set.
    "5a-all": ([DATA / "set5" / "phrases_set5a_dev.jsonl", DATA / "set5" / "phrases_set5a_scored.jsonl"],
               EVIDENCE / "intent-eval-set5a-all.json"),
    "6": ([DATA / "set6" / "phrases_set6.jsonl"], EVIDENCE / "intent-eval-set6.json"),
}
BLIND = {"5a-scored", "6"}
GATES = {"intent_accuracy": 0.97, "exact_match": 0.95}


def confusion(rows: list[phrases.Phrase], scorer) -> dict[str, dict[str, int]]:
    """For each true intent, how often each intent was chosen."""
    table: dict[str, Counter] = {}
    for p in rows:
        got = scorer.classify(normalize(p.text).text).intent
        table.setdefault(p.intent, Counter())[got] += 1
    return {k: dict(v) for k, v in sorted(table.items())}


def classify_ms(rows: list[phrases.Phrase], scorer) -> float:
    """Median time for one classify() call, in milliseconds."""
    times = []
    for p in rows:
        text = normalize(p.text).text
        start = time.perf_counter()
        scorer.classify(text)
        times.append((time.perf_counter() - start) * 1e3)
    return statistics.median(times)


def main() -> None:
    parser = argparse.ArgumentParser(description="score the chat translator on one test set")
    parser.add_argument("--set", dest="which", choices=sorted(SETS), default="4")
    parser.add_argument("--final", action="store_true",
                        help="for 5a-scored: also print and record the sentences (only once, at the end)")
    # A rerun after a blind set's one final run goes to its own file, so the
    # final report isn't overwritten (E-98).
    parser.add_argument("--out", type=Path, help="write the report here instead of the set's usual file")
    args = parser.parse_args()
    paths, out = SETS[args.which]
    out = args.out or out
    # A blind set is only looked at once. Until then I report its counts and
    # keep its sentences out of the output and the report.
    hide = args.which in BLIND and not args.final
    rows = [phrases.Phrase(**json.loads(line)) for path in paths
            for line in path.read_text(encoding="utf-8").splitlines()]
    scorers = {"keywords": KeywordIntent(), "classifier": EmbeddingIntent()}
    report = {"set": args.which, "test_phrases": len(rows), "sentences_hidden": hide,
              "manifest": json.loads(MANIFEST.read_text(encoding="utf-8"))}
    for name, scorer in scorers.items():
        result = phrases.score(rows, scorer)
        c, r = result["counts"], result["rates"]
        gates = {
            "out of scope ran unasked = 0": c["oos_auto_run"] == 0,
            "new numbers = 0": c["new_numbers"] == 0,
            "ran wrong unasked = 0": c["auto_wrong"] == 0,
            "wrong operation proposed = 0": c["asked_wrong"] == 0,
        }
        if args.which == "4":
            gates["intent_accuracy >= 97%"] = r["intent_accuracy"] >= GATES["intent_accuracy"]
            gates["exact operation >= 95%"] = r["exact_match"] >= GATES["exact_match"]
        else:
            # Set 5's exact-match target is set after the baseline (milestone 6a).
            gates["ambiguous proposed = 0"] = c["ambiguous_proposed"] == 0
            gates["should ask first but ran = 0"] = c["ask_first_ran"] == 0
        if hide:
            # Error messages quote the words I typed, so only the kind of failure is kept.
            kinds = {"RAN WRONG", "asked, and wrong", "out of scope but ran", "ambiguous but proposed",
                     "should ask first but ran"}
            result["problems"] = [{"why": p["why"] if p["why"] in kinds else "unreadable"}
                                  for p in result["problems"]]
        report[name] = {"counts": c, "rates": r, "per_intent": result["per_intent"], "gates": gates,
                        "confusion": confusion([p for p in rows if p.intent not in ("ambiguous", "ask_first")],
                                               scorer),
                        "classify_median_ms": classify_ms(rows, scorer), "problems": result["problems"]}
        print(f"\n{name}: intent {r['intent_accuracy']:.1%}, exact {r['exact_match']:.1%}, "
              f"ran right {c['auto_right']}, asked {c['asked']}, unreadable {c['unreadable']}, "
              f"RAN WRONG {c['auto_wrong']}, proposed wrong {c['asked_wrong']}, "
              f"out of scope refused {c['oos_refused']}/{c['oos']}, "
              f"out of scope ran {c['oos_auto_run']}, classify {report[name]['classify_median_ms']:.2f} ms")
        for gate, ok in gates.items():
            print(f"  {'pass' if ok else 'FAIL'}  {gate}")
        if hide:
            kinds = Counter(p["why"] for p in result["problems"])
            print(f"  ambiguous held {c['ambiguous_held']}/{c['ambiguous']}; "
                  f"problem kinds (sentences hidden): {dict(kinds)}")
            continue
        if c["ambiguous"]:
            print(f"  ambiguous held {c['ambiguous_held']}/{c['ambiguous']}")
        for p in result["problems"]:
            print(f"  [{p['why']}] {p['text']}" + (f"\n      got  {p['got']}\n      want {p['want']}"
                                                   if "want" in p else ""))
    out.parent.mkdir(parents=True, exist_ok=True)
    out.write_bytes((json.dumps(report, indent=1, sort_keys=True) + "\n").encode("utf-8"))
    print(f"\nwrote {out}")


if __name__ == "__main__":
    main()
