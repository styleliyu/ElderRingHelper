"""Chapter links require a page-local match against the same mounted reader."""
from copy import deepcopy
from dataclasses import replace
from pathlib import Path
from types import SimpleNamespace
from unittest.mock import Mock

import pytest
from fastapi import Request

from elden_rag.application.article_intents import focus_character_request, numbered_quest, relationship_candidates
from elden_rag.application.related_candidates import quest_projection_candidates
from elden_rag.config import Profile
from elden_rag.domain.p0 import NumericStat
from elden_rag.domain.search import EvidenceView, ResultGroup, ResultPreview, ResultView, SearchResponse
from elden_rag.interfaces.search_destinations import numbered_quest_enabled, player_destinations
from elden_rag.retrieval.base import SearchRequest
from elden_rag.retrieval.mention import MentionMatch
from elden_rag.retrieval.planner import QueryPlanner
from elden_rag.retrieval.query import normalize_user_query
from elden_rag.retrieval.question_intent import analyze_question
from elden_rag.storage.overlay import file_identity
from elden_rag.storage.topic_remembrances import _REGULATION


OWNER = "demo:person:1"
MEMBER = "demo:person:2"
FOLLOWER = "demo:person:3"
WEAPON = "demo:weapon:4"
REF = {"source_id": "reviewed_notes", "revision": "v2", "kind": "fact"}
EDGE = {
    "build_id": "search", "relationship_id": "edge:1", "directionality": "directed",
    "source_entity_id": FOLLOWER, "target_entity_id": OWNER, "relationship_type": "serves",
    "certainty": "confirmed", "assertion_type": "direct_fact", "evidence": ["seen"], "source_refs": [REF],
}
ROUTE = {
    "acquisition_id": "route:1", "entity_id": WEAPON, "acquisition_type": "boss_reward",
    "location": "North Tower", "source_refs": [REF],
}


def _structured():
    def aliases(name, **_):
        return [{"entity_id": OWNER}, {"entity_id": MEMBER}] if name.casefold() in {"菈妮", "ranni"} else []

    repo = SimpleNamespace(build_id="search", find_alias_matches=aliases,
                           relations_for_entities=Mock(return_value={OWNER: [EDGE]}))
    return SimpleNamespace(
        repository=repo, entity_metadata=lambda eid: {
            "identity_id": "same" if eid in (OWNER, MEMBER) else eid, "entity_type": "character",
        },
        eligible_entity_ids=lambda r: frozenset([FOLLOWER]) if r.allowed_entity_ids is None else r.allowed_entity_ids,
    )


@pytest.mark.parametrize("query", ["菈妮的追随者", "菈妮的随从有哪些？", "Ranni’s followers", "followers of Ranni", "Who serves Ranni?"])
def test_followers_are_verified_in_one_batch_and_only_the_source_is_returned(query):
    index = _structured()
    request = SearchRequest(query)
    plan = focus_character_request(QueryPlanner().plan(request), request, index)
    assert plan.relationship_enabled
    assert plan.diagnostics["relation_scope"] == {"role": "followers", "subject_ids": (OWNER, MEMBER)}
    chip = plan.diagnostics["query_conditions"]["applied"][-1]
    assert chip == {"id": "question", "label": "直接追随关系", "label_en": "Direct followers"}
    retry = replace(request, ignored_conditions=(chip["id"],))
    fallback = QueryPlanner().plan(retry)
    assert focus_character_request(fallback, retry, index) is fallback
    hit, = relationship_candidates(plan, index)
    assert hit.entity_id == FOLLOWER and hit.evidence_ids == ("edge:1",)
    index.repository.relations_for_entities.assert_called_once_with((OWNER, MEMBER))
    limited = replace(request, allowed_entity_ids=frozenset([MEMBER]))
    assert not relationship_candidates(focus_character_request(plan, limited, index), index)


@pytest.mark.parametrize("patch", [
    {"relationship_type": "sibling_of"}, {"assertion_type": "plot_inference"}, {"certainty": "high"},
    {"directionality": "undirected"}, {"source_entity_id": OWNER, "target_entity_id": FOLLOWER},
    {"evidence": []}, {"source_refs": []}, {"build_id": "stale"}, {"target_entity_id": "stranger"},
])
def test_another_relationship_or_a_missing_source_cannot_prove_a_follower(patch):
    index = _structured()
    index.repository.relations_for_entities.return_value = {OWNER: [{**EDGE, **patch}]}
    request = SearchRequest("菈妮的追随者")
    plan = focus_character_request(QueryPlanner().plan(request), request, index)
    assert not relationship_candidates(plan, index)


@pytest.mark.parametrize(("chinese", "english", "role", "kind", "subject_is_source"), [
    ("菈妮追随谁", "Who does Ranni serve?", "allegiance", "serves", True),
    ("菈妮的父母是谁", "Who are Ranni’s parents?", "parents", "child_of", True),
    ("菈妮是谁的孩子", "Parents of Ranni", "parents", "child_of", True),
    ("菈妮的子女", "Children of Ranni", "children", "child_of", False),
    ("菈妮的孩子有哪些", "Ranni's children", "children", "child_of", False),
    ("菈妮的手足", "Ranni’s siblings", "siblings", "sibling_of", True),
    ("菈妮的兄弟姐妹", "Siblings of Ranni", "siblings", "sibling_of", False),
    ("菈妮的配偶", "Who was Ranni married to?", "spouses", "spouse_of", True),
    ("菈妮和谁结婚", "Ranni's spouses", "spouses", "spouse_of", False),
    ("菈妮的亲属", "Ranni’s family", "family", "child_of", True),
    ("菈妮的亲人", "Relatives of Ranni", "family", "child_of", False),
    ("菈妮的家人", "Ranni's family members", "family", "sibling_of", False),
])
def test_typed_relations_preserve_direction_sources_and_bilingual_retraction(
    chinese, english, role, kind, subject_is_source,
):
    source, target = (OWNER, FOLLOWER) if subject_is_source else (FOLLOWER, OWNER)
    direction = "symmetric" if kind in {"sibling_of", "spouse_of"} else "directed"
    edge = dict(EDGE, source_entity_id=source, target_entity_id=target, relationship_type=kind, directionality=direction)
    index = _structured()
    index.repository.relations_for_entities.return_value = {OWNER: [edge]}
    chips = []
    for text in (chinese, english):
        query = SearchRequest(text)
        original = QueryPlanner().plan(query)
        plan = focus_character_request(original, query, index)
        scope = plan.diagnostics["relation_scope"]
        assert scope == {"role": role, "subject_ids": (OWNER, MEMBER)}
        chips.append(plan.diagnostics["query_conditions"]["applied"][-1])
        ignored = replace(query, ignored_conditions=(chips[-1]["id"],))
        assert focus_character_request(original, ignored, index) is original
        assert focus_character_request(original, replace(query, automatic_conditions=False), index) is original
        hit, = relationship_candidates(plan, index)
        assert hit.entity_id == FOLLOWER and hit.evidence_ids == ("edge:1",)
        assert hit.diagnostics["relation_endpoints"] == (source, target)
        state, response = _state(), _response("relation")
        response.query_plan["diagnostics"]["relation_scope"] = scope
        response.groups[0].results[0].evidence[0].structured_fact = edge
        state.detail_projection_service.repository.relations_for_entities.return_value = {FOLLOWER: [edge]}
        projected = player_destinations(state, response, public=False)
        assert projected.groups[0].results[0].intent_section == "relationship_summary"
        assert "intent_section" not in player_destinations(state, response, public=True).model_dump_json()
    assert chips[0] == chips[1]
    assert chips[0]["id"] == "question" and chips[0]["label"] and chips[0]["label_en"].isascii()


@pytest.mark.parametrize(("text", "kind", "direction"), [
    ("菈妮的父母", "child_of", "directed"), ("菈妮的子女", "child_of", "symmetric"),
    ("菈妮的手足", "sibling_of", "directed"), ("菈妮的配偶", "same_identity", "symmetric"),
    ("菈妮的亲属", "key_event_co_participant", "symmetric"), ("菈妮的亲属", "serves", "directed"),
    ("菈妮的亲属", "same_identity", "symmetric"), ("菈妮效忠谁", "serves", "directed"),
])
def test_unrelated_edges_and_the_reverse_direction_are_not_evidence(text, kind, direction):
    index = _structured()
    index.repository.relations_for_entities.return_value = {
        OWNER: [dict(EDGE, relationship_type=kind, directionality=direction)]
    }
    request = SearchRequest(text)
    plan = focus_character_request(QueryPlanner().plan(request), request, index)
    assert plan.diagnostics["relation_scope"] and not relationship_candidates(plan, index)


def test_family_search_uses_one_hop_only_and_respects_boss_filters():
    index = _structured()
    index.entity_metadata = lambda eid: {
        "identity_id": "same" if eid in (OWNER, MEMBER) else eid,
        "entity_type": "boss" if eid == FOLLOWER else "character",
    }
    fact = dict(EDGE, relationship_type="sibling_of", directionality="symmetric")
    index.repository.relations_for_entities.return_value = {OWNER: [
        fact, dict(fact, source_entity_id=MEMBER, relationship_id="self"),
        dict(fact, target_entity_id="someone-else", relationship_id="second-hop"),
        dict(fact, certainty="high", assertion_type="plot_inference", relationship_id="inference"),
        dict(fact, evidence=[], relationship_id="unsupported"),
    ]}
    for types in [(), ("boss",), ("character",)]:
        req = SearchRequest("菈妮的亲属", entity_types=types)
        plan = focus_character_request(QueryPlanner().plan(req), req, index)
        results = relationship_candidates(plan, index)
        if types == ("character",):
            assert not results
        else:
            hit, = results
            assert hit.entity_id == FOLLOWER and hit.diagnostics["entity_type"] == "boss"
            assert hit.evidence_ids == ("edge:1",)
    assert index.repository.relations_for_entities.call_count == 3


@pytest.mark.parametrize("query", ["菈妮是谁的孩子？", "Whose child is Ranni?", "Ranni is whose child?"])
def test_child_question_returns_only_the_two_actual_endpoints_of_each_confirmed_fact(query):
    index = _structured()
    allowed = frozenset((OWNER, MEMBER, FOLLOWER))
    index.eligible_entity_ids = lambda request: allowed if request.allowed_entity_ids is None else request.allowed_entity_ids
    edge = dict(EDGE, source_entity_id=MEMBER, target_entity_id=FOLLOWER, relationship_type="child_of")
    index.repository.relations_for_entities.return_value = {MEMBER: [
        edge, dict(edge, relationship_id="inferred", assertion_type="plot_inference", certainty="high"),
        dict(edge, relationship_id="unrelated", relationship_type="serves"),
        dict(edge, relationship_id="unsourced", source_refs=[]),
    ]}
    request = SearchRequest(query)
    plan = focus_character_request(QueryPlanner().plan(request), request, index)
    hits = relationship_candidates(plan, index)
    assert {hit.entity_id for hit in hits} == {MEMBER, FOLLOWER}
    assert len(hits) == 2 and all(hit.evidence_ids == ("edge:1",) for hit in hits)
    assert all(hit.diagnostics["relation_endpoints"] == (MEMBER, FOLLOWER) for hit in hits)
    index.repository.relations_for_entities.assert_called_once()
    state, response = _state(), _response("relation")
    response.query_plan["diagnostics"].update(plan.diagnostics)
    result = response.groups[0].results[0]
    for hit in hits:
        result.entity_id = result.evidence[0].entity_id = hit.entity_id
        result.evidence[0].structured_fact = edge
        state.detail_projection_service.repository.relations_for_entities.return_value = {hit.entity_id: [edge]}
        assert player_destinations(state, response, public=False).groups[0].results[0].intent_section == "relationship_summary"
    limited = replace(request, allowed_entity_ids=frozenset([FOLLOWER]))
    selected = focus_character_request(QueryPlanner().plan(limited), limited, index)
    assert [hit.entity_id for hit in relationship_candidates(selected, index)] == [FOLLOWER]


@pytest.mark.parametrize(("text", "kind", "source", "target"), [
    ("菈妮的父母", "child_of", OWNER, FOLLOWER), ("Parents of Ranni", "child_of", OWNER, FOLLOWER),
    ("菈妮的亲属", "child_of", OWNER, FOLLOWER), ("Ranni's children", "child_of", FOLLOWER, OWNER),
    ("菈妮的追随者", "serves", FOLLOWER, OWNER), ("Who does Ranni serve?", "serves", OWNER, FOLLOWER),
])
def test_relative_lists_never_add_the_subject_even_when_every_endpoint_is_eligible(text, kind, source, target):
    index = _structured()
    index.eligible_entity_ids = lambda request: frozenset((OWNER, FOLLOWER))
    index.repository.relations_for_entities.return_value = {OWNER: [
        dict(EDGE, source_entity_id=source, target_entity_id=target, relationship_type=kind),
    ]}
    request = SearchRequest(text)
    plan = focus_character_request(QueryPlanner().plan(request), request, index)
    assert [hit.entity_id for hit in relationship_candidates(plan, index)] == [FOLLOWER]


@pytest.mark.parametrize("query", ["菈妮支线", "菈妮的支线任务", "Ranni's quest", "Ranni questline"])
def test_named_quest_restricts_results_to_the_known_identity(query):
    request = SearchRequest(query, allowed_entity_ids=frozenset([OWNER, FOLLOWER]))
    original = QueryPlanner().plan(request)
    plan = focus_character_request(original, request, _structured())
    assert not plan.relationship_enabled and plan.request.allowed_entity_ids == frozenset([OWNER])
    assert plan.original_query == original.original_query and plan.keywords[0].casefold() in {"菈妮", "ranni"}
    assert plan.diagnostics["query_conditions"]["applied"][-1]["label_en"] == "Character questline"
    assert focus_character_request(original, replace(request, automatic_conditions=False), _structured()) is original


@pytest.mark.parametrize(("query", "name", "order"), [
    ("米莉森支线第6步", "米莉森", 6), ("亚历山大任务第8步", "亚历山大", 8),
    ("米莉森的任务线第 ６ 步？", "米莉森", 6), ("菈妮的支线任务第 2 步", "菈妮", 2),
    ("Millicent quest step 6", "millicent", 6), ("Ranni's questline step #2?", "ranni", 2),
    ("Alexander’s quest line step 8", "alexander", 8),
])
def test_numbered_quests_only_use_verified_quest_hits_and_can_be_undone(query, name, order):
    request = SearchRequest(query)
    original = QueryPlanner().plan(request)
    index = _structured()
    index.repository.find_alias_matches = lambda q, **_: [{"entity_id": OWNER}] if q == name else []
    assert numbered_quest(request) == (name, order)
    plan = focus_character_request(original, request, index)
    assert plan.channels == () and plan.request.allowed_entity_ids == frozenset([OWNER])
    assert plan.diagnostics["questline_subject_ids"] == (OWNER,) and plan.diagnostics["quest_step_order"] == order
    chip = plan.diagnostics["query_conditions"]["applied"][-1]
    assert chip == {"id": "question", "label": f"支线第 {order} 步", "label_en": f"Quest step {order}"}
    for retry in (replace(request, ignored_conditions=("question",)), replace(request, automatic_conditions=False)):
        assert numbered_quest(retry) is None
        assert focus_character_request(original, retry, index) is original
    for limited in (replace(request, entity_types=("weapon",)), replace(request, allowed_entity_ids=frozenset())):
        assert focus_character_request(original, limited, index).request.allowed_entity_ids == frozenset()


def test_numbered_quests_do_not_expand_unknown_or_ambiguous_people():
    for text in ("菈妮", "菈妮支线", "菈妮第3步", "菈妮支线第2步分支", "Ranni phase 2", "Ranni quest step 6 rewards"):
        assert numbered_quest(SearchRequest(text)) is None
    index = _structured()
    index.entity_metadata = lambda eid: {"identity_id": eid}
    for text in ("菈妮支线第2步", "无其人支线第1步", "Ranni quest step 0"):
        request = SearchRequest(text)
        plan = focus_character_request(QueryPlanner().plan(request), request, index)
        assert plan.request.allowed_entity_ids == frozenset() and not plan.channels


def test_plain_titles_and_general_relationships_are_untouched_while_unknown_followers_do_not_expand():
    for text in ("菈妮", "黑刀在哪里", "菈妮和布莱泽是什么关系"):
        request = SearchRequest(text)
        original = QueryPlanner().plan(request)
        assert focus_character_request(original, request, _structured()) is original
    request = SearchRequest("不存在的追随者")
    original = QueryPlanner().plan(request)
    assert not focus_character_request(original, request, _structured()).request.allowed_entity_ids
    exact = _structured()
    exact.repository.find_alias_matches = lambda *a, **kw: [{"entity_id": WEAPON}]
    assert focus_character_request(original, request, exact) is original


def _state():
    repo = SimpleNamespace(
        build_id="detail", manifest={"rag_baseline": {"build_id": "search", "database_sha256": "pinned"}},
        get_entities_many=Mock(side_effect=lambda ids: {
            eid: {"entity_id": eid, "entity_type": "weapon" if eid == WEAPON else "character",
                  "subcategory": "npc", "build_id": "detail"}
            for eid in ids
        }),
        acquisitions_for_entities=Mock(return_value={WEAPON: [dict(ROUTE, build_id="detail")]}),
        relations_for_entities=Mock(return_value={FOLLOWER: [EDGE]}),
        questline_status_for_character=Mock(return_value="available"),
    )
    search = SimpleNamespace(repository=SimpleNamespace(build_id="search", manifest={"database_sha256": "pinned"}),
                             serving_dataset_id="eldenring", quest_projection_repository=repo)
    detail = SimpleNamespace(repository=repo, serving_dataset_id="eldenring", quest_enabled=True)
    return SimpleNamespace(
        dataset_id="eldenring", detail_enabled=True, search_service=search, detail_projection_service=detail,
        detail_diagnostics={"status": "ready", "build_id": "detail"}, ui_config=SimpleNamespace(quest_player_enabled=True),
        catalog_service=SimpleNamespace(repository=repo, build_id="detail"),
    )


def _response(kind):
    diagnostics = {}
    if kind == "acquisition":
        eid, field, evidence_id, fact = WEAPON, "acquisition.entity", "route:1", ROUTE
    elif kind == "relation":
        eid, field, evidence_id, fact = FOLLOWER, "relationship", "edge:1", EDGE
        diagnostics["relation_scope"] = {"role": "followers", "subject_ids": (OWNER,)}
    else:
        eid, field, evidence_id, fact = OWNER, "questline.character", "", None
        diagnostics.update(questline_subject_ids=(OWNER,), quest_search={"enabled": True})
    plan = {"intent": "relationship" if kind == "relation" else kind, "diagnostics": diagnostics,
            "relationship_enabled": kind == "relation"}
    hit = ResultView(
        group_id="picked", entity_id=eid, entity_type="weapon" if eid == WEAPON else "character", display_name="Named",
        score=1, channels=["structured"], hit_channels=["questline"] if kind != "acquisition" else ["structured"],
        matched_fields=[field], reasons=[], variants=[], source_refs=[REF],
        evidence=[EvidenceView(evidence_type=kind, evidence_id=evidence_id, entity_id=eid,
                               structured_fact=fact, source_refs=[REF])] if fact else [],
    )
    return SearchResponse(
        build_id="search", request={}, status="ok", query_plan=plan, total=1, group_totals={hit.entity_type: 1},
        groups=[ResultGroup(name=hit.entity_type, total=1, results=[hit])], weak_total=1, weak_results=[hit],
        requested_scope="all", effective_scope="all", scope_adjusted=False, scope_capability={},
    )


@pytest.fixture
def weight_mount(monkeypatch):
    monkeypatch.delenv("ELDEN_RAG_PUBLIC_BASE_URL", raising=False)
    state, response = _state(), _response("acquisition")
    result = response.groups[0].results[0]
    result.entity_id = eid = "er:weapon:4"
    result.hit_channels = ["exact"]
    result.evidence = []
    result.matched_fields = ["name"]
    response.query_plan = {"intent": "entity_detail", "entity_anchor_ids": [eid], "stat_context": "shared"}
    response.query_conditions = {
        "description": "重量数值是多少",
        "question": {"kind": "subject", "subjects": ["Named"], "goals": ["detail"]},
    }
    build = "exe 2.7.1.0; Steam build 25080141"
    raw = NumericStat.model_validate({
        "entity_id": eid, "schema_version": 1, "game_version": build, "context": "shared",
        "damage_types": None, "requirements": None, "scaling": None, "weight": 1.5, "fp_cost": None,
        "stamina_cost": None, "status_buildup": None, "upgrade_level": 0, "affinity": None,
        "source_refs": [{"source_id": "local_regulation", "revision": _REGULATION, "kind": "fact",
                         "path": "data/sources/eldenring-local-params",
                         "captured_at": "2026-01-01", "game_version": build,
                         "license": "fixture", "usage_restrictions": "local"}],
    }).model_dump(mode="json", exclude={"schema_version"})
    state.local_entry_pins = {"eldenring": {"rag": ["search", "a" * 64], "detail": ["detail", "b" * 64]}}
    for layer, service in (("rag", state.search_service), ("detail", state.detail_projection_service)):
        service.profile = Profile.LOCAL_FULL
        repo = service.repository
        repo.public_only = repo.is_mod_guide = False
        repo.database_path = Path(__file__)
        repo.verified_database_identity = file_identity(repo.database_path)
        repo.manifest["database_sha256"] = state.local_entry_pins["eldenring"][layer][1]
        stat = dict(deepcopy(raw), build_id=repo.build_id, stat_id="stat:1")
        repo.stats_for_entities = Mock(return_value={eid: [stat]})
    repo.manifest["rag_baseline"]["database_sha256"] = "a" * 64
    repo.manifest["options"] = {"detail_game_version": "1.17.1"}
    state.knowledge_facade = SimpleNamespace(search_service=state.search_service)
    state.request = Request({"type": "http", "app": SimpleNamespace(state=state), "scheme": "http",
                             "client": ("127.0.0.1", 9), "headers": [(b"host", b"127.0.0.1")], "path": "/"})
    return state, response, stat


@pytest.mark.parametrize(("question", "weight"), [("重量数值是多少", 1.5), ("weight", 0.0)])
def test_local_exact_weight_question_shows_only_the_numeric_hint_on_the_strong_result(weight_mount, question, weight):
    state, response, stat = weight_mount
    state.search_service.repository.stats_for_entities.return_value[stat["entity_id"]][0]["weight"] = weight
    stat["weight"] = weight
    response.query_conditions["description"] = question
    player = player_destinations(state, response, request=state.request, public=False)
    assert player.groups[0].results[0].equipment_hint == {"weight": weight}
    assert player.weak_results[0].equipment_hint is None
    assert response.groups[0].results[0].equipment_hint is None
    assert "stat:1" not in player.model_dump_json()
    public = player_destinations(state, response, request=state.request, public=True)
    assert public.groups[0].results[0].equipment_hint is None
    state.catalog_service.repository.stats_for_entities.assert_called_once()


@pytest.mark.parametrize("change", [
    "public", "different-library", "public-only", "stale", "siblings", "different-field", "ambiguous",
    "fuzzy", "unlisted", "pvp", "unbound", "unavailable",
])
def test_weight_card_requires_one_live_local_subject(weight_mount, change):
    state, response, _ = weight_mount
    repo = state.catalog_service.repository
    if change == "different-library":
        state.dataset_id = "another"
    elif change == "public-only":
        repo.public_only = True
    elif change == "stale":
        response.build_id = "previous"
    elif change == "siblings":
        response.total = 2
    elif change == "different-field":
        response.query_conditions["description"] = "攻击力"
    elif change == "ambiguous":
        response.query_conditions["issues"] = ["请选择"]
    elif change == "fuzzy":
        response.groups[0].results[0].hit_channels = ["fuzzy"]
    elif change == "unlisted":
        state.catalog_service.member_ids = {}
    elif change == "pvp":
        response.query_plan["stat_context"] = "pvp"
    elif change == "unbound":
        response.query_plan["entity_anchor_ids"] = ["other"]
    elif change == "unavailable":
        repo.stats_for_entities.side_effect = OSError()
    player = player_destinations(state, response, request=state.request, public=change == "public")
    assert player.groups[0].results[0].equipment_hint is None
    if change != "unavailable":
        repo.stats_for_entities.assert_not_called()


@pytest.mark.parametrize("patch", [
    {"entity_id": "another"}, {"build_id": "stale"}, {"context": "pve"}, {"source_refs": []},
    {"stat_id": ""}, {"weight": -1}, {"weight": float("nan")}, {"weight": True},
    {"affinity": "heavy"}, {"upgrade_level": 2}, {"weight": None}, None,
])
def test_unverified_or_conflicting_weights_keep_the_ordinary_card(weight_mount, patch):
    state, response, stat = weight_mount
    if patch is None:
        rows = state.catalog_service.repository.stats_for_entities.return_value
        rows[stat["entity_id"]].append(dict(stat, weight=4.5))
    else:
        stat.update(patch)
    player = player_destinations(state, response, request=state.request, public=False)
    assert player.groups[0].results[0].equipment_hint is None


@pytest.mark.parametrize("change", [
    "no-request", "other-app", "forwarded", "no-pins", "no-identity", "replaced", "wrong-pin", "facade", "public-env",
    "overlay", "foreign-dataset", "foreign-response", "wrong-version", "public-search", "wrong-baseline",
])
def test_weight_hint_is_request_and_mount_bound(weight_mount, change, monkeypatch):
    state, response, _ = weight_mount
    rag = state.search_service.repository
    detail = state.detail_projection_service.repository
    request = state.request
    if change == "no-request":
        request = None
    elif change == "other-app":
        request = Request(dict(request.scope, app=SimpleNamespace(state=SimpleNamespace())))
    elif change == "forwarded":
        request = Request(dict(request.scope, headers=[*request.scope["headers"], (b"x-forwarded-for", b"127.0.0.1")]))
    elif change == "public-env":
        monkeypatch.setenv("ELDEN_RAG_PUBLIC_BASE_URL", "https://example.invalid")
    elif change == "no-pins":
        state.local_entry_pins = {}
    elif change == "no-identity":
        rag.verified_database_identity = None
    elif change == "replaced":
        detail.verified_database_identity = (0, 0, 0, 0)
    elif change == "wrong-pin":
        state.local_entry_pins["eldenring"]["rag"][1] = "c" * 64
    elif change == "facade":
        state.knowledge_facade.search_service = SimpleNamespace(repository=rag)
    elif change == "overlay":
        rag.manifest["overlay_base"] = {}
    elif change == "foreign-dataset":
        detail.manifest["dataset_id"] = "another"
    elif change == "foreign-response":
        response.request["dataset_id"] = "another"
    elif change == "wrong-version":
        detail.manifest["options"]["detail_game_version"] = "other"
    elif change == "wrong-baseline":
        detail.manifest["rag_baseline"]["manifest_sha256"] = "wrong"
    elif change == "public-search":
        rag.public_only = True
    player = player_destinations(state, response, public=False, request=request)
    assert player.groups[0].results[0].equipment_hint is None
    rag.stats_for_entities.assert_not_called()
    detail.stats_for_entities.assert_not_called()


@pytest.mark.parametrize(("target", "change"), [
    ("rag", {"weight": 6.5}), ("rag", {"stat_id": "other"}), ("rag", {"build_id": "old"}),
    ("detail", {"game_version": "other"}), ("source", {"game_version": "other"}),
    ("source", {"source_id": "reviewed_notes"}), ("source", {"kind": "opinion"}),
    ("source", {"usage_restrictions": " "}), ("source", {"captured_at": None}),
    ("both", {"revision": "sha256:" + "d" * 64}),
    ("source", {"path": "data/sources/other"}), ("both", {"path": "data/sources/replaced"}),
    ("rag", {"revoked": True}), ("source", {"withdrawn": True}), ("source", {"uses": ["public"]}),
    ("source", {"dataset_id": "other"}), ("detail", {"reviewed": False}), ("detail", {"availability": "missing"}),
])
def test_weight_hint_rechecks_the_two_facts_after_an_initial_hit(weight_mount, target, change):
    state, response, detail = weight_mount
    rag = state.search_service.repository.stats_for_entities.return_value[detail["entity_id"]][0]

    def card():
        return player_destinations(state, response, public=False, request=state.request).groups[0].results[0]

    assert card().equipment_hint == {"weight": 1.5}
    refs = [row["source_refs"][0] for row in (detail, rag)]
    for record in {"rag": [rag], "detail": [detail], "source": refs[:1], "both": refs}[target]:
        record.update(change)
    assert card().equipment_hint is None
    assert response.groups[0].results[0].equipment_hint is None


def test_weight_hint_requires_the_registered_game_build_even_when_the_databases_agree(weight_mount):
    state, response, detail = weight_mount
    rag = state.search_service.repository.stats_for_entities.return_value[detail["entity_id"]][0]
    for row in (detail, rag):
        row["game_version"] = row["source_refs"][0]["game_version"] = "1.17.1"
    player = player_destinations(state, response, public=False, request=state.request)
    assert player.groups[0].results[0].equipment_hint is None


@pytest.mark.parametrize("missing", [None, {}, {"er:weapon:4": ()}, OSError()])
def test_weight_hint_without_search_proof_keeps_the_result(weight_mount, missing):
    state, response, _ = weight_mount
    read = state.search_service.repository.stats_for_entities
    if isinstance(missing, OSError):
        read.side_effect = missing
    else:
        read.return_value = missing
    card = player_destinations(state, response, public=False, request=state.request).groups[0].results[0]
    assert card.entity_id == "er:weapon:4" and card.equipment_hint is None


@pytest.mark.parametrize("change", ["withdraw", "replace"])
def test_weight_hint_rechecks_the_mount_before_projection(weight_mount, change):
    state, response, _ = weight_mount
    read = state.detail_projection_service.repository.stats_for_entities

    def switch_during_read(_ids):
        if change == "withdraw":
            state.local_entry_pins.clear()
        else:
            state.search_service.repository = SimpleNamespace(**vars(state.search_service.repository))
        return read.return_value

    read.side_effect = switch_during_read
    player = player_destinations(state, response, public=False, request=state.request)
    read.assert_called_once()
    assert player.groups[0].results[0].equipment_hint is None


@pytest.mark.parametrize("patch", [{"weight": 6.5}, {"context": "pvp"}, {"stat_id": "other"}, {"weight": True}])
def test_weight_hint_agrees_with_shared_stat_evidence_when_returned(weight_mount, patch):
    state, response, detail = weight_mount
    hit = EvidenceView(
        entity_id=detail["entity_id"], evidence_id=detail["stat_id"], evidence_type="stat",
        game_version=detail["game_version"], source_refs=detail["source_refs"],
        structured_fact={k: detail[k] for k in ("stat_id", "game_version", "weight", "context", "upgrade_level")},
    )
    response.groups[0].results[0].evidence = [hit]

    def hint():
        player = player_destinations(state, response, public=False, request=state.request)
        return player.groups[0].results[0].equipment_hint

    assert hint() == {"weight": 1.5}
    hit.structured_fact.update(patch)
    assert hint() is None


@pytest.mark.parametrize(("kind", "section"), [
    ("acquisition", "acquisition"), ("relation", "relationship_summary"), ("entity_detail", "questline"),
])
def test_only_verified_strong_hits_have_chapter_hints_and_no_internal_evidence_is_copied(kind, section):
    state, response = _state(), _response(kind)
    player = player_destinations(state, response, public=False)
    assert player.groups[0].results[0].intent_section == section
    assert "intent_section" not in player.model_dump()["weak_results"][0]
    assert "evidence" not in player.model_dump()["groups"][0]["results"][0]
    assert "intent_section" not in response.model_dump()["groups"][0]["results"][0]
    state.detail_projection_service.repository.get_entities_many.assert_called_once()
    if kind != "acquisition":
        assert "intent_section" not in player_destinations(state, response, public=True).model_dump_json()
    state.search_service.repository.manifest["database_sha256"] = "different"
    assert "intent_section" not in player_destinations(state, response, public=False).model_dump_json()


@pytest.mark.parametrize("intent", ["entity_detail", "acquisition"])
@pytest.mark.parametrize("change", [
    None, "public", "other_dataset", "weak_member", "wrong_description", "another_document", "wrong_route",
    "removed", "wrong_edition", "no_marker", "negative", "manual", "unverified",
])
def test_described_talisman_requires_the_matched_members_own_text_and_acquisition(intent, change):
    state, response = _state(), _response("acquisition")
    eid = "er:accessory:12"
    repo = state.detail_projection_service.repository
    state.detail_projection_service.profile = Profile.LOCAL_FULL
    repo.public_only = False
    description = "能大幅提升精力的上限\n\n镶有金色琉璃的链坠。"
    member = dict(entity_id=eid, entity_type="talisman", subcategory="talisman", build_id="detail",
                  name_zh="试验链坠＋１", description=description, verification_status="verified_by_game_id")
    repo.get_entities_many.side_effect = None
    repo.get_entities_many.return_value = {eid: member}
    aid = "er-ap:123:45:" + eid
    fact = dict(acquisition_id=aid, acquisition_type="pickup", region="North", location="North :: Example - Tower")
    path = dict(fact, source_refs=[REF], entity_id=eid, build_id="detail")
    repo.acquisitions_for_entities.return_value = {eid: [path]}
    question = "增加精力上限的金色琉璃强化护符在哪里能拿到"
    response.request = {"query": question}
    response.query_conditions = {"description": question}
    response.query_plan = {"intent": intent}
    row = response.groups[0].results[0]
    row.entity_id, row.entity_type = eid, "talisman"
    row.matched_fields = ["text", "acquisition.description"]
    row.preview = ResultPreview(kind="description", text="试验", evidence_ids=["text:12"])
    row.evidence = [
        EvidenceView(entity_id=eid, evidence_type="chunk", evidence_id="text:12", evidence_kind="original_text",
                     text=description, strength="direct", source_refs=[REF]),
        EvidenceView(entity_id=eid, evidence_type="acquisition", evidence_id=aid,
                     structured_fact=fact, source_refs=[REF], publicly_releasable=False),
    ]
    if change == "other_dataset":
        state.dataset_id = state.detail_projection_service.serving_dataset_id = state.search_service.serving_dataset_id = "convergence"
    elif change == "weak_member":
        row.hit_channels = ["fuzzy"]
    elif change == "wrong_description":
        member["description"] = description.replace("精力", "生命")
    elif change == "another_document":
        row.evidence[0].entity_id = WEAPON
    elif change == "wrong_route":
        path["location"] = "East"
    elif change == "removed":
        repo.acquisitions_for_entities.return_value = {}
    elif change == "wrong_edition":
        path["build_id"] = "different"
    elif change == "no_marker":
        row.matched_fields = ["text"]
    elif change == "negative":
        response.request["query"] = question.replace("在哪里", "不打首领在哪里")
    elif change == "manual":
        response.query_conditions["route"] = {"method": "merchant"}
    elif change == "unverified":
        member["verification_status"] = "unverified"
    player = player_destinations(state, response, public=change == "public")
    assert player.groups[0].results[0].intent_section == ("acquisition" if change is None else None)
    assert "intent_section" not in player.model_dump()["weak_results"][0]
    assert "evidence" not in player.model_dump()["groups"][0]["results"][0]


@pytest.mark.parametrize(("kind", "change"), [
    ("relation", "wrong_direction"), ("relation", "unrelated_match"), ("acquisition", "missing_fact"),
    ("acquisition", "wrong_member"), ("acquisition", "unverified"), ("entity_detail", "no_source"),
    ("entity_detail", "no_quest"), ("entity_detail", "guide"), ("entity_detail", "no_ui"),
    ("entity_detail", "ordinary_source"), ("acquisition", "unavailable"),
])
def test_missing_or_restricted_chapters_retain_the_ordinary_destination(kind, change):
    state, response = _state(), _response(kind)
    hit, = response.groups[0].results
    repo = state.detail_projection_service.repository
    if change == "wrong_direction":
        response.query_plan["diagnostics"]["relation_scope"]["subject_ids"] = (FOLLOWER,)
    elif change == "unrelated_match":
        hit.matched_fields = ["questline.character"]
    elif change == "missing_fact":
        hit.evidence = []
    elif change == "wrong_member":
        hit.evidence[0].entity_id = FOLLOWER
    elif change == "unverified":
        repo.acquisitions_for_entities.return_value = {WEAPON: [{**ROUTE, "source_refs": []}]}
    elif change == "no_source":
        hit.source_refs = []
    elif change == "ordinary_source":
        hit.evidence = [EvidenceView(evidence_type="chunk", evidence_id="bio", entity_id=OWNER, source_refs=[REF])]
    elif change == "unavailable":
        repo.acquisitions_for_entities.side_effect = OSError()
    elif change == "no_quest":
        repo.questline_status_for_character.return_value = "restricted"
    elif change == "guide":
        state.dataset_id = "sample-guide"
    elif change == "no_ui":
        state.ui_config.quest_player_enabled = False
    assert "intent_section" not in player_destinations(state, response, public=False).model_dump_json()


@pytest.mark.parametrize("change", [
    "entity_build", "record_build", "fact_build", "fact_owner", "record_owner", "record_id", "record_location",
    "stale_source", "missing_revision", "missing_row_source", "missing_evidence_source", "empty_route",
    "unknown_method", "configuration", "stripped_configuration", "fuzzy", "unmatched", "anchor", "article",
    "issues", "opinion",
])
def test_acquisition_requires_same_member_edition_and_sourced_actionable_record(change):
    state, response = _state(), _response("acquisition")
    row = response.groups[0].results[0]
    evidence = row.evidence[0]
    repo = state.detail_projection_service.repository
    record = repo.acquisitions_for_entities.return_value[WEAPON][0]
    if change == "entity_build":
        repo.get_entities_many.side_effect = lambda ids: {
            WEAPON: dict(entity_id=WEAPON, entity_type="weapon", build_id="old")
        }
    elif change == "record_build":
        record["build_id"] = "old"
    elif change == "fact_build":
        evidence.structured_fact = dict(ROUTE, build_id="old")
    elif change == "fact_owner":
        evidence.structured_fact = dict(ROUTE, entity_id=MEMBER)
    elif change == "record_owner":
        record["entity_id"] = MEMBER
    elif change == "record_id":
        record["acquisition_id"] = "other"
    elif change == "record_location":
        record["location"] = "Elsewhere"
    elif change == "stale_source":
        record["source_refs"] = [dict(REF, revision="old")]
    elif change == "missing_revision":
        evidence.source_refs = row.source_refs = record["source_refs"] = [dict(REF, revision="")]
    elif change == "opinion":
        evidence.source_refs = row.source_refs = record["source_refs"] = [dict(REF, kind="opinion")]
    elif change == "missing_row_source":
        row.source_refs = []
    elif change == "missing_evidence_source":
        evidence.source_refs = []
    elif change == "empty_route":
        evidence.structured_fact = dict(ROUTE, location="unknown")
        record["location"] = "unknown"
    elif change == "unknown_method":
        evidence.structured_fact = dict(ROUTE, acquisition_type="unknown")
        record["acquisition_type"] = "unknown"
    elif change == "configuration":
        row.matching_configurations = [{"entity_id": WEAPON, "upgrade_level": 10}]
    elif change == "stripped_configuration":
        row.matched_fields.append("numeric_conditions")
    elif change == "fuzzy":
        row.hit_channels.append("fuzzy")
    elif change == "unmatched":
        row.matched_fields = ["acquisition_unrelated"]
    elif change == "anchor":
        response.query_plan["entity_anchor_ids"] = [MEMBER]
    elif change == "article":
        row.article_entity_id = MEMBER
    elif change == "issues":
        response.query_conditions["issues"] = ["conflicting conditions"]
    assert "intent_section" not in player_destinations(state, response, public=False).model_dump_json()


@pytest.mark.parametrize("query", [
    "不看获取方式，只看暗月大剑属性", "暗月大剑不想要获取方式只看属性", "不做支线怎么获得暗月大剑",
    "not how to get Moonveil", "Moonveil stats not location", "where to find Moonveil’s skill",
    "how to get Moonveil ＋１０", "暗月大剑的强化材料在哪里", "暗月大剑的护符怎么获得",
    "暗月大剑的配装怎么获取", "暗月大剑在哪里买", "where can I buy Moonveil",
    "名刀月隐以外的武器怎么获得", "how to get the weapon art of Moonveil", "名刀月隐的锻造石怎么拿",
])
def test_acquisition_does_not_claim_an_excluded_route_configuration_or_another_object(query):
    state, response = _state(), _response("acquisition")
    response.request["query"] = query
    assert "intent_section" not in player_destinations(state, response, public=False).model_dump_json()


@pytest.mark.parametrize(("query", "expected"), [
    ("名刀月隐不必打boss怎么获得", False), ("名刀月隐怎么拿不杀boss", False),
    ("不想打boss，名刀月隐怎么拿", False), ("名刀月隐怎么拿，不想打boss", False),
    ("名刀月隐从小怪身上怎么获得", False), ("名刀月隐在哪里制作", False),
    ("名刀月隐的配方在哪", False), ("名刀月隐的刀鞘怎么获得", False),
    ("名刀月隐的获取途径是什么", True), ("名刀月隐的掉落位置", True),
    ("名刀月隐在哪个boss身上掉落", True), ("名刀月隐怎么拿", True),
    ("Where can I get Moonveil without fighting a boss?", False),
    ("Where can I get Moonveil from enemies?", False),
    ("Where can I find Moonveil's recipe?", False), ("Where is Moonveil's location?", True),
])
def test_focused_acquisition_checks_the_whole_request_including_unassigned_qualifiers(query, expected):
    state, response = _state(), _response("acquisition")
    text = normalize_user_query(query)
    name = "名刀月隐" if "名刀月隐" in text else "moonveil"
    start = text.index(name)
    mention = MentionMatch(name, name, start, start + len(name), (WEAPON,), (), (), (), "entity", "high", "exact")
    response.query_plan.update(
        normalized_query=text, entity_anchor_ids=[WEAPON], mention_matches=[mention.as_dict()],
        diagnostics={"intent_analysis": analyze_question(text, [mention], original=query).as_dict()},
    )
    player = player_destinations(state, response, public=False)
    assert player.groups[0].results[0].intent_section == ("acquisition" if expected else None)


@pytest.mark.parametrize(("question", "goal"), [
    ("属性", "detail"), ("哪里买", "acquisition"), ("怎么强化", "detail"),
    ("不杀boss怎么拿", "acquisition"), ("的配方怎么获得", "acquisition"),
])
def test_acquisition_binds_each_clause_to_its_resolved_member_and_keeps_plus_in_a_title(question, goal):
    state, response = _state(), _response("acquisition")
    response.query_plan.update(
        normalized_query="黄金树的恩惠+2怎么拿 名刀月隐" + question, entity_anchor_ids=[WEAPON, MEMBER],
        mention_matches=[{"span": [0, 8], "entity_ids": [WEAPON]}, {"span": [12, 16], "entity_ids": [MEMBER]}],
        diagnostics={"intent_analysis": {"parts": [
            {"span": [0, 11], "subjects": [0], "goals": ["acquisition"]},
            {"span": [12, 16 + len(question)], "subjects": [1], "goals": [goal]},
        ]}},
    )
    row = response.groups[0].results[0]
    other = row.model_copy(deep=True)
    other.entity_id = other.evidence[0].entity_id = MEMBER
    other.evidence[0].structured_fact = dict(ROUTE, entity_id=MEMBER, acquisition_id="route:2")
    other.evidence[0].evidence_id = "route:2"
    response.groups[0].results.append(other)
    repo = state.detail_projection_service.repository
    repo.get_entities_many.side_effect = lambda ids: {
        eid: dict(entity_id=eid, entity_type="weapon", build_id="detail") for eid in ids
    }
    repo.acquisitions_for_entities.return_value[MEMBER] = [dict(other.evidence[0].structured_fact, build_id="detail")]
    player = player_destinations(state, response, public=False)
    assert [r.intent_section for r in player.groups[0].results] == ["acquisition", None]
    repo.acquisitions_for_entities.assert_called_once()


def test_duplicate_result_cannot_borrow_an_acquisition_hint_when_configured_or_fuzzy():
    state, response = _state(), _response("acquisition")
    row = response.groups[0].results[0]
    response.groups[0].results.extend([
        row.model_copy(update={"matching_configurations": [{"upgrade_level": 10}]}),
        row.model_copy(update={"hit_channels": ["fuzzy"]}),
    ])
    assert [r.intent_section for r in player_destinations(state, response, public=False).groups[0].results] == [
        "acquisition", None, None,
    ]


@pytest.mark.parametrize("change", ["none", "private_fact", "private_hit", "source", "condition", "record", "unlisted"])
def test_public_acquisition_requires_displayable_evidence_and_conditions(change):
    state, response = _state(), _response("acquisition")
    evidence = response.groups[0].results[0].evidence[0]
    record = state.detail_projection_service.repository.acquisitions_for_entities.return_value[WEAPON][0]
    if change == "private_fact":
        evidence.structured_fact = dict(ROUTE, visibility="local_only")
    elif change == "private_hit":
        evidence.publicly_releasable = False
    elif change == "source":
        evidence.source_refs = response.groups[0].results[0].source_refs = [dict(REF, display_allowed=False)]
    elif change == "condition":
        record["prerequisites"] = [{"visibility": "local_only", "summary": "required"}]
    elif change == "record":
        record["source_refs"] = [dict(REF, reviewed=False)]
    elif change == "unlisted":
        record["source_entity_id"] = OWNER
        state.catalog_service.member_ids = {WEAPON: (WEAPON,)}
    player = player_destinations(state, response, public=True)
    assert player.groups[0].results[0].intent_section == ("acquisition" if change == "none" else None)
    if change in {"private_fact", "private_hit", "source"}:
        state.detail_projection_service.repository.acquisitions_for_entities.assert_not_called()
    assert "source_refs" not in player.model_dump_json()


def test_public_hint_obeys_chapter_sources_across_all_actionable_acquisition_records():
    state, response = _state(), _response("acquisition")
    records = state.detail_projection_service.repository.acquisitions_for_entities.return_value[WEAPON]
    records.append(dict(records[0], acquisition_id="route:2", source_refs=[dict(REF, source_id="local_regulation")]))
    assert player_destinations(state, response, public=True).groups[0].results[0].intent_section is None
    assert player_destinations(state, response, public=False).groups[0].results[0].intent_section == "acquisition"
    records[1]["location"] = "unknown"
    assert player_destinations(state, response, public=True).groups[0].results[0].intent_section == "acquisition"


@pytest.mark.parametrize("change", [
    "none", "wrong_region", "wrong_method", "missing_fact_region", "missing_owner", "ambiguous", "semantic_only",
    "configuration", "unrelated", "public", "missing_filter",
])
def test_acquisition_recovers_only_a_unique_named_route_with_its_own_exact_evidence(change):
    state, response = _state(), _response("acquisition")
    response.query_plan.update(
        intent="entity_detail", normalized_query="宁姆格福能捡到双头剑吗", anchor_confidence="high",
        entity_anchor_ids=[WEAPON], mention_matches=[{"span": [7, 10], "entity_ids": [WEAPON]}],
    )
    response.query_conditions["route"] = {"method": "pickup", "region": "limgrave"}
    response.query_conditions["applied"] = [{"id": "route:method"}, {"id": "route:region"}]
    row = response.groups[0].results[0]
    row.hit_channels = ["bm25", "vector"]
    row.matched_fields = ["all_terms", "entity_link", "semantic", "text", "title"]
    fact = dict(ROUTE, region="Limgrave", acquisition_type="pickup")
    row.evidence[0].structured_fact = fact
    repo = state.detail_projection_service.repository
    repo.acquisitions_for_entities.return_value = {WEAPON: [dict(fact, build_id="detail")]}
    if change == "wrong_region":
        response.query_conditions["route"]["region"] = "caelid"
    elif change == "wrong_method":
        response.query_conditions["route"]["method"] = "chest"
    elif change == "missing_fact_region":
        fact.pop("region")
    elif change == "missing_owner":
        response.query_plan["entity_anchor_ids"] = []
    elif change == "ambiguous":
        response.query_plan["mention_matches"][0]["entity_ids"].append(MEMBER)
    elif change == "semantic_only":
        row.matched_fields = ["semantic"]
    elif change == "configuration":
        row.matching_configurations = [{"upgrade_level": 1}]
    elif change == "unrelated":
        response.query_conditions["description"] = "another item"
    elif change == "missing_filter":
        response.query_conditions["applied"].pop()
    player = player_destinations(state, response, public=change == "public")
    assert player.groups[0].results[0].intent_section == ("acquisition" if change == "none" else None)


@pytest.mark.parametrize(("query", "method", "expected"), [
    ("商人出售的护符", "merchant", True), ("商人出售的护符", "pickup", False),
    ("宁姆格福能捡到的战灰", "pickup", True), ("宁姆格福能捡到的战灰", "merchant", False),
    ("暗月大剑在哪里掉落", "pickup", False), ("名刀月隐在哪里掉落", "boss_reward", True),
])
def test_acquisition_checks_the_route_method_without_excluding_item_categories(query, method, expected):
    state, response = _state(), _response("acquisition")
    response.request["query"] = query
    if "出售" in query:
        response.query_conditions["route"] = {"method": "merchant"}
    if "捡到" in query:
        response.query_conditions["route"] = {"method": "pickup", "region": "limgrave"}
    fact = dict(ROUTE, acquisition_type=method, region="Limgrave")
    response.groups[0].results[0].evidence[0].structured_fact = fact
    state.detail_projection_service.repository.acquisitions_for_entities.return_value = {
        WEAPON: [dict(fact, build_id="detail")]
    }
    player = player_destinations(state, response, public=False)
    assert player.groups[0].results[0].intent_section == ("acquisition" if expected else None)


@pytest.mark.parametrize(("query", "matches"), [
    ("商人出售、售价不超过1,000卢恩的护符", True),
    ("talismans costing no more than 1,000 runes", True),
    ("不要商人出售、售价不超过1,000卢恩的护符", False),
])
def test_confirmed_price_comparator_is_not_an_excluded_method(query, matches):
    state, response = _state(), _response("acquisition")
    response.request["query"] = query
    response.query_conditions["route"] = {"method": "merchant", "price": {"operator": "le", "value": 1000}}
    fact = dict(ROUTE, acquisition_type="merchant", requirements=[{"currency": "runes", "quantity": 950}])
    response.groups[0].results[0].evidence[0].structured_fact = fact
    state.detail_projection_service.repository.acquisitions_for_entities.return_value = {
        WEAPON: [dict(fact, build_id="detail")]
    }
    player = player_destinations(state, response, public=False)
    assert player.groups[0].results[0].intent_section == ("acquisition" if matches else None)


def _relation_page():
    state, response = _state(), _response("relation")
    state.detail_projection_service.profile = Profile.LOCAL_FULL
    repo = state.detail_projection_service.repository
    repo.public_only = False
    people = {
        eid: dict(entity_id=eid, entity_type="character", subcategory="character", build_id="detail", name_en="Demo")
        for eid in (OWNER, FOLLOWER, MEMBER)
    }
    repo.get_entities_many.side_effect = lambda ids: {eid: people[eid] for eid in ids if eid in people}
    records = {}
    rows = []
    for eid, key in ((FOLLOWER, "rel:one"), (MEMBER, "rel:two")):
        row = response.groups[0].results[0].model_copy(deep=True)
        row.entity_id = row.evidence[0].entity_id = eid
        row.evidence[0].evidence_id = key
        fact = dict(EDGE, source_entity_id=eid, relationship_id=key, evidence=[{"document_id": "source"}])
        row.evidence[0].structured_fact = fact
        records[eid] = [dict(fact, build_id="detail")]
        rows.append(row)
    repo.relations_for_entities.return_value = records
    response.groups[0].results = rows
    response.groups[0].total = response.total = 2
    return state, response, people, records


def test_each_relationship_result_gets_its_own_detail_edition_link_without_new_per_row_reads():
    state, response, _, records = _relation_page()
    repo = state.detail_projection_service.repository
    records[FOLLOWER].insert(0, dict(records[FOLLOWER][0], relationship_id="rel:other"))
    player = player_destinations(state, response, public=False)
    assert [r.intent_relation.model_dump() for r in player.groups[0].results] == [
        {"relationship_id": key, "build_id": "detail"} for key in ("rel:one", "rel:two")
    ]
    assert "intent_relation" not in player.model_dump()["weak_results"][0]
    assert "source_refs" not in player.model_dump_json() and "evidence" not in player.model_dump_json()
    public = player_destinations(state, response, public=True).model_dump_json()
    assert "intent_relation" not in public and "intent_section" not in public and "rel:one" not in public
    repo.relations_for_entities.assert_called_once()
    repo.get_entities_many.assert_called_once_with({OWNER, FOLLOWER, MEMBER})


def test_duplicate_cards_for_the_same_member_do_not_borrow_another_cards_edge():
    state, response, _, records = _relation_page()
    results = response.groups[0].results
    original = results[0]
    second = original.model_copy(deep=True)
    second.evidence[0].evidence_id = "rel:another"
    second.evidence[0].structured_fact["relationship_id"] = "rel:another"
    records[FOLLOWER].append(dict(records[FOLLOWER][0], relationship_id="rel:another"))
    results.extend([second, original.model_copy(update={"hit_channels": ["fuzzy"]}),
                    original.model_copy(update={"evidence": []}), original.model_copy(update={"matched_fields": []})])
    rows = player_destinations(state, response, public=False).groups[0].results
    assert [row.intent_relation.relationship_id if row.intent_relation else None for row in rows] == [
        "rel:one", "rel:two", "rel:another", None, None, None,
    ]
    assert all(row.intent_section is None for row in rows[-3:])


@pytest.mark.parametrize("change", [
    "stale_entity", "stale_target", "stale_record", "stale_fact", "missing_target", "unresolved", "not_person",
    "nameless", "withdrawn", "other_document", "missing_document", "wrong_owner", "stale_revision",
    "opinion", "inferred", "no_row_source", "ambiguous", "duplicate_record", "duplicate_evidence",
    "event_mismatch", "blank_revision", "unknown_type",
])
def test_unsafe_or_ambiguous_exact_target_keeps_only_the_generic_chapter_for_that_card(change):
    state, response, people, records = _relation_page()
    row = response.groups[0].results[0]
    record, hit = records[FOLLOWER][0], row.evidence[0]
    if change == "stale_entity":
        people[FOLLOWER]["build_id"] = "old"
    elif change == "stale_target":
        people[OWNER]["build_id"] = "old"
    elif change == "stale_record":
        record["build_id"] = "old"
    elif change == "stale_fact":
        hit.structured_fact["build_id"] = "old"
    elif change == "missing_target":
        del people[OWNER]
    elif change == "unresolved":
        people[FOLLOWER]["subcategory"] = "unresolved_actor_name"
    elif change == "not_person":
        people[OWNER]["entity_type"] = "weapon"
    elif change == "nameless":
        people[FOLLOWER]["name_en"] = ""
    elif change == "withdrawn":
        record["visibility"] = "withdrawn"
    elif change == "other_document":
        record["evidence"] = [{"document_id": "different"}]
    elif change == "missing_document":
        hit.structured_fact["evidence"] = record["evidence"] = [{"document_id": ""}]
    elif change == "wrong_owner":
        hit.structured_fact["entity_id"] = MEMBER
    elif change == "stale_revision":
        record["source_refs"] = [dict(REF, revision="old")]
    elif change == "opinion":
        row.source_refs = record["source_refs"] = hit.source_refs = hit.structured_fact["source_refs"] = [
            dict(REF, kind="opinion")
        ]
    elif change == "inferred":
        record["inference_note"] = "not confirmed"
    elif change == "event_mismatch":
        record["event_name"] = "unrelated"
    elif change == "blank_revision":
        row.source_refs = record["source_refs"] = hit.source_refs = hit.structured_fact["source_refs"] = [
            dict(REF, revision=" ")
        ]
    elif change == "unknown_type":
        response.query_plan["diagnostics"].pop("relation_scope")
        hit.structured_fact["relationship_type"] = record["relationship_type"] = "unknown"
    elif change == "no_row_source":
        row.source_refs = []
    elif change == "ambiguous":
        row.evidence.append(hit.model_copy(update={
            "evidence_id": "rel:another", "structured_fact": dict(hit.structured_fact, relationship_id="rel:another"),
        }))
        records[FOLLOWER].append(dict(record, relationship_id="rel:another"))
    elif change == "duplicate_record":
        records[FOLLOWER].append(dict(record))
    elif change == "duplicate_evidence":
        row.evidence.append(hit.model_copy(deep=True))
    first, second = player_destinations(state, response, public=False).groups[0].results
    assert first.intent_section == "relationship_summary" and "intent_relation" not in first.model_dump()
    assert bool(second.intent_relation) is (change not in {"stale_target", "missing_target", "not_person"})


@pytest.mark.parametrize(("key", "build", "valid"), [
    ("rel:" + "a" * 188, "a" * 96, True), ("rel:one.2_3-x", "detail-v.1_2", True),
    ("rel:../path", "detail", False), ("rel:", "detail", False), ("wrong:one", "detail", False),
    ("rel:" + "a" * 189, "detail", False), ("rel:one", "bad:build", False), ("rel:one", "a" * 97, False),
])
def test_relation_identifier_validation_does_not_interrupt_player_search(key, build, valid):
    state, response, people, records = _relation_page()
    repo = state.detail_projection_service.repository
    state.catalog_service.build_id = repo.build_id = state.detail_diagnostics["build_id"] = build
    for person in people.values():
        person["build_id"] = build
    hit = response.groups[0].results[0].evidence[0]
    hit.evidence_id = hit.structured_fact["relationship_id"] = key
    records[FOLLOWER][0].update(relationship_id=key, build_id=build)
    result = player_destinations(state, response, public=False).groups[0].results[0]
    assert result.intent_section == "relationship_summary" and bool(result.intent_relation) is valid


def _boss_family():
    state, response = _state(), _response("relation")
    state.detail_projection_service.profile = Profile.LOCAL_FULL
    repo = state.detail_projection_service.repository
    repo.public_only = False
    subject = "er:npc:100"
    bosses = ("er:npc:101", "er:npc:102")
    entities, records, reviews = {}, {}, {}
    for eid in (subject, *bosses):
        kind = "boss" if eid in bosses else "character"
        entities[eid] = dict(entity_id=eid, entity_type=kind, subcategory=kind, build_id="detail", name_en="Fixture")
        reviews[eid] = dict(entity_id=eid, build_id="detail", classification="story_actor", evidence_ids=["doc"],
                            relation_review="reviewed", relation_review_result="evidenced_subset")
    results = []
    for eid in bosses:
        fact = dict(EDGE, source_entity_id=subject, target_entity_id=eid, relationship_type="sibling_of",
                    directionality="symmetric", evidence=[{"document_id": "doc"}], relationship_id="rel:" + eid)
        records[eid] = (dict(fact, build_id="detail"),)
        evidence = EvidenceView(evidence_type="relation", entity_id=eid, source_refs=[REF],
                                evidence_id=fact["relationship_id"], structured_fact=fact)
        results.append(response.groups[0].results[0].model_copy(update={
            "entity_type": "boss", "entity_id": eid, "group_id": eid, "evidence": [evidence],
        }))
    response.groups = [ResultGroup(name="boss", total=2, results=results)]
    response.total = 2
    response.group_totals = {"boss": 2}
    response.query_plan["diagnostics"]["relation_scope"] = {"role": "siblings", "subject_ids": (subject,)}
    repo.get_entities_many = Mock(side_effect=lambda ids: {eid: entities[eid] for eid in ids if eid in entities})
    repo.relations_for_entities.return_value = records
    repo.character_directory_reviews = Mock(return_value=reviews)
    return state, response, subject, bosses


def test_reviewed_boss_chapters_use_the_exact_fact_and_only_one_batch_per_page():
    state, response, subject, bosses = _boss_family()
    repo = state.detail_projection_service.repository
    player = player_destinations(state, response, public=False)
    assert [r.intent_section for r in player.groups[0].results] == ["relationship_summary"] * 2
    assert [r.intent_relation.relationship_id for r in player.groups[0].results] == ["rel:" + eid for eid in bosses]
    repo.get_entities_many.assert_called_once_with(set(bosses) | {subject})
    repo.relations_for_entities.assert_called_once()
    repo.character_directory_reviews.assert_called_once_with()
    assert "intent_section" not in player_destinations(state, response, public=True).model_dump_json()
    repo.character_directory_reviews.assert_called_once_with()


@pytest.mark.parametrize("change", ["actor", "endpoint", "build", "unrelated", "no_review", "public_reader", "guide"])
def test_no_boss_hint_without_a_matching_reviewed_member_on_both_ends(change):
    state, response, subject, bosses = _boss_family()
    repo = state.detail_projection_service.repository
    reviews = repo.character_directory_reviews.return_value
    if change == "actor":
        reviews[bosses[0]]["classification"] = "enemy"
    elif change == "endpoint":
        reviews[subject]["relation_review"] = "pending"
    elif change == "build":
        reviews[bosses[0]]["build_id"] = "old"
    elif change == "unrelated":
        repo.relations_for_entities.return_value[bosses[0]][0]["relationship_id"] = "another"
    elif change == "no_review":
        del repo.character_directory_reviews
    elif change == "public_reader":
        repo.public_only = True
    elif change == "guide":
        repo.is_mod_guide = True
    projected = player_destinations(state, response, public=False)
    first, second = projected.groups[0].results
    assert first.intent_section is None
    assert bool(second.intent_section) is (change in {"actor", "build", "unrelated"})


def _numbered_step():
    state, response = _state(), _response("entity_detail")
    state.search_service.quest_search_enabled = True
    state.detail_projection_service.profile = Profile.LOCAL_FULL
    repo = state.detail_projection_service.repository
    repo.public_only = False
    owner, quest_id = "er:npc:211", "er:quest:sample"
    base = {"build_id": "detail", "quest_id": quest_id, "visibility": "local_only"}

    def evidence(field):
        return [{"field_path": field, "level": "reviewed_derivation", "source_refs": [REF], "evidence_id": field}]

    quest = dict(base, character_entity_ids=[owner], source_refs=[REF], scope="base_game",
                 field_evidence=evidence("character_entity_ids"))
    steps = [
        dict(base, stage_id=quest_id + ":stage:" + suffix, display_order=i, title_en="An event",
             source_refs=[REF], field_evidence=evidence("display_order"))
        for i, suffix in enumerate(("s1", "s99"), 1)
    ]
    docs = [
        dict(base, stage_id=step["stage_id"], scope="base_game", entity_id=owner, search_text="ranni",
             projection_fields=["quest_stage.title"], source_labels=[REF if i else dict(REF, source_id="earlier")])
        for i, step in enumerate(steps)
    ]
    repo.get_entities_many = Mock(return_value={owner: {
        "entity_id": owner, "build_id": "detail", "entity_type": "character", "subcategory": "npc",
    }})
    repo.questlines_for_character = Mock(return_value=[quest])
    repo.quest_stages_for_quest = Mock(return_value=steps)
    repo.search_quest_projection = Mock(return_value=docs)
    request = SearchRequest("Ranni quest step 2")
    index = _structured()
    index.repository.find_alias_matches = lambda q, **_: [{"entity_id": owner}] if q == "ranni" else []
    plan = focus_character_request(QueryPlanner().plan(request), request, index)
    response.query_plan["diagnostics"].update(
        questline_subject_ids=(owner,), quest_step_order=2,
        quest_step_match={"entity_id": owner, "stage_id": steps[-1]["stage_id"]},
    )
    hit = response.groups[0].results[0]
    hit.entity_id = owner
    hit.matched_fields = ["quest_stage.title"]
    return state, response, repo, plan


def test_step_matches_one_projected_row_and_the_actual_display_order_not_the_id_suffix():
    state, response, repo, plan = _numbered_step()
    hit, = quest_projection_candidates(plan, repository=repo, build_id="search", limit=20)
    stage_id = "er:quest:sample:stage:s99"
    assert hit.entity_id == "er:npc:211" and hit.diagnostics["quest_source_refs"] == (REF,)
    assert [m["stage_id"] for m in hit.diagnostics["quest_matches"]] == [stage_id]
    repo.questlines_for_character.assert_called_once_with(hit.entity_id, limit=2)
    repo.quest_stages_for_quest.assert_called_once_with("er:quest:sample")
    assert numbered_quest_enabled(state, public=False) and not numbered_quest_enabled(state, public=True)
    projected = player_destinations(state, response, public=False)
    row = projected.groups[0].results[0]
    assert row.intent_section == "questline"
    assert row.intent_quest_stage.model_dump() == {"stage_id": stage_id, "display_order": 2}
    assert "intent_quest_stage" not in projected.model_dump()["weak_results"][0]
    assert "intent_quest_stage" not in player_destinations(state, response, public=True).model_dump_json()


@pytest.mark.parametrize("change", [
    "duplicate_quest", "owner", "duplicate_stage", "no_quest", "no_stage", "bad_order", "gap",
    "stage_id", "other_build", "other_quest", "visibility", "scope", "unverified_order",
    "missing_source", "hidden", "bad_version", "guide", "unreadable",
])
def test_numbered_quest_refuses_ambiguous_or_unavailable_steps_without_ordinary_quest_fallback(change):
    state, response, repo, plan = _numbered_step()
    quests = repo.questlines_for_character.return_value
    stages = repo.quest_stages_for_quest.return_value
    if change == "duplicate_quest":
        quests.append(dict(quests[0], quest_id="er:quest:second"))
    elif change == "owner":
        quests[0]["character_entity_ids"] = ["er:npc:212"]
    elif change == "duplicate_stage":
        stages[0]["stage_id"] = stages[1]["stage_id"]
    elif change == "no_quest":
        quests.clear()
    elif change == "no_stage":
        stages.pop()
    elif change == "bad_order":
        stages.reverse()
    elif change == "gap":
        stages[0]["display_order"] = 0
    elif change == "stage_id":
        stages[1]["stage_id"] = "er:quest:elsewhere:stage:s99"
    elif change == "other_build":
        stages[1]["build_id"] = "older"
    elif change == "other_quest":
        stages[1]["quest_id"] = "er:quest:other"
    elif change == "visibility":
        stages[1]["visibility"] = "withdrawn"
    elif change == "scope":
        plan = replace(plan, content_scope="dlc")
        response.effective_scope = "dlc"
    elif change == "unverified_order":
        stages[1]["field_evidence"][0]["level"] = "unknown"
    elif change == "missing_source":
        stages[1]["source_refs"] = []
    elif change == "hidden":
        repo.questline_status_for_character.return_value = "restricted"
    elif change == "bad_version":
        quests[0]["build_id"] = "older"
    elif change == "guide":
        repo.is_mod_guide = True
    elif change == "unreadable":
        repo.quest_stages_for_quest.side_effect = OSError("missing")
    assert quest_projection_candidates(plan, repository=repo, build_id="search", limit=20) == ()
    assert player_destinations(state, response, public=False).groups[0].results[0].intent_section is None


@pytest.mark.parametrize("patch", [
    {"entity_id": "er:npc:999"}, {"stage_id": None}, {"scope": "dlc"}, {"build_id": "old"},
    {"source_labels": []}, {"source_labels": [dict(REF, revision="old")]}, {"projection_fields": ["questline.name"]},
])
def test_another_quest_document_cannot_supply_the_selected_steps_evidence(patch):
    _, _, repo, plan = _numbered_step()
    repo.search_quest_projection.return_value[1].update(patch)
    assert quest_projection_candidates(plan, repository=repo, build_id="search", limit=20) == ()


@pytest.mark.parametrize("change", ["stage", "row_build", "version", "source", "profile", "player", "search", "detail"])
def test_exact_step_destinations_are_bound_to_the_selected_readable_projection(change):
    state, response, repo, _ = _numbered_step()
    if change == "stage":
        response.query_plan["diagnostics"]["quest_step_match"]["stage_id"] = "er:quest:sample:stage:s1"
    elif change == "row_build":
        repo.get_entities_many.return_value["er:npc:211"]["build_id"] = "old"
    elif change == "version":
        repo.manifest["rag_baseline"]["database_sha256"] = "other"
    elif change == "source":
        response.groups[0].results[0].source_refs = [dict(REF, revision="v1")]
    elif change == "profile":
        repo.public_only = True
    elif change == "player":
        state.ui_config.quest_player_enabled = False
    elif change == "search":
        state.search_service.quest_search_enabled = False
    elif change == "detail":
        state.detail_projection_service.quest_enabled = False
    hint = player_destinations(state, response, public=False).groups[0].results[0]
    assert hint.intent_section is None and hint.intent_quest_stage is None
