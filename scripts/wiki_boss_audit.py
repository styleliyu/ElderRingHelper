"""Reconcile local healthbar observations with existing typed enemy records."""
from __future__ import annotations

import base64
from collections import Counter, defaultdict
from dataclasses import dataclass
import json
from pathlib import Path
import struct

from elden_rag.ingest.enemies import DAMAGE_FIELDS, RESIST_FIELDS, _instance_maps, enemy_bindings
from elden_rag.ingest.player_acquisition import file_hash, read_param
from elden_rag.storage.provider_audit import digest
from scripts.audit_wiki_providers import snapshot
from scripts.wiki_provider_bosses import variant_matches


@dataclass(frozen=True)
class BossInputs:
    identity: dict
    npc: dict
    instances: list
    bars: list
    phases: dict


def address(row: dict) -> tuple:
    return row["asset_path"], row["asset_sha256"], row["event_id"], row["instruction_index"]


def check_call(bar: dict, calls: dict, assets: dict) -> None:
    if assets[bar["asset_path"]] != bar["asset_sha256"] or bar["conditions_status"] != "unreviewed":
        raise ValueError("changed healthbar asset or condition scope")
    chain = bar["argument_call_chain"]
    if not chain:
        if Path(bar["asset_path"]).name.split(".")[0] != bar["map_id"]:
            raise ValueError("wrong direct healthbar asset")
        return
    caller, = chain
    call = calls[address(caller)]
    if (call["bank"] != 2000 or call["instruction_id"] not in (0, 6) or call["parameters"]
            or call["map_id"] != bar["map_id"] or assets[caller["asset_path"]] != caller["asset_sha256"]):
        raise ValueError("unresolved healthbar initializer")
    raw = base64.b64decode(call["arguments"], validate=True)
    if len(raw) < 8 or struct.unpack_from("<i", raw, 4)[0] != bar["event_id"]:
        raise ValueError("wrong initializer target")


def load_inputs(project: Path, manifest: dict) -> BossInputs:
    directory = project / "data/sources/p10-acquisition/local-game-enemies-v1"
    params = project / "data/sources/eldenring-local-params"
    paths = {
        "snapshot_manifest": directory / "manifest.json", "healthbars": directory / "boss-healthbars.jsonl",
        "instances": directory / "npc-instances.jsonl", "npc": params / "regulation-bin/NpcParam.param.xml",
        "regulation": params / "regulation.bin",
    }
    records = manifest["enemy_input_manifest"]["files"]
    bound = {r["role"]: r for r in records}
    if len(bound) != len(records):
        raise ValueError("duplicate enemy input")
    for key, path in paths.items():
        if (project / bound[key]["path"] != path or path.resolve() != path
                or file_hash(path) != bound[key]["sha256"]):
            raise ValueError("enemy build input differs")
    names = ("asset-manifest", "npc-instances", "boss-healthbars", "event-initializers", "parse-errors")
    version, hashes = snapshot(directory, names, bound["regulation"]["sha256"])

    def rows(name: str) -> list:
        with (directory / f"{name}.jsonl").open(encoding="utf-8") as stream:
            return [json.loads(line) for line in stream]

    assets, calls = rows("asset-manifest"), rows("event-initializers")
    asset_index = {r["path"]: r["sha256"] for r in assets}
    call_index = {address(r): r for r in calls}
    if rows("parse-errors") or len(asset_index) != len(assets) or len(call_index) != len(calls):
        raise ValueError("ambiguous or incomplete event projection")
    instances, bars = rows("npc-instances"), rows("boss-healthbars")
    if not bars or any(asset_index[r["asset_path"]] != r["asset_sha256"] for r in instances):
        raise ValueError("missing bars or mismatched instance")
    for bar in bars:
        check_call(bar, call_index, asset_index)
    review_path = project / "config/enemy_phase_reviews.json"
    reviews = json.loads(review_path.read_bytes())
    phases = {r["entity_id"]: r for r in reviews["reviews"]}
    if reviews["schema_version"] != 1 or len(phases) != len(reviews["reviews"]):
        raise ValueError("phase review changed")
    identity = {"game": version, "files": {role: bound[role]["sha256"] for role in paths},
                "snapshots": hashes, "phase_review_sha256": file_hash(review_path),
                "phase_replayed": False, "initializers": len(calls)}
    return BossInputs(identity, read_param(paths["npc"]), instances, bars, phases)


def check_values(row: dict, body: dict, health: dict) -> None:
    """Read the actual body and pool separately. Never infer immunity from a high number."""
    armor = float(body["superArmorDurability"])
    reductions = {k: round((1 - float(body[field])) * 100, 6) for k, field in DAMAGE_FIELDS.items()}
    thresholds = {k: {"state": "known", "threshold": float(body[field])} for k, field in RESIST_FIELDS.items()}
    if (row["hp"] != float(health["hp"]) or row["stance"] != (armor if armor >= 0 else None)
            or row["damage_negation"] != reductions or row["resistances"] != thresholds
            or row["cycle"] is not None or row["multiplayer"] is not None
            or not {"immunity_unverified", "cycle_unverified", "multiplayer_unverified"} <= set(row["limitations"])):
        raise ValueError("base stats or condition scope changed")


def phase_match(review: dict, bar: dict, native: dict, row: dict, refs: set, inputs: BossInputs) -> tuple[str, str]:
    # Validate existing references only. The complete instruction bodies are not part of this build.
    mid, event, index = review["map_id"], review["event_id"], review["bar_index"]
    if ((mid, event, index, review["health_owner"]) !=
            (bar["map_id"], bar["event_id"], bar["instruction_index"], bar["entity_id"])
            or row["phase"] != review["phase"] or row.get("hp_shared", False) != review.get("shared_hp", False)):
        raise ValueError("phase and display instruction disagree")
    proof = review.get("proof", [])
    if review["body"] != review["health_owner"] and not any(
        r["bank"] == 2004 and r["id"] == 33 and r["arguments"] == [review["body"], review["health_owner"]]
        for r in proof
    ):
        raise ValueError("missing phase redirect")
    for instruction in [{"index": index}, *proof]:
        key = f"{mid}:{instruction.get('event_id', event)}:{instruction['index']}"
        if ("local_original_game", "EMEVD", key, "sha256:" + bar["asset_sha256"]) not in refs:
            raise ValueError("phase instruction not referenced")
    ids = []
    for key in (review["body"], review["health_owner"]):
        instance, = native[mid, key]
        rid = str(instance["npc_param_id"])
        msb = f"{instance['map_id']}:{key}:{instance['part']}"
        if (("local_original_game", "MSB", msb, "sha256:" + instance["asset_sha256"]) not in refs
                or ("local_regulation", "NpcParam", rid, "sha256:" + inputs.identity["files"]["npc"]) not in refs):
            raise ValueError("phase actor or parameter not referenced")
        ids.append(rid)
    return ids[0], ids[1]


def review_bars(inputs: BossInputs, actors: dict, articles: dict, variants: dict) -> tuple[list, dict]:
    """One result per recorded display operation, including every withheld candidate."""
    native = defaultdict(list)
    for instance in inputs.instances:
        for mid in _instance_maps(instance):
            native[mid, instance["entity_id"]].append(instance)
    bindings, missing = enemy_bindings(actors.values(), inputs.npc, inputs.instances, inputs.bars)
    reused = Counter(rid for group in bindings.values() for rid in group)
    expected = {(member, "npc:" + rid) for member, group in bindings.items() for rid in group}
    if expected != {k for k in variants if k[1].startswith("npc:")}:
        raise ValueError("ordinary enemy binding and released records diverge")
    if {(member, "phase:" + member) for member in inputs.phases} != variants.keys() - expected:
        raise ValueError("phase set changed")
    evidence = {
        (member, rid, address(proof), tuple(map(address, proof["argument_call_chain"]))): proof
        for member, values in bindings.items() for rid, info in values.items() for proof in info["evidence"]
    }
    checked = []
    for number, bar in enumerate(inputs.bars, 1):
        member = "er:npc:" + str(bar["name_id"])
        actor = actors.get(member)
        rows = native[bar["map_id"], bar["entity_id"]]
        kind = actor["entity_type"] if actor else None
        article = articles.get(member)
        line = {"line": number, "member_id": member if actor else None, "article_id": article, "type": kind,
                "event": bar["event_id"], "instruction": bar["instruction_index"], "asset": bar["asset_sha256"],
                "name_key": bar["name_id"], "event_entity": bar["entity_id"],
                "caller": bool(bar["argument_call_chain"]), "instance_matches": len(rows)}
        if not article or not actor:
            line["status"] = "absent_or_hidden"
        elif len(rows) != 1:
            line["status"] = "instance_unresolved"
        else:
            instance, = rows
            rid = str(instance["npc_param_id"])
            # Different map states can contain byte-identical assets and the same entity/part.
            physical = [instance["map_id"], instance["asset_sha256"], instance["entity_id"], instance["part"]]
            line.update(param=rid, instance=digest(physical))
            if rid not in inputs.npc:
                line["status"] = "missing_parameter"
            elif kind == "character":
                line["status"] = "character_without_enemy_projection"
            elif member in inputs.phases:
                vid = "phase:" + member
                row, refs = variants[member, vid]
                body, owner = phase_match(inputs.phases[member], bar, native, row, refs, inputs)
                check_values(row, inputs.npc[body], inputs.npc[owner])
                missing_caller = any((
                    "local_original_game", "EMEVD",
                    f"{Path(r['asset_path']).name.split('.')[0]}:{r['event_id']}:{r['instruction_index']}",
                    "sha256:" + r["asset_sha256"],
                ) not in refs for r in bar["argument_call_chain"])
                line.update(variant=vid, body_param=body, pool_param=owner,
                            status="phase_caller_not_in_record" if missing_caller else "phase_record")
            else:
                vid = "npc:" + rid
                origin = (member, rid, address(bar), tuple(map(address, bar["argument_call_chain"])))
                proof = evidence.get(origin)
                if proof is None or (member, vid) not in variants:
                    line["status"] = missing.get(member, "no_matching_variant")
                else:
                    row, refs = variants[member, vid]
                    if (proof["instance"] != instance or proof["map_id"] != bar["map_id"]
                            or not variant_matches(refs, proof, rid, inputs.identity["files"]["npc"])):
                        raise ValueError("healthbar identity or reference mismatch")
                    check_values(row, inputs.npc[rid], inputs.npc[rid])
                    line.update(variant=vid, status="healthbar", param_reused=reused[rid] > 1)
        checked.append(line)
    missing_members = {eid: reason for eid, reason in missing.items() if eid not in inputs.phases}
    return checked, missing_members
