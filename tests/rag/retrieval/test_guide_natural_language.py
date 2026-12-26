"""Description matching in bilingual guides must preserve ownership and exact qualifications."""
from types import SimpleNamespace

import pytest

from elden_rag.application.search_projection import (
    description_coverage_scores,
    description_has_subject_support,
    description_matches,
    prepare_guide_query,
)
from elden_rag.retrieval.guide_text import (
    chinese_question, english_clues, preferred_kind, supports_chinese,
)


pytestmark = pytest.mark.synthetic_contract


def _plan(query: str):
    clues = english_clues(query)
    return SimpleNamespace(
        original_query=query, entity_anchor_ids=(), identity_anchor_ids=(),
        diagnostics={"guide_description": True, "guide_english_clues": clues, "description_match_terms": clues},
    )


def _evidence(*passages: str, owner: str = "item"):
    rows = {str(i): dict(evidence_type="chunk", text=text, entity_ids=[owner]) for i, text in enumerate(passages)}
    candidate = SimpleNamespace(entity_id="item", evidence_ids=tuple(rows), diagnostics={})
    return candidate, rows


@pytest.mark.parametrize(("query", "expected"), [
    ("请问 Rusted Harbor 在哪儿？", ("rusted", "harbor")),
    ("Fisher's Wharf 怎么去", ("fisher", "wharf")),
    ("Mooncrest位置", ("mooncrest",)),
    ("Mooncrest", ()),
    ("NPC 在哪", ()),
    ("DLC位置", ()),
    ("boss 位置", ()),
    ("Mooncrest 一共多少宝箱", ()),
])
def test_only_a_chinese_location_suffix_can_be_removed_from_a_place_name(query, expected):
    assert english_clues(query) == expected


def test_compressed_route_needs_a_subject_and_evidence_beyond_route_words():
    assert chinese_question("雾林画作 骨灰 奖励 地点")
    assert chinese_question("石碑祷告获取方式")
    assert not chinese_question("领取奖励地点")
    assert not chinese_question("雾林祭司的口袋")
    terms = ("画作", "雾林", "奖励", "地点")
    assert supports_chinese(terms, "雾林的绘画会标出密道", query="雾林画作奖励地点", semantic=None)
    assert not supports_chinese(terms, "领取奖励的地点在祭坛", query="雾林画作奖励地点", semantic=0.95)


@pytest.mark.parametrize(("query", "kind"), [
    ("哪种祷告可以驱散毒气", "incantation"),
    ("哪枚戒指能提升祷告威力", "talisman"),
    ("which spirit ashes will summon a bear?", "spirit_ash"),
    ("which sorcery uses a cold mist?", "sorcery"),
    ("a class begins with a ring", None),
])
def test_explicit_category_takes_precedence_over_incidental_effects(query, kind):
    assert preferred_kind(query) == kind


def test_english_effect_words_survive_for_scoring_but_cannot_be_borrowed():
    plan = _plan("What boosts incantations by 6%?")
    candidate, rows = _evidence("Raises incantation potency by 6%.")
    assert description_has_subject_support(plan, candidate, rows)
    assert description_matches(plan, candidate, rows) == 2
    assert description_coverage_scores(plan, [candidate], rows, entities={}) == {"item": 1.0}
    for text in ("Raises sorcery potency by 6%.", "Raises incantation potency by 16%."):
        assert not description_has_subject_support(plan, *_evidence(text))
    assert not description_has_subject_support(plan, *_evidence("Raises incantations by 6%.", owner="foreign"))
    assert not description_has_subject_support(plan, *_evidence("Raises incantations.", "Raises defense by 6%."))


@pytest.mark.parametrize("marker", ["level 3", "LV3", "Lv. 3", "lvl.3"])
def test_abbreviated_levels_need_explicit_same_level_evidence(marker):
    plan = _plan(f"Which elevator has the {marker} silver boots by the steps?")
    subject = prepare_guide_query(plan)
    for level in ("lv3", "Level 3", "Lvl. 3"):
        assert description_has_subject_support(
            plan, *_evidence(f"Silver boots {level} near the lift's stairs."), guide_query=subject,
        )
    for other in ("lv2", "lv30", "version 3", "level 3.5", "+3", "price 3"):
        assert not description_has_subject_support(
            plan, *_evidence(f"Silver boots {other} near the lift's stairs."), guide_query=subject,
        )


def test_unnamed_item_still_requires_quantities_and_negative_cost_in_one_passage():
    plan = _plan("Which silver bell costs no FP and lasts 4 seconds?")
    assert description_has_subject_support(plan, *_evidence("The bell lasts 4 seconds and consumes no FP."))
    for passages in [
        ("Costs 2 FP and lasts 4 seconds.",),
        ("Costs no FP and lasts 4 frames.",),
        ("Costs no FP.", "Lasts 4 seconds."),
    ]:
        assert not description_has_subject_support(plan, *_evidence(*passages))


def test_receiving_a_hit_is_distinct_from_landing_one():
    query = "挨打后快速回击会怎样"
    terms = ("挨打", "快速", "回击")
    assert supports_chinese(terms, "受击后立刻反击可触发特效", query=query, semantic=None)
    assert not supports_chinese(terms, "快速命中敌人可触发特效", query=query, semantic=None)
