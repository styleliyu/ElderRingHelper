"""Routing must preserve explicit scope and checkable conditions."""
from __future__ import annotations

import pytest

from elden_rag.application.search_planning import _plan_query
from elden_rag.application.search_subjects import focus_question
from elden_rag.retrieval.base import SearchRequest, StructuredFilters
from elden_rag.retrieval.mention import MentionResolver
from elden_rag.retrieval.planner import QueryPlanner


def _route(text: str, **options):
    planner = QueryPlanner(mention_resolver=MentionResolver(entities={
        "blade": dict(entity_id="blade", entity_type="weapon", name_zh="寒铁大剑", name_en="Cold Iron Blade"),
        "club": dict(entity_id="club", entity_type="weapon", name_zh="锈蚀铁锤", name_en="Rusted Maul"),
    }))
    request = SearchRequest(text, **options)
    return focus_question(planner.plan(request), request)


def _numbered(text: str, **options):
    resolver = MentionResolver(entities={
        key: dict(entity_id=key, entity_type=kind, name_zh=zh, name_en=en)
        for key, kind, zh, en in (
            ("charm", "talisman", "银叶链坠", "Silverleaf Medallion"),
            ("twin", "talisman", "银叶链坠", "Second Silverleaf Medallion"),
            ("numbered", "talisman", "银叶链坠＋２", "Silverleaf Medallion +2"),
            ("ring", "talisman", "青岩护符", "Stonecrest Talisman"),
            ("mirror", "talisman", "主人银镜", "Host Mirror"),
            ("link", "mechanic", "青叶之力", "Leaf Affinity"),
            ("blade", "weapon", "寒铁大剑", "Cold Iron Blade"),
            ("ash", "spirit_ash", "白夜骨灰", "Pale Ashes"),
            ("flask", "item", "银露瓶＋１", "Silver Flask +1"),
            ("other", "consumable", "银露瓶＋１", "Silver Flask +1"),
            ("higher", "item", "银露瓶＋１０", "Silver Flask +10"),
        )
    }, aliases=[{"entity_id": "link", "alias": "青岩护符", "alias_type": "alias"}])
    return _plan_query(SearchRequest(text, **options), QueryPlanner(mention_resolver=resolver), None, None, None)


@pytest.mark.parametrize("query", ["不存在的寒铁大剑", "虚构的青岩护符", "杜撰的宝石长矛", "找不到的星辰闪剑"])
def test_unknown_named_object_does_not_promote_partial_titles(query):
    plan = _numbered(query)
    assert not plan.channels and plan.diagnostics["question_stopped"]
    assert plan.diagnostics["query_conditions"]["question"]["kind"] == "clarify"
    assert not _numbered(query, ignored_conditions=("question",)).diagnostics.get("question_stopped")


def test_existing_title_can_contain_an_apparent_fiction_marker():
    resolver = MentionResolver(entities={
        "item": dict(entity_id="item", entity_type="item", name_zh="虚构的故事", name_en="Fiction"),
    })
    plan = _plan_query(SearchRequest("虚构的故事"), QueryPlanner(mention_resolver=resolver), None, None, None)
    assert not plan.diagnostics.get("question_stopped") and plan.entity_anchor_ids == ("item",)


@pytest.mark.parametrize("query", [
    "「四季寒铁大剑」怎么获得", "请问“晨光青岩护符”在哪里？", "「熔羽星砂甲」的重量",
    "“漂浮的苍白银壶”", "给我找「白夜骨灰的主人」这把武器", '"破损的银叶链坠"怎么拿',
])
@pytest.mark.parametrize("local", [True, False])
def test_unresolved_quoted_title_cannot_borrow_a_substring_or_the_question_words(query, local):
    plan = _numbered(query, allow_local_descriptions=local)
    assert not plan.channels and plan.diagnostics["question_stopped"]
    notice = plan.diagnostics["query_conditions"]["question"]
    assert notice["kind"] == "clarify" and notice["message_en"]
    for options in ({"automatic_conditions": False}, {"ignored_conditions": ("question",)}):
        assert not _numbered(query, **options).diagnostics.get("question_stopped")


@pytest.mark.parametrize(("query", "ids"), [
    ("「寒铁大剑」怎么获得", {"blade"}), ("请问“银叶链坠”在哪？", {"charm", "twin"}),
    ("“寒铁大剑”的重量", {"blade"}), ("「银露瓶＋１」", {"flask", "other"}),
])
def test_quoted_title_keeps_all_and_only_the_verified_owners(query, ids):
    plan = _numbered(query)
    assert plan.request.allowed_entity_ids == ids
    assert plan.channels and "bm25" not in plan.channels
    blocked = _numbered(query, allowed_entity_ids=frozenset({"excluded"}))
    assert blocked.request.allowed_entity_ids == frozenset()


@pytest.mark.parametrize("query", [
    "有「夜光」效果的直剑", "在「银城」能买到的武器", "“银叶”骑士", "比较「寒铁大剑」和「青岩护符」",
])
def test_quotation_inside_a_description_is_not_a_title_lookup(query):
    assert not _numbered(query).diagnostics.get("question_stopped")


@pytest.mark.parametrize("query", [
    "银叶链坠＋１２怎么获得", "青岩护符+12", "青岩护符 + 12在哪里", "青岩护符+12的效果",
    "主人银镜+12", "主人银镜+12怎么获得", "Stonecrest Talisman +12", "Where can I get Silverleaf Medallion +12?",
    "银叶链坠+12，重不重？", "银叶链坠 ＋ 12 重量低于2", "青岩护符+12面板",
    "Silverleaf Medallion +12 weight", "Stonecrest Talisman +12.", "Silverleaf Medallion +12's effects",
])
@pytest.mark.parametrize("local", [True, False])
def test_unrecorded_talisman_number_never_resolves_to_the_base_item(query, local):
    plan = _numbered(query, allow_local_descriptions=local)
    assert not plan.channels and plan.diagnostics["question_stopped"]
    question = plan.diagnostics["query_conditions"]["question"]
    assert "护符" in question["message"] and "talisman" in question["message_en"]
    assert "+12" in question["message"] and "+12" in question["message_en"]


@pytest.mark.parametrize("query", [
    "银叶链坠＋２", "银叶链坠+2怎么获得", "寒铁大剑+12", "白夜骨灰+10", "青岩护符+12%",
    "青岩护符+12点生命值", "青岩护符+12力量", "Stonecrest Talisman +12 HP", "青岩护符+1.5",
    "青岩护符-12", "青岩护符 +12.5重量", "银叶链坠＋２重量低于3", "Silverleaf Medallion +2 weight",
])
def test_recorded_names_equipment_and_stat_bonuses_are_not_missing_talisman_numbers(query):
    assert not _numbered(query).diagnostics.get("question_stopped")


def test_ignoring_the_question_keeps_the_original_request_available():
    assert not _numbered("青岩护符+12", ignored_conditions=("question",)).diagnostics.get("question_stopped")


def test_manual_filter_neither_hides_an_absent_rank_nor_widens_an_exact_one():
    filters = StructuredFilters(stat_field="weight", stat_max=3)
    scope = frozenset({"charm", "numbered"})
    missing = _numbered("银叶链坠+12重量", filters=filters, allowed_entity_ids=scope)
    assert missing.diagnostics["question_stopped"] and not missing.channels
    retry = _numbered("银叶链坠+12重量", filters=filters, allowed_entity_ids=scope, ignored_conditions=("question",))
    assert not retry.diagnostics.get("question_stopped")
    assert retry.request.allowed_entity_ids == scope and retry.request.filters.stat_max == 3
    assert _numbered("银叶链坠+2", filters=filters, allowed_entity_ids=scope).request.allowed_entity_ids == {"numbered"}
    assert not _numbered("银叶链坠+2", filters=filters, allowed_entity_ids=frozenset({"charm"})).request.allowed_entity_ids


@pytest.mark.parametrize("query", ["银叶链坠＋２怎么获得", "Where can I get Silverleaf Medallion +2?"])
def test_numbered_acquisition_with_a_manual_bound_remains_a_reversible_single_title(query):
    filters = StructuredFilters(stat_field="weight", stat_max=3)
    plan = _numbered(query, filters=filters)
    assert plan.request.allowed_entity_ids == {"numbered"}
    assert plan.request.filters == filters
    assert plan.diagnostics["query_conditions"]["question"]["kind"] == "subject"
    assert _numbered(query, filters=filters, ignored_conditions=("question",)).request.allowed_entity_ids is None


@pytest.mark.parametrize("query", ["银露瓶+1", "Silver Flask +1"])
def test_numbered_name_keeps_same_number_homonyms_but_not_longer_numbers(query):
    assert _numbered(query).request.allowed_entity_ids == {"flask", "other"}
    allowed = frozenset({"other", "higher"})
    assert _numbered(query, allowed_entity_ids=allowed).request.allowed_entity_ids == {"other"}


@pytest.mark.parametrize(("query", "channels"), [
    ("Where can I get Cold Iron Blade?", ("exact", "structured")),
    ("寒铁大剑哪里获得", ("exact", "structured")),
    ("寒铁大剑的力量需求是多少", ("exact",)),
    ("寒铁大剑重量", ("exact", "structured")),
    ("Show me the entry for Cold Iron Blade.", ("exact",)),
    ("寒铁大剑的战技是什么", ("exact",)),
])
def test_ask_about_one_item_retrieves_that_item(query, channels):
    plan = _route(query)
    assert plan.request.allowed_entity_ids == frozenset({"blade"})
    assert plan.original_query == SearchRequest(query).query
    assert plan.channels == channels
    assert not plan.diagnostics["descriptive_context"]
    assert not plan.diagnostics["query_conditions"]["branches"]


@pytest.mark.parametrize("text", [
    "想去银叶庭院打决斗，入口在什么地方？",
    "搜银叶庭院这个地点，别跳到攻略",
])
def test_named_guide_places_do_not_require_game_acquisition_tables(text):
    resolver = MentionResolver(entities={
        "place": dict(entity_id="place", entity_type="location", name_zh="银叶庭院", name_en="Silverleaf Court"),
    })
    planner = QueryPlanner(guide_text=True, mention_resolver=resolver)
    request = SearchRequest(text, automatic_conditions=False)
    plan = focus_question(planner.plan(request), request)
    assert plan.request.allowed_entity_ids == {"place"}
    assert plan.diagnostics.get("focused_question")
    assert not plan.diagnostics.get("guide_description")
    assert not plan.diagnostics.get("description_match_terms")


def test_multiple_names_in_one_lookup_keep_both_anchors():
    plan = _route("Show both entries, Cold Iron Blade and Rusted Maul")
    assert plan.request.allowed_entity_ids == frozenset({"blade", "club"})


@pytest.mark.parametrize(("query", "subject"), [
    ("寒晶链坠的重量", "base"),
    ("寒晶链坠+2重量", "higher"),
    ("寒晶链坠 ＋２ 的 重量", "higher"),
])
def test_short_weight_question_uses_the_exact_resolved_title(query, subject):
    planner = QueryPlanner(mention_resolver=MentionResolver(entities={
        key: dict(entity_id=key, entity_type="talisman", name_zh=title)
        for key, title in (("base", "寒晶链坠"), ("higher", "寒晶链坠＋２"))
    }))
    request = SearchRequest(query)
    focused = focus_question(planner.plan(request), request)
    assert focused.request.allowed_entity_ids == {subject}
    assert focused.filters.values() == (("stat_field", "weight"),)
    assert focused.request.filters == focused.filters
    assert focused.channels == ("exact", "structured")
    assert focused.diagnostics["query_conditions"]["question"]["goals"] == ["detail"]


def test_short_weight_question_never_resolves_a_shared_title_to_one_item():
    planner = QueryPlanner(mention_resolver=MentionResolver(entities={
        key: dict(entity_id=key, entity_type="talisman", name_zh="寒晶链坠")
        for key in ("first", "second")
    }))
    request = SearchRequest("寒晶链坠重量")
    plan = planner.plan(request)
    assert plan.mention_matches[0]["kind"] == "ambiguous"
    assert not focus_question(plan, request).diagnostics.get("focused_question")


def test_catalog_exclusions_and_types_are_never_widened():
    plan = _route("寒铁大剑在哪拿", allowed_entity_ids=frozenset({"club"}), entity_types=("shield",),
                  content_scope="dlc")
    assert plan.request.allowed_entity_ids == frozenset()
    assert plan.request.entity_types == ("shield",)
    assert plan.content_scope == "dlc"


@pytest.mark.parametrize("query", [
    "寒铁大剑重量低于5吗", "有没有像寒铁大剑一样的武器", "寒铁大剑和锈蚀铁锤的区别",
    "哪些战灰能装在寒铁大剑上", "寒铁大剑是在锈蚀铁锤旁边捡的吗",
    "寒铁大剑和锈蚀铁锤重量", "寒铁大剑+10重量", "寒铁大剑重量较低", "重量比寒铁大剑轻的武器", "不知名战斧重量",
])
def test_description_filter_or_second_subject_does_not_trigger_name_only_lookup(query):
    assert not _route(query).diagnostics.get("focused_question")


def test_manual_constraints_survive_even_when_the_player_asks_a_question():
    plan = _route("寒铁大剑多少重量", filters=StructuredFilters(stat_field="weight", stat_max=5))
    assert plan.request.filters.stat_max == 5
    assert not plan.diagnostics.get("focused_question")


@pytest.mark.parametrize(("text", "field"), [
    ("刚才那个在哪里", "issues"),
    ("把我刚刚那把找出来", "issues"),
    ("帮我把寒铁大剑放进游戏背包", "notices"),
])
def test_unanswerable_requests_do_not_trigger_a_wide_retrieval(text, field):
    plan = _route(text)
    assert plan.diagnostics["question_stopped"]
    assert plan.diagnostics["query_conditions"][field]
    assert not plan.channels


def test_queries_with_distinct_subjects_keep_both_entries_for_their_separate_questions():
    plan = _route("寒铁大剑在哪拿，锈蚀铁锤多少重量")
    assert plan.request.allowed_entity_ids == frozenset({"blade", "club"})
    assert plan.diagnostics["query_conditions"]["question"] == {
        "kind": "subject", "goals": ["acquisition", "detail"], "subjects": ["寒铁大剑", "锈蚀铁锤"],
    }


def test_unresolved_followup_leaves_the_first_request_available():
    plan = _route("寒铁大剑和锈蚀铁锤有什么区别，还有它在哪？")
    message = plan.diagnostics["query_conditions"]["question"]
    assert message["kind"] == "partial" and message["message_en"]
    assert plan.channels and not plan.diagnostics.get("focused_question")


def test_reversing_question_focus_preserves_manual_scope():
    plan = _route("寒铁大剑怎么拿", entity_types=("weapon",), ignored_conditions=("question",))
    assert not plan.diagnostics.get("focused_question")
    assert plan.request.entity_types == ("weapon",)


@pytest.mark.parametrize("text", [
    "Which axe gains fire damage when its blade turns red?",
    "What's that skill where you leap, turn and hit the ground?",
    "戴着它能让我跳得更高，那件护符叫什么？",
])
def test_pronouns_with_descriptive_evidence_can_still_identify_an_item(text):
    assert not _route(text).diagnostics.get("question_stopped")


def test_a_bare_ambiguous_title_still_requires_its_scope_after_question_focus():
    planner = QueryPlanner(mention_resolver=MentionResolver(entities={
        scope: dict(entity_id=scope, entity_type="boss", name_zh="拉塔恩", is_dlc=scope == "dlc")
        for scope in ("base", "dlc")
    }))
    bare = SearchRequest("拉塔恩")
    plan = planner.plan(bare)
    assert plan.is_ambiguous and plan.mention_matches
    assert focus_question(plan, bare).is_ambiguous
    for query, scope in (("非DLC的拉塔恩", "base"), ("拉塔恩（DLC）", "dlc")):
        request = SearchRequest(query)
        focused = focus_question(planner.plan(request), request)
        assert not focused.is_ambiguous
        assert focused.request.allowed_entity_ids == {scope}
