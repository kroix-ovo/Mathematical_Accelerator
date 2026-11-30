"""Write the phase 5 phrase sets and score the current translator on them.

    python tools/gen_phrases.py              # write the two .jsonl files
    python tools/gen_phrases.py --score      # also score translate() on both splits

The files go to sw/mathaccel/agent/data/. --score writes a summary to
docs/evidence/phase5/ and prints every phrase the translator got wrong or
couldn't read, so I can see which wordings the rules still miss.
"""

# I write with explicit \n line endings, because Path.write_text on Windows
# turns them into \r\n and the files would change with every regeneration.

from __future__ import annotations

import argparse
import hashlib
import json
from collections import Counter
from pathlib import Path

from mathaccel.agent import phrases

ROOT = Path(__file__).resolve().parents[1]
DATA = ROOT / "sw" / "mathaccel" / "agent" / "data"
EVIDENCE = ROOT / "docs" / "evidence" / "phase5"


def write_lines(path: Path, lines: list[str]) -> str:
    """Write LF-terminated lines and return the file's SHA-256."""
    data = ("\n".join(lines) + "\n").encode("utf-8")
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_bytes(data)
    return hashlib.sha256(data).hexdigest()


def main() -> None:
    ap = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    ap.add_argument("--seed", type=int, default=20261111)
    ap.add_argument("--score", action="store_true", help="score the current translator on both splits")
    args = ap.parse_args()

    rows = phrases.generate(args.seed)
    hashes = {}
    for split in ("train", "test"):
        lines = [json.dumps(p.as_dict(), sort_keys=True) for p in rows if p.split == split]
        hashes[split] = write_lines(DATA / f"phrases_{split}.jsonl", lines)
        per_intent = Counter(p.intent for p in rows if p.split == split)
        families = len({p.family for p in rows if p.split == split})
        print(f"{split}: {len(lines)} phrases in {families} families  " +
              ", ".join(f"{k} {v}" for k, v in sorted(per_intent.items())))
        print(f"  sha256 {hashes[split]}")

    if not args.score:
        return
    summary = {"seed": args.seed, "files": hashes, "scorer": "keywords (milestone 1)"}
    for split in ("train", "test"):
        result = phrases.score([p for p in rows if p.split == split])
        summary[split] = {k: v for k, v in result.items() if k != "problems"}
        summary[split]["problems"] = result["problems"]
        c, r = result["counts"], result["rates"]
        print(f"\n{split}: intent {r['intent_accuracy']:.1%}, exact {r['exact_match']:.1%}, "
              f"ran right {c['auto_right']}, asked {c['asked']}, unreadable {c['unreadable']}, "
              f"RAN WRONG {c['auto_wrong']}, out of scope refused {c['oos_refused']}/{c['oos']}, "
              f"out of scope ran {c['oos_auto_run']}, new numbers {c['new_numbers']}")
        for p in result["problems"]:
            print(f"  [{p['why']}] {p['text']}" + (f"\n      got  {p['got']}\n      want {p['want']}"
                                                   if "want" in p else ""))
    text = json.dumps(summary, indent=1, sort_keys=True).splitlines()
    write_lines(EVIDENCE / "phrases-baseline.json", text)
    print(f"\nwrote {EVIDENCE / 'phrases-baseline.json'}")


if __name__ == "__main__":
    main()
