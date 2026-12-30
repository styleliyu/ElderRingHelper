"""Two named people must match the same reviewed edge inside the requested scope."""
from types import SimpleNamespace

import pytest

from elden_rag.application.article_intents import relationship_candidates
from elden_rag.application.search_planning import _plan_query
from elden_rag.retrieval import QueryPlanner, SearchRequest


@pytest.fixture
def people():
    names = {"岚影": ["a"], "青隼": ["b"], "银河": ["c"], "星砂": ["b", "c"]}
    records = {
        eid: {"entity_id": eid, "entity_type": "character", "identity_id": eid, "is_dlc": eid == "c"}
        for eid in "abc"
    }

    def lookup(name, **kwargs):
        return [{"entity_id": eid} for eid in names.get(name, ())
                if kwargs.get("content_scope") != "base" or not records[eid]["is_dlc"]]

    def edge(kind, source, target):
        return {
            "build_id": "live", "source_entity_id": source, "target_entity_id": target,
            "directionality": "symmetric" if kind == "spouse_of" else "directed",
            "relationship_id": kind + source + target, "relationship_type": kind,
            "certainty": "confirmed", "assertion_type": "direct_fact", "evidence": ["fact"],
            "source_refs": [{"kind": "fact", "source_id": "fixture", "revision": "r1"}],
        }

    edges = [edge("spouse_of", "a", "b"), edge("child_of", "a", "c"), edge("serves", "b", "c")]
    repo = SimpleNamespace(
        build_id="live", find_alias_matches=lookup, relations_for_entities=lambda ids: {eid: edges for eid in ids},
    )
    return SimpleNamespace(
        repository=repo, entity_metadata=records.get,
        eligible_entity_ids=lambda r: frozenset(records) if r.allowed_entity_ids is None else r.allowed_entity_ids,
    )


def _query(people, text, **options):
    return _plan_query(SearchRequest(text, **options), QueryPlanner(), None, None, None, people)


@pytest.mark.parametrize("text, expected", [
    ("岚影与青隼是配偶吗？", "b"), ("青隼和岚影是不是夫妻", "a"), ("岚影是青隼的配偶吗", "b"),
    ("青隼和岚影是亲人吗", "a"), ("岚影与银河是亲属吗", "c"),
    ("岚影与银河是配偶吗", None), ("青隼跟银河是否为亲人", None),
    ("青隼效忠银河吗", "c"), ("银河效忠青隼吗", None), ("青隼追随岚影吗", None),
])
def test_pair_requires_both_endpoints_and_the_requested_direction(people, text, expected):
    plan = _query(people, text)
    assert plan.original_query == SearchRequest(text).query
    assert plan.channels == ("structured",)
    assert [candidate.entity_id for candidate in relationship_candidates(plan, people)] == ([expected] if expected else [])
    assert len(plan.diagnostics["relation_scope"]["requested_target_ids"]) == 1


@pytest.mark.parametrize("text", [
    "岚影与未收录者是配偶吗", "岚影与星砂是夫妻吗", "岚影和岚影是亲人吗", "青隼不效忠银河吗",
    "岚影和青隼不是夫妻吗", "青隼听从谁的安排", "岚影和青隼是同一个人吗",
])
def test_uncertain_or_negated_pair_does_not_reduce_to_a_single_name(people, text):
    plan = _query(people, text)
    assert plan.diagnostics.get("question_stopped") and not plan.channels
    assert plan.diagnostics["query_conditions"]["question"]["kind"] == "clarify"


def test_pair_cannot_enlarge_a_manual_scope_and_does_not_block_literal_search(people):
    text = "岚影和青隼是家人吗"
    plan = _query(people, text, allowed_entity_ids=frozenset("ac"))
    assert not relationship_candidates(plan, people)
    for options in ({"automatic_conditions": False}, {"ignored_conditions": ("question",)}):
        retry = _query(people, text, **options)
        assert not retry.diagnostics.get("relation_scope") and not retry.diagnostics.get("question_stopped")
