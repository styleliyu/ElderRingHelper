"""Request-scoped acquisition corrections must leave prepared retrieval inputs untouched."""
from __future__ import annotations

from contextlib import nullcontext
from contextvars import Context
from dataclasses import replace
from pathlib import Path

import pytest

from elden_rag.domain import acquisition
from elden_rag.retrieval import structured
from elden_rag.retrieval.base import SearchRequest, StructuredFilters
from elden_rag.retrieval.structured import StructuredRetriever
from elden_rag.storage import ReadOnlyRepository
from elden_rag.storage.acquisition_repairs import AcquisitionRepairs
from elden_rag.storage.local_repairs import use_repairs
from elden_rag.storage.relation_reads import RemembranceOffers


pytestmark = pytest.mark.synthetic_contract
FIXTURE = Path(__file__).resolve().parents[3] / "tests/fixtures/synthetic_release/release-manifest.json"
OLD = "demo:weapon:ember-blade"
NEW = "demo:shield:tide-shield"
REGION = SearchRequest("宁姆格福", filters=StructuredFilters(region="Limgrave", acquisition_type="boss_reward"))


@pytest.fixture
def rewards(tmp_path, monkeypatch):
    with ReadOnlyRepository.open_manifest(FIXTURE) as repo:
        repo.database_path = tmp_path / "knowledge.sqlite3"
        seed = next(repo.iter_retrieval_acquisitions())
        original = dict(seed, entity_id=OLD, acquisition_id="er-ap:wrong", region="Limgrave",
                        location="Lost Ruins", acquisition_type="boss_reward")
        rows = (
            original,
            dict(original, acquisition_id="er-ap:independent", location="North Gate"),
            dict(original, acquisition_id="p10:award", entity_id=NEW, region=None, location=None),
            dict(original, acquisition_id="hidden", acquisition_type="remembrance_exchange"),
        )
        corrected = dict(original, entity_id=NEW, acquisition_id="er-ap:corrected", location="Mist Tower")
        # Repository repairs see decoded rows. Structured projections retain only the narrow columns.
        decoded = dict(original, source_refs=[{"kind": "fact"}])
        corrected["source_refs"] = decoded["source_refs"]
        plan = AcquisitionRepairs(
            {"er-ap:wrong": corrected}, frozenset({"er-ap:wrong"}), {"er-ap:corrected": corrected},
            {NEW: (corrected,)}, {"er-ap:wrong": decoded},
        )
        repo.exchange_offers = RemembranceOffers(frozenset({"hidden"}), frozenset())
        monkeypatch.setattr(repo, "iter_retrieval_acquisitions", lambda: iter(rows))
        monkeypatch.setattr(repo, "iter_retrieval_facts", lambda: iter(()))
        monkeypatch.setattr(repo, "iter_retrieval_stats", lambda: iter(()))
        yield repo, plan


def _regional(channel):
    return channel.matching_acquisition_ids(REGION, lambda row: row["region"] == "Limgrave")


@pytest.mark.parametrize("prepared", [False, True])
@pytest.mark.parametrize("bound_first", [False, True])
def test_reward_ownership_precedes_limits_and_is_local_to_each_request(rewards, prepared, bound_first):
    repo, plan = rewards
    raw = {OLD: {"er-ap:wrong", "er-ap:independent"}}
    fixed = {OLD: {"er-ap:independent"}, NEW: {"er-ap:corrected"}}
    with use_repairs((repo, plan)) if bound_first else nullcontext():
        channel = StructuredRetriever(repo)
        if prepared:
            channel.write_projection()
            channel = StructuredRetriever(repo)
        assert channel.prepared is prepared
        assert _regional(channel) == (fixed if bound_first else raw)
    assert _regional(channel) == raw
    with use_repairs((repo, plan)):
        assert _regional(channel) == fixed
        assert Context().run(_regional, channel) == raw
        assert channel.matching_acquisition_ids(REGION, lambda row: "source_refs" in row) == {}
        assert channel.matching_acquisition_ids(REGION, lambda row: row["region"] is None) == {NEW: {"p10:award"}}
        for association in (False, True):
            def search(query):
                return channel.retrieve(query, association_only=association)

            hits = search(REGION)
            assert [(hit.entity_id, hit.evidence_ids) for hit in hits] == [
                (NEW, ("er-ap:corrected",)), (OLD, ("er-ap:independent",)),
            ]
            assert search(replace(REGION, limit=1)) == hits[:1]
            assert search(replace(REGION, allowed_entity_ids=frozenset({OLD}))) == hits[1:]
            assert search(replace(REGION, entity_types=("shield",))) == hits[:1]
            assert search(replace(REGION, stat_context="pvp")) == ()
            assert search(SearchRequest("Tide-mark Shield"))[0].evidence_ids == ("er-ap:corrected", "p10:award")
            assert search(SearchRequest("Emberstar Blade"))[0].evidence_ids == ("er-ap:independent",)
    assert _regional(channel) == raw
    assert [row["acquisition_id"] for row in channel._acquisitions] == [
        "er-ap:wrong", "er-ap:independent", "p10:award", "hidden",
    ]


def test_page_predicate_only_reads_the_rebound_members_and_their_independent_records(rewards):
    repo, plan = rewards
    channel = StructuredRetriever(repo)
    with use_repairs((repo, plan)):
        for member, records, visible in (
            (OLD, ["er-ap:independent"], {"er-ap:independent"}),
            (NEW, ["er-ap:corrected", "p10:award"], {"er-ap:corrected"}),
        ):
            seen = []

            def in_region(row):
                assert row["entity_id"] == member
                seen.append(row["acquisition_id"])
                return row["region"] == "Limgrave"

            page = replace(REGION, allowed_entity_ids=frozenset({member}))
            assert channel.matching_acquisition_ids(page, in_region) == {member: visible}
            assert seen == records
        empty = replace(REGION, allowed_entity_ids=frozenset())
        assert channel.matching_acquisition_ids(empty, lambda _: pytest.fail("empty page")) == {}


def test_site_tokens_are_rebound_without_carrying_over_discarded_locations(rewards):
    repo, plan = rewards
    channel = StructuredRetriever(repo)
    old = ("宁姆格福", "lost", "遗迹")
    new = ("宁姆格福", "mist", "塔")
    assert channel.acquisition_keyword_matches(REGION, old)[0].evidence_ids == ("er-ap:wrong",)
    with use_repairs((repo, plan)):
        assert channel.acquisition_keyword_matches(REGION, old) == ()
        assert channel.acquisition_keyword_matches(REGION, new)[0].evidence_ids == ("er-ap:corrected",)
        for association in (False, True):
            for site, expected in (("Lost Ruins", []), ("Mist Tower", [NEW])):
                request = SearchRequest(site, filters=StructuredFilters(location=site))
                hits = channel.retrieve(request, association_only=association)
                assert [hit.entity_id for hit in hits] == expected
        with use_repairs((object(), plan)):
            assert not channel.acquisition_keyword_matches(REGION, new)
        assert channel.acquisition_keyword_matches(REGION, new)[0].entity_id == NEW
    assert not channel.acquisition_keyword_matches(REGION, new)


def test_discarded_location_never_matches_but_region_remains_readable(rewards):
    repo, plan = rewards
    channel = StructuredRetriever(repo)
    plan.replacements["er-ap:wrong"]["location"] = None
    with use_repairs((repo, plan)):
        assert _regional(channel)[NEW] == {"er-ap:corrected"}
        assert not channel.acquisition_keyword_matches(REGION, ("宁姆格福", "lost", "遗迹"))
        for association in (False, True):
            request = SearchRequest("Lost Ruins", filters=StructuredFilters(location="Lost Ruins"))
            assert channel.retrieve(request, association_only=association) == ()


def test_switching_plans_replaces_field_postings_for_the_same_source_offset(rewards):
    repo, plan = rewards
    channel = StructuredRetriever(repo)
    corrected = dict(plan.by_id["er-ap:corrected"], region="Caelid")
    alternate = replace(plan, replacements={"er-ap:wrong": corrected},
                        by_id={"er-ap:corrected": corrected}, by_entity={NEW: (corrected,)})
    query = SearchRequest("盖利德", filters=StructuredFilters(region="Caelid"))
    with use_repairs((repo, plan)):
        assert not channel.retrieve(query)
        with use_repairs((repo, alternate)):
            for association in (True, False):
                hits = channel.retrieve(query, association_only=association)
                assert [(hit.entity_id, hit.evidence_ids) for hit in hits] == [(NEW, ("er-ap:corrected",))]
                assert [hit.entity_id for hit in channel.retrieve(REGION, association_only=association)] == [OLD]
            assert channel.acquisition_keyword_matches(query, ("盖利德", "mist", "塔"))[0].entity_id == NEW
        assert not channel.retrieve(query)
        assert _regional(channel)[NEW] == {"er-ap:corrected"}


def test_unverified_source_and_hidden_replacement_never_resurrect_old_owner(rewards, monkeypatch):
    repo, plan = rewards
    channel = StructuredRetriever(repo)
    invalid = replace(plan, _originals={"er-ap:wrong": dict(plan._originals["er-ap:wrong"], entity_id=NEW)})
    with use_repairs((repo, invalid)):
        assert _regional(channel) == {OLD: {"er-ap:independent"}}
    with use_repairs((repo, plan)):
        monkeypatch.setattr(repo, "public_only", True)
        assert _regional(channel) == {OLD: {"er-ap:wrong", "er-ap:independent"}}
        monkeypatch.setattr(repo, "public_only", False)
        repo.exchange_offers = RemembranceOffers(frozenset({"hidden", "er-ap:corrected"}), frozenset())
        assert _regional(channel) == {OLD: {"er-ap:independent"}}


@pytest.fixture
def methods(rewards, monkeypatch):
    repo, plan = rewards
    rows = tuple(repo.iter_retrieval_acquisitions())
    compact = dict(rows[0], acquisition_id="er-ap:lot", acquisition_type="pickup",
                   region="Caelid", location="Bright Tower")
    independent = dict(compact, acquisition_id="er-ap:other", region="Limgrave", location="North Gate")
    original = dict(next(repo.iter_acquisitions()), **compact)
    updated = dict(original, acquisition_type="chest", source_refs=[{"kind": "fact", "source_id": "scene"}])
    monkeypatch.setattr(repo, "iter_retrieval_acquisitions", lambda: iter((*rows, compact, independent)))
    yield repo, replace(plan, _originals={**plan._originals, "er-ap:lot": original},
                        method_updates={"er-ap:lot": updated})


@pytest.mark.parametrize("prepared", [False, True])
@pytest.mark.parametrize("method", ["chest", "quest_reward"])
def test_method_replaces_only_its_posting_and_keeps_the_original_record_id(methods, prepared, method):
    repo, plan = methods
    plan.method_updates["er-ap:lot"]["acquisition_type"] = method
    if prepared:
        StructuredRetriever(repo).write_projection()
    channel = StructuredRetriever(repo)
    assert channel.prepared is prepared
    raw = channel._acquisitions
    request = SearchRequest(method, filters=StructuredFilters(acquisition_type=method))
    old = SearchRequest("pickup", filters=StructuredFilters(acquisition_type="pickup"))
    region = SearchRequest("盖利德", filters=StructuredFilters(region="Caelid", acquisition_type=method))
    elsewhere = SearchRequest("宁姆格福", filters=StructuredFilters(region="Limgrave", acquisition_type=method))

    def hits(query, association=False):
        return [(item.entity_id, item.evidence_ids) for item in channel.retrieve(query, association_only=association)]

    assert hits(request) == []
    both = [(OLD, ("er-ap:lot", "er-ap:other"))]
    assert hits(old) == both
    with use_repairs((repo, plan)):
        for association in (True, False):
            assert hits(request, association) == hits(region, association) == [(OLD, ("er-ap:lot",))]
            assert hits(elsewhere, association) == []
            assert hits(old, association) == [(OLD, ("er-ap:other",))]
            assert hits(replace(request, allowed_entity_ids=frozenset({NEW})), association) == []
        assert _regional(channel) == {OLD: {"er-ap:independent", "er-ap:other"}, NEW: {"er-ap:corrected"}}
        assert channel.matching_acquisition_ids(request, lambda row: row["acquisition_type"] == method) == {
            OLD: {"er-ap:lot"},
        }
        assert not channel.matching_acquisition_ids(request, lambda row: "source_refs" in row)
        clues = ("盖利德", "bright", "塔")
        assert channel.acquisition_keyword_matches(request, clues)[0].evidence_ids == ("er-ap:lot",)
        assert channel.acquisition_keyword_matches(old, clues) == ()
        assert Context().run(hits, old) == both
        with use_repairs((object(), plan)):
            assert hits(request) == []
        assert hits(request) == [(OLD, ("er-ap:lot",))]
    assert hits(old) == both
    assert channel._acquisitions is raw and raw[-2]["acquisition_type"] == "pickup"


@pytest.mark.parametrize("bound_first", [True, False])
def test_method_change_cannot_restore_a_disputed_landmark(methods, monkeypatch, bound_first):
    repo, plan = methods
    original = plan._originals["er-ap:lot"]
    monkeypatch.setattr(acquisition, "_LANDMARK_BUILDS", (repo.build_id,))
    monkeypatch.setattr(acquisition, "_LANDMARK_CONFLICTS", {
        (OLD, original["source_record_id"]): acquisition._landmark_fingerprint(original),
    })
    monkeypatch.setattr(structured, "DISPUTED_PLACE_MEMBERS", {OLD})

    def complete_rows(ids):
        active = repo.acquisition_repairs
        return {OLD: (active.project(original) if active else original,)}

    monkeypatch.setattr(repo, "acquisitions_for_entities", complete_rows)
    channel = StructuredRetriever(repo)
    for enabled in (bound_first, not bound_first, bound_first):
        with use_repairs((repo, plan)) if enabled else nullcontext():
            method = "chest" if enabled else "pickup"
            missing = SearchRequest("Bright Tower", filters=StructuredFilters(location="Bright Tower"))
            current = SearchRequest("盖利德", filters=StructuredFilters(region="Caelid", acquisition_type=method))
            for association in (True, False):
                assert not channel.retrieve(missing, association_only=association)
                assert channel.retrieve(current, association_only=association)[0].evidence_ids == ("er-ap:lot",)
            assert not channel.acquisition_keyword_matches(current, ("盖利德", "bright", "塔"))
            assert not channel.matching_acquisition_ids(current, lambda row: row["location"] == "Bright Tower")


def test_stale_or_excluded_method_is_not_reintroduced(methods):
    repo, plan = methods
    channel = StructuredRetriever(repo)
    key = "er-ap:lot"
    original = dict(plan._originals[key], source_record_id="changed")
    stale = replace(plan, _originals={**plan._originals, key: original})
    with use_repairs((repo, stale)):
        assert not channel.retrieve("chest")
        assert key in channel.retrieve("pickup")[0].evidence_ids
    with use_repairs((repo, replace(plan, excluded=plan.excluded | {key}))):
        assert not channel.retrieve("chest")
        assert channel.retrieve("pickup")[0].evidence_ids == ("er-ap:other",)


def test_association_method_code_cannot_become_a_clothing_name_anchor(methods):
    repo, plan = methods
    channel = StructuredRetriever(repo)
    channel._entity_anchor_index = {**channel._entity_anchor_index, "chest": (NEW,)}
    with use_repairs((repo, plan)):
        for word in ("宝箱", "chest"):
            query = SearchRequest(word, filters=StructuredFilters(acquisition_type="chest"))
            hit, = channel.retrieve(query, association_only=True)
            assert (hit.entity_id, hit.evidence_ids) == (OLD, ("er-ap:lot",))
        named = replace(query, query="Tide-mark Shield")
        assert not channel.retrieve(named, association_only=True)
