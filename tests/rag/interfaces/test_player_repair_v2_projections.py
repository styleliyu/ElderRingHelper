"""Synthetic regression fixtures for Player Repair Round 2:
- Section 2: Acquisition review-language leak & unactionable empty card removal
- Section 4: Mod dataset_diff overload & public player projection
"""
from __future__ import annotations

import json
from types import SimpleNamespace
from typing import Any

from elden_rag.application.acquisition_presentation import (
    format_condition_texts,
    sanitize_acquisition_dict,
    sanitize_public_text,
)
from elden_rag.application.entry_detail_service import EntryDetailService
from elden_rag.domain.entry_detail import EntryDetailRequest
from elden_rag.interfaces.seo_pages import (
    _render_acquisition_section,
    _render_dataset_diff_section,
    _render_entry_html,
)


def _make_detail_service(
    *,
    entity: dict[str, Any],
    acquisitions: list[dict[str, Any]] | None = None,
    enrichments: list[dict[str, Any]] | None = None,
    skill_enrichments: dict[str, list[dict[str, Any]]] | None = None,
    extra_entities: dict[str, dict[str, Any]] | None = None,
    dataset_id: str = "eldenring",
) -> EntryDetailService:
    entity_map = {entity["entity_id"]: entity, **(extra_entities or {})}
    acq_rows = acquisitions or []
    enr_rows = enrichments or []

    class _StubRepo:
        build_id = "p5-player-repair-v2"
        public_only = False

        def get_entity(self, eid: str) -> dict[str, Any] | None:
            return entity_map.get(eid)

        def get_entities_many(self, eids: Any) -> dict[str, dict[str, Any]]:
            return {eid: entity_map[eid] for eid in eids if eid in entity_map}

        def aliases_for_entity(self, eid: str) -> list[dict[str, Any]]:
            return []

        def facts_for_entity(self, eid: str) -> list[dict[str, Any]]:
            return []

        def stats_for_entity(self, eid: str) -> list[dict[str, Any]]:
            return []

        def acquisitions_for_entity(self, eid: str) -> list[dict[str, Any]]:
            return acq_rows if eid == entity["entity_id"] else []

        def relations_for_entity(self, eid: str) -> list[dict[str, Any]]:
            return []

        def enrichments_for_entity(self, eid: str) -> list[dict[str, Any]]:
            return enr_rows if eid == entity["entity_id"] else (skill_enrichments or {}).get(eid, [])

        def detail_records_for_entity(self, eid: str) -> list[dict[str, Any]]:
            return []

        def drops_for_creature(self, eid: str) -> list[dict[str, Any]]:
            return []

        def creatures_for_drop(self, eid: str) -> list[dict[str, Any]]:
            return []

    repo = _StubRepo()
    svc = SimpleNamespace(
        repository=repo,
        profile=SimpleNamespace(value="local-full"),
        serving_dataset_id=dataset_id,
        api_prefix="" if dataset_id == "eldenring" else f"/datasets/{dataset_id}",
        quest_enabled=False,
        get_entity=lambda eid: SimpleNamespace(
            model_dump=lambda mode="python": {
                "build_id": repo.build_id,
                "status": "found" if eid in entity_map else "unknown_entity",
                "entity": entity_map.get(eid),
                "aliases": [],
                "facts": [],
                "stats": [],
                "acquisitions": acq_rows if eid == entity["entity_id"] else [],
                "evidence": [],
                "relations": [],
                "related_entities": [],
            }
        ),
    )
    return EntryDetailService(svc)


# ---------------------------------------------------------------------------
# Section 2: Acquisition review-language filtering & empty-card elimination
# ---------------------------------------------------------------------------

def test_falx_unverified_award_root_leaks_nothing_and_returns_clean_empty_state() -> None:
    """Vanilla Falx (er:weapon:7510000): item quote stays intact, review phrase stripped, no empty clue card."""
    falx = {
        "entity_id": "er:weapon:7510000",
        "entity_type": "weapon",
        "subcategory": "curved_sword",
        "name_zh": "镰型刀",
        "name_en": "Falx",
        "is_dlc": True,
        "description": "具有镰型长刀身的曲剑。\n双手共持后会变成双刀，为成对武器。\n角人为了复仇而锻造此刀：\n火焰害我们承受伤痛，我要让他受到报应。",
    }
    raw_acq = [
        {
            "acquisition_id": "p10-placement:unknown:116100:116100:1:er:weapon:7510000",
            "acquisition_type": "unknown",
            "region": None,
            "location": None,
            "source_entity_id": None,
            "requirements": None,
            "prerequisites": [
                {
                    "mapping_status": "unmapped",
                    "summary_zh": "已核对发放根与连续奖励行；完整触发条件、通行路线与可重复性尚未核验",
                }
            ],
            "earliest_stage": None,
            "is_repeatable": None,
            "source_refs": [{"source_id": "p10_archipelago_vanilla_tables", "kind": "fact"}],
        }
    ]
    detail = _make_detail_service(entity=falx, acquisitions=raw_acq).get_detail(
        EntryDetailRequest(entity_id="er:weapon:7510000")
    )
    # Description preserves character quote verbatim
    assert "火焰害我们承受伤痛，我要让他受到报应。" in (detail.entry.description or "")

    acq_sec = next(s for s in detail.sections if s.kind == "acquisition")
    dumped = json.dumps(acq_sec.model_dump(mode="json"), ensure_ascii=False)
    for forbidden in ("已核对发放根", "连续奖励行", "发放根", "尚未核验"):
        assert forbidden not in dumped
    assert acq_sec.availability == "no_data"
    assert acq_sec.data is None

    # SSR entry HTML renders one clean unconfirmed notice without empty card/location placeholder
    html_zh = _render_entry_html(
        detail_dict=detail.model_dump(mode="json"),
        dataset_id="eldenring",
        base_url="http://127.0.0.1",
        lang="zh",
    )
    html_en = _render_entry_html(
        detail_dict=detail.model_dump(mode="json"),
        dataset_id="eldenring",
        base_url="http://127.0.0.1",
        lang="en",
    )
    assert html_zh.count("暂未确认获取方式。") == 1
    assert "已核对发放根" not in html_zh
    assert "地点待核实" not in html_zh
    assert "前置条件" not in html_zh
    assert html_en.count("Acquisition method unconfirmed.") == 1
    assert "Location pending verification" not in html_en


def test_acquisition_projection_handles_all_audit_templates_partial_known_and_real_prereqs() -> None:
    """Verify real prereqs survive, partial known keeps valid info & omits unknown fields, audit templates stripped."""
    # 1. All audit boilerplate phrases must be filtered out
    audit_phrases = [
        "同组奖励记录；具体发放、通行路线与完整前置条件尚未核验",
        "已核对发放根与连续奖励行；完整触发条件、通行路线与可重复性尚未核验",
        "此商品存在解锁条件，具体任务条件尚未核验",
        "原版事件直接给予物品或动作；触发条件、发放数量与完整前置条件尚未核验",
        "此配方存在解锁条件，具体解锁物品尚未核验",
        "原版宝物、NPC或事件发放记录；出现条件与完整前置条件尚未核验",
        "需触发首领奖励；具体首领身份、地点与完整前置条件尚未核验",
        "对话赠送记录；各触发分支、完整任务条件与可重复性尚未核验",
        "此配方未记录额外解锁旗标；其他制作条件尚未核验",
        "由可使用的灵药圣杯瓶（道具250）消耗后替换为道具251；回复与其他使用条件尚未完整核验",
    ]
    for phrase in audit_phrases:
        assert sanitize_public_text(phrase) is None, f"audit phrase leaked: {phrase}"
        rec = sanitize_acquisition_dict(
            {
                "acquisition_type": "unknown",
                "region": None,
                "location": None,
                "prerequisites": [{"summary_zh": phrase, "mapping_status": "unmapped"}],
            }
        )
        assert rec is None, f"unactionable record should be dropped for phrase: {phrase}"

    # 2. Real player prerequisite & guidance MUST survive intact
    real_rec = sanitize_acquisition_dict(
        {
            "acquisition_type": "pickup",
            "region": "Leyndell",
            "region_zh": "王城罗德尔",
            "location": "距赐福“王城西边城墙”约 90 米（掉落实例的直线位置参考；出现条件与通行路线尚未核验）",
            "prerequisites": [
                {"summary_zh": "从下行途中伸出的石棺跳到侧面的平台拾取。"},
                {"summary_zh": "需要解锁物品；其他制作条件尚未核验", "mapping_status": "mapped", "entity_id": "er:goods:9300"},
            ],
        }
    )
    assert real_rec is not None
    assert "尚未核验" not in (real_rec["location"] or "")
    assert "距赐福“王城西边城墙”约 90 米" in (real_rec["location"] or "")
    texts = format_condition_texts(real_rec["prerequisites"], is_en=False)
    assert "从下行途中伸出的石棺跳到侧面的平台拾取。" in texts
    assert "需要解锁物品" in texts
    assert all("尚未核验" not in t for t in texts)

    # 3. Partial known (merchant with price, no location, unmapped audit prereq) keeps merchant & price, omits unknown place
    partial_rec = sanitize_acquisition_dict(
        {
            "acquisition_type": "merchant",
            "region": None,
            "location": None,
            "requirements": [{"currency": "runes", "quantity": 3000, "summary_zh": "标价 3000 (runes)"}],
            "prerequisites": [{"summary_zh": "此商品存在解锁条件，具体任务条件尚未核验", "mapping_status": "unmapped"}],
        }
    )
    assert partial_rec is not None
    assert partial_rec["prerequisites"] == ()
    ssr = _render_acquisition_section({"records": [partial_rec]}, lang="zh")
    assert "3000 卢恩" in ssr
    assert "尚未核验" not in ssr
    assert "地点待核实" not in ssr


# ---------------------------------------------------------------------------
# Section 4: Dataset diff player projection (Envoy's Greathorn & Firespark Perfume Bottle)
# ---------------------------------------------------------------------------

def test_tht_envoys_greathorn_diff_projects_clean_player_rows_only() -> None:
    """er:weapon:23030000: 18 raw rows -> Faith scaling 30->36 (+6) + Oracle passive only."""
    greathorn = {
        "entity_id": "er:weapon:23030000",
        "entity_type": "weapon",
        "subcategory": "colossal_weapon",
        "name_zh": "众使者的扇形笛子",
        "name_en": "Envoy's Greathorn",
        "is_dlc": False,
        "description": "巨大黄金笛子。",
    }
    raw_diff = {
        "kind": "dataset_diff",
        "availability": "available",
        "context": {"game_version": "tht-1.17.1-2026.09.28/regulation-11711000", "context": "shared"},
        "source_refs": [{"source_id": "dataset-diff:the-hollow-throne:er:weapon:23030000", "kind": "fact"}],
        "data": {
            "dataset_id": "the-hollow-throne",
            "paired_dataset_id": "eldenring",
            "paired_entity_id": "er:weapon:23030000",
            "paired_name_zh": "众使者的扇形笛子",
            "paired_name_en": "Envoy's Greathorn",
            "status": "modified",
            "compared_dimensions": ["text", "EquipParamWeapon"],
            "diff_items": [
                {"field": "EquipParamWeapon.correctFaith", "label": "信仰补正系数", "vanilla_value": 30, "mod_value": 36, "delta": "+6", "unit": None, "category": "other"},
                {"field": "EquipParamWeapon.residentSpEffectId", "label": "附加效果引用(residentSpEffectId)", "vanilla_value": -1, "mod_value": 5011100, "delta": "变更", "unit": None, "category": "status"},
                {"field": "EquipParamWeapon.residentSpEffectId1", "label": "附加效果引用(residentSpEffectId1)", "vanilla_value": -1, "mod_value": 5011101, "delta": "变更", "unit": None, "category": "status"},
                {"field": "EquipParamWeapon.spEffectMsgId0", "label": "武器被动特效说明(spEffectMsgId0)", "vanilla_value": -1, "mod_value": "神谕: 能提升圣杯瓶的恢复量", "delta": "变更", "unit": None, "category": "text"},
                {"field": "AtkParam_Pc#2311105", "label": "专属武器攻击判定 (AtkParam_Pc#2311105)", "vanilla_value": "原版 (3项不同)", "mod_value": "atkSuperArmorCorrection: 560→600, hitStopTime: 0.08→0.04, spEffectId4: -1→1667", "delta": "3 字段改动", "unit": None, "category": "other"},
                {"field": "Bullet#2695", "label": "专属武器弹体参数 (Bullet#2695)", "vanilla_value": "原版 (2项不同)", "mod_value": "spEffectId3: 0→1665, spEffectId4: 0→1667", "delta": "2 字段改动", "unit": None, "category": "other"},
            ],
            "coverage_note": "已核验 7 项维度，检出 18 处直接/间接或文本差异（规则 tht-diff-v3-repair-2026-12-22）。",
        },
    }
    detail = _make_detail_service(
        entity=greathorn,
        enrichments=[raw_diff],
        dataset_id="the-hollow-throne",
    ).get_detail(EntryDetailRequest(entity_id="er:weapon:23030000"))

    diff_sec = next(s for s in detail.sections if s.kind == "dataset_diff")
    assert diff_sec.data is not None
    assert diff_sec.data.status == "modified"
    items = diff_sec.data.diff_items
    assert len(items) == 2

    faith = next(i for i in items if i.label == "信仰补正系数")
    assert faith.vanilla_value == 0.3
    assert faith.mod_value == 0.36
    assert faith.delta == "+0.06"
    assert faith.unit is None

    passive = next(i for i in items if "被动" in i.label)
    assert passive.vanilla_value is None  # sentinel -1 must not leak
    assert passive.mod_value == "神谕：能提升圣杯瓶的恢复量"
    assert passive.delta == "新增说明"

    dumped = json.dumps(diff_sec.model_dump(mode="json"), ensure_ascii=False)
    for forbidden in ("AtkParam_Pc#", "Bullet#", "residentSpEffectId", "spEffectId", "hitStopTime", "spEffectMsgId0", "检出 18 处", "tht-diff-v3"):
        assert forbidden not in dumped

    # SSR must show "重回巅峰 Mod", NOT "法魂 Mod"
    ssr_zh = _render_dataset_diff_section(diff_sec.data.model_dump(mode="json"), "the-hollow-throne", lang="zh")
    ssr_en = _render_dataset_diff_section(diff_sec.data.model_dump(mode="json"), "the-hollow-throne", lang="en")
    assert "重回巅峰 Mod" in ssr_zh
    assert "法魂 Mod" not in ssr_zh
    assert "The Hollow Throne Mod" in ssr_en
    assert "Convergence Mod" not in ssr_en
    assert "Faith Scaling" in ssr_en
    assert "Passive Effect" in ssr_en


def test_tht_firespark_perfume_bottle_omits_bullet_table_but_keeps_modified_badge() -> None:
    """er:weapon:61500000: 492 Bullet# rows -> keep status=modified, empty diff_items, omit table in SSR."""
    bottle = {
        "entity_id": "er:weapon:61500000",
        "entity_type": "weapon",
        "subcategory": "perfume_bottle",
        "name_zh": "火花调香瓶",
        "name_en": "Firespark Perfume Bottle",
        "is_dlc": True,
        "description": "火花调香瓶。",
    }
    raw_bullets = [
        {
            "field": f"Bullet#{200010000 + i}",
            "label": f"专属武器弹体参数 (Bullet#{200010000 + i})",
            "vanilla_value": "原版 (2项不同)",
            "mod_value": "spEffectId3: 0→1665, spEffectId4: 0→1667",
            "delta": "2 字段改动",
            "unit": None,
            "category": "other",
        }
        for i in range(492)
    ]
    raw_diff = {
        "kind": "dataset_diff",
        "availability": "available",
        "context": {"game_version": "tht-1.17.1-2026.09.28/regulation-11711000", "context": "shared"},
        "source_refs": [{"source_id": "dataset-diff:the-hollow-throne:er:weapon:61500000", "kind": "fact"}],
        "data": {
            "dataset_id": "the-hollow-throne",
            "paired_dataset_id": "eldenring",
            "paired_entity_id": "er:weapon:61500000",
            "paired_name_zh": "火花调香瓶",
            "paired_name_en": "Firespark Perfume Bottle",
            "status": "modified",
            "compared_dimensions": ["Bullet"],
            "diff_items": raw_bullets,
            "coverage_note": "已核验 8 项维度，检出 492 处直接/间接或文本差异（规则 tht-diff-v3-repair-2026-12-22）。",
        },
    }
    detail = _make_detail_service(
        entity=bottle,
        enrichments=[raw_diff],
        dataset_id="the-hollow-throne",
    ).get_detail(EntryDetailRequest(entity_id="er:weapon:61500000"))

    diff_sec = next(s for s in detail.sections if s.kind == "dataset_diff")
    assert diff_sec.data is not None
    assert diff_sec.data.status == "modified"
    assert diff_sec.data.diff_items == ()
    assert "492" not in diff_sec.data.coverage_note
    assert "Bullet#" not in json.dumps(detail.model_dump(mode="json"), ensure_ascii=False)

    html_zh = _render_entry_html(
        detail_dict=detail.model_dump(mode="json"),
        dataset_id="the-hollow-throne",
        base_url="http://127.0.0.1",
        lang="zh",
    )
    assert "Mod 改动" in html_zh
    assert "<table>" not in html_zh
    assert "Bullet#" not in html_zh
    assert "492" not in html_zh


def test_diff_projection_resolves_skill_names_preserves_zero_and_keeps_convergence_compat() -> None:
    """Resolve swordArtsParamId to skill names, keep real 0/negative deltas, filter raw refId & Gem#."""
    weapon = {
        "entity_id": "er:weapon:10090000",
        "entity_type": "weapon",
        "subcategory": "greatsword",
        "name_zh": "大剑",
        "name_en": "Greatsword",
        "is_dlc": False,
        "description": "铁块。",
    }
    extra = {
        "er:skill:103": {"entity_id": "er:skill:103", "entity_type": "skill", "name_zh": "模组同号异名", "name_en": "Stamp (Upward Cut)"},
        "er:skill:1210": {"entity_id": "er:skill:1210", "entity_type": "skill", "name_zh": "狮子斩", "name_en": "Lion's Claw"},
    }
    raw_diff = {
        "kind": "dataset_diff",
        "availability": "available",
        "context": {"game_version": "convergence-3.0.2.0", "context": "shared"},
        "source_refs": [{"source_id": "dataset-diff:convergence:er:weapon:10090000", "kind": "fact"}],
        "data": {
            "dataset_id": "convergence",
            "paired_dataset_id": "eldenring",
            "paired_entity_id": "er:weapon:10090000",
            "paired_name_zh": "大剑",
            "paired_name_en": "Greatsword",
            "status": "modified",
            "compared_dimensions": ["EquipParamWeapon"],
            "diff_items": [
                {"field": "attackBasePhysics", "label": "基础物理攻击", "vanilla_value": 164, "mod_value": 180, "delta": "+16", "unit": None, "category": "attack"},
                {"field": "weight", "label": "重量", "vanilla_value": 23, "mod_value": 0, "delta": "-23", "unit": None, "category": "weight"},
                {"field": "SwordArtsParam.useMagicPoint_R1", "label": "衍生轻击专注消耗", "vanilla_value": -1, "mod_value": 60, "delta": "+61", "unit": None, "category": "cost"},
                {"field": "EquipParamWeapon.swordArtsParamId", "label": "默认战技编号", "vanilla_value": 103, "mod_value": 1210, "delta": "+1107", "unit": None, "category": "other"},
                {"field": "EquipParamWeapon.isEnhance", "label": "可附魔标记", "vanilla_value": 0, "mod_value": 1, "delta": "+1", "unit": None, "category": "other"},
                {"field": "refId", "label": "效果参数编号", "vanilla_value": 310400, "mod_value": 310420, "delta": "+20", "unit": None, "category": "other"},
                {"field": "compatible_ashes", "label": "可装配战灰兼容列表", "vanilla_value": "51 项", "mod_value": "51 项（新增 Gem#21900；移除 Gem#21900）", "delta": "+1 / -1", "unit": None, "category": "other"},
            ],
            "coverage_note": "已对比基础参数。",
        },
    }
    detail = _make_detail_service(
        entity=weapon,
        enrichments=[raw_diff],
        extra_entities=extra,
        skill_enrichments={"er:skill:103": [{
            **raw_diff, "data": {**raw_diff["data"], "paired_entity_id": "er:skill:103",
                                 "paired_name_zh": "箭步（上砍）", "diff_items": []},
        }]},
        dataset_id="convergence",
    ).get_detail(EntryDetailRequest(entity_id="er:weapon:10090000"))

    diff_sec = next(s for s in detail.sections if s.kind == "dataset_diff")
    assert diff_sec.data is not None
    by_field = {item.field: item for item in diff_sec.data.diff_items}
    assert "attackBasePhysics" in by_field
    assert by_field["weight"].mod_value == 0  # real zero preserved!
    assert by_field["weight"].delta == "-23"  # real negative delta preserved!
    assert by_field["useMagicPoint_R1"].vanilla_value is None  # -1 sentinel cleaned!
    assert by_field["useMagicPoint_R1"].mod_value == 60
    assert by_field["useMagicPoint_R1"].delta == "新增"
    assert "default_skill" in by_field
    assert by_field["default_skill"].vanilla_value == "箭步（上砍）"
    assert by_field["default_skill"].mod_value == "狮子斩"
    assert by_field["default_skill"].delta == "变更"
    assert by_field["isEnhance"].vanilla_value == "否"
    assert by_field["isEnhance"].mod_value == "是"
    assert "refId" not in by_field
    assert "compatible_ashes" not in by_field
    html = _render_dataset_diff_section(diff_sec.data.model_dump(mode="json"), "convergence", lang="zh")
    assert "箭步（上砍）" in html and "狮子斩" in html and "模组同号异名" not in html


# ---------------------------------------------------------------------------
# Section 1: Three-dataset mechanics declarations & Catalog filter metadata
# ---------------------------------------------------------------------------

def test_mechanics_declarations_three_datasets_and_evidence_boundaries() -> None:
    """Validate all three local mechanic sources and enforce mod_diff evidence boundaries."""
    from pathlib import Path
    import pytest
    from elden_rag.ingest.mechanics import (
        MechanicDeclaration,
        declaration_to_dataset_diff_section,
        load_mechanic_declarations,
        summarize_mechanic_declarations,
    )

    # 1. Vanilla cannot declare mod_diff_status
    with pytest.raises(ValueError, match="cannot declare mod_diff_status"):
        MechanicDeclaration.model_validate({
            "schema_version": 1,
            "mechanic_id": "er:mechanic:bad-vanilla",
            "dataset_id": "eldenring",
            "release": "1.17.1",
            "mode": "standard",
            "status": "published",
            "name_zh": "测试",
            "summary_zh": "测试",
            "rules": [{"title": "规则", "description": "内容"}],
            "evidence_level": "game_text",
            "mod_diff_status": "added",
            "source_refs": [{"source_id": "test", "locator": "test", "revision": "1.17.1"}],
        })

    # 2. Mod mechanic without explicit mod_diff_status must NOT default to added
    unclassified_mod = MechanicDeclaration.model_validate({
        "schema_version": 1,
        "mechanic_id": "er:mechanic:mod-unknown-diff",
        "dataset_id": "the-hollow-throne",
        "release": "tht-1.17.1",
        "mode": "standard",
        "status": "published",
        "name_zh": "未标注差异机制",
        "summary_zh": "摘要",
        "rules": [{"title": "规则", "description": "内容"}],
        "evidence_level": "game_text",
        "source_refs": [{"source_id": "test", "locator": "test", "revision": "1"}],
    })
    assert declaration_to_dataset_diff_section(unclassified_mod) is None

    # 3. Validate all three real declaration files
    for path_str, ds, min_count in (
        ("data/sources/mechanics/eldenring-1.17.1.jsonl", "eldenring", 8),
        ("data/sources/mechanics/convergence-3.0.2.0.jsonl", "convergence", 12),
        ("data/sources/tht-manual/declarations.jsonl", "the-hollow-throne", 13),
    ):
        p = Path(path_str)
        assert p.is_file(), f"missing {path_str}"
        decls = load_mechanic_declarations(p)
        summary = summarize_mechanic_declarations(decls)
        assert summary["published_evidence_completeness"] == 1.0
        ds_pub = [d for d in decls if d.dataset_id == ds and d.status == "published"]
        assert len(ds_pub) >= min_count
        if ds == "the-hollow-throne":
            from elden_rag.domain.entry_detail import DatasetDiffSection
            assert any("百相化身" in d.name_zh for d in ds_pub)
            # Global mechanics must not be misfiled under DLC-only
            assert all(d.is_dlc is False for d in ds_pub)
            assert all(d.mod_diff_status in {"added", "modified"} for d in ds_pub)
            for d in ds_pub:
                raw_diff = declaration_to_dataset_diff_section(d)
                assert raw_diff is not None
                DatasetDiffSection.model_validate(raw_diff)
        elif ds == "eldenring":
            assert any(d.is_dlc is False for d in ds_pub)
            assert any(d.is_dlc is True for d in ds_pub)
            assert all(d.mod_diff_status is None for d in ds_pub)
        elif ds == "convergence":
            from elden_rag.domain.entry_detail import DatasetDiffSection
            assert all(d.mod_diff_status in {"added", "modified"} for d in ds_pub)
            for d in ds_pub:
                raw_diff = declaration_to_dataset_diff_section(d)
                assert raw_diff is not None
                DatasetDiffSection.model_validate(raw_diff)


def test_catalog_browse_exposes_type_unfiltered_total_and_mod_diff_applicable() -> None:
    """CatalogService distinguishes empty category vs filtered intersection and reports mod_diff applicability."""
    from types import SimpleNamespace
    from elden_rag.application.catalog import CatalogQuery, CatalogService

    entities = [
        {"entity_id": "er:weapon:1", "entity_type": "weapon", "subcategory": "sword", "name_zh": "铁剑", "name_en": "Iron Sword", "is_dlc": False, "identity_primary": True},
        {"entity_id": "er:mechanic:m1", "entity_type": "mechanic", "subcategory": "system", "name_zh": "弹刀", "name_en": "Deflect", "is_dlc": False, "identity_primary": True},
        {"entity_id": "er:place:1", "entity_type": "location", "subcategory": "site", "name_zh": "宁姆格福", "name_en": "Limgrave", "is_dlc": False, "identity_primary": True},
    ]
    repo = SimpleNamespace(
        build_id="test-b1",
        iter_entities=lambda: iter(entities),
        iter_acquisitions=lambda: iter(()),
        enrichments_for_entity=lambda _eid: (),
        iter_catalog_mod_diff=lambda: iter([("er:weapon:1", "modified")]),
    )
    cat = CatalogService(repo, use_prepared=False)
    try:
        # Weapon has mod_diff -> applicable=True
        wep_res = cat.browse(CatalogQuery(types=["weapon"], mod_diff="changed"))
        assert wep_res["total"] == 1
        assert wep_res["type_unfiltered_total"] == 1
        assert wep_res["mod_diff_applicable"] is True

        # Mechanic has 1 entry but no mod_diff -> filtered total=0, type_unfiltered_total=1, mod_diff_applicable=False
        mech_res = cat.browse(CatalogQuery(types=["mechanic"], mod_diff="changed"))
        assert mech_res["total"] == 0
        assert mech_res["type_unfiltered_total"] == 1
        assert mech_res["mod_diff_applicable"] is False

        # Empty category (talisman) -> type_unfiltered_total=0
        tal_res = cat.browse(CatalogQuery(types=["talisman"]))
        assert tal_res["total"] == 0
        assert tal_res["type_unfiltered_total"] == 0
        assert tal_res["mod_diff_applicable"] is False
    finally:
        cat.close()


# ---------------------------------------------------------------------------
# Section 3: Skill image derivation & mapping digest safety regressions
# ---------------------------------------------------------------------------

def test_skill_image_derivation_enforces_strict_provenance_and_blocks_misbindings(tmp_path) -> None:
    """Verify Tier-1 ash, Tier-2 unique weapon (canonicalized), replaced-ash blocking, multi-weapon conflict, and stale digest rejection."""
    from pathlib import Path
    import pytest
    from elden_rag.ingest.image_mapping import build_skill_image_bindings, manifest_sha256
    from elden_rag.storage.entry_images import EntryImageStore

    # Approved image pool for a Mod (contains verified cross-dataset icons + one native mod icon)
    resolved_sources = {
        "er:gem:10100": {"source_dataset": "eldenring", "source_entity_id": "er:gem:10100", "icon_id": 8301, "thumb_url": "/media/entry-images/ei-0000000000000001/thumb/08301.webp"},
        "er:weapon:4020000": {"source_dataset": "eldenring", "source_entity_id": "er:weapon:4020000", "icon_id": 10122, "thumb_url": "/media/entry-images/ei-0000000000000001/thumb/10122.webp"},
        "er:weapon:22500000": {"source_dataset": "eldenring", "source_entity_id": "er:weapon:22500000", "icon_id": 12255, "thumb_url": "/media/entry-images/ei-0000000000000001/thumb/12255.webp"},
        "er:weapon:2180000": {"source_dataset": "eldenring", "source_entity_id": "er:weapon:2180000", "icon_id": 10057, "thumb_url": "/media/entry-images/ei-0000000000000001/thumb/10057.webp"},
        "er:weapon:9990001": {"source_dataset": "convergence", "source_entity_id": "er:weapon:9990001", "icon_id": 45001, "thumb_url": "/media/entry-images/ei-0000000000000002/thumb/45001.webp"},
        "er:weapon:2000000": {"source_dataset": "eldenring", "source_entity_id": "er:weapon:2000000", "icon_id": 10001, "thumb_url": "/media/entry-images/ei-0000000000000001/thumb/10001.webp"},
        "er:weapon:2010000": {"source_dataset": "eldenring", "source_entity_id": "er:weapon:2010000", "icon_id": 10002, "thumb_url": "/media/entry-images/ei-0000000000000001/thumb/10002.webp"},
    }
    valid_ashes = {"er:gem:10100", "er:gem:21900"}  # er:gem:21900 is replaced/new with NO approved image!
    canonical_weapon_map = {
        "er:weapon:4020000": "er:weapon:4020000",
        "er:weapon:4020100": "er:weapon:4020000",  # Heavy infusion variant of same weapon
        "er:weapon:22500000": "er:weapon:22500000",
    }
    relations = [
        # 1. Direct verified Ash of War
        {"weapon_entity_id": "er:weapon:2000000", "skill_entity_id": "er:skill:101", "binding_kind": "ash_compatible", "is_default": 0, "gem_entity_ids_json": '["er:gem:10100"]'},
        # 2. Unique dedicated weapon (with infusion variant canonicalized to same weapon): Destined Death er:skill:1038
        {"weapon_entity_id": "er:weapon:4020000", "skill_entity_id": "er:skill:1038", "binding_kind": "built_in", "is_default": 1, "gem_entity_ids_json": "[]"},
        {"weapon_entity_id": "er:weapon:4020100", "skill_entity_id": "er:skill:1038", "binding_kind": "built_in", "is_default": 1, "gem_entity_ids_json": "[]"},
        # 3. Unique dedicated weapon: Scattershot Throw / Claws of Night er:skill:5510
        {"weapon_entity_id": "er:weapon:22500000", "skill_entity_id": "er:skill:5510", "binding_kind": "built_in", "is_default": 1, "gem_entity_ids_json": "[]"},
        # 4. Replaced direct Ash (er:gem:21900) has no approved image; MUST NOT fall back to Carian Knight's Sword (er:weapon:2180000)!
        {"weapon_entity_id": "er:weapon:2180000", "skill_entity_id": "er:skill:219", "binding_kind": "built_in", "is_default": 1, "gem_entity_ids_json": "[]"},
        {"weapon_entity_id": "er:weapon:2000000", "skill_entity_id": "er:skill:219", "binding_kind": "ash_compatible", "is_default": 0, "gem_entity_ids_json": '["er:gem:21900"]'},
        # 5. Multiple distinct default weapons with different icons -> MUST stay unmapped (ambiguous_multiple_weapons)
        {"weapon_entity_id": "er:weapon:2000000", "skill_entity_id": "er:skill:500", "binding_kind": "built_in", "is_default": 1, "gem_entity_ids_json": "[]"},
        {"weapon_entity_id": "er:weapon:2010000", "skill_entity_id": "er:skill:500", "binding_kind": "built_in", "is_default": 1, "gem_entity_ids_json": "[]"},
        # 6. Mod-native unique weapon skill
        {"weapon_entity_id": "er:weapon:9990001", "skill_entity_id": "er:skill:9991", "binding_kind": "built_in", "is_default": 1, "gem_entity_ids_json": "[]"},
    ]

    bindings, audit = build_skill_image_bindings(
        skill_entity_ids=["er:skill:101", "er:skill:1038", "er:skill:5510", "er:skill:219", "er:skill:500", "er:skill:9991", "er:skill:7777"],
        weapon_skill_relations=relations,
        resolved_sources=resolved_sources,
        canonical_weapon_map=canonical_weapon_map,
        valid_ash_entity_ids=valid_ashes,
        default_source_dataset="convergence",
    )

    assert bindings["er:skill:101"]["verification_basis"] == "skill_direct_ash"
    assert bindings["er:skill:101"]["derived_via_entity_id"] == "er:gem:10100"
    assert bindings["er:skill:1038"]["verification_basis"] == "skill_unique_weapon"
    assert bindings["er:skill:1038"]["icon_id"] == 10122
    assert bindings["er:skill:5510"]["verification_basis"] == "skill_unique_weapon"
    assert bindings["er:skill:5510"]["icon_id"] == 12255
    assert bindings["er:skill:9991"]["source_dataset"] == "convergence"
    assert bindings["er:skill:9991"]["icon_id"] == 45001

    # Negative guards: replaced Ash, ambiguous multi-weapon, and orphan skill stay unmapped
    assert "er:skill:219" not in bindings
    assert audit["unresolved_by_skill"]["er:skill:219"]["reason"] == "direct_ash_unverified_or_missing_image"
    assert "er:skill:500" not in bindings
    assert audit["unresolved_by_skill"]["er:skill:500"]["reason"] == "ambiguous_multiple_weapons"
    assert "er:skill:7777" not in bindings
    assert audit["unresolved_by_skill"]["er:skill:7777"]["reason"] == "no_relation_candidate"

    # Runtime EntryImageStore validation: accepts valid derived records (both cross-dataset & native), rejects tampered digest
    base_dir = tmp_path / "base_img"
    mod_dir = tmp_path / "mod_img"
    for d, ver, ic, eid, bid in (
        (base_dir, "ei-0000000000000001", "10122", "er:weapon:4020000", "rag-base"),
        (mod_dir, "ei-0000000000000002", "45001", "er:weapon:9990001", "rag-mod"),
    ):
        for kind in ("thumb", "detail"):
            (d / ver / kind).mkdir(parents=True)
            (d / ver / kind / f"{ic}.webp").write_bytes(b"RIFFxxxxWEBPVP8 ")
        (d / "manifest.json").write_text(
            json.dumps({
                "schema_version": 1,
                "asset_version": ver,
                "rag_build_id": bid,
                "detail_build_ids": [f"{bid}-d"],
                "entries": {
                    eid: {
                        "thumbnail": {"url": f"/media/entry-images/{ver}/thumb/{ic}.webp", "width": 160, "height": 160},
                        "detail": {"url": f"/media/entry-images/{ver}/detail/{ic}.webp", "width": 512, "height": 512},
                    }
                },
            }),
            encoding="utf-8",
        )

    base_store = EntryImageStore(base_dir, rag_build_id="rag-base")
    mapping_path = tmp_path / "mod-map.json"
    valid_mapping = {
        "schema_version": 1,
        "rules_version": "image-mapping-v2",
        "target_dataset": "convergence",
        "target_release": "convergence-3.0.2.0",
        "target_rag_build_id": "rag-mod",
        "target_detail_build_ids": ["rag-mod-d"],
        "source_dataset": "eldenring",
        "source_asset_version": "ei-0000000000000001",
        "source_manifest_sha256": manifest_sha256(base_dir / "manifest.json"),
        "native_asset_version": "ei-0000000000000002",
        "native_manifest_sha256": manifest_sha256(mod_dir / "manifest.json"),
        "entries": {
            "er:skill:1038": bindings["er:skill:1038"],
            "er:skill:9991": bindings["er:skill:9991"],
        },
    }
    mapping_path.write_text(json.dumps(valid_mapping), encoding="utf-8")
    mod_store = EntryImageStore(
        mod_dir,
        rag_build_id="rag-mod",
        dataset_id="convergence",
        api_prefix="/datasets/convergence",
        mapping_manifest_path=mapping_path,
        source_stores={"eldenring": base_store},
    )
    img_cross = mod_store.get("er:skill:1038", build_id="rag-mod-d")
    assert img_cross is not None and img_cross.thumbnail.url.endswith("/10122.webp")
    img_native = mod_store.get("er:skill:9991", build_id="rag-mod-d")
    assert img_native is not None and img_native.thumbnail.url.startswith("/datasets/convergence/media/entry-images/")

    # Tampered source manifest SHA-256 MUST fail hard
    tampered = dict(valid_mapping, source_manifest_sha256="0" * 64)
    tampered_path = tmp_path / "tampered.json"
    tampered_path.write_text(json.dumps(tampered), encoding="utf-8")
    with pytest.raises(ValueError, match="source_manifest_sha256 mismatch"):
        EntryImageStore(
            mod_dir,
            rag_build_id="rag-mod",
            dataset_id="convergence",
            api_prefix="/datasets/convergence",
            mapping_manifest_path=tampered_path,
            source_stores={"eldenring": base_store},
        )


def test_original_skill_requires_its_own_local_citation() -> None:
    from elden_rag.application.diff_presentation import project_public_dataset_diff_section
    from elden_rag.domain.entry_detail import DatasetDiffSection

    raw = {
        "kind": "dataset_diff", "availability": "available", "context": {},
        "source_refs": [{"source_id": "synthetic", "kind": "fact"}],
        "data": {"dataset_id": "convergence", "paired_dataset_id": "eldenring",
                 "paired_entity_id": "er:weapon:1", "coverage_note": "合成回归", "status": "modified",
                 "diff_items": [
                     {"field": "swordArtsParamId", "label": "战技", "vanilla_value": 501, "mod_value": 160},
                     {"field": "weight", "label": "重量", "vanilla_value": 1, "mod_value": 0},
                 ]},
    }
    section = DatasetDiffSection.model_validate(raw)
    hint = {**raw, "data": {**raw["data"], "paired_entity_id": "er:skill:501", "paired_name_zh": "同名技",
                            "diff_items": []}}

    def mod_lookup(key: str) -> dict[str, str]:
        assert key == "er:skill:160"
        return {"entity_id": key, "entity_type": "skill", "name_zh": "同名技"}

    def items(hints: list[dict[str, Any]]) -> tuple[str, ...]:
        def read(key: str) -> list[dict[str, Any]]:
            assert key == "er:skill:501"
            return hints

        data = project_public_dataset_diff_section(section, entity_lookup=mod_lookup, enrichments=read).data
        assert data and data.diff_items[0].mod_value == 0
        return tuple(x.field for x in data.diff_items)

    distinct = {**hint, "data": {**hint["data"], "paired_name_zh": "甲"}}
    for hints in ([], [hint], [distinct, hint]):
        assert items(hints) == ("weight",)
    for patch in (
        {"availability": "restricted_by_profile"}, {"context": {"game_version": "other"}},
        {"source_refs": []}, {"source_refs": [{"source_id": "synthetic", "kind": "opinion"}]},
        {"source_refs": [{"source_id": "synthetic", "game_version": "old"}]},
        {"source_refs": [{"source_id": "synthetic", "revision": "old"}]},
    ):
        assert items([{**distinct, **patch}]) == ("weight",)
    for mismatch in ({"dataset_id": "the-hollow-throne"}, {"paired_dataset_id": "convergence"},
                     {"paired_entity_id": "er:skill:502"}, {"status": "added"},
                     {"paired_name_zh": None}, {"paired_name_zh": "501"}, {"paired_name_zh": "er:skill:501"},
                     {"paired_name_zh": ""}, {"paired_name_zh": "SwordArtsParam#501"}):
        assert items([{**distinct, "data": {**distinct["data"], **mismatch}}]) == ("weight",)
    assert items([{**distinct, "availability": "partial"}]) == ("weight", "default_skill")
    assert items([distinct]) == ("weight", "default_skill")
    assert items([{**distinct, "data": {**distinct["data"], "status": "partial"}}]) == ("weight", "default_skill")
    for wrong in ({"entity_id": "er:skill:151"}, {"entity_type": "item"}, {"name_zh": "SwordArtsParam#160"}):
        result = project_public_dataset_diff_section(
            section, enrichments=lambda key: [distinct], entity_lookup=lambda key: {**mod_lookup(key), **wrong},
        )
        assert result.data and [row.field for row in result.data.diff_items] == ["weight"]
    for source in ({"paired_entity_id": None}, {"paired_entity_id": "er:skill:501"},
                   {"paired_dataset_id": "other"}, {"status": "added"}):
        bad = DatasetDiffSection.model_validate({**raw, "data": {**raw["data"], **source}})
        result = project_public_dataset_diff_section(bad, enrichments=lambda key: [distinct], entity_lookup=mod_lookup)
        assert result.data and [row.field for row in result.data.diff_items] == ["weight"]


def test_foreign_or_public_article_cannot_use_local_comparison_records() -> None:
    weapon = {"entity_id": "er:weapon:1", "entity_type": "weapon", "subcategory": "greatsword",
              "name_zh": "测试武器", "name_en": None, "is_dlc": False, "description": ""}
    diff = {
        "kind": "dataset_diff", "availability": "available", "context": {},
        "source_refs": [{"source_id": "synthetic", "kind": "fact"}],
        "data": {"dataset_id": "convergence", "paired_dataset_id": "eldenring",
                 "paired_entity_id": weapon["entity_id"], "coverage_note": "合成回归", "status": "modified",
                 "diff_items": [{"field": "weight", "label": "重量", "vanilla_value": 1, "mod_value": 0}]},
    }
    for owner, target, public in (
        ("eldenring", "eldenring", False), ("the-hollow-throne", "eldenring", False),
        ("convergence", "the-hollow-throne", False), ("convergence", "eldenring", True),
    ):
        row = {**diff, "data": {**diff["data"], "paired_dataset_id": target}}
        service = _make_detail_service(entity=weapon, dataset_id=owner, enrichments=[row])
        service.search_service.repository.public_only = public
        result = service.get_detail(EntryDetailRequest(entity_id=weapon["entity_id"]))
        assert not any(row.kind == "dataset_diff" for row in result.sections)
