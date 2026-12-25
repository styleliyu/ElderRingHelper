"""Small, optional intent classifier shared by the trainer and search runtime."""

from __future__ import annotations

from collections.abc import Mapping, Sequence
from dataclasses import dataclass
import hashlib
import json
import math
from pathlib import Path
import re
from types import MappingProxyType
from typing import Any
import unicodedata


LABELS = ("acquisition", "clarify", "description", "detail", "filter", "lookup", "relation", "unsupported")
BGE_MODEL = "BAAI/bge-small-zh-v1.5"
BGE_REVISION = "7999e1d3359715c523056ef9478215996d62a620"
DIMENSIONS = 512
_MAX_BYTES = 8 * 1024 * 1024
_SHA256 = re.compile("[0-9a-f]{64}")
_FIELDS = frozenset({
    "format", "features", "labels", "vocabulary", "weights", "bias", "training_sha256", "training_count",
})


def masked_query(query: str, names: Sequence[str]) -> str:
    """Use resolved surface forms only. Never learn a label from the lookup target ID."""
    text = " ".join(unicodedata.normalize("NFKC", query).casefold().split())
    for name in sorted(names, key=len, reverse=True):
        if name:
            text = text.replace(name, " @ ")
    return " ".join(re.sub(r"\d+(?:\.\d+)?", "#", text).split())


def terms(masked: str) -> frozenset[str]:
    result = {"word:" + w for w in re.findall(r"[a-z]+(?:'[a-z]+)?|[^\W_]", masked)}
    words = re.findall("[a-z]+|[@#]", masked)
    result.update(f"pair:{left} {right}" for left, right in zip(words, words[1:]))
    text = "^" + masked + "$"
    for width in range(1, 5):
        result.update("n:" + text[i:i + width] for i in range(len(text) - width + 1))
    return frozenset(result)


_Scores = tuple[float, ...]


@dataclass(frozen=True, slots=True)
class IntentPrediction:
    goal: str
    margin: float


@dataclass(frozen=True, slots=True)
class IntentClassifier:
    """A frozen linear readout. Only rows corresponding to query terms are visited."""

    features: str
    sha256: str
    sparse: Mapping[str, tuple[float, _Scores]]
    dense: tuple[_Scores, ...]
    bias: _Scores

    def predict(
        self, query: str, names: Sequence[str], embedding: Sequence[float] | None = None,
    ) -> IntentPrediction | None:
        if not query or len(query) > 512:
            return None
        present = sorted(terms(masked_query(query, names)) & self.sparse.keys())
        rows = [self.sparse[term] for term in present]
        if not rows and not self.dense:
            return None
        if self.dense:
            if embedding is None or len(embedding) != DIMENSIONS:
                return None
            values = tuple(map(float, embedding))
            norm = math.hypot(*values)
            if not math.isfinite(norm) or abs(norm - 1) > 1e-3:
                return None
            divisor = math.hypot(1 if rows else 0, norm)
        else:
            values = ()
            divisor = 1.0
        scores = list(self.bias)
        scaled_norm = math.hypot(*(idf for idf, _ in rows)) * divisor
        for idf, weights in rows:
            factor = idf / scaled_norm
            for index, weight in enumerate(weights):
                scores[index] += factor * weight
        for value, weights in zip(values, self.dense, strict=True):
            factor = value / divisor
            for index, weight in enumerate(weights):
                scores[index] += factor * weight
        first, second = sorted(range(len(scores)), key=scores.__getitem__, reverse=True)[:2]
        return IntentPrediction(LABELS[first], scores[first] - scores[second])


def _number(value: Any) -> bool:
    return type(value) in (int, float) and -1e5 <= value <= 1e5


def _scores(row: Any) -> _Scores:
    if not isinstance(row, list) or len(row) != len(LABELS) or not all(map(_number, row)):
        raise ValueError("invalid intent weight vector")
    return tuple(map(float, row))


def _object(pairs: list[tuple[str, Any]]) -> dict[str, Any]:
    result = dict(pairs)
    if len(result) != len(pairs):
        raise ValueError("duplicate intent model key")
    return result


def load_intent_classifier(path: Path, sha256: str) -> IntentClassifier:
    """Load only an explicitly pinned, bounded JSON file. No runtime training."""
    if not _SHA256.fullmatch(sha256):
        raise ValueError("invalid intent file digest")
    with path.open("rb") as stream:
        payload = stream.read(_MAX_BYTES + 1)
    if len(payload) > _MAX_BYTES or hashlib.sha256(payload).hexdigest() != sha256:
        raise ValueError("intent file size or digest mismatch")
    data = json.loads(payload.decode("utf-8"), object_pairs_hook=_object)
    if not isinstance(data, dict) or data.keys() != _FIELDS:
        raise ValueError("invalid intent file layout")
    features, count = data["features"], data["training_count"]
    if (
        data["format"] != "search-intent-v1" or data["labels"] != list(LABELS)
        or features not in ("text", "text-bge")
        or type(count) is not int or not 1 <= count <= 2000
        or not isinstance(data["training_sha256"], str) or not _SHA256.fullmatch(data["training_sha256"])
    ):
        raise ValueError("unsupported intent model")
    vocab, weights = data["vocabulary"], data["weights"]
    if (
        not isinstance(vocab, dict) or not 1 <= len(vocab) <= 20_000 or list(vocab) != sorted(vocab)
        or not all(key and len(key) <= 1024 and _number(v) and v > 0 for key, v in vocab.items())
        or not isinstance(weights, list)
        or len(weights) != len(vocab) + (DIMENSIONS if features == "text-bge" else 0)
    ):
        raise ValueError("invalid intent model dimensions")
    sparse = {term: (float(idf), _scores(weights[i])) for i, (term, idf) in enumerate(vocab.items())}
    dense = tuple(map(_scores, weights[len(vocab):]))
    return IntentClassifier(features, sha256, MappingProxyType(sparse), dense, _scores(data["bias"]))
