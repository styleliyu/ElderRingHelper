"""Bind one displayed equipment configuration to its exact values and source rows."""
from __future__ import annotations

from collections.abc import Mapping, Sequence
import hashlib
import json
import math
import re
from typing import Any

from elden_rag.domain.answer import Evidence, EvidenceSourceRef
from elden_rag.domain.equipment import FIELD_LABELS
from elden_rag.domain.weapon_scaling import scaling_fact, scaling_pointer


CONFIGURATION_PREFIX = "equipment:"
_FIELDS = frozenset(field.partition(".")[0] for field in FIELD_LABELS)
_AXES = ("context", "affinity", "upgrade_level")


def valid_axes(row: Mapping[str, Any]) -> bool:
    """A null axis is explicit on non-infusible equipment and ammunition."""
    if "affinity" not in row or "upgrade_level" not in row:
        return False
    affinity, level = row["affinity"], row["upgrade_level"]
    if affinity is not None and (not isinstance(affinity, str) or affinity.strip().casefold() in ("", "unknown")):
        return False
    return level is None or (type(level) is int and level >= 0)


def has_measurements(values: Mapping[str, Any]) -> bool:
    """Reject invalid measurements even when another supported field is present."""
    if values.keys() != _FIELDS:
        return False
    known = False
    for key, value in values.items():
        if value is None:
            continue
        if key in ("requirements", "status_buildup"):
            if not isinstance(value, Mapping):
                return False
            fields = ((f"{key}.{name}", number) for name, number in value.items())
        else:
            fields = ((key, value),)
        for field, number in fields:
            if field not in FIELD_LABELS or type(number) not in (int, float):
                return False
            if isinstance(number, float) and not math.isfinite(number):
                return False
            known = True
    return known


def _canonical(value: Any) -> bytes:
    return json.dumps(
        value, sort_keys=True, ensure_ascii=False, separators=(",", ":"), allow_nan=False,
    ).encode("utf-8")


def configuration_fact(
    row: Mapping[str, Any], *, build_id: str, entity_id: str, game_version: str,
    sources: Sequence[EvidenceSourceRef], inherited_from: Mapping[str, str] | None = None,
) -> dict[str, Any] | None:
    """Use a separate ID space for detail configurations. These are not rows of the stats table."""
    values = row.get("values")
    if (
        not build_id or not entity_id or not game_version or not sources
        or row.get("entity_id") != entity_id or row.get("unknown") or row.get("stat_id") is not None
        or "inherited_from" in row or "_inheritance" in row
        or not valid_axes(row) or row.get("context") not in ("shared", "pve", "pvp")
        or not isinstance(values, Mapping)
        or row.get("game_version", game_version) != game_version or not has_measurements(values)
        or any(not (ref.source_id and ref.revision and ref.table and ref.record_ids)
               or ref.kind != "fact" for ref in sources)
    ):
        return None
    fact = {key: row[key] for key in _AXES}
    fact.update(values)
    extras = scaling_fact(row, game_version, sources)
    if extras is None:
        return None
    fact.update(extras)
    # A coefficient can be inherited. Its letter grade always belongs to the
    # active release's exact menu band, which has a separate source pointer.
    menu = scaling_pointer(row) if "scaling_grades" in extras else None
    if menu is not None:
        if [ref for ref in sources if ref.table == "MenuValueTableParam"] != [menu]:
            return None
        if inherited_from is None and any(ref.dataset != menu.dataset for ref in sources):
            return None
    if inherited_from is not None:
        if (
            not isinstance(inherited_from, Mapping)
            or inherited_from.keys() != {"dataset", "game_version", "build_id", "entity_id"}
            or any(not isinstance(v, str) or not re.fullmatch(r"[A-Za-z0-9_.:-]+", v) or ".." in v
                   for v in inherited_from.values())
            or (menu is not None and menu.dataset == inherited_from["dataset"])
            or any(ref.dataset != inherited_from["dataset"] for ref in sources if ref != menu)
        ):
            return None
        fact["inherited_from"] = dict(inherited_from)
    pointers = [ref.model_dump(mode="json", exclude_none=True) for ref in sources]
    fingerprint = _canonical((build_id, entity_id, game_version, fact, pointers))
    return {**fact, "configuration_id": CONFIGURATION_PREFIX + hashlib.sha256(fingerprint).hexdigest()}


def matches_detail_configuration(item: Evidence, rows: Sequence[Mapping[str, Any]]) -> bool:
    """A detail citation is usable only while its corresponding displayed row is present."""
    if (
        item.evidence_type != "stat" or item.evidence_kind != "structured_fact" or not item.structured_fact
        or item.strength != "direct" or item.text or item.chunk_id or item.publicly_releasable
        or not item.entity_id or not item.build_id or not item.game_version
        or (item.entity_ids and item.entity_ids != (item.entity_id,))
        or item.evidence_id != item.structured_fact.get("configuration_id")
    ):
        return False
    for row in rows:
        if not isinstance(row, Mapping):
            continue
        try:
            expected = configuration_fact(
                row, build_id=item.build_id, entity_id=item.entity_id, game_version=item.game_version,
                sources=item.source_refs, inherited_from=item.structured_fact.get("inherited_from"),
            )
            if expected is not None and _canonical(item.structured_fact) == _canonical(expected):
                return True
        except (TypeError, ValueError):
            continue
    return False
