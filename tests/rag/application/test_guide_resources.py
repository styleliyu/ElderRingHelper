from __future__ import annotations

import pytest

from elden_rag.application.guide_resources import resource_rule
from elden_rag.application.mod_fact_lookup import ModFactLookup
from elden_rag.domain.mod_items import ModItem, ModItemFact, ModItemSource
from elden_rag.retrieval.base import SearchRequest

EID = "er:mechanic:reforged-guide-fp-and-stamina"
DISCOUNT = ModItemFact(
    label_zh="低强化减免", label_en="Low upgrade discounts",
    value_zh="战技与法术的 FP 消耗较低。未强化时减免 8.5%。",
    value_en="Skills and spells cost less FP. The discount is 8.5% at base level.",
)
EXAMPLE = ModItemFact(
    label_zh="武器实例", label_en="Weapon example",
    value_zh="银杖的战技「风暴」标示消耗 365 FP。举例。",
    value_en="Storm's End on Silver Staff has a listed cost of 365 FP. Example.",
)


def _card(*facts: ModItemFact) -> ModItem:
    return ModItem(
        summary_zh="消耗", summary_en="Costs", facts=facts,
        sources=tuple(ModItemSource(url="https://err.fandom.com/wiki/" + name, locator="Policy", revision="r10")
                      for name in ("Character_Changes", "Armament_Upgrading")),
    )


@pytest.mark.parametrize("text", [
    "风暴 365 FP 未强化减免", "银杖的 FP 消耗在未强化时能减少多少？",
    "重铸战技低强化会减免多少专注值？", "低强化法术耗蓝会减少吗？",
    "Storm’s End 365 FP cost reduction at +0", "FP discount for Silver Staff at +0.",
    "How much FP do I save at base level?", "Do unupgraded weapons get a skill FP discount?",
    "Reforged spell FP cost reduction at low upgrade levels", "Ｕｎｕｐｇｒａｄｅｄ ＦＰ ｄｉｓｃｏｕｎｔ",
])
def test_returns_only_the_bound_discount_fact(text):
    result = resource_rule(text, {EID: _card(EXAMPLE, DISCOUNT)})
    assert result == (EID, DISCOUNT)


@pytest.mark.parametrize("text", [
    "Storm's End 366 FP cost reduction at +0", "Storm's End 365 FP cost reduction at +9",
    "Storm's End 365 FP reduction at +0.5", "Storm's End 365 FP cost at +0", "How much FP?",
    "Other weapon FP cost reduction at +0", "weapon upgrade +0 attack damage reduction",
    "Does this apply to my +1 and +0 weapon FP discount?", "base level FP discount 50%",
    "风暴 365 FP", "风暴 +0 伤害减免", "不死风暴 365 FP 未强化减免", "未强化攻击减免",
    "原版未强化 FP 减免", "未强化 FP 没有折扣吗", "武器 +0 重量和 FP 减免", "未强化 FP 减免 8%", "365 FP 未强化减免",
])
def test_does_not_promote_a_similar_name_incompatible_number_or_unrelated_question(text):
    assert resource_rule(text, {EID: _card(EXAMPLE, DISCOUNT)}) is None


def test_rejects_missing_source_ambiguous_labels_and_unpaired_numbers():
    query = "风暴 365 FP 未强化减免"
    mismatch = EXAMPLE.model_copy(update={"value_en": EXAMPLE.value_en.replace("365", "366")})
    wrong = DISCOUNT.model_copy(update={"value_en": DISCOUNT.value_en.replace("8.5", "8.6")})
    card = _card(EXAMPLE, DISCOUNT)
    assert resource_rule(query, {"er:mechanic:another": card}) is None
    for partial in (card.model_copy(update={"sources": card.sources[:1]}),
                    _card(mismatch, DISCOUNT), _card(EXAMPLE, wrong), _card(DISCOUNT),
                    _card(EXAMPLE, EXAMPLE, DISCOUNT), _card(EXAMPLE, DISCOUNT, DISCOUNT)):
        assert resource_rule(query, {EID: partial}) is None


def test_filters_and_manual_search_are_never_replaced_by_the_rule():
    query = "风暴 365 FP 未强化减免"
    lookup = ModFactLookup(dataset="reforged-guide", items={EID: _card(EXAMPLE, DISCOUNT)},
                           names={EID: "重铸的 FP 与精力"}, english={EID: "FP and stamina"},
                           links=[], aliases={})
    result = lookup.resolve(SearchRequest(query=query))
    assert result and (result.kind, result.entity_id, result.fact) == ("resource_rule", EID, DISCOUNT)
    for filters in ({"automatic_conditions": False}, {"entity_types": ("weapon",)}, {"require_all_terms": True}):
        assert lookup.resolve(SearchRequest(query=query, **filters)) is None
