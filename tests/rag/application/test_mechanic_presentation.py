from elden_rag.application.mechanic_presentation import player_mechanic_text, project_mechanic
from elden_rag.domain.entry_detail import MechanicData, MechanicThresholdRow
from elden_rag.interfaces.seo_pages import _render_mechanic_section


def test_mechanic_projection_keeps_thresholds_without_audit_columns():
    source = MechanicData(
        dataset_id="eldenring", coverage_note="模式范围：standard；证据级别：game_param",
        summary="共分三档（TutorialBody#12）。",
        thresholds=(
            MechanicThresholdRow(label="S", range_display=">= 175",
                                 value_display="MenuValueTableParam#100", note="GR_MenuText#123"),
            MechanicThresholdRow(label="轻", range_display="MenuValueTableParam#50 (value=1)"),
        ),
    )
    result = project_mechanic(source)
    assert source.coverage_note and len(source.thresholds) == 2
    assert result.summary == "共分三档。"
    assert result.coverage_note is None
    assert result.thresholds == (MechanicThresholdRow(label="S", range_display=">= 175"),)
    assert result == project_mechanic(result)
    for lang in ("zh", "en"):
        html = _render_mechanic_section(result.model_dump(mode="json"), "eldenring", lang)
        assert html.count("<th>") == 2 and "175" in html and "Param" not in html


def test_mechanic_projection_preserves_game_conditions_and_discards_source_notes():
    assert player_mechanic_text("深根底层（单人限定）恢复 10%（表2 p24）。") == "深根底层（单人限定）恢复 10%。"
    assert player_mechanic_text("双手共持时，持续 10 秒。") == "双手共持时，持续 10 秒。"
    assert player_mechanic_text("触发条件依赖 EMEVD/TalkESD 脚本。") is None


def test_declared_exceptions_stay_with_their_own_trigger_in_search_detail_and_ssr():
    from elden_rag.ingest.mechanics import (
        MechanicDeclaration, build_mechanic_search_text, declaration_to_entity_and_enrichment,
    )

    decl = MechanicDeclaration(
        mechanic_id="er:mechanic:fixture", dataset_id="eldenring", release="fixture", status="published",
        name_zh="测试规则", summary_zh="合成示例", evidence_level="game_text",
        source_refs=({"source_id": "demo", "locator": "table", "revision": "sample"},),
        rules=(
            {"title": "恢复", "trigger": "离开战斗", "description": "恢复少量精力", "effect": "恢复两点",
             "exceptions": ["中毒时除外", "受到伤害时除外"]},
            {"title": "其他", "description": "旧声明仍可以读取"},
        ),
    )
    _, section = declaration_to_entity_and_enrichment(decl)
    projected = project_mechanic(section.data)
    assert projected.rules[0].exceptions == ("中毒时除外", "受到伤害时除外")
    assert projected.rules[1].exceptions == ()
    assert projected == project_mechanic(projected)
    search_text = build_mechanic_search_text(decl)
    assert search_text.index("离开战斗") < search_text.index("中毒时除外") < search_text.index("旧声明")
    for lang in ("zh", "en"):
        html = _render_mechanic_section(projected.model_dump(mode="json"), "eldenring", lang)
        assert "中毒时除外" in html and "受到伤害时除外" in html
        assert ("例外" if lang == "zh" else "Exceptions") in html


def test_hidden_qualifier_does_not_turn_a_rule_into_an_unconditional_effect():
    from elden_rag.domain.entry_detail import MechanicRuleItem

    for changes in ({"exceptions": ["EMEVD 第五项。"]}, {"trigger": "TalkESD 未知。"}):
        rule = MechanicRuleItem(title="测试", description="造成伤害", effect="数值增加", **changes)
        projected = project_mechanic(MechanicData(dataset_id="eldenring", rules=(rule,)))
        assert projected.rules == ()
