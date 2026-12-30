"""Rank eligible assets, keeping name evidence attached to its own entry."""
from __future__ import annotations

from collections import Counter
from collections.abc import Callable
from pathlib import Path
from threading import Lock
from typing import TYPE_CHECKING

from elden_rag.retrieval.icon_names import IconNames as IconNames, NameMatch as NameMatch
from elden_rag.retrieval.visual_language import appearance_prompt

if TYPE_CHECKING:
    from numpy import ndarray


def matrix_scores(matrix: ndarray, vector: ndarray) -> list[float]:
    """Bound the temporary FP32 conversion of a memory-mapped FP16 catalogue."""
    scores: list[float] = []
    start = 0
    while start < len(matrix):
        # A one-row tail uses a different dot-product reduction in NumPy.
        # Keep the split aligned and leave enough rows for matrix-vector scoring.
        stop = start + (240 if len(matrix) - start == 257 else 256)
        scores.extend((matrix[start:stop] @ vector).tolist())
        start = stop
    return scores


class VisualWorkLock:
    """Limit waits for a busy CPU channel to the visual client's 30-second timeout."""

    def __init__(self, timeout: float = 30.0) -> None:
        self._lock = Lock()
        self._timeout = timeout

    def __enter__(self) -> None:
        if not self._lock.acquire(timeout=self._timeout):
            raise TimeoutError("visual search queue timed out")

    def __exit__(self, *_: object) -> None:
        self._lock.release()


class VisualEncoder:
    def __init__(self, model: Path, tokens: Path) -> None:
        import onnxruntime as ort
        from tokenizers import Tokenizer

        self._tokens = Tokenizer.from_file(str(tokens))
        options = ort.SessionOptions()
        options.intra_op_num_threads = options.inter_op_num_threads = 1
        self._session = ort.InferenceSession(str(model), options, providers=["CPUExecutionProvider"])
        self._lock = VisualWorkLock()

    def scores(
        self, query: str, matrix: ndarray, check_current: Callable[[], object] | None = None,
    ) -> list[float]:
        import numpy as np

        try:
            ids = self._tokens.encode(appearance_prompt(query).lower()).ids
            if len(ids) != 64:
                raise ValueError("unexpected visual tokenizer length")
            inputs = {"ids": np.asarray([ids], dtype=np.int64)}
            with self._lock:
                if check_current is not None:
                    check_current()
                outputs = self._session.run(None, inputs)
                if check_current is not None:
                    check_current()
                # Exactly one text embedding belongs to this one request. A broken
                # tower must not turn into a successful name-only response.
                batch = outputs[0] if outputs else None
                if (not isinstance(batch, np.ndarray) or batch.shape != (1, 768)
                        or batch.dtype.kind != "f" or not np.isfinite(batch).all() or not batch.any()):
                    raise ValueError("invalid visual embedding")
                return matrix_scores(matrix, batch[0])
        finally:
            # An exception retained by a cancelled caller must not own the session or map.
            del self, matrix


def rank_icons(
    scores: dict[str, float], names: list[NameMatch], *, threshold: float, strong_threshold: float
) -> list[tuple[str, str | None, bool]]:
    if not scores:
        return []
    ranked: Counter[str] = Counter()
    matches = {item.asset: item for item in names if item.asset in scores}
    for i, item in enumerate(list(matches.values())[:80]):
        if item.exact or item.family:
            ranked[item.asset] += (2 if item.exact else 0.3) + 1 / (8 + i)
    # Batched calibration and single-query FP32 dot products can differ by a few ULPs.
    if max(scores.values()) > threshold + 1e-7:
        for i, key in enumerate(sorted(scores, key=scores.__getitem__, reverse=True)[:80]):
            ranked[key] += 1 / (8 + i)
    result = []
    for key, _ in ranked.most_common():
        match = matches.get(key)
        strong = bool(match and match.exact) or scores[key] >= strong_threshold
        result.append((key, match.entity_id if match else None, strong))
    return result
