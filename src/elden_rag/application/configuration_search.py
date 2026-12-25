"""Resolve numeric filters against one source configuration per match."""
from __future__ import annotations

from collections.abc import Iterable, Mapping
from dataclasses import dataclass, field
from itertools import islice
from typing import Any

from elden_rag.domain.equipment import FIELD_LABELS, NumericPredicate, matches_selection
from elden_rag.domain.weapon_scaling import ScalingUnavailable, requires_source_rows
from elden_rag.retrieval.base import SearchRequest, allowed_stat_contexts
from elden_rag.retrieval.conditions import conditions_conflict
from elden_rag.retrieval.fusion import FusedCandidate
from elden_rag.retrieval.structured import StructuredRetriever
from elden_rag.storage.equipment_filtering import DISPLAY_LIMIT


_Rows = tuple[dict[str, Any], ...]
_Branches = tuple[tuple[NumericPredicate, ...], ...]


def display_configuration_rows(
    owners: Iterable[str], configurations: Mapping[str, _Rows],
) -> list[dict[str, Any]]:
    rows = (dict(row, entity_id=eid) for eid in owners for row in configurations.get(eid, ()))
    return list(islice(rows, DISPLAY_LIMIT))


def restrict_equipment_subjects(
    request: SearchRequest, structured: StructuredRetriever, resolved: tuple[str, ...],
    mentions: tuple[Mapping[str, Any], ...],
) -> frozenset[str]:
    """Expand a shared name within the selected edition, never a specific form."""
    subjects = frozenset(resolved)
    eligible = structured.eligible_entity_ids(request)
    identities = {
        identity
        for mention in mentions if mention.get("kind") == "identity"
        for eid in mention.get("entity_ids", ()) if eid in subjects
        if (identity := structured.entity_metadata(eid).get("identity_id"))
        and identity in mention.get("identity_ids", ())
    }
    if not identities:
        return subjects & eligible
    return frozenset(
        eid for eid in eligible
        if eid in subjects or structured.entity_metadata(eid).get("identity_id") in identities
    )


def configuration_issue(error: ScalingUnavailable) -> tuple[str, str]:
    if str(error) == "unsupported_scaling_grade":
        return (
            "当前库的补正分级表没有该等级，请更换等级或撤销补正条件。",
            "This grade is absent from the selected library’s scaling table. Choose another grade or remove the filter.",
        )
    if str(error) == "unverified_equipment_rows":
        return (
            "当前范围缺少可核实的完整装备配置，无法确认符合条件的武器。",
            "The selected scope lacks verified equipment configurations for this filter.",
        )
    if str(error) == "no_equipment_source":
        return (
            "当前库没有可核验的逐件强化数据，可以撤销装备条件后查找相关说明。",
            "This library has no verified upgrade data for individual weapons. Remove the filter to search the text.",
        )
    return (
        "无法核对当前版本的补正分级表，请撤销补正条件或切换资料库。",
        "The scaling table could not be verified for this version. Remove the scaling filter or switch libraries.",
    )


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
    siblings: dict[str, tuple[str, ...]] = field(default_factory=dict)

    def select_members(
        self, primary: str, members: Iterable[str], structured: StructuredRetriever,
    ) -> None:
        """Keep the true row owner. Only the primary competes for the ranking budget."""
        remaining = DISPLAY_LIMIT
        selected = []
        for eid in dict.fromkeys((primary, *members)):
            rows = self.rows.get(eid, ())[:remaining]
            if not rows:
                continue
            name = structured.entity_metadata(eid).get("name_zh")
            self.rows[eid] = tuple(dict(row, entity_id=eid, entity_name=name) for row in rows)
            remaining -= len(rows)
            if eid != primary:
                selected.append(eid)
            if not remaining:
                break
        if selected:
            self.siblings[primary] = tuple(selected)

    def display_members(
        self, candidates: tuple[FusedCandidate, ...], entities: Mapping[str, Any],
    ) -> tuple[FusedCandidate, ...]:
        """Recheck group membership against this release before folding and pagination."""
        if not self.siblings:
            return candidates
        displayed = {candidate.entity_id for candidate in candidates}
        extra = []
        for parent in candidates:
            owner = entities.get(parent.entity_id) or {}
            if not owner.get("identity_id") or not owner.get("entity_type") or owner.get("fold_key"):
                continue
            for eid in self.siblings.get(parent.entity_id, ()):
                item = entities.get(eid) or {}
                if (eid in displayed or item.get("fold_key") or item.get("identity_id") != owner["identity_id"]
                        or item.get("entity_type") != owner["entity_type"] or not self.rows.get(eid)):
                    continue
                displayed.add(eid)
                stat_id = self.rows[eid][0].get("stat_id")
                extra.append(FusedCandidate(
                    entity_id=eid, build_id=parent.build_id, score=0.0, channels=("structured",),
                    matched_fields=("numeric_conditions",), evidence_ids=(stat_id,) if stat_id else (),
                    diagnostics={"configuration_member": True, "player_weight_missing": True},
                ))
        return (*candidates, *extra)

    def find(self, request: SearchRequest, structured: StructuredRetriever) -> None:
        query = self.query
        if requires_source_rows(query.selected):
            # Aggregate stats have neither the grade table nor the complete upgrade series.
            if not callable(getattr(self.detail, "matching_equipment_configurations", None)):
                raise ScalingUnavailable("no_equipment_source")
            allowed = structured.eligible_entity_ids(request)
            equipment, _ = self._equipment(allowed, True)
            self.rows = {
                eid: query.label_rows(selected)
                for eid, rows in equipment.items()
                if eid in allowed and (selected := tuple(row for row in rows if matches_selection(row, query.selected)))
            }
            return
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

    def load_groups(
        self, groups: list[tuple[str, list[str]]], *, include_members: bool,
    ) -> None:
        """Only fetch a variant when its owner has a free display slot."""
        if not self.deferred:
            return
        self.load(eid for eid, _ in groups)
        if include_members and self.deferred:
            self.load(
                member for eid, members in groups if 0 < len(self.rows.get(eid, ())) < DISPLAY_LIMIT
                for member in members if member != eid
            )

    def load(self, entities: Iterable[str]) -> None:
        pending = frozenset(self.deferred.intersection(entities))
        if pending:
            loaded, _ = self._equipment(pending, True)
            self.rows.update({eid: self.query.label_rows(rows) for eid, rows in loaded.items()})
            self.deferred.difference_update(pending)

    def _equipment(self, ids: frozenset[str], include: bool) -> tuple[dict[str, _Rows], frozenset[str]]:
        rows, owners = self.detail.matching_equipment_configurations(
            branches=self.query.branches, manual=self.query.manual, contexts=self.query.contexts,
            entity_ids=ids, include_configurations=include, selected=self.query.selected,
        )
        return {eid: row for eid, row in rows.items() if eid in ids}, owners & ids
