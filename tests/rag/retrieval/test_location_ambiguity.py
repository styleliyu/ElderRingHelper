"""A location type still allows multiple locations with the same label."""
from dataclasses import replace

import pytest

from elden_rag.retrieval import QueryPlanner, SearchRequest
from elden_rag.retrieval.intent import QueryIntent, load_query_rules


@pytest.mark.parametrize("query, ambiguous", [("孤城", True), ("孤城东门", False), ("孤城（南）", False)])
def test_region_type_does_not_resolve_a_bare_ambiguous_title(query, ambiguous):
    rules = replace(load_query_rules(), ambiguity_terms=("孤城",))
    plan = QueryPlanner(rules=rules).plan(SearchRequest(query, entity_types=("location",)))
    assert plan.is_ambiguous is ambiguous
    assert plan.intent is (QueryIntent.AMBIGUOUS if ambiguous else QueryIntent.LOCATION)
    assert plan.entity_types == ("location",)
