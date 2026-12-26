"""Explicit guide comparisons need both options in a single owned passage."""

from types import SimpleNamespace

import pytest

from elden_rag.application.search_projection import description_has_subject_support
from elden_rag.retrieval.guide_evidence import GuideRequirements
from elden_rag.retrieval.guide_text import english_clues


@pytest.mark.parametrize(("query", "pair", "body"), [
    ("防守时，潮汐和晨曦质变选哪个？", ("潮汐", "晨曦"), "晨曦与潮汐质变\n\n触发条件不同。"),
    ("应该选晨曦质变还是寒潮质变？", ("晨曦", "寒潮"), "寒潮质变的代价高于晨曦。"),
    ("Compare Tide and Pale Ember affinities.", ("tide", "pale ember"), "Pale Ember and Tide infusions"),
    ("Should I choose between Tide infusion and Dawn infusion?", ("tide", "dawn"), "Dawn and Tide affinities"),
])
def test_affinity_comparison_requires_both_names_and_the_shared_context(query, pair, body):
    requirements = GuideRequirements.parse(query)
    assert requirements.affinities == pair
    assert requirements.matches(body)
    assert not requirements.matches(" ".join(pair))
    for name in pair:
        assert not requirements.matches(f"{name} 质变 infusion")


def test_affinity_comparison_keeps_version_and_word_boundaries():
    requirements = GuideRequirements.parse("In 4.5, should I pick Dawn or Tide infusion?")
    assert requirements.matches("Dawn and Tide affinities in 4.5")
    assert not requirements.matches("Dawn and Tide affinities in 4.6")
    assert not requirements.matches("Dawn and Tidesong infusions in 4.5")


def test_comparison_does_not_join_two_passages_or_borrow_an_unrelated_card():
    query = "What is the difference between Tide and Dawn affinities?"
    plan = SimpleNamespace(
        original_query=query, entity_anchor_ids=(), identity_anchor_ids=(),
        diagnostics={"guide_description": True, "guide_english_clues": english_clues(query)},
    )
    evidence = {
        i: dict(entity_ids=(owner,), evidence_type="chunk", text=text)
        for i, (owner, text) in enumerate((
            ("spell", "Tide affinities slow enemies."),
            ("spell", "Dawn affinities speed up attacks."),
            ("other", "Tide and Dawn affinities differ."),
        ))
    }
    candidate = SimpleNamespace(entity_id="spell", evidence_ids=tuple(evidence), diagnostics={})
    assert not description_has_subject_support(plan, candidate, evidence)
    evidence[2]["entity_ids"] = ("spell",)
    assert description_has_subject_support(plan, candidate, evidence)


@pytest.mark.parametrize("query", [
    "Can this bow accept a Dawn affinity?",
    "Should I choose Tide or Dawn for my starter?",
    "What other weapons can use Tide or Dawn infusion?",
    "怎样才能让大弓质变？",
    "寒潮和晨曦质变可以用在哪些武器上？",
    "潮汐和晨曦战灰该选哪个？",
])
def test_noncomparative_lookups_do_not_require_a_pair(query):
    assert not GuideRequirements.parse(query).affinities
