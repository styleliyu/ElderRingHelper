"""Train one offline search intent model from explicit, resolver-annotated JSONL."""

from __future__ import annotations

from collections import Counter
from dataclasses import dataclass
import hashlib
import json
import math
from pathlib import Path
from typing import Any

from elden_rag.retrieval.base import normalize_query
from elden_rag.retrieval.intent_classifier import DIMENSIONS, LABELS, masked_query, terms
from elden_rag.retrieval.query import normalize_user_query


_MAX_ROWS = 2_000
_MAX_LINE_BYTES = 32 * 1024
_MAX_QUERY = 512
_MAX_VOCABULARY = 20_000
_MAX_MODEL_BYTES = 8 * 1024 * 1024
_REQUIRED = frozenset(("id", "q", "labels", "resolved_names"))
_C = 16.0
_STEPS = 200
_INTERCEPT = 0.30


class IntentTrainingError(ValueError):
    """A diagnostic safe to display without revealing queries, IDs or paths."""


@dataclass(frozen=True, slots=True)
class _Row:
    masked: str
    labels: tuple[str, ...]
    vector: tuple[float, ...] | None


def _unique_object(pairs: list[tuple[str, Any]]) -> dict[str, Any]:
    obj = dict(pairs)
    if len(obj) != len(pairs):
        raise ValueError("duplicate key")
    return obj


def _nonfinite(_: str) -> None:
    raise ValueError("nonfinite number")


def _vector(values: Any, line: int) -> tuple[float, ...]:
    if (not isinstance(values, list) or len(values) != DIMENSIONS
            or any(type(v) not in (int, float) or not -1.001 <= v <= 1.001 for v in values)
            or abs(math.hypot(*values) - 1.0) > 1e-3):
        raise IntentTrainingError(f"training line {line} requires a finite unit vector of length {DIMENSIONS}")
    return tuple(values)


def _read_row(raw: bytes, line: int, features: str, ids: set[str], queries: set[str]) -> _Row:
    try:
        row = json.loads(raw.decode("utf-8"), object_pairs_hook=_unique_object, parse_constant=_nonfinite)
    except (ValueError, RecursionError):
        raise IntentTrainingError(f"training line {line} requires unique JSON fields in UTF-8") from None
    if (not isinstance(row, dict) or not _REQUIRED <= row.keys() or row.keys() - _REQUIRED - {"vector"}):
        raise IntentTrainingError(f"training line {line} has missing or unexpected fields")
    key, query = row["id"], row["q"]
    if not isinstance(key, str) or not key or key.strip() != key or not key.isprintable() or key in ids:
        raise IntentTrainingError(f"training line {line} requires a unique nonempty ID")
    if not isinstance(query, str) or len(query) > _MAX_QUERY:
        raise IntentTrainingError(f"training line {line} requires a bounded query")
    normalized = normalize_query(query)
    if not normalized or len(normalized) > _MAX_QUERY or not normalized.isprintable() or normalized in queries:
        raise IntentTrainingError(f"training line {line} requires a unique nonempty normalized query")
    labels = row["labels"]
    if (not isinstance(labels, list) or not labels or any(label not in LABELS for label in labels)
            or len(labels) != len(set(labels))):
        raise IntentTrainingError(f"training line {line} requires distinct known labels")
    names = row["resolved_names"]
    surface = normalize_user_query(query)
    if not isinstance(names, list) or any(
        not isinstance(name, str) or not name or name != normalize_query(name)
        or (name not in normalized and name not in surface) for name in names
    ):
        raise IntentTrainingError(f"training line {line} requires normalized resolved surface forms")
    vector = _vector(row["vector"], line) if "vector" in row else None
    if features == "text-bge" and vector is None:
        raise IntentTrainingError(f"training line {line} requires a plain BGE vector")
    ids.add(key)
    queries.add(normalized)
    return _Row(masked_query(query, names), tuple(labels), vector if features == "text-bge" else None)


def _read(path: Path, features: str) -> tuple[list[_Row], str, dict[str, int]]:
    rows: list[_Row] = []
    ids: set[str] = set()
    queries: set[str] = set()
    digest = hashlib.sha256()
    counts = dict.fromkeys(LABELS, 0)
    with path.open("rb") as source:
        while raw := source.readline(_MAX_LINE_BYTES + 1):
            if len(raw) > _MAX_LINE_BYTES or len(rows) >= _MAX_ROWS:
                raise IntentTrainingError("training input exceeds the row or line size limit")
            digest.update(raw)
            row = _read_row(raw, len(rows) + 1, features, ids, queries)
            rows.append(row)
            for label in row.labels:
                counts[label] += 1
    if not all(counts.values()):
        raise IntentTrainingError("training requires examples for all eight intent labels")
    return rows, digest.hexdigest(), counts


def _vocabulary(rows: list[_Row]) -> dict[str, float]:
    counts: Counter[str] = Counter()
    words = []
    for row in rows:
        for token in terms(row.masked):
            counts[token] += 1
            if counts[token] == 2:
                words.append(token)
                if len(words) > _MAX_VOCABULARY:
                    raise IntentTrainingError("training vocabulary exceeds the feature limit")
    if not words:
        raise IntentTrainingError("training vocabulary is empty")
    words.sort()
    return {word: math.log((len(rows) + 1) / (counts[word] + 1)) + 1 for word in words}


def _unit_rows(matrix: Any) -> Any:
    import numpy as np

    matrix /= np.maximum(np.linalg.norm(matrix, axis=1, keepdims=True), 1e-7)
    return matrix


def _features(rows: list[_Row], vocabulary: dict[str, float], features: str) -> Any:
    import numpy as np

    indices = {token: index for index, token in enumerate(vocabulary)}
    matrix = np.zeros((len(rows), len(indices)), dtype=np.float32)
    for index, row in enumerate(rows):
        for token in terms(row.masked):
            if token in indices:
                matrix[index, indices[token]] = vocabulary[token]
    matrix = _unit_rows(matrix)
    if features == "text-bge":
        vectors = np.asarray([row.vector for row in rows], dtype=np.float32)
        matrix = _unit_rows(np.hstack((matrix, vectors)))
    return matrix


def _fit_linear(matrix: Any, rows: list[_Row]) -> tuple[list[list[float]], list[float]]:
    """Fit eight regularized binary logistic models with a shared step size."""
    import numpy as np

    y = np.asarray([[label in row.labels for label in LABELS] for row in rows], dtype=np.int32)
    n = len(rows)
    # The intercept feature promotes the design matrix to float64 for optimization.
    x = np.column_stack((matrix, np.full(n, _INTERCEPT, dtype=np.float64)))
    weights = np.zeros((x.shape[1], len(LABELS)), dtype=np.float64)
    gram = x @ x.T
    direction = np.ones(n) / np.sqrt(n)
    for _ in range(12):
        product = gram @ direction
        direction = product / max(1e-8, np.linalg.norm(product))
    lipschitz = 0.25 * np.linalg.norm(gram @ direction) + 1 / _C
    del gram
    momentum = weights.copy()
    for step in range(_STEPS):
        probabilities = 1 / (1 + np.exp(np.clip(-(x @ momentum), -50, 50)))
        gradient = x.T @ (probabilities - y) + momentum / _C
        updated = momentum - gradient / lipschitz
        momentum = updated + ((step - 1) / (step + 2)) * (updated - weights)
        weights = updated
    return weights[:-1].astype(np.float32).tolist(), (weights[-1] * _INTERCEPT).astype(np.float32).tolist()


def train_search_intent(train: Path, output: Path, features: str) -> dict[str, Any]:
    """Write a new private model and return only aggregate counts and its digest."""
    if features not in ("text", "text-bge"):
        raise IntentTrainingError("choose text or text-bge features")
    if output.exists() or output.is_symlink():
        raise IntentTrainingError("model output already exists")
    rows, digest, counts = _read(train, features)
    vocabulary = _vocabulary(rows)
    try:
        weights, bias = _fit_linear(_features(rows, vocabulary, features), rows)
    except ImportError:
        raise IntentTrainingError("training requires NumPy") from None
    model = {
        "format": "search-intent-v1", "features": features, "labels": list(LABELS),
        "vocabulary": vocabulary, "weights": weights, "bias": bias,
        "training_sha256": digest, "training_count": len(rows),
    }
    payload = json.dumps(model, allow_nan=False, ensure_ascii=False, separators=(",", ":")).encode("utf-8")
    if len(payload) > _MAX_MODEL_BYTES:
        raise IntentTrainingError("model exceeds the size limit")
    with output.open("xb") as target:
        target.write(payload)
    return {"training_count": len(rows), "label_counts": counts,
            "output_sha256": hashlib.sha256(payload).hexdigest()}
