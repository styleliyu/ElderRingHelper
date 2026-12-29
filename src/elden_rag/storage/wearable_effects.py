"""Read local armor and talisman parameters for the pinned vanilla detail build."""
from __future__ import annotations

from collections import defaultdict
from collections.abc import Mapping
from dataclasses import dataclass, field, replace
import json
import math
from pathlib import Path
from threading import Lock
from types import MappingProxyType
from typing import Any, Literal
from xml.etree import ElementTree as ET

from elden_rag.domain.detail_mechanics import MECHANICS_SCHEMA_VERSION, ParamSourceRef
from elden_rag.storage import weapon_correction, weapon_effects as vanilla
from elden_rag.storage.armor_slots import ArmorSlot, EMPTY_ARMOR, SLOTS, verified_armor_slot
from elden_rag.storage.detail_repository import DetailReadOnlyRepository
from elden_rag.storage.map_points import _file
from elden_rag.storage.overlay import canonical_json, sha256_text


_ARMOR = "EquipParamProtector"
_CHARM = "EquipParamAccessory"
_EFFECT = "SpEffectParam"
_GRAPH = "CalcCorrectGraph"
_PARAMS = (_ARMOR, _CHARM, _EFFECT)
_RESIDENTS = {
    _ARMOR: ("residentSpEffectId", "residentSpEffectId2", "residentSpEffectId3"),
    _CHARM: tuple(f"residentSpEffectId{i}" for i in range(1, 5)),
}
_LINKS = ("cycleOccurrenceSpEffectId", "applyIdOnGetSoul", "accumuOverFireId", "spiritDeathSpEffectId")
# A state can have many producers and consumers. Resolve only the complete
# reviewed sets for this edition, including both branches of Rellana's Cameo.
_STATE_PATHS = {
    "350500": (("288", "350500", ("350501", "350502")),),
    "350600": (("289", "350600", ("350601", "350602")),),
    "20382300": (("483", "20382300", ("20382301",)),),
    "6518200": (("505", "6518200", ("6518201",)),),
    "20382200": (
        ("503", "20382200", ("20382205", "20382206")),
        ("504", "20382205", ("20382201", "20382202", "20382203")),
        ("502", "20382206", ("20382204",)),
    ),
}
_TRIGGERS = tuple(f"invocationConditionsStateChange{i}" for i in range(1, 4))
_Table = dict[str, dict[str, str]]
_Manifest = dict[str, dict[str, Any]]


@dataclass(frozen=True, slots=True)
class WearingSource:
    """Internal only. Effect rows must pass the application allow-list before display."""

    member_id: str
    entity_type: Literal["armor", "talisman"]
    source_revision: str
    group: int | None
    effects: tuple[Mapping[str, str], ...]
    armor_slot: ArmorSlot | None = None
    conflict_ids: tuple[str, ...] = ()
    weight: float | None = None
    armor_projection: Mapping[str, Any] | None = None
    linked_effects: Mapping[str, Mapping[str, str]] = field(default_factory=dict)


@dataclass(frozen=True, slots=True)
class WearableBatch:
    items: dict[str, WearingSource]
    equip_load_curve: tuple[float, ...] | None


@dataclass(frozen=True, slots=True)
class _Index:
    items: _Table
    effects: dict[str, Mapping[str, str]]
    groups: dict[int, list[str]]
    state_targets: dict[str, tuple[str, ...]]


def _manifest(repository: DetailReadOnlyRepository, path: Path) -> tuple[_Manifest, str]:
    snapshot = json.loads(_file(path, vanilla._MANIFEST_SHA))
    record, = repository._ro_conn().execute("""
        SELECT json_extract(manifest_json,'$.detail_input_manifest') FROM main.build_manifest
        WHERE build_id=? AND schema_version=2 AND manifest_sha256=?
    """, (repository.build_id, repository.manifest["manifest_sha256"])).fetchall()
    source = json.loads(record[0])
    if (source["game_version"] != vanilla._VERSION or source["source_manifest_sha256"] != vanilla._MANIFEST_SHA
            or snapshot["canonical_source"]["regulation_version_code"] != 11711000):
        raise ValueError("unverified wearable snapshot")
    tables = {
        table["name"]: table for table in snapshot["tables"]
        if table["name"] in (*_PARAMS, _GRAPH) and source["table_hashes"].get(table["name"]) == table["sha256"]
    }
    return tables, source["extractor_version"]


def _curve(root: Path, table: dict[str, Any]) -> tuple[float, ...]:
    graph = weapon_correction._table(root, [table], _GRAPH, weapon_correction._GRAPH_FIELDS)[220]
    stops = [int(graph[f"stageMaxVal{i}"]) for i in range(5)]
    caps = [float(graph[f"stageMaxGrowVal{i}"]) for i in range(5)]
    powers = [float(graph[f"adjPt_maxGrowVal{i}"]) for i in range(4)]
    if (stops[0] != 1 or stops[-1] != 99 or any(a >= b for a, b in zip(stops, stops[1:]))
            or any(a > b for a, b in zip(caps, caps[1:]))
            or not all(math.isfinite(v) and v > 0 for v in (*caps, *powers))):
        raise ValueError("unverified equip load curve")
    # Graph 220 expresses absolute weight, unlike the percentage growth of weapon damage.
    values = [caps[0]]
    for i, power in enumerate(powers):
        width = stops[i + 1] - stops[i]
        values.extend(caps[i] + (caps[i + 1] - caps[i]) * (step / width) ** power
                      for step in range(1, width + 1))
    return tuple(values)


def _state_targets(rows: list[ET.Element], wanted: set[str]) -> dict[str, tuple[str, ...]]:
    states = {state for path in _STATE_PATHS.values() for state, _, _ in path}
    producers: dict[str, set[str]] = defaultdict(set)
    consumers: dict[str, set[str]] = defaultdict(set)
    by_id = {row.attrib["id"]: row for row in rows}
    for key, row in by_id.items():
        if (state := row.get("stateInfo")) in states:
            producers[state].add(key)
        for field in _TRIGGERS:
            if (trigger := row.get(field)) in states:
                consumers[trigger].add(key)
    result = {}
    for root, path in _STATE_PATHS.items():
        if root not in wanted or not all(
            producers[state] == {owner} and consumers[state] == set(targets)
            for state, owner, targets in path
        ):
            continue
        refs = tuple(target for _, _, targets in path for target in targets)
        if root == "20382300" and by_id["20382301"].get("cycleOccurrenceSpEffectId") == "20382302":
            refs += ("20382302",)
        result[root] = refs
    return result


def _rows(
    path: Path, table: dict[str, Any], wanted: set[str] | None = None,
    state_targets: dict[str, tuple[str, ...]] | None = None,
) -> _Table:
    tree = ET.fromstring(_file(path, table["sha256"]))
    fields = tree.findall("./fields/field")
    defaults = {col.attrib["name"]: col.attrib["defaultValue"] for col in fields}
    rows = tree.findall("./rows/row")
    if (len(defaults) != len(fields) or len(rows) != table["rows"]
            or len({row.attrib["id"] for row in rows}) != len(rows)):
        raise ValueError("incomplete wearable table")
    if wanted is not None and table["name"] == _EFFECT:
        # Keep triggered rows out of the list of resident effects.
        wanted = wanted | {
            target for row in rows if row.attrib["id"] in wanted
            for name in _LINKS if int(target := row.get(name, defaults[name])) > 0
        }
        if state_targets is not None:
            state_targets.update(_state_targets(rows, wanted))
            wanted.update(ref for refs in state_targets.values() for ref in refs)
    result = {}
    for row in rows:
        key = row.attrib["id"]
        if wanted is None or key in wanted:
            values = defaults | row.attrib
            values.pop("paramdexName", None)
            result[key] = values
    return result


def _index(root: Path, tables: _Manifest) -> _Index:
    items: _Table = {}
    groups: dict[int, list[str]] = defaultdict(list)
    wanted: set[str] = set()
    for table, prefix in ((_CHARM, "er:accessory:"), (_ARMOR, "er:protector:")):
        for number, row in _rows(root / tables[table]["path"], tables[table]).items():
            member = prefix + number
            if member in EMPTY_ARMOR:
                continue
            if table == _CHARM:
                if row["refCategory"] != "2" or int(row["refId"]) <= 0 or int(row["accessoryGroup"]) <= 0:
                    continue
                groups[int(row["accessoryGroup"])].append(member)
                wanted.add(row["refId"])
            items[member] = row
            wanted.update(row[name] for name in _RESIDENTS[table] if int(row[name]) > 0)
    state_targets: dict[str, tuple[str, ...]] = {}
    effects = _rows(root / tables[_EFFECT]["path"], tables[_EFFECT], wanted, state_targets)
    return _Index(items, {key: MappingProxyType(row) for key, row in effects.items()}, dict(groups), state_targets)


def _armor_slot(param: dict[str, str], record: dict[str, Any]) -> ArmorSlot:
    slot = verified_armor_slot(record)
    if slot is None:
        raise ValueError("unverified armor slot")
    category = SLOTS.index(slot)
    if param["protectorCategory"] != str(category) or param["equipModelCategory"] != ("5", "2", "1", "6")[category]:
        raise ValueError("conflicting armor category")
    for part, flag in zip(SLOTS, ("headEquip", "bodyEquip", "armEquip", "legEquip"), strict=True):
        if param[flag] != ("1" if record["base"]["slots"][part] else "0"):
            raise ValueError("conflicting armor slot")
    return slot


def _source(
    member: str, record: dict[str, Any], build: str, tables: _Manifest, extractor: str, index: _Index,
) -> WearingSource | None:
    param = index.items[member]
    armor = member.startswith("er:protector:")
    table = _ARMOR if armor else _CHARM
    kind = "armor" if armor else "talisman"
    if (record["build_id"] != build or record["entity_id"] != member or record["detail_kind"] != kind
            or record["game_version"] != vanilla._VERSION or record["context"] != "shared"
            or record["visibility"] != "local_only" or record["upgrade_level"] is not None
            or record["affinity"] is not None or record["record_key"] != f"{member}|{kind}|{vanilla._VERSION}|shared||"):
        return None
    payload = {k: v for k, v in record.items() if k not in ("build_id", "detail_record_id", "record_hash", "record_key")}
    payload.update(schema_version=MECHANICS_SCHEMA_VERSION, record_id=record["detail_record_id"])
    if sha256_text(canonical_json(payload)) != record["record_hash"]:
        return None
    base = record["base"]
    if base["weight"] != float(param["weight"]):
        return None
    residents = [param[name] for name in _RESIDENTS[table] if int(param[name]) > 0]
    expected = [(table, param["id"]), *((_EFFECT, number) for number in residents)]
    for raw, (name, number) in zip(record["source_refs"], expected, strict=True):
        ref = ParamSourceRef.model_validate(raw)
        if (raw.get("visibility") != "local_only" or ref.source_id != "local_regulation" or ref.table != name
                or ref.record_id != number or ref.revision != "sha256:" + tables[name]["sha256"]
                or ref.game_version != vanilla._VERSION or ref.extractor_version != extractor):
            return None
    # Multi-effect records sort effects by id, but references preserve the original slot order.
    if sorted((v["effect_id"], v["source_row_id"]) for v in record["effects"]) != sorted(
        (int(number), number) for number in residents
    ):
        return None
    slot = None
    group = None
    if armor:
        slot = _armor_slot(param, record)
    else:
        # The old detail build projects residents only. Bind the primary effect through
        # the same pinned accessory row and its explicit SpEffect reference category.
        if base["categories"]["reference"] != 2 or base["references"]["behavior_id"] != int(param["behaviorId"]):
            return None
        residents.insert(0, param["refId"])
        key = int(param["accessoryGroup"])
        if len(index.groups[key]) > 1:
            group = key
    if len(residents) != len(set(residents)):
        return None
    effects = tuple(index.effects[number] for number in residents)
    linked = {row[name]: index.effects[row[name]] for row in effects for name in _LINKS
              if int(row[name]) > 0 and row[name] in index.effects}
    for row in effects:
        for number in index.state_targets.get(row["id"], ()):
            if number in index.effects:
                linked[number] = index.effects[number]
    return WearingSource(
        member, kind, "sha256:" + tables[table]["sha256"], group, effects, slot,
        weight=float(param["weight"]), armor_projection=record["computed"].get("equipment") if armor else None,
        linked_effects=linked,
    )


def _read_items(
    repository: DetailReadOnlyRepository, ids: tuple[str, ...], tables: _Manifest, extractor: str, index: _Index,
) -> dict[str, WearingSource]:
    members = {key for key in ids if key in index.items}
    for key in tuple(members):
        if key.startswith("er:accessory:"):
            members.update(index.groups[int(index.items[key]["accessoryGroup"])])
    records = repository.detail_records_for_entities(sorted(members), game_version=vanilla._VERSION, context="shared")
    valid = {}
    for member, rows in records.items():
        try:
            record, = rows
            item = _source(member, record, repository.build_id, tables, extractor, index)
        except (AttributeError, KeyError, TypeError, ValueError):
            continue
        if item:
            valid[member] = item
    result = {}
    for member in ids:
        item = valid.get(member)
        if item is None:
            continue
        if item.group:
            conflicts = tuple(peer for peer in index.groups[item.group] if peer != member and peer in valid)
            item = replace(item, conflict_ids=conflicts)
        result[member] = item
    return result


class WearableEffectReader:
    def __init__(self, project_root: Path) -> None:
        self._root = project_root.absolute()
        self._lock = Lock()
        self._cache: tuple[tuple, _Index] | None = None

    def read(self, repository: DetailReadOnlyRepository, entity_ids: tuple[str, ...]) -> WearableBatch | None:
        try:
            if not vanilla._approved(repository):
                return None
            mount = vanilla._mount(repository)
            manifest = self._root / vanilla._MANIFEST
            manifest_key = vanilla._identity(manifest)
            tables, extractor = _manifest(repository, manifest)
            curve = None
            try:
                graph = self._root / tables[_GRAPH]["path"]
                graph_key = vanilla._identity(graph)
                curve = _curve(self._root, tables[_GRAPH])
            except vanilla._INVALID:
                pass
            items = {}
            if entity_ids:
                files = tuple(self._root / tables[name]["path"] for name in _PARAMS)
                keys = tuple(vanilla._identity(path) for path in files)
                with self._lock:
                    if not self._cache or self._cache[0] != keys:
                        index = _index(self._root, tables)
                        if keys != tuple(vanilla._identity(path) for path in files):
                            return None
                        self._cache = keys, index
                    index = self._cache[1]
                items = _read_items(repository, entity_ids, tables, extractor, index)
                if keys != tuple(vanilla._identity(path) for path in files):
                    return None
            if curve and vanilla._identity(graph) != graph_key:
                curve = None
            if (manifest_key == vanilla._identity(manifest) and mount == vanilla._mount(repository)
                    and vanilla._approved(repository)):
                return WearableBatch(items, curve)
        except vanilla._INVALID:
            return None
        return None
