"""Filter versioned, row-sourced weapon data absent from older serving projections."""
from __future__ import annotations

from collections.abc import Mapping, Sequence
from typing import Any

from elden_rag.domain.detail_mechanics import EQUIPMENT_PROJECTION_VERSION
from elden_rag.domain.equipment import NumericPredicate, matches_selection, ordinary_selection
from elden_rag.domain.equipment_evidence import has_measurements, valid_axes
from elden_rag.domain.weapon_scaling import (
    ScalingUnavailable, grades_match, scaling_pointer, scaling_terms,
)
from elden_rag.storage.equipment_filtering import DISPLAY_LIMIT, display_configuration
from elden_rag.storage.equipment_sources import iter_equipment_source_rows
from elden_rag.storage.repository import ReadOnlyRepository
from elden_rag.storage.scaling_index import ScalingIndex
from elden_rag.storage.scaling_rows import (
    UpgradeSeries, read_scaling_table, scaling_scope, weapon_parameters,
)


_Group = tuple[str, str, str | None]
_Key = tuple[str, str, str | None, int | None]
_Refs = tuple[dict[str, Any], ...]
_Rows = dict[str, tuple[dict[str, Any], ...]]


def _series_for_page(
    repository: ReadOnlyRepository, requested: set[_Group],
) -> dict[_Group, UpgradeSeries]:
    if not requested:
        return {}
    groups: dict[_Group, UpgradeSeries] = {}
    for key, _, refs in iter_equipment_source_rows(
        repository, tuple({group[0] for group in requested}), tuple({group[1] for group in requested}),
        required_schema=EQUIPMENT_PROJECTION_VERSION,
    ):
        if key[:3] in requested and key[3] is not None:
            groups.setdefault(key[:3], UpgradeSeries()).add(key[3], refs, weapon_parameters(refs))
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
        table = read_scaling_table(repository) if graded else None
    except ScalingUnavailable:
        table = None

    def verified(eid: str, row: Mapping[str, Any], refs: _Refs) -> bool:
        if row.get("is_max_upgrade") is True:
            track = series.get((eid, row.get("context"), row.get("affinity")))
            if not track or track.maximum is None or track.maximum != row.get("upgrade_level"):
                return False
        if "scaling_grades" not in row:
            return True
        if not table or not scaling_pointer(row) or weapon_parameters(refs) is None:
            return False
        expected = table.project(row["scaling_coefficients"], tuple(row["scaling_grades"]))
        return bool(expected and all(row.get(key) == value for key, value in expected.items()))

    return {eid: tuple(refs if refs and verified(eid, row, refs) else ()
                       for row, refs in zip(group, sources[eid], strict=True))
            for eid, group in rows.items()}


def matching_source_configurations(
    repository: ReadOnlyRepository, *, branches: Sequence[Sequence[NumericPredicate]],
    manual: Sequence[NumericPredicate], entity_ids: frozenset[str], contexts: frozenset[str],
    include_configurations: bool, selected: Mapping[str, str | int],
) -> tuple[_Rows, frozenset[str]]:
    if repository.public_only or getattr(repository, "is_mod_guide", False):
        raise ScalingUnavailable("no_equipment_source")
    table = read_scaling_table(repository) if any(key.startswith("scaling.") for key in selected) else None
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

    eligible, ids = scaling_scope(repository, entity_ids, contexts, manual, branches)
    index = getattr(repository, "_scaling_index", None)
    if isinstance(index, ScalingIndex):
        indexed = index.matching(
            repository, table=table, eligible=eligible, contexts=contexts, terms=terms, ordinary=ordinary,
            maximum=maximum, branches=branches, manual=manual, include_configurations=include_configurations,
        )
        if indexed is not None:
            return indexed, ids
    result: _Rows = {}
    unavailable = False
    for batch in repository._batches(tuple(sorted(eligible)), size=64):
        series: dict[_Group, UpgradeSeries] = {}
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
            record_ids = weapon_parameters(refs)
            if maximum:
                track = series.setdefault(key[:3], UpgradeSeries())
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
