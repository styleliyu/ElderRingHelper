"""A removed shop attribution affects only the relevant read and region."""
from __future__ import annotations

from contextlib import closing, nullcontext

import pytest

from elden_rag.application.catalog import CatalogQuery, CatalogService
from elden_rag.storage.acquisition_repairs import AcquisitionRepairs
from elden_rag.storage.local_repairs import use_repairs
from tests.rag.interfaces.test_map_routes_current import current_vanilla


_MOUNTAIN = "Mountaintops of the Giants"
_SPELLS = {"er:goods:7001", "er:goods:7020"}
_KIT = "er:goods:8500"


class _Catalog:
    build_id = "test"
    public_only = False

    def iter_entities(self):
        for key in ("one", "two", "three"):
            yield dict(entity_id=key, entity_type="weapon", name_en=key, is_dlc=False)

    def iter_acquisitions(self):
        for member in ("one", "two", "three"):
            for region in ("Altus Plateau", "Caelid"):
                yield dict(entity_id=member, region=region, acquisition_type="merchant")
        yield dict(entity_id="two", region="Altus", acquisition_type="pickup")


def _counts(result, key):
    return {item["value"]: item["count"] for item in result["facets"][key]}


@pytest.mark.synthetic_contract
def test_filtered_catalog_keeps_other_methods_and_does_not_mutate_shared_buckets():
    repo = _Catalog()
    plan = AcquisitionRepairs({}, frozenset({"a", "b"}), {}, {}, {},
                              frozenset({("one", "Altus Plateau"), ("two", "Altus Plateau")}))
    region = CatalogQuery(regions=["Altus"])
    merchant = CatalogQuery(regions=["Altus"], acquisition_types=["merchant"])
    with closing(CatalogService(repo)) as catalog:
        original = catalog.browse(merchant)
        assert original["total"] == 3
        for enabled in (True, False, True, False):
            with use_repairs((repo, plan)) if enabled else nullcontext():
                expected = {"three"} if enabled else {"one", "two", "three"}
                assert catalog.eligible_entity_ids(region) == expected | {"two"}
                assert catalog.eligible_entity_ids(merchant) == expected
                any_region = merchant.model_copy(update={"regions": []})
                assert catalog.eligible_entity_ids(any_region) == {"one", "two", "three"}
                assert catalog.browse(CatalogQuery(regions=["Caelid"], acquisition_types=["merchant"]))["total"] == 3
                page = catalog.browse(merchant)
                assert {item["id"] for item in page["items"]} == expected
                assert _counts(page, "regions") == {"Altus": len(expected), "Caelid": 3}
                assert _counts(page, "acquisition_types") == {"merchant": len(expected), "pickup": 1}
                assert _counts(catalog.summary(), "regions")["Altus"] == len(expected | {"two"})
                if not enabled:
                    assert page == original


@pytest.mark.private_current
def test_current_shop_filters_match_the_route_for_the_same_member(current_vanilla):
    client = current_vanilla
    state = client.app.state
    catalog = state.catalog_service
    request = CatalogQuery(regions=[_MOUNTAIN], acquisition_types=["merchant"])
    before = catalog.eligible_entity_ids(request)
    assert _SPELLS <= before
    with use_repairs((catalog.repository, state.repair_pair)):
        assert catalog.eligible_entity_ids(request) == before - _SPELLS
        assert _SPELLS.isdisjoint(catalog.eligible_entity_ids(CatalogQuery(regions=[_MOUNTAIN])))
        assert _SPELLS <= catalog.eligible_entity_ids(request.model_copy(update={"regions": ["Caelid"]}))
        assert _KIT in catalog.eligible_entity_ids(request.model_copy(update={"regions": ["Limgrave"]}))
        assert _counts(catalog.browse(request), "regions")[_MOUNTAIN] == len(before) - 2
    assert catalog.eligible_entity_ids(request) == before
    for member in _SPELLS:
        for region, expected in ((_MOUNTAIN, 0), ("Caelid", 1)):
            payload = dict(query=catalog.article_names[member], name_only=True,
                           regions=[region], acquisition_types=["merchant"])
            response = client.post("/v1/catalog", json=payload)
            assert response.status_code == 200
            assert response.json()["total"] == expected
            result = client.get("/v1/map/routes", params=dict(region=region, entity_id=member, method="merchant"))
            assert result.status_code == 200
            assert result.json()["total"] == expected
            for filters in (
                {"filters": {"region": region, "acquisition_type": "merchant"}},
                {"catalog_filters": {"regions": [region], "acquisition_types": ["merchant"]}},
            ):
                search = client.post("/v1/search", json={"query": payload["query"], "automatic_conditions": False,
                                                         "limit": 50, "limit_per_group": 50, **filters})
                assert search.status_code == 200
                hits = {r["entity_id"] for group in search.json()["groups"] for r in group["results"]}
                assert (member in hits) == bool(expected)
