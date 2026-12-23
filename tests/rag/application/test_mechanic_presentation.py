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
