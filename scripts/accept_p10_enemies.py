"""Audit frozen enemy coverage independently against raw XML and typed API.

Exit 1 means the full player-data gate is incomplete even if engineering
checks passed. Base parameter references never satisfy final combat coverage.
"""
from __future__ import annotations

import argparse
from collections import Counter
import hashlib
import json
from pathlib import Path
import xml.etree.ElementTree as ET

from fastapi.testclient import TestClient

from elden_rag.application import SearchService
from elden_rag.application.entry_detail_service import EntryDetailService
from elden_rag.domain.entry_detail import EntryDetailRequest
from elden_rag.evaluation.player_coverage import require_ignored
from elden_rag.interfaces.api import create_app
from elden_rag.storage import DetailReadOnlyRepository


def _json(path: Path):
    return json.loads(path.read_text(encoding="utf-8"))


def _hash(path: Path) -> str:
    return hashlib.sha256(path.read_bytes()).hexdigest()


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--detail-root", type=Path, required=True)
    parser.add_argument("--destination", type=Path, required=True)
    parser.add_argument("--protected", type=Path, required=True)
    args = parser.parse_args()
    project = Path(__file__).resolve().parents[1]
    destination = args.destination.resolve()
    require_ignored(destination / "report.json", project)
    if destination.exists():
        raise ValueError("acceptance destination already exists")
    targets = [e for e in _json(project / "artifacts/rag/p10/coverage/frozen-v3/catalog.json") if e["entity_type"] in {"boss", "creature"}]
    assert len(targets) == 357
    root = ET.parse(project / "data/sources/eldenring-local-params/regulation-bin/NpcParam.param.xml").getroot()
    defaults = {f.get("name"): f.get("defaultValue") for f in root.findall("./fields/field")}
    raw = {r.get("id"): {**defaults, **r.attrib} for r in root.findall("./rows/row")}
    # Deliberately independent of the production mapping/constants/formula.
    fields = {"hp": "hp", "stance": "superArmorDurability",
        "absorption.physical": "neutralDamageCutRate", "absorption.strike": "blowDamageCutRate",
        "absorption.slash": "slashDamageCutRate", "absorption.pierce": "thrustDamageCutRate",
        "absorption.magic": "magicDamageCutRate", "absorption.fire": "fireDamageCutRate",
        "absorption.lightning": "thunderDamageCutRate", "absorption.holy": "darkDamageCutRate",
        "resistance.poison": "resist_poison", "resistance.scarlet_rot": "resist_desease",
        "resistance.bleed": "resist_blood", "resistance.frost": "resist_freeze",
        "resistance.sleep": "resist_sleep", "resistance.madness": "resist_madness", "resistance.death_blight": "resist_curse"}
    rows, variants, examples, api_checks = [], [], {}, []
    repository = DetailReadOnlyRepository.open_current(args.detail_root)
    try:
        service = SearchService(repository)
        detail = EntryDetailService(service)
        build_manifest = _json(repository.database_path.parent / "build-manifest.json")
        missing = build_manifest["enemy_input_manifest"]["missing_reasons"]
        inputs = {item["role"]: project / item["path"] for item in build_manifest["enemy_input_manifest"]["files"]}
        def lines(path: Path):
            return [json.loads(line) for line in path.read_text(encoding="utf-8").splitlines() if line.strip()]
        native_instances = {}
        for instance in lines(inputs["instances"]):
            native_instances.setdefault((instance["map_id"], instance["entity_id"]), []).append(instance)
            # Independent check of the explicit original-tile marker in an LOD
            # MSB part; never use the importer to certify its own binding.
            storage = instance["map_id"].split("_")
            origin, separator, part = instance.get("part", "").partition("-")
            tile = origin.split("_")
            if (separator and len(storage) == len(tile) == 4
                    and storage[0] in {"m60", "m61"} and tile[0] == storage[0]
                    and storage[3] in {"01", "02"} and tile[3] == "00"
                    and all(value.isdigit() for value in (*storage[1:], *tile[1:]))
                    and part.startswith("c") and len(part[1:].split("_")) == 2
                    and all(value.isdigit() for value in part[1:].split("_"))):
                divisor = {"01": 2, "02": 4}[storage[3]]
                if (int(tile[1]) // divisor, int(tile[2]) // divisor) == (int(storage[1]), int(storage[2])):
                    native_instances.setdefault((origin, instance["entity_id"]), []).append(instance)
        bars = lines(inputs["healthbars"])
        bar_names = {}
        for bar in bars:
            bar_names.setdefault((bar["map_id"], bar["entity_id"]), set()).add(bar["name_id"])
        instance_names = {}
        for key, names in bar_names.items():
            candidates = native_instances.get(key, [])
            if len(candidates) == 1:
                item = candidates[0]
                instance_names.setdefault((item["map_id"], item["entity_id"]), set()).update(names)
        proofs = {}
        for bar in bars:
            key = (bar["map_id"], bar["entity_id"])
            candidates = native_instances.get(key, [])
            if (len(bar_names[key]) == 1 and len(candidates) == 1
                    and len(instance_names[(candidates[0]["map_id"], candidates[0]["entity_id"])]) == 1):
                proofs.setdefault((bar["name_id"], str(candidates[0]["npc_param_id"])), []).append((bar, candidates[0]))
        binding_checks = 0
        raw_checks = 0
        for entity in targets:
            entity_id = entity["entity_id"]
            records = repository.detail_records_for_entity(entity_id)
            projected = [v for r in records for v in (r.get("computed") or {}).get("enemy", {}).get("rows", [])]
            response = detail.get_detail(EntryDetailRequest(entity_id=entity_id, include=("enemy",)))
            section = response.sections[0]
            assert section.availability == ("partial" if projected else "no_data")
            if projected:
                assert len(section.data.stats) == len(projected)
            for field in fields:
                statuses = []
                for index, variant in enumerate(projected):
                    row_id = variant["variant_id"].split(":", 1)[1]
                    assert row_id in raw
                    value = raw[row_id].get(fields[field])
                    expected = None if value is None else float(value)
                    if field.startswith("absorption."):
                        key = field.split(".", 1)[1]
                        expected = None if expected is None else round((1 - expected) * 100, 6)
                        actual = variant["damage_negation"][key]
                        api_value = section.data.stats[index].damage_negation[key]
                    elif field.startswith("resistance."):
                        key = field.split(".", 1)[1]
                        actual = variant["resistances"][key]["threshold"]
                        api_value = section.data.stats[index].resistances[key].threshold
                        assert variant["resistances"][key]["state"] == ("known" if expected is not None else "unknown")
                    else:
                        if field == "stance" and expected is not None and expected < 0:
                            expected = None
                        actual = variant[field]
                        api_value = getattr(section.data.stats[index], field)
                    assert actual == expected == api_value, (entity_id, row_id, field, actual, expected, api_value)
                    assert variant["cycle"] is None and variant["multiplayer"] is None
                    assert variant["value_scope"] == "npc_base"
                    assert variant["source_refs"]
                    raw_checks += 1
                    statuses.append("base_known" if expected is not None else "unknown")
                rows.append({"entity_id": entity_id, "is_dlc": entity["is_dlc"], "field": field,
                    "status": "partial" if statuses else "missing", "base_statuses": statuses,
                    "combat_review": "pending", "reason": missing.get(entity_id, "combat_conditions_unverified")})
            for variant in projected:
                row_id = variant["variant_id"].split(":", 1)[1]
                name_id = int(entity_id.rsplit(":", 1)[1])
                refs = variant["source_refs"]
                assert any(ref["table"] == "NpcParam" and ref["record_id"] == row_id and ref["revision"] == "sha256:" + _hash(inputs["npc"]) for ref in refs)
                if int(raw[row_id]["nameId"]) != name_id:
                    matching = proofs.get((name_id, row_id), [])
                    assert matching, (entity_id, row_id, "missing original event/instance proof")
                    assert any(any(ref["table"] == "MSB" and ref["revision"] == "sha256:" + instance["asset_sha256"] for ref in refs)
                        and any(ref["table"] == "EMEVD" and ref["revision"] == "sha256:" + bar["asset_sha256"] for ref in refs)
                        for bar, instance in matching)
                binding_checks += 1
                variants.append({"entity_id": entity_id, "variant_id": variant["variant_id"], "status": "partial", "limitations": variant["limitations"], "source_refs": variant["source_refs"]})
        app = create_app(service=service, detail_enabled=True)
        with TestClient(app) as client:
            cases = [
                ("er:npc:902030000", "", "partial"), ("er:npc:902030001", "", "partial"),
                ("er:npc:902110000", "", "partial"), ("er:npc:902110001", "", "partial"),
                ("er:npc:905130000", "", "partial"), ("er:npc:905130001", "", "partial"),
                ("er:npc:905220000", "", "partial"), ("er:npc:905220001", "", "partial"),
                ("er:npc:902120000", "", "no_data"), ("er:npc:902120001", "", "no_data"),
                ("er:npc:10104137", "", "no_data"),
                ("er:npc:903150608", "", "partial"), ("er:npc:903150609", "", "partial"),
                ("er:npc:904503600", "", "partial"), ("er:npc:904730000", "", "partial"),
                ("er:npc:904760000", "", "partial"),
                ("er:npc:905130000", "?game_version=unknown", "unsupported_version"),
                ("er:npc:905130000", "?context=pvp", "no_data"),
                ("er:npc:905130000", "?upgrade_level=1", "no_data"),
            ]
            mapped_creature = next(e["entity_id"] for e in targets if e["entity_type"] == "creature" and e["entity_id"] not in missing)
            cases.append((mapped_creature, "", "partial"))
            for entity_id, query, availability in cases:
                result = client.get(f"/v1/entries/{entity_id}/detail" + query)
                assert result.status_code == 200, result.text[:200]
                enemy = next(s for s in result.json()["sections"] if s["kind"] == "enemy")
                assert enemy["availability"] == availability
                api_checks.append({"entity_id": entity_id, "query": query, "availability": availability, "status": "passed"})
                if not query:
                    examples[entity_id] = result.json()
            result = client.get("/v1/entries/er:npc:905130000/detail?include=overview,evidence")
            assert result.status_code == 200 and {s["kind"] for s in result.json()["sections"]} == {"overview", "evidence"}
            api_checks.append({"case": "existing_sections_only", "status": "passed"})
        old = DetailReadOnlyRepository.open_current(project / "artifacts/rag/p10/p3/equipment-v1/detail")
        try:
            old_detail = EntryDetailService(SearchService(old)).get_detail(EntryDetailRequest(entity_id="er:npc:905130000", include=("enemy",)))
            assert old_detail.sections[0].availability == "no_data"
        finally:
            old.close()
        protected = _json(args.protected)["protected"]
        assert all(_hash(project / name) == digest for name, digest in protected.items())
        report = {"schema_version": "p10-enemy-acceptance-v1", "build_id": repository.build_id,
            "engineering_gate": "passed", "player_data_gate": "incomplete", "targets": len(targets),
            "base_mapped": len(targets) - len(missing), "missing": len(missing), "missing_reasons": dict(Counter(missing.values())),
            "fields": len(rows), "variants": len(variants), "raw_field_checks": raw_checks,
            "binding_checks": binding_checks,
            "field_statuses": dict(Counter(r["status"] for r in rows)), "combat_accepted_fields": 0,
            "base_dlc_mapped": sum(e["is_dlc"] and e["entity_id"] not in missing for e in targets),
            "api_checks": len(api_checks), "protected_files": len(protected), "source_manifest": build_manifest["enemy_input_manifest"],
            "old_build_readable": True, "activated": False, "deployed": False}
        destination.mkdir(parents=True)
        for name, value in (("report.json", report), ("api.json", api_checks), ("examples.json", examples)):
            (destination / name).write_text(json.dumps(value, ensure_ascii=False, indent=2, sort_keys=True) + "\n", encoding="utf-8")
        for name, value in (("fields.jsonl", rows), ("variants.jsonl", variants)):
            (destination / name).write_text("".join(json.dumps(v, ensure_ascii=False, sort_keys=True) + "\n" for v in value), encoding="utf-8")
        print(json.dumps({key: report[key] for key in ("build_id", "engineering_gate", "player_data_gate", "targets", "base_mapped", "missing", "fields", "variants", "raw_field_checks", "api_checks")}, ensure_ascii=False))
    finally:
        repository.close()
    return 1


if __name__ == "__main__":
    raise SystemExit(main())
