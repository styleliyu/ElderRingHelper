"""Resolve numeric filters against one source configuration per match."""
from __future__ import annotations

from collections.abc import Iterable, Mapping
from dataclasses import dataclass, field
from itertools import islice
from typing import Any

from elden_rag.application.search_public_stats import verified_configurations
from elden_rag.domain.equipment import FIELD_LABELS, NumericPredicate, matches_selection
from elden_rag.domain.weapon_scaling import ScalingUnavailable, requires_source_rows
from elden_rag.retrieval.base import SearchRequest, allowed_stat_contexts, shared_game_search, validate_condition_limits
from elden_rag.retrieval.conditions import conditions_conflict
from elden_rag.retrieval.equipment_language import form_affinity
from elden_rag.retrieval.fusion import FusedCandidate
from elden_rag.retrieval.structured import StructuredRetriever
from elden_rag.storage.equipment_filtering import DISPLAY_LIMIT


_Rows = tuple[dict[str, Any], ...]
_Branches = tuple[tuple[NumericPredicate, ...], ...]


def _paired_projection(repository: Any, detail: Any) -> bool:
    rag, manifest = getattr(repository, "manifest", None), getattr(detail, "manifest", None)
    if not isinstance(rag, Mapping) or not isinstance(manifest, Mapping):
        return False
    baseline = manifest.get("rag_baseline")
    return bool(
        isinstance(baseline, Mapping) and baseline.get("build_id") and baseline.get("database_sha256")
        and baseline["build_id"] == getattr(repository, "build_id", None)
        and rag.get("active_build_id", baseline["build_id"]) == baseline["build_id"]
        and baseline["database_sha256"] == rag.get("database_sha256")
        and ("manifest_sha256" not in baseline or baseline["manifest_sha256"] == rag.get("manifest_sha256"))
        and ("active_build_id" not in manifest or manifest["active_build_id"] == getattr(detail, "build_id", None))
    )


def _member_affinities(ids: frozenset[str], structured: StructuredRetriever) -> dict[str, str]:
    forms = {}
    for eid in ids:
        member = structured.entity_metadata(eid)
        if (member.get("identity_id") and member.get("entity_type") in ("weapon", "shield")
                and (affinity := form_affinity(member.get("form_id")))):
            forms[eid] = affinity
    return forms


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
        if (member := structured.entity_metadata(eid))
        and (identity := member.get("identity_id"))
        and identity in mention.get("identity_ids", ())
        # Some editions index the exact form title as a shared identity alias.
        and not (not member.get("identity_primary") and str(member.get("form_id") or "").startswith("affinity:")
                 and member["form_id"] in mention.get("form_ids", ()))
    }
    if not identities:
        return subjects & eligible
    return frozenset(
        eid for eid in eligible
        if eid in subjects or structured.entity_metadata(eid).get("identity_id") in identities
    )


def configuration_issue(error: ScalingUnavailable) -> tuple[str, str]:
    if str(error) == "public_equipment_unavailable":
        return (
            "公开资料无法核实这项配置。可撤销条件后按名称查找。",
            "The public catalogue cannot verify this configuration. Remove the configuration filter to search by name.",
        )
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
        alternatives = request.condition_branches
        groups = conditions.get("branches", ())
        validate_condition_limits(groups, alternatives, request.numeric_conditions)
        automatic = tuple(tuple(NumericPredicate(**atom) for atom in branch) for branch in groups)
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

    def selected_rows(self, rows: _Rows, form: str | None) -> _Rows:
        verified = []
        for row in rows:
            if row.get("context") not in self.contexts:
                continue
            if form and "affinity" in row and row["affinity"] is None:
                # A Mod can store affinity on the member. Preserve the null axis for source lookup.
                if matches_selection(dict(row, affinity=form), self.selected):
                    verified.append(dict(row, form_affinity=form))
            elif (not form or row.get("affinity") == form) and matches_selection(row, self.selected):
                verified.append(row)
        return tuple(verified)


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
        allowed = structured.eligible_entity_ids(request)
        repository = getattr(structured, "repository", None)
        public = shared_game_search(request, repository) or getattr(repository, "public_only", False)
        paired = _paired_projection(repository, self.detail)
        # A mounted projection must match before reading even a single +N row.
        # Public readers can still supply their own structured numeric records.
        if public or getattr(self.detail, "public_only", False) or (hasattr(self.detail, "manifest") and not paired):
            self.detail = None
        forms = _member_affinities(allowed, structured) if query.selected and paired and self.detail is not None else {}
        if forms and (affinity := query.selected.get("affinity")):
            # The primary's aggregate table may repeat configurations owned by other forms.
            allowed = frozenset(eid for eid in allowed if eid not in forms or forms[eid] == affinity)
        if requires_source_rows(query.selected):
            # Aggregate stats have neither the grade table nor the complete upgrade series.
            if not callable(getattr(self.detail, "matching_equipment_configurations", None)):
                raise ScalingUnavailable("no_equipment_source")
            matches = {}
        else:
            matches = structured.matching_configurations(request, query.branches)
            if getattr(repository, "public_only", False) and not getattr(repository, "is_mod_guide", False):
                if (request.filters._named_shared_weight and request.stat_context == "shared" and not query.manual
                        and not query.selected and query.automatic and all(
                            branch and all(atom.field == "weight" for atom in branch) for branch in query.automatic
                        ) and (getattr(repository, "manifest", None) or {}).get("public_only") is not True):
                    # A redacted named-weight intersection has its own live,
                    # owner-bound weight + theme proof. It authorizes no other field.
                    matches = {
                        eid: tuple({**row, "values": {"weight": row["values"]["weight"]}} for row in rows)
                        for eid, rows in matches.items() if structured.matching_theme_facts(request, eid)
                    }
                else:
                    matches = verified_configurations(repository, matches)
        unknown = [i for i, branch in enumerate(query.branches) if all(p.operator == "not_gt" for p in branch)]
        if unknown and not query.manual and not query.selected:
            recorded = structured.repository.entity_ids_with_stats(query.contexts)
            for eid in allowed - recorded:
                matches[eid] = ({"stat_id": None, "context": "unknown", "branches": unknown,
                                 "values": {}, "unknown": True},)
        if callable(getattr(self.detail, "matching_equipment_configurations", None)):
            defer = bool(getattr(self.detail, "prepared_equipment_filtering", False)) and not query.selected
            matching_forms = frozenset(eid for eid, value in forms.items() if value == query.selected.get("affinity"))
            equipment, ids = self._equipment(allowed - matching_forms, not defer)
            if matching_forms:
                # Drop only the already proven member constraint. Keep every other bound in storage.
                remaining = {k: v for k, v in query.selected.items() if k != "affinity"}
                extra, owners = self._equipment(matching_forms, True, selected=remaining)
                equipment.update(extra)
                ids |= owners
            if defer:
                self.deferred.update(equipment)
            matches = {eid: rows for eid, rows in matches.items() if eid not in ids}
            matches.update(equipment)
        if query.selected:
            matches = {eid: selected for eid, rows in matches.items()
                       if eid in allowed and (selected := query.selected_rows(rows, forms.get(eid)))}
            if public and not matches:
                raise ScalingUnavailable("public_equipment_unavailable")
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

    def _equipment(
        self, ids: frozenset[str], include: bool, *, selected: Mapping[str, str | int] | None = None,
    ) -> tuple[dict[str, _Rows], frozenset[str]]:
        if not ids:
            return {}, frozenset()
        rows, owners = self.detail.matching_equipment_configurations(
            branches=self.query.branches, manual=self.query.manual, contexts=self.query.contexts,
            entity_ids=ids, include_configurations=include,
            selected=self.query.selected if selected is None else selected,
        )
        return {eid: row for eid, row in rows.items() if eid in ids}, owners & ids
