"""Evaluate every acquisition constraint on one owned and sourced acquisition row."""
from __future__ import annotations

from collections.abc import Mapping, Sequence
from dataclasses import dataclass, replace
import math
import operator
from typing import Any

from elden_rag.application.acquisition_presentation import sanitize_acquisition_dict
from elden_rag.retrieval.acquisition_language import canonical_region
from elden_rag.retrieval.base import SearchRequest, normalize_query
from elden_rag.retrieval.fusion import FusedCandidate
from elden_rag.retrieval.structured import StructuredRetriever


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


@dataclass(frozen=True, slots=True)
class RouteMatches:
    by_owner: dict[str, tuple[str, ...]]
    all_acquisitions: set[str]
    evidence_rows_by_id: dict[str, Mapping[str, Any]]

    @classmethod
    def find(cls, query: RouteQuery, request: SearchRequest, structured: StructuredRetriever) -> RouteMatches:
        owners: dict[str, tuple[str, ...]] = {}
        all_ids: set[str] = set()
        evidence: dict[str, Mapping[str, Any]] = {}
        repo = structured.repository
        if repo.public_only:
            return cls(owners, all_ids, evidence)
        candidates = structured.matching_acquisition_ids(request, query.metadata_matches)
        ids = sorted(candidates)
        for start in range(0, len(ids), 256):
            batch = ids[start:start + 256]
            records = repo.acquisitions_for_entities(batch)
            for eid in batch:
                accepted = {}
                for row in records.get(eid, ()):
                    aid = row["acquisition_id"]
                    all_ids.add(aid)
                    if (aid in candidates[eid] and row.get("entity_id") == eid
                            and row.get("build_id") == repo.build_id and query.matches(row)):
                        accepted[aid] = row
                if accepted:
                    owners[eid] = tuple(sorted(accepted))
                    for aid in owners[eid][:3]:
                        evidence[aid] = {**accepted[aid], "evidence_type": "acquisition"}
        return cls(owners, all_ids, evidence)

    def bind(
        self, candidates: Sequence[FusedCandidate], *, allow_routes: bool,
        qualified: Mapping[str, Mapping[str, Any]] | None = None, minimum: int = 1,
    ) -> tuple[FusedCandidate, ...]:
        bound = []
        for candidate in candidates:
            if candidate.entity_id not in self.by_owner:
                continue
            allowed = self.by_owner[candidate.entity_id][:max(3, minimum)] if allow_routes else ()
            other = tuple(eid for eid in candidate.evidence_ids if eid not in self.all_acquisitions
                          and (qualified is None or qualified.get(eid, {}).get("evidence_type") != "acquisition"))
            if qualified is not None:
                allowed = tuple(aid for aid in allowed if aid in candidate.evidence_ids
                                and qualified.get(aid, {}).get("entity_id") == candidate.entity_id)
                if (allow_routes and not allowed) or len(allowed) + len(other) < minimum:
                    continue
            bound.append(replace(candidate, evidence_ids=(*allowed, *other)))
        return tuple(bound)
