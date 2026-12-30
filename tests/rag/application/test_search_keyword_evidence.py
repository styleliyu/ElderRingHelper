"""A separated geographic clue or element must be proven on the same visible owner."""
from copy import deepcopy
from dataclasses import replace
from types import SimpleNamespace
from unittest.mock import Mock

import pytest

from .test_description_acquisition import Page, _sample
from .test_legendary_lookup import mount


def _page(name="海鸥的羽饰", query="宁姆格福 海鸥 羽饰"):
    entity, chunk, route = _sample(37, suffix="")
    entity["name_zh"] = chunk["title"] = name
    chunk["text"] = name + "\n\n" + entity["description"]
    route.update(region="Limgrave", location="Limgrave :: Pendant 37 - Sample coastline")
    page = Page((entity, chunk, route), query=query)
    for reader in page.repository, page.detail:
        reader.manifest["active_build_id"] = reader.build_id
    page.response.query_plan["intent"] = "multi_keyword"
    page.structured = SimpleNamespace(repository=page.repository)
    return page


def _attach(page, **options):
    from elden_rag.application.search_keyword_evidence import attach_keyword_evidence

    attach_keyword_evidence(page.response, replace(page.request, **options), page.repository, page.detail,
                            page.entities, structured=page.structured, dataset="eldenring")
    return [e for e in page.rows[0].evidence if e.evidence_type != "chunk"]


@pytest.mark.parametrize("query", ["宁姆格福 海鸥 羽饰", "海鸥的羽饰 宁姆格福", "Limgrave 海鸥 羽饰"])
def test_verified_region_and_title_keep_exact_owner_and_only_one_route(query):
    page = _page(query=query)
    evidence, = _attach(page)
    assert evidence.structured_fact["region"] == "Limgrave"
    assert evidence.entity_id == page.rows[0].entity_id
    assert evidence.publicly_releasable is False
    assert _attach(page) == [evidence]
    assert len(page.rows[0].evidence) == 2


@pytest.mark.parametrize("query", [
    "宁姆格福 海鸥", "不是宁姆格福 海鸥 羽饰", "宁姆格福 海鸥 羽饰 夜间", "宁姆格福 盖利德 海鸥 羽饰",
    "宁姆格福 羽饰 海鸥", "宁姆 海鸥 羽饰", "宁姆格福 其他 羽饰", "海鸥 羽饰",
])
def test_partial_name_extra_clause_or_negation_does_not_attach_geography(query):
    page = _page(query=query)
    assert not _attach(page)
    page.repository.acquisitions_for_entities.assert_not_called()


@pytest.mark.parametrize("reason", [
    "pending", "wrong_side", "other_build", "other_item", "cross_library", "withdrawn", "public", "overlay",
    "unknown_role", "other_source", "no_member", "during_read", "closed", "moved", "weak",
])
def test_local_keyword_join_rejects_stale_or_unreviewed_routes(reason):
    page = _page()
    eid = page.rows[0].entity_id
    other = page.detail_paths[eid][0]
    if reason == "pending":
        for row in (page.search_paths[eid][0], other):
            row["verification_status"] = "pending_region"
    elif reason == "wrong_side":
        other["region"] = "Caelid"
    elif reason == "other_build":
        other["build_id"] = "rag"
    elif reason == "other_item":
        other["entity_id"] = "different"
    elif reason == "cross_library":
        page.detail.manifest["dataset_id"] = "other"
    elif reason == "withdrawn":
        page.detail.manifest["rag_baseline"]["withdrawn"] = True
    elif reason == "public":
        page.repository.public_only = True
    elif reason == "overlay":
        page.detail._overlay_mode = True
    elif reason == "unknown_role":
        other["uses"] = ["unknown"]
    elif reason == "other_source":
        other["source_refs"][0]["revision"] = "sha256:" + "a" * 64
    elif reason == "no_member":
        page.rows[0].variants[:] = [{"entity_id": "elsewhere"}]
    elif reason == "during_read":
        def changed(_):
            page.repository.manifest["withdrawn"] = True
            return page.detail_paths
        page.detail.acquisitions_for_entities.side_effect = changed
    elif reason == "closed":
        page.detail._closed = True
    elif reason == "moved":
        page.detail.manifest["active_build_id"] = "old"
    elif reason == "weak":
        page.response.weak_results = page.rows
        page.response.groups = []
    assert not _attach(page)


@pytest.mark.parametrize("options", [
    {"allow_local_descriptions": False}, {"allowed_entity_ids": frozenset()}, {"automatic_conditions": False},
    {"ignored_conditions": ("question",)}, {"content_scope": "dlc"}, {"entity_types": ("weapon",)},
])
def test_manual_scope_controls_access_before_fetching_the_route(options):
    page = _page()
    assert not _attach(page, **options)
    page.repository.acquisitions_for_entities.assert_not_called()


def _spell(query):
    page = _page(name="金焰", query=query)
    eid = page.rows[0].entity_id
    ref = dict(source_id="local_game_zh_text", kind="fact", revision="sha256:" + "e" * 64,
               game_version="1.17.1", usage_restrictions="local", license="test")
    for entity in (page.entities[eid], page.display[eid]):
        entity.update(entity_type="incantation", source_refs=[deepcopy(ref)])
    page.rows[0].entity_type = "incantation"
    payload = dict(tag_id="theme-1", entity_id=eid, theme="fire", subtype="fire", relation="fire_spell",
                   basis="game_text", evidence="金焰", include_in_build=True, source_refs=[ref])
    tag = dict(payload, fact_id="theme-1", fact_type="theme_tag", build_id="rag", include_in_build=1, payload=payload)
    page.repository.facts_for_entities = Mock(return_value={eid: [tag]})
    page.detail.facts_for_entities = Mock(return_value={eid: [dict(deepcopy(tag), build_id="detail")]})
    page.structured.matching_theme_facts = Mock(return_value=(deepcopy(tag),))
    return page, tag


@pytest.mark.parametrize("query, valid", [
    ("金焰 火属性 祷告", True), ("火属性 金焰", True), ("金焰 祷告", False),
    ("金焰 非火属性 祷告", False), ("金焰 火属性攻击 祷告", False), ("金焰 火属性 魔法", False),
    ("另一个 火属性 祷告", False), ("金焰 火属性 祷告 黑夜", False),
])
def test_spell_theme_needs_an_explicit_clue_and_current_title(query, valid):
    page, _ = _spell(query)
    matches = _attach(page)
    assert bool(matches) is valid
    if valid:
        assert matches[0].structured_fact["relation"] == "fire_spell"
        assert "source_refs" not in matches[0].structured_fact


@pytest.mark.parametrize("reason", ["withdrawn", "payload", "index", "source", "stale", "permission", "cross"])
def test_theme_join_rechecks_the_payload_index_and_mounted_edition(reason):
    page, tag = _spell("金焰 火属性 祷告")
    if reason == "withdrawn":
        tag["revoked"] = True
    elif reason == "payload":
        tag["payload"]["entity_id"] = "other"
    elif reason == "index":
        page.structured.matching_theme_facts.return_value[0]["fact_id"] = "other"
    elif reason == "source":
        tag["source_refs"][0]["withdrawn"] = True
    elif reason == "stale":
        page.detail.facts_for_entities.return_value[tag["entity_id"]][0]["build_id"] = "rag"
    elif reason == "permission":
        page.detail.public_only = True
    elif reason == "cross":
        tag["entity_id"] = "mismatched"
    assert not _attach(page)


def _weapon(mount, query):
    page = _page(name="合成品1", query=query)
    page.repository, page.detail, page.structured = mount, mount.detail, mount.structured
    page.entities = mount.entities
    page.response.build_id = mount.build_id
    row = page.rows[0]
    row.entity_id = row.group_id = row.variants[0]["entity_id"] = "blade"
    row.entity_type = page.response.groups[0].name = "weapon"
    row.evidence.clear()
    mount.acquisitions_for_entities = mount.detail.acquisitions_for_entities = Mock(return_value={})
    mount.detail.facts_for_entities = lambda ids: {
        eid: [dict(deepcopy(tag), build_id=mount.detail.build_id) for tag in mount.tags[eid]] for eid in ids
    }
    return page


@pytest.mark.parametrize("query, allowed, expected", [
    ("合成品1 火焰伤害", False, True),
    ("合成品1 传奇武器", True, False),
    ("合成品1 传奇武器 火焰伤害", True, True),
    ("合成品1 传奇武器 火焰伤害", False, False),
    ("合成品1 不是传奇武器 火焰伤害", True, False),
    ("合成品1 传奇武器 没有火焰伤害", True, False),
])
def test_legendary_keyword_requires_the_topic_permission_before_reading_members(mount, query, allowed, expected):
    page = _weapon(mount, query)
    mount.get_entities_many = Mock(wraps=mount.get_entities_many)
    evidence = _attach(page, allow_original_topics=allowed)
    if not allowed:
        mount.get_entities_many.assert_not_called()
    assert [e.evidence_id for e in evidence] == (["tag-blade"] if expected else [])


@pytest.mark.parametrize("fault", ["wrong_base", "lost_permission", "no_longer_bound", "swapped_channel"])
def test_weapon_keywords_recheck_permissions_and_origin_during_the_join(mount, fault):
    page = _weapon(mount, "合成品1 传奇武器 火焰伤害")
    original = mount.detail.facts_for_entities

    def change(ids):
        facts = original(ids)
        if fault == "wrong_base":
            mount.stats["blade"][0]["damage_types"]["fire"] = 0
        elif fault == "lost_permission":
            mount.detail.manifest["options"]["entry_content"]["revoked"] = True
        elif fault == "no_longer_bound":
            mount.detail.manifest["options"]["entry_content"]["version"] = "stale"
        else:
            mount.structured.repository = SimpleNamespace()
        return facts

    mount.detail.facts_for_entities = change
    assert not _attach(page, allow_original_topics=True)
