"""Player-visible passive text must not contain unresolved game values."""

import pytest

from elden_rag.application.diff_presentation import project_public_diff_items
from elden_rag.interfaces.seo_pages import _render_dataset_diff_section


def _item(before, after, field="passive_effect"):
    return {"field": field, "vanilla_value": before, "mod_value": after}


@pytest.mark.parametrize("status", ["bleed", "poison", "freeze", "disease", "madness", "sleep", "curse"])
def test_known_dynamic_values_keep_effect_and_explicit_numbers(status):
    token = f"<?{status}ATKpwr?>"
    raw = [
        _item(f"累积量表（{token}）", f"大幅累积量表（{token}）", "EquipParamWeapon.spEffectMsgId0"),
        _item(f"累积量表（{token}）", "大幅累积量表"),
        _item("Buildup 0", f"Buildup 12 ({token})"),
        _item(0, 23, "status.bleed"),
    ]
    projected = project_public_diff_items(raw)
    assert [(x.vanilla_value, x.mod_value) for x in projected] == [
        ("累积量表", "大幅累积量表"), ("Buildup 0", "Buildup 12"), (0, 23),
    ]
    for lang, label in (("zh", "被动特效"), ("en", "Passive Effect")):
        html = _render_dataset_diff_section({"status": "modified", "diff_items": raw}, "convergence", lang)
        assert label in html and "大幅累积量表" in html and "Buildup 0" in html
        assert "ATKpwr" not in html


@pytest.mark.parametrize("bad", [
    "<?bleedATKpwr?>",
    "效果（<?newATKpwr?>）",
    "Effect <?unknown?>",
    "Effect &lt;?unknown?&gt;",
    "Effect <?unfinished",
    "Effect <?bleedATKpwr?> <?unmapped?>",
])
def test_unresolved_values_do_not_invent_additions_or_removals(bad):
    raw = [
        _item("有效说明", bad), _item(bad, "Existing effect"), _item("A", bad, "description"),
        _item(["First"], [bad], "effects"), {**_item("A", "B", "name_en"), "delta": bad},
    ]
    assert not project_public_diff_items(raw)
    assert not _render_dataset_diff_section({"diff_items": raw}, "convergence")
