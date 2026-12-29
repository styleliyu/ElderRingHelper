"""Reclassifying a pickup changes its own catalog support, never another route."""
from __future__ import annotations

from collections import Counter
from contextlib import closing
from dataclasses import replace

import pytest

from elden_rag.application.catalog import CatalogQuery, CatalogService
from elden_rag.application.catalog_builder import REGION_ALIASES
from elden_rag.storage.acquisition_repairs import AcquisitionRepairs
from elden_rag.storage.local_repairs import active_repairs, use_repairs
from tests.rag.interfaces.test_map_routes_current import current_vanilla
from tests.rag.storage.test_acquisition_quarantine import HIDDEN as WITHDRAWN_PICKUPS


def _row(key, member, region, method="pickup"):
    evidence = dict(source_id="local_regulation", kind="fact", license="synthetic",
                    usage_restrictions="local", game_version="1.17.1")
    return dict(acquisition_id=key, build_id="test", entity_id=member, region=region,
                acquisition_type=method, source_refs=[evidence])


_CHANGES = {
    "a": ("alone", "Altus Plateau", "chest"),
    "b": ("variant", "Altus Plateau", "chest"),
    "c": ("scene", "Altus Plateau", "chest"),
    "d": ("other", "Altus Plateau", "quest_reward"),
    "e": ("double", "Altus Plateau", "quest_reward"),
    "f": ("double", "Altus", "chest"),
    "g": ("nowhere", None, "quest_reward"),
    "h": ("partial", "Altus Plateau", "chest"),
}


class _Repository:
    build_id = "test"
    public_only = False

    def iter_entities(self):
        for name in ("alone", "primary", "variant", "scene", "other", "double", "nowhere", "partial"):
            yield dict(entity_id=name, entity_type="weapon", name_en=name, is_dlc=False,
                       identity_id="shared" if name in {"primary", "variant"} else None,
                       identity_primary=name == "primary")
        for name in ("cave", "Altus"):
            yield dict(entity_id=name, entity_type="location", name_en=name, is_dlc=False)

    def iter_acquisitions(self):
        for key, (member, region, _) in _CHANGES.items():
            yield _row(key, member, region)
        yield _row("same", "primary", "Altus")
        yield _row("other-place", "other", "Caelid")
        yield _row("no-region", "partial", None)
        yield _row("separate-chest", "alone", None, "chest")

    def enrichments_for_entity(self, member):
        links = {
            "scene": dict(relation="location", entity_id="cave", note="场景宝物；fixture"),
            "cave": dict(relation="region", entity_id="Altus"),
        }
        return [dict(kind="geography", data={"links": [links[member]]})] if member in links else []


def _plan():
    changed = {key: _row(key, *values) for key, values in _CHANGES.items()}
    old = {key: {**row, "acquisition_type": "pickup"} for key, row in changed.items()}
    return AcquisitionRepairs({}, frozenset(), {}, {}, old, method_updates=changed)


@pytest.fixture(params=[False, True], ids=["memory", "prepared"])
def catalog(request, tmp_path):
    repo = _Repository()
    repo.database_path = tmp_path / "detail.sqlite3"
    if request.param:
        with closing(CatalogService(repo)) as service:
            assert service.write_projection().is_file()
    with closing(CatalogService(repo)) as service:
        assert service.prepared is request.param
        yield service


def _counts(facets, key):
    return {row["value"]: row["count"] for row in facets[key]}


def _ids(page):
    return {row["id"] for row in page["items"]}


@pytest.mark.synthetic_contract
def test_only_remove_exhausted_pickup_support(catalog):
    pickup = CatalogQuery(acquisition_types=["pickup"])
    regional = CatalogQuery(regions=["Altus"], acquisition_types=["pickup"])
    baseline = catalog.browse(regional)
    summary = catalog.summary()
    assert _ids(baseline) == {"alone", "primary", "scene", "other", "double", "partial"}
    for _ in range(2):
        with use_repairs((catalog.repository, _plan())):
            page = catalog.browse(regional)
            assert _ids(page) == {"primary", "scene"}
            assert catalog.eligible_entity_ids(regional) == {"primary", "variant", "scene"}
            assert _counts(page["facets"], "regions") == {"Altus": 2, "Caelid": 1}
            assert _counts(page["facets"], "acquisition_types") == {"pickup": 2, "chest": 5, "quest_reward": 2}
            assert _ids(catalog.browse(pickup)) == {"primary", "scene", "other", "partial"}
            assert _counts(catalog.summary()["facets"], "acquisition_types") == {
                "pickup": 4, "chest": 5, "quest_reward": 3,
            }
            assert _counts(catalog.summary()["facets"], "regions") == _counts(summary["facets"], "regions")
            assert _ids(catalog.browse(CatalogQuery(acquisition_types=["quest_reward"]))) == {
                "other", "double", "nowhere",
            }
            assert not catalog.eligible_entity_ids(CatalogQuery(
                regions=["Caelid"], acquisition_types=["quest_reward", "chest"],
            ))
        assert catalog.browse(regional) == baseline
        assert catalog.summary() == summary


@pytest.mark.synthetic_contract
def test_search_and_facets_share_the_current_method_plan(catalog):
    plan = _plan()
    query = CatalogQuery(query="alone", regions=["Altus"], acquisition_types=["chest"])
    alternative = replace(plan, method_updates={"a": _row("a", "alone", "Altus Plateau", "quest_reward")})
    with use_repairs((catalog.repository, plan)):
        assert catalog.eligible_entity_ids(query) == {"alone", "primary", "variant", "scene", "partial", "double"}
        for request in (query, query.model_copy(update={"require_all_terms": True}),
                        query.model_copy(update={"name_only": True})):
            if request.require_all_terms or request.name_only:
                assert catalog.eligible_entity_ids(request) == {"alone"}
            assert _ids(catalog.browse(request)) == {"alone"}
            assert not _ids(catalog.browse(request.model_copy(update={"acquisition_types": ["pickup"]})))
        base = frozenset({"primary", "variant", "double"})
        scoped = catalog.facets_for_query(CatalogQuery(regions=["Altus"]), base_entity_ids=base)
        assert _counts(scoped, "acquisition_types") == {"pickup": 1, "chest": 2, "quest_reward": 1}
        with use_repairs((catalog.repository, alternative)):
            page = catalog.browse(query)
            assert _ids(page) == set()
            assert _counts(page["facets"], "acquisition_types") == {"chest": 0, "quest_reward": 1}
        assert _counts(catalog.browse(query)["facets"], "acquisition_types") == {"chest": 1}
    assert not catalog.eligible_entity_ids(query)


@pytest.mark.synthetic_contract
@pytest.mark.parametrize("fields", [
    {"build_id": "different"}, {"entity_id": "absent"}, {"acquisition_id": "stale"},
    {"source_refs": []}, {"acquisition_type": "merchant"}, {"region": "Caelid"},
])
def test_invalid_or_unbound_method_updates_are_ignored(catalog, fields):
    query = CatalogQuery(regions=["Altus"], acquisition_types=["pickup"])
    baseline = catalog.browse(query)
    plan = _plan()
    changed = replace(plan, method_updates={"a": {**plan.method_updates["a"], **fields}})
    with use_repairs((catalog.repository, changed)):
        assert catalog.browse(query) == baseline
        assert catalog.eligible_entity_ids(CatalogQuery(acquisition_types=["chest"], regions=["Caelid"])) == set()


@pytest.mark.private_current
def test_current_method_filters_match_independent_pickup_support(current_vanilla):
    state = current_vanilla.app.state
    catalog = state.catalog_service
    owners = dict(catalog.db.execute("SELECT id,canonical_id FROM member"))
    remaining = Counter(map(tuple, catalog.db.execute(
        "SELECT entity_id,region FROM acquisition WHERE method='pickup'"
    )))
    pickup = CatalogQuery(acquisition_types=["pickup"])
    before = catalog.browse(pickup)
    assert before["total"] == 1250
    original = catalog.repository.get_evidence_many(WITHDRAWN_PICKUPS)
    assert original.keys() == WITHDRAWN_PICKUPS
    with use_repairs((catalog.repository, state.repair_pair)):
        plan = active_repairs(catalog.repository)
        assert plan is not None
        assert Counter(row["acquisition_type"] for row in plan.method_updates.values()) == {
            "chest": 97, "quest_reward": 6, "enemy_drop": 19,
        }
        affected = set()
        for row in plan.method_updates.values():
            owner = owners[row["entity_id"]]
            region = REGION_ALIASES.get(row["region"], row["region"])
            assert remaining[owner, region] > 0
            remaining[owner, region] -= 1
            affected.add((owner, region))
        assert len(affected) == 121
        assert sum(remaining[key] > 0 for key in affected) == 18
        assert plan.excluded & plan.withheld_pickups.keys() == WITHDRAWN_PICKUPS
        for key, row in original.items():
            member, raw = row["entity_id"], row["region"] or ""
            assert row["acquisition_type"] == "pickup" and plan.withheld_pickups[key] == (member, raw)
            pair = owners[member], REGION_ALIASES.get(raw, raw)
            assert remaining[pair] > 0
            remaining[pair] -= 1
            if raw:
                affected.add(pair)
        visible = {owner for (owner, _), count in remaining.items() if count}
        assert len(visible) == 1158
        assert {owners[key] for key in catalog.eligible_entity_ids(pickup)} == visible
        regions = _counts(catalog.browse(pickup)["facets"], "regions")
        for region in {region for _, region in affected}:
            expected = {owner for (owner, area), count in remaining.items() if count and area == region}
            query = pickup.model_copy(update={"regions": [region]})
            assert {owners[key] for key in catalog.eligible_entity_ids(query)} == expected
            page = catalog.browse(query)
            assert page["total"] == regions.get(region, 0) == len(expected)
            assert _counts(page["facets"], "acquisition_types")["pickup"] == len(expected)
    assert catalog.browse(pickup) == before


@pytest.mark.private_current
def test_local_and_shared_region_filters_have_the_same_last_support_rule(current_vanilla):
    state = current_vanilla.app.state
    catalog, pair = state.catalog_service, state.repair_pair
    target = "er:goods:2003310"
    control = "er:goods:4660"

    def check(member, region, present):
        article = catalog.article_for_member(member)
        assert article is not None
        for methods in ([], ["pickup"]):
            query = CatalogQuery(exact_names=[catalog.article_names[article]], regions=[region],
                                 acquisition_types=methods)
            page = catalog.browse(query)
            assert (member in catalog.eligible_entity_ids(query)) is present
            assert _ids(page) == ({article} if present else set())
            assert _counts(page["facets"], "regions")[region] == int(present)

    check(target, "Scadu Altus", True)
    for plan in (pair.public_omissions, pair):
        assert plan is not None
        with use_repairs((pair.search, plan), (pair.detail, plan)):
            check(target, "Scadu Altus", False)
            check(target, "Enir Ilim", True)
            check(control, "Altus", True)
        check(target, "Scadu Altus", True)
