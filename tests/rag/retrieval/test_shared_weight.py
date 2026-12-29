"""Keep the requested weight, title and edition on the same item."""
from __future__ import annotations

import os
from pathlib import Path
from types import SimpleNamespace

import pytest

from elden_rag.application import SearchService
from elden_rag.application.search_planning import prepare_query
from elden_rag.application.search_subjects import focus_question
from elden_rag.application.search_timing import SearchTiming
from elden_rag.domain.equipment import NumericPredicate
from elden_rag.retrieval import QueryPlanner, SearchRequest, StructuredFilters
from elden_rag.retrieval.mention import MentionResolver
from elden_rag.retrieval.structured import StructuredRetriever
from elden_rag.storage import DetailReadOnlyRepository, ReadOnlyRepository


def _planner(*extra: tuple[str, str, str], guide: bool = False) -> QueryPlanner:
    entities = {
        eid: dict(entity_id=eid, entity_type=kind, name_zh=title, name_en=en)
        for eid, kind, title, en in (
            ("ring", "talisman", "雾港护符", "Mist Harbour Charm"),
            ("axe", "weapon", "雾港", "Mist Harbour"),
            ("sword", "weapon", "晴空之剑", "Clear Sky Blade"),
            ("blue", "talisman", "海蓝链坠", "Sea Blue Charm"),
            ("literal", "weapon", "共享重量之刃", "Shared Weight Blade"),
        )
    }
    for eid, kind, title in extra:
        entities[eid] = dict(entity_id=eid, entity_type=kind, name_zh=title)
    return QueryPlanner(mention_resolver=MentionResolver(entities=entities), guide_text=guide)


@pytest.fixture
def ask():
    planner = _planner()
    weights = {"ring": 2, "blue": 1, "sword": 2, "axe": 8}
    entities = planner.mention_resolver.entities_for_ids(weights)
    fire = dict(fact_type="theme_tag", include_in_build=1, theme="fire", subtype="fire",
                relation="actual_fire_damage")
    facts = [dict(fire, entity_id=k, fact_id="tag-" + k) for k in weights]
    # Two facts on the same owner cannot jointly prove a single theme and relation.
    facts.extend([
        dict(fire, entity_id="blue", fact_id="tag-frost", theme="frost", subtype="frost", relation="fire_spell"),
        dict(fire, entity_id="blue", fact_id="tag-flame", relation="fire_throwable"),
    ])
    ref = dict(source_id="local_regulation", kind="fact", path="fixture/stat", revision="fixture-r1",
               captured_at="2026-12-28", game_version="fixture-v1", license="fixture", usage_restrictions="local-full")
    stats = [dict(entity_id=k, stat_id="stat-" + k, weight=v, context="shared", game_version=ref["game_version"],
                  build_id="fixture", source_refs=[ref]) for k, v in weights.items()]
    for row in facts:
        row.update(basis="structured_mechanism", evidence="fixture", build_id="fixture", source_refs=[ref])
        row["payload"] = dict(row, schema_version=1, tag_id=row["fact_id"], include_in_build=True)

    def grouped(rows, ids):
        return {eid: tuple(row for row in rows if row["entity_id"] == eid) for eid in ids}

    repo = SimpleNamespace(
        iter_entities=lambda: entities.values(), iter_alias_records=lambda: (), iter_acquisitions=lambda: (),
        iter_stats=lambda: stats, iter_facts=lambda: facts,
        build_id="fixture", manifest={"active_build_id": "fixture"},
        entities_citing_any=lambda refs: frozenset(eid for eid in refs if eid in entities and ref in refs[eid]),
        stats_for_entities=lambda ids: grouped(stats, ids), facts_for_entities=lambda ids: grouped(facts, ids),
        registered_fact_sources=lambda refs: tuple(row for row in refs if row == ref),
    )
    structured = StructuredRetriever(repo, use_prepared=False)

    def prepare(query, **kwargs):
        return prepare_query(SearchRequest(query, **kwargs), planner=planner, detail=None,
                             retrievers={"structured": structured}, player_results_enabled=True,
                             timing=SearchTiming(False))

    return prepare


@pytest.mark.parametrize(("query", "ids"), [
    ("雾港这枚护符的共享重量小于1", ["ring"]),
    ("请问雾港这一枚护符的共享重量小于1", ["ring"]),
    ("海蓝链坠这件护符， 共享重量不超过０.５", ["blue"]),
    ("晴空之剑的共享重量小于3且不带出血", ["sword"]),
    ("Clear Sky Blade shared weight < 3", ["sword"]),
    ("雾港护符和海蓝链坠的共享重量不超过4", ["ring", "blue"]),
    ("雾港和晴空之剑的共享重量不超过4", ["axe", "sword"]),
])
def test_shared_bounds_keep_all_owners_and_original_spans(query, ids):
    plan = _planner().plan(SearchRequest(query, stat_context="default_pve"))
    parsed = plan.diagnostics["query_conditions"]
    assert not parsed["issues"] and parsed["branches"][0][0]["field"] == "weight"
    assert plan.stat_context == plan.request.stat_context == "shared"
    assert plan.diagnostics["condition_subject_ids"] == ids
    for m in plan.diagnostics["condition_subject_mentions"]:
        start, end = m["span"]
        assert plan.normalized_query[start:end] == m["text"]
    if ids == ["ring"]:
        assert plan.diagnostics["condition_subject_names"] == ["雾港护符"]


@pytest.mark.parametrize("query", [
    "雾港这件护符的共享重量数值是多少？", "雾港这枚护符的共享重量", "雾港护符的共享重量",
    "请问雾港这件护符的共享重量是多少？",
])
def test_talisman_detail_keeps_the_weight_evidence_request(query):
    request = SearchRequest(query)
    plan = focus_question(_planner().plan(request), request)
    assert plan.request.allowed_entity_ids == {"ring"} and plan.request.stat_context == "shared"
    assert {"id": "context", "label": "通用", "label_en": "Shared"} in plan.diagnostics["query_conditions"]["applied"]
    assert plan.request.filters == StructuredFilters(stat_field="weight")
    assert plan.channels == ("exact", "structured") and plan.original_query == request.query
    assert plan.mention_matches[0]["normalized_text"] == "雾港护符"


def test_two_character_title_stays_distinct_from_the_longer_talisman():
    request = SearchRequest("雾港的共享重量是多少")
    plan = focus_question(_planner().plan(request), request)
    assert plan.request.allowed_entity_ids == {"axe"}
    assert plan.request.filters == StructuredFilters(stat_field="weight")
    assert plan.mention_matches[0]["span"] == [0, 2]


@pytest.mark.parametrize("query", [
    "雾港这枚护符的共享重量小于1", "雾港这件护符重量是多少",
])
@pytest.mark.parametrize("collision", [
    ("another", "talisman", "雾港护符"), ("also", "talisman", "雾港"),
])
def test_multiple_formal_owners_never_select_the_first(query, collision):
    plan = _planner(collision).plan(query)
    assert plan.is_ambiguous and not plan.diagnostics.get("condition_subject_ids")


@pytest.mark.parametrize("query", [
    "无名这枚护符的重量小于1", "海蓝链坠这件护符的重量比雾港护符轻吗",
    "雾港护符的共享重量大于1，海蓝链坠重量低于3",
    "雾港的共享重量大于1，晴空之剑重量低于3", "晴空之剑的共享重量大于1，雾港重量低于3",
    "雾港护符和海蓝链坠的共享重量是多少", "雾港和晴空之剑的共享重量是多少",
    "晴空之剑的共享重量比雾港轻吗", "晴空之剑的共享重量低于1的武器",
    "雾港和短剑的共享重量小于3", "雾港和不存在的共享重量小于1",
    "雾港这枚护符和海蓝链坠的共享重量小于3", "雾港护符和海蓝链坠这件护符的共享重量小于3",
    "晴空之剑的共享重量大于1且PvP不带出血", "雾港护符的非共享重量小于1", "Clear Sky Blade non-shared weight < 3",
])
def test_uncertain_names_and_separate_conditions_need_clarification(query):
    plan = _planner().plan(query)
    assert plan.is_ambiguous and not plan.diagnostics.get("condition_subject_ids")


@pytest.mark.parametrize("query", ["共享重量之刃重量低于5", "Shared Weight Blade weight < 5"])
def test_context_words_inside_an_official_title_are_literal(query):
    plan = _planner().plan(query)
    assert plan.stat_context == "any" and plan.diagnostics["condition_subject_ids"] == ["literal"]


def test_category_list_does_not_require_a_named_owner():
    plan = _planner().plan("短剑和大剑的共享重量小于10")
    assert not plan.is_ambiguous and not plan.diagnostics.get("condition_subject_ids")
    assert plan.stat_context == "shared" and plan.entity_types == ("weapon",)
    assert plan.diagnostics["query_conditions"]["branches"][0][0]["field"] == "weight"


@pytest.mark.parametrize("query", ["雾港这枚护符的共享重量是多少", "雾港护符的共享重量", "Mist Harbour Charm shared weight"])
def test_field_only_filter_intersects_names_and_respects_opt_out(query):
    planner = _planner()
    field = StructuredFilters(stat_field="weight")
    for scope, expected in ((None, {"ring"}), ({"blue"}, set()), ({"blue", "ring"}, {"ring"})):
        allowed = frozenset(scope) if scope else None
        request = SearchRequest(query, filters=field, allowed_entity_ids=allowed)
        plan = planner.plan(request)
        assert plan.request.filters == field and plan.request.allowed_entity_ids == expected
    unrestricted = planner.plan(SearchRequest(query, filters=field, ignored_conditions=("question",)))
    assert unrestricted.request.filters == field and unrestricted.request.allowed_entity_ids is None


def test_opt_out_and_retraction_do_not_drop_other_constraints():
    planner = _planner()
    query = "雾港这枚护符的共享重量小于2"
    normal = planner.plan(query)
    chips = normal.diagnostics["query_conditions"]["applied"]
    bound, = [c["id"] for c in chips if c["id"].startswith("condition:")]
    conflict = planner.plan(SearchRequest(query, stat_context="pvp"))
    assert conflict.is_ambiguous
    omitted = planner.plan(SearchRequest(query, stat_context="pvp", ignored_conditions=("context",)))
    assert not omitted.is_ambiguous and omitted.stat_context == "pvp"
    assert omitted.diagnostics["condition_subject_ids"] == ["ring"]
    assert [c["id"] for c in omitted.diagnostics["query_conditions"]["applied"]] == [bound]
    no_bound = planner.plan(SearchRequest(query, ignored_conditions=(bound,)))
    assert no_bound.stat_context == "shared" and not no_bound.diagnostics["query_conditions"]["branches"]
    no_question = planner.plan(SearchRequest(query, ignored_conditions=("question",)))
    assert no_question.diagnostics["condition_subject_ids"] == ["ring"]
    assert no_question.diagnostics["query_conditions"]["branches"] == normal.diagnostics["query_conditions"]["branches"]
    separate = planner.plan(SearchRequest("雾港护符的共享重量大于1，海蓝链坠重量低于3", ignored_conditions=("question",)))
    assert separate.is_ambiguous and not separate.diagnostics.get("condition_subject_ids")
    literal = planner.plan(SearchRequest(query, automatic_conditions=False))
    assert literal.stat_context == "any" and not literal.diagnostics["query_conditions"]["applied"]
    assert not literal.diagnostics.get("condition_subject_ids")
    assert _planner(guide=True).plan(query).stat_context == "any"


def test_manual_numeric_and_catalogue_scope_are_preserved():
    request = SearchRequest("雾港这枚护符的共享重量是多少", allowed_entity_ids=frozenset({"blue"}),
                            numeric_conditions=(NumericPredicate("weight", "lt", 1),), content_scope="dlc")
    plan = _planner().plan(request)
    assert plan.diagnostics["condition_subject_ids"] == ["ring"]
    assert plan.request.numeric_conditions == request.numeric_conditions
    assert plan.request.allowed_entity_ids == {"blue"} and plan.request.content_scope == "dlc"


@pytest.mark.parametrize("ignored", [(), ("context",)])
@pytest.mark.parametrize(("query", "options", "owner", "description"), [
    ("晴空之剑的共享重量是多少", dict(manual_weapon_types=(1, 3), allowed_entity_ids={"sword", "axe"}), "sword", "重量"),
    ("雾港这枚护符的重量是多少", dict(filters=StructuredFilters(stat_field="weight"),
                            allowed_entity_ids={"ring", "blue"}), "ring", "重量"),
    ("雾港护符的重量是多少", dict(filters=StructuredFilters(stat_field="weight"),
                           allowed_entity_ids={"ring", "blue"}), "ring", "重量"),
    ("Mist Harbour Charm shared weight?", dict(filters=StructuredFilters(stat_field="weight"),
                                               allowed_entity_ids={"ring", "blue"}), "ring", "weight"),
])
def test_named_weight_is_reversible_with_manual_choices(ask, ignored, query, options, owner, description):
    selected = ask(query, ignored_conditions=ignored, **options)
    assert not selected.stopped and selected.plan.request.allowed_entity_ids == {owner}
    assert selected.conditions["description"] == description
    assert selected.conditions["question"]["kind"] == "subject"
    assert selected.conditions["question"]["goals"] == ["detail"]
    assert selected.conditions["question"]["subjects"] == [selected.plan.mention_matches[0]["normalized_text"]]
    released = ask(query, ignored_conditions=(*ignored, "question"), **options)
    assert not released.conditions.get("question")
    assert released.plan.request.allowed_entity_ids == options["allowed_entity_ids"]
    assert released.plan.request.manual_weapon_types == selected.plan.request.manual_weapon_types
    assert released.plan.request.filters == selected.plan.request.filters
    assert released.plan.stat_context == selected.plan.stat_context


def test_empty_manual_intersection_can_still_release_the_named_owner(ask):
    query = "晴空之剑的共享重量是多少"
    opts = dict(manual_weapon_types=(3,), allowed_entity_ids={"axe"})
    empty = ask(query, **opts)
    assert empty.stopped and empty.plan.request.allowed_entity_ids == set()
    assert empty.conditions["question"]["kind"] == "subject"
    assert ask(query, ignored_conditions=("question",), **opts).plan.request.allowed_entity_ids == {"axe"}


def test_manual_weight_field_alone_cannot_create_an_automatic_subject(ask):
    options = dict(filters=StructuredFilters(stat_field="weight"), allowed_entity_ids={"ring", "blue"})
    for query, automatic in (("雾港护符", True), ("雾港护符的重量是多少", False)):
        result = ask(query, automatic_conditions=automatic, **options)
        assert result.plan.request.allowed_entity_ids == {"ring", "blue"}
        assert not result.conditions.get("question")


@pytest.mark.parametrize("query", [
    "请问，雾港护符的共享重量是多少？", "请问，雾港这件护符的共享重量是多少？", "雾港护符的共享重量，是多少？",
    "请问，雾港护符的共享重量", "请问雾港护符的共享重量", "请问，雾港这枚护符的共享重量",
])
def test_polite_prefix_and_separator_do_not_create_an_extra_owner(ask, query):
    result = ask(query)
    assert not result.stopped and result.plan.request.allowed_entity_ids == {"ring"}
    assert result.conditions["description"] == "重量" and result.conditions["question"]["subjects"] == ["雾港护符"]
    assert result.conditions["question"]["goals"] == ["detail"]
    assert ask(query, ignored_conditions=("question",)).plan.request.allowed_entity_ids is None


@pytest.mark.parametrize("query", [
    "雾港护符的共享重量是多少，它的效果呢？", "雾港护符怎么获得？它的共享重量是多少？",
    "雾港护符的共享重量是多少，还想知道它怎么获得", "Mist Harbour Charm shared weight, how to get it?",
    "请问雾港护符的共享重量是多少，它的效果呢？",
])
def test_same_subject_follow_up_does_not_claim_a_weight_only_question(ask, query):
    result = ask(query)
    assert not result.stopped and result.plan.request.allowed_entity_ids == {"ring"}
    assert result.conditions["question"]["kind"] == "subject"
    assert result.conditions["description"] not in {"重量", "weight"}


@pytest.mark.parametrize("query", [
    "晴空之剑的共享重量是多少，雾港呢？", "晴空之剑的共享重量是多少，海蓝链坠呢？",
    "雾港，晴空之剑怎么获得？它的共享重量是多少？",
    "晴空之剑的共享重量是多少，它比雾港轻吗？", "晴空之剑的共享重量是多少，它和雾港怎么获得？",
    "请问，雾港和晴空之剑的共享重量是多少？", "雾港护符的非 共享重量是多少", "雾港护符的不 共享重量小于3",
    "不查雾港护符的共享重量", "排除晴空之剑的共享重量",
    "Mist Harbour Charm non shared weight", "Mist Harbour Charm non‑shared weight",
    "Mist Harbour Charm unshared weight",
])
def test_shared_weight_does_not_assume_one_owner_or_an_affirmative_context(ask, query):
    result = ask(query)
    assert result.stopped == "conditions" and result.conditions["issues"]


@pytest.mark.parametrize("scope", [{"catalog_regions": ("island",)}, {"catalog_acquisition_types": ("drop",)}])
def test_only_resolved_catalogue_selections_intersect_named_weight_bounds(ask, scope):
    query = "晴空之剑的共享重量不超过3"
    opts = dict(**scope, allowed_entity_ids={"sword", "blue"})
    result = ask(query, **opts)
    assert not result.stopped and set(result.configurations.rows) == {"sword"}
    assert result.conditions["applied"][0]["id"] == "equipment:subject"
    released = ask(query, ignored_conditions=("equipment:subject",), **opts)
    assert set(released.configurations.rows) == opts["allowed_entity_ids"]
    assert released.conditions["branches"] == result.conditions["branches"]
    assert released.plan.request.catalog_regions == result.plan.request.catalog_regions
    assert released.plan.request.catalog_acquisition_types == result.plan.request.catalog_acquisition_types
    excluded = ask(query, allowed_entity_ids={"blue"}, **scope)
    assert excluded.stopped and excluded.plan.request.allowed_entity_ids == set()
    unresolved = ask(query, **scope)
    assert unresolved.stopped and unresolved.conditions["issues"]
    detail = "晴空之剑的共享重量是多少"
    assert ask(detail, **opts).plan.request.allowed_entity_ids == {"sword"}
    unavailable = ask(detail, **scope)
    assert unavailable.stopped and unavailable.conditions["issues"] and unavailable.conditions["issues_en"]


def test_manual_relation_on_a_detail_requires_joint_proof_and_a_single_owner(ask):
    query = "晴空之剑的共享重量是多少"
    filters = StructuredFilters(theme="fire", relation="actual_fire_damage")
    verified = ask(query, filters=filters)
    assert not verified.stopped and not verified.plan.relationship_enabled
    assert verified.plan.request.allowed_entity_ids == {"sword"}
    assert verified.conditions["question"]["kind"] == "subject"
    for tail in ("，海蓝链坠呢？", "，它比雾港轻吗？"):
        conflicting = ask(query + tail, filters=filters)
        assert conflicting.stopped == "conditions" and conflicting.conditions["issues"]
    missing = ask(query, filters=StructuredFilters(theme="fire", relation="unknown_relation"))
    assert missing.stopped and not missing.plan.request.allowed_entity_ids
    assert missing.conditions["issues"] and missing.conditions["issues_en"]


@pytest.mark.parametrize("field", ["共享重量", "重量"])
def test_theme_relation_cannot_substitute_a_lighter_item_for_the_requested_owner(ask, field):
    filters = StructuredFilters(theme="fire", relation="actual_fire_damage")
    options = dict(filters=filters, allowed_entity_ids={"sword", "axe"})
    heavy = f"雾港的{field}低于3"
    miss = ask(heavy, **options)
    assert miss.stopped and not miss.plan.request.allowed_entity_ids
    assert miss.conditions["equipment_subjects"] == ["雾港"]
    hit = ask(f"晴空之剑的{field}低于3", **options)
    assert not hit.stopped and not hit.plan.relationship_enabled
    assert set(hit.configurations.rows) == hit.plan.request.allowed_entity_ids == {"sword"}
    assert hit.plan.request.filters == filters
    released = ask(heavy, ignored_conditions=("equipment:subject",), **options)
    assert not released.stopped and set(released.configurations.rows) == {"sword"}
    assert released.plan.request.filters == filters and released.plan.stat_context == hit.plan.stat_context


def test_two_facts_on_the_same_item_are_not_a_combined_match(ask):
    result = ask("海蓝链坠的共享重量低于3", filters=StructuredFilters(theme="fire", relation="fire_spell"))
    assert result.stopped == "conditions" and not result.plan.request.allowed_entity_ids
    assert result.conditions["issues"] and result.conditions["issues_en"]


@pytest.mark.parametrize("filters", [
    StructuredFilters(theme="fire", relation="unknown_relation"), StructuredFilters(relation="related_to"),
])
def test_missing_joint_theme_and_relation_evidence_stops_before_ranked_search(ask, filters):
    result = ask("雾港这枚护符的共享重量低于3", filters=filters)
    assert result.stopped == "conditions" and not result.plan.request.allowed_entity_ids
    assert result.conditions["issues"] and result.conditions["issues_en"]
    assert result.conditions["equipment_subjects"] == ["雾港护符"]


@pytest.mark.private_current
def test_current_weight_bound_never_substitutes_other_gear():
    root = os.environ.get("ELDEN_RAG_MAP_TEST_ROOT")
    if not root:
        pytest.skip("requires paired local vanilla indexes")
    with (
        ReadOnlyRepository.open_current(Path(root) / "rag") as rag,
        DetailReadOnlyRepository.open_current(Path(root) / "detail") as detail,
        SearchService(rag, quest_enabled=True, quest_search_enabled=True, quest_projection_repository=detail) as service,
    ):
        assert detail.manifest["rag_baseline"]["database_sha256"] == rag.manifest["database_sha256"]
        for query in ("大壶众武护符的共享重量小于1.5", "夜与火之剑的共享重量小于1且不带出血"):
            empty = service.search(SearchRequest(query))
            assert empty.status == "no_results" and not (empty.total or empty.groups or empty.weak_results)
        for query in ("黑刀和夜与火之剑的共享重量是多少", "黑刀和钩爪的共享重量是多少",
                      "黑刀的共享重量大于1，夜与火之剑的重量小于5", "黑刀和钩爪的共享重量小于3",
                      "大壶众武护符的非共享重量小于1.5"):
            unclear = service.search(SearchRequest(query))
            assert unclear.status == "ambiguous" and not (unclear.total or unclear.groups or unclear.weak_results)
        for query, owner, weight in (
            ("大壶众武这件护符的共享重量不超过1.5", "er:accessory:1032", 1.5),
            ("请问大壶众武这件护符的共享重量是多少", "er:accessory:1032", 1.5),
            ("双头剑这枚护符的共享重量是多少", "er:accessory:2120", 0.7),
            ("大壶众武护符和绿龟护符的共享重量小于1", "er:accessory:1150", 0.7),
        ):
            response = service.search(SearchRequest(query))
            assert response.status == "ok" and response.total == 1
            row, = [r for group in response.groups for r in group.results]
            assert row.entity_id == owner
            assert any(e.entity_id == owner and e.evidence_type == "stat" and e.source_refs
                       and e.structured_fact["context"] == "shared" and e.structured_fact["weight"] == weight
                       for e in row.evidence)

        query = "大壶众武这枚护符的共享重量小于1.5"
        detail_query = SearchRequest("大壶众武这枚护符的共享重量是多少", filters=StructuredFilters(stat_field="weight"))
        named_detail = service.search(detail_query)
        assert named_detail.total == 1 and named_detail.ordered_result_ids[0] == "er:accessory:1032"
        empty = service.search(SearchRequest(query))
        assert empty.status == "no_results"
        bound, = [c["id"] for c in empty.query_conditions["applied"] if c["id"].startswith("condition:")]
        named = service.search(SearchRequest(query, ignored_conditions=(bound,)))
        assert named.total == 1 and named.ordered_result_ids[0] == "er:accessory:1032"
        released = service.search(SearchRequest(query, ignored_conditions=("equipment:subject",)))
        assert released.groups and "er:accessory:1032" not in released.ordered_result_ids
        assert [c["id"] for c in released.query_conditions["applied"]] == [bound, "context"]
        for group in released.groups:
            for row in group.results:
                assert row.matching_configurations and all(
                    c["entity_id"] == row.entity_id and c["context"] == "shared" and c["values"]["weight"] < 1.5
                    for c in row.matching_configurations
                )
