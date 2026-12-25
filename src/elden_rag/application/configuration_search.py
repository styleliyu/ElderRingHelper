"""Resolve numeric filters against one source configuration per match."""
from __future__ import annotations

from collections.abc import Iterable, Mapping
from dataclasses import dataclass, field
from typing import Any

from elden_rag.retrieval.base import SearchRequest, allowed_stat_contexts
from elden_rag.retrieval.conditions import FIELD_LABELS, NumericPredicate, conditions_conflict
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

    def applies_to(self, row: Mapping[str, Any]) -> bool:
        return all(row.get(key) == value for key, value in self.selected.items())

    def matching_detail_rows(self, records: Iterable[Mapping[str, Any]], entity_id: str) -> _Rows:
        rows = []
        for record in records:
            if record.get("entity_id") != entity_id or record.get("context") not in self.contexts:
                continue
            if record.get("detail_kind") not in {"weapon", "shield", "ammo"}:
                continue
            equipment = (record.get("computed") or {}).get("equipment") or {}
            for values in equipment.get("rows") or ():
                if not self.applies_to(values) or not all(p.matches(values) for p in self.manual):
                    continue
                hits = [i for i, branch in enumerate(self.branches) if all(p.matches(values) for p in branch)]
                if self.branches and not hits:
                    continue
                rows.append({
                    "context": record["context"], "affinity": values.get("affinity"),
                    "upgrade_level": values.get("upgrade_level"), "branches": hits,
                    "values": {k: values.get(k) for k in ("weight", "requirements", "fp_cost",
                                                          "stamina_cost", "status_buildup")},
                })
                if len(rows) == 8:
                    return tuple(rows)
        return tuple(rows)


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
                       if (selected := tuple(row for row in rows if query.applies_to(row)))}
        unknown = [i for i, branch in enumerate(query.branches) if all(p.operator == "not_gt" for p in branch)]
        if unknown and not query.manual and not query.selected:
            recorded = structured.repository.entity_ids_with_stats(query.contexts)
            for eid in structured.eligible_entity_ids(request) - recorded:
                matches[eid] = ({"stat_id": None, "context": "unknown", "branches": unknown,
                                 "values": {}, "unknown": True},)
        if callable(getattr(self.detail, "matching_equipment_configurations", None)):
            defer = bool(getattr(self.detail, "prepared_equipment_filtering", False))
            equipment, ids = self._equipment(structured.eligible_entity_ids(request), not defer and not query.selected)
            if query.selected:
                equipment = self._selected_equipment(sorted(equipment))
            elif defer:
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
            entity_ids=ids, include_configurations=include,
        )

    def _selected_equipment(self, ids: list[str]) -> dict[str, _Rows]:
        # The legacy detail projection caps display at eight. Select the requested level
        # and affinity before that cap, decoding complete records in bounded batches.
        matches = {}
        for start in range(0, len(ids), 16):
            batch = ids[start:start + 16]
            records = self.detail.detail_records_for_entities(batch)
            for eid in batch:
                if rows := self.query.matching_detail_rows(records.get(eid, ()), eid):
                    matches[eid] = rows
        return matches
