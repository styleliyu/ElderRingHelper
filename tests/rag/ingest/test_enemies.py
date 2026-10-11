from __future__ import annotations

import json
import hashlib
from pathlib import Path
import pytest
from pydantic import ValidationError

from elden_rag.domain.entry_detail import EnemyResistance
from elden_rag.ingest.enemies import EnemyParamImporter, enemy_bindings, project_enemy


def test_enemy_bindings_do_not_treat_name_id_as_parameter_id_or_guess_names() -> None:
    entities = [dict(entity_id="er:npc:90", entity_type="boss"), dict(entity_id="er:npc:91", entity_type="creature")]
    npc = {"20": {"nameId": 91}, "90": {"nameId": 0}}
    bound, missing = enemy_bindings(entities, npc, [], [])
    assert bound["er:npc:91"]["20"]["basis"] == "npc_name_id"
    assert not bound["er:npc:90"]
    assert missing["er:npc:90"] == "no_exact_parameter_binding"


def test_shared_phase_bar_and_duplicate_instances_remain_unresolved() -> None:
    entities = [dict(entity_id=f"er:npc:{name}", entity_type="boss") for name in (90, 91)]
    npc = {"20": {"nameId": 0}}
    instances = [dict(map_id="m10", entity_id=100, npc_param_id=20)]
    bars = [dict(map_id="m10", entity_id=100, name_id=name) for name in (90, 91)]
    bound, missing = enemy_bindings(entities, npc, instances, bars)
    assert all(not rows for rows in bound.values())
    assert set(missing.values()) == {"shared_healthbar_phase_unresolved"}
    _, missing = enemy_bindings(entities, npc, instances * 2, bars[:1])
    assert missing["er:npc:90"] == "healthbar_instance_unresolved"


def test_exact_healthbar_binding_preserves_region_and_evidence() -> None:
    bar = dict(map_id="m10", entity_id=100, name_id=90, event_id=1)
    bound, missing = enemy_bindings([dict(entity_id="er:npc:90", entity_type="boss")],
        {"20": {"nameId": 0}}, [dict(map_id="m10", entity_id=100, npc_param_id=20)], [bar])
    assert not missing
    assert bound["er:npc:90"]["20"] == {"basis": "event_healthbar", "regions": ["m10"],
        "evidence": [{**bar, "instance": dict(map_id="m10", entity_id=100, npc_param_id=20)}]}


def test_base_values_separate_zero_unknown_immunity_and_stance() -> None:
    value = project_enemy({"hp": 0, "toughness": 999, "superArmorDurability": -1,
        "resist_poison": 999, "resist_blood": 0, "neutralDamageCutRate": 1.2},
        {"regions": []}, [], variant_id="npc:1", phase=None)
    assert value["hp"] == 0
    assert value["stance"] is None
    assert value["damage_negation"]["physical"] == -20
    assert value["damage_negation"]["fire"] is None
    assert value["resistances"]["poison"] == {"state": "known", "threshold": 999}
    assert value["resistances"]["bleed"] == {"state": "known", "threshold": 0}
    assert value["resistances"]["sleep"] == {"state": "unknown", "threshold": None}
    assert value["cycle"] is None and value["multiplayer"] is None


def test_merged_map_part_binds_exact_origin_and_keeps_storage_provenance() -> None:
    instance = dict(map_id="m60_13_09_02", part="m60_52_38_00-c4730_9002", entity_id=1052380800, npc_param_id=20)
    bar = dict(map_id="m60_52_38_00", entity_id=1052380800, name_id=90)
    bound, missing = enemy_bindings([dict(entity_id="er:npc:90", entity_type="boss")],
        {"20": {"nameId": 0}}, [instance], [bar])
    assert not missing
    assert bound["er:npc:90"]["20"]["regions"] == ["m60_52_38_00"]
    assert bound["er:npc:90"]["20"]["evidence"] == [{**bar, "instance": instance}]


@pytest.mark.parametrize("change", [
    {"map_id": "m61_13_09_02"}, {"map_id": "m60_14_09_02"},
    {"map_id": "m60_13_09_00"}, {"part": "c4730_9002"},
    {"part": "m60_52_38_00-c4730_9002-extra"}, {"entity_id": 1052380801},
])
def test_merged_map_does_not_guess_world_tile_part_or_entity(change: dict) -> None:
    instance = dict(map_id="m60_13_09_02", part="m60_52_38_00-c4730_9002", entity_id=1052380800, npc_param_id=20)
    instance.update(change)
    _, missing = enemy_bindings([dict(entity_id="er:npc:90", entity_type="boss")],
        {"20": {"nameId": 0}}, [instance], [dict(map_id="m60_52_38_00", entity_id=1052380800, name_id=90)])
    assert missing["er:npc:90"] == "healthbar_instance_unresolved"


def test_shared_phase_across_storage_and_original_map_remains_unresolved() -> None:
    instance = dict(map_id="m60_13_09_02", part="m60_52_38_00-c4730_9002", entity_id=1052380800, npc_param_id=20)
    bars = [dict(map_id=map_id, entity_id=1052380800, name_id=name)
            for map_id, name in [("m60_52_38_00", 90), ("m60_13_09_02", 91)]]
    bound, missing = enemy_bindings([dict(entity_id=f"er:npc:{name}", entity_type="boss") for name in (90, 91)],
        {"20": {"nameId": 0}}, [instance], bars)
    assert all(not rows for rows in bound.values())
    assert set(missing.values()) == {"shared_healthbar_phase_unresolved"}


def test_duplicate_original_and_merged_instances_remain_unresolved() -> None:
    instance = dict(map_id="m60_13_09_02", part="m60_52_38_00-c4730_9002", entity_id=1052380800, npc_param_id=20)
    _, missing = enemy_bindings([dict(entity_id="er:npc:90", entity_type="boss")],
        {"20": {"nameId": 0}}, [instance, {**instance, "map_id": "m60_52_38_00"}],
        [dict(map_id="m60_52_38_00", entity_id=1052380800, name_id=90)])
    assert missing["er:npc:90"] == "healthbar_instance_unresolved"


@pytest.mark.parametrize("state,threshold", [("immune", 0), ("unknown", 999), ("known", None), ("known", -1)])
def test_resistance_rejects_contradictory_states(state: str, threshold: float | None) -> None:
    with pytest.raises(ValidationError):
        EnemyResistance(state=state, threshold=threshold)


@pytest.mark.parametrize("change,error", [("hash", "hash mismatch"), ("scope", "reviewed local"), ("path", "path/hash mismatch"), ("duplicate", "duplicate enemy")])
def test_enemy_import_rejects_changed_or_unreviewed_sources(tmp_path: Path, change: str, error: str) -> None:
    source = tmp_path / "NpcParam.xml"
    source.write_text("<param/>", encoding="utf-8")
    manifest = {"schema_version": "p10-enemy-source-v1", "game_version": "1.17.1", "scope": "local-full",
        "regulation_sha256": "766521f9508de3a3532df61c45a1c2d93340f1ff7ed8306ab20df761712ca2ab",
        "files": [{"role": "npc", "path": source.name, "sha256": hashlib.sha256(source.read_bytes()).hexdigest()}]}
    if change == "hash":
        manifest["files"][0]["sha256"] = "0" * 64
    elif change == "scope":
        manifest["scope"] = "public-demo"
    elif change == "path":
        manifest["files"][0]["path"] = "../outside.xml"
    else:
        manifest["files"].append(manifest["files"][0])
    selected = tmp_path / "source.json"
    selected.write_text(json.dumps(manifest), encoding="utf-8")
    with pytest.raises(ValueError, match=error):
        EnemyParamImporter(selected, project_root=tmp_path).load(())
