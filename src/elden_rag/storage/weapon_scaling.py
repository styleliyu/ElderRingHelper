"""Filter versioned, row-sourced weapon data absent from older serving projections."""
from __future__ import annotations

from collections.abc import Mapping, Sequence
from dataclasses import dataclass
import hashlib
import json
import re
from typing import Any

from elden_rag.domain.detail_mechanics import EQUIPMENT_PROJECTION_VERSION
from elden_rag.domain.equipment import NumericPredicate, matches_selection, ordinary_selection
from elden_rag.domain.equipment_evidence import has_measurements, valid_axes
from elden_rag.domain.weapon_scaling import (
    ScalingTable, ScalingUnavailable, grades_match, parse_scaling_table, scaling_layout,
    scaling_pointer, scaling_terms,
)
from elden_rag.storage.equipment_filtering import DISPLAY_LIMIT, display_configuration
from elden_rag.storage.equipment_sources import iter_equipment_source_rows
from elden_rag.storage.repository import ReadOnlyRepository


_Group = tuple[str, str, str | None]
_Key = tuple[str, str, str | None, int | None]
_Refs = tuple[dict[str, Any], ...]
_Rows = dict[str, tuple[dict[str, Any], ...]]
_ParameterPair = tuple[str, int, str, str]


def _table(repository: ReadOnlyRepository) -> ScalingTable:
    options = repository.manifest.get("options")
    version = options.get("detail_game_version") if isinstance(options, Mapping) else None
    if repository.public_only or not isinstance(version, str) or not repository._table_exists("entry_enrichments"):
        raise ScalingUnavailable("no_scaling_table")
    layout = scaling_layout(version)
    rows = repository._ro_conn().execute(
        "SELECT section_json FROM entry_enrichments WHERE build_id=? AND entity_id=? "
        "AND kind='mechanic' AND visibility='local_only' LIMIT 2",
        (repository.build_id, layout.source_id),
    ).fetchall()
    if len(rows) != 1 or not isinstance(rows[0][0], str):
        raise ScalingUnavailable("no_unique_scaling_table")
    raw = rows[0][0]
    try:
        section = json.loads(raw)
    except ValueError as exc:
        raise ScalingUnavailable("invalid_scaling_table") from exc
    return parse_scaling_table(layout, section, "sha256:" + hashlib.sha256(raw.encode()).hexdigest())


def _weapons(refs: _Refs) -> _ParameterPair | None:
    param = [ref for ref in refs if ref["table"] == "EquipParamWeapon"]
    rates = [ref for ref in refs if ref["table"] == "ReinforceParamWeapon"]
    if len(param) != 1 or len(rates) != 1:
        return None
    if not all(re.fullmatch(r"[0-9]{1,20}", ref["record_id"])
               and re.fullmatch(r"[A-Za-z0-9_.:-]+", ref["source_id"]) and ".." not in ref["source_id"]
               for ref in (param[0], rates[0])):
        return None
    return param[0]["record_id"], int(rates[0]["record_id"]), param[0]["revision"], rates[0]["revision"]


@dataclass(slots=True)
class _Series:
    """The highest recorded level requires the whole track, before any other filters."""

    base: _ParameterPair | None = None
    levels: int = 0
    valid: bool = True

    def add(self, level: int, refs: _Refs, ids: _ParameterPair | None) -> None:
        if (ids is None or level > 25 or ids[1] < level or (self.levels & (1 << level))
                or any(not ref["_inheritance"].complete_series for ref in refs if "_inheritance" in ref)):
            self.valid = False
            return
        base = ids[0], ids[1] - level, ids[2], ids[3]
        if self.base is not None and self.base != base:
            self.valid = False
        self.base = base
        self.levels |= 1 << level

    @property
    def maximum(self) -> int | None:
        if not self.valid or self.levels <= 1 or self.levels & (self.levels + 1):
            return None
        return self.levels.bit_length() - 1


def _series_for_page(
    repository: ReadOnlyRepository, requested: set[_Group],
) -> dict[_Group, _Series]:
    if not requested:
        return {}
    groups: dict[_Group, _Series] = {}
    for key, _, refs in iter_equipment_source_rows(
        repository, tuple({group[0] for group in requested}), tuple({group[1] for group in requested}),
        required_schema=EQUIPMENT_PROJECTION_VERSION,
    ):
        if key[:3] in requested and key[3] is not None:
            groups.setdefault(key[:3], _Series()).add(key[3], refs, _weapons(refs))
    return groups


def check_scaling_sources(
    repository: ReadOnlyRepository, rows: Mapping[str, Sequence[Mapping[str, Any]]],
    sources: dict[str, tuple[_Refs, ...]],
) -> dict[str, tuple[_Refs, ...]]:
    """Rebind page evidence to the exact table and complete reinforcement track."""
    maxima = {(eid, row.get("context"), row.get("affinity")) for eid, group in rows.items()
              for row in group if row.get("is_max_upgrade") is True and valid_axes(row)
              and isinstance(row.get("context"), str)}
    graded = any("scaling_grades" in row for group in rows.values() for row in group)
    if not maxima and not graded:
        return sources
    series = _series_for_page(repository, maxima)
    try:
        table = _table(repository) if graded else None
    except ScalingUnavailable:
        table = None

    def verified(eid: str, row: Mapping[str, Any], refs: _Refs) -> bool:
        if row.get("is_max_upgrade") is True:
            track = series.get((eid, row.get("context"), row.get("affinity")))
            if not track or track.maximum is None or track.maximum != row.get("upgrade_level"):
                return False
        if "scaling_grades" not in row:
            return True
        if not table or not scaling_pointer(row) or _weapons(refs) is None:
            return False
        expected = table.project(row["scaling_coefficients"], tuple(row["scaling_grades"]))
        return bool(expected and all(row.get(key) == value for key, value in expected.items()))

    return {eid: tuple(refs if refs and verified(eid, row, refs) else ()
                       for row, refs in zip(group, sources[eid], strict=True))
            for eid, group in rows.items()}


def _scope(
    repository: ReadOnlyRepository, entity_ids: frozenset[str], contexts: frozenset[str],
    manual: Sequence[NumericPredicate], branches: Sequence[Sequence[NumericPredicate]],
) -> tuple[frozenset[str], frozenset[str]]:
    projection = getattr(repository, "_serving_reads", None)
    if projection is not None and projection.kind == "detail":
        # Use the projection to narrow the owners only. Never cap displayed rows
        # before checking their coefficient, upgrade level and raw provenance.
        numeric = bool(branches or manual)
        candidates, ids = projection.equipment(
            branches=branches, manual=manual, entity_ids=entity_ids if numeric else frozenset(),
            contexts=contexts, include_configurations=False, selected=None,
        )
        return (frozenset(candidates) if numeric else entity_ids & ids), ids
    ids = frozenset(row[0] for row in repository._ro_conn().execute(
        "SELECT DISTINCT entity_id FROM detail_records WHERE build_id=? "
        "AND detail_kind IN ('weapon','shield','ammo')", (repository.build_id,),
    ))
    return entity_ids & ids, ids


def matching_source_configurations(
    repository: ReadOnlyRepository, *, branches: Sequence[Sequence[NumericPredicate]],
    manual: Sequence[NumericPredicate], entity_ids: frozenset[str], contexts: frozenset[str],
    include_configurations: bool, selected: Mapping[str, str | int],
) -> tuple[_Rows, frozenset[str]]:
    if repository.public_only or getattr(repository, "is_mod_guide", False):
        raise ScalingUnavailable("no_equipment_source")
    table = _table(repository) if any(key.startswith("scaling.") for key in selected) else None
    terms = scaling_terms(selected, table.layout) if table else {}
    ordinary = ordinary_selection(selected)
    maximum = selected.get("upgrade_level") == "max"
    # A highest-level request must authenticate every level, including misses.
    # Other grade searches can skip validating references for definite misses.
    possible = table.grade_filter(terms) if table and not maximum else None
    verified = False

    def needs_source(row: Mapping[str, Any]) -> bool:
        # If even the first available measurement is unverifiable, distinguish
        # the absence of evidence from a measured zero-result selection.
        return not verified or possible is None or possible(row)

    eligible, ids = _scope(repository, entity_ids, contexts, manual, branches)
    result: _Rows = {}
    unavailable = False
    for batch in repository._batches(tuple(sorted(eligible)), size=64):
        series: dict[_Group, _Series] = {}
        pending: dict[_Key, dict[str, Any]] = {}
        seen: set[_Key] = set()
        covered: set[str] = set()
        for key, row, refs in iter_equipment_source_rows(
            repository, batch, tuple(contexts), required_schema=EQUIPMENT_PROJECTION_VERSION,
            row_filter=needs_source,
        ):
            eid, context, _, level = key
            covered.add(eid)
            if level is None or (ordinary and not matches_selection(row, ordinary)):
                continue
            if key in seen:
                pending.pop(key, None)
                if maximum:
                    series[key[:3]].valid = False
                unavailable = True
                continue
            seen.add(key)
            if verified and not refs and possible and not possible(row):
                continue
            record_ids = _weapons(refs)
            if maximum:
                track = series.setdefault(key[:3], _Series())
                track.add(level, refs, record_ids)
                if not track.valid:
                    continue
            if not all(p.matches(row) for p in manual):
                continue
            hits = [i for i, branch in enumerate(branches) if all(p.matches(row) for p in branch)]
            if branches and not hits:
                continue
            display = display_configuration(context, row, hits)
            if record_ids is None or not has_measurements(display["values"]):
                unavailable = True
                continue
            if table:
                fields = table.project(row.get("scaling_coefficients"), tuple(terms))
                if not fields:
                    unavailable = True
                    continue
                verified = True
                if not grades_match(fields["scaling_grades"], terms, table.layout):
                    continue
                display.update(fields)
            if maximum:
                # Keep at most one matching candidate per affinity, even for
                # unordered tracks. The final maximum is checked independently.
                key = (*key[:3], None)
                if key in pending and pending[key]["upgrade_level"] > level:
                    continue
            pending[key] = display
        unavailable |= len(covered) < len(batch)
        if maximum:
            unavailable |= any(track.maximum is None for track in series.values())
        for key, display in pending.items():
            if maximum:
                if series[key[:3]].maximum != display["upgrade_level"]:
                    continue
                display["is_max_upgrade"] = True
            configs = result.setdefault(key[0], ())
            if include_configurations and len(configs) < DISPLAY_LIMIT:
                result[key[0]] = (*configs, display)
    if unavailable and not result:
        raise ScalingUnavailable("unverified_equipment_rows")
    return result, ids
