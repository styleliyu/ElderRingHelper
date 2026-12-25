"""Strict, order-independent scoring of offline multi-label search intent predictions."""

from __future__ import annotations

from collections import Counter, defaultdict
from dataclasses import dataclass, field
from decimal import Decimal
import json
import math
from pathlib import Path
from typing import Any


LABELS = ("lookup", "detail", "acquisition", "filter", "description", "relation", "clarify", "unsupported")


@dataclass(frozen=True, slots=True)
class _Row:
    labels: frozenset[str]
    dataset: str = ""
    lang: str = ""
    ms: Decimal | None = None


def _object(pairs: list[tuple[str, Any]]) -> dict[str, Any]:
    obj = dict(pairs)
    if len(obj) != len(pairs):
        raise ValueError("duplicate JSON field")
    return obj


def _nonfinite(_: str) -> None:
    raise ValueError("invalid JSON number")


def _identifier(value: Any) -> bool:
    return isinstance(value, str) and bool(value) and value.strip() == value and value.isprintable()


def _load(path: Path, *, gold: bool) -> dict[str, _Row]:
    name, field_name = ("gold", "labels") if gold else ("predictions", "goals")
    rows: dict[str, _Row] = {}
    with path.open(encoding="utf-8-sig") as source:
        for line, raw in enumerate(source, 1):
            where = f"{name} line {line}"
            try:
                row = json.loads(raw, object_pairs_hook=_object, parse_float=Decimal, parse_int=Decimal,
                                 parse_constant=_nonfinite)
            except (ValueError, ArithmeticError, RecursionError):
                raise ValueError(f"{where} has invalid or duplicate JSON fields") from None
            if not isinstance(row, dict) or not _identifier(row.get("id")) or row["id"] in rows:
                raise ValueError(f"{where} requires a unique nonempty string id")
            labels = row.get(field_name)
            if (not isinstance(labels, list) or not labels or any(label not in LABELS for label in labels)
                    or len(set(labels)) != len(labels)):
                raise ValueError(f"{where} requires a nonempty array of unique known {field_name}")
            if gold:
                dataset, lang = row.get("dataset"), row.get("lang")
                if (not _identifier(dataset) or "/" in dataset or "\\" in dataset
                        or lang not in ("zh", "en", "mixed")):
                    raise ValueError(f"{where} requires a dataset name and a valid lang")
                rows[row["id"]] = _Row(frozenset(labels), dataset, lang)
            else:
                if row.keys() - {"id", "goals", "ms"}:
                    raise ValueError(f"{where} has unexpected prediction fields")
                ms = row.get("ms")
                if "ms" in row and (not isinstance(ms, Decimal) or ms < 0 or not math.isfinite(float(ms))
                                    or Decimal(str(float(ms))) != ms):
                    raise ValueError(f"{where} requires finite nonnegative ms without precision loss")
                rows[row["id"]] = _Row(frozenset(labels), ms=ms)
    if not rows:
        raise ValueError(f"{name} is empty")
    return rows


def _f1(tp: int, fp: int, fn: int) -> float:
    denominator = 2 * tp + fp + fn
    return 2 * tp / denominator if denominator else 0.0


def _percentile(ordered: list[Decimal], percent: int) -> float:
    left, fraction = divmod((len(ordered) - 1) * percent, 100)
    if not fraction:
        return float(ordered[left])
    return float((ordered[left] * (100 - fraction) + ordered[left + 1] * fraction) / 100)


@dataclass
class _Scores:
    n: int = 0
    exact_count: int = 0
    tp: Counter[str] = field(default_factory=Counter)
    fp: Counter[str] = field(default_factory=Counter)
    fn: Counter[str] = field(default_factory=Counter)
    times: list[Decimal] = field(default_factory=list)

    def add(self, gold: _Row, prediction: _Row) -> None:
        self.n += 1
        self.exact_count += gold.labels == prediction.labels
        self.tp.update(gold.labels & prediction.labels)
        self.fp.update(prediction.labels - gold.labels)
        self.fn.update(gold.labels - prediction.labels)
        if prediction.ms is not None:
            self.times.append(prediction.ms)

    def report(self, *, timed: bool) -> dict[str, Any]:
        labels = {}
        for key in LABELS:
            tp, fp, fn = self.tp[key], self.fp[key], self.fn[key]
            labels[key] = dict(tp=tp, fp=fp, fn=fn, f1=_f1(tp, fp, fn))
        result: dict[str, Any] = dict(
            n=self.n, exact_count=self.exact_count, labels=labels,
            macro_f1=math.fsum(item["f1"] for item in labels.values()) / len(LABELS),
            micro_f1=_f1(self.tp.total(), self.fp.total(), self.fn.total()),
        )
        if timed:
            ordered = sorted(self.times)
            result["latency_ms"] = {f"p{p}": _percentile(ordered, p) for p in (50, 95)}
        return result


def score_search_intent(gold: Path, predictions: Path) -> dict[str, Any]:
    """Join by exact IDs, stratify by gold metadata, and never report individual examples."""
    expected = _load(gold, gold=True)
    actual = _load(predictions, gold=False)
    if expected.keys() != actual.keys():
        raise ValueError("gold and prediction ID sets differ")
    overall = _Scores()
    groups = {name: defaultdict(_Scores) for name in ("by_lang", "by_dataset", "by_cardinality")}
    for key, row in expected.items():
        prediction = actual[key]
        overall.add(row, prediction)
        groups["by_lang"][row.lang].add(row, prediction)
        groups["by_dataset"][row.dataset].add(row, prediction)
        groups["by_cardinality"]["single" if len(row.labels) == 1 else "multi"].add(row, prediction)
    timed = len(overall.times) == overall.n
    return {
        "overall": overall.report(timed=timed),
        **{name: {key: bucket.report(timed=timed) for key, bucket in sorted(buckets.items())}
           for name, buckets in groups.items()},
    }
