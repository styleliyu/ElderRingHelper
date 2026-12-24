"""Regression tests for THT placeholder filtering, FMG layering, and disposition tracking."""
from __future__ import annotations

from contextlib import closing
import importlib.util
from pathlib import Path
import sqlite3

import pytest

from elden_rag.domain.dataset import Publication, Release
from elden_rag.ingest.convergence import TextRow
from elden_rag.ingest.knowledge import Writer, create_store, release_id
from elden_rag.ingest.tht_adapter import THT_RELEASE_VERSION, import_regulation_standard, import_tht_standard
from elden_rag.ingest.tht_placeholders import (
    REVIEWED_EXCLUDED_PLACEHOLDERS,
    REVIEWED_UPSTREAM_MISLABELED_ENTITIES,
    classify_placeholder_disposition,
    is_placeholder_text,
    resolve_fmg_layer,
)


def _load_tht_adapter_helpers():
    path = Path(__file__).with_name("test_tht_adapter.py")
    spec = importlib.util.spec_from_file_location("_tht_adapter_test_helpers", path)
    assert spec and spec.loader
    mod = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(mod)
    return mod


_HELPERS = _load_tht_adapter_helpers()
_build_fmg = _HELPERS._build_fmg
_build_param = _HELPERS._build_param
_create_mini_decoded_tht = _HELPERS._create_mini_decoded_tht
_write_xml = _HELPERS._write_xml


def test_placeholder_detection_catches_prefixed_and_exact_markers_without_false_positives():
    # Exact placeholders
    for value in ("", "   ", "%null%", "dummy", "DLC dummy", "[ERROR]", "[dummy]", "<ERROR>", "*****", "(dummyText)"):
        assert is_placeholder_text(value) is True, f"expected placeholder: {value!r}"

    # Prefixed technical placeholders with trailing body text
    for value in (
        "[ERROR]死眠长裤",
        "[ERROR]“银色泪滴”阿史米",
        "[ERROR]厚重蛇骨刀",
        "[error]纠缠脐带",
        "[DUMMY]测试物品",
        "<ERROR>legacy item",
        "  [ERROR]墓地乌鸦的信",
    ):
        assert is_placeholder_text(value) is True, f"expected prefixed placeholder: {value!r}"

    # Normal Chinese + English mixed game terms must NEVER be falsely filtered
    for value in (
        "百相化身（Crucible Aspect）",
        "FP 恢复药水",
        "PVP 专用道具",
        "DLC 区域Boss 奖励",
        "黄金树立誓 (Golden Vow)",
        "失色锻造石【10】",
        "Dummy 的练习木偶",
        "Error 修正笔记",
    ):
        assert is_placeholder_text(value) is False, f"unexpected false positive: {value!r}"


def test_fmg_layer_resolution_covers_missing_higher_explicit_delete_placeholder_and_conflicts():
    def row(layer: int, text: str | None, idx: int = 0) -> TextRow:
        return TextRow("GoodsName", "100", text, f"layer{layer}.fmg.xml", idx, layer)

    # 1. Missing higher layer / %null% inherits valid base text
    resolved, issue = resolve_fmg_layer({0: [row(0, "无战技")], 2: [row(2, None)]})
    assert issue is None
    assert resolved is not None and resolved.text == "无战技"

    # 2. Explicit empty string in higher layer deletes lower layer (must NOT fall back!)
    resolved, issue = resolve_fmg_layer({0: [row(0, "旧物品")], 2: [row(2, "")]})
    assert issue is None
    assert resolved is not None and resolved.text == "" and resolved.layer == 2

    # 3. Pure dummy patch slot in higher layer does NOT erase valid lower layer (e.g. ArtsName#10)
    resolved, issue = resolve_fmg_layer({0: [row(0, "无战技")], 2: [row(2, "DLC dummy")]})
    assert issue is None
    assert resolved is not None and resolved.text == "无战技" and resolved.layer == 0

    # 4. Higher layer actively marking an entry as [ERROR]body must NOT fall back to lower layer
    resolved, issue = resolve_fmg_layer({0: [row(0, "旧装备")], 2: [row(2, "[ERROR]旧装备")]})
    assert issue is None
    assert resolved is not None and resolved.text == "[ERROR]旧装备" and resolved.layer == 2

    # 5. All layers are pure placeholders -> keep highest placeholder so caller records audit issue
    resolved, issue = resolve_fmg_layer({0: [row(0, "dummy")], 2: [row(2, "DLC dummy")]})
    assert issue is None
    assert resolved is not None and resolved.text == "DLC dummy" and resolved.layer == 2

    # 6. Conflicting texts at same highest valid layer -> unresolved conflict issue
    resolved, issue = resolve_fmg_layer({0: [row(0, "基准名")], 2: [row(2, "名字A", 0), row(2, "名字B", 1)]})
    assert resolved is None
    assert issue is not None and issue["kind"] == "conflicting_text" and issue["layer"] == 2


def test_reviewed_disposition_registry_covers_all_81_tht_error_rows():
    # 2 reviewed active cut-quest items (Kalé questline)
    assert set(REVIEWED_UPSTREAM_MISLABELED_ENTITIES) == {"er:goods:8156", "er:goods:8181"}
    for eid, disp in REVIEWED_UPSTREAM_MISLABELED_ENTITIES.items():
        assert disp.disposition == "upstream_mislabeled_active"
        assert disp.reviewed_name_zh == "墓地乌鸦的信"
        assert "[ERROR]" not in disp.reviewed_name_zh
        assert disp.reason and disp.evidence_refs

    # 7 omnipotent-merchant-only cut armor/talisman entries quarantined under Policy 2A
    omni_excluded = {
        eid for eid, disp in REVIEWED_EXCLUDED_PLACEHOLDERS.items()
        if disp.disposition == "omnipotent_merchant_only_cut_content"
    }
    assert omni_excluded == {
        "er:protector:1930300",
        "er:protector:700000",
        "er:protector:700100",
        "er:protector:700200",
        "er:protector:700300",
        "er:protector:701000",
        "er:accessory:6100",
    }

    # Unreviewed [ERROR] entries default to quarantined unreviewed_placeholder
    unreviewed = classify_placeholder_disposition("er:goods:999999", "[ERROR]未知测试项")
    assert unreviewed.disposition == "unreviewed_placeholder"
    assert unreviewed.reviewed_name_zh is None


def test_tht_adapter_enforces_placeholder_isolation_preserves_affinities_and_reviewed_active_items(tmp_path: Path):
    """End-to-end synthetic THT import verifying all Batch C placeholder and layering rules."""
    root = _create_mini_decoded_tht(tmp_path)
    reg = root / "regulation-bin"
    zh = root / "msg/zhocn/item_dlc02-msgbnd-dcx"

    # Augment EquipParamWeapon with a THT-unlocked infusable weapon (9080000 Serpentbone Blade)
    # whose 12 affinity FMG rows still carry vanilla [ERROR] prefix, plus an uninfusable weapon (23020000).
    wep_xml = (reg / "EquipParamWeapon.param.xml").read_text(encoding="utf-8")
    extra_weps = "\n".join([
        '    <row id="9080000" originEquipWep="9080000" swordArtsParamId="115" wepType="13" gemMountType="2" disableGemAttr="0" weight="6.0" attackBasePhysics="120" />',
        '    <row id="9080100" originEquipWep="9080000" swordArtsParamId="115" wepType="13" gemMountType="2" disableGemAttr="0" weight="6.0" attackBasePhysics="110" correctStrength="70" />',
        '    <row id="9080200" originEquipWep="9080000" swordArtsParamId="115" wepType="13" gemMountType="2" disableGemAttr="0" weight="6.0" attackBasePhysics="105" correctAgility="75" />',
        '    <row id="23020000" originEquipWep="23020000" swordArtsParamId="115" wepType="23" gemMountType="0" disableGemAttr="1" weight="17.0" attackBasePhysics="154" />',
        '    <row id="23020100" originEquipWep="23020000" swordArtsParamId="115" wepType="23" gemMountType="0" disableGemAttr="1" weight="17.0" attackBasePhysics="140" />',
    ])
    (reg / "EquipParamWeapon.param.xml").write_text(
        wep_xml.replace("  </rows>", f"{extra_weps}\n  </rows>"), encoding="utf-8"
    )

    # Augment EquipParamProtector with cut armor 1930300 (Deathbed Smalls, omni-merchant only)
    prot_xml = (reg / "EquipParamProtector.param.xml").read_text(encoding="utf-8")
    (reg / "EquipParamProtector.param.xml").write_text(
        prot_xml.replace("  </rows>", '    <row id="1930300" weight="1.0" headEquip="1" />\n  </rows>'),
        encoding="utf-8",
    )

    # Augment EquipParamAccessory with cut talisman 6100 (Entwining Umbilical Cord, omni-merchant only)
    acc_xml = (reg / "EquipParamAccessory.param.xml").read_text(encoding="utf-8")
    (reg / "EquipParamAccessory.param.xml").write_text(
        acc_xml.replace("  </rows>", '    <row id="6100" weight="0.5" refId="-1" iconId="18780" />\n  </rows>'),
        encoding="utf-8",
    )

    # Augment EquipParamGoods with:
    # - 8156: Kalé restored cut-quest letter (goodsType=12, iconId=294, active Caption + map lot)
    # - 8147: unused Asimi cut item (no THT edit)
    # - 8130: unused Rya necklace with vanilla leftover map lot (must be excluded along with its route)
    # - 98: vanilla [ERROR] repurposed as active "无上卢恩" (normal non-error name in THT)
    # - 5555: item deleted by higher DLC layer via explicit empty string ""
    # - 5556: item with mixed Chinese + English normal name ("FP 恢复凝露")
    goods_xml = (reg / "EquipParamGoods.param.xml").read_text(encoding="utf-8")
    extra_goods = "\n".join([
        '    <row id="8156" goodsType="12" iconId="294" />',
        '    <row id="8147" goodsType="1" iconId="0" />',
        '    <row id="8130" goodsType="1" iconId="3064" />',
        '    <row id="98" goodsType="0" isConsume="1" iconId="2098" />',
        '    <row id="5555" goodsType="0" isConsume="1" iconId="2099" />',
        '    <row id="5556" goodsType="0" isConsume="1" iconId="2100" />',
    ])
    (reg / "EquipParamGoods.param.xml").write_text(
        goods_xml.replace("  </rows>", f"{extra_goods}\n  </rows>"), encoding="utf-8"
    )

    # Add map lots for 8156 (active) and 8130 (cut leftover)
    lot_xml = (reg / "ItemLotParam_map.param.xml").read_text(encoding="utf-8")
    extra_lots = "\n".join([
        '    <row id="1038430030" getItemFlagId="1030300803" lotItemId01="8156" lotItemCategory01="1" lotItemNum01="1" lotItemBasePoint01="1000" />',
        '    <row id="100810" getItemFlagId="400081" lotItemId01="8130" lotItemCategory01="1" lotItemNum01="1" lotItemBasePoint01="1000" />',
    ])
    (reg / "ItemLotParam_map.param.xml").write_text(
        lot_xml.replace("  </rows>", f"{extra_lots}\n  </rows>"), encoding="utf-8"
    )

    # Update FMGs
    wep_name_path = zh / "WeaponName.fmg.xml"
    wep_name_path.write_text(
        wep_name_path.read_text(encoding="utf-8").replace(
            "  </entries>",
            "\n".join([
                '    <text id="9080000">蛇骨刀</text>',
                '    <text id="9080100">[ERROR]厚重蛇骨刀</text>',
                '    <text id="9080200">[ERROR]锋利蛇骨刀</text>',
                '    <text id="23020000">巨型棍棒</text>',
                '    <text id="23020100">[ERROR]厚重巨型棍棒</text>',
            ]) + "\n  </entries>",
        ),
        encoding="utf-8",
    )
    prot_name_path = zh / "ProtectorName.fmg.xml"
    prot_name_path.write_text(
        prot_name_path.read_text(encoding="utf-8").replace(
            "  </entries>",
            '    <text id="1930300">[ERROR]死眠长裤</text>\n  </entries>',
        ),
        encoding="utf-8",
    )
    acc_name_path = zh / "AccessoryName.fmg.xml"
    acc_name_path.write_text(
        acc_name_path.read_text(encoding="utf-8").replace(
            "  </entries>",
            '    <text id="6100">[ERROR]纠缠脐带</text>\n  </entries>',
        ),
        encoding="utf-8",
    )
    goods_name_path = zh / "GoodsName.fmg.xml"
    goods_name_path.write_text(
        goods_name_path.read_text(encoding="utf-8").replace(
            "  </entries>",
            "\n".join([
                '    <text id="8156">[ERROR]墓地乌鸦的信</text>',
                '    <text id="8147">[ERROR]“银色泪滴”阿史米</text>',
                '    <text id="8130">[ERROR]菈雅的项链</text>',
                '    <text id="98">无上卢恩</text>',
                '    <text id="5555">将被上层清空的旧道具</text>',
                '    <text id="5556">FP 恢复凝露 (DLC 测试用词)</text>',
            ]) + "\n  </entries>",
        ),
        encoding="utf-8",
    )
    # DLC02 explicitly deletes 5555 with empty string ""
    _write_xml(
        zh / "GoodsName_dlc02.fmg.xml",
        '<?xml version="1.0" encoding="utf-8"?>\n<fmg>\n  <entries>\n    <text id="5555"></text>\n  </entries>\n</fmg>',
    )
    goods_cap_path = zh / "GoodsCaption.fmg.xml"
    if goods_cap_path.is_file():
        goods_cap_path.write_text(
            goods_cap_path.read_text(encoding="utf-8").replace(
                "  </entries>",
                '    <text id="8156">以难以辨识的暗语写成，绑在墓地乌鸦的鸟爪上的信。正是咖列需要的东西。</text>\n  </entries>',
            ),
            encoding="utf-8",
        )
    else:
        _write_xml(
            goods_cap_path,
            _build_fmg([(8156, "以难以辨识的暗语写成，绑在墓地乌鸦的鸟爪上的信。正是咖列需要的东西。")]),
        )

    db_path = tmp_path / "std.sqlite3"
    spec = Publication(
        identity=Release(game="eldenring", dataset="the-hollow-throne", release=THT_RELEASE_VERSION),
        scope="snapshot",
        languages=("zh-CN",),
        label_en="The Hollow Throne",
        rag_sha256="a" * 64,
        detail_sha256="b" * 64,
    )
    with create_store(db_path) as db:
        writer = Writer(db, spec)
        report = import_tht_standard(writer, root)
        db.commit()

        rel_key = release_id(spec.identity)
        ent_rows = {
            r[0]: (r[1], r[2])
            for r in db.execute("SELECT id, kind, description FROM entities WHERE release=?", (rel_key,))
        }
        names = {
            r[0]: r[1]
            for r in db.execute("SELECT entity, value FROM names WHERE release=? AND role='display' AND language='zh'", (rel_key,))
        }
        route_ents = {r[0] for r in db.execute("SELECT entity FROM routes WHERE release=?", (rel_key,))}
        issues = db.execute("SELECT kind, source_table, record, detail FROM import_issues WHERE release=?", (rel_key,)).fetchall()

        # 1. Zero [ERROR] prefixes leak into display names
        assert not [n for n in names.values() if "[error]" in n.lower()]

        # 2. Reviewed active cut-quest letter 8156 is preserved with clean name & active route
        assert "er:goods:8156" in ent_rows
        assert names["er:goods:8156"] == "墓地乌鸦的信"
        assert "er:goods:8156" in route_ents

        # 3. Cut / omni-only / explicitly-deleted entries are excluded from entities & routes
        for excluded in ("er:goods:8147", "er:goods:8130", "er:protector:1930300", "er:accessory:6100", "er:goods:5555"):
            assert excluded not in ent_rows
            assert excluded not in route_ents

        # 4. Repurposed slot 98 and mixed Chinese+English 5556 are imported cleanly
        assert names["er:goods:98"] == "无上卢恩"
        assert names["er:goods:5556"] == "FP 恢复凝露 (DLC 测试用词)"

        # 5. [ERROR] weapon affinity variant entities are excluded, BUT primary weapon 9080000
        #    keeps its full standard + heavy + keen computed equipment matrix!
        for var_id in ("er:weapon:9080100", "er:weapon:9080200", "er:weapon:23020100"):
            assert var_id not in ent_rows
        assert "er:weapon:9080000" in ent_rows
        mech_row = db.execute(
            "SELECT computed FROM mechanics WHERE release=? AND entity=?",
            (rel_key, "er:weapon:9080000"),
        ).fetchone()
        assert mech_row is not None
        import json
        eq_rows = json.loads(mech_row[0])["equipment"]["rows"]
        assert {"standard", "heavy", "keen"} <= {r["affinity"] for r in eq_rows}

        # 6. Audit issues record explicit disposition reasons
        issue_by_rid = {(tbl, rid): (kind, detail) for kind, tbl, rid, detail in issues}
        assert issue_by_rid[("ProtectorName", "1930300")][0] == "omnipotent_merchant_only_cut_content"
        assert issue_by_rid[("AccessoryName", "6100")][0] == "omnipotent_merchant_only_cut_content"
        assert issue_by_rid[("GoodsName", "8147")][0] == "unused_vanilla_cut_content"
        assert issue_by_rid[("WeaponName", "9080100")][0] == "weapon_affinity_placeholder"
        assert "placeholder_dispositions" in report

    # 7. Safety check: if a DIFFERENT dataset (e.g., vanilla) has 8156 without THT evidence (no Caption & iconId=0),
    #    it MUST NOT be admitted via THT's reviewed list!
    (zh / "GoodsCaption.fmg.xml").write_text(_build_fmg([]), encoding="utf-8")
    (reg / "EquipParamGoods.param.xml").write_text(
        (reg / "EquipParamGoods.param.xml").read_text(encoding="utf-8").replace(
            'id="8156" goodsType="12" iconId="294"',
            'id="8156" goodsType="1" iconId="0"',
        ),
        encoding="utf-8",
    )
    db_van = tmp_path / "vanilla_check.sqlite3"
    van_spec = Publication(
        identity=Release(game="eldenring", dataset="eldenring", release="1.17.1"),
        scope="snapshot",
        languages=("zh-CN",),
        label_en="Base Game",
        rag_sha256="c" * 64,
        detail_sha256="d" * 64,
    )
    with create_store(db_van) as db:
        writer = Writer(db, van_spec)
        import_regulation_standard(
            writer,
            reg_bin=root / "regulation.bin",
            reg_dir=reg,
            zh_dir=root / "msg/zhocn",
            dataset_id="eldenring",
            release_version="1.17.1",
        )
        db.commit()
        rel_key = release_id(van_spec.identity)
        assert db.execute(
            "SELECT 1 FROM entities WHERE release=? AND id=?", (rel_key, "er:goods:8156")
        ).fetchone() is None
