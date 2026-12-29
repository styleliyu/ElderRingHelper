"""Batch E regression tests: mechanic whitelist, THT-specific params, and precision Diff."""
from __future__ import annotations

from contextlib import closing
import json
from pathlib import Path
import sqlite3

import pytest
from pydantic import ValidationError

from elden_rag.application.catalog import CatalogQuery, CatalogService
from elden_rag.application.entry_detail_service import EntryDetailService
from elden_rag.domain.dataset import Release, ReleaseSpec
from elden_rag.domain.entry_detail import (
    EntryDetail,
    MechanicData,
    MechanicSection,
)
from elden_rag.domain.p0 import Entity
from elden_rag.ingest.knowledge import Writer, create_store
from elden_rag.ingest.mechanics import (
    MechanicDeclaration,
    TutorialClaim,
    declaration_to_entity_and_enrichment,
    load_mechanic_declarations,
    load_published_mechanics_for_dataset,
    load_tutorial_claims,
    summarize_mechanic_declarations,
    summarize_tutorial_claims,
)
from elden_rag.ingest.tht_adapter import (
    THT_RELEASE_VERSION,
    classify_tht_scaling_grade,
    import_regulation_standard,
    import_tht_standard,
    read_tht_scaling_thresholds,
    read_tht_weapon_effects,
    strip_fmg_rich_text,
)
from elden_rag.ingest.tht_audit import DATASET_ID
from elden_rag.ingest.tht_diff import compare_tht_against_vanilla
from elden_rag.evaluation.build.tht_projection import project_tht_from_standard
from elden_rag.interfaces.seo_pages import _render_entry_html
from elden_rag.storage.detail_repository import DetailReadOnlyRepository


def _write_xml(path: Path, content: str) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(content.strip() + "\n", encoding="utf-8")


def _write_fmg(path: Path, entries: list[tuple[int, str]]) -> None:
    body = "\n".join(f'    <text id="{rid}">{text}</text>' for rid, text in entries)
    _write_xml(path, f'<?xml version="1.0" encoding="utf-8"?>\n<fmg>\n  <entries>\n{body}\n  </entries>\n</fmg>')


def _write_param(
    path: Path,
    fields: list[tuple[str, str, object]],
    rows: list[tuple[int, dict[str, object]]],
) -> None:
    f_xml = "\n".join(
        f'    <field name="{name}" type="{ftype}" defaultValue="{default}" />'
        for name, ftype, default in fields
    )
    r_lines = []
    for rid, vals in rows:
        attrs = " ".join(f'{k}="{v}"' for k, v in {"id": rid, **vals}.items())
        r_lines.append(f"    <row {attrs} />")
    r_xml = "\n".join(r_lines)
    _write_xml(path, f'<?xml version="1.0" encoding="utf-8"?>\n<param>\n  <fields>\n{f_xml}\n  </fields>\n  <rows>\n{r_xml}\n  </rows>\n</param>')


def _build_minimal_mechanic_decl(status: str = "published", **overrides) -> dict:
    base = {
        "schema_version": 1,
        "mechanic_id": "er:mechanic:tht-grace-merchant",
        "dataset_id": "the-hollow-throne",
        "release": "tht-1.17.1-2026.09.28",
        "mode": "standard",
        "status": status,
        "name_zh": "赐福万能商人",
        "name_en": "Grace Omnipotent Merchant",
        "aliases": ["万能商人", "赐福商店", "赐福能买东西吗"],
        "summary_zh": "在赐福菜单中可开关的便捷购买功能，不影响常规商店与地图掉落词条。",
        "applies_to": ["standard"],
        "rules": [
            {
                "title": "开启与关闭方式",
                "trigger": "在赐福菜单中选择开关项",
                "description": "关闭后普通赐福不再显示，仅大赐福或候王礼拜堂赐福可重新开启。",
                "effect": "支持本周目彻底禁用，进入下周目自动恢复。",
            }
        ],
        "thresholds": [],
        "limitations": ["不生成逐物品商店获取记录，常规获取途径保持独立"],
        "vanilla_comparison": "原版无此系统，仅重回巅峰 Mod 提供。",
        "global_impacts": ["ShopLineupParam >= 9080000 统一隔离为该机制，不进入物品获取表"],
        "related_entities": [],
        "evidence_level": "game_text" if status == "published" else "pending",
        "source_refs": (
            [
                {
                    "source_id": "tht:EventTextForTalk:15000578",
                    "kind": "fact",
                    "locator": "msg/zhocn/menu_dlc02-msgbnd-dcx/EventTextForTalk.fmg.xml#15000578",
                    "revision": "tht-2026.09.28",
                }
            ]
            if status == "published"
            else []
        ),
    }
    base.update(overrides)
    return base


def test_mechanic_fullstack_whitelist_and_detail_rendering(tmp_path: Path) -> None:
    # 1. Domain Entity accepts entity_type='mechanic'
    entity_payload = {
        "schema_version": 1,
        "entity_id": "er:mechanic:tht-grace-merchant",
        "game_id": None,
        "entity_type": "mechanic",
        "subcategory": "system_mechanic",
        "name_zh": "赐福万能商人",
        "name_en": "Grace Omnipotent Merchant",
        "aliases": ["万能商人", "赐福商店"],
        "identity_id": None,
        "form_id": None,
        "identity_primary": True,
        "is_dlc": False,
        "description": "赐福处可开关的便捷购买功能。",
        "verification_status": "verified_source_record_identity",
        "source_refs": [
            {
                "source_id": "tht:EventTextForTalk:15000578",
                "kind": "fact",
                "path": "local://the-hollow-throne/EventTextForTalk.fmg.xml",
                "revision": "tht-2026.09.28",
                "captured_at": "2026-12-22",
                "game_version": "1.17.1",
                "license": "local",
                "usage_restrictions": "local-full",
            }
        ],
    }
    parsed_entity = Entity.model_validate(entity_payload)
    assert parsed_entity.entity_type == "mechanic"

    # 2. Schema v2 entry_enrichments CHECK constraint accepts kind='mechanic'
    schema_sql = Path("src/elden_rag/storage/schema_v2.sql").read_text(encoding="utf-8")
    db_path = tmp_path / "schema_check.sqlite3"
    with closing(sqlite3.connect(db_path)) as conn, conn:
        conn.executescript(schema_sql)
        conn.execute(
            "INSERT INTO build_manifest VALUES ('b1', 2, 'sha', '{}')"
        )
        conn.execute(
            "INSERT INTO entities VALUES ('er:mechanic:tht-grace-merchant', 'b1', NULL, 'mechanic', 'system_mechanic', '赐福万能商人', 'Grace Omnipotent Merchant', '赐福万能商人', 'grace omnipotent merchant', NULL, NULL, 1, 0, 'desc', 'verified', '[]')"
        )
        decl = MechanicDeclaration.model_validate(_build_minimal_mechanic_decl())
        _, section = declaration_to_entity_and_enrichment(decl)
        conn.execute(
            "INSERT INTO entry_enrichments VALUES (?, 'b1', 'mechanic', ?, 'local_only')",
            (decl.mechanic_id, section.model_dump_json()),
        )
        row = conn.execute(
            "SELECT kind FROM entry_enrichments WHERE entity_id=?",
            (decl.mechanic_id,),
        ).fetchone()
        assert row == ("mechanic",)

    # 3. EntryDetailService routes mechanic cleanly (no weapon/acquisition section) and SSR renders it
    class _StubRepo:
        public_only = False

        def enrichments_for_entity(self, entity_id: str):
            return (section.model_dump(mode="json"),)

    class _StubSearchService:
        build_id = "b1"
        profile = "local-full"
        repository = _StubRepo()
        quest_enabled = False

        def get_entity(self, entity_id: str):
            return {
                "status": "found",
                "build_id": "b1",
                "entity": entity_payload,
                "aliases": ["万能商人", "赐福商店"],
                "facts": [],
                "stats": [],
                "acquisitions": [],
                "relations": [],
                "evidence": [],
            }

    svc = EntryDetailService(_StubSearchService())
    detail = svc.get_detail("er:mechanic:tht-grace-merchant")
    assert isinstance(detail, EntryDetail)
    assert detail.entry.detail_kind == "mechanic"
    kinds = [s.kind for s in detail.sections]
    assert "mechanic" in kinds
    assert "acquisition" not in kinds
    assert "weapon" not in kinds
    assert detail.image is None

    restricted = _render_entry_html(
        detail_dict=detail.model_dump(mode="json"),
        dataset_id="the-hollow-throne",
        base_url="https://example.test",
        lang="zh",
    )
    assert "赐福万能商人" in restricted
    assert "机制规则" not in restricted
    assert "仅大赐福或候王礼拜堂赐福可重新开启" not in restricted

    # Exercise the same rendering contract with an independently authored fixture.
    authored = detail.model_dump(mode="json")
    section = next(s for s in authored["sections"] if s["kind"] == "mechanic")
    assert section["source_refs"][0]["usage_restrictions"] == "local-full"
    assert "仅大赐福或候王礼拜堂赐福可重新开启" in section["data"]["rules"][0]["description"]
    section["source_refs"] = [{"source_id": "fixture:editorial-rule", "kind": "fact"}]
    html_doc = _render_entry_html(
        detail_dict=authored,
        dataset_id="the-hollow-throne",
        base_url="https://example.test",
        lang="zh",
    )
    assert "机制规则" in html_doc
    assert "赐福万能商人" in html_doc
    assert "仅大赐福或候王礼拜堂赐福可重新开启" in html_doc


def test_mechanic_declaration_evidence_completeness_enforcement(tmp_path: Path) -> None:
    # Published without source_refs must be rejected
    with pytest.raises(ValidationError):
        MechanicDeclaration.model_validate(
            _build_minimal_mechanic_decl(status="published", source_refs=[])
        )
    # Published with evidence_level='pending' must be rejected
    with pytest.raises(ValidationError):
        MechanicDeclaration.model_validate(
            _build_minimal_mechanic_decl(status="published", evidence_level="pending")
        )
    # Pending without verification_gap must be rejected
    with pytest.raises(ValidationError):
        MechanicDeclaration.model_validate(
            _build_minimal_mechanic_decl(status="pending_verification", source_refs=[])
        )

    # Valid mixed JSONL reports exact published/candidate counts & 100% published evidence completeness
    jsonl_path = tmp_path / "mechanics.jsonl"
    items = [
        _build_minimal_mechanic_decl(status="published"),
        _build_minimal_mechanic_decl(
            mechanic_id="er:mechanic:tht-deflect",
            status="pending_verification",
            name_zh="弹刀／完美防御",
            verification_gap="工作区缺少《教程与说明.pdf》原件及 TAE 动作帧解析器",
            evidence_level="pending",
            source_refs=[],
        ),
        _build_minimal_mechanic_decl(
            mechanic_id="er:mechanic:tht-randomizer-excluded",
            status="excluded",
            mode="randomizer",
            name_zh="随机模式专属规则",
            exclusion_reason="仅适用于随机模式，标准模式不收录",
            evidence_level="pending",
            source_refs=[],
        ),
    ]
    jsonl_path.write_text("\n".join(json.dumps(x, ensure_ascii=False) for x in items), encoding="utf-8")
    loaded = load_mechanic_declarations(jsonl_path)
    summary = summarize_mechanic_declarations(loaded)
    assert summary["candidate_total"] == 3
    assert summary["published_count"] == 1
    assert summary["pending_verification_count"] == 1
    assert summary["excluded_count"] == 1
    assert summary["published_evidence_completeness"] == 1.0


def test_tht_20_tier_scaling_thresholds_boundaries_and_weapon_effect_sanitization(tmp_path: Path) -> None:
    assert strip_fmg_rich_text('能极大幅强化<font color="#6375E8">黑夜</font>的魔法') == "能极大幅强化黑夜的魔法"

    # Build full 20-row MenuValueTableParam 100..119 matching real THT standard boundaries
    expected_tiers = [
        (100, 256, "11500", "Ｕ", "U"),
        (101, 216, "11510", "Ｓ+", "S+"),
        (102, 196, "11511", "Ｓ", "S"),
        (103, 176, "11512", "Ｓ-", "S-"),
        (104, 156, "11520", "Ａ+", "A+"),
        (105, 141, "11521", "Ａ", "A"),
        (106, 126, "11522", "Ａ-", "A-"),
        (107, 111, "11530", "Ｂ+", "B+"),
        (108, 101, "11531", "Ｂ", "B"),
        (109, 91, "11532", "Ｂ-", "B-"),
        (110, 81, "11540", "Ｃ+", "C+"),
        (111, 71, "11541", "Ｃ", "C"),
        (112, 61, "11542", "Ｃ-", "C-"),
        (113, 51, "11550", "Ｄ+", "D+"),
        (114, 41, "11551", "Ｄ", "D"),
        (115, 31, "11552", "Ｄ-", "D-"),
        (116, 21, "11560", "Ｅ+", "E+"),
        (117, 11, "11561", "Ｅ", "E"),
        (118, 1, "11562", "Ｅ-", "E-"),
        (119, 0, "11320", "-", "-"),
    ]
    reg_dir = tmp_path / "regulation-bin"
    zh_dir = tmp_path / "msg/zhocn/menu_dlc02-msgbnd-dcx"
    _write_param(
        reg_dir / "MenuValueTableParam.param.xml",
        [("value", "s32", 0), ("textId", "s32", -1), ("compareType", "s8", 4)],
        [(rid, {"value": val, "textId": int(tid), "compareType": 4}) for rid, val, tid, _, _ in expected_tiers],
    )
    _write_fmg(
        zh_dir / "GR_MenuText.fmg.xml",
        [(int(tid), label) for _, _, tid, label, _ in expected_tiers],
    )
    _write_fmg(
        tmp_path / "msg/zhocn/item_dlc02-msgbnd-dcx/WeaponEffect.fmg.xml",
        [(1110, '能极大幅强化<font color="#6375E8">黑夜</font>的魔法'), (2027, "能同时发射多支弩箭")],
    )

    effects = read_tht_weapon_effects(tmp_path / "msg/zhocn")
    assert effects == {"1110": "能极大幅强化黑夜的魔法", "2027": "能同时发射多支弩箭"}

    tiers = read_tht_scaling_thresholds(reg_dir, tmp_path / "msg/zhocn")
    assert len(tiers) == 20
    # Verify exact boundary & boundary-1 across all 20 tiers
    for idx, (rid, min_val, _, _, ascii_grade) in enumerate(expected_tiers):
        assert tiers[idx]["row_id"] == rid
        assert tiers[idx]["min_value"] == min_val
        assert tiers[idx]["grade_ascii"] == ascii_grade
        assert classify_tht_scaling_grade(min_val, tiers) == ascii_grade
        if idx + 1 < len(expected_tiers) and min_val > 0:
            next_grade = expected_tiers[idx + 1][4]
            assert classify_tht_scaling_grade(min_val - 1, tiers) == next_grade
    assert classify_tht_scaling_grade(300, tiers) == "U"
    assert classify_tht_scaling_grade(0, tiers) == "-"


def test_tht_adapter_populates_skill_and_class_name_en(tmp_path: Path) -> None:
    decoded = tmp_path / "mod"
    reg = decoded / "regulation-bin"
    zh = decoded / "msg/zhocn"
    en_dir = tmp_path / "en"
    reg.mkdir(parents=True, exist_ok=True)
    (decoded / "regulation.bin").write_bytes(b"FAKE_THT")
    _write_xml(reg / "_witchy-bnd4.xml", "<bnd4><version>11711000</version></bnd4>")
    for empty_tbl, cols in (
        ("EquipParamWeapon", [("weight", "f32", 1.0)]),
        ("EquipParamProtector", [("weight", "f32", 1.0)]),
        ("EquipParamAccessory", [("weight", "f32", 1.0)]),
        ("EquipParamGoods", [("goodsType", "u8", 0)]),
        ("EquipParamGem", [("swordArtsParamId", "s32", 0)]),
        ("Magic", [("mp", "s16", 0)]),
        ("ReinforceParamWeapon", [("physicsAtkRate", "f32", 1.0)]),
        ("EquipParamCustomWeapon", [("baseWepId", "s32", 0)]),
        ("SpEffectParam", [("spCategory", "u16", 0)]),
        ("ShopLineupParam", [("equipId", "s32", 0)]),
        ("ShopLineupParam_Recipe", [("equipId", "s32", 0)]),
        ("EquipMtrlSetParam", [("materialId01", "s32", -1)]),
        ("ItemLotParam_map", [("lotItemId01", "s32", 0)]),
        ("ItemLotParam_enemy", [("lotItemId01", "s32", 0)]),
        ("NpcParam", [("nameId", "s32", -1)]),
        ("BonfireWarpParam", [("textId1", "s32", -1)]),
        ("WorldMapPointParam", [("textId1", "s32", -1)]),
        ("BuddyParam", [("npcParamId", "s32", -1)]),
        ("GestureParam", [("itemId", "s32", -1)]),
    ):
        _write_param(reg / f"{empty_tbl}.param.xml", cols, [])
    _write_param(
        reg / "SwordArtsParam.param.xml",
        [("textId", "s32", 0), ("useMagicPoint_L1", "s8", 0), ("useMagicPoint_L2", "s8", 5), ("useMagicPoint_R1", "s8", 0), ("useMagicPoint_R2", "s8", 0)],
        [(115, {"textId": 115})],
    )
    _write_param(
        reg / "CharaInitParam.param.xml",
        [
            ("soulLv", "s16", 9), ("baseVit", "u8", 15), ("baseWil", "u8", 10), ("baseEnd", "u8", 11),
            ("baseStr", "u8", 14), ("baseDex", "u8", 13), ("baseMag", "u8", 9), ("baseFai", "u8", 9), ("baseLuc", "u8", 7),
        ],
        [(3000, {})],
    )
    _write_fmg(zh / "item-msgbnd-dcx/ArtsName.fmg.xml", [(115, "箭步（上砍）")])
    _write_fmg(zh / "menu-msgbnd-dcx/GR_MenuText.fmg.xml", [(288100, "流浪骑士")])
    _write_fmg(en_dir / "item-msgbnd-dcx/ArtsName.fmg.xml", [(115, "Stamp (Upward Cut)")])
    _write_fmg(en_dir / "menu-msgbnd-dcx/GR_MenuText.fmg.xml", [(288100, "Vagabond")])

    store_path = tmp_path / "store.sqlite3"
    with create_store(store_path) as db:
        writer = Writer(
            db,
            ReleaseSpec(
                identity=Release(game="eldenring", dataset=DATASET_ID, release="test-en"),
                baseline=None,
                scope="snapshot",
                languages=("zh-CN", "en"),
                label_en="THT Test",
            ),
        )
        import_regulation_standard(
            writer,
            reg_bin=decoded / "regulation.bin",
            reg_dir=reg,
            zh_dir=zh,
            en_dir=en_dir,
            text_relative_root=decoded,
            dataset_id=DATASET_ID,
            release_version="test-en",
        )
        writer.bind("0" * 64, "1" * 64)
        rows = dict(
            db.execute(
                "SELECT entity, value FROM names WHERE role='display' AND language='en'"
            ).fetchall()
        )
        assert rows.get("er:skill:115") == "Stamp (Upward Cut)"
        assert rows.get("er:class:3000") == "Vagabond"


def test_tht_diff_audit_isolation_global_impacts_and_multi_hop_chains(tmp_path: Path) -> None:
    """Verify Batch E precision diff rules:
    1. Staff of Loss (33280000): SpEffect#1921.iconId -> audit_only_diffs, shared bvid 3300 -> global_impacts, NOT modified!
    2. Pulley/Multi Crossbow (43510000): spEffectMsgId0 -> 2027 ('能同时发射多支弩箭') -> modified!
    3. Rellana's Cameo (8220): refId=20382200 unchanged, sibling 20382201 + chained 20382203 (1.45->1.1) -> modified!
    4. Mimic Tear (207000): BuddyParam -> NpcParam.GameClearSpEffectID -> modified; NpcParam.thinkId & NpcThinkParam -> audit_only!
    5. Albinauric/Platinum Shot (skill 407): SwordArtsParam.useMagicPoint_R1/R2 8->10 -> modified!
    6. Unarmed (EquipParamWeapon#110000): captured in system_row_audits!
    7. Cycle safety: SpEffect A -> B -> A terminates cleanly within max_depth=3.
    """
    van_reg = tmp_path / "van/regulation-bin"
    van_zh = tmp_path / "van/msg/zhocn"
    van_en = tmp_path / "van/msg/engus"
    mod_root = tmp_path / "mod"
    mod_reg = mod_root / "regulation-bin"
    mod_zh = mod_root / "msg/zhocn"

    def _populate_side(reg: Path, zh: Path, *, is_mod: bool) -> None:
        reg.mkdir(parents=True, exist_ok=True)
        (reg.parent / "regulation.bin").write_bytes(b"MOD" if is_mod else b"VAN")
        _write_xml(reg / "_witchy-bnd4.xml", "<bnd4><version>11711000</version></bnd4>")
        _write_param(
            reg / "EquipParamWeapon.param.xml",
            [
                ("weight", "f32", 2.5), ("wepType", "u8", 57), ("behaviorVariationId", "s32", 3300),
                ("residentSpEffectId", "s32", -1), ("spEffectMsgId0", "s32", -1),
                ("swordArtsParamId", "s32", 0), ("reinforceTypeId", "s32", 0),
                ("attackElementCorrectId", "s32", 10000), ("attackBasePhysics", "u16", 20),
                ("correctStrength", "f32", 50.0), ("correctAgility", "f32", 50.0),
                ("isDualBlade", "u8", 0), ("isEnhance", "u8", 0),
                ("gemMountType", "u8", 0), ("iconId", "u16", 100),
            ],
            [
                # Staff of Loss & another staff sharing bvid=3300 (same spEffectMsgId0=1110 with recolored hint text)
                (33280000, {"wepType": 57, "behaviorVariationId": 3300, "residentSpEffectId": 1921, "spEffectMsgId0": 1110}),
                (33290000, {"wepType": 57, "behaviorVariationId": 3300}),
                # Multi-shot Crossbow
                (43510000, {"wepType": 55, "behaviorVariationId": 4300, "spEffectMsgId0": 2027 if is_mod else -1}),
                # System unarmed row #110000 (unnamed)
                (110000, {
                    "wepType": 33, "behaviorVariationId": 2100,
                    "attackBasePhysics": 50 if is_mod else 20,
                    "correctStrength": 400.0 if is_mod else 50.0,
                    "isDualBlade": 1 if is_mod else 0,
                    "spEffectMsgId0": 2022 if is_mod else -1,
                }),
            ],
        )
        _write_param(reg / "EquipParamProtector.param.xml", [("weight", "f32", 1.0), ("iconIdM", "u16", 1)], [])
        _write_param(
            reg / "EquipParamAccessory.param.xml",
            [("weight", "f32", 1.0), ("refId", "s32", -1), ("iconId", "u16", 1)],
            [
                (8220, {"refId": 20382200}),
                (9001, {"refId": 50000}),  # cyclic SpEffect test
            ],
        )
        _write_param(
            reg / "EquipParamGoods.param.xml",
            [("goodsType", "u8", 0), ("refId_default", "s32", -1), ("isConsume", "u8", 0), ("iconId", "u16", 1)],
            [(207000, {"goodsType": 7, "refId_default": 207000})],
        )
        _write_param(reg / "EquipParamGem.param.xml", [("swordArtsParamId", "s32", 0), ("iconId", "u16", 1)], [])
        _write_param(reg / "Magic.param.xml", [("mp", "s16", 10), ("ezStateBehaviorType", "u8", 0)], [])
        _write_param(
            reg / "SwordArtsParam.param.xml",
            [("textId", "s32", 0), ("useMagicPoint_R1", "s8", 8), ("useMagicPoint_R2", "s8", 8)],
            [(407, {"textId": 407, "useMagicPoint_R1": 10 if is_mod else 8, "useMagicPoint_R2": 10 if is_mod else 8})],
        )
        _write_param(reg / "ReinforceParamWeapon.param.xml", [("physicsAtkRate", "f32", 1.0)], [(0, {})])
        _write_param(reg / "EquipParamCustomWeapon.param.xml", [("baseWepId", "s32", 0)], [])
        _write_param(reg / "AttackElementCorrectParam.param.xml", [("isStrengthCorrect_byPhysics", "u8", 1)], [(10000, {})])
        _write_param(
            reg / "SpEffectParam.param.xml",
            [
                ("iconId", "s32", -1),
                ("physicsAttackPowerRate", "f32", 1.0),
                ("cycleOccurrenceSpEffectId", "s32", -1),
                ("replaceSpEffectId", "s32", -1),
                ("spCategory", "u16", 0),
            ],
            [
                # Staff of Loss: ONLY iconId changed!
                (1921, {"iconId": 20207 if is_mod else -1}),
                # Rellana's Cameo family: 20382200 unchanged; 20382201 chains -> 20382203 (1.45 -> 1.1)
                (20382200, {}),
                (20382201, {
                    "cycleOccurrenceSpEffectId": 20382203 if is_mod else -1,
                    "replaceSpEffectId": -1 if is_mod else 20382202,
                    "spCategory": 0 if is_mod else 10,
                }),
                (20382203, {"physicsAttackPowerRate": 1.1 if is_mod else 1.45}),
                # Cyclic SpEffect chain 50000 <-> 50001 (must not infinite-loop!)
                (50000, {"cycleOccurrenceSpEffectId": 50001}),
                (50001, {"cycleOccurrenceSpEffectId": 50000}),
            ],
        )
        _write_param(
            reg / "BehaviorParam_PC.param.xml",
            [("variationId", "s32", 0), ("refType", "u8", 0), ("refId", "s32", -1)],
            [
                (103300000, {"variationId": 3300, "refType": 0, "refId": 100}),
                *([(103300370, {"variationId": 3300, "refType": 0, "refId": 101})] if is_mod else []),
            ],
        )
        _write_param(reg / "CharaInitParam.param.xml", [("soulLv", "s16", 1)], [])
        _write_param(reg / "ShopLineupParam.param.xml", [("equipId", "s32", 0), ("equipType", "u8", 0)], [])
        _write_param(reg / "ShopLineupParam_Recipe.param.xml", [("equipId", "s32", 0), ("equipType", "u8", 0)], [])
        _write_param(reg / "EquipMtrlSetParam.param.xml", [("materialId01", "s32", -1)], [])
        _write_param(reg / "ItemLotParam_map.param.xml", [("lotItemId01", "s32", 0), ("lotItemCategory01", "s32", 0)], [])
        _write_param(reg / "ItemLotParam_enemy.param.xml", [("lotItemId01", "s32", 0), ("lotItemCategory01", "s32", 0)], [])
        _write_param(
            reg / "BuddyParam.param.xml",
            [("npcParamId", "s32", -1), ("npcThinkParamId", "s32", -1)],
            [(20700000, {"npcParamId": 133201000, "npcThinkParamId": 133201000})],
        )
        _write_param(
            reg / "NpcParam.param.xml",
            [("nameId", "s32", -1), ("thinkId", "s32", 1), ("GameClearSpEffectID", "s32", -1), ("itemLotId_enemy", "s32", -1), ("itemLotId_map", "s32", -1)],
            [(133201000, {"thinkId": 2 if is_mod else 1, "GameClearSpEffectID": 7777 if is_mod else -1})],
        )
        _write_param(
            reg / "NpcThinkParam.param.xml",
            [("logicId", "s32", 1)],
            [(133201000, {"logicId": 99 if is_mod else 1})],
        )
        _write_param(reg / "BonfireWarpParam.param.xml", [("textId1", "s32", -1)], [])
        _write_param(reg / "WorldMapPointParam.param.xml", [("textId1", "s32", -1)], [])
        _write_param(reg / "GestureParam.param.xml", [("itemId", "s32", -1)], [])
        _write_param(
            reg / "MenuValueTableParam.param.xml",
            [("value", "s32", 0), ("textId", "s32", -1)],
            [(100, {"value": 256 if is_mod else 175, "textId": 11500 if is_mod else 11321})],
        )

        _write_fmg(zh / "item-msgbnd-dcx/WeaponName.fmg.xml", [(33280000, "丧失杖"), (33290000, "辉石杖"), (43510000, "多击发弩")])
        _write_fmg(zh / "item-msgbnd-dcx/WeaponCaption.fmg.xml", [(33280000, "法杖"), (33290000, "法杖"), (43510000, "弩")])
        _write_fmg(zh / "item-msgbnd-dcx/AccessoryName.fmg.xml", [(8220, "蕾菈娜的浮雕坠饰"), (9001, "环形测试护符")])
        _write_fmg(zh / "item-msgbnd-dcx/GoodsName.fmg.xml", [(207000, "仿身泪滴的骨灰")])
        _write_fmg(zh / "item-msgbnd-dcx/ArtsName.fmg.xml", [(407, "白金射击")] if is_mod else [(407, "%null%")])
        _write_fmg(
            zh / "item_dlc02-msgbnd-dcx/WeaponEffect.fmg.xml",
            (
                [(1110, '能极大幅强化<font color="#6375E8">黑夜</font>的魔法'), (2022, "能附上属性与异常"), (2027, "能同时发射多支弩箭")]
                if is_mod
                else [(1110, "能强化隐形的魔法")]
            ),
        )
        _write_fmg(zh / "menu_dlc02-msgbnd-dcx/GR_MenuText.fmg.xml", [(11500, "Ｕ"), (11321, "Ｓ")])

    _populate_side(van_reg, van_zh, is_mod=False)
    _populate_side(mod_reg, mod_zh, is_mod=True)
    _write_fmg(van_en / "item-msgbnd-dcx/WeaponName.fmg.xml", [(33280000, "Staff of Loss")])

    store_path = tmp_path / "diff.sqlite3"
    base_rel = Release(game="eldenring", dataset="eldenring", release="1.17.1")
    mod_rel = Release(game="eldenring", dataset=DATASET_ID, release="tht-test")
    with create_store(store_path) as db:
        bw = Writer(db, ReleaseSpec(identity=base_rel, baseline=None, scope="snapshot", languages=("zh-CN", "en"), label_en="Base"))
        for eid, etype, zh_name, en_name in (
            ("er:weapon:33280000", "weapon", "丧失杖", "Staff of Loss"),
            ("er:weapon:33290000", "weapon", "辉石杖", "Glintstone Staff"),
            ("er:weapon:43510000", "weapon", "多击发弩", "Repeating Crossbow"),
            ("er:accessory:8220", "talisman", "蕾菈娜的浮雕坠饰", "Rellana's Cameo"),
            ("er:accessory:9001", "talisman", "环形测试护符", "Cycle Test Talisman"),
            ("er:goods:207000", "spirit_ash", "仿身泪滴的骨灰", "Mimic Tear Ashes"),
        ):
            bw.entity({
                "entity_id": eid, "entity_type": etype, "subcategory": etype,
                "game_id": eid, "identity_id": None, "form_id": None, "identity_primary": 1, "is_dlc": 0,
                "description": None, "verification_status": "verified",
                "name_zh": zh_name, "name_en": en_name, "name_zh_normalized": zh_name, "name_en_normalized": en_name.lower(),
                "source_refs_json": '[{"source_id":"van:test","revision":"1"}]',
            })
        mw = Writer(db, ReleaseSpec(identity=mod_rel, baseline=base_rel, scope="overlay", languages=("zh-CN",), label_en="THT"))
        import_tht_standard(mw, mod_root)
        review = compare_tht_against_vanilla(
            base_writer=bw,
            mod_writer=mw,
            vanilla_param_dir=van_reg,
            vanilla_zh_dir=van_zh,
            vanilla_en_dir=van_en,
            mod_decoded_root=mod_root,
        )
        bw.bind("0" * 64, "1" * 64)
        mw.bind("2" * 64, "3" * 64)

    entities = review["entities"]
    # 1. Staff of Loss: NOT modified (must NOT enter 'changed'), iconId isolated in audit_only_diffs, bvid 3300 in global_impacts!
    loss = entities["er:weapon:33280000"]
    assert loss["diff_status"] != "modified"
    assert loss["diff_status"] != "added"
    assert loss["diff_items"] == []
    assert any("SpEffectParam#1921" in a["field"] for a in loss["audit_only_diffs"])
    assert any("WeaponEffect#1110" in a["field"] for a in loss["audit_only_diffs"])
    assert "global:weapon_behavior:3300" in loss["global_impacts"]

    # 2. Multi-shot Crossbow: spEffectMsgId0 + WeaponEffect text caught!
    xbow = entities["er:weapon:43510000"]
    assert xbow["diff_status"] == "modified"
    assert any(d["field"] == "EquipParamWeapon.spEffectMsgId0" and d["mod_value"] == "能同时发射多支弩箭" for d in xbow["diff_items"])

    # 3. Rellana's Cameo: sibling + chained SpEffect 20382201 & 20382203 caught!
    cameo = entities["er:accessory:8220"]
    assert cameo["diff_status"] == "modified"
    cameo_fields = {d["field"] for d in cameo["diff_items"]}
    assert "SpEffectParam#20382201" in cameo_fields
    assert "SpEffectParam#20382203" in cameo_fields

    # 4. Mimic Tear: NpcParam.GameClearSpEffectID -> diff_items; NpcParam.thinkId & NpcThinkParam -> audit_only_diffs
    mimic = entities["er:goods:207000"]
    assert mimic["diff_status"] == "modified"
    assert any(d["field"] == "NpcParam#133201000" and "GameClearSpEffectID" in str(d["mod_value"]) for d in mimic["diff_items"])
    assert any(a["field"] == "NpcParam#133201000" and "thinkId" in str(a["mod_value"]) for a in mimic["audit_only_diffs"])
    assert any(a["field"] == "NpcThinkParam#133201000" for a in mimic["audit_only_diffs"])

    # 5. Platinum Shot (skill 407): SwordArtsParam.useMagicPoint_R1/R2 8->10 caught!
    shot = entities["er:skill:407"]
    assert shot["diff_status"] == "modified"
    shot_fields = {d["field"] for d in shot["diff_items"]}
    assert "SwordArtsParam.useMagicPoint_R1" in shot_fields
    assert "SwordArtsParam.useMagicPoint_R2" in shot_fields

    # 6. Cyclic SpEffect 50000 <-> 50001 completes cleanly with unchanged
    assert entities["er:accessory:9001"]["diff_status"] == "unchanged"

    # 7. Global impacts & system row audits (Unarmed #110000) present
    impact_ids = {g["impact_id"] for g in review["global_impacts"]}
    assert "global:scaling_grade_table" in impact_ids
    assert "global:weapon_behavior:3300" in impact_ids
    unarmed = next(a for a in review["system_row_audits"] if a["system_id"] == "EquipParamWeapon#110000")
    assert unarmed["status"] == "modified"
    assert unarmed["gameplay_diff_count"] >= 4


def test_tht_projection_ingests_published_mechanics_and_validates_tutorial_claims(tmp_path: Path) -> None:
    # 1. TutorialClaim strict validation & summary
    claims_path = tmp_path / "claims.jsonl"
    claims_path.write_text(
        "\n".join(
            json.dumps(x, ensure_ascii=False)
            for x in (
                {
                    "schema_version": 1,
                    "claim_id": "tht:claim:deflect",
                    "dataset": DATASET_ID,
                    "release": "v1.17.1",
                    "mode": "standard",
                    "subject": "er:mechanic:tht-deflect-guard",
                    "predicate": "combat_rule",
                    "value": "防御前5帧完美弹，后7帧普通弹",
                    "locale": "zh-CN",
                    "source_digest": "sha256:" + "a" * 64,
                    "page_or_table": "表2（正文第23页）",
                    "review_status": "approved",
                },
                {
                    "schema_version": 1,
                    "claim_id": "tht:claim:planned",
                    "dataset": DATASET_ID,
                    "release": "v1.17.1",
                    "mode": "standard",
                    "subject": "梅琳娜支线",
                    "predicate": "planned_feature",
                    "value": "更新计划",
                    "locale": "zh-CN",
                    "source_digest": "sha256:" + "a" * 64,
                    "page_or_table": "表17（正文第42页）",
                    "review_status": "excluded",
                },
            )
        )
        + "\n",
        encoding="utf-8",
    )
    loaded_claims = load_tutorial_claims(claims_path)
    claim_summary = summarize_tutorial_claims(loaded_claims)
    assert claim_summary["total_claims"] == 2
    assert claim_summary["approved_evidence_completeness"] == 1.0
    with pytest.raises(ValidationError):
        TutorialClaim.model_validate({"claim_id": "bad"})

    # 2. End-to-end project_tht_from_standard with mechanics_declarations_path:
    #    - published standard THT mechanics enter entities, chunks (FTS), entry_enrichments, and catalog
    #    - vanilla mechanics and excluded/randomizer mechanics NEVER leak into THT!
    decl_path = tmp_path / "declarations.jsonl"
    decl_path.write_text(
        "\n".join(
            json.dumps(x, ensure_ascii=False)
            for x in (
                _build_minimal_mechanic_decl(
                    mechanic_id="er:mechanic:tht-grace-merchant",
                    release="tht-mech-test",
                    dataset_id=DATASET_ID,
                    mode="standard",
                    status="published",
                ),
                _build_minimal_mechanic_decl(
                    mechanic_id="er:mechanic:vanilla-only",
                    dataset_id="eldenring",
                    mode="standard",
                    status="published",
                    name_zh="原版专属机制",
                ),
                _build_minimal_mechanic_decl(
                    mechanic_id="er:mechanic:tht-randomizer",
                    dataset_id=DATASET_ID,
                    mode="randomizer",
                    status="excluded",
                    name_zh="随机模式规则",
                    exclusion_reason="非标准模式",
                    evidence_level="pending",
                    source_refs=[],
                ),
            )
        )
        + "\n",
        encoding="utf-8",
    )

    decoded = tmp_path / "mod"
    reg = decoded / "regulation-bin"
    zh = decoded / "msg/zhocn"
    reg.mkdir(parents=True, exist_ok=True)
    zh.mkdir(parents=True, exist_ok=True)
    (decoded / "regulation.bin").write_bytes(b"FAKE_PROJ")
    _write_xml(reg / "_witchy-bnd4.xml", "<bnd4><version>11711000</version></bnd4>")
    for empty_tbl, cols in (
        ("EquipParamWeapon", [("weight", "f32", 1.0)]),
        ("EquipParamProtector", [("weight", "f32", 1.0)]),
        ("EquipParamAccessory", [("weight", "f32", 1.0)]),
        ("EquipParamGoods", [("goodsType", "u8", 0)]),
        ("EquipParamGem", [("swordArtsParamId", "s32", 0)]),
        ("Magic", [("mp", "s16", 0)]),
        ("SwordArtsParam", [("textId", "s32", 0)]),
        ("ReinforceParamWeapon", [("physicsAtkRate", "f32", 1.0)]),
        ("EquipParamCustomWeapon", [("baseWepId", "s32", 0)]),
        ("SpEffectParam", [("spCategory", "u16", 0)]),
        ("CharaInitParam", [("soulLv", "s16", 1)]),
        ("ShopLineupParam", [("equipId", "s32", 0)]),
        ("ShopLineupParam_Recipe", [("equipId", "s32", 0)]),
        ("EquipMtrlSetParam", [("materialId01", "s32", -1)]),
        ("ItemLotParam_map", [("lotItemId01", "s32", 0)]),
        ("ItemLotParam_enemy", [("lotItemId01", "s32", 0)]),
        ("NpcParam", [("nameId", "s32", -1)]),
        ("BonfireWarpParam", [("textId1", "s32", -1)]),
        ("WorldMapPointParam", [("textId1", "s32", -1)]),
        ("BuddyParam", [("npcParamId", "s32", -1)]),
        ("GestureParam", [("itemId", "s32", -1)]),
    ):
        _write_param(reg / f"{empty_tbl}.param.xml", cols, [])

    store_path = tmp_path / "std.sqlite3"
    mod_rel = Release(game="eldenring", dataset=DATASET_ID, release="tht-mech-test")
    with create_store(store_path) as db:
        mw = Writer(
            db,
            ReleaseSpec(identity=mod_rel, baseline=None, scope="snapshot", languages=("zh-CN",), label_en="THT"),
        )
        import_tht_standard(mw, decoded)
        mw.bind("a" * 64, "b" * 64)

    review_path = tmp_path / "review.json"
    review_path.write_text(json.dumps({"entities": {}}), encoding="utf-8")
    out_dir = tmp_path / "out"
    proj = project_tht_from_standard(
        standard_store_path=store_path,
        review_manifest_path=review_path,
        output_dir=out_dir,
        release_version="tht-mech-test",
        prepare_serving=True,
        build_vectors=False,
        mechanics_declarations_path=decl_path,
    )
    assert proj["counts"]["mechanics"] == 1

    # Verify Detail repo, Catalog mechanic facet filter, and RAG FTS chunk presence
    with DetailReadOnlyRepository.open_current(out_dir / "detail") as detail_repo:
        ent = detail_repo.get_entity("er:mechanic:tht-grace-merchant")
        assert ent is not None and ent["entity_type"] == "mechanic"
        assert detail_repo.get_entity("er:mechanic:vanilla-only") is None
        assert detail_repo.get_entity("er:mechanic:tht-randomizer") is None
        enrichments = detail_repo.enrichments_for_entity("er:mechanic:tht-grace-merchant")
        assert any(e.get("kind") == "mechanic" for e in enrichments)

        cat = CatalogService(detail_repo)
        res = cat.browse(CatalogQuery(types=["mechanic"], limit=20))
        assert res["total"] == 1
        assert res["items"][0]["id"] == "er:mechanic:tht-grace-merchant"

    rag_manifest = json.loads((out_dir / "rag/current-manifest.json").read_text(encoding="utf-8"))
    with sqlite3.connect(out_dir / "rag" / rag_manifest["database_path"]) as rdb:
        hit = rdb.execute(
            "SELECT c.title, c.text FROM chunks c "
            "JOIN chunk_entities ce ON c.chunk_id = ce.chunk_id "
            "WHERE ce.entity_id = 'er:mechanic:tht-grace-merchant'"
        ).fetchall()
        assert len(hit) == 1
        assert "赐福能买东西吗" in hit[0][1]
        assert "大赐福" in hit[0][1]

    # 3. Also validate real local extracted THT manual declarations if present on disk
    real_decl = Path("data/sources/tht-manual/declarations.jsonl")
    if real_decl.is_file():
        real_out = tmp_path / "real_out"
        # This fixture only contains mechanics, not the manual's equipment and NPC subjects.
        decl_path.write_bytes(real_decl.read_bytes())
        real_proj = project_tht_from_standard(
            standard_store_path=store_path,
            review_manifest_path=review_path,
            output_dir=real_out,
            release_version=THT_RELEASE_VERSION,
            prepare_serving=True,
            build_vectors=False,
            mechanics_declarations_path=decl_path,
        )
        assert real_proj["counts"]["mechanics"] == 13
        with DetailReadOnlyRepository.open_current(real_out / "detail") as drepo:
            cat_real = CatalogService(drepo)
            mech_browse = cat_real.browse(CatalogQuery(types=["mechanic"], limit=50))
            assert mech_browse["total"] == 13
            ids = {item["id"] for item in mech_browse["items"]}
            assert "er:mechanic:tht-deflect-guard" in ids
            assert "er:mechanic:tht-dual-health-bar" in ids
            assert "er:mechanic:tht-weapon-affixes" in ids
            assert "er:mechanic:tht-grace-merchant" in ids
            assert "er:mechanic:tht-randomizer-mode" not in ids
            assert "er:mechanic:tht-planned-cut-quests" not in ids


def test_published_mechanics_are_scoped_to_release_and_mode(tmp_path: Path) -> None:
    source = tmp_path / "mechanics.json"
    source.write_text(json.dumps([_build_minimal_mechanic_decl()]), encoding="utf-8")
    dataset = "the-hollow-throne"
    release = "tht-1.17.1-2026.09.28"
    assert len(load_published_mechanics_for_dataset(source, dataset_id=dataset, release=release)) == 1
    assert not load_published_mechanics_for_dataset(source, dataset_id=dataset, release="older")
    assert not load_published_mechanics_for_dataset(source, dataset_id="eldenring", release=release)
    assert not load_published_mechanics_for_dataset(source, dataset_id=dataset, release=release, mode="random")
