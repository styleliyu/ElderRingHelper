"""Explicit, local-only enemy parameter references; no name-based guessing.

These are base parameter values, not simulated combat values. Region effects,
cycles, multiplayer, event changes and repeated status procs remain unverified.
"""
from __future__ import annotations

from collections import defaultdict
from collections.abc import Iterable, Mapping
import hashlib
import json
from pathlib import Path
import re
from typing import Any

from elden_rag.domain.detail_mechanics import (
    DETAIL_GAME_VERSION, ENEMY_PROJECTION_VERSION, MechanicalRecord, ParamSourceRef,
)
from elden_rag.domain.p0 import Entity
from elden_rag.ingest.detail_mechanics import _canonical, _read_param_table, _sha256, _as_float

DAMAGE_FIELDS = {
    "physical": "neutralDamageCutRate", "strike": "blowDamageCutRate",
    "slash": "slashDamageCutRate", "pierce": "thrustDamageCutRate",
    "magic": "magicDamageCutRate", "fire": "fireDamageCutRate",
    "lightning": "thunderDamageCutRate", "holy": "darkDamageCutRate",
}
RESIST_FIELDS = {
    "poison": "resist_poison", "scarlet_rot": "resist_desease",
    "bleed": "resist_blood", "frost": "resist_freeze", "sleep": "resist_sleep",
    "madness": "resist_madness", "death_blight": "resist_curse",
}
NPC_FIELDS = frozenset({"nameId", "hp", "superArmorDurability", *DAMAGE_FIELDS.values(), *RESIST_FIELDS.values()})


def _instance_maps(instance: Mapping[str, Any]) -> tuple[str, ...]:
    """Keep the storage map and an explicit original-map prefix on a merged part.

    Only overworld LOD containers are eligible. The prefix must name a base
    tile in that same world; entity IDs are still matched exactly afterwards.
    No global-ID, coordinate or NPC-name fallback is used.
    """
    storage = str(instance["map_id"])
    container = re.fullmatch(r"m(60|61)_(\d{2})_(\d{2})_0([12])", storage)
    origin = re.match(r"(m(60|61)_(\d{2})_(\d{2})_00)-c\d+_\d+$", str(instance.get("part", "")))
    if container and origin and container[1] == origin[2]:
        scale = 2 ** int(container[4])
        if int(origin[3]) // scale == int(container[2]) and int(origin[4]) // scale == int(container[3]):
            return storage, origin[1]
    return (storage,)


def enemy_bindings(
    entities: Iterable[Mapping[str, Any]], npc_rows: Mapping[str, Any],
    instances: Iterable[Mapping[str, Any]], healthbars: Iterable[Mapping[str, Any]],
) -> tuple[dict[str, dict[str, dict[str, Any]]], dict[str, str]]:
    """Join stable text IDs and exact map/entity IDs, rejecting shared phase bars."""
    selected = {str(e["entity_id"]): e for e in entities if e["entity_type"] in {"boss", "creature"}}
    by_name = {int(key.rsplit(":", 1)[1]): key for key in selected}
    result: dict[str, dict[str, dict[str, Any]]] = {key: {} for key in selected}
    names: dict[tuple[str, int], set[int]] = defaultdict(set)
    bars = tuple(healthbars)
    for bar in bars:
        names[(str(bar["map_id"]), int(bar["entity_id"]))].add(int(bar["name_id"]))
    native: dict[tuple[str, int], list[Mapping[str, Any]]] = defaultdict(list)
    regions: dict[str, set[str]] = defaultdict(set)
    for instance in instances:
        row_id = str(instance["npc_param_id"])
        regions[row_id].add(str(instance["map_id"]))
        if int(instance["entity_id"]) > 0:
            for map_id in _instance_maps(instance):
                native[(map_id, int(instance["entity_id"]))].append(instance)
    # Both map names address the same physical instance. A second phase using
    # the storage map must still invalidate an origin-map binding (and vice versa).
    physical_names: dict[tuple[str, int], set[int]] = defaultdict(set)
    for key, name_ids in names.items():
        matches = native.get(key, [])
        if len(matches) == 1:
            instance = matches[0]
            physical_names[(str(instance["map_id"]), int(instance["entity_id"]))].update(name_ids)
    for row_id, raw in npc_rows.items():
        values = raw.values if hasattr(raw, "record_id") else raw
        name_id = values.get("nameId")
        entity_id = by_name.get(int(name_id)) if name_id is not None else None
        if entity_id:
            result[entity_id][row_id] = {"basis": "npc_name_id", "regions": sorted(regions[row_id]), "evidence": []}
    reasons: dict[str, str] = {}
    for bar in bars:
        entity_id = by_name.get(int(bar["name_id"]))
        if entity_id is None:
            continue
        key = (str(bar["map_id"]), int(bar["entity_id"]))
        matches = native.get(key, [])
        physical_key = (str(matches[0]["map_id"]), int(matches[0]["entity_id"])) if len(matches) == 1 else None
        if len(names[key]) != 1 or (physical_key is not None and len(physical_names[physical_key]) != 1):
            reasons[entity_id] = "shared_healthbar_phase_unresolved"
            continue
        if len(matches) != 1 or str(matches[0]["npc_param_id"]) not in npc_rows:
            reasons.setdefault(entity_id, "healthbar_instance_unresolved")
            continue
        row_id = str(matches[0]["npc_param_id"])
        binding = result[entity_id].setdefault(row_id, {"basis": "event_healthbar", "regions": [], "evidence": []})
        binding["regions"] = sorted(set(binding["regions"]) | {key[0]})
        binding["evidence"].append({**bar, "instance": dict(matches[0])})
    # A shared bar cannot assign an initial instance to either later phase.
    for entity_id, reason in reasons.items():
        if reason == "shared_healthbar_phase_unresolved":
            result[entity_id] = {}
    return result, {key: reasons.get(key, "no_exact_parameter_binding") for key, rows in result.items() if not rows}


def project_enemy(row: Mapping[str, Any], binding: Mapping[str, Any], source_refs: list[dict[str, Any]], *, variant_id: str, phase: str | None) -> dict[str, Any]:
    """Keep base thresholds numeric; 999 is not sufficient proof of immunity."""
    def number(field: str) -> float | None:
        return _as_float(row.get(field))
    stance = number("superArmorDurability")
    return {
        "variant_id": variant_id, "value_scope": "npc_base", "phase": phase,
        "cycle": None, "multiplayer": None, "regions": binding["regions"],
        "hp": number("hp"), "stance": stance if stance is not None and stance >= 0 else None,
        "damage_negation": {key: None if (value := number(field)) is None else round((1 - value) * 100, 6) for key, field in DAMAGE_FIELDS.items()},
        "resistances": {key: {"state": "unknown" if number(field) is None else "known", "threshold": number(field)} for key, field in RESIST_FIELDS.items()},
        "source_refs": source_refs,
        "limitations": ["region_effects_unverified", "cycle_unverified", "multiplayer_unverified", "dynamic_effects_unverified", "repeat_proc_unverified", "immunity_unverified"],
    }


class EnemyParamImporter:
    """Consume a pinned source manifest explicitly supplied to the offline builder."""

    def __init__(self, source_manifest_path: Path | str, *, project_root: Path | str) -> None:
        self.source_manifest_path = Path(source_manifest_path).resolve()
        self.project_root = Path(project_root).resolve()
        self.source_paths: tuple[Path, ...] = ()
        self.input_manifest: dict[str, Any] = {}
        self.missing: dict[str, str] = {}

    def load(self, entities: Iterable[Entity]) -> tuple[MechanicalRecord, ...]:
        manifest = json.loads(self.source_manifest_path.read_text(encoding="utf-8"))
        if manifest.get("schema_version") != "p10-enemy-source-v1" or manifest.get("game_version") != DETAIL_GAME_VERSION:
            raise ValueError("unsupported enemy source manifest")
        if manifest.get("scope") != "local-full" or manifest.get("regulation_sha256") != "766521f9508de3a3532df61c45a1c2d93340f1ff7ed8306ab20df761712ca2ab":
            raise ValueError("enemy source is not the reviewed local regulation")
        paths: dict[str, Path] = {}
        for item in manifest["files"]:
            path = (self.project_root / item["path"]).resolve()
            if not path.is_relative_to(self.project_root) or _sha256(path) != item["sha256"]:
                raise ValueError("enemy source path/hash mismatch")
            if item["role"] in paths:
                raise ValueError("duplicate enemy source role")
            paths[item["role"]] = path
        self.source_paths = (self.source_manifest_path, *paths.values())
        for role in ("npc", "instances", "healthbars", "regulation", "snapshot_manifest"):
            if role not in paths:
                raise ValueError("missing enemy source role: " + role)
        if _sha256(paths["regulation"]) != manifest["regulation_sha256"]:
            raise ValueError("enemy regulation binding mismatch")
        snapshot = json.loads(paths["snapshot_manifest"].read_text(encoding="utf-8"))
        declared = {item["path"]: item["sha256"] for item in snapshot["files"]}
        if snapshot.get("status") != "collected" or snapshot["archive_headers"]["regulation.bin"] != manifest["regulation_sha256"]:
            raise ValueError("enemy archive snapshot is incomplete or incompatible")
        for role in ("instances", "healthbars"):
            if _sha256(paths[role]) != declared.get(paths[role].name):
                raise ValueError("enemy snapshot hash mismatch")
        npc = _read_param_table("NpcParam", paths["npc"], _sha256(paths["npc"]), allowed=NPC_FIELDS)
        def read_rows(role: str) -> list[dict[str, Any]]:
            return [json.loads(line) for line in paths[role].read_text(encoding="utf-8").splitlines() if line.strip()]
        selected = [e.model_dump(mode="json") for e in entities if e.entity_type in {"boss", "creature"}]
        bindings, self.missing = enemy_bindings(selected, npc.rows, read_rows("instances"), read_rows("healthbars"))
        result: list[MechanicalRecord] = []
        for entity in selected:
            entity_id = entity["entity_id"]
            variants = []
            all_refs = []
            for row_id, binding in sorted(bindings[entity_id].items(), key=lambda item: int(item[0])):
                refs = [ParamSourceRef(source_id="local_regulation", table="NpcParam", record_id=row_id,
                    revision="sha256:" + npc.sha256, captured_at=snapshot["captured_at"], game_version=DETAIL_GAME_VERSION,
                    extractor_version="WitchyBND 3.0.1.0 / bundled Paramdex")]
                for evidence in binding["evidence"]:
                    script = Path(evidence["asset_path"]).name.split(".")[0]
                    refs.append(ParamSourceRef(source_id="local_original_game", table="EMEVD", record_id=f"{script}:{evidence['event_id']}:{evidence['instruction_index']}",
                        revision="sha256:" + evidence["asset_sha256"], captured_at=snapshot["captured_at"], game_version=DETAIL_GAME_VERSION,
                        extractor_version="p10-local-source-extractor"))
                    instance = evidence["instance"]
                    refs.append(ParamSourceRef(source_id="local_original_game", table="MSB", record_id=f"{instance['map_id']}:{instance['entity_id']}:{instance['part']}",
                        revision="sha256:" + instance["asset_sha256"], captured_at=snapshot["captured_at"], game_version=DETAIL_GAME_VERSION,
                        extractor_version="p10-local-source-extractor"))
                    for call in evidence.get("argument_call_chain", ()):
                        caller = Path(call["asset_path"]).name.split(".")[0]
                        refs.append(ParamSourceRef(source_id="local_original_game", table="EMEVD", record_id=f"{caller}:{call['event_id']}:{call['instruction_index']}",
                            revision="sha256:" + call["asset_sha256"], captured_at=snapshot["captured_at"], game_version=DETAIL_GAME_VERSION,
                            extractor_version="p10-local-source-extractor"))
                refs = list({(r.source_id, r.table, r.record_id, r.revision): r for r in refs}.values())
                variants.append(project_enemy(npc.rows[row_id].values, binding, [r.model_dump(mode="json") for r in refs], variant_id="npc:" + row_id, phase=entity.get("form_id")))
                all_refs.extend(refs)
            if not variants:
                continue
            refs = list({(r.source_id, r.table, r.record_id, r.revision): r for r in all_refs}.values())
            payload = dict(entity_id=entity_id, detail_kind=entity["entity_type"], game_version=DETAIL_GAME_VERSION, context="pve",
                computed={"formula_version": ENEMY_PROJECTION_VERSION, "inputs": {"cycle": None, "multiplayer": None},
                    "enemy": {"schema_version": ENEMY_PROJECTION_VERSION, "rows": variants}}, source_refs=[ref.model_dump(mode="json") for ref in refs], visibility="local_only")
            result.append(MechanicalRecord(record_id="detail:" + hashlib.sha256(_canonical(payload).encode()).hexdigest()[:32], **payload))
        self.input_manifest = {"source_manifest_sha256": _sha256(self.source_manifest_path), "files": manifest["files"], "projection_version": ENEMY_PROJECTION_VERSION,
            "entities": len(selected), "mapped": len(result), "missing": len(self.missing), "missing_reasons": self.missing}
        return tuple(result)
