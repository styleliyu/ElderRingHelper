"""Audit an isolated equipment build against frozen P10 targets and raw XML.

Reports are local-only and never overwrite previous evidence or activate builds.
"""

from __future__ import annotations

import argparse
from collections import Counter
import hashlib
import json
import math
from pathlib import Path
import xml.etree.ElementTree as ET

from fastapi.testclient import TestClient

from elden_rag.application import SearchService
from elden_rag.application.entry_detail_service import EntryDetailService
from elden_rag.domain.detail_mechanics import EQUIPMENT_PROJECTION_VERSION
from elden_rag.domain.entry_detail import EntryDetailRequest
from elden_rag.evaluation.player_coverage import require_ignored
from elden_rag.interfaces.api import create_app
from elden_rag.storage import DetailReadOnlyRepository


def _hash(path: Path) -> str:
    return hashlib.sha256(path.read_bytes()).hexdigest()


def _json(path: Path):
    return json.loads(path.read_text(encoding="utf-8"))


def _xml_rows(path: Path):
    root = ET.parse(path).getroot()
    defaults = {field.get("name"): field.get("defaultValue") for field in root.findall("./fields/field")}
    return {row.get("id"): {**defaults, **row.attrib} for row in root.findall("./rows/row")}


def _num(row: dict, key: str) -> float | None:
    value = row.get(key)
    return None if value is None else float(value)


def _check_equal(actual, expected):
    if actual is None or expected is None:
        assert actual is expected, (actual, expected)
    else:
        assert math.isclose(actual, expected, abs_tol=1e-6), (actual, expected)


def _raw_checks(projected: dict, tables: dict, armor: bool) -> int:
    refs = projected["source_refs"]
    equip_ref = next(ref for ref in refs if ref["table"].startswith("EquipParam"))
    raw = tables[equip_ref["table"]][equip_ref["record_id"]]
    checks = 0
    if armor:
        cut_names = {"physical": "neutral", "strike": "blow", "slash": "slash", "pierce": "thrust", "magic": "magic", "fire": "fire", "lightning": "thunder", "holy": "dark"}
        defense_names = {"physical": "Physics", "strike": "Blow", "slash": "Slash", "pierce": "Thrust", "magic": "Magic", "fire": "Fire", "lightning": "Thunder", "holy": "Dark"}
        resist_names = {"poison": "Poison", "scarlet_rot": "Disease", "bleed": "Blood", "frost": "Freeze", "sleep": "Sleep", "madness": "Madness", "death_blight": "Curse"}
        for key, suffix in cut_names.items():
            value = _num(raw, suffix + "DamageCutRate")
            _check_equal(projected["damage_negation"][key], None if value is None else round((1 - value) * 100, 1))
            checks += 1
        for key, suffix in defense_names.items():
            _check_equal(projected["defense"][key], _num(raw, "defense" + suffix))
            checks += 1
        for key, suffix in resist_names.items():
            _check_equal(projected["resistances"][key], _num(raw, "resist" + suffix))
            checks += 1
        value = _num(raw, "toughnessCorrectRate")
        _check_equal(projected["poise"], None if value is None else round(value * 1000))
        checks += 1
    else:
        ref = next(ref for ref in refs if ref["table"] == "ReinforceParamWeapon")
        reinforce = tables[ref["table"]][ref["record_id"]]
        assert int(ref["record_id"]) == int(raw["reinforceTypeId"]) + (projected["upgrade_level"] or 0)
        for key, suffix in {"physical": "Physics", "magic": "Magic", "fire": "Fire", "lightning": "Thunder", "holy": "Dark"}.items():
            _check_equal(projected["attack_power"][key], float(raw["attackBase" + suffix]) * float(reinforce[suffix.lower() + "AtkRate"]))
            checks += 1
        for key, suffix in {"strength": "Strength", "dexterity": "Agility", "intelligence": "Magic", "faith": "Faith", "arcane": "Luck"}.items():
            _check_equal(projected["requirements"][key], _num(raw, "proper" + suffix))
            _check_equal(projected["scaling_coefficients"][key], float(raw["correct" + suffix]) / 100 * float(reinforce["correct" + suffix + "Rate"]))
            checks += 2
        for key, base, rate in [("physical", "phys", "physics"), ("magic", "mag", "magic"), ("fire", "fire", "fire"), ("lightning", "thun", "thunder"), ("holy", "dark", "dark")]:
            _check_equal(projected["guard_absorption"][key], float(raw[base + "GuardCutRate"]) * float(reinforce[rate + "GuardCutRate"]))
            checks += 1
        _check_equal(projected["guard_boost"], float(raw["staminaGuardDef"]) * float(reinforce["staminaGuardDefRate"]))
        checks += 1
        effect_ids = [int(raw[f"spEffectBehaviorId{i}"]) + int(reinforce[f"spEffectId{i + 1}"]) for i in range(3) if int(raw[f"spEffectBehaviorId{i}"]) > 0]
        fields = {"poison": "poizonAttackPower", "scarlet_rot": "diseaseAttackPower", "bleed": "bloodAttackPower", "frost": "freezeAttackPower", "sleep": "sleepAttackPower", "madness": "madnessAttackPower", "death_blight": "curseAttackPower"}
        for key, field in fields.items():
            expected = sum(float(tables["SpEffectParam"][str(effect_id)][field]) for effect_id in effect_ids)
            _check_equal(projected["status_buildup"][key], expected)
            checks += 1
    _check_equal(projected["weight"], _num(raw, "weight"))
    return checks + 1


def _field_value(row: dict, field: str):
    group, _, key = field.partition(".")
    group = {"attack": "attack_power", "scaling": "scaling_coefficients", "damage_cut": "damage_negation", "resistance": "resistances", "guard_stamina": "guard_boost"}.get(group, group)
    key = {"neutral": "physical", "blow": "strike", "thrust": "pierce"}.get(key, key)
    return row.get(group, {}).get(key) if key else row.get(group)


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--detail-root", required=True, type=Path)
    parser.add_argument("--destination", required=True, type=Path)
    parser.add_argument("--start", required=True, type=Path)
    args = parser.parse_args()
    project = Path(__file__).resolve().parents[1]
    destination = args.destination.resolve()
    require_ignored(destination / "report.json", project)
    if destination.exists():
        raise ValueError("acceptance destination already exists")
    protected = _json(args.start)["protected"]
    assert all(_hash(project / path) == digest for path, digest in protected.items())
    frozen = project / "artifacts/rag/p10/coverage/frozen-v3"
    frozen_manifest = _json(frozen / "manifest.json")
    assert all(_hash(frozen / name) == digest for name, digest in frozen_manifest["outputs"].items())
    catalog = _json(frozen / "catalog.json")
    targets = [item for item in catalog if item["entity_type"] in {"weapon", "shield", "armor"}]
    manifest = _json(project / "data/sources/detail-structured/source_manifest.json")
    selected = {"EquipParamWeapon", "EquipParamProtector", "SpEffectParam", "ReinforceParamWeapon", "EquipParamCustomWeapon"}
    tables = {}
    for descriptor in manifest["tables"]:
        if descriptor["name"] in selected:
            path = project / descriptor["path"]
            assert _hash(path) == descriptor["sha256"]
            tables[descriptor["name"]] = _xml_rows(path)
    destination.mkdir(parents=True)
    with DetailReadOnlyRepository.open_current(args.detail_root) as repository:
        service = EntryDetailService(SearchService(repository))
        records = {record["entity_id"]: record for record in repository.iter_detail_records() if record["detail_kind"] in {"weapon", "shield", "armor", "ammo"}}
        checked = Counter()
        target_rows = []
        field_rows = []
        for target in targets:
            entity_id = target["entity_id"]
            record = records[entity_id]
            projection = record["computed"]["equipment"]
            assert projection["schema_version"] == EQUIPMENT_PROJECTION_VERSION
            for row in projection["rows"]:
                checked["source_field_comparisons"] += _raw_checks(row, tables, record["detail_kind"] == "armor")
                checked["projected_variants"] += 1
            detail = service.get_detail(entity_id)
            section = next(s for s in detail.sections if s.kind in {"weapon", "armor"})
            assert section.availability == "available"
            assert len(section.data.stats) == 1
            stat = section.data.stats[0]
            assert stat.projection_version == EQUIPMENT_PROJECTION_VERSION
            assert stat.source_refs
            for key in ("attack_power", "guard_absorption", "guard_boost", "defense", "damage_negation", "resistances", "poise", "scaling_coefficients", "requirements", "status_buildup", "weight"):
                assert getattr(stat, key) == projection["rows"][0].get(key), (entity_id, key)
            checked["entity_details"] += 1
            checked["dlc" if target["is_dlc"] else "base_game"] += 1
            target_rows.append({"entity_id": entity_id, "is_dlc": target["is_dlc"], "kind": record["detail_kind"], "variants": len(projection["rows"]), "status": "passed"})
            if len(target_rows) % 250 == 0:
                print(f"Validated {len(target_rows)}/{len(targets)} equipment entities", flush=True)
        frozen_fields = [json.loads(line) for line in (frozen / "fields.jsonl").read_text(encoding="utf-8").splitlines()]
        target_ids = {target["entity_id"] for target in targets}
        for field in frozen_fields:
            if field["entity_id"] not in target_ids or field["field"].startswith("acquisition."):
                continue
            row = records[field["entity_id"]]["computed"]["equipment"]["rows"][0]
            value = _field_value(row, field["field"])
            status = "known" if value is not None else "missing"
            checked["field_" + status] += 1
            field_rows.append({"entity_id": field["entity_id"], "field": field["field"], "status": status, "value": value, "evidence_ids": [records[field["entity_id"]]["detail_record_id"]]})
        variant_rows = []
        for variant in _json(frozen / "variant-contexts.json"):
            projection = records[variant["entity_id"]]["computed"]["equipment"]
            source_conflict = False
            if variant["family"] == "custom_variants":
                matched = next((row for row in projection["custom_variants"] if row["variant_id"] == variant["variant_id"]), None)
                passed = bool(matched and matched["mapped"] and matched["gem_id"] == variant["context"]["gem_id"] and matched["upgrade_level"] == variant["context"]["upgrade_level"])
                if matched and not matched["mapped"]:
                    # Review the contradictory source preset itself. Keep it
                    # in the denominator and never clamp +25 into a +10 value.
                    raw_custom = tables["EquipParamCustomWeapon"][variant["variant_id"]]
                    raw_weapon = tables["EquipParamWeapon"][raw_custom["baseWepId"]]
                    unsupported_id = str(int(raw_weapon["reinforceTypeId"]) + int(raw_custom["reinforceLv"]))
                    source_conflict = (
                        unsupported_id not in tables["ReinforceParamWeapon"]
                        and matched["upgrade_level"] == int(raw_custom["reinforceLv"])
                        and matched["gem_id"] == int(raw_custom["gemId"])
                    )
            else:
                matched = next((row for row in projection["rows"] if (row["upgrade_level"] or 0) == variant["context"]["upgrade_level"] and row["affinity"] in (None, "standard")), None)
                passed = matched is not None and all(_field_value(matched, field) is not None for field in variant["fields"])
            status = "passed" if passed else "source_conflict" if source_conflict else "missing"
            checked[variant["family"] + "_" + status] += 1
            variant_rows.append({"entity_id": variant["entity_id"], "family": variant["family"], "variant_id": variant["variant_id"], "status": status,
                                 **({"reason": "source preset requests an unsupported reinforcement row", "resolution": "quarantined; no numeric row or clamped substitute", "upgrade_level": matched["upgrade_level"], "supported_levels": sorted({row["upgrade_level"] for row in projection["rows"]})} if source_conflict else {})})
        # Transport checks cover representative base/DLC weapon, shield, armor,
        # and strict negative version/upgrade/affinity selection.
        app = create_app(service=SearchService(repository), detail_enabled=True)
        api_cases = []
        examples = {}
        with TestClient(app) as client:
            for entity_id in ["er:weapon:1000000", "er:weapon:9060000", "er:weapon:21550000", "er:weapon:12500000", *[item["entity_id"] for item in targets if item["entity_type"] == "armor"][:1], *[item["entity_id"] for item in targets if item["entity_type"] == "armor" and item["is_dlc"]][:1]]:
                response = client.get(f"/v1/entries/{entity_id}/detail")
                assert response.status_code == 200, response.text[:200]
                section = next(s for s in response.json()["sections"] if s["kind"] in {"weapon", "armor"})
                assert section["data"]["stats"][0]["projection_version"] == EQUIPMENT_PROJECTION_VERSION
                api_cases.append({"entity_id": entity_id, "status": "passed"})
                examples[entity_id] = response.json()
            for selectors in ["upgrade_level=25&affinity=heavy", "upgrade_level=25&affinity=cold", "upgrade_level=1&affinity=blood&context=pve", "context=pvp"]:
                response = client.get("/v1/entries/er:weapon:1000000/detail?" + selectors)
                assert response.status_code == 200
                section = next(s for s in response.json()["sections"] if s["kind"] == "weapon")
                assert section["availability"] == "available"
                stat = section["data"]["stats"][0]
                assert stat["context"] == "shared"
                examples["er:weapon:1000000?" + selectors] = response.json()
                api_cases.append({"entity_id": "er:weapon:1000000", "selectors": selectors, "status": "passed"})
            for selectors, expected in [("game_version=unknown", "unsupported_version"), ("upgrade_level=99", "no_data"), ("affinity=unknown", "no_data")]:
                response = client.get("/v1/entries/er:weapon:1000000/detail?" + selectors)
                assert response.status_code == 200
                section = next(s for s in response.json()["sections"] if s["kind"] == "weapon")
                assert section["availability"] == expected
                assert section["data"] is None
                api_cases.append({"entity_id": "er:weapon:1000000", "selectors": selectors, "status": "passed", "availability": expected})
            response = client.get("/v1/entries/er:weapon:68510000/detail?upgrade_level=25")
            assert response.status_code == 200
            section = next(s for s in response.json()["sections"] if s["kind"] == "weapon")
            assert section["availability"] == "no_data" and section["data"] is None
            api_cases.append({"entity_id": "er:weapon:68510000", "selectors": "upgrade_level=25", "status": "passed", "availability": "no_data"})
        with DetailReadOnlyRepository.open_current(project / "artifacts/detail-v2") as old:
            assert old.get_detail_record("er:weapon:9060000") is not None
            old_section = next(s for s in EntryDetailService(SearchService(old)).get_detail("er:weapon:9060000").sections if s.kind == "weapon")
            assert old_section.data.stats[0].projection_version is None
        assert all(_hash(project / path) == digest for path, digest in protected.items())
        complete = not checked["field_missing"] and not checked["reinforcement_missing"] and not checked["custom_variants_missing"]
        report = {
            "task": "P3-T2", "status": "passed" if complete else "incomplete",
            "projection_version": EQUIPMENT_PROJECTION_VERSION, "game_version": "1.17.1",
            "build_id": repository.build_id, "counts": dict(checked), "api_cases": api_cases,
            "schema_version": 2, "sqlite_schema_changed": False, "current_pointers_unchanged": True,
            "protected_inputs_unchanged": True, "old_build_read": "passed",
            "frozen_manifest_sha256": _hash(frozen / "manifest.json"),
            "source_manifest_sha256": _hash(project / "data/sources/detail-structured/source_manifest.json"),
            "variant_gate": "passed_with_recorded_source_conflict" if checked["custom_variants_source_conflict"] else "passed",
            "code_hashes": {str(path.relative_to(project)).replace("\\", "/"): _hash(path) for path in [project / "src/elden_rag/ingest/equipment.py", project / "src/elden_rag/ingest/detail_mechanics.py", Path(__file__).resolve()]},
            "limits": ["Intrinsic equipment values only, no player bonuses, buffs, final damage or PvP effect projection", "Custom presets map weapon reinforcement and preserve gem IDs; skill effects are not folded into equipment numbers", "Historical screenshot identity remains unknown; current-version reproduction is used", "P3-T1 full-range acquisition gaps and P3-T3 enemy numbers are outside this acceptance"],
        }
        for name, rows in [("targets.jsonl", target_rows), ("fields.jsonl", field_rows), ("variants.jsonl", variant_rows)]:
            with (destination / name).open("x", encoding="utf-8", newline="\n") as stream:
                for row in rows:
                    stream.write(json.dumps(row, ensure_ascii=False, sort_keys=True) + "\n")
        with (destination / "api-examples.json").open("x", encoding="utf-8", newline="\n") as stream:
            json.dump(examples, stream, ensure_ascii=False)
        report["outputs"] = {name: _hash(destination / name) for name in ("targets.jsonl", "fields.jsonl", "variants.jsonl", "api-examples.json")}
        with (destination / "report.json").open("x", encoding="utf-8", newline="\n") as stream:
            json.dump(report, stream, ensure_ascii=False, indent=2)
            stream.write("\n")
        print(json.dumps({"status": report["status"], "build_id": repository.build_id, "counts": dict(checked)}))
        return 0 if complete else 1


if __name__ == "__main__":
    raise SystemExit(main())
