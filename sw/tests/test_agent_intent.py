"""The milestone 3 classifier: its files, its refusal rule, and the safety numbers.

These need PyTorch, sentence-transformers and the cached encoder, so they're
skipped where those aren't installed (pip install -e '.[chat]', then
tools/train_intent.py downloads nothing: the encoder has to be in the
Hugging Face cache already). The accuracy gates themselves are measured by
tools/eval_intent.py and recorded in docs/evidence/phase5/intent-eval.json;
here I only check what must always hold.
"""

# I load the classifier once for the module, since the encoder takes a few
# seconds to start.

from __future__ import annotations

import hashlib
import json

import numpy as np
import pytest

from mathaccel.agent import intent, phrases
from mathaccel.agent.translate import translate

try:
    _scorer = intent.EmbeddingIntent()
except Exception as e:  # noqa: BLE001 - any missing piece means the classifier can't run here
    _scorer = None
    _why = f"classifier unavailable: {type(e).__name__}: {e}"

pytestmark = pytest.mark.skipif(_scorer is None, reason=_why if _scorer is None else "")


def test_head_matches_its_manifest():
    info = json.loads(intent.MANIFEST.read_text(encoding="utf-8"))
    assert info["encoder_revision"] == intent.ENCODER_REVISION
    assert info["head_sha256"] == hashlib.sha256(intent.HEAD.read_bytes()).hexdigest()
    train = intent.DATA / "phrases_train.jsonl"
    assert info["phrases_train_sha256"] == hashlib.sha256(train.read_bytes()).hexdigest(), \
        "the phrases changed since training; rerun tools/train_intent.py"
    # Milestone 7d: test set 4, set 5a and the extras are training data too.
    for name, sha in info["extra_sha256"].items():
        assert sha == hashlib.sha256((intent.DATA / name).read_bytes()).hexdigest(), \
            f"{name} changed since training; rerun tools/train_intent.py"
    assert "set6/phrases_set6.jsonl" not in info["extra_sha256"], "set 6 is the blind set; it must not be trained on"
    assert set(_scorer.labels) == set(intent.INTENTS)
    assert _scorer.W.shape == (len(intent.INTENTS), 384)


def test_probabilities_are_a_distribution():
    p = _scorer.probabilities(_scorer.embed(["integrate x for x from 0 to 1", "5 divided by 9"]))
    assert np.allclose(p.sum(axis=1), 1.0) and (p >= 0).all()


@pytest.mark.parametrize("text, want", [
    ("integrate x squared for x from 0 to 1", "integrate"),
    ("5 divided by 9", "evaluate"),
    ("curl of (-y, x, 0) at (1, 2, 0)", "curl"),
    ("root of cos x - x between 0 and 1", "root"),
])
def test_plain_requests(text, want):
    assert _scorer.classify(text).intent == want


def test_keyword_refusal_cannot_be_overruled():
    # Even a sentence that's mostly a clear integral is refused if it asks for a solution.
    score = _scorer.classify("solve the integral of x squared for x from 0 to 1")
    assert score.intent == "out_of_scope" and "refusal rule" in score.source


@pytest.mark.parametrize("text, word", [("integral of x^2", "limits"), ("integrate x squared", "limits"),
                                        ("derivative of x squared", "point")])
def test_missing_limits_are_refused_with_a_hint(text, word):
    # The classifier refuses these (an antiderivative or a derivative as a
    # formula is my work), and the message says what to add instead.
    t = translate(text, _scorer)
    assert t.refused and t.request is None and word in t.hint


def test_translate_uses_the_classifiers_thresholds():
    t = translate("integrate x squared for x from 0 to 1", _scorer)
    assert t.intent.source == "classifier" and t.runnable


def test_thresholds_never_go_below_the_floor():
    # Cross-validation on my templates keeps loosening them; the floor holds
    # in the manifest and again when the classifier loads.
    info = json.loads(intent.MANIFEST.read_text(encoding="utf-8"))
    assert info["probability_min"] >= intent.PROBABILITY_FLOOR and info["margin_min"] >= intent.MARGIN_FLOOR
    assert _scorer.probability_min >= intent.PROBABILITY_FLOOR and _scorer.margin_min >= intent.MARGIN_FLOOR


@pytest.mark.parametrize("split", ["train", "test"])
def test_nothing_runs_wrong_with_the_classifier(split):
    rows = [phrases.Phrase(**json.loads(line))
            for line in (intent.DATA / f"phrases_{split}.jsonl").read_text(encoding="utf-8").splitlines()]
    result = phrases.score(rows, _scorer)
    assert result["counts"]["auto_wrong"] == 0
    assert result["counts"]["oos_auto_run"] == 0
    assert result["counts"]["new_numbers"] == 0


def test_default_scorer_modes(monkeypatch):
    monkeypatch.setenv("MATHACCEL_INTENT", "keywords")
    assert isinstance(intent.default_scorer(), intent.KeywordIntent)
    monkeypatch.setenv("MATHACCEL_INTENT", "nonsense")
    with pytest.raises(ValueError):
        intent.default_scorer()
