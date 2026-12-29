"""Read verified weapon configurations after exclusions, before folding or display limits."""
from __future__ import annotations

from collections.abc import Mapping, Sequence
from typing import Any

from elden_rag.domain.detail_mechanics import EQUIPMENT_PROJECTION_VERSION
from elden_rag.domain.equipment import NumericPredicate, matches_selection
from elden_rag.domain.equipment_evidence import has_measurements
from elden_rag.domain.weapon_scaling import ScalingUnavailable, scaling_terms
from elden_rag.storage.detail_repository import DetailReadOnlyRepository
from elden_rag.storage.equipment_filtering import DISPLAY_LIMIT, display_configuration
from elden_rag.storage.equipment_sources import iter_equipment_source_rows
from elden_rag.storage.scaling_rows import UpgradeSeries, read_scaling_table
from elden_rag.storage.weapon_matrix import AFFINITIES, _parameters


_Track = tuple[str, str, str]
_Coordinate = tuple[str, str, str, int]
_Selection = Mapping[str, str | int]
_Rows = tuple[dict[str, Any], ...]
_LEVELS = tuple(str(level) for level in range(26))


def _enumeration(value: str | int, allowed: Sequence[str]) -> frozenset[str]:
    """Only accept a complete, canonical list. Dropping one bad item would widen the search."""
    items = value.split(",") if isinstance(value, str) else []
    values = frozenset(items)
    if len(values) < 2 or len(values) != len(items) or not values.issubset(allowed):
        raise ScalingUnavailable("unverified_equipment_rows")
    return values


def _split_selection(selected: _Selection) -> tuple[_Selection, frozenset[str], frozenset[int]]:
    positive = dict(selected)
    affinities: frozenset[str] = frozenset()
    levels: frozenset[int] = frozenset()
    if "excluded_affinities" in positive:
        affinities = _enumeration(positive.pop("excluded_affinities"), AFFINITIES)
    elif "excluded_affinity" in positive:
        affinity = positive.pop("excluded_affinity")
        if not isinstance(affinity, str) or affinity not in AFFINITIES:
            raise ScalingUnavailable("unverified_equipment_rows")
        affinities = frozenset((affinity,))
    if "excluded_upgrade_levels" in positive:
        items = _enumeration(positive.pop("excluded_upgrade_levels"), _LEVELS)
        levels = frozenset(map(int, items))
    elif "excluded_upgrade_level" in positive:
        level = positive.pop("excluded_upgrade_level")
        if type(level) is not int or not 0 <= level <= 25:
            raise ScalingUnavailable("unverified_equipment_rows")
        levels = frozenset((level,))
    if (not (affinities or levels) or any(key.startswith("excluded_") for key in positive)
            or positive.get("affinity") in affinities or positive.get("upgrade_level") in levels):
        raise ScalingUnavailable("unverified_equipment_rows")
    return positive, affinities, levels


def _meets(
    predicates: Sequence[NumericPredicate], values: Mapping[str, Any], omitted: set[str], effects: bool,
) -> bool:
    for predicate in predicates:
        group, _, attribute = predicate.field.partition(".")
        if group in omitted or predicate.field in omitted:
            return False
        value = values.get(group)
        if attribute:
            value = value.get(attribute) if isinstance(value, Mapping) else None
        if value is None and group == "status_buildup" and predicate.operator == "not_gt":
            continue
        if type(value) not in (float, int) or value < 0 or not predicate.matches(values):
            return False
        if group == "status_buildup" and value > 0 and not effects:
            return False
    return True


def matching_weapon_rows(
    detail: DetailReadOnlyRepository, owners: Mapping[str, str | None], *,
    selected: _Selection, contexts: frozenset[str], manual: Sequence[NumericPredicate],
    branches: Sequence[Sequence[NumericPredicate]],
) -> dict[str, _Rows]:
    """Read original parameter coordinates. Never subtract a weapon ID or a capped list of display rows."""
    positive, excluded_affinities, excluded_levels = _split_selection(selected)
    maximum = positive.get("upgrade_level") == "max"
    table = read_scaling_table(detail) if any(k.startswith("scaling.") for k in positive) else None
    terms = scaling_terms(positive, table.layout) if table else {}
    result: dict[str, _Rows] = {}
    unavailable = False
    for batch in detail._batches(tuple(sorted(owners)), size=64):
        tracks: dict[_Track, UpgradeSeries] = {}
        pending: dict[_Coordinate, dict[str, Any]] = {}
        seen: set[_Coordinate] = set()
        covered: set[str] = set()
        variants: set[tuple[str, str]] = set()
        for (eid, context, affinity, level), row, refs in iter_equipment_source_rows(
            detail, batch, tuple(sorted(contexts)), required_schema=EQUIPMENT_PROJECTION_VERSION, weapon_only=True,
        ):
            if eid not in owners or context not in contexts:
                continue
            covered.add(eid)
            if affinity != "standard":
                variants.add((eid, context))
            if affinity not in AFFINITIES or type(level) is not int or level < 0:
                if maximum and affinity in AFFINITIES:
                    tracks.setdefault((eid, context, affinity), UpgradeSeries()).valid = False
                unavailable = True
                continue
            if (affinity in excluded_affinities or affinity != positive.get("affinity", affinity)
                    or owners[eid] is not None and owners[eid] != affinity):
                continue
            track = (eid, context, affinity)
            coordinate = (*track, level)
            parameters = _parameters(eid, affinity, refs)
            skipped = row.get("not_applicable_fields", ())
            if (row.get("member_id", eid) != eid or row.get("detail_kind", "weapon") != "weapon"
                    or row.get("withdrawn", False) is not False or row.get("revoked", False) is not False
                    or row.get("reviewed", True) is not True or "inherited_from" in row or "_inheritance" in row
                    or not isinstance(skipped, (list, tuple)) or any(not isinstance(k, str) for k in skipped)
                    or "affinity" in skipped or "upgrade_level" in skipped):
                parameters = None
            if maximum:
                # Establish the highest level before excluding any levels or
                # applying a numeric/grade predicate. A lower match is not max.
                tracks.setdefault(track, UpgradeSeries()).add(level, refs, parameters)
            if coordinate in seen:
                pending.pop(coordinate, None)
                unavailable = True
                continue
            seen.add(coordinate)
            if parameters is None or parameters[1] < level or level > 25:
                unavailable = True
                continue
            if level in excluded_levels or not maximum and level != positive.get("upgrade_level", level):
                continue
            omitted = set(skipped)
            effects = any(ref.get("table") == "SpEffectParam" for ref in refs)
            display = display_configuration(context, row, [])
            values = display["values"]
            if not has_measurements(values):
                unavailable = True
                continue
            if not _meets(manual, values, omitted, effects):
                continue
            hits = [i for i, branch in enumerate(branches) if _meets(branch, values, omitted, effects)]
            if branches and not hits:
                continue
            display["branches"] = hits
            if table:
                if ("scaling_coefficients" in omitted
                        or any(f"scaling_coefficients.{field}" in omitted for field in terms)):
                    unavailable = True
                    continue
                grades = table.project(row.get("scaling_coefficients"), tuple(terms))
                if not grades:
                    unavailable = True
                    continue
                display.update(grades)
            pending[coordinate] = display

        unavailable |= len(covered) < len(batch)
        maxima = {}
        for track, series in tracks.items():
            highest = series.maximum
            if highest == 25 or (highest == 10 and track[2] == "standard" and track[:2] not in variants):
                maxima[track] = highest
            else:
                unavailable = True
        for (eid, context, affinity, level), display in pending.items():
            if maximum:
                if maxima.get((eid, context, affinity)) != level:
                    continue
                display["is_max_upgrade"] = True
            if not matches_selection(display, positive):
                continue
            rows = result.get(eid, ())
            if len(rows) < DISPLAY_LIMIT:
                result[eid] = (*rows, display)
    if unavailable and not result:
        raise ScalingUnavailable("unverified_equipment_rows")
    return result
