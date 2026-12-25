"""Rank eligible assets, keeping name evidence attached to its own entry."""
from __future__ import annotations

from collections import Counter
from collections.abc import Iterable
from dataclasses import dataclass
from pathlib import Path
import re
from threading import Lock
import unicodedata


class _Encoder:
    def __init__(self, model: Path) -> None:
        import onnxruntime as ort

        options = ort.SessionOptions()
        options.intra_op_num_threads = options.inter_op_num_threads = 1
        self._session = ort.InferenceSession(str(model), options, providers=["CPUExecutionProvider"])
        self._lock = Lock()

    def scores_for(self, inputs, matrix) -> list[float]:
        import numpy as np

        with self._lock:
            vector = self._session.run(None, inputs)[0][0]
            if vector.shape != (768,) or not np.isfinite(vector).all():
                raise ValueError("invalid visual embedding")
            return (matrix @ vector).tolist()


class IconEncoder(_Encoder):
    def scores(self, pixels: bytes, matrix) -> list[float]:
        import numpy as np

        rgb = np.frombuffer(pixels, dtype=np.uint8).reshape(224, 224, 3)
        if np.all(rgb == rgb[0, 0]):
            return [-1.0] * len(matrix)
        tensor = rgb.transpose(2, 0, 1)[None].astype(np.float32) / 127.5 - 1
        return self.scores_for({"pixels": tensor}, matrix)


class VisualEncoder(_Encoder):
    def __init__(self, model: Path, tokens: Path) -> None:
        from tokenizers import Tokenizer

        self._tokens = Tokenizer.from_file(str(tokens))
        super().__init__(model)

    def scores(self, query: str, matrix) -> list[float]:
        import numpy as np

        ids = self._tokens.encode(query.lower()).ids
        if len(ids) != 64:
            raise ValueError("unexpected visual tokenizer length")
        return self.scores_for({"ids": np.asarray([ids], dtype=np.int64)}, matrix)


def _normalized(value: str) -> str:
    return unicodedata.normalize("NFKC", value).casefold().strip().replace("’", "'")


_DESCRIPTORS = frozenset(
    "red green blue gold golden silver white black dark yellow orange brown grey gray purple pink "
    "small large long short thin round square metal steel iron wooden leather stone "
    "黄金 白银 金属 皮革 石质 木制 圆形 方形 长柄 大盾 大剑 长剑 短剑".split()
)


def _family_cue(query: str, term: str) -> bool:
    if not query.startswith(term) or term in _DESCRIPTORS or term.endswith("色"):
        return False
    return not term.isascii() or len(term) == len(query) or not query[len(term)].isalnum()


def _terms(value: str) -> set[str]:
    result = set()
    for word in re.findall(r"[a-z0-9]+|[一-鿿]+", value):
        if word.isascii():
            if len(word) >= 3:
                result.add(word)
        else:
            for length in range(2, min(9, len(word)) + 1):
                result.update(word[i:i + length] for i in range(len(word) - length + 1))
    return result


@dataclass(frozen=True, slots=True)
class NameMatch:
    asset: str
    entity_id: str
    exact: bool
    family: bool


class IconNames:
    def __init__(self, records: Iterable[tuple[str, str, str, tuple[str, ...]]]) -> None:
        self._entries = []
        self._index: dict[str, set[int]] = {}
        self._exact: dict[str, set[int]] = {}
        for asset, entity_id, name, aliases in records:
            index = len(self._entries)
            names = tuple(dict.fromkeys(_normalized(term) for term in (name, *aliases)))
            self._entries.append((asset, entity_id, names))
            for term in names:
                self._exact.setdefault(term, set()).add(index)
                for part in _terms(term):
                    self._index.setdefault(part, set()).add(index)

    def search(self, query: str, allowed: frozenset[str]) -> list[NameMatch]:
        query = _normalized(query)
        weights: Counter[int] = Counter()
        exact = self._exact.get(query, set())
        for i in exact:
            weights[i] = 1000 if self._entries[i][2][0] == query else 100
        terms = {t for t in _terms(query) if 0 < len(self._index.get(t, ())) < 150}
        prefix = set()
        for term in sorted(terms):
            if any(term != other and term in other for other in terms):
                continue
            rows = self._index[term]
            if _family_cue(query, term):
                starts = {i for i in rows if any(n.startswith(term) for n in self._entries[i][2])}
                if len({self._entries[i][1] for i in starts}) >= 2:
                    prefix.update(rows)
            for i in rows:
                weights[i] += min(6, len(term))
        found: dict[str, NameMatch] = {}
        for i in sorted(weights, key=lambda i: (-weights[i], i)):
            asset, entity_id, _ = self._entries[i]
            if entity_id in allowed:
                found.setdefault(asset, NameMatch(asset, entity_id, i in exact, i in prefix))
        return list(found.values())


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
