"""The detail view must contain the whole linked summary as a text node."""
from __future__ import annotations

import pytest

from elden_rag.application.guide_mentions import _visible
from elden_rag.domain.mod_items import ModItem, ModItemFact, ModItemSource


pytestmark = pytest.mark.synthetic_contract
SOURCE = ModItemSource(url="https://guide.example/reading", revision="v1", locator="Prose")


def _card(zh, en, *facts):
    return ModItem(
        summary_zh=zh, summary_en=en, sources=(SOURCE,),
        facts=tuple(ModItemFact(label_zh=label, label_en="Fact", value_zh=cn, value_en=eng)
                    for label, cn, eng in facts),
    )


@pytest.mark.parametrize(("zh", "en", "facts"), [
    ("解锁月光石、远山石的制作配方。", "Unlocks crafting for Moon Stone and Hill Stone.",
     [("新增或调整配方", "月光石、远山石", "Moon Stone, Hill Stone")]),
    ("宿命质变后的补正为力量 B。雷、火属性 · 可累积失血、寒冷。",
     "Fated scaling is Strength B. lightning, fire damage · blood loss, frost buildup.",
     [("宿命补正", "力量 B", "Strength B"), ("宿命属性", "雷 · 火", "Lightning · Fire"),
      ("宿命异常", "失血 · 寒冷", "Blood loss · Frost")]),
    ("宿命质变后的补正为信仰 C。生命恢复。", "Fated scaling is Faith C. Health recovery.",
     [("宿命补正", "信仰 C", "Faith C"), ("宿命效果", "生命恢复 · 耐力恢复", "Health recovery · Stamina recovery")]),
])
def test_only_exact_reforged_table_repetitions_are_suppressed(zh, en, facts):
    card = _card(zh, en, *facts)
    for chinese, text in ((True, zh), (False, en)):
        assert not _visible("reforged-guide", card, text, zh=chinese)
        assert _visible("another-guide", card, text, zh=chinese)
        assert _visible("reforged-guide", card, text + "🌙", zh=chinese)


@pytest.mark.parametrize("text", [
    "按住△再按R2", "按下Y", "Press Triangle", "Hold Y + RT", "LB + RT", "× / A", "Circle／B",
    "Tap L2", "R1轻击", "△／Y", "Y/△",
])
def test_controls_prevent_a_text_only_link_but_only_in_guides_rendering_keycaps(text):
    card = _card(text, text)
    for dataset in ("clever-guide", "graceborne-guide"):
        assert not _visible(dataset, card, text, zh=True)
    assert _visible("onimusha-guide", card, text, zh=True)


@pytest.mark.parametrize("text", [
    "A weapon for B scaling", "Arrow × 2", "Weight 20 LB", "RT ray tracing", "编号 R1",
    "rank: L2", "Reach the Arctic Circle", "3R1", "er:note:L2", "ID-RB", "A Triangle",
])
def test_ordinary_letters_units_and_index_tokens_are_not_controller_inputs(text):
    assert _visible("clever-guide", _card(text, text), text, zh=False)
