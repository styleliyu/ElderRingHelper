from __future__ import annotations

import json
from pathlib import Path

import pytest
from pydantic import ValidationError

from elden_rag.domain.detail_mechanics import MechanicalEffect, MechanicalRecord
from elden_rag.ingest.detail_mechanics import (
    PARAM_IMPORT_WHITELIST,
    DetailParamImporter,
)


REPO_ROOT = Path(__file__).resolve().parents[3]
ENTITY_PATH = REPO_ROOT / "data" / "p0" / "entities.jsonl"


def _entities(*entity_ids: str) -> list[dict[str, object]]:
    wanted = set(entity_ids)
    result: list[dict[str, object]] = []
    with ENTITY_PATH.open(encoding="utf-8") as handle:
        for line in handle:
            value = json.loads(line)
            if value.get("entity_id") in wanted:
                result.append(value)
    assert {value["entity_id"] for value in result} == wanted
    return result


def test_param_import_whitelist_builds_versioned_mechanics_for_representative_types() -> None:
    expected_tables = {
        "EquipParamWeapon",
        "EquipParamProtector",
        "EquipParamAccessory",
        "Magic",
        "ReinforceParamWeapon",
        "CalcCorrectGraph",
        "AttackElementCorrectParam",
        "EquipParamCustomWeapon",
        "SpEffectParam",
    }
    assert set(PARAM_IMPORT_WHITELIST) == expected_tables
    assert all("paramdexName" not in fields for fields in PARAM_IMPORT_WHITELIST.values())

    entities = _entities(
        "er:weapon:1000000",  # ordinary weapon
        "er:weapon:9060000",  # special weapon
        "er:weapon:21550000",  # DLC shield
        "er:weapon:40500000",  # DLC bow
        "er:weapon:43500000",  # DLC crossbow
        "er:weapon:12500000",  # DLC weapon
        "er:protector:10000",
        "er:accessory:1000",
        "er:goods:2004300",  # DLC sorcery
    )
    result = DetailParamImporter(contexts="shared").load(entities)

    assert result.counts == {
        "entities_seen": len(entities),
        "supported_entities": len(entities),
        "records": len(entities),
        "rejected": 0,
        "tables": 9,
    }
    assert [record.record_id for record in result.records] == sorted(
        record.record_id for record in result.records
    )

    by_entity = {record.entity_id: record for record in result.records}
    moonveil = by_entity["er:weapon:9060000"]
    assert moonveil.detail_kind == "weapon"
    assert moonveil.base["attack"]["physical"] == 73.0
    assert moonveil.base["attack"]["magic"] == 87.0
    assert moonveil.multipliers["reinforcement"][0]["level"] == 0
    assert moonveil.scaling["base_attribute_scaling"]["dexterity"] == 0.5
    assert set(moonveil.scaling["graphs"]["6"]["damage_types"]) >= {
        "bleed",
        "poison",
        "sleep",
    }
    assert moonveil.computed is not None
    assert moonveil.computed["status"] == "partial"
    assert moonveil.computed["formula_version"] == "p5-t2-base-projection-v1"
    assert moonveil.computed["inputs"]["player_attributes"] is None
    assert any(effect.status == "interpreted" for effect in moonveil.effects)

    shield = by_entity["er:weapon:21550000"]
    assert shield.detail_kind == "shield"
    assert shield.base["flags"]["detail_kind"] == "shield"
    assert any(effect.status == "uninterpreted" for effect in shield.effects)

    spell = by_entity["er:goods:2004300"]
    assert spell.detail_kind == "sorcery"
    assert spell.base["requirements"]["intelligence"] == 26.0
    assert spell.computed is not None
    assert spell.computed["status"] == "unavailable"

    for record in result.records:
        assert all("path" not in source.model_dump() for source in record.source_refs)
        wire = json.dumps(record.model_dump(mode="json"), ensure_ascii=False).casefold()
        assert '"raw"' not in wire
        assert '"raw_param"' not in wire
        assert '"all_fields"' not in wire


def test_param_import_is_deterministic_and_context_bound() -> None:
    entities = _entities("er:weapon:9060000")
    first = DetailParamImporter(contexts=("shared", "pve", "shared")).load(entities)
    second = DetailParamImporter(contexts=("shared", "pve", "shared")).load(entities)

    assert first.manifest.model_dump(mode="json") == second.manifest.model_dump(mode="json")
    assert first.records == second.records
    assert {record.context for record in first.records} == {"pve", "shared"}
    assert {
        record.computed["inputs"]["context"]
        for record in first.records
        if record.computed is not None
    } == {"pve", "shared"}


def test_detail_models_reject_wrong_version_and_raw_effect_fields() -> None:
    with pytest.raises(ValueError, match="1.17.1"):
        DetailParamImporter(game_version="1.17.0")

    with pytest.raises(ValidationError, match="forbidden raw field"):
        MechanicalEffect(
            effect_id=1,
            status="interpreted",
            fields={"raw": "must not cross the boundary"},
        )

    record = DetailParamImporter().load(_entities("er:weapon:9060000")).records[0]
    payload = record.model_dump(mode="python")
    payload["computed"] = {"raw_param": {"attackBasePhysics": 73}}
    with pytest.raises(ValidationError, match="forbidden raw field"):
        MechanicalRecord.model_validate(payload)
