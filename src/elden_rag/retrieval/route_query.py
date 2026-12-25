"""Evaluate every acquisition constraint on one owned and sourced acquisition row."""
from __future__ import annotations

from collections.abc import Mapping, Sequence
from dataclasses import dataclass
import math
import operator
from typing import Any

from elden_rag.domain.acquisition import sanitize_acquisition_dict
from elden_rag.retrieval.acquisition_language import canonical_region
from elden_rag.retrieval.base import SearchRequest, normalize_query


_PRICE_COMPARATORS = {"lt": operator.lt, "le": operator.le, "eq": operator.eq,
                      "gt": operator.gt, "ge": operator.ge}


def _intersect(*constraints: frozenset[str]) -> frozenset[str]:
    supplied = tuple(values for values in constraints if values)
    if not supplied:
        return frozenset()
    if not (values := frozenset.intersection(*supplied)):
        raise ValueError("同一获取路线的区域或获取方式相互冲突，请调整输入或手动条件。")
    return values


def _prices(requirements: Any) -> set[float]:
    values = requirements if isinstance(requirements, (tuple, list)) else (requirements,)
    return {item["quantity"] for item in values
            if isinstance(item, Mapping) and item.get("currency") == "runes"
            and type(item.get("quantity")) in (int, float) and math.isfinite(item["quantity"])
            and item["quantity"] >= 0}


def _prerequisite_texts(items: Sequence[Any]) -> set[str]:
    return {
        normalize_query(value) for item in items
        for value in ([item.get(key) for key in ("summary_zh", "summary_en", "summary", "text", "description")]
                      if isinstance(item, Mapping) else [item])
        if isinstance(value, str) and value.strip()
    }


@dataclass(frozen=True, slots=True)
class RouteQuery:
    regions: frozenset[str]
    methods: frozenset[str]
    location: str
    price: Mapping[str, Any] | None
    prerequisite: bool | str | None

    @classmethod
    def from_request(cls, request: SearchRequest, route: Mapping[str, Any]) -> RouteQuery | None:
        manual = request.filters
        # Catalogue-only filters already include reviewed geographical links which
        # may have no acquisition row. Restrict to rows only for explicit route queries.
        if not (route or manual.region or manual.location or manual.acquisition_type):
            return None
        regions = _intersect(
            frozenset(canonical_region(v) for v in request.catalog_regions),
            frozenset({canonical_region(manual.region)}) if manual.region else frozenset(),
            frozenset({route["region"]}) if "region" in route else frozenset(),
        )
        methods = _intersect(
            frozenset(normalize_query(v) for v in request.catalog_acquisition_types),
            frozenset({normalize_query(manual.acquisition_type)}) if manual.acquisition_type else frozenset(),
            frozenset({route["method"]}) if "method" in route else frozenset(),
            frozenset({"merchant"}) if route.get("price") else frozenset(),
        )
        return cls(regions, methods, normalize_query(manual.location or ""),
                   route.get("price"), route.get("prerequisite"))

    def metadata_matches(self, row: Mapping[str, Any]) -> bool:
        if self.methods and row.get("acquisition_type") not in self.methods:
            return False
        if self.regions and canonical_region(row.get("region") or "") not in self.regions:
            return False
        return not self.location or self.location in normalize_query(row.get("location") or "")

    def matches(self, row: Mapping[str, Any]) -> bool:
        if not any(isinstance(ref, Mapping) and ref for ref in row.get("source_refs") or ()):
            return False
        cleaned = sanitize_acquisition_dict(row)
        if not cleaned or not self.metadata_matches(cleaned):
            return False
        if self.price:
            prices = _prices(cleaned.get("requirements"))
            compare = _PRICE_COMPARATORS[self.price["operator"]]
            if len(prices) != 1 or not compare(next(iter(prices)), self.price["value"]):
                return False
        if self.prerequisite:
            texts = _prerequisite_texts(cleaned.get("prerequisites") or ())
            if self.prerequisite is True:
                return bool(texts)
            return normalize_query(self.prerequisite) in texts
        return True
