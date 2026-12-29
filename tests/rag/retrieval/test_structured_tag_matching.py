"""Tag aliases describe facts. Region and location aliases describe requests."""
from __future__ import annotations

from types import SimpleNamespace

import pytest

from elden_rag.application.search_planning import prepare_query
from elden_rag.application.search_timing import SearchTiming
from elden_rag.retrieval import QueryPlanner, SearchRequest, StructuredRetriever


@pytest.fixture
def channel() -> StructuredRetriever:
    tags = (
        ("torch", "灰烬灯笼", "fire", "fire_throwable"),
        ("oath", "守夜誓约", "black_flame", "fire_spell"),
        ("stone", "琉璃碎石", "magma", "actual_fire_damage"),
        ("rift", "裂谷圣印", "frenzied_flame", "fire_spell"),
    )
    entities = tuple(
        dict(entity_id=eid, name_zh=name, entity_type="item", is_dlc=int(eid == "rift"))
        for eid, name, _, _ in tags
    )
    facts = tuple(
        dict(entity_id=eid, fact_id="tag:" + eid, fact_type="theme_tag", include_in_build=True,
             theme="fire", subtype=subtype, relation=relation, evidence="古老的纹样")
        for eid, _, subtype, relation in tags
    )
    routes = (
        dict(entity_id="torch", acquisition_id="church", region="Limgrave",
             location="Church of Ash", acquisition_type="pickup"),
        dict(entity_id="stone", acquisition_id="tower", region="Caelid",
             location="Ash Tower", acquisition_type="merchant"),
        dict(entity_id="oath", acquisition_id="unknown", region=None, location=None, acquisition_type="pickup"),
    )
    return StructuredRetriever(SimpleNamespace(
        build_id="tag-check", iter_entities=lambda: iter(entities), iter_alias_records=lambda: iter(()),
        iter_facts=lambda: iter(facts), iter_stats=lambda: iter(()), iter_acquisitions=lambda: iter(routes),
    ), use_prepared=False)


def _tags(channel: StructuredRetriever, query: str, **options) -> dict[str, set[str]]:
    results = channel.retrieve(SearchRequest(query, **options))
    return {row.entity_id: hits for row in results
            if (hits := {field for field in row.matched_fields if field.startswith("theme")})}


@pytest.mark.parametrize("query", ["灰烬灯笼要怎样获得", "冰冷 灰烬灯笼", "firefighter 灰烬灯笼", "flameless 守夜誓约"])
def test_recalled_owner_cannot_prove_its_own_tags(channel: StructuredRetriever, query: str) -> None:
    assert not _tags(channel, query)


@pytest.mark.parametrize(("query", "owner"), [
    ("黑炎", "oath"), ("黑焰系列", "oath"), ("BLACK FLAME items", "oath"),
    ("black_flame", "oath"), ("lava", "stone"), ("岩浆", "stone"),
    ("癫火", "rift"), ("Frenzied Flame", "rift"),
])
def test_subtype_cues_work_even_without_the_alias_in_indexed_text(
    channel: StructuredRetriever, query: str, owner: str,
) -> None:
    assert _tags(channel, query) == {owner: {"theme.subtype"}}


@pytest.mark.parametrize("query", ["fire", "火焰", "Flame"])
def test_family_is_not_a_relation_or_a_specific_subtype(channel: StructuredRetriever, query: str) -> None:
    assert _tags(channel, query) == {
        "torch": {"theme", "theme.subtype"}, "oath": {"theme"}, "stone": {"theme"}, "rift": {"theme"},
    }


@pytest.mark.parametrize(("filters", "owners"), [
    ({"theme": "black_flame"}, {"oath"}), ({"theme": "黑焰"}, {"oath"}),
    ({"theme": "ice"}, set()), ({"subtype": "fire"}, {"torch"}),
    ({"subtype": "frenzied flame"}, {"rift"}), ({"subtype": "黑炎"}, {"oath"}),
    ({"relation": "fire_spell"}, {"oath", "rift"}), ({"relation": "火焰投掷物"}, {"torch"}),
    ({"relation": "fire"}, set()), ({"theme": "fire", "relation": "火属性伤害"}, {"stone"}),
    ({"theme": "fire", "subtype": "黑焰", "relation": "fire_spell"}, {"oath"}),
    ({"theme": "magma", "relation": "fire_spell"}, set()),
])
def test_filters_intersect_on_one_fact_even_when_query_has_no_cue(
    channel: StructuredRetriever, filters: dict[str, str], owners: set[str],
) -> None:
    assert set(_tags(channel, "古老的纹样", filters=filters)) == owners


def test_result_class_is_not_itself_a_tag_and_scope_still_applies(channel: StructuredRetriever) -> None:
    assert _tags(channel, "灰烬灯笼", entity_types=("item",), filters={"subtype": "item"}) == {}
    assert _tags(channel, "远古", entity_types=("item",), filters={"theme": "magma", "subtype": "item"}) == {
        "stone": {"theme.subtype"},
    }
    assert not _tags(channel, "癫火", content_scope="base")
    assert not _tags(channel, "lava", stat_context="pvp")
    assert not _tags(channel, "熔岩", allowed_entity_ids=frozenset({"torch"}))


@pytest.mark.parametrize(("filters", "expected"), [
    ({"region": "宁姆格福", "location": "教堂"}, {"torch"}),
    ({"region": "Caelid", "location": "塔", "acquisition_type": "merchant"}, {"stone"}),
    ({"location": "教堂"}, {"torch"}), ({"location": "tower"}, {"stone"}),
    ({"region": "盖利德", "location": "教堂"}, set()),
    ({"region": "宁姆格福", "acquisition_type": "merchant"}, set()),
])
def test_region_and_site_aliases_are_checked_against_the_same_route(
    channel: StructuredRetriever, filters: dict[str, str], expected: set[str],
) -> None:
    results = channel.retrieve(SearchRequest("物品", filters=filters))
    assert {row.entity_id for row in results} == expected
    for row in results:
        assert "acquisition.location" in row.matched_fields


@pytest.mark.parametrize(("query", "options", "stat"), [
    ("癫火主题", {}, None), ("癫火主题", {"content_scope": "base"}, "status_buildup.madness"),
    ("癫火主题", {"filters": {"stat_field": "status_buildup.madness"}}, "status_buildup.madness"),
    ("癫火类武器的发狂积累", {}, "status_buildup.madness"),
    ("癫火积累", {}, "status_buildup.madness"), ("癫火", {}, "status_buildup.madness"),
])
def test_only_source_backed_family_names_can_disambiguate_inferred_status_fields(
    channel: StructuredRetriever, query: str, options: dict, stat: str | None,
) -> None:
    prepared = prepare_query(
        SearchRequest(query, **options), planner=QueryPlanner(), detail=None, retrievers={"structured": channel},
        player_results_enabled=True, timing=SearchTiming(False),
    )
    assert prepared.plan.filters.stat_field == stat
    assert prepared.plan.request.filters.stat_field == stat
