"""Decide what kind of operation a sentence asks for.

The intent is the only thing this step decides. It never sees or produces a
number or a formula; spoken_math.py reads those with fixed rules.

There are two scorers behind the same classify() call:

* KeywordIntent: a few regular expressions, with a score of 1 when exactly one
  intent matches and an even split when several do (milestone 1).
* EmbeddingIntent: a frozen sentence encoder (all-MiniLM-L6-v2 at a pinned
  revision) and a logistic-regression head trained by tools/train_intent.py
  (milestone 3). The keyword out-of-scope rule still runs first and can't be
  overruled, and when the keywords name one specific operation that the
  classifier disagrees with, the score says so and chat asks first.

default_scorer() picks one. MATHACCEL_INTENT=keywords or =classifier forces a
choice; the default, auto, uses the classifier when its head file, PyTorch and
the cached encoder are all there, and the keywords otherwise.
"""

# I check out-of-scope requests first and stop there. A sentence that asks me to
# solve or explain something is refused even if it also says "integral".

from __future__ import annotations

import json
import os
import re
from dataclasses import dataclass, field
from pathlib import Path

import numpy as np

INTENTS = ("evaluate", "integrate", "line", "flux", "grad", "div", "curl", "root", "out_of_scope")
ENCODER = "sentence-transformers/all-MiniLM-L6-v2"
# The exact commit on Hugging Face, so a re-upload can't change the encoder under me.
ENCODER_REVISION = "1110a243fdf4706b3f48f1d95db1a4f5529b4d41"
DATA = Path(__file__).parent / "data"
HEAD = DATA / "intent_head.npz"
MANIFEST = DATA / "intent_head.json"

# The lowest the ask-first thresholds may go. Cross-validation picks thresholds
# from my own template phrases, and on those it finds no confident mistakes, so
# it keeps loosening them (0.41 / 0.00 in milestone 3c). Templates aren't how I
# really type, so the classifier never runs a sentence straight away below
# these, whatever the training picked.
PROBABILITY_FLOOR = 0.80
MARGIN_FLOOR = 0.30

# Requests for a solution, a method or an explanation. These are refused.
_OUT_OF_SCOPE = re.compile(
    r"\b(?:solve|solution|derive|derivation|prove|proof|explain|explanation|why|homework|assignment|exam|quiz"
    r"|problem \d+|question \d+|exercise|show that|simplify|factor|expand|what should"
    r"|(?:what|which) (?:method|formula|rule|approach|technique)"
    r"|how (?:do|should|can|would) i|help me|step by step|answer to|check my|antiderivative|indefinite"
    r"|walk me through|teach me|my answer|my working|hints?|approach|summari[sz]e|summary"
    r"|the working|the answer|the steps|steps for|do this for me|how does (?:one|1))\b")

# The keywords for each operation. Line and flux come before integrate,
# because "line integral" also contains "integral".
_KEYWORDS = {
    "line": r"\bline integral\b|\bwork done\b|\bcirculation\b|\balong\b|\baround the (?:curve|circle|path)\b",
    "flux": r"\bflux\b|\bsurface integral\b|\bsurface\b",
    "curl": r"\bcurl\b",
    "div": r"\bdivergence\b|\bdiv\b",
    "grad": r"\bgradient\b|\bgrad\b|\bderivative\b",
    "integrate": r"\bintegra(?:te|l)\b",
    # "square root" and "cube root" are functions, not root finding. "crosses
    # zero" reaches here as "crosses 0", because normalize turned the word into
    # a digit.
    # "where is f zero between 0 and 1" has its 0 right before the bracket or guess.
    "root": r"(?<!square )(?<!cube )\broots?\b|\bzeros? of\b|\bcross(?:es)? (?:zero|0)\b|\bequals? (?:zero|0)\b"
            r"|\bwhere is .+ 0 (?=for |between |near |starting )|\bfind [a-z] where\b",
}


@dataclass
class IntentScore:
    """The chosen intent, how sure the scorer is, and every intent's score."""
    intent: str
    probability: float
    margin: float
    scores: dict[str, float] = field(default_factory=dict)
    source: str = "keywords"
    # Set when the keywords name one operation and the classifier picked another.
    keywords_say: str | None = None

    def __str__(self) -> str:
        top = sorted(self.scores.items(), key=lambda kv: -kv[1])[:3]
        shown = ", ".join(f"{k} {v:.2f}" for k, v in top)
        return f"{self.intent} (p={self.probability:.2f}, margin {self.margin:.2f}; {shown}) by {self.source}"


class KeywordIntent:
    """The milestone 1 stand-in for the classifier."""

    source = "keywords"

    def classify(self, text: str) -> IntentScore:
        """Score one normalized sentence."""
        if _OUT_OF_SCOPE.search(text):
            return IntentScore("out_of_scope", 1.0, 1.0, {"out_of_scope": 1.0}, self.source)
        hits = [name for name, pattern in _KEYWORDS.items() if re.search(pattern, text)]
        # "line integral" and "surface integral" are not also plain integrals.
        if "integrate" in hits and ({"line", "flux"} & set(hits)):
            hits.remove("integrate")
        if not hits:
            hits = ["evaluate"]
        share = 1.0 / len(hits)
        scores = {name: (share if name in hits else 0.0) for name in INTENTS}
        # Several intents at once is a tie: margin 0, so translate.py asks first.
        margin = 1.0 if len(hits) == 1 else 0.0
        return IntentScore(hits[0], share, margin, scores, self.source)


class EmbeddingIntent:
    """The milestone 3 classifier: frozen encoder, trained linear head.

    The encoder only ever loads from the local Hugging Face cache, so chat
    never touches the network. Its thresholds come from the manifest that
    tools/train_intent.py writes next to the head.
    """

    source = "classifier"

    def __init__(self, head: Path = HEAD, manifest: Path = MANIFEST, device: str = "cpu") -> None:
        # Imported here so the keyword scorer works without PyTorch installed.
        from sentence_transformers import SentenceTransformer

        weights = np.load(head)
        self.W = weights["W"]
        self.b = weights["b"]
        self.labels = [str(s) for s in weights["labels"]]
        info = json.loads(manifest.read_text(encoding="utf-8"))
        if info["encoder_revision"] != ENCODER_REVISION:
            raise RuntimeError("the head was trained on a different encoder revision; rerun tools/train_intent.py")
        # The floor applies here too, so a head trained before it existed (or a
        # hand-edited manifest) can't loosen chat.
        self.probability_min = max(float(info["probability_min"]), PROBABILITY_FLOOR)
        self.margin_min = max(float(info["margin_min"]), MARGIN_FLOOR)
        self.model = SentenceTransformer(ENCODER, revision=ENCODER_REVISION, device=device, local_files_only=True)
        self.keywords = KeywordIntent()

    def embed(self, texts: list[str]) -> np.ndarray:
        """Unit-length sentence vectors, one row per text."""
        return self.model.encode(texts, normalize_embeddings=True, convert_to_numpy=True, show_progress_bar=False)

    def probabilities(self, vectors: np.ndarray) -> np.ndarray:
        """Softmax of the head's scores, one row per vector."""
        logits = vectors @ self.W.T + self.b
        logits -= logits.max(axis=1, keepdims=True)
        p = np.exp(logits)
        return p / p.sum(axis=1, keepdims=True)

    def classify(self, text: str) -> IntentScore:
        """Score one normalized sentence."""
        keywords = self.keywords.classify(text)
        p = self.probabilities(self.embed([text]))[0]
        order = np.argsort(p)[::-1]
        scores = {label: float(v) for label, v in zip(self.labels, p, strict=True)}
        best = self.labels[order[0]]
        # The margin is the gap to the runner-up: a small one means two intents
        # look about equally likely.
        score = IntentScore(best, float(p[order[0]]), float(p[order[0]] - p[order[1]]), scores, self.source)
        # The keyword refusal is a hard rule: a request to solve or explain is
        # refused whatever the classifier thinks of it.
        if keywords.intent == "out_of_scope":
            score.intent = "out_of_scope"
            score.source = "keywords (refusal rule)"
            return score
        # One clear keyword hit that the classifier overrules is worth a look.
        if keywords.margin == 1.0 and keywords.intent != "evaluate" and keywords.intent != best:
            score.keywords_say = keywords.intent
        return score


_SCORERS: dict[str, object] = {}


def default_scorer():
    """The scorer chat uses, chosen once per mode and then reused."""
    mode = os.environ.get("MATHACCEL_INTENT", "auto")
    if mode not in ("auto", "keywords", "classifier"):
        raise ValueError("MATHACCEL_INTENT must be auto, keywords or classifier")
    if mode not in _SCORERS:
        if mode == "keywords":
            _SCORERS[mode] = KeywordIntent()
        else:
            try:
                _SCORERS[mode] = EmbeddingIntent()
            except Exception:
                # auto falls back quietly; classifier was asked for, so it fails loudly.
                if mode == "classifier":
                    raise
                _SCORERS[mode] = KeywordIntent()
    return _SCORERS[mode]
