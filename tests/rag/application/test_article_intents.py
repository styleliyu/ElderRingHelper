"""A descriptive allegiance question needs both a formal title and a direct fact."""
from types import SimpleNamespace
from unittest.mock import Mock

import pytest

from elden_rag.application.article_intents import focus_character_request, relationship_candidates
from elden_rag.retrieval import QueryPlanner, SearchRequest


SOURCE = "demo:npc:1"
TARGET = "demo:npc:2"
REF = {"kind": "fact", "source_id": "demo", "revision": "1"}
EDGE = {
    "build_id": "current", "relationship_id": "allegiance", "relationship_type": "serves",
    "source_entity_id": SOURCE, "target_entity_id": TARGET, "directionality": "directed",
    "certainty": "confirmed", "assertion_type": "direct_fact", "evidence": ["demo"], "source_refs": [REF],
}


@pytest.fixture
def index():
    people = {
        SOURCE: {"name_zh": "“青隼”艾拉", "name_en": "Ira the Falcon"},
        TARGET: {"name_zh": "魔女芙拉", "name_en": "Fora the Witch"},
    }
    for eid, row in people.items():
        row.update(entity_id=eid, entity_type="character", build_id="current", is_dlc=False, source_refs=[REF])

    def aliases(name, **kwargs):
        return [{"entity_id": SOURCE}] if name in {"艾拉", "ira"} else []

    def contains(name, **kwargs):
        return [{"entity_id": eid, "entity": row} for eid, row in people.items()
                if name in row["name_zh"] or name in row["name_en"].casefold()]

    repo = SimpleNamespace(
        build_id="current", find_alias_matches=aliases, find_name_contains=Mock(side_effect=contains),
        relations_for_entities=Mock(return_value={SOURCE: [dict(EDGE)]}),
        get_entities_many=Mock(side_effect=lambda ids: {eid: people[eid] for eid in ids if eid in people}),
    )
    return SimpleNamespace(
        repository=repo, people=people, entity_metadata=people.get,
        eligible_entity_ids=lambda r: frozenset(people) if r.allowed_entity_ids is None else r.allowed_entity_ids,
    )


def _focus(index, text="艾拉效忠哪位魔女", **options):
    request = SearchRequest(text, **options)
    return focus_character_request(QueryPlanner().plan(request), request, index)


@pytest.mark.parametrize("text", [
    "艾拉效忠于哪一位女巫？", "艾拉为哪位魔女效命", "青隼侍奉哪位女巫", "“青隼”追随哪位魔女",
    "Which witch does Ira serve?", "What witch does the Falcon follow?", "Which witch does Ira swear fealty to?",
    "青隼艾拉侍奉的主人是哪位女巫", "青隼艾拉效忠的魔女是谁？", "哪位魔女是艾拉追随的主人",
    "艾拉效忠的对象是哪一名魔女", "Ira serves which witch?", "The Falcon follows what witch?",
    "青隼 艾拉 侍奉的主人 是 哪位女巫", "艾拉追随的那位魔女是谁", "艾拉向哪位女巫效忠",
])
def test_allegiance_description_returns_the_same_direct_edge_for_both_people(index, text):
    plan = _focus(index, text)
    assert plan.diagnostics["relation_scope"]["subject_ids"] == (SOURCE,)
    hits = relationship_candidates(plan, index)
    assert {hit.entity_id for hit in hits} == {SOURCE, TARGET}
    assert all(hit.evidence_ids == ("allegiance",) for hit in hits)
    assert all(hit.diagnostics["relation_endpoints"] == (SOURCE, TARGET) for hit in hits)
    index.repository.relations_for_entities.assert_called_once_with((SOURCE,))
    index.repository.get_entities_many.assert_called_once_with({SOURCE, TARGET})


@pytest.mark.parametrize(("text", "key"), [
    ("青隼骑士效忠哪位女巫", "青隼"), ("Which witch does the Falcon warrior serve?", "falcon"),
])
def test_an_extra_role_is_not_presented_as_a_verified_name_or_fact(index, text, key):
    plan = _focus(index, text)
    assert plan.keywords == (key,) and plan.request.query == key
    chip = plan.diagnostics["query_conditions"]["applied"][-1]
    assert chip["id"] == "question" and "未核实" in chip["label"] and "unverified" in chip["label_en"]
    assert len(relationship_candidates(plan, index)) == 2


@pytest.mark.parametrize("text", ["艾拉效忠谁", "艾拉为谁效力", "艾拉向谁效忠", "Who does Ira serve?"])
def test_plain_role_keeps_only_the_other_person(index, text):
    hit, = relationship_candidates(_focus(index, text), index)
    assert hit.entity_id == TARGET
    index.repository.find_name_contains.assert_not_called()


@pytest.mark.parametrize("text", ["谁为青隼艾拉效力", "谁为艾拉效命", "谁向艾拉效忠", "Who serves Ira?"])
def test_querying_a_master_returns_only_the_person_serving_them(index, text):
    assert not relationship_candidates(_focus(index, text), index)
    index.repository.relations_for_entities.return_value[SOURCE][0].update(
        source_entity_id=TARGET, target_entity_id=SOURCE,
    )
    hit, = relationship_candidates(_focus(index, text), index)
    assert hit.entity_id == TARGET


@pytest.mark.parametrize("name", ["“青隼”艾拉", "「青隼」艾拉"])
def test_an_unquoted_whole_name_works_with_and_without_a_target_title(index, name):
    index.people[SOURCE]["name_zh"] = name
    for query in ("青隼艾拉追随谁", "青隼艾拉侍奉的主人是谁", "青隼 艾拉 效忠 谁"):
        hit, = relationship_candidates(_focus(index, query), index)
        assert hit.entity_id == TARGET and hit.evidence_ids == ("allegiance",)
    for query in ("青隼艾拉为哪位魔女效命", "青隼艾拉效忠的是哪位魔女"):
        assert len(relationship_candidates(_focus(index, query), index)) == 2


@pytest.mark.parametrize(("formal", "plain"), [("“青隼”艾拉·菲尔", "青隼艾拉·菲尔"), ("“青隼”Ａ", "青隼A")])
def test_an_unquoted_personal_name_retains_its_separator_or_letter(index, formal, plain):
    index.people[SOURCE]["name_zh"] = formal
    hit, = relationship_candidates(_focus(index, f"{plain}效忠于谁"), index)
    assert hit.entity_id == TARGET
    assert not relationship_candidates(_focus(index, "青隼艾拉菲尔效忠于谁"), index)


@pytest.mark.parametrize("subject", ["隼艾拉", "青隼艾", "青隼和艾拉", "青隼艾拉骑士", "青隼艾拉的朋友"])
def test_unquoted_title_cannot_be_partial_reordered_or_extended(index, subject):
    assert not relationship_candidates(_focus(index, f"{subject}侍奉的主人是哪位女巫"), index)


def test_ambiguous_unquoted_name_and_another_form_cannot_lend_their_edge(index):
    index.people["other"] = dict(index.people[SOURCE], entity_id="other", name_zh="「青隼」艾拉")
    assert not relationship_candidates(_focus(index, "青隼艾拉效忠的女巫是谁"), index)
    index.people[SOURCE]["identity_id"] = index.people["other"]["identity_id"] = "shared"
    index.people["other"]["name_zh"] = "「白隼」艾拉"
    plan = _focus(index, "白隼艾拉效忠哪位魔女")
    assert plan.diagnostics["relation_scope"]["subject_ids"] == ("other",)
    assert not relationship_candidates(plan, index)


@pytest.mark.parametrize("text", [
    "青隼艾拉效忠并协助的魔女是谁", "艾拉为哪位女巫效命并听从其安排",
    "艾拉不侍奉哪位女巫", "艾拉效忠的主人不是谁", "谁没有追随艾拉",
    "Which witch does Ira serve and protect?", "Who does Ira not serve?", "Who doesn't follow Ira?",
    "艾拉不为哪位女巫效力", "艾拉没有为哪位女巫效命", "艾拉没在追随谁",
    "艾拉协助并效忠的女巫是谁", "艾拉追随、守护的女巫是谁", "艾拉追随的主人并不是谁",
    "Ira does not serve which witch?", "Which witch does Ira protect and follow?",
    "艾拉效忠谁并听从其安排", "谁效忠芙拉并协助她", "谁不为芙拉效力", "艾拉不向谁效忠",
    "艾拉效忠并协助哪个女巫", "哪些人不追随艾拉",
    "Who serves Fora and assists her?", "Ira serves which witch and obeys her?",
    "Which witch does Ira serve, and why?", "Who has never served Fora?",
])
def test_unsupported_conditions_keep_the_query_instead_of_finding_an_unrelated_edge(index, text):
    plan = _focus(index, text)
    assert "relation_scope" not in plan.diagnostics
    assert plan.diagnostics["question_stopped"] and not plan.channels
    conditions = plan.diagnostics["query_conditions"]
    assert conditions["question"]["kind"] == "clarify"
    assert conditions["issues"] and conditions["issues_en"]
    assert plan.original_query == SearchRequest(text).query
    index.repository.relations_for_entities.assert_not_called()
    for options in ({"ignored_conditions": ("question",)}, {"automatic_conditions": False},
                    {"filters": {"region": "Limgrave"}}):
        assert not _focus(index, text, **options).diagnostics.get("question_stopped")


@pytest.mark.parametrize("text", [
    "Which weapons serve as both catalysts and shields?", "Who serves as a guide and merchant?",
    "Which spells follow and strike enemies?", "哪个角色提供服务并出售道具", "谁提供服务并施放祷告",
    "哪些法术会追随并攻击敌人", "哪个战灰召唤追随并攻击的灵体", "有哪些道具可以追随并攻击敌人",
])
def test_other_uses_of_service_and_follow_do_not_trigger_allegiance(index, text):
    request = SearchRequest(text)
    plan = QueryPlanner().plan(request)
    assert focus_character_request(plan, request, index) is plan


@pytest.mark.parametrize("text", ["艾拉不追随谁", "青隼艾拉效忠的魔女是谁", "青隼 艾拉 效忠 谁"])
def test_a_complete_alias_still_wins_over_an_apparent_allegiance_question(index, text):
    index.repository.find_alias_matches = Mock(side_effect=lambda q, **_: [{"entity_id": SOURCE}] if q == text else [])
    plan = _focus(index, text)
    assert not plan.diagnostics.get("question_stopped") and "relation_scope" not in plan.diagnostics


@pytest.mark.parametrize("text", ["艾拉效忠哪位女王", "Which queen does Ira serve?"])
def test_other_whole_titles_are_resolved_without_a_character_allowlist(index, text):
    index.people[TARGET].update(name_zh="“女王”芙拉", name_en="Fora the Queen")
    assert len(relationship_candidates(_focus(index, text), index)) == 2


@pytest.mark.parametrize("change", [
    {"directionality": "symmetric"}, {"relationship_type": "quest_associated_with"},
    {"source_entity_id": TARGET, "target_entity_id": SOURCE}, {"source_entity_id": "other"},
    {"source_refs": []}, {"source_refs": [dict(REF, kind="opinion")]}, {"source_refs": [dict(REF, revision="")]},
    {"certainty": "high"}, {"assertion_type": "plot_inference"}, {"evidence": []}, {"build_id": "old"},
])
def test_wrong_direction_inferred_or_unsourced_edges_cannot_return_either_person(index, change):
    index.repository.relations_for_entities.return_value[SOURCE][0].update(change)
    assert not relationship_candidates(_focus(index), index)
    assert not relationship_candidates(_focus(index, "艾拉追随谁"), index)
    index.repository.get_entities_many.assert_not_called()


@pytest.mark.parametrize(("eid", "change"), [
    (TARGET, {"name_zh": "“魔女猎人”芙拉", "name_en": "Fora the Witch-Hunter"}),
    (TARGET, {"name_zh": "魔女的侍从", "name_en": "Servant of the Witch"}),
    (TARGET, {"entity_type": "weapon"}), (TARGET, {"entity_id": "someone_else"}),
    (SOURCE, {"build_id": "old"}), (TARGET, {"source_refs": []}), (SOURCE, {"is_dlc": True}),
    (TARGET, {"is_dlc": True}), (TARGET, {"build_id": "old"}),
])
def test_both_people_must_be_sourced_in_scope_and_the_target_title_must_match(index, eid, change):
    index.people[eid].update(change)
    assert not relationship_candidates(_focus(index, content_scope="base"), index)


@pytest.mark.parametrize("title", ["青隼", "青隼骑士", "红隼", "隼", "青隼与艾拉"])
def test_ambiguous_partial_and_compound_titles_do_not_select_a_person(index, title):
    index.people["another"] = dict(index.people[SOURCE], entity_id="another")
    plan = _focus(index, f"{title}效忠哪位女巫")
    assert plan.request.allowed_entity_ids == frozenset()
    assert not relationship_candidates(plan, index)


@pytest.mark.parametrize("change", ["truncated", "stale", "different_owner"])
def test_one_visible_title_does_not_bypass_the_lookup_bound_or_edition(index, change):
    entity = dict(index.people[SOURCE])
    if change == "stale":
        entity["build_id"] = "old"
    if change == "different_owner":
        entity["entity_id"] = TARGET
    index.repository.find_name_contains = Mock(return_value=[
        {"entity_id": SOURCE, "entity": entity}
    ] * (33 if change == "truncated" else 1))
    assert not relationship_candidates(_focus(index, "青隼效忠哪位魔女"), index)


def test_the_title_must_belong_to_the_endpoint_on_this_edge(index):
    index.people["other"] = dict(index.people[TARGET], entity_id="other")
    index.people[TARGET].update(name_zh="“女王”芙拉", name_en="Fora the Queen")
    index.repository.relations_for_entities.return_value[SOURCE].append(
        dict(EDGE, relationship_id="different", target_entity_id="other", relationship_type="sibling_of")
    )
    assert not relationship_candidates(_focus(index), index)


def test_descriptive_focus_honors_manual_and_ignored_conditions_and_rejects_extra_predicates(index):
    plan = _focus(index, allowed_entity_ids=frozenset([TARGET]))
    assert [hit.entity_id for hit in relationship_candidates(plan, index)] == [TARGET]
    for options in ({"ignored_conditions": ("question",)}, {"automatic_conditions": False},
                    {"filters": {"region": "Limgrave"}}):
        assert "relation_scope" not in _focus(index, **options).diagnostics
    for question in ("青隼为哪位魔女效命并听从其安排", "Which witch does Ira serve and protect?"):
        assert "relation_scope" not in _focus(index, question).diagnostics
