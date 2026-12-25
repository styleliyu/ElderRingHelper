"""Admit and bind acquisition evidence to results from the selected repository."""
from __future__ import annotations

from collections.abc import Mapping, Sequence
from dataclasses import dataclass, replace
from typing import Any

from elden_rag.retrieval.base import SearchRequest
from elden_rag.retrieval.fusion import FusedCandidate
from elden_rag.retrieval.route_query import RouteQuery
from elden_rag.retrieval.structured import StructuredRetriever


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
