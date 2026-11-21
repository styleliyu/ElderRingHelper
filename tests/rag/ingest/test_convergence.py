import json
from pathlib import Path
import xml.etree.ElementTree as ET

import pytest

from elden_rag.ingest.convergence import (
    ConvergenceParamImporter, normalize, read_param, read_texts, validate_manifest, reinforcement_groups,
)
from elden_rag.ingest.detail_mechanics import PARAM_IMPORT_WHITELIST
from elden_rag.ingest.structured_data import STRUCTURED_FIELD_WHITELIST
from elden_rag.ingest.p0_adapter import P0Adapter


ROOT = Path(__file__).resolve().parents[3]


def text_file(root, table, values):
    path = root / "decoded/msg/zhocn/item" / f"{table}.fmg.xml"
    path.parent.mkdir(parents=True, exist_ok=True)
    tree = ET.Element("fmg")
    entries = ET.SubElement(tree, "entries")
    for key, text in values:
        ET.SubElement(entries, "text", id=str(key)).text = text
    ET.ElementTree(tree).write(path, encoding="utf-8")
    return path


def param_file(root, table, defaults, rows):
    path = root / "decoded/regulation-bin" / f"{table}.param.xml"
    path.parent.mkdir(parents=True, exist_ok=True)
    tree = ET.Element("param")
    fields = ET.SubElement(tree, "fields")
    for key, value in defaults.items():
        ET.SubElement(fields, "field", name=key, type="f32" if isinstance(value, float) else "s32", defaultValue=str(value))
    records = ET.SubElement(tree, "rows")
    for row in rows:
        ET.SubElement(records, "row", {key: str(value) for key, value in row.items()})
    ET.ElementTree(tree).write(path, encoding="utf-8")


def source_tree(root):
    names = set(PARAM_IMPORT_WHITELIST) | set(STRUCTURED_FIELD_WHITELIST) | {"EquipParamGem", "SwordArtsParam", "EquipParamGoods", "Magic", "BonfireWarpSubCategoryParam",
        "NpcParam", "ItemLotParam_map", "ItemLotParam_enemy", "ShopLineupParam", "EquipMtrlSetParam", "GestureParam"}
    for name in names:
        param_file(root, name, {}, [])
    param_file(root, "EquipParamWeapon", {"weight": 0.0, "attackBasePhysics": 0, "reinforceTypeId": 0,
        "spEffectBehaviorId0": -1, "spEffectBehaviorId1": -1, "spEffectBehaviorId2": -1,
        "gemMountType": 1, "disableGemAttr": 0}, [{"id": 1000000}, {"id": 1000100, "attackBasePhysics": 9}])
    param_file(root, "ReinforceParamWeapon", {"physicsAtkRate": 1.5}, [{"id": 0}])
    text_file(root, "WeaponName", [(1000000, '<font color="#fff">晨星剑</font>'), (1000100, "另一参数剑"), (2000000, "只有名称"), (3000000, "[ERROR]占位物品")])
    text_file(root, "WeaponCaption", [(1000000, "这是直接来自当前整合包的说明。")])
    text_file(root, "WeaponInfo", [(1000000, "\n")])
    (root / "sources/mod").mkdir(parents=True)
    (root / "sources/mod/regulation.bin").write_bytes(b"synthetic source only")
    return root


def test_text_patch_order_preserves_empty_override_and_quarantines_conflicts(tmp_path):
    base = text_file(tmp_path, "WeaponName", [(1, "base"), (2, "base two"), (3, "base three")])
    text_file(tmp_path, "WeaponName_dlc01", [(1, "patch"), (2, "%null%"), (3, "")])
    text_file(tmp_path, "WeaponName_dlc02", [(1, "conflict one"), (1, "conflict two")])
    original = base.read_bytes()
    selected, issues = read_texts(tmp_path, "zhocn")
    assert ("WeaponName", "1") not in selected
    assert selected[("WeaponName", "2")].text == "base two"
    assert selected[("WeaponName", "3")].text == ""
    assert issues[0]["kind"] == "conflicting_text"
    assert base.read_bytes() == original


def test_normalized_entries_keep_exact_source_anchors_and_do_not_invent_dlc_or_parameters(tmp_path):
    source = source_tree(tmp_path / "source")
    output = tmp_path / "candidate"
    result = normalize(source, output)
    assert result["entities"] == 3
    snapshot = P0Adapter(p0_root=output / "data/p0", documents_path=output / "data/normalized/documents.jsonl",
                         schema_path=ROOT / "schemas/p0.schema.json").load()
    assert all(entity.is_dlc is None for entity in snapshot.entities)
    assert next(entity for entity in snapshot.entities if entity.entity_id == "er:weapon:1000000").name_zh == "晨星剑"
    assert any("<font" in doc.text for doc in snapshot.documents)
    assert next(entity for entity in snapshot.entities if entity.name_zh == "只有名称").game_id is None
    caption = next(doc for doc in snapshot.documents if doc.source.table == "WeaponCaption")
    assert caption.text == "这是直接来自当前整合包的说明。"
    assert all(doc.text.strip() for doc in snapshot.documents)
    numeric = next(doc for doc in snapshot.documents if doc.source.table == "EquipParamWeapon")
    assert numeric.source.dataset == "convergence" and "regulation-bin/" in numeric.source.file
    assert "重量" in numeric.text and "0.0" in numeric.text
    second = next(row for row in snapshot.numeric_stats if row.entity_id == "er:weapon:1000100")
    assert second.damage_types["physical"] == 13.5
    assert any("ReinforceParamWeapon" in ref.source_id for ref in second.source_refs)
    importer = ConvergenceParamImporter(source / "decoded/regulation-bin", output / "source-manifest.json")
    imported = importer.load(snapshot.entities)
    assert not imported.rejected
    first = next(row for row in imported.records if row.entity_id == "er:weapon:1000000")
    assert first.base["weight"] == 0
    assert first.computed["equipment"]["rows"][0]["attack_power"]["physical"] == 0
    assert {row["affinity"] for row in first.computed["equipment"]["rows"]} == {None}
    assert all(ref["record_id"] != "1000100" for row in first.computed["equipment"]["rows"] for ref in row["source_refs"])


def test_goods_magic_id_collision_and_gesture_use_own_parameter_bindings(tmp_path):
    root = source_tree(tmp_path / 'source')
    text_file(root, 'GoodsName', [(8000, '石剑钥匙'), (9000, '魔法'), (10000, '动作')])
    text_file(root, 'GoodsCaption', [(8000, '能解开小恶魔像的封印'), (9000, '形成魔力光弹')])
    param_file(root, 'EquipParamGoods', {'goodsType': 1}, [{'id': 8000}, {'id': 9000, 'goodsType': 16}, {'id': 10000}])
    param_file(root, 'Magic', {'ezStateBehaviorType': 0}, [{'id': 8000}, {'id': 9000}])
    param_file(root, 'GestureParam', {'itemId': -1}, [{'id': 42, 'itemId': 10000}])
    output = tmp_path / 'candidate'
    normalize(root, output)
    rows = {row['entity_id']: row for row in map(json.loads, (output / 'data/p0/entities.jsonl').read_text(encoding='utf-8').splitlines())}
    assert rows['er:goods:8000']['entity_type'] == 'item'
    assert rows['er:goods:9000']['entity_type'] == 'sorcery'
    assert rows['er:goods:10000']['subcategory'] == 'items.gestures'


def test_goods_display_replacement_needs_a_unique_parameter_link_and_matching_prose(tmp_path):
    root = source_tree(tmp_path / "source")
    captions = ["菜单道具"] * 3 + ["独立功能"] + ["另一种物品"] * 3
    text_file(root, "GoodsName", [(index, "勾指") for index in range(1, 8)])
    text_file(root, "GoodsCaption", list(enumerate(captions, 1)))
    param_file(root, "EquipParamGoods", {"goodsType": 1, "appearanceReplaceItemId": -1}, [
        {"id": 1, "appearanceReplaceItemId": 2}, {"id": 2},
        {"id": 3, "appearanceReplaceItemId": 4}, {"id": 4},
        {"id": 5, "appearanceReplaceItemId": 7}, {"id": 6, "appearanceReplaceItemId": 7}, {"id": 7},
    ])
    output = tmp_path / "candidate"
    normalize(root, output)
    records = {int(row["entity_id"].rsplit(":", 1)[1]): row
               for row in map(json.loads, (output / "data/p0/entities.jsonl").read_text(encoding="utf-8").splitlines())
               if row["entity_id"].startswith("er:goods:")}
    assert records[1]["identity_id"] == records[2]["identity_id"]
    assert records[1]["identity_primary"] and not records[2]["identity_primary"]
    assert {ref["source_id"] for ref in records[1]["source_refs"]} >= {
        "convergence:EquipParamGoods:1", "convergence:EquipParamGoods:2",
    }
    assert all(records[index]["identity_id"] is None for index in (3, 4, 5, 6, 7))


def test_duplicate_parameters_and_foreign_source_manifests_fail_closed(tmp_path):
    param_file(tmp_path, "Test", {"zero": 0}, [{"id": 1}, {"id": 1}])
    with pytest.raises(ValueError, match="duplicate"):
        read_param(tmp_path / "decoded/regulation-bin", "Test")
    path = tmp_path / "source-manifest.json"
    path.write_text(json.dumps({"dataset_id": "eldenring", "package_version": "3.0.2.0",
                               "canonical_source": {"regulation_version_code": 11711000}}), encoding="utf-8")
    with pytest.raises(ValueError, match="foreign"):
        validate_manifest(path)


@pytest.mark.parametrize("rows,named", [
    ([{"id": 1, "reinforceGoodsId": 2}, {"id": 2, "reinforceGoodsId": 1}], {"1", "2"}),
    ([{"id": 1, "reinforceGoodsId": 3}, {"id": 2, "reinforceGoodsId": 3}, {"id": 3}], {"1", "2", "3"}),
    ([{"id": 1, "reinforceGoodsId": 2}], {"1"}),
    ([{"id": 1, "reinforceGoodsId": 2}, {"id": 2}], {"1"}),
    ([{"id": 1, "reinforceGoodsId": 2}, {"id": 2, "goodsType": 7}], {"1", "2"}),
])
def test_uncertain_reinforcement_chains_are_not_merged(tmp_path, rows, named):
    param_file(tmp_path, "EquipParamGoods", {"goodsType": 8, "reinforceGoodsId": -1}, rows)
    issues = []
    assert reinforcement_groups(read_param(tmp_path / "decoded/regulation-bin", "EquipParamGoods"), named, issues) == {}
    assert issues[0]["kind"] == "reinforcement_chain_unresolved"


def test_explicit_reinforcement_chain_groups_catalog_preserves_concrete_details_and_same_names(tmp_path):
    import runpy
    from elden_rag.application import SearchService
    from elden_rag.application.catalog import CatalogService, CatalogQuery
    from elden_rag.application.entry_detail_service import EntryDetailService
    from elden_rag.storage import ReadOnlyRepository

    source = source_tree(tmp_path / "source")
    param_file(source, "EquipParamGoods", {"goodsType": 8, "reinforceGoodsId": -1, "consumeMP": 0, "weight": 0.0}, [
        {"id": 100, "reinforceGoodsId": 700, "consumeMP": -1}, {"id": 700, "reinforceGoodsId": 330, "consumeMP": 3}, {"id": 330},
        {"id": 500, "goodsType": 0}, {"id": 600, "goodsType": 0}, {"id": 900, "reinforceGoodsId": 700},
    ])
    text_file(source, "GoodsName", [(100, "约西"), (700, "约西＋１"), (330, "约西＋２"), (500, "同名物品"), (600, "同名物品")])
    output = tmp_path / "candidate"
    runpy.run_path(str(ROOT / "scripts/build_convergence_dataset.py"))["build"](source, output, ROOT)
    with ReadOnlyRepository.open_current(output / "rag") as repository:
        catalog = CatalogService(repository)
        try:
            result = catalog.browse(CatalogQuery(query="约西"))
            assert result["total"] == 1
            assert result["items"][0]["id"] == "er:goods:100"
            assert result["items"][0]["type"] == "spirit_ash"
            assert catalog.browse(CatalogQuery(query="同名物品"))["total"] == 2
            assert repository.article_member_ids("er:goods:330") == ("er:goods:330",)
            assert len(repository.identity_member_ids("er:goods:330")) == 3
            service = EntryDetailService(SearchService(repository))
            for entity_id, level, cost in (("er:goods:100", 0, None), ("er:goods:700", 1, 3), ("er:goods:330", 2, 0)):
                detail = service.get_detail(entity_id)
                assert detail.entry.entity_id == entity_id
                assert detail.reinforcement.selected_level == level
                assert [v.entity_id for v in detail.reinforcement.variants] == ["er:goods:100", "er:goods:700", "er:goods:330"]
                section = next(s for s in detail.sections if s.kind == "equipment")
                assert section.data.stats[0].upgrade_level == level
                assert section.data.stats[0].fp_cost == cost
        finally:
            catalog.close()


def test_same_name_weapon_comparison_keeps_own_types_stats_and_ids(tmp_path):
    import runpy
    from elden_rag.application import SearchService
    from elden_rag.application.catalog import CatalogService, CatalogQuery
    from elden_rag.application.entry_detail_service import EntryDetailService
    from elden_rag.storage import DetailReadOnlyRepository

    source = source_tree(tmp_path / "source")
    text_file(source, "WeaponName", [(1000000, "同名之刃"), (1000100, "同名之刃")])
    param_file(source, "EquipParamWeapon", {"weight": 0.0, "wepType": 14, "attackBasePhysics": 0,
        "reinforceTypeId": 0}, [{"id": 1000000}, {"id": 1000100, "wepType": 5, "attackBasePhysics": 9}])
    output = tmp_path / "candidate"
    runpy.run_path(str(ROOT / "scripts/build_convergence_dataset.py"))["build"](source, output, ROOT)
    with DetailReadOnlyRepository.open_current(output / "detail") as repository:
        detail = EntryDetailService(SearchService(repository)).get_detail("er:weapon:1000000")
        peers = {row.entity_id: row for row in detail.same_name_configurations}
        assert set(peers) == {"er:weapon:1000000", "er:weapon:1000100"}
        assert peers["er:weapon:1000000"].hint.weapon_type == 14
        assert peers["er:weapon:1000100"].hint.weapon_type == 5
        assert peers["er:weapon:1000000"].stat.attack_power["physical"] == 0
        assert peers["er:weapon:1000100"].stat.attack_power["physical"] == 13.5
        assert repository.get_entity("er:weapon:1000000")["identity_id"] is None
        catalog = CatalogService(repository)
        try:
            assert catalog.browse(CatalogQuery(query="同名之刃"))["total"] == 2
            assert catalog.equipment_hints["er:weapon:1000100"]["weapon_type"] == 5
        finally:
            catalog.close()
