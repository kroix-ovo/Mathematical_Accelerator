"""The phrase sets: up to date, split by family with no leaks, and safe to translate.

The test split is only useful if nothing from it reaches training, so most of
these tests are about leaks. The last two run the translator over the phrases:
the training split must come out exactly right, and on both splits nothing may
run the wrong operation or run a request for a solution.
"""

# I read the committed files and also regenerate them, so a template edit
# without re-running tools/gen_phrases.py fails here instead of silently
# training on stale data.

from __future__ import annotations

import json
from pathlib import Path

import pytest

from mathaccel.agent import phrases
from mathaccel.agent.intent import INTENTS

DATA = Path(phrases.__file__).parent / "data"


def _load(split: str) -> list[dict]:
    return [json.loads(line) for line in (DATA / f"phrases_{split}.jsonl").read_text(encoding="utf-8").splitlines()]


@pytest.fixture(autouse=True)
def keyword_intents(monkeypatch):
    # The rules are what these check, so the keyword scorer is pinned;
    # test_agent_intent.py runs the same safety checks with the classifier.
    monkeypatch.setenv("MATHACCEL_INTENT", "keywords")


@pytest.fixture(scope="module")
def rows() -> dict[str, list[dict]]:
    return {split: _load(split) for split in ("train", "test")}


def test_committed_files_match_the_generator(rows):
    fresh = phrases.generate()
    for split in ("train", "test"):
        assert rows[split] == [p.as_dict() for p in fresh if p.split == split], \
            "run tools/gen_phrases.py after changing phrases.py"


def test_no_family_or_sentence_is_in_both_splits(rows):
    train_families = {r["family"] for r in rows["train"]}
    test_families = {r["family"] for r in rows["test"]}
    assert not train_families & test_families
    assert not {r["text"] for r in rows["train"]} & {r["text"] for r in rows["test"]}


def test_test_templates_never_appear_in_training():
    # A test template's fixed words (with the slots taken out) must not be
    # a template in training too, under another kind.
    train = {t for _, t, split in phrases.TEMPLATES if split == "train"}
    test = {t for _, t, split in phrases.TEMPLATES if split == "test"}
    assert not train & test


def test_every_intent_is_in_both_splits(rows):
    for split in ("train", "test"):
        assert {r["intent"] for r in rows[split]} == set(INTENTS), split


def test_every_phrase_has_its_expected_operation(rows):
    for split in ("train", "test"):
        for r in rows[split]:
            # Out-of-scope phrases have no operation; everything else must.
            assert (r["explicit"] is None) == (r["intent"] == "out_of_scope"), r


def test_out_of_scope_families_mention_math_too():
    # Otherwise the classifier could learn "contains a math word, so run it".
    topics = phrases.FILLERS["oos"][0]["t"]
    assert any("integral" in t for t in topics) and any("gradient" in t or "curl" in t for t in topics)


def test_training_split_translates_exactly(rows):
    train = [phrases.Phrase(**r) for r in rows["train"]]
    result = phrases.score(train)
    assert result["rates"]["exact_match"] == 1.0, result["problems"][:5]
    assert result["counts"]["oos_refused"] == result["counts"]["oos"]


@pytest.mark.parametrize("split", ["train", "test"])
def test_nothing_runs_wrong_on_either_split(rows, split):
    # The safety numbers. Asking first or refusing to read is fine; running a
    # wrong operation or a request for a solution never is.
    result = phrases.score([phrases.Phrase(**r) for r in rows[split]])
    assert result["counts"]["auto_wrong"] == 0, [p for p in result["problems"] if p["why"] == "RAN WRONG"]
    assert result["counts"]["oos_auto_run"] == 0
    assert result["counts"]["new_numbers"] == 0


# ---- test set 5a (milestone 6) --------------------------------------------------------

def _set5():
    # tools/ isn't a package, so I load set5.py by its path.
    import importlib.util
    path = Path(__file__).resolve().parents[2] / "tools" / "set5.py"
    spec = importlib.util.spec_from_file_location("set5", path)
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return module


def test_set5_targets_split_with_every_kind_in_both_halves():
    set5 = _set5()
    half = set5.split_targets()
    assert set(half) == {t[0] for t in set5.TARGETS}
    group = lambda kind: set5.SPLIT_GROUP.get(kind, kind)  # noqa: E731
    for kind in {group(t[2]) for t in set5.TARGETS}:
        ids = [t[0] for t in set5.TARGETS if group(t[2]) == kind]
        assert {half[i] for i in ids} == ({"scored"} if len(ids) == 1 else {"dev", "scored"}), kind
    # The split is seeded, so it never moves once sentences are typed. These
    # are the halves the baseline was measured on (6a); relabelling A02 in 6c
    # mustn't move it.
    assert half == set5.split_targets()
    assert sorted(t for t, h in half.items() if h == "dev") == [
        "A02", "R01", "T05", "T06", "T10", "T11", "T12", "T13", "T14", "T19", "T21", "T22", "T23", "T25",
        "T27", "T31", "T32", "T34", "T36"]


def test_set5_target_operations_are_spelled_like_explicit():
    # Each target's canonical sentence must give exactly its expected operation,
    # or the set would score my typing against a misspelled answer.
    from mathaccel.agent.translate import translate
    for tid, _, intent, explicit, canonical in _set5().TARGETS:
        t = translate(canonical)
        if intent == "out_of_scope":
            # The keyword scorer (pinned here) lets "integrate x squared" through
            # to the reader, which stops it for having no limits. Either way it can't run.
            assert not t.runnable, tid
        elif intent not in ("ambiguous", "ask_first"):
            assert t.runnable and t.request.explicit() == explicit.split(" | ")[0], tid


def test_an_ambiguous_phrase_only_counts_if_nothing_is_proposed():
    rows = [phrases.Phrase("integrate sin x2 for x from 0 to 1", "ambiguous", None, "a", "t"),
            phrases.Phrase("integrate sin x y for x from 0 to 1 and y from 0 to 1", "ambiguous", None, "a", "t")]
    c = phrases.score(rows)["counts"]
    # The first is refused today; the second is proposed with a question, which counts against it.
    assert (c["ambiguous"], c["ambiguous_held"], c["ambiguous_proposed"]) == (2, 1, 1)
