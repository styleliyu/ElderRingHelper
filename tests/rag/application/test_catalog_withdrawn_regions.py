"""Region support differs from method support when an entire acquisition is withdrawn."""
from __future__ import annotations

from collections import OrderedDict
from dataclasses import replace
from threading import RLock
from types import SimpleNamespace

import pytest

from elden_rag.application.catalog import CatalogQuery, CatalogService
from elden_rag.application.catalog_builder import CatalogBuilder
from elden_rag.storage.acquisition_repairs import AcquisitionRepairs
from elden_rag.storage.local_repairs import use_repairs

pytestmark = pytest.mark.synthetic_contract


def _index(rows, *, members=("owner",)):
    catalog = CatalogService.__new__(CatalogService)
    catalog.repository = SimpleNamespace(public_only=False)
    catalog.build_id = "test"
    catalog._cache_lock = RLock()
    catalog._facet_cache = OrderedDict()
    catalog._inv_facet = {}
    catalog.faction_labels = catalog.region_labels = {}
    catalog._all_entity_ids = frozenset({"owner"})
    catalog._canonical_by_member = {m: "owner" for m in members}
    catalog.member_ids = {"owner": members}
    catalog.article_names = {"owner": "owner"}
    catalog._index_acquisitions(rows)
    return catalog


def _plan(*, member="owner", whole=True, shop=False):
    return AcquisitionRepairs(
        {}, frozenset({"first"}) if whole else frozenset(), {}, {}, {},
        removed_merchant_regions=frozenset({(member, "Altus Plateau")}) if shop else frozenset(),
        withheld_pickups={"first": (member, "Altus Plateau")},
    )


def _check(catalog, region, pickup):
    owner = {"owner"}
    region_only = CatalogQuery(regions=["Altus"])
    paired = CatalogQuery(regions=["Altus"], acquisition_types=["pickup"])
    assert catalog._matching_canonical_ids(region_only) == (owner if region else set())
    assert catalog._matching_canonical_ids(paired) == (owner if pickup else set())
    by_method = catalog._acquisition_buckets(by_region=False)[1]
    assert ("owner" in by_method.get("pickup", {}).get("Altus", ())) is pickup
    for query, expected in ((region_only, region), (paired, pickup)):
        facets = catalog._compute_facets(query)
        assert {r["value"]: r["count"] for r in facets["regions"]}["Altus"] == int(expected)
    scoped = catalog.facets_for_query(paired, base_entity_ids=frozenset(owner))
    assert {r["value"]: r["count"] for r in scoped["acquisition_types"]}["pickup"] == int(pickup)
    unselected = catalog._compute_facets(CatalogQuery())
    assert ("Altus" in {r["value"] for r in unselected["regions"]}) is region


def test_whole_exclusion_differs_from_method_only_and_cache_does_not_leak():
    catalog = _index([("owner", "Altus", "pickup"), ("owner", "Caelid", "pickup"),
                      ("owner", "", "chest")])
    _check(catalog, True, True)
    for whole in (True, False, True):
        with use_repairs((catalog.repository, _plan(whole=whole))):
            _check(catalog, not whole, False)
            assert catalog._acquisition_matches(["Caelid"], ["pickup"]) == {"owner"}
            assert catalog._acquisition_matches([], ["pickup"]) == {"owner"}
        _check(catalog, True, True)


@pytest.mark.parametrize("method", ["pickup", "", None, "unknown", "invalid-fixture", "merchant", "chest"])
def test_other_local_support_survives_even_when_absent_from_method_facets(method):
    catalog = _index([("owner", "Altus", "pickup"), ("owner", "Altus", method)])
    with use_repairs((catalog.repository, _plan())):
        _check(catalog, True, method == "pickup")
        if method in ("merchant", "chest"):
            assert catalog._acquisition_matches(["Altus"], [method]) == {"owner"}
        if method in (None, "", "unknown"):
            assert not catalog._acquisition_matches(["Altus"], ["unknown"])


@pytest.mark.parametrize("other,kept", [
    ([], False), ([("owner", "Altus", "")], True), ([("owner", "Altus", "unknown")], True),
    ([("owner", "Altus", "crafting")], True), ([("owner", "Caelid", "chest")], False),
])
def test_merchant_and_pickup_withdrawals_share_the_last_support_check(other, kept):
    catalog = _index([("owner", "Altus", "pickup"), ("owner", "Altus", "merchant"),
                      ("owner", "Caelid", "merchant"), *other])
    with use_repairs((catalog.repository, _plan(shop=True))):
        _check(catalog, kept, False)
        assert not catalog._acquisition_matches(["Altus"], ["merchant"])
        assert catalog._acquisition_matches(["Caelid"], ["merchant"]) == {"owner"}
    with use_repairs((catalog.repository, _plan(shop=True, whole=False))):
        _check(catalog, True, False)


@pytest.mark.parametrize("method", ["", None, "unknown"])
def test_merchant_only_removal_cannot_erase_an_untyped_region(method):
    catalog = _index([("owner", "Altus", "merchant"), ("owner", "Altus", method)])
    plan = replace(_plan(shop=True), withheld_pickups={})
    with use_repairs((catalog.repository, plan)):
        _check(catalog, True, False)


@pytest.mark.parametrize("whole,kept", [(False, True), (True, False)])
def test_two_members_collapse_to_one_article_but_their_rows_still_count(whole, kept):
    catalog = _index([("owner", "Altus", "pickup")] * 2, members=("owner", "variant"))
    plan = _plan(member="variant")
    with use_repairs((catalog.repository, plan)):
        _check(catalog, True, True)
    both = replace(plan, withheld_pickups={**plan.withheld_pickups, "second": ("owner", "Altus")},
                   excluded=frozenset({"first", "second"}) if whole else plan.excluded)
    with use_repairs((catalog.repository, both)):
        _check(catalog, kept, False)


def test_absent_member_unlocated_or_excess_withdrawals_do_not_erase_a_region():
    catalog = _index([("owner", "Altus", "pickup"), ("owner", "", "pickup")])
    for targets in ({"first": ("missing", "Altus")}, {"first": ("owner", "")},
                    {"first": ("owner", "Altus"), "duplicate": ("owner", "Altus Plateau")}):
        plan = replace(_plan(), excluded=frozenset(targets), withheld_pickups=targets)
        with use_repairs((catalog.repository, plan)):
            _check(catalog, True, True)
    with use_repairs((catalog.repository, replace(_plan(), withheld_pickups={}))):
        _check(catalog, True, True)


@pytest.mark.parametrize("note,also_pickup", [
    ("场景宝物；fixture", True), ("宝箱；fixture", False), ("", False),
])
def test_geography_and_aliases_count_for_the_whole_article(note, also_pickup):
    # Run the production geography projection against a small recording sink, without an index build.
    rows = []

    def emit(sql, values):
        if sql.startswith("INSERT INTO acquisition "):
            rows.append(values)

    repo = SimpleNamespace(
        iter_entities=lambda: iter([
            {"entity_id": "owner", "entity_type": "item"},
            {"entity_id": "variant", "entity_type": "item"},
            {"entity_id": "cellar", "entity_type": "location"},
            {"entity_id": "region", "entity_type": "location", "name_en": "Altus Plateau"},
        ]),
        iter_acquisitions=lambda: iter([
            dict(entity_id="owner", region="Altus", acquisition_type="pickup"),
        ]),
        enrichments_for_entity=lambda _: (),
        iter_catalog_geography=lambda: iter([
            ("variant", [dict(entity_id="cellar", relation="location", note=note)]),
            ("cellar", [dict(entity_id="region", relation="region")]),
        ]),
    )
    builder = CatalogBuilder(repo, SimpleNamespace(execute=emit))
    builder.canonical_ids = {key: "owner" if key == "variant" else key for key in builder.by_id}
    builder._acquisitions()
    assert len(rows) == 2 and all(r[:2] == ("owner", "Altus") for r in rows)
    catalog = _index(rows, members=("owner", "variant"))
    with use_repairs((catalog.repository, _plan())):
        _check(catalog, True, also_pickup)


def _row(method, **changes):
    row = dict(build_id="test", acquisition_id="moved", entity_id="owner", region="Altus",
               acquisition_type=method, source_refs=[dict(source_id="local_regulation", kind="fact",
               license="synthetic", usage_restrictions="local", game_version="1.17.1")])
    return row | changes


def test_simultaneous_upgrade_of_a_different_pickup_keeps_its_region():
    catalog = _index([("owner", "Altus", "pickup")] * 2)
    row = _row("chest")
    with use_repairs((catalog.repository, replace(_plan(), method_updates={"moved": row}))):
        _check(catalog, True, False)
        assert catalog._acquisition_matches(["Altus"], ["chest"]) == {"owner"}


@pytest.mark.parametrize("method,valid", [("merchant", True), ("boss_reward", True), ("merchant", False)])
def test_only_a_verified_independent_destination_restores_a_region(method, valid):
    catalog = _index([("owner", "Altus", "pickup")])
    row = _row(method, build_id="test" if valid else "other")
    field = "merchant_updates" if method == "merchant" else "by_id"
    plan = replace(_plan(), **{field: {"moved": row}})
    with use_repairs((catalog.repository, plan)):
        _check(catalog, valid, False)
        assert bool(catalog._acquisition_matches(["Altus"], [method])) is valid


def test_invalid_method_update_cannot_consume_another_members_pickup():
    catalog = _index([("owner", "Altus", "pickup")] * 2, members=("owner", "variant"))
    row = _row("not-a-correction", entity_id="variant")
    with use_repairs((catalog.repository, replace(_plan(), method_updates={"moved": row}))):
        _check(catalog, True, True)
        assert not catalog._acquisition_matches(["Altus"], ["not-a-correction"])


def test_merchant_removal_is_not_proof_against_a_shared_article_or_unrelated_reader():
    catalog = _index([("owner", "Altus", "merchant"), ("owner", "Altus", "pickup")],
                     members=("owner", "variant"))
    plan = _plan(shop=True)
    with use_repairs((catalog.repository, plan)):
        _check(catalog, True, False)
        assert catalog._acquisition_matches(["Altus"], ["merchant"]) == {"owner"}
    with use_repairs((SimpleNamespace(), plan)):
        _check(catalog, True, True)
    catalog.repository.public_only = True
    with use_repairs((catalog.repository, plan)):
        _check(catalog, True, True)
