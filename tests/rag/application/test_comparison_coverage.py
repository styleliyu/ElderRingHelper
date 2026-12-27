from __future__ import annotations

import pytest

from elden_rag.application.diff_presentation import project_public_dataset_diff_dict, project_public_dataset_diff_section
from elden_rag.domain.entry_detail import DatasetDiffSection


def _data(status, dimensions, fields):
    return dict(
        dataset_id="convergence", paired_dataset_id="eldenring", paired_entity_id="original",
        status=status, compared_dimensions=dimensions, coverage_note="internal audit",
        diff_items=[
            dict(field=key, label="internal", vanilla_value="有说明" if key == "description" else "before",
                 mod_value="有说明（已改动）" if key == "description" else "after",
                 category="text" if key == "description" else "other") for key in fields
        ],
    )


@pytest.mark.parametrize("status, dimensions, fields, kind", [
    ("modified", ["text", "params"], ["description"], "description"),
    ("modified", ["text", "params"], ["description", "refId"], "description_and_parameters"),
    ("modified", ["mechanic_declaration"], [], "mechanic"),
    ("modified", ["text", "SpEffectParam"], ["SpEffectParam#314"], "parameters"),
    ("modified", ["text", "params"], ["unapproved"], None),
    ("modified", [], [], None),
    ("partial", ["text"], [], "text_checked"),
    ("partial", ["text", "BonfireWarpParam"], [], None),
    ("unchanged", ["text"], [], None),
    ("added", ["text"], [], None),
])
def test_empty_changes_are_explained_without_exposing_internal_diffs(status, dimensions, fields, kind):
    data = _data(status, dimensions, fields)
    section = DatasetDiffSection.model_validate(dict(
        availability="available", context={"game_version": "test", "context": "shared"}, data=data,
        source_refs=[{"source_id": "synthetic"}],
    ))
    projected = project_public_dataset_diff_section(section)
    assert projected.data.coverage_kind == kind
    assert projected == project_public_dataset_diff_section(projected)
    assert not projected.data.diff_items
    assert not projected.data.compared_dimensions
    assert "internal" not in projected.model_dump_json()
    assert "SpEffectParam" not in projected.model_dump_json()
    public = project_public_dataset_diff_dict(data)
    assert public.get("coverage_kind") == kind
    assert public == project_public_dataset_diff_dict(public)
    assert public["coverage_note"] == projected.data.coverage_note


def test_legacy_unknown_coverage_cannot_inject_player_content():
    data = {**_data("modified", [], []), "coverage_kind": "<script>private</script>"}
    projected = project_public_dataset_diff_dict(data)
    assert not projected.get("coverage_kind")
    assert "private" not in str(projected)


def test_real_text_differences_take_precedence_over_an_empty_summary():
    data = _data("modified", ["text"], ["description"])
    data["diff_items"][0].update(vanilla_value="before", mod_value="after")
    projected = project_public_dataset_diff_dict(data)
    assert projected["coverage_kind"] is None
    assert [item["field"] for item in projected["diff_items"]] == ["description"]


def test_ssr_explains_text_checks_without_creating_an_empty_table():
    from elden_rag.interfaces.seo_pages import _render_entry_html

    detail = {
        "entry": {"entity_id": "npc", "name_zh": "示例", "entity_type": "npc"},
        "sections": [{"kind": "dataset_diff", "availability": "partial", "source_refs": [{"source_id": "comparison"}],
                      "data": _data("partial", ["text"], [])}],
    }
    for lang, notice in (("zh", "目前只对照了文本"), ("en", "Only the text has been compared")):
        rendered = _render_entry_html(detail_dict=detail, dataset_id="convergence", base_url="https://site.test", lang=lang)
        assert notice in rendered
        assert "internal audit" not in rendered and "<table" not in rendered
        base = _render_entry_html(detail_dict=detail, dataset_id="eldenring", base_url="https://site.test", lang=lang)
        assert notice not in base
