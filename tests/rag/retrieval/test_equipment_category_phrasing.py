"""Player wording over invented equipment names, with no installed index."""
from __future__ import annotations

import pytest

from elden_rag.retrieval.base import SearchRequest
from elden_rag.retrieval.conditions import parse_conditions
from elden_rag.retrieval.intent import QueryIntent
from elden_rag.retrieval.mention import MentionResolver
from elden_rag.retrieval.planner import QueryPlanner


@pytest.fixture(scope="module")
def planner():
    entities = [
        dict(entity_id="er:weapon:101", entity_type="weapon", name_zh="旧城直剑", name_en="Oldtown Straight Sword"),
        dict(entity_id="er:armor:201", entity_type="armor", name_zh="霜色头盔", name_en="Frost Helmet"),
        dict(entity_id="er:armor:202", entity_type="armor", name_zh="旅人长靴", name_en="Traveller Boots"),
        dict(entity_id="er:skill:301", entity_type="skill", name_zh="夜回声", name_en="Night Echo"),
    ]
    return QueryPlanner(mention_resolver=MentionResolver(entities=entities))


def _weight(plan):
    result = plan.diagnostics["query_conditions"]
    assert not result["issues"]
    assert result["branches"] == [[{"field": "weight", "operator": "lt", "value": 4.0, "upper": None}]]
    return result


@pytest.mark.parametrize("query,scope,slots", [
    ("头盔和护腿都要重量低于4", "all", ["head", "legs"]),
    ("头部护甲/腿部护甲重量低于4", "all", ["head", "legs"]),
    ("本体限定的护腕和短靴，重量小于4", "base", ["arms", "legs"]),
    ("仅本体的护甲，重量小于4", "base", []),
    ("only DLC armor for arms and legs weighing less than 4", "dlc", ["arms", "legs"]),
    ("base game only helmets and gauntlets weighing under 4", "base", ["head", "arms"]),
    ("helms, gauntlets, and greaves with weight below 4", "all", ["head", "arms", "legs"]),
    ("torso, arm and leg armour pieces weighing under 4", "all", ["body", "arms", "legs"]),
    ("a pair of boots weighing under 4 in the base game only", "base", ["legs"]),
    ("cuirasses & vambraces weighing below 4", "all", ["body", "arms"]),
])
def test_armor_list_keeps_every_requested_slot(planner, query, scope, slots):
    plan = planner.plan(query)
    assert _weight(plan)["armor_slots"] == slots
    assert plan.intent is QueryIntent.STRUCTURED_FILTER
    assert plan.entity_types == ("armor",) and plan.content_scope == scope


@pytest.mark.parametrize("query,kind,codes,scope", [
    ("大剑类或直剑类，重量低于4", "weapon", [5, 3], "all"),
    ("重量低于4的小盾牌或中盾牌", "shield", [65, 67], "all"),
    ("DLC-only thrusting shields weighing less than 4", "shield", [90], "dlc"),
    ("which light greatswords, staves, or crossbows weigh less than 4?", "weapon", [93, 57, 55], "all"),
    ("heavy thrusting swords, straight swords, and axes with weight below 4", "weapon", [16, 3, 17], "all"),
])
def test_category_list_is_one_filter_not_multiple_numeric_branches(planner, query, kind, codes, scope):
    plan = planner.plan(query)
    assert _weight(plan)["weapon_types"] == codes
    assert plan.entity_types == (kind,) and plan.content_scope == scope
    assert plan.intent is QueryIntent.STRUCTURED_FILTER


@pytest.mark.parametrize("query,description,slots,codes", [
    ("重量小于4的银白色头部护甲", "银白色", ["head"], []),
    ("带火焰纹路的手套和头盔，重量小于4", "火焰纹路", ["arms", "head"], []),
    ("黑色头盔和手套重量低于4", "黑色", ["head", "arms"], []),
    ("red straight swords and daggers weighing under 4", "red", [], [3, 1]),
    ("weight under 4 for helmets or greaves with red feathers", "red feathers", ["head", "legs"], []),
])
def test_description_is_preserved_beside_the_category_union(planner, query, description, slots, codes):
    plan = planner.plan(query)
    conditions = _weight(plan)
    assert conditions["weapon_types"] == codes and conditions["armor_slots"] == slots
    assert description in conditions["description"] and description in plan.request.query
    assert plan.intent is QueryIntent.ENTITY_DETAIL


@pytest.mark.parametrize("query,expected", [
    ("旧城直剑重量低于4", "er:weapon:101"),
    ("Frost Helmet weighing less than 4", "er:armor:201"),
    ("Traveller Boots weighing below 4", "er:armor:202"),
])
def test_known_name_with_a_category_suffix_is_one_subject(planner, query, expected):
    plan = planner.plan(query)
    conditions = _weight(plan)
    assert not conditions["weapon_types"] and not conditions["armor_slots"]
    assert plan.diagnostics["condition_subject_ids"] == [expected]


@pytest.mark.parametrize("query", [
    "直剑重量低于5且大剑重量低于12", "红色头盔重量低于3或白色护手重量低于5",
    "头盔和护腿重量小于4且手甲重量低于2", "gauntlets with weight under 4 or boots weighing over 6",
    "red helms & shields with weight less than 4", "gauntlets excluding helmets weighing below 4",
    "手套和靴子重量低于4不要头盔",
])
def test_incompatible_or_excluded_categories_do_not_become_a_single_positive_filter(planner, query):
    assert planner.plan(query).diagnostics["query_conditions"]["issues"]


def test_numeric_alternatives_can_still_share_one_category_list(planner):
    plan = planner.plan("大剑和直剑重量低于4或重量高于8")
    result = plan.diagnostics["query_conditions"]
    assert not result["issues"] and result["weapon_types"] == [5, 3]
    assert [(b[0]["operator"], b[0]["value"]) for b in result["branches"]] == [("lt", 4), ("gt", 8)]


@pytest.mark.parametrize("scope", ["仅本体", "本体限定", "base game only", "DLC-only", "only in the base game"])
def test_standalone_condition_parser_ignores_positive_scope_words_when_reading_slots(scope):
    result = parse_conditions(f"{scope} helmets and boots weighing below 4")
    assert not result.issues and result.armor_slots == ("head", "legs")
    assert result.description.strip() == "头盔 和 足部"


def test_respects_manual_types_and_merchant_filter(planner):
    text = "手套与靴子能从商人购买，重量低于4"
    routed = _weight(planner.plan(text))
    assert routed["armor_slots"] == ["arms", "legs"] and routed["route"] == {"method": "merchant"}
    assert planner.plan(SearchRequest(text, entity_types=("weapon",))).diagnostics["query_conditions"]["issues"]


def test_skill_question_keeps_its_owner_type(planner):
    skill = planner.plan("哪些直剑自带夜回声").skill
    assert skill is not None and skill.mode == "default" and skill.skill_ids == ("er:skill:301",)
    assert skill.target.weapon_types == (3,)
