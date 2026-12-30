"""Permanent status-disable flags from the pinned local enemy and effect tables."""
from __future__ import annotations

from collections.abc import Mapping
from dataclasses import dataclass
import json
from pathlib import Path
from threading import Lock
from typing import Any
from xml.etree import ElementTree as ET

from elden_rag.domain.detail_mechanics import ENEMY_PROJECTION_VERSION, MECHANICS_SCHEMA_VERSION
from elden_rag.domain.entry_detail import EnemyStat
from elden_rag.storage import weapon_effects as vanilla
from elden_rag.storage.detail_repository import DetailReadOnlyRepository
from elden_rag.storage.map_points import _file
from elden_rag.storage.overlay import canonical_json, sha256_text


_BASE = "data/sources/eldenring-local-params/regulation-bin/"
_NPC = _BASE + "NpcParam.param.xml"
_EFFECT = _BASE + "SpEffectParam.param.xml"
_NPC_SHA = "4673a1afe6dbdbd8bdf842cc95a7d30c2a1a139b3647c652361cae4a2f47c7a2"
_ENEMIES_SHA = "510531fa16eb973898060ef2ea33a5dca11c9e54ee3382c335c29a0105f72352"
_EFFECT_SHA = vanilla._REVISIONS["SpEffectParam"].removeprefix("sha256:")
_SLOTS = tuple(f"spEffectID{i}" for i in range(32))
_Records = Mapping[str, tuple[dict[str, Any], ...]]

# Status, NpcParam threshold, resident slot, reviewed SpEffectParam ID and flag.
# The thresholds are compared only to identify the active body, never as evidence
# that a particular status is disabled.
_FLAGS = (
    ("poison", "resist_poison", 6, "90000", "disablePoison"),
    ("scarlet_rot", "resist_desease", 7, "90010", "disableDisease"),
    ("bleed", "resist_blood", 8, "90020", "disableBlood"),
    ("frost", "resist_freeze", 10, "90040", "disableFreeze"),
    ("sleep", "resist_sleep", 11, "90300", "disableSleep"),
    ("madness", "resist_madness", 12, "90060", "disableMadness"),
    ("death_blight", "resist_curse", 9, "90030", "disableCurse"),
)
_ACTIVE = {
    "effectTargetSelf": "1", "effectTargetAI": "1", "effectTargetLive": "1",
    "effectEndurance": "-1", "motionInterval": "0", "spCategory": "0", "stateInfo": "0",
    "conditionHp": "-1", "conditionHpRate": "-1", "throwCondition": "0", "wetConditionDepth": "0",
    "invocationConditionsStateChange1": "0", "invocationConditionsStateChange2": "0",
    "invocationConditionsStateChange3": "0", "replaceSpEffectId": "-1", "cycleOccurrenceSpEffectId": "-1",
    "atkOccurrenceSpEffectId": "-1", "accumuOverFireId": "-1", "accumuUnderFireId": "-1",
    "spiritDeathSpEffectId": "0", "applyIdOnGetSoul": "0",
}


@dataclass(frozen=True, slots=True)
class _StatusRow:
    thresholds: tuple[int, ...]
    disabled: tuple[str, ...]


def _sources(repo: DetailReadOnlyRepository, manifest: Path) -> None:
    record, = repo._ro_conn().execute("""
        SELECT json_extract(manifest_json, '$.enemy_input_manifest'),
               json_extract(manifest_json, '$.detail_input_manifest')
        FROM main.build_manifest WHERE build_id=? AND schema_version=2 AND manifest_sha256=?
    """, (repo.build_id, repo.manifest["manifest_sha256"])).fetchall()
    enemies, detail = map(json.loads, record)
    npc, = (item for item in enemies["files"] if item["role"] == "npc")
    regulation, = (item for item in enemies["files"] if item["role"] == "regulation")
    snapshot = json.loads(_file(manifest, vanilla._MANIFEST_SHA))
    base = snapshot["canonical_source"]
    effect, = (item for item in snapshot["tables"] if item["name"] == "SpEffectParam")
    if (enemies["source_manifest_sha256"] != _ENEMIES_SHA or enemies["projection_version"] != ENEMY_PROJECTION_VERSION
            or npc["path"] != _NPC or npc["sha256"] != _NPC_SHA
            or detail["source_manifest_sha256"] != vanilla._MANIFEST_SHA or detail["game_version"] != vanilla._VERSION
            or base["regulation_version_code"] != 11711000 or base["sha256"] != regulation["sha256"]
            or detail["table_hashes"]["SpEffectParam"] != _EFFECT_SHA
            or effect["path"] != _EFFECT or effect["sha256"] != _EFFECT_SHA):
        raise ValueError("unverified enemy effect tables")


def _table(path: Path, digest: str, count: int) -> tuple[dict[str, str], dict[str, ET.Element]]:
    data = ET.fromstring(_file(path, digest))
    fields = data.findall("./fields/field")
    defaults = {field.attrib["name"]: field.attrib["defaultValue"] for field in fields}
    entries = data.findall("./rows/row")
    rows = {row.attrib["id"]: row for row in entries}
    if len(fields) != len(defaults) or len(rows) != len(entries) or len(rows) != count:
        raise ValueError("incomplete enemy parameters")
    return defaults, rows


def _confirmed(row: Mapping[str, str], flag: str) -> bool:
    return (all(row[field] == value for field, value in _ACTIVE.items())
            and all(row[name] == ("1" if name == flag else "0") for *_, name in _FLAGS))


def _index(npc: Path, effect: Path) -> dict[str, _StatusRow]:
    defaults, effects = _table(effect, _EFFECT_SHA, 11354)
    enabled = {key for _, _, _, key, field in _FLAGS if _confirmed(defaults | effects[key].attrib, field)}
    ids = set(effects)
    del effects
    defaults, enemies = _table(npc, _NPC_SHA, 7045)
    result = {}
    for key, row in enemies.items():
        slots = tuple(row.attrib.get(field, defaults[field]) for field in _SLOTS)
        complete = all(ref in ("0", "-1") or ref in ids for ref in slots)
        disabled = tuple(
            status for status, _, slot, ref, _ in _FLAGS
            if complete and ref in enabled and slots[slot] == ref and slots.count(ref) == 1
        )
        values = tuple(int(row.attrib.get(field, defaults[field])) for _, field, *_ in _FLAGS)
        result[key] = _StatusRow(values, disabled)
    return result


def _parameters(repo: DetailReadOnlyRepository, stat: EnemyStat, records: _Records) -> tuple[str, ...]:
    proof, encounter = stat._local_encounter, stat.encounter
    if (not proof or not encounter or encounter.game_version != vanilla._VERSION
            or any(getattr(proof, field) != getattr(encounter, field)
                   for field in ("member_id", "member_type", "game_version", "basis", "instance_count"))
            or stat.value_scope != "npc_base" or stat.cycle is not None or stat.multiplayer is not None):
        return ()
    member, kind = proof.member_id, proof.member_type
    record, = (row for row in records[member]
               if row["game_version"] == vanilla._VERSION and row["context"] == "pve")
    if (record["build_id"] != repo.build_id or record["entity_id"] != member or record["detail_kind"] != kind
            or record["game_version"] != vanilla._VERSION or record["context"] != "pve"
            or record["visibility"] != "local_only" or record["upgrade_level"] is not None
            or record["affinity"] is not None or record["record_key"] != f"{member}|{kind}|{vanilla._VERSION}|pve||"):
        return ()
    payload = {k: v for k, v in record.items() if k not in ("build_id", "detail_record_id", "record_key", "record_hash")}
    payload.update(schema_version=MECHANICS_SCHEMA_VERSION, record_id=record["detail_record_id"])
    if sha256_text(canonical_json(payload)) != record["record_hash"]:
        return ()
    data = record["computed"]["enemy"]
    if data["schema_version"] != ENEMY_PROJECTION_VERSION:
        return ()
    row, = (row for row in data["rows"] if row["variant_id"] == stat.variant_id)
    expected = {"hp_shared": False, **row}
    refs = expected.pop("source_refs")
    if any(not isinstance(ref, Mapping) or ref.get("revoked") or ref.get("withdrawn")
           or ref.get("reviewed") is False or ref.get("visibility", "local_only") != "local_only"
           or {"visibility": "local_only", **ref} not in record["source_refs"] for ref in refs):
        return ()
    if stat.model_dump(mode="json", exclude={"encounter", "source_refs", "disabled_statuses"}) != expected:
        return ()
    if not any(ref.source_id == "local_regulation" and ref.revision == "sha256:" + _NPC_SHA
               and ref.game_version == vanilla._VERSION and ref.kind in (None, "fact") for ref in stat.source_refs):
        return ()
    npc = [ref for ref in refs if ref["table"] == "NpcParam"]
    if any(ref["source_id"] != "local_regulation" or ref["revision"] != "sha256:" + _NPC_SHA
           or ref["game_version"] != vanilla._VERSION for ref in npc):
        return ()
    keys = tuple(ref["record_id"] for ref in npc)
    if proof.basis == "phase_record":
        return keys if stat.variant_id == "phase:" + member and stat.phase and len(keys) in (1, 2) else ()
    return keys if len(keys) == 1 and stat.variant_id == "npc:" + keys[0] else ()


class EnemyStatusFlagReader:
    """Called only for a local, authorized, attached enemy encounter."""

    def __init__(self, project_root: Path) -> None:
        self._paths = tuple(project_root.absolute() / path for path in (vanilla._MANIFEST, _NPC, _EFFECT))
        self._cache: tuple[tuple, dict[str, _StatusRow]] | None = None
        self._lock = Lock()

    def _identity(self, repo: DetailReadOnlyRepository) -> tuple:
        return vanilla._mount(repo), tuple(vanilla._identity(path) for path in self._paths)

    def read(self, repo: DetailReadOnlyRepository, stat: EnemyStat) -> tuple[str, ...]:
        return self.read_many(repo, (stat,))[0]

    def read_many(
        self, repo: DetailReadOnlyRepository, stats: tuple[EnemyStat, ...], *, records: _Records | None = None,
    ) -> tuple[tuple[str, ...], ...]:
        """Check one request's raw detail rows against one stable pair of parameter tables."""
        missing: tuple[tuple[str, ...], ...] = ((),) * len(stats)
        try:
            if not stats or repo.public_only or not vanilla._approved(repo):
                return missing
            snapshot = self._identity(repo)
            if records is None:
                records = repo.detail_records_for_entities(
                    (stat.encounter.member_id for stat in stats if stat.encounter),
                    game_version=vanilla._VERSION, context="pve",
                )
            parameters = []
            for stat in stats:
                try:
                    parameters.append(_parameters(repo, stat, records))
                except vanilla._INVALID:
                    parameters.append(())
            if not any(parameters):
                return missing
            with self._lock:
                if not self._cache or self._cache[0] != snapshot:
                    manifest, npc, effect = self._paths
                    _sources(repo, manifest)
                    rows = _index(npc, effect)
                    if snapshot != self._identity(repo):
                        return missing
                    self._cache = snapshot, rows
                index = self._cache[1]
            # A phase can share HP with another body. Only a unique match
            # against all seven projected thresholds identifies the acting one.
            result = []
            for stat, keys in zip(stats, parameters, strict=True):
                try:
                    values = tuple(stat.resistances[status].threshold for status, *_ in _FLAGS)
                    match, = (index[key] for key in keys if index[key].thresholds == values)
                    result.append(match.disabled)
                except vanilla._INVALID:
                    result.append(())
            if snapshot == self._identity(repo) and vanilla._approved(repo):
                return tuple(result)
        except vanilla._INVALID:
            pass
        return missing
