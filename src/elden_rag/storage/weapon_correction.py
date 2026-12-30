"""Local growth ratios for one recorded vanilla weapon configuration."""
from __future__ import annotations

from collections.abc import Mapping
from dataclasses import dataclass
import json
import math
from pathlib import Path
from typing import Any, Literal
from xml.etree import ElementTree as ET

from pydantic import Field

from elden_rag.domain.p0 import StrictModel
from elden_rag.storage.map_points import _file
from elden_rag.storage.map_routes import _local_record
from elden_rag.storage.weapon_matrix import MatrixPoint


_Damage = Literal["physical", "magic", "fire", "lightning", "holy"]
_Status = Literal["bleed", "poison", "sleep", "madness"]
_Stat = Literal["strength", "dexterity", "intelligence", "faith", "arcane"]
_DAMAGE: dict[_Damage, str] = {
    "physical": "Physics", "magic": "Magic", "fire": "Fire", "lightning": "Thunder", "holy": "Dark",
}
_STATUS: dict[_Status, str] = {
    "bleed": "Blood", "poison": "Poison", "sleep": "Sleep", "madness": "Madness",
}
# Vanilla melee categories supporting a conventional two-handed grip. Paired
# weapons and perfume bottles can still have intrinsic buildup in one hand.
TWO_HAND_MELEE = frozenset({
    1, 3, 5, 7, 9, 11, 13, 14, 15, 16, 17, 19, 21, 23, 24, 25, 28, 29, 31, 39, 41, 93, 94,
})
_STATUS_WEAPONS = TWO_HAND_MELEE | {35, 37, 88, 89, 91, 92, 95}
OVERRIDE_RULES = frozenset({20010103, 20010104, 20010105})
_STATS: dict[_Stat, str] = {
    "strength": "Strength", "dexterity": "Dexterity", "intelligence": "Magic", "faith": "Faith", "arcane": "Luck",
}
WEAPON_FIELDS = {
    "attackElementCorrectId": "s32",
    **{f"correctType_{name}": "u8" for name in (*_DAMAGE.values(), *_STATUS.values())},
}
_RULE_FIELDS = {
    f"{prefix}{stat}{suffix}_by{damage}": kind
    for damage in _DAMAGE.values() for stat in _STATS.values()
    for prefix, suffix, kind in (
        ("is", "Correct", "u8"), ("overwrite", "CorrectRate", "s16"), ("Influence", "CorrectRate", "s16"),
    )
}
_GRAPH_FIELDS = {
    f"{name}{i}": "f32" for i in range(5) for name in ("stageMaxVal", "stageMaxGrowVal", "adjPt_maxGrowVal")
}
_Curve = tuple[float, ...]


class AttackScaling(StrictModel):
    """Effective growth per matrix coefficient, indexed from one attribute point."""

    curves: tuple[_Curve, ...]
    channels: dict[_Damage, dict[_Stat, int]]
    # Keys refer to curves above. Offset zero is effective Strength 100.
    strength_curves: dict[str, _Curve] | None = Field(default=None, exclude_if=lambda value: value is None)


class StatusScaling(StrictModel):
    """Indices into this object's Arcane curves for intrinsic weapon buildup."""

    curves: tuple[_Curve, ...]
    channels: dict[_Status, int]


class SpellScaling(StrictModel):
    """Single-hand catalyst scaling when all five attack elements agree."""

    curve: _Curve
    attributes: tuple[_Stat, ...]


def _table(
    root: Path, tables: list[dict[str, Any]], name: str, fields: dict[str, str],
    *, selected: set[int] | None = None,
) -> dict[int, dict[str, str]]:
    table, = (t for t in tables if t["name"] == name)
    path = root / table["path"]
    limit = 12000 if name == "SpEffectParam" and selected is not None else 4096
    if (not path.is_relative_to(root) or path.name != f"{name}.param.xml"
            or not 0 < table["rows"] <= limit):
        raise ValueError("invalid correction table")
    xml = ET.fromstring(_file(path, table["sha256"]))
    defaults = {}
    for column in xml.findall("./fields/field"):
        key = column.get("name")
        if key not in fields:
            continue
        if key in defaults or column.get("type") != fields[key]:
            raise ValueError("ambiguous correction column")
        defaults[key] = column.attrib["defaultValue"]
    if defaults.keys() != fields.keys():
        raise ValueError("missing correction column")
    records = xml.findall("./rows/row")
    if len(records) != table["rows"]:
        raise ValueError("incomplete correction table")
    rows = {}
    for row in records:
        index = int(row.attrib["id"])
        if selected is not None and index not in selected:
            continue
        if index in rows:
            raise ValueError("ambiguous correction row")
        rows[index] = {key: row.get(key, default) for key, default in defaults.items()}
    if selected is not None and rows.keys() != selected:
        raise ValueError("incomplete correction table")
    return rows


def _curve(graph: dict[str, str], *, scores: range = range(1, 100)) -> _Curve | None:
    """Use the left endpoint's signed exponent. Never extrapolate a missing range."""
    stops = [float(graph[f"stageMaxVal{i}"]) for i in range(5)]
    growth = [float(graph[f"stageMaxGrowVal{i}"]) for i in range(5)]
    powers = [float(graph[f"adjPt_maxGrowVal{i}"]) for i in range(4)]
    if (not all(math.isfinite(v) for v in (*stops, *growth, *powers))
            or stops[0] != 1 or stops[-1] < scores[-1] or any(not v.is_integer() for v in stops)
            or any(a >= b for a, b in zip(stops, stops[1:]))
            or growth[0] < 0 or any(a > b for a, b in zip(growth, growth[1:]))):
        return None
    values = []
    segment = 0
    for score in scores:
        while score > stops[segment + 1]:
            segment += 1
        left, right = stops[segment], stops[segment + 1]
        t = (score - left) / (right - left)
        power = powers[segment]
        if power < 0:
            t = 1 - (1 - t) ** (-power)
        elif power > 0:
            t = t ** power
        values.append((growth[segment] + t * (growth[segment + 1] - growth[segment])) / 100)
    return tuple(values)


def _measure(row: Mapping[str, Any], group: str, key: str) -> float | None:
    omitted = row.get("not_applicable_fields", ())
    source = row.get(group)
    if (not isinstance(omitted, (list, tuple)) or group in omitted or f"{group}.{key}" in omitted
            or not isinstance(source, Mapping)):
        return None
    value = source.get(key)
    if type(value) not in (int, float) or value < 0 or not math.isfinite(value):
        return None
    return value


def _participants(
    rule: dict[str, str], damage: str, row: Mapping[str, Any], *,
    baseline: Mapping[str, Any] | None = None,
) -> dict[_Stat, float] | None:
    stats: dict[_Stat, float] = {}
    for stat, name in _STATS.items():
        enabled = rule[f"is{name}Correct_by{damage}"]
        if enabled == "0":
            continue
        if enabled != "1" or rule[f"Influence{name}CorrectRate_by{damage}"] != "100":
            return None
        override = rule[f"overwrite{name}CorrectRate_by{damage}"]
        coefficient = _measure(row, "scaling_coefficients", stat)
        if coefficient is None:
            return None
        if override == "-1":
            if coefficient > 0:
                stats[stat] = 1.0
            continue
        # These vanilla physical channels replace the +0 coefficient, retaining
        # the upgrade factor. Other channels keep the ordinary matrix coefficient.
        if (baseline is None or damage != "Physics" or stat not in ("intelligence", "faith")
                or override != "5" or not coefficient):
            return None
        base = _measure(baseline, "scaling_coefficients", stat)
        if not base:
            return None
        stats[stat] = 0.05 / base
    return stats


def _spell_scaling(
    weapon: Mapping[str, int], row: Mapping[str, Any], rule: dict[str, str], graphs: dict[int, dict[str, str]],
) -> SpellScaling | None:
    kind = weapon.get("wepType")
    flags = (weapon.get("enableMagic"), weapon.get("enableMiracle"))
    if not ((kind == 57 and flags in ((1, 0), (1, 1))) or (kind == 61 and flags == (0, 1))):
        return None
    # The Carian Sorcery Sword and other mixed-channel weapons cannot be
    # summarised with a single casting value.
    graph_ids = {weapon.get(f"correctType_{name}") for name in _DAMAGE.values()}
    if len(graph_ids) != 1:
        return None
    graph_id = graph_ids.pop()
    if graph_id not in (12, 14, 15, 16) or graph_id not in graphs:
        return None
    stats = _participants(rule, "Magic", row)
    if not stats or any(_participants(rule, name, row) != stats for name in _DAMAGE.values()):
        return None
    curve = _curve(graphs[graph_id])
    if curve and curve[0] == 0 and curve[-1] == 1:
        return SpellScaling(curve=curve, attributes=tuple(stats))
    return None


def _curve_index(
    graph_id: int | None, graphs: dict[int, dict[str, str]], indices: dict[int, int], curves: list[_Curve],
) -> int | None:
    if graph_id is None or graph_id not in graphs:
        return None
    if graph_id not in indices:
        curve = _curve(graphs[graph_id])
        if curve is None:
            return None
        indices[graph_id] = len(curves)
        curves.append(curve)
    return indices[graph_id]


def _status_scaling(
    weapon: Mapping[str, int], point: MatrixPoint, graphs: dict[int, dict[str, str]],
) -> StatusScaling | None:
    # Vanilla status correction uses Arcane, independently of elemental attack
    # flags. Only the matrix's reinforced on-hit effects can establish a base.
    row = point.values
    if (weapon.get("wepType") not in _STATUS_WEAPONS or weapon.get("enableMagic") != 0
            or weapon.get("enableMiracle") != 0 or not _measure(row, "scaling_coefficients", "arcane")
            or not any(table == "SpEffectParam" for table, _, _ in point.sources)):
        return None
    curves: list[_Curve] = []
    indices: dict[int, int] = {}
    channels: dict[_Status, int] = {}
    for status, name in _STATUS.items():
        if not _measure(row, "status_buildup", status):
            continue
        index = _curve_index(weapon.get(f"correctType_{name}"), graphs, indices, curves)
        if index is not None:
            channels[status] = index
    return StatusScaling(curves=tuple(curves), channels=channels) if channels else None


def _attack_scaling(
    weapon: Mapping[str, int], row: Mapping[str, Any], rule: dict[str, str], graphs: dict[int, dict[str, str]],
    baseline: Mapping[str, Any] | None = None,
) -> AttackScaling | None:
    curves: list[_Curve] = []
    indices: dict[int, int] = {}
    channels: dict[_Damage, dict[_Stat, int]] = {}
    adjusted: dict[tuple[int, float], int] = {}
    for damage, name in _DAMAGE.items():
        if not _measure(row, "attack_power", damage):
            continue
        stats = _participants(rule, name, row, baseline=baseline)
        if stats is None:
            continue
        if not stats:
            channels[damage] = {}
            continue
        index = _curve_index(weapon.get(f"correctType_{name}"), graphs, indices, curves)
        if index is None:
            continue
        channels[damage] = {}
        for stat, scale in stats.items():
            if scale == 1:
                channels[damage][stat] = index
                continue
            key = index, scale
            if key not in adjusted:
                adjusted[key] = len(curves)
                curves.append(tuple(value * scale for value in curves[index]))
            channels[damage][stat] = adjusted[key]
    if not channels:
        return None
    strength = {stats["strength"] for stats in channels.values() if "strength" in stats}
    extensions = {}
    for graph_id, index in indices.items():
        if index in strength:
            extra = _curve(graphs[graph_id], scores=range(100, 149))
            if extra is not None:
                extensions[str(index)] = extra
    return AttackScaling(curves=tuple(curves), channels=channels, strength_curves=extensions or None)


@dataclass(frozen=True, slots=True)
class CorrectionTables:
    graphs: dict[int, dict[str, str]]
    rules: dict[int, dict[str, str]]


def read_correction_tables(root: Path, manifest: Path, digest: str) -> CorrectionTables:
    """Read the signed graphs and rules once for a single configuration request."""
    snapshot = json.loads(_file(manifest, digest))
    if snapshot["canonical_source"]["regulation_version_code"] != 11711000:
        raise ValueError("wrong correction version")
    return CorrectionTables(
        _table(root, snapshot["tables"], "CalcCorrectGraph", _GRAPH_FIELDS),
        _table(root, snapshot["tables"], "AttackElementCorrectParam", _RULE_FIELDS),
    )


def read_scaling(
    tables: CorrectionTables, weapon: Mapping[str, int], point: MatrixPoint,
    *, baseline: MatrixPoint | None = None,
) -> tuple[AttackScaling | None, StatusScaling | None, SpellScaling | None]:
    row = point.values
    # Bows and ballistae require two hands. Neither projection models ammunition.
    if (point.state != "recorded" or point.member_id != f"er:weapon:{weapon['originEquipWep']}"
            or weapon["wepType"] in (50, 51, 53, 56) or not weapon["rightHandEquipable"]
            or not isinstance(row, dict) or not _local_record(row)
            or row.get("member_id", point.member_id) != point.member_id
            or any(_measure(row, "requirements", stat) is None for stat in _STATS)):
        return None, None, None
    graphs, rules = tables.graphs, tables.rules
    rule_id = weapon.get("attackElementCorrectId")
    rule = rules.get(rule_id) if rule_id is not None else None
    base = None
    if (rule_id in OVERRIDE_RULES and baseline is not None
            and baseline.state == "recorded" and baseline.level == 0
            and baseline.affinity == point.affinity and baseline.member_id == point.member_id
            and isinstance(baseline.values, dict) and _local_record(baseline.values)
            and baseline.values.get("member_id", point.member_id) == point.member_id):
        base = baseline.values
    attack = _attack_scaling(weapon, row, rule, graphs, base) if rule is not None else None
    casting = _spell_scaling(weapon, row, rule, graphs) if rule is not None else None
    return attack, _status_scaling(weapon, point, graphs), casting
