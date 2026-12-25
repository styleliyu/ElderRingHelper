"""Resolve numeric filters against one source configuration per match."""
from __future__ import annotations

from collections.abc import Iterable, Mapping
from dataclasses import dataclass, field
from typing import Any

from elden_rag.domain.equipment import FIELD_LABELS, NumericPredicate, matches_selection
from elden_rag.retrieval.base import SearchRequest, allowed_stat_contexts
from elden_rag.retrieval.conditions import conditions_conflict
from elden_rag.retrieval.structured import StructuredRetriever


_Rows = tuple[dict[str, Any], ...]
_Branches = tuple[tuple[NumericPredicate, ...], ...]


@dataclass(frozen=True, slots=True)
class ConfigurationQuery:
    manual: tuple[NumericPredicate, ...]
    automatic: _Branches
    branches: _Branches
    manual_count: int
    selected: Mapping[str, str | int]
    contexts: frozenset[str]

    @classmethod
    def from_request(cls, request: SearchRequest, conditions: Mapping[str, Any]) -> ConfigurationQuery:
        automatic = tuple(tuple(NumericPredicate(**atom) for atom in branch)
                          for branch in conditions.get("branches", ()))
        alternatives = request.condition_branches
        branches = tuple(
            (*spoken, *chosen) for spoken in (automatic or ((),)) for chosen in (alternatives or ((),))
        ) if automatic or alternatives else ()
        manual = list(request.numeric_conditions)
        filters = request.filters
        if filters.stat_min is not None or filters.stat_max is not None:
            if filters.stat_field not in FIELD_LABELS:
                raise ValueError("该手动数值字段无法与其他装备条件在同一配置核对。")
            lower = -1e308 if filters.stat_min is None else filters.stat_min
            upper = 1e308 if filters.stat_max is None else filters.stat_max
            if lower > upper:
                raise ValueError("手动数值范围的下限高于上限。")
            manual.append(NumericPredicate(filters.stat_field, "between", lower, upper))
        if conditions_conflict(tuple(manual), branches):
            raise ValueError("数值或排除条件互相冲突，请调整输入或手动条件。")
        return cls(tuple(manual), automatic, branches, len(alternatives), conditions.get("equipment") or {},
                   allowed_stat_contexts(request.stat_context))

    def label_rows(self, rows: _Rows) -> _Rows:
        count = self.manual_count or 1
        return tuple({
            **row,
            "branches": sorted({i // count for i in row["branches"]}) if self.automatic else [],
            "manual_branches": sorted({i % count for i in row["branches"]}) if self.manual_count else [],
        } for row in rows)


@dataclass(slots=True)
class ConfigurationMatches:
    """Retain only eligible IDs until display rows are actually requested."""

    query: ConfigurationQuery
    detail: Any
    rows: dict[str, _Rows] = field(default_factory=dict)
    deferred: set[str] = field(default_factory=set)

    def find(self, request: SearchRequest, structured: StructuredRetriever) -> None:
        query = self.query
        matches = structured.matching_configurations(request, query.branches)
        if query.selected:
            matches = {eid: selected for eid, rows in matches.items()
                       if (selected := tuple(row for row in rows if matches_selection(row, query.selected)))}
        unknown = [i for i, branch in enumerate(query.branches) if all(p.operator == "not_gt" for p in branch)]
        if unknown and not query.manual and not query.selected:
            recorded = structured.repository.entity_ids_with_stats(query.contexts)
            for eid in structured.eligible_entity_ids(request) - recorded:
                matches[eid] = ({"stat_id": None, "context": "unknown", "branches": unknown,
                                 "values": {}, "unknown": True},)
        if callable(getattr(self.detail, "matching_equipment_configurations", None)):
            defer = bool(getattr(self.detail, "prepared_equipment_filtering", False)) and not query.selected
            equipment, ids = self._equipment(structured.eligible_entity_ids(request), not defer)
            if defer:
                self.deferred.update(equipment)
            matches = {eid: rows for eid, rows in matches.items() if eid not in ids}
            matches.update(equipment)
        self.rows = {eid: query.label_rows(rows) for eid, rows in matches.items()}

    def load(self, entities: Iterable[str]) -> None:
        pending = frozenset(self.deferred.intersection(entities))
        if pending:
            loaded, _ = self._equipment(pending, True)
            self.rows.update({eid: self.query.label_rows(rows) for eid, rows in loaded.items()})
            self.deferred.difference_update(pending)

    def _equipment(self, ids: frozenset[str], include: bool) -> tuple[dict[str, _Rows], frozenset[str]]:
        return self.detail.matching_equipment_configurations(
            branches=self.query.branches, manual=self.query.manual, contexts=self.query.contexts,
            entity_ids=ids, include_configurations=include, selected=self.query.selected,
        )
