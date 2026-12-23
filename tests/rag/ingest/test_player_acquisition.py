import csv
from copy import deepcopy
import json
from pathlib import Path

import pytest

from elden_rag.domain.recipes import Recipe

from elden_rag.ingest.player_acquisition import (
    REVISION, award_lot_groups, boss_reward_acquisitions, collect_acquisitions, collect_event_acquisitions,
    collect_placed_acquisitions, placement_grace_reference,
    event_lot_groups, file_hash, lot_groups, measured_grace_locations, recipe_acquisitions, shop_requirements,
    shop_trade_requirements, verify_snapshot,
)


def _write_param(path: Path, rows: list[dict]) -> None:
    import xml.etree.ElementTree as ET
    root = ET.Element("param")
    container = ET.SubElement(root, "rows")
    for row in rows:
        ET.SubElement(container, "row", {key: str(value) for key, value in row.items()})
    ET.ElementTree(root).write(path, encoding="utf-8")


def _snapshot(path: Path, *, enemy: list[dict], shop: list[dict]) -> None:
    (path / "greenfield").mkdir(parents=True, exist_ok=True)
    for name, rows in (("enemy_drops.tsv", enemy), ("shop_rows.tsv", shop)):
        with (path / "greenfield" / name).open("w", encoding="utf-8", newline="") as stream:
            columns = list(rows[0]) if rows else ["unused"]
            writer = csv.DictWriter(stream, fieldnames=columns, delimiter="\t")
            writer.writeheader()
            writer.writerows(rows)
    (path / "LICENSE").write_text("MIT License\nSynthetic test fixture", encoding="utf-8")
    files = [{"path": file.relative_to(path).as_posix(), "bytes": file.stat().st_size, "sha256": file_hash(file)}
             for file in path.rglob("*") if file.is_file() and file.name != "manifest.json"]
    (path / "manifest.json").write_text(json.dumps({"revision": REVISION, "license": "MIT", "scope": "local-full", "files": files}), encoding="utf-8")


def test_shop_zero_price_is_preserved_and_other_cost_types_are_not_labeled_runes():
    row = {"id": "10", "costType": "0", "value": "0"}
    assert shop_requirements(row)[0]["quantity"] == 0
    assert "尚未核验" not in shop_requirements(row)[0]["summary_zh"]
    assert shop_requirements({**row, "costType": "3"}) is None


def test_import_does_not_guess_group_ownership_or_named_character_and_keeps_unknown_gates(tmp_path):
    param = tmp_path / "param"
    param.mkdir()
    _write_param(param / "EquipMtrlSetParam.param.xml", [])
    _write_param(param / "ShopLineupParam.param.xml", [{
        "id": 10, "equipType": 3, "equipId": 1, "value": 5, "costType": 0,
        "sellQuantity": -1, "eventFlag_forRelease": 0,
    }])
    _write_param(param / "ItemLotParam_enemy.param.xml", [
        {"id": lot, "lotItemCategory01": 1, "lotItemId01": 1, "lotItemNum01": 1, "lotItemBasePoint01": 100}
        for lot in (30, 31)
    ])
    _write_param(param / "NpcParam.param.xml", [
        {"id": 20, "nameId": 999, "itemLotId_enemy": 30},
        {"id": 21, "nameId": 999, "itemLotId_enemy": 31},
    ])
    source = tmp_path / "snapshot"
    enemy = [{"npc_id": "20", "npc_name": "Merchant Kale", "lot": str(lot), "slot": "1", "category": "1", "item_id": "1", "num": "1"} for lot in (30, 31)]
    shop = [{"row_id": "10", "equip_type": "3", "equip_id": "1", "value": "5", "sell_qty": "-1", "release_flag": "0", "region": "Fixture Region"}]
    _snapshot(source, enemy=enemy, shop=shop)
    ref = {"source_id": "fixture", "kind": "fact", "path": "fixture", "revision": "v1",
           "captured_at": "2026-09-27", "game_version": "1.17.1", "license": "local", "usage_restrictions": "local only"}
    records, summary, issues = collect_acquisitions(
        existing=[], entities=[{"entity_id": "er:goods:1"}, {"entity_id": "er:npc:999"}],
        param_root=param, snapshot=source, project=tmp_path, regulation_ref=ref, reviewed_drops=[],
    )
    assert len(records) == 2
    drop = next(row for row in records if row["acquisition_type"] == "enemy_drop")
    assert drop["source_entity"] is None
    assert drop["prerequisites"] is None
    assert drop["is_repeatable"] is None
    assert drop["location"] is None
    merchant = next(row for row in records if row["acquisition_type"] == "merchant")
    assert merchant["requirements"][0]["quantity"] == 5
    assert merchant["location"] is None
    assert merchant["prerequisites"] is None
    assert merchant["is_repeatable"] is True
    assert issues[0]["reason"] == "group_ownership_conflict"
    assert summary["semantic_coverage_complete"] is False

    # Zero-price detect rows may be trade returns, so they cannot add a purchase.
    _write_param(param / "ShopLineupParam.param.xml", [{
        "id": 10, "equipType": 3, "equipId": 1, "value": 0, "costType": 0,
        "sellQuantity": 1, "eventFlag_forRelease": 1,
    }])
    shop[0].update(value="0", sell_qty="1", release_flag="1")
    _snapshot(source, enemy=enemy, shop=shop)
    rows, summary, issues = collect_acquisitions(
        existing=[], entities=[{"entity_id": "er:goods:1"}], param_root=param,
        snapshot=source, project=tmp_path, regulation_ref=ref, reviewed_drops=[],
    )
    assert all(row["acquisition_type"] != "merchant" for row in rows)
    assert summary["counts"]["zero_price_trade_pending"] == 1
    assert any(row.get("reason") == "zero_price_trade_identity" for row in issues)


def test_trade_requires_all_material_identities_and_positive_quantities():
    material = {"materialId01": "1", "materialCate01": "4", "itemNum01": "1"}
    for slot in range(2, 7):
        material.update({f"materialId{slot:02}": "-1", f"materialCate{slot:02}": "4", f"itemNum{slot:02}": "-1"})
    catalog = {"er:goods:1": {"name_zh": "追忆", "name_en": "Remembrance"}}
    row = {"mtrlId": "900000"}
    requirements = shop_trade_requirements(row, {"900000": material}, catalog)
    assert requirements[0]["entity_id"] == "er:goods:1"
    assert requirements[0]["quantity"] == 1
    assert shop_trade_requirements(row, {}, catalog) is None
    assert shop_trade_requirements(row, {"900000": material}, {}) is None
    assert shop_trade_requirements(row, {"900000": {**material, "itemNum01": "0"}}, catalog) is None
    partial = {**material, "materialId02": "2", "itemNum02": "1"}
    assert shop_trade_requirements(row, {"900000": partial}, catalog) is None


def test_lot_group_accepts_contiguous_rows_but_stops_at_gap_or_other_root():
    npc = {"1": {"itemLotId_enemy": "30"}, "2": {"itemLotId_enemy": "32"}}
    assert lot_groups(npc, {str(n): {} for n in (30, 31, 32, 34)}) == {
        "30": {"30", "31"}, "32": {"32"},
    }


def test_snapshot_rejects_changed_source_and_public_scope(tmp_path):
    _snapshot(tmp_path / "snapshot", enemy=[], shop=[])
    root = tmp_path / "snapshot"
    verify_snapshot(root)
    (root / "greenfield/enemy_drops.tsv").write_text("changed", encoding="utf-8")
    with pytest.raises(ValueError, match="changed"):
        verify_snapshot(root)
    manifest = json.loads((root / "manifest.json").read_text(encoding="utf-8"))
    manifest["scope"] = "public-demo"
    (root / "manifest.json").write_text(json.dumps(manifest), encoding="utf-8")
    with pytest.raises(ValueError, match="unapproved"):
        verify_snapshot(root)


def test_snapshot_requires_manifest_binding_for_each_consumed_file(tmp_path):
    root = tmp_path / "snapshot"
    _snapshot(root, enemy=[], shop=[])
    manifest = json.loads((root / "manifest.json").read_text(encoding="utf-8"))
    manifest["files"] = [row for row in manifest["files"] if row["path"] != "greenfield/shop_rows.tsv"]
    (root / "manifest.json").write_text(json.dumps(manifest), encoding="utf-8")
    with pytest.raises(ValueError, match="not bound"):
        verify_snapshot(root, required=("greenfield/shop_rows.tsv",))


@pytest.mark.parametrize("flag,status", [(None, "not_required"), (10, "unmapped")])
def test_recipe_materials_preserve_quantities_without_promoting_unlock_hints(flag, status):
    recipe = Recipe.model_validate({
        "recipe_id": "er:recipe:1", "output_entity_id": "er:goods:1", "output_game_id": "Goods:1",
        "output_name_zh": "产物", "output_quantity": 1, "unlock_event_flag": flag,
        "unlock_hint_en": "An unreviewed cookbook name", "ingredients": [{
            "entity_id": "er:goods:2", "game_id": "Goods:2", "name_zh": "材料",
            "material_category_code": 4, "quantity": 2,
        }], "source_refs": [{"table": "ShopLineupParam_Recipe", "row_id": "1"}],
    })
    ref = {"source_id": "fixture", "kind": "fact", "path": "fixture", "revision": "v1",
           "captured_at": "2026-09-27", "game_version": "1.17.1", "license": "local", "usage_restrictions": "local only"}
    assert recipe_acquisitions((recipe,), entity_ids=set(), source_refs=[ref]) == []
    row = recipe_acquisitions((recipe,), entity_ids={"er:goods:1"}, source_refs=[ref])[0]
    assert row["requirements"][0]["quantity"] == 2
    assert row["prerequisites"] is None
    assert f"audit:recipe_unlock:{status}" in row["source_tags"]
    assert recipe.unlock_hint_en not in json.dumps(row)


def test_boss_awards_reject_changed_flags_and_never_execute_source_code(tmp_path):
    source = tmp_path / "snapshot"
    _snapshot(source, enemy=[], shop=[])
    relative = "greenfield/eldenring/tables/boss_reward_lots.py"
    script = source / relative
    script.parent.mkdir(parents=True)
    marker = tmp_path / "executed"
    script.write_text("BOSS_REWARD_LOT = {100: 1, 200: 2}\n"
                      f"__import__('pathlib').Path({str(marker)!r}).write_text('executed')\n", encoding="utf-8")
    manifest = json.loads((source / "manifest.json").read_text(encoding="utf-8"))
    manifest["files"].append({"path": relative, "sha256": file_hash(script), "bytes": script.stat().st_size})
    (source / "manifest.json").write_text(json.dumps(manifest), encoding="utf-8")
    param = tmp_path / "param"
    param.mkdir()
    rows = []
    for lot_id, flag in ((1, 100), (2, 999)):
        row = {"id": lot_id, "getItemFlagId": flag}
        for slot in range(1, 9):
            row.update({f"lotItemId{slot:02}": 1, f"lotItemCategory{slot:02}": 1,
                        f"lotItemNum{slot:02}": 1, f"lotItemBasePoint{slot:02}": 100 if slot == 1 else 0})
        rows.append(row)
    _write_param(param / "ItemLotParam_map.param.xml", rows)
    ref = {"source_id": "fixture", "kind": "fact", "path": "fixture", "revision": "v1",
           "captured_at": "2026-09-27", "game_version": "1.17.1", "license": "local", "usage_restrictions": "local only"}
    records, issues = boss_reward_acquisitions(snapshot=source, project=tmp_path, param_root=param,
                                             entity_ids={"er:goods:1"}, regulation_ref=ref)
    assert len(records) == 1
    assert records[0]["acquisition_type"] == "boss_reward"
    assert records[0]["source_entity"] is None
    assert records[0]["location"] is None
    assert records[0]["prerequisites"] is None
    assert "audit:boss_reward_identity_unverified" in records[0]["source_tags"]
    assert issues[0]["reason"] == "local_reward_flag_mismatch"
    assert not marker.exists()


def test_event_groups_stop_at_another_root_a_changed_flag_a_gap_and_zero_flag():
    lots = {str(lot): {"getItemFlagId": str(flag)} for lot, flag in (
        (100, 10), (101, 10), (102, 11), (103, 11), (104, 11), (106, 11), (200, 0), (201, 0),
    )}
    assert event_lot_groups(lots, {100, 103, 200}) == {
        100: ("100", "101"), 103: ("103", "104"), 200: ("200",),
    }
    assert event_lot_groups(lots, {100, 101})[100] == ("100",)


def _grace_fixture():
    nearest = [{"flag": "10", "grace_key": "20", "grace_name": "Shared Grace", "via": ""}]
    coordinates = [
        {"kind": "item", "key": "10", "map_id": "m10_00_00_00", "x": "3", "y": "4", "z": "0", "name": ""},
        {"kind": "grace", "key": "20", "map_id": "m10_00_00_00", "x": "0", "y": "0", "z": "0", "name": "Shared Grace"},
    ]
    warps = {"1": {"eventflagId": "20", "textId1": "2", "posX": "0", "posY": "0", "posZ": "0", "disableParam_NT": "1"}}
    catalog = {f"er:place:{i}": {"entity_type": "location", "name_zh": f"赐福{i}", "name_en": "Shared Grace"} for i in (1, 2)}
    return dict(nearest=nearest, coordinates=coordinates, warps=warps, catalog=catalog)


def test_measured_reference_uses_warp_identity_for_shared_names_and_is_not_a_route():
    locations, counts = measured_grace_locations(**_grace_fixture())
    assert "赐福2" in locations["10"] and "赐福1" not in locations["10"]
    assert "5 米" in locations["10"] and "直线位置参考" in locations["10"]
    assert "尚未核验" not in locations["10"]
    assert counts == {"measured_reference": 1}


@pytest.mark.parametrize("problem", [
    "arena_fallback", "shared_position", "duplicate_nearest", "different_maps", "wrong_name",
    "moved_warp", "nonfinite_item", "nonfinite_warp", "duplicate_warp", "missing_place",
])
def test_measured_reference_rejects_unproven_or_ambiguous_locations(problem):
    args = deepcopy(_grace_fixture())
    if problem == "arena_fallback":
        args["nearest"][0]["via"] = "boss_arena"
    elif problem == "shared_position":
        args["coordinates"].append(dict(args["coordinates"][0]))
    elif problem == "duplicate_nearest":
        args["nearest"].append(dict(args["nearest"][0]))
    elif problem == "different_maps":
        args["coordinates"][0]["map_id"] = "m11_00_00_00"
    elif problem == "wrong_name":
        args["catalog"]["er:place:2"]["name_en"] = "Another Grace"
    elif problem == "moved_warp":
        args["warps"]["1"]["posX"] = "5"
    elif problem == "nonfinite_item":
        args["coordinates"][0]["x"] = "nan"
    elif problem == "nonfinite_warp":
        args["warps"]["1"]["posX"] = "inf"
    elif problem == "duplicate_warp":
        args["warps"]["2"] = dict(args["warps"]["1"])
    else:
        del args["catalog"]["er:place:2"]
    assert measured_grace_locations(**args)[0] == {}


def test_event_import_preserves_alternative_dialogue_paths_and_explicit_root_boundaries(tmp_path):
    param = tmp_path / "param"
    param.mkdir()
    rows = []
    for lot, flag, item in ((100, 10, 1), (101, 10, 2), (102, 10, 3), (103, 10, 4),
                            (104, 11, 5), (200, 0, 6), (201, 0, 7), (300, 30, 8), (900, 90, 9)):
        row = {"id": lot, "getItemFlagId": flag}
        for slot in range(1, 9):
            row.update({f"lotItemId{slot:02}": item if slot == 1 else 0, f"lotItemCategory{slot:02}": 1,
                        f"lotItemNum{slot:02}": 1, f"lotItemBasePoint{slot:02}": 100 if slot == 1 else 0})
        rows.append(row)
    _write_param(param / "ItemLotParam_map.param.xml", rows)
    _write_param(param / "NpcParam.param.xml", [{"id": 77, "itemLotId_map": 102}])
    _write_param(param / "BonfireWarpParam.param.xml", [])
    source = tmp_path / "snapshot"
    _snapshot(source, enemy=[], shop=[])
    sources = {
        "esd_gifts.tsv": [{"talk_id": "1", "item_lot": "100", "gate_flag": "8", "gate_sense": sense} for sense in ("0", "1")]
                         + [{"talk_id": "2", "item_lot": "200", "gate_flag": "-1", "gate_sense": "1"}],
        "msb_gated_treasures.tsv": [{"item_lot_id": "300", "flag": "30", "in_chest": "2"}],
        "flag_lots.tsv": [{"flag": r["getItemFlagId"], "table": "map", "lot": r["id"], "slot": "1",
                           "category": "1", "item_id": r["lotItemId01"], "num": "9" if r["id"] == 103 else "1"}
                          for r in rows if r["getItemFlagId"]],
        "nearest_grace.tsv": [], "item_grace_coords.tsv": [],
    }
    for name, values in sources.items():
        with (source / "greenfield" / name).open("w", encoding="utf-8", newline="") as stream:
            writer = csv.DictWriter(stream, fieldnames=list(values[0]) if values else ["unused"], delimiter="\t")
            writer.writeheader()
            writer.writerows(values)
    _snapshot(source, enemy=[], shop=[])
    ref = {"source_id": "fixture", "kind": "fact", "path": "fixture", "revision": "v1",
           "captured_at": "2026-09-27", "game_version": None, "license": "local", "usage_restrictions": "local only"}
    records, summary, issues = collect_event_acquisitions(
        existing=[], entities=[{"entity_id": f"er:goods:{i}", "entity_type": "item"} for i in range(1, 10)],
        snapshot=source, param_root=param, project=tmp_path, regulation_ref=ref,
    )
    assert {r["entity_id"] for r in records} == {f"er:goods:{i}" for i in (1, 2, 3, 6, 8)}
    gift = next(r for r in records if r["entity_id"] == "er:goods:1")
    assert gift["acquisition_type"] == "quest_reward"
    assert set(gift["source_tags"]) == {"dialogue_path:1:8:0", "dialogue_path:1:8:1", "audit:dialogue_gift_branches_unverified"}
    assert gift["prerequisites"] is None
    drop = next(r for r in records if r["entity_id"] == "er:goods:3")
    assert drop["acquisition_type"] == "enemy_drop" and drop["source_entity"] is None
    assert all(r["location"] is None and r["is_repeatable"] is None for r in records)
    unflagged = next(r for r in records if r["entity_id"] == "er:goods:6")
    assert unflagged["source_flag_id"] is None
    assert next(r for r in records if r["entity_id"] == "er:goods:8")["acquisition_type"] == "pickup"
    assert issues[0]["reason"] == "local_event_slot_mismatch"
    assert summary["semantic_coverage_complete"] is False


def test_award_batch_keeps_changed_and_zero_flags_but_stops_at_gap_or_explicit_root():
    lots = {str(lot): {"getItemFlagId": str(flag)} for lot, flag in (
        (100, 10), (101, 11), (102, 0), (103, 12), (105, 12), (200, 0), (201, 20),
    )}
    assert award_lot_groups(lots, {100, 103, 200}) == {
        100: ("100", "101", "102"), 103: ("103",), 200: ("200", "201"),
    }


@pytest.mark.parametrize("problem", [None, "other_map", "bad_map", "nan_position", "warp_moved", "same_flag_twice", "name_conflict"])
def test_npc_instance_reference_requires_the_same_map_and_verified_local_warp(problem):
    args = _grace_fixture()
    args.pop("nearest")
    args["placement"] = {"map_id": "m10_00", "pos_x": "3", "pos_y": "4", "pos_z": "0"}
    if problem == "other_map":
        args["placement"]["map_id"] = "m11_00"
    elif problem == "bad_map":
        args["placement"]["map_id"] = "m10"
    elif problem == "nan_position":
        args["placement"]["pos_y"] = "nan"
    elif problem == "warp_moved":
        args["warps"]["1"]["posZ"] = "2"
    elif problem == "same_flag_twice":
        args["warps"]["2"] = dict(args["warps"]["1"])
    elif problem == "name_conflict":
        args["coordinates"][1]["name"] = "Other Grace"
    result = placement_grace_reference(**args)
    if problem:
        assert result is None
    else:
        assert "赐福2" in result and "5 米" in result and "直线位置参考" in result and "尚未核验" not in result


@pytest.mark.parametrize("map_id,allowed", [("m60_43_36_00", True), ("m61_43_36_00", False), ("m60_43_36_01", False)])
def test_world_reference_folds_only_verified_detailed_tiles_in_the_same_world(map_id, allowed):
    args = _grace_fixture()
    args.pop("nearest")
    args["coordinates"][1]["map_id"] = "m60_42_36_00"
    args["placement"] = {"map_id": map_id, "pos_x": "-253", "pos_y": "4", "pos_z": "0"}
    assert placement_grace_reference(**args) is None
    value = placement_grace_reference(**args, allow_world_tiles=True)
    if allowed:
        assert "5 米" in value
    else:
        assert value is None


def test_placement_import_is_scoped_preserves_slot_flags_and_rejects_binder_only_npc(tmp_path):
    param = tmp_path / "param"
    param.mkdir()
    rows = []
    for lot, flag, item in ((100, 10, 1), (101, 11, 2), (102, 12, 3), (900, 90, 4)):
        row = {"id": lot, "getItemFlagId": flag}
        for slot in range(1, 9):
            row.update({f"lotItemId{slot:02}": item if slot == 1 else 0, f"lotItemCategory{slot:02}": 1,
                        f"lotItemNum{slot:02}": 1, f"lotItemBasePoint{slot:02}": 100 if slot == 1 else 0})
        rows.append(row)
    _write_param(param / "ItemLotParam_map.param.xml", rows)
    _write_param(param / "ItemLotParam_enemy.param.xml", [])
    _write_param(param / "NpcParam.param.xml", [{"id": 77, "nameId": 8, "itemLotId_map": 100, "itemLotId_enemy": -1}])
    grace = _grace_fixture()
    _write_param(param / "BonfireWarpParam.param.xml", [{"id": key, **value} for key, value in grace["warps"].items()])
    source, placed = tmp_path / "snapshot", tmp_path / "placed"

    def write_tables(root, tables):
        _snapshot(root, enemy=[], shop=[])
        for name, values in tables.items():
            with (root / "greenfield" / name).open("w", encoding="utf-8", newline="") as stream:
                writer = csv.DictWriter(stream, fieldnames=list(values[0]) if values else ["unused"], delimiter="\t")
                writer.writeheader()
                writer.writerows(values)
        _snapshot(root, enemy=[], shop=[])

    write_tables(source, {
        "flag_lots.tsv": [{"flag": r["getItemFlagId"], "table": "map", "lot": r["id"], "slot": "1",
                           "category": "1", "item_id": r["lotItemId01"], "num": "1"} for r in rows],
        "esd_gifts.tsv": [], "msb_gated_treasures.tsv": [], "nearest_grace.tsv": [],
        "item_grace_coords.tsv": grace["coordinates"],
        "merchant_shops.tsv": [{"npc_param_id": "77", "npc_name_id": "8", "map_source": "binder",
                                "map_id": "m10_00", "pos_x": "3", "pos_y": "4", "pos_z": "0"}],
    })
    write_tables(placed, {"msb_flag_region.tsv": [
        {"flag": "10", "map_id": "m10_00", "item_lot_id": "100", "treasure_name": "award", "source": "event"},
        {"flag": "999", "map_id": "m10_00", "item_lot_id": "900", "treasure_name": "award", "source": "event"},
    ]})
    entities = [{"entity_id": f"er:goods:{i}", "entity_type": "item", "source_refs": []} for i in range(1, 5)]
    entities += [{"entity_id": key, "source_refs": [], **value} for key, value in grace["catalog"].items()]
    ref = {"source_id": "fixture", "kind": "fact", "path": "fixture", "revision": "v1",
           "captured_at": "2026-09-27", "game_version": None, "license": "local", "usage_restrictions": "local only"}
    kwargs = dict(existing=[], entities=entities, param_root=param, snapshot=source, placement_snapshot=placed,
                  project=tmp_path, regulation_ref=ref, path_targets={"er:goods:2", "er:goods:4"},
                  location_targets={"er:goods:2"})
    records, summary, issues = collect_placed_acquisitions(**kwargs)
    assert {r["entity_id"] for r in records} == {"er:goods:2"}
    assert all(r["source_flag_id"] == "11" and r["location"] is None and r["source_entity"] is None for r in records)
    assert all(r["is_repeatable"] is None for r in records)
    assert issues[0]["reason"] == "lot_table_or_flag_unresolved"
    assert summary["semantic_coverage_complete"] is False
    path = source / "greenfield/merchant_shops.tsv"
    path.write_text(path.read_text(encoding="utf-8").replace("binder", "msb+binder"), encoding="utf-8")
    _snapshot(source, enemy=[], shop=[])
    records, _, _ = collect_placed_acquisitions(**kwargs)
    drop = next(r for r in records if r["acquisition_type"] == "enemy_drop")
    assert "5 米" in drop["location"]
    assert next(r for r in records if r["acquisition_type"] == "unknown")["location"] is None
