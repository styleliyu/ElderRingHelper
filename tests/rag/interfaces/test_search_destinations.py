"""Chapter links require a page-local match against the same mounted reader."""
from dataclasses import replace
from types import SimpleNamespace
from unittest.mock import Mock

import pytest

from elden_rag.application.article_intents import focus_character_request, numbered_quest, relationship_candidates
from elden_rag.application.related_candidates import quest_projection_candidates
from elden_rag.config import Profile
from elden_rag.domain.search import EvidenceView, ResultGroup, ResultView, SearchResponse
from elden_rag.interfaces.search_destinations import numbered_quest_enabled, player_destinations
from elden_rag.retrieval.base import SearchRequest
from elden_rag.retrieval.planner import QueryPlanner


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
            eid: {"entity_id": eid, "entity_type": "weapon" if eid == WEAPON else "character", "subcategory": "npc"}
            for eid in ids
        }),
        acquisitions_for_entities=Mock(return_value={WEAPON: [ROUTE]}),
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
                    directionality="symmetric", evidence=[{"document_id": "doc"}], relationship_id="edge:" + eid)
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
