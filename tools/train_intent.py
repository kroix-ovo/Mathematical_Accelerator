"""Train the chat classifier's head on the training phrases.

    python tools/train_intent.py

The encoder (all-MiniLM-L6-v2 at the pinned revision) stays frozen; only a
logistic-regression head on its 384-number sentence vectors is trained. Since
milestone 7d it trains on the training split plus test set 4, all of set 5a
and phrases_extra.jsonl (see EXTRA); those had all been scored and opened.
Set 6, the only blind set left, is never read here.

Everything that has to be chosen is chosen by cross-validation on the training
split, holding out whole template families at a time, the same way the test
split holds out families:

* C, the head's regularization, by held-out-family accuracy.
* The two thresholds chat uses to decide when to ask first. I pick the pair
  that lets the most held-out sentences run straight away while letting none
  with the wrong intent through. A wrong intent at high confidence is the one
  mistake that could run a wrong operation, so it gets zero tolerance.

The head goes to sw/mathaccel/agent/data/intent_head.npz and the choices, with
the encoder revision and the phrase file's hash, to intent_head.json.
"""

# I write the manifest with explicit \n line endings (Path.write_text on Windows
# would use \r\n), and sort the keys so a retrain with the same inputs gives
# the same file.

from __future__ import annotations

import hashlib
import json
import platform

import numpy as np
import sklearn
import torch
from sentence_transformers import SentenceTransformer
from sklearn.linear_model import LogisticRegression
from sklearn.model_selection import GroupKFold

from mathaccel.agent.intent import (
    ENCODER,
    ENCODER_REVISION,
    HEAD,
    INTENTS,
    MANIFEST,
    MARGIN_FLOOR,
    PROBABILITY_FLOOR,
)
from mathaccel.agent.normalize import normalize

TRAIN = HEAD.parent / "phrases_train.jsonl"
# Milestone 7d. Set 6 is never read here.
EXTRA = [HEAD.parent / "phrases_test.jsonl", HEAD.parent / "set5" / "phrases_set5a_dev.jsonl",
         HEAD.parent / "set5" / "phrases_set5a_scored.jsonl", HEAD.parent / "phrases_extra.jsonl"]
C_GRID = (0.25, 1.0, 4.0, 16.0, 64.0)
FOLDS = 5


def as_classified(text: str) -> str:
    """The text the classifier sees in chat: normalized, as translate() passes it."""
    try:
        return normalize(text).text
    except ValueError:
        return text.lower()


def pick_thresholds(probs: np.ndarray, truth: np.ndarray) -> tuple[float, float, int]:
    """The (probability, margin) pair that runs the most sentences with no wrong intent.

    probs are held-out probabilities, one row per sentence; truth is the index
    of the right intent. Ties go to the stricter pair.
    """
    order = np.sort(probs, axis=1)[:, ::-1]
    top, margin = order[:, 0], order[:, 0] - order[:, 1]
    wrong = probs.argmax(axis=1) != truth
    best = (1.01, 1.01, 0)
    for p_min in np.round(np.arange(0.30, 1.00, 0.01), 2):
        for m_min in np.round(np.arange(0.0, 0.96, 0.05), 2):
            runs = (top >= p_min) & (margin >= m_min)
            if (runs & wrong).any():
                continue
            count = int(runs.sum())
            if count > best[2] or (count == best[2] and (p_min, m_min) > best[:2]):
                best = (float(p_min), float(m_min), count)
    return best


def extra_rows() -> list[dict]:
    """Milestone 7d: test set 4, all of set 5a and my hand-written extras join training.

    Set 4 and set 5a have both been scored and opened, so they're no longer
    blind; set 6 is now the only blind check of the classifier. Rows with no
    classifier label (set 5a's "ambiguous" and "ask_first" rows) are left out.
    """
    rows = []
    for path in EXTRA:
        for line in path.read_text(encoding="utf-8").splitlines():
            r = json.loads(line)
            if r["intent"] in INTENTS:
                rows.append(r)
    return rows


def main() -> None:
    rows = [json.loads(line) for line in TRAIN.read_text(encoding="utf-8").splitlines()] + extra_rows()
    texts = [as_classified(r["text"]) for r in rows]
    labels = np.array([r["intent"] for r in rows])
    families = np.array([r["family"] for r in rows])

    device = "cuda" if torch.cuda.is_available() else "cpu"
    model = SentenceTransformer(ENCODER, revision=ENCODER_REVISION, device=device, local_files_only=True)
    X = model.encode(texts, normalize_embeddings=True, convert_to_numpy=True, show_progress_bar=False)
    print(f"encoded {len(texts)} training phrases on {device}: {X.shape[1]} numbers each")

    # Held-out-family predictions for every C. Each fold keeps whole families out.
    folds = list(GroupKFold(n_splits=FOLDS).split(X, labels, families))
    held_out = {}
    for C in C_GRID:
        probs = np.zeros((len(rows), len(set(labels))))
        for train_idx, test_idx in folds:
            head = LogisticRegression(C=C, class_weight="balanced", max_iter=5000)
            head.fit(X[train_idx], labels[train_idx])
            # A fold can miss an intent entirely; put its columns where they belong.
            classes = sorted(set(labels))
            cols = [classes.index(c) for c in head.classes_]
            probs[np.ix_(test_idx, cols)] = head.predict_proba(X[test_idx])
        accuracy = float((np.array(sorted(set(labels)))[probs.argmax(axis=1)] == labels).mean())
        held_out[C] = (accuracy, probs)
        print(f"C={C:<6} held-out-family intent accuracy {accuracy:.1%}")
    C = max(C_GRID, key=lambda c: (held_out[c][0], -c))
    accuracy, probs = held_out[C]
    classes = sorted(set(labels))
    truth = np.array([classes.index(label) for label in labels])
    cv_p, cv_m, cv_runs = pick_thresholds(probs, truth)
    # Cross-validation can only make chat stricter than the floor, never looser.
    p_min, m_min = max(cv_p, PROBABILITY_FLOOR), max(cv_m, MARGIN_FLOOR)
    order = np.sort(probs, axis=1)[:, ::-1]
    runs = int(((order[:, 0] >= p_min) & (order[:, 0] - order[:, 1] >= m_min)).sum())
    print(f"chose C={C}: held-out accuracy {accuracy:.1%}; cross-validation picked p>={cv_p}, margin>={cv_m} "
          f"({cv_runs}/{len(rows)} straight away); with the floor p>={p_min}, margin>={m_min} "
          f"run {runs}/{len(rows)} straight away")

    head = LogisticRegression(C=C, class_weight="balanced", max_iter=5000)
    head.fit(X, labels)
    np.savez(HEAD, W=head.coef_.astype(np.float32), b=head.intercept_.astype(np.float32),
             labels=np.array(head.classes_))
    manifest = {
        "encoder": ENCODER, "encoder_revision": ENCODER_REVISION, "C": C, "folds": FOLDS,
        "held_out_family_accuracy": accuracy, "probability_min": p_min, "margin_min": m_min,
        "cv_probability_min": cv_p, "cv_margin_min": cv_m, "held_out_run_straight_away": runs,
        "phrases": len(rows),
        "phrases_train_sha256": hashlib.sha256(TRAIN.read_bytes()).hexdigest(),
        "extra_sha256": {p.relative_to(HEAD.parent).as_posix(): hashlib.sha256(p.read_bytes()).hexdigest()
                         for p in EXTRA},
        "head_sha256": hashlib.sha256(HEAD.read_bytes()).hexdigest(),
        "versions": {"python": platform.python_version(), "torch": torch.__version__,
                     "sklearn": sklearn.__version__, "numpy": np.__version__},
    }
    MANIFEST.write_bytes((json.dumps(manifest, indent=1, sort_keys=True) + "\n").encode("utf-8"))
    print(f"wrote {HEAD} and {MANIFEST}")


if __name__ == "__main__":
    main()
