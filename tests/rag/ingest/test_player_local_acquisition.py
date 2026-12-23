import json
from pathlib import Path

import pytest

from elden_rag.ingest.player_acquisition import file_hash
from elden_rag.ingest.player_local_acquisition import collect_local_acquisitions, verify_local_snapshot


def _write_param(path, rows):
    import xml.etree.ElementTree as ET
    root = ET.Element("param")
    container = ET.SubElement(root, "rows")
    for row in rows:
        ET.SubElement(container, "row", {key: str(value) for key, value in row.items()})
    ET.ElementTree(root).write(path, encoding="utf-8")


def _local_fixture(tmp_path: Path):
    from elden_rag.ingest.player_acquisition import _record
    param = tmp_path / "param"
    param.mkdir()
    lots = []
    for lot, flag, item in ((200, 10, 2), (201, 11, 3), (900, 90, 4)):
        row = {"id": lot, "getItemFlagId": flag}
        for slot in range(1, 9):
            row.update({f"lotItemId{slot:02}": item if slot == 1 else 0, f"lotItemCategory{slot:02}": 1,
                        f"lotItemNum{slot:02}": 1, f"lotItemBasePoint{slot:02}": 100 if slot == 1 else 0})
        lots.append(row)
    _write_param(param / "ItemLotParam_map.param.xml", lots)
    _write_param(param / "ItemLotParam_enemy.param.xml", [{"id": 30, "getItemFlagId": 0}])
    _write_param(param / "NpcParam.param.xml", [{"id": 77, "itemLotId_map": 200, "itemLotId_enemy": 30}])
    grace = {
        "warps": {"1": {"eventflagId": "20", "textId1": "2", "posX": "0", "posY": "0", "posZ": "0"}},
        "coordinates": [{"kind": "grace", "key": "20", "map_id": "m10_00_00_00",
                         "x": "0", "y": "0", "z": "0", "name": "Grace"}],
        "catalog": {"er:place:2": {"entity_type": "location", "name_zh": "赐福2", "name_en": "Grace"}},
    }
    _write_param(param / "BonfireWarpParam.param.xml", [{"id": key, **value} for key, value in grace["warps"].items()])
    snapshot = tmp_path / "tables"
    (snapshot / "greenfield").mkdir(parents=True)
    import csv
    with (snapshot / "greenfield/item_grace_coords.tsv").open("w", encoding="utf-8", newline="") as stream:
        writer = csv.DictWriter(stream, fieldnames=list(grace["coordinates"][0]), delimiter="\t")
        writer.writeheader()
        writer.writerows(grace["coordinates"])
    regulation = tmp_path / "data/sources/eldenring-local-params/regulation.bin"
    regulation.parent.mkdir(parents=True)
    regulation.write_bytes(b"synthetic fixture")
    local = tmp_path / "local"
    local.mkdir()
    asset = {"asset_path": "/map/mapstudio/m10_00_00_00.msb.dcx", "asset_sha256": "synthetic"}
    data = {
        "npc-instances.jsonl": [{**asset, "npc_param_id": 77, "map_id": "m10_00_00_00", "position": {"x": 3, "y": 4, "z": 0}},
                                {**asset, "npc_param_id": 99, "map_id": "m10_00_00_00", "position": {"x": 0, "y": 0, "z": 0}}],
        "treasures.jsonl": [], "event-awards.jsonl": [], "dialogue-commands.jsonl": [],
        "asset-manifest.jsonl": [{"path": asset["asset_path"], "sha256": "synthetic"}], "parse-errors.jsonl": [],
    }
    for name, rows in data.items():
        (local / name).write_text("".join(json.dumps(r) + "\n" for r in rows), encoding="utf-8")
    manifest = {"source_kind": "local_original_game", "scope": "local-full", "license": "游戏专有内容",
                "status": "collected", "archive_headers": {"regulation.bin": file_hash(regulation)}, "tools": {}, "generators": {},
                "captured_at": "2026-09-27", "game_version": "fixture", "usage_restrictions": "local only"}
    manifest["files"] = [{"path": path.name, "sha256": file_hash(path), "bytes": path.stat().st_size} for path in local.iterdir()]
    (local / "manifest.json").write_text(json.dumps(manifest), encoding="utf-8")
    ref = {"source_id": "fixture", "kind": "fact", "path": "fixture", "revision": "v1",
           "captured_at": "2026-09-27", "game_version": None, "license": "local", "usage_restrictions": "local only"}
    drop = _record(key="p10-enemy:fixture:30:1:er:goods:1", entity_id="er:goods:1", kind="enemy_drop", param_id="30",
                   source_row="fixture", refs=[ref])
    drop["source_tags"] = ["npc_param:77"]
    entities = [{"entity_id": f"er:goods:{i}", "entity_type": "item", "source_refs": []} for i in range(1, 5)]
    entities += [{"entity_id": key, "source_refs": [], **value} for key, value in grace["catalog"].items()]
    return dict(existing=[drop], entities=entities, param_root=param, snapshot=snapshot, local_snapshot=local,
                project=tmp_path, regulation_ref=ref, path_targets={"er:goods:3", "er:goods:4"},
                location_targets={"er:goods:1", "er:goods:3"})


def test_native_instance_binds_exact_npc_and_batch_without_inventing_gates_or_other_targets(tmp_path):
    args = _local_fixture(tmp_path)
    before = json.dumps(args["existing"], sort_keys=True)
    records, summary = collect_local_acquisitions(**args)
    assert {row["entity_id"] for row in records} == {"er:goods:1", "er:goods:3"}
    assert all("5 米" in row["location"] for row in records)
    assert next(row for row in records if row["entity_id"] == "er:goods:3")["source_flag_id"] == "11"
    assert all(row["source_entity"] is None and row["is_repeatable"] is None for row in records)
    assert json.dumps(args["existing"], sort_keys=True) == before
    assert summary["semantic_coverage_complete"] is False
    args["existing"][0]["source_tags"] = ["npc_param:99"]
    records, _ = collect_local_acquisitions(**args)
    assert next(row for row in records if row["entity_id"] == "er:goods:1")["location"] is None


@pytest.mark.parametrize("problem", ["changed_output", "wrong_regulation", "unsafe_path"])
def test_local_snapshot_rejects_changed_inputs_and_unsafe_paths(tmp_path, problem):
    args = _local_fixture(tmp_path)
    local = args["local_snapshot"]
    if problem == "changed_output":
        (local / "npc-instances.jsonl").write_text("", encoding="utf-8")
    elif problem == "wrong_regulation":
        (tmp_path / "data/sources/eldenring-local-params/regulation.bin").write_bytes(b"changed")
    else:
        path = local / "manifest.json"
        manifest = json.loads(path.read_text(encoding="utf-8"))
        manifest["files"][0]["path"] = "../outside"
        path.write_text(json.dumps(manifest), encoding="utf-8")
    with pytest.raises(ValueError):
        verify_local_snapshot(local, tmp_path)


def _rebind(local):
    path = local / "manifest.json"
    manifest = json.loads(path.read_text(encoding="utf-8"))
    manifest["files"] = [{"path": p.name, "sha256": file_hash(p), "bytes": p.stat().st_size}
                         for p in local.iterdir() if p.name != "manifest.json"]
    path.write_text(json.dumps(manifest), encoding="utf-8")


def test_direct_awards_keep_item_ids_separate_from_lots_and_quantity_flags(tmp_path):
    args = _local_fixture(tmp_path)
    local = args["local_snapshot"]
    asset = {"asset_path": "/map/mapstudio/m10_00_00_00.msb.dcx", "asset_sha256": "synthetic"}
    rows = [{**asset, "bank": 2003, "instruction_id": 43, "item_type": 3, "value": 3,
             "map_id": "m10_00_00_00", "quantity_flag": 44, "quantity_flag_bits": 1},
            {**asset, "bank": 2003, "instruction_id": 71, "value": 115, "map_id": "m10_00_00_00"}]
    (local / "direct-items.jsonl").write_text("".join(json.dumps(r) + "\n" for r in rows), encoding="utf-8")
    (local / "gesture-params.jsonl").write_text(json.dumps({"id": 115, "itemId": 4}) + "\n", encoding="utf-8")
    _rebind(local)
    records, _ = collect_local_acquisitions(**args)
    direct = [r for r in records if r["acquisition_id"].startswith("p10-local-direct:")]
    assert {r["entity_id"] for r in direct} == {"er:goods:3", "er:goods:4"}
    assert all(r["source_flag_id"] is None and r["location"] is None for r in direct)
    assert all(r["prerequisites"] is None and r["is_repeatable"] is None for r in direct)
    assert all("audit:direct_award_conditions_unverified" in r["source_tags"] for r in direct)
    rows[0]["argument_call_chain"] = [{**asset, "asset_sha256": "changed"}]
    (local / "direct-items.jsonl").write_text("".join(json.dumps(r) + "\n" for r in rows), encoding="utf-8")
    _rebind(local)
    with pytest.raises(ValueError, match="caller"):
        verify_local_snapshot(local, tmp_path)


def test_empty_flask_uses_exact_inventory_replacement_and_retains_unknown_conditions(tmp_path):
    args = _local_fixture(tmp_path)
    goods = tmp_path / "data/sources/eldenring-local-params/extracted/EquipParamGoods.param.xml"
    goods.parent.mkdir()
    rows = [{"id": 250, "replaceItemId": 251, "isConsume": 1, "replaceCategory": 0},
            {"id": 251, "replaceItemId": 250, "isConsume": 0, "replaceCategory": 0}]
    _write_param(goods, rows)
    full = dict(args["existing"][0], entity_id="er:goods:250", acquisition_id="full-flask")
    args["existing"].append(full)
    args["entities"] += [{"entity_id": f"er:goods:{i}", "entity_type": "item", "source_refs": []} for i in (250, 251)]
    args["path_targets"] = {"er:goods:251"}
    records, _ = collect_local_acquisitions(**args)
    empty = next(r for r in records if r["entity_id"] == "er:goods:251")
    assert empty["source_entity"] == "er:goods:250" and empty["location"] is None
    assert empty["acquisition_type"] == "unknown" and empty["prerequisites"] is None
    assert "audit:replacement_conditions_unverified" in empty["source_tags"]
    assert empty["source_flag_id"] is None and empty["is_repeatable"] is None
    rows[1]["replaceItemId"] = 999
    _write_param(goods, rows)
    records, _ = collect_local_acquisitions(**args)
    assert not any(r["entity_id"] == "er:goods:251" for r in records)
