from __future__ import annotations

import importlib.util
import json
import tempfile
import unittest
from pathlib import Path


SCRIPT = Path(__file__).resolve().parents[1] / "scripts" / "build_phase1_dataset.py"
SPEC = importlib.util.spec_from_file_location("phase1", SCRIPT)
assert SPEC and SPEC.loader
phase1 = importlib.util.module_from_spec(SPEC)
SPEC.loader.exec_module(phase1)


class PhaseOneTests(unittest.TestCase):
    def test_clean_text_removes_fmg_tags_and_normalizes_lines(self) -> None:
        self.assertEqual(phase1.clean_text("  使用 <?keyicon@1?>\r\n\r\n 道具  "), "使用\n道具")

    def test_online_filter_is_narrow(self) -> None:
        self.assertTrue(phase1.is_online_related("联机游玩的专用道具"))
        self.assertFalse(phase1.is_online_related("召唤灵魂协助战斗"))

    def test_drop_image_fields_is_recursive(self) -> None:
        stats = phase1.Counter()
        result = phase1.drop_image_fields(
            {"name": "Moonveil", "image": "url", "nested": {"icon": "url", "value": 3}},
            stats,
        )
        self.assertEqual(result, {"name": "Moonveil", "nested": {"value": 3}})
        self.assertEqual(stats["image_fields_removed"], 2)

    def test_all_ten_starting_classes_are_defined(self) -> None:
        self.assertEqual(len(phase1.STARTING_CLASSES), 10)
        self.assertIn("流浪骑士", phase1.STARTING_CLASSES.values())
        self.assertIn("一贫如洗", phase1.STARTING_CLASSES.values())

    def test_local_dlc_xml_loader_selects_only_requested_layer(self) -> None:
        with tempfile.TemporaryDirectory() as temp_dir:
            root = Path(temp_dir)
            (root / "GoodsName_dlc01.fmg.xml").write_text(
                '<fmg><entries><text id="1">幽影物品</text></entries></fmg>',
                encoding="utf-8",
            )
            (root / "GoodsName_dlc02.fmg.xml").write_text(
                '<fmg><entries><text id="1">DLC dummy</text></entries></fmg>',
                encoding="utf-8",
            )
            (root / "GoodsName.fmg.xml").write_text(
                '<fmg><entries><text id="2">本体物品</text></entries></fmg>',
                encoding="utf-8",
            )
            tables = phase1.load_fmg_xml_tables(root)
        self.assertEqual(tables, {"GoodsName.fmg": {"1": "幽影物品"}})

    def test_local_dlc_xml_loader_skips_base_id_overrides(self) -> None:
        with tempfile.TemporaryDirectory() as temp_dir:
            root = Path(temp_dir)
            xml = '<fmg><entries><text id="2220">调香师护符</text></entries></fmg>'
            (root / "AccessoryName_dlc01.fmg.xml").write_text(xml, encoding="utf-8")
            (root / "AccessoryName.fmg.xml").write_text(xml, encoding="utf-8")
            stats = phase1.Counter()
            tables = phase1.load_fmg_xml_tables(root, stats=stats)
        self.assertEqual(tables, {"AccessoryName.fmg": {}})
        self.assertEqual(stats["dlc_base_id_overlaps_skipped"], 1)

    def test_dlc_dummy_and_percent_null_are_empty(self) -> None:
        self.assertFalse(phase1.valid_text("DLC dummy"))
        self.assertFalse(phase1.valid_text("dummy"))
        self.assertFalse(phase1.valid_text("%null%"))

    def test_paired_texts_skip_placeholder_titles(self) -> None:
        stats = phase1.Counter()
        documents = phase1.build_paired_texts(
            {
                "TutorialTitle.fmg": {"1": "%null%"},
                "TutorialBody.fmg": {"1": "不应纳入"},
            },
            "revision",
            stats,
            "TutorialTitle.fmg",
            "TutorialBody.fmg",
            "攻略",
            "教程",
        )
        self.assertEqual(documents, [])
        self.assertEqual(stats["empty_records_skipped"], 1)

    def test_duplicate_starting_class_names_are_skipped(self) -> None:
        original_data_dir = phase1.API_DATA
        self.addCleanup(setattr, phase1, "API_DATA", original_data_dir)
        with tempfile.TemporaryDirectory() as temp_dir:
            phase1.API_DATA = Path(temp_dir)
            names = [
                "Warrior",
                "Warrior",
                *[name for name in phase1.STARTING_CLASSES if name != "Warrior"],
            ]
            records = [
                {"id": str(index), "name": name, "description": name, "image": "url"}
                for index, name in enumerate(names)
            ]
            (phase1.API_DATA / "classes.json").write_text(
                json.dumps(records), encoding="utf-8"
            )
            stats = phase1.Counter()
            documents = phase1.build_api_documents("abc", stats)
        self.assertEqual(len(documents), 10)
        self.assertEqual(stats["duplicate_starting_classes_skipped"], 1)

    def test_goods_subcategory_is_resolved_by_stable_id(self) -> None:
        stats = phase1.Counter()
        documents = phase1.build_chinese_entities(
            {"GoodsName.fmg": {"6050": "火焰啊，赐予我力量！"}},
            "revision",
            stats,
            goods_subcategories={"6050": "祷告"},
        )
        self.assertEqual(documents[0]["subcategory"], "祷告")
        self.assertEqual(documents[0]["metadata"]["classification_basis"], "local_regulation_param")

    def test_param_defaults_are_used_for_classification(self) -> None:
        with tempfile.TemporaryDirectory() as temp_dir:
            root = Path(temp_dir)
            (root / "Magic.param.xml").write_text(
                '<param><fields><field name="ezStateBehaviorType" defaultValue="1" />'
                '</fields><rows><row id="6050" /></rows></param>',
                encoding="utf-8",
            )
            (root / "EquipParamGoods.param.xml").write_text(
                '<param><fields><field name="goodsType" defaultValue="7" />'
                '<field name="isConsume" defaultValue="0" /></fields>'
                '<rows><row id="226000" /></rows></param>',
                encoding="utf-8",
            )
            resolved = phase1.load_goods_subcategories(root)
        self.assertEqual(resolved["6050"], "祷告")
        self.assertEqual(resolved["226000"], "骨灰")


if __name__ == "__main__":
    unittest.main()
