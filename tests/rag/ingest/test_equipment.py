from __future__ import annotations

from types import SimpleNamespace

import pytest

from elden_rag.domain.detail_mechanics import ParamSourceRef
from elden_rag.ingest.equipment import project_equipment


def _row(record_id: int, **values):
    return SimpleNamespace(record_id=str(record_id), values=values)


def _ref(table: str, record_id: str):
    return ParamSourceRef(source_id="fixture", table=table, record_id=record_id,
                          revision="sha256:" + "a" * 64, captured_at="2026-09-27",
                          game_version="1.17.1", extractor_version="fixture")


def test_equipment_preserves_sparse_fields_and_correct_effect_slot_offsets():
    weapon = _row(1000000, reinforceTypeId=0, gemMountType=2, disableGemAttr=0,
                  attackBasePhysics=50, attackBaseMagic=0, correctStrength=40,
                  spEffectBehaviorId0=100, spEffectBehaviorId1=200,
                  spEffectBehaviorId2=-1, residentSpEffectId=300)
    reinforce = _row(0, physicsAtkRate=1.5, magicAtkRate=1, correctStrengthRate=2,
                     spEffectId1=1, spEffectId2=2, spEffectId3=0)
    tables = {
        "EquipParamWeapon": SimpleNamespace(rows={"1000000": weapon}),
        "ReinforceParamWeapon": SimpleNamespace(rows={"0": reinforce}),
        "SpEffectParam": SimpleNamespace(rows={
            "101": _row(101, bloodAttackPower=45),
            "202": _row(202, bloodAttackPower=5),
            "102": _row(102, bloodAttackPower=900),
            "201": _row(201, bloodAttackPower=900),
            "300": _row(300, bloodAttackPower=900),
        }),
        "EquipParamCustomWeapon": SimpleNamespace(rows={}),
    }
    projected = project_equipment(weapon, "weapon", tables, _ref)
    row = projected["rows"][0]
    assert row["attack_power"] == {"physical": 75, "magic": 0, "fire": None, "lightning": None, "holy": None}
    assert row["scaling_coefficients"]["strength"] == pytest.approx(0.8)
    assert row["status_buildup"]["bleed"] == 50
    assert row["status_buildup"]["poison"] is None
    assert {ref["record_id"] for ref in row["source_refs"] if ref["table"] == "SpEffectParam"} == {"101", "202"}
    tables["SpEffectParam"].rows.pop("202")
    assert project_equipment(weapon, "weapon", tables, _ref)["rows"][0]["status_buildup"]["bleed"] is None


def test_unique_weapons_exclude_dummy_affinities_and_missing_levels_do_not_shift():
    weapon = _row(1000000, reinforceTypeId=100, gemMountType=0, disableGemAttr=1)
    dummy = _row(1000100, reinforceTypeId=100)
    tables = {
        "EquipParamWeapon": SimpleNamespace(rows={"1000000": weapon, "1000100": dummy}),
        "ReinforceParamWeapon": SimpleNamespace(rows={
            "100": _row(100), "102": _row(102),
        }),
        "SpEffectParam": SimpleNamespace(rows={}),
        "EquipParamCustomWeapon": SimpleNamespace(rows={}),
    }
    rows = project_equipment(weapon, "weapon", tables, _ref)["rows"]
    assert [(row["affinity"], row["upgrade_level"]) for row in rows] == [("standard", 0)]
    tables["EquipParamCustomWeapon"].rows["99"] = _row(99, baseWepId=1000000, gemId=1, reinforceLv=25)
    projected = project_equipment(weapon, "weapon", tables, _ref)
    custom = projected["custom_variants"][0]
    assert custom["upgrade_level"] == 25
    assert custom["mapped"] is False
    assert not any(row["upgrade_level"] == 25 for row in projected["rows"])


def test_armor_converts_absorption_and_poise_without_filling_missing_values():
    armor = _row(1, neutralDamageCutRate=0.875, magicDamageCutRate=1.0,
                 toughnessCorrectRate=0.023, weight=0, resistPoison=0)
    row = project_equipment(armor, "armor", {}, _ref)["rows"][0]
    assert row["damage_negation"]["physical"] == 12.5
    assert row["damage_negation"]["magic"] == 0
    assert row["damage_negation"]["holy"] is None
    assert row["poise"] == 23
    assert row["weight"] == 0
    assert row["resistances"]["poison"] == 0
    assert row["resistances"]["bleed"] is None
    assert row["affinity"] is None
    assert "upgrade_level" in row["not_applicable_fields"]
