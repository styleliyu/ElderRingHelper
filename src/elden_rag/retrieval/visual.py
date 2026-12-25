"""Rank eligible assets, keeping name evidence attached to its own entry."""
from __future__ import annotations

from collections import Counter
from pathlib import Path
from threading import Lock

from elden_rag.retrieval.icon_names import IconNames as IconNames, NameMatch as NameMatch
from elden_rag.retrieval.visual_language import appearance_prompt


class VisualEncoder:
    def __init__(self, model: Path, tokens: Path) -> None:
        import onnxruntime as ort
        from tokenizers import Tokenizer

        self._tokens = Tokenizer.from_file(str(tokens))
        options = ort.SessionOptions()
        options.intra_op_num_threads = options.inter_op_num_threads = 1
        self._session = ort.InferenceSession(str(model), options, providers=["CPUExecutionProvider"])
        self._lock = Lock()

    def scores(self, query: str, matrix) -> list[float]:
        import numpy as np

        ids = self._tokens.encode(appearance_prompt(query).lower()).ids
        if len(ids) != 64:
            raise ValueError("unexpected visual tokenizer length")
        inputs = {"ids": np.asarray([ids], dtype=np.int64)}
        with self._lock:
            vector = self._session.run(None, inputs)[0][0]
            if vector.shape != (768,) or not np.isfinite(vector).all():
                raise ValueError("invalid visual embedding")
            return (matrix @ vector).tolist()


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
