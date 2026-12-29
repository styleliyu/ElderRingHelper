"""A verified title can be the constrained subject, a class, or only a reference."""
from __future__ import annotations

import pytest

from elden_rag.domain.equipment import NumericPredicate
from elden_rag.retrieval import QueryPlanner, SearchRequest, StructuredFilters
from elden_rag.retrieval.mention import MentionResolver


@pytest.fixture
def planner():
    entities = {
        "er:weapon:1": ("银牙", "Silver Fang", "weapon"),
        "er:weapon:2": ("赤羽", "Red Wing", "weapon"),
        "er:weapon:3": ("晨风银牙", "Morning Fang", "weapon"),
        "er:weapon:4": ("轻大剑", "Light Greatsword", "weapon"),
        "er:weapon:5": ("短剑", "Dagger", "weapon"),
        "er:weapon:8": ("火焰骑士大剑", "Cold Iron Blade", "weapon"),
        "er:accessory:1": ("白羽护符", "Feather Charm", "talisman"),
        "er:accessory:2": ("白羽护符+1", "Feather Charm +1", "talisman"),
        "er:skill:9": ("寒霜斩", "Cold Slash", "skill"),
        "er:protector:3": ("冬日护手", "Winter Gloves", "armor"),
        "er:weapon:6": ("海风剑", "Breeze Blade", "weapon"),
        "er:weapon:7": ("海风剑", "Breeze Blade", "weapon"),
    }
    data = {key: dict(entity_id=key, name_zh=zh, name_en=en, entity_type=kind)
            for key, (zh, en, kind) in entities.items()}
    data["er:weapon:6"]["identity_id"] = data["er:weapon:7"]["identity_id"] = "breeze"
    return QueryPlanner(mention_resolver=MentionResolver(entities=data))


def _subjects(plan):
    return set(plan.diagnostics.get("condition_subject_ids", ()))


@pytest.mark.parametrize(("query", "ids"), [
    ("银牙的重量小于5吗", {1}),
    ("请问重量不超过4的赤羽", {2}),
    ("晨风银牙，力量需求小于20", {3}),
    ("晨风银牙的力量需求是否小于20？", {3}),
    ("晨风银牙：它的重量是否小于7？", {3}),
    ("晨风银牙这把武器，重量不超过6", {3}),
    ("银牙这把刀重量低于5", {1}),
    ("赤羽：重量不超过6", {2}),
    ("Does Morning Fang require less than 20 strength?", {3}),
    ("Is Morning Fang's weight below 8?", {3}),
    ("Morning Fang’s dexterity requirement under 16", {3}),
    ("Silver Fang with weight below 6", {1}),
    ("Silver Fang: weight below 6", {1}),
    ("Silver Fang, does it weigh less than 6?", {1}),
    ("Morning Fang, is it under 6 weight?", {3}),
    ("普通质变，强化到15级，力量补正至少A的银牙", {1}),
    ("银牙和赤羽，重量不超过6", {1, 2}),
    ("银牙和赤羽中重量小于6的是哪把", {1, 2}),
    ("银牙和晨风银牙，重量不超过6", {1, 3}),
    ("晨风银牙与赤羽的重量小于8", {2, 3}),
    ("Silver Fang and Red Wing, weight below 6", {1, 2}),
    ("海风剑重量小于7", {6, 7}),
])
def test_qualifying_names_are_whole_subjects_even_when_short_or_one_identity(planner, query, ids):
    plan = planner.plan(query)
    assert not plan.diagnostics["query_conditions"]["issues"]
    assert _subjects(plan) == {f"er:weapon:{n}" for n in ids}
    assert plan.diagnostics["condition_subject_names"]
    for match in plan.diagnostics["condition_subject_mentions"]:
        start, end = match["span"]
        assert plan.normalized_query[start:end] == match["text"]


def test_equipment_names_recover_standard_capitalization_and_keep_group_order(planner):
    plan = planner.plan(SearchRequest("Silver   Fang, RED Wing, weight below 6"))
    assert plan.diagnostics["condition_subject_names"] == ["Silver Fang", "Red Wing"]


@pytest.mark.parametrize(("query", "owner", "clue"), [
    ("晨风银牙，重量小于6，重击时有火花", 3, "火花"),
    ("晨风银牙的重量低于7，刀刃会发光", 3, "发光"),
    ("晨风银牙的力量要求低于20且发光", 3, "发光"),
    ("银牙，重量小于6，重击时有火花", 1, "火花"),
    ("Silver Fang, weight under 6 with a red glow", 1, "red glow"),
    ("Morning Fang with weight above 5, blue flaming blade", 3, "flaming"),
])
def test_an_additional_visual_clue_neither_replaces_nor_erases_the_subject(planner, query, owner, clue):
    plan = planner.plan(query)
    assert _subjects(plan) == {f"er:weapon:{owner}"}
    assert clue in plan.diagnostics["query_conditions"]["description"]


@pytest.mark.parametrize("request_fields", [
    {"numeric_conditions": (NumericPredicate("weight", "lt", 3),)},
    {"condition_branches": ((NumericPredicate("weight", "lt", 3),),)},
    {"filters": StructuredFilters(stat_field="weight", stat_max=3)},
    {"filters": StructuredFilters(stat_field="weight", stat_min=10)},
])
def test_manual_numeric_filters_preserve_explicit_equipment_and_caller_scope(planner, request_fields):
    scope = frozenset(("other",))
    plan = planner.plan(SearchRequest("冬日护手", allowed_entity_ids=scope, **request_fields))
    assert _subjects(plan) == {"er:protector:3"}
    assert plan.request.allowed_entity_ids == scope


@pytest.mark.parametrize(("query", "name", "level"), [
    ("晨风银牙+20", "3", 20), ("Morning Fang at +11", "3", 11),
    ("银牙+12", "1", 12), ("+14 银牙", "1", 14), ("银牙+10时，重量不超过5", "1", 10),
    ("Silver Fang +9, bleed buildup > 35", "1", 9), ("+0 Red Wing", "2", 0),
    ("请问银牙+12", "1", 12), ("请问晨风银牙+10", "3", 10),
    ("晨风银牙+10智力要求小于20", "3", 10), ("Silver Fang +10 DEX below 18", "1", 10),
    ("Is Silver Fang +10?", "1", 10),
])
def test_plus_number_is_a_level_only_next_to_verified_weapon_titles(planner, query, name, level):
    plan = planner.plan(query)
    parsed = plan.diagnostics["query_conditions"]
    assert parsed.get("equipment") == {"upgrade_level": level}
    assert _subjects(plan) == {"er:weapon:" + name}


@pytest.mark.parametrize(("query", "affinity", "owner"), [
    ("厚重 银牙 +12", "heavy", 1),
    ("厚重银牙+12", "heavy", 1),
    ("厚重的银牙+12", "heavy", 1),
    ("厚重质变 银牙 强化+12", "heavy", 1),
    ("魔力 银牙 强化到十二级", "magic", 1),
    ("寒冷 晨风银牙 强化等级为十二级", "cold", 3),
    ("请问厚重的晨风银牙+12", "heavy", 3),
    ("银牙 +12 锋利", "keen", 1),
    ("+12 寒冷 银牙", "cold", 1),
    ("神秘 晨风银牙 +12", "occult", 3),
    ("Heavy Silver Fang +12", "heavy", 1),
    ("Morning Fang Heavy +12", "heavy", 3),
    ("Morning Fang at +12 Flame Art", "flame_art", 3),
    ("Cold Morning Fang at upgrade level 12", "cold", 3),
    ("Keen Morning Fang +12 with STR under 20", "keen", 3),
    ("Keen Morning Fang +12 and STR under 20", "keen", 3),
    ("血 晨风银牙 +12，出血积累大于30", "blood", 3),
    ("锋利 火焰骑士大剑 +12", "keen", 8),
    ("Keen Cold Iron Blade +12", "keen", 8),
])
def test_affinity_and_upgrade_remain_bound_to_the_verified_title(planner, query, affinity, owner):
    plan = planner.plan(query)
    parsed = plan.diagnostics["query_conditions"]
    assert not parsed["issues"]
    assert parsed["equipment"] == {"affinity": affinity, "upgrade_level": 12}
    assert _subjects(plan) == {f"er:weapon:{owner}"}


@pytest.mark.parametrize("query", ["火焰骑士大剑+12", "Cold Iron Blade +12"])
def test_affinity_inside_the_registered_title_is_never_a_filter(planner, query):
    plan = planner.plan(query)
    assert plan.diagnostics["query_conditions"]["equipment"] == {"upgrade_level": 12}
    assert _subjects(plan) == {"er:weapon:8"}


def test_glued_affinity_requires_a_verified_title_and_keeps_each_filter_removable():
    item = dict(entity_id="blade", entity_type="weapon", name_zh="晨风银牙", name_en="Morning Fang",
                game_id="Weapon:42", verification_status="verified_by_game_id")
    resolver = MentionResolver(entities={"blade": item},
                               aliases=[dict(entity_id="blade", alias="风牙刃", alias_type="alias")])
    planner = QueryPlanner(mention_resolver=resolver)
    query = "厚重晨风银牙＋１２面板"
    for ignored, selection in (
        ((), {"affinity": "heavy", "upgrade_level": 12}),
        (("equipment:level",), {"affinity": "heavy"}),
        (("equipment:affinity",), {"upgrade_level": 12}),
    ):
        plan = planner.plan(SearchRequest(query, ignored_conditions=ignored))
        assert _subjects(plan) == {"blade"}
        assert plan.diagnostics["query_conditions"]["equipment"] == selection
        assert plan.mention_matches[0]["text"] == "晨风银牙"
    for other in ("厚重风牙刃+12", "未知厚重晨风银牙+12", "厚重晨风银牙+12点力量"):
        assert not planner.plan(other).diagnostics["query_conditions"].get("equipment")
    assert _subjects(planner.plan("风牙刃 +12")) == {"blade"}


def test_collision_of_a_proper_name_and_a_form_stops_upgrade_lookup_but_keeps_plain_lookup():
    entities = {
        eid: dict(entity_id=eid, name_zh="火焰骑士大剑", name_en=name, entity_type="weapon",
                  identity_id=eid, form_id=form)
        for eid, name, form in (("one", "Fire Knight's Greatsword", "affinity:standard"),
                                ("two", "Fire Knight Sword", "affinity:fire"))
    }
    planner = QueryPlanner(mention_resolver=MentionResolver(entities=entities))
    query = "火焰骑士大剑 +12"
    plan = planner.plan(query)
    assert plan.diagnostics["query_conditions"]["equipment"] == {"upgrade_level": 12}
    assert plan.diagnostics["query_conditions"]["issues"] and not _subjects(plan)
    assert "Several weapons" in plan.diagnostics["query_conditions"]["issues_en"][0]
    assert not planner.plan("火焰骑士大剑").diagnostics["query_conditions"]["issues"]
    assert not planner.plan(SearchRequest(query, automatic_conditions=False)).diagnostics["query_conditions"]["issues"]
    assert _subjects(planner.plan("Fire Knight's Greatsword +12")) == {"one"}


@pytest.mark.parametrize(("query", "weapon_type", "affinity"), [
    ("厚重 大剑 +12", 5, "heavy"), ("厚重大剑+12", 5, "heavy"), ("大剑 +12 厚重", 5, "heavy"),
    ("列出厚重大剑+12", 5, "heavy"), ("请问厚重 大剑 +12", 5, "heavy"),
    ("厚重 大剑 +12，重击时有火花", 5, "heavy"),
    ("厚重 大剑 +12，重量小于8且力量小于15", 5, "heavy"),
    ("厚重 大剑 +12，重量小于8或力量小于15", 5, "heavy"),
    ("哪几把厚重的大剑+12，力量要求低于20", 5, "heavy"),
    ("Heavy Greatswords at +12 with STR < 20", 5, "heavy"),
    ("Heavy Dagger +12", 1, "heavy"), ("Heavy Light Greatsword +12", 93, "heavy"),
    ("Heavy Thrusting Swords +12", 16, None), ("Sacred Seals +12", 61, None),
    ("Keen Heavy Thrusting Swords +12", 16, "keen"), ("Dagger +12", 1, None),
])
def test_affinity_with_class_name_stays_a_class_filter(planner, query, weapon_type, affinity):
    plan = planner.plan(query)
    parsed = plan.diagnostics["query_conditions"]
    assert not parsed["issues"] and parsed["weapon_types"] == [weapon_type]
    assert not _subjects(plan) and not plan.entity_anchor_ids
    assert parsed["equipment"] == {"upgrade_level": 12, **({"affinity": affinity} if affinity else {})}


@pytest.mark.parametrize("query", [
    "厚重的武器", "Heavy weapons", "Cold Iron Blade", "火焰骑士大剑",
    "Magic weapons +5 strength", "出血 大剑 +12", "Greatswords +12 with poison buildup > 30",
])
def test_description_status_bonus_and_proper_name_do_not_become_an_affinity(planner, query):
    assert "affinity" not in (planner.plan(query).diagnostics["query_conditions"].get("equipment") or {})


@pytest.mark.parametrize("query", [
    "厚重或寒冷 大剑 +12", "Heavy and keen daggers +12", "厚重 银牙 +12 寒冷", "厚重 大剑 +12 +15",
])
def test_conflicting_shorthand_affinities_require_clarification(planner, query):
    assert planner.plan(query).diagnostics["query_conditions"]["issues"]


def test_shorthand_has_separately_removable_level_affinity_and_title(planner):
    query = "厚重 银牙 +12"
    for ignored, selected in (("equipment:affinity", {"upgrade_level": 12}),
                              ("equipment:level", {"affinity": "heavy"})):
        plan = planner.plan(SearchRequest(query, ignored_conditions=(ignored,)))
        assert plan.diagnostics["query_conditions"]["equipment"] == selected
        assert _subjects(plan) == {"er:weapon:1"}
    manual = planner.plan(SearchRequest(query, automatic_conditions=False))
    assert not manual.diagnostics["query_conditions"]["applied"] and not _subjects(manual)


@pytest.mark.parametrize("query", [
    "白羽护符+1", "白羽护符+3", "Feather Charm +1", "Feather Charm +2", "冬日护手+2",
    "银牙王的护符+3", "获得 +8 点力量的护符", "Silver Fang +5 strength", "gain +5 dex with Silver Fang",
    "Silver Fang grants +5 wisdom", "Unlisted Silver Fang +4", "神秘晨风银牙+6",
    "银牙+4点力量", "晨风银牙提升 +10 点灵巧", "Silver Fang +10 dex bonus",
    "晨风银牙+12%", "银牙 +12 ％", "银牙-12", "银牙+1.5", "Morning Fang −12", "Morning Fang +5.5",
])
def test_plus_names_bonuses_and_unknown_compounds_do_not_gain_levels(planner, query):
    plan = planner.plan(query)
    assert "upgrade_level" not in (plan.diagnostics["query_conditions"].get("equipment") or {})
    assert not _subjects(plan)


@pytest.mark.parametrize("query", [
    "短剑，重量小于5", "哪些轻大剑重量低于6", "Daggers weighing less than 4",
    "Light greatswords with weight under 9", "a dagger weighing below 4", "短剑+12",
    "Dagger weight < 3", "轻大剑，重量小于6", "Light Greatsword weight < 9",
])
def test_ambiguous_class_names_are_never_exclusive_item_subjects(planner, query):
    assert not _subjects(planner.plan(query))


@pytest.mark.parametrize(("query", "weapon_type"), [
    ("哪些轻大剑重量低于6", 93), ("a dagger weighing below 4", 1), ("Find a light greatsword with STR < 16", 93),
])
def test_explicit_class_frames_keep_the_weapon_category_filter(planner, query, weapon_type):
    plan = planner.plan(query)
    assert plan.diagnostics["query_conditions"]["weapon_types"] == [weapon_type]
    assert not plan.entity_anchor_ids


@pytest.mark.parametrize("query", [
    "像晨风银牙一样但重量小于6的武器", "比晨风银牙轻的武器，力量小于16",
    "能代替晨风银牙且重量低于6的武器", "晨风银牙有关的武器，重量低于6",
    "Something like Silver Fang with weight under 4", "Lighter than Silver Fang and below 4 weight",
    "Replacements for Silver Fang, weight under 6", "新晨风银牙重量低于6", "银牙之王重量低于7",
    "晨风银牙法典重量小于6", "Lost Morning Fang weight under 10", "我力量低于10能不能拿晨风银牙",
    "晨风银牙的英雄传说", "哪里掉落晨风银牙，重量小于7", "商人出售的晨风银牙，重量小于7",
    "晨风银牙能装备寒霜斩吗，重量低于7", "Which weapons can equip Cold Slash and weigh less than 7?",
    "Silver Fang strength requirement", "冬日护手 with innate bleed",
    "晨风银牙，重量低于7，外观一样也能发光的武器", "晨风银牙，重量小于7，传说中会发光",
    "晨风银牙法阵，重量小于6，重击时有火花", "晨风银牙，哪种战灰能装，重击时有火花，重量小于8",
    "Silver Fang: similar swords with a blue glow and weight under 5",
    "Silver Fang with weight below 5, alternatives with a red glow",
])
def test_unverified_unknown_related_comparative_and_skill_phrases_are_not_owner_filters(planner, query):
    assert not _subjects(planner.plan(query))


@pytest.mark.parametrize("query", [
    "不要晨风银牙，重量低于8", "除了银牙，重量低于10的武器", "晨风银牙除外，重量小于7",
    "除银牙以外，重量小于6的武器",
    "Weapons other than Silver Fang with weight under 4", "Weapons excluding Morning Fang weighing less than 6",
])
def test_negated_titles_do_not_turn_into_the_positive_subject(planner, query):
    plan = planner.plan(query)
    assert not _subjects(plan)
    assert plan.diagnostics["query_conditions"]["issues"]


@pytest.mark.parametrize("query", ["银牙自带出血", "Silver Fang with innate bleed"])
def test_named_weapons_can_supply_an_english_innate_status_target(planner, query):
    plan = planner.plan(query)
    parsed = plan.diagnostics["query_conditions"]
    assert parsed.get("equipment") == {"affinity": "standard", "upgrade_level": 0}
    assert parsed["branches"] == [[NumericPredicate("status_buildup.bleed", "gt", 0).as_dict()]]
    assert _subjects(plan) == {"er:weapon:1"}


def test_bare_status_exclusion_is_not_an_unsupported_title_exclusion(planner):
    plan = planner.plan("Silver Fang without bleed")
    parsed = plan.diagnostics["query_conditions"]
    assert parsed["branches"] == [[NumericPredicate("status_buildup.bleed", "eq", 0).as_dict()]]
    assert not parsed["issues"] and _subjects(plan) == {"er:weapon:1"}


def test_incompatible_levels_on_two_names_are_not_flattened_into_one(planner):
    plan = planner.plan("银牙+17和赤羽+10重量小于5")
    assert plan.diagnostics["query_conditions"]["issues"] and not _subjects(plan)


def test_subject_and_automatic_conditions_are_retractable_independently(planner):
    query = "晨风银牙+12，重量小于7"
    manual = planner.plan(SearchRequest(query, automatic_conditions=False))
    assert not _subjects(manual) and not manual.diagnostics["query_conditions"]["applied"]
    only_level = planner.plan(SearchRequest(query, ignored_conditions=("equipment:level",)))
    parsed = only_level.diagnostics["query_conditions"]
    assert not parsed.get("equipment") and parsed["branches"] and _subjects(only_level) == {"er:weapon:3"}
    for ignored in ("question", "equipment:subject"):
        # The application needs the recognized slot to offer independent title retraction.
        no_focus = planner.plan(SearchRequest(query, ignored_conditions=(ignored,)))
        assert _subjects(no_focus) == {"er:weapon:3"}
        assert no_focus.diagnostics["query_conditions"]["equipment"] == {"upgrade_level": 12}
