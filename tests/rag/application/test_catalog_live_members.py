"""Search, browse and counts must use current members of the selected catalogue."""
from __future__ import annotations

from contextlib import closing
from types import SimpleNamespace

import pytest

from elden_rag.application.catalog import CatalogQuery, CatalogService
from elden_rag.application.search_facets import search_catalog_members, search_facets
from elden_rag.storage.acquisition_repairs import AcquisitionRepairs
from elden_rag.storage.local_repairs import use_repairs


class _Repository:
    build_id = "fixture"
    public_only = False

    def iter_entities(self):
        for eid, name, kind in (
            ("one", "长剑", "weapon"), ("form", "寒冷长剑", "weapon"), ("two", "短剑", "weapon"),
            ("bell", "商人的铃珠", "item"), ("stone", "锻造石【2】", "material"), ("place", "古塔", "location"),
        ):
            yield dict(entity_id=eid, name_zh=name, entity_type=kind, is_dlc=eid in ("two", "form"),
                       identity_id="sword" if eid in ("one", "form") else None, identity_primary=eid == "one",
                       description="独立说明" if eid == "two" else "")

    def iter_alias_records(self):
        yield dict(entity_id="two", alias_type="alias", alias="别称", alias_id="alias:two")
        yield dict(entity_id="form", alias_type="alias", alias="冰晶", alias_id="alias:form")

    def iter_stats(self):
        for eid, value in (("one", 6), ("form", 2), ("two", 3)):
            yield dict(entity_id=eid, weight=value, context="shared")

    def iter_acquisitions(self):
        for eid, region, method in (
            ("one", "A", "chest"), ("one", "B", "merchant"), ("two", "A", "merchant"),
        ):
            yield dict(entity_id=eid, region=region, acquisition_type=method)

    def eligible_weapon_types(self, values):
        return frozenset({"one", "form", "two"}) if values == [3] else frozenset()


@pytest.fixture(params=[False, True], ids=["memory", "prepared"])
def catalog(request, tmp_path):
    repo = _Repository()
    if request.param:
        repo.database_path = tmp_path / "fixture.sqlite3"
        with closing(CatalogService(repo)) as builder:
            builder.write_projection()
    with closing(CatalogService(repo)) as service:
        assert service.prepared is request.param
        yield service


def _options(facets, kind="types"):
    return {row["value"]: row["count"] for row in facets.get(kind, ())}


def _search(catalog, ids, *, query=None, strong=None, public=True):
    return search_facets(
        catalog, query or CatalogQuery(), base_entity_ids=frozenset(ids),
        strong_entity_ids=frozenset(ids if strong is None else strong), public=public,
    )


def test_unrelated_withdrawal_does_not_require_a_second_catalogue_scan(monkeypatch):
    repo = SimpleNamespace(build_id="synthetic", public_only=True, iter_entities=lambda: iter(
        dict(entity_id=k, name_zh=k, entity_type="skill", is_dlc=False) for k in ("one", "two")
    ))
    with closing(CatalogService(repo, use_prepared=False)) as service:
        del service.member_ids["two"]
        assert _options(_search(service, {"one"})) == {"skill": 1}
        assert service.eligible_entity_ids(CatalogQuery()) == {"one"}
        monkeypatch.setattr(service, "eligible_entity_ids", lambda *_: pytest.fail("unscoped full scan"))
        assert _options(_search(service, {"one", "two"})) == {"skill": 1}
        assert not _options(_search(service, {"two"}))


@pytest.mark.parametrize("partial", [False, True])
def test_identity_only_projection_still_requires_an_indexed_owner_and_a_visible_title(partial):
    service = object.__new__(CatalogService)
    service.article_names = {"item": "长剑", "place": "古塔"}
    service._all_entity_ids = frozenset(service.article_names)
    service._canonical_by_member = {"form": "item", "item": "item", "place": "place"}
    if partial:
        service.member_ids = {"item": ("item",)}
    assert service.article_for_member("place") == "place"
    assert service.article_for_member("form") == "item"
    assert service.article_for_member("unknown") is None
    del service.article_names["item"]
    service._all_entity_ids -= {"place"}
    assert service.article_for_member("form") is None
    assert service.article_for_member("place") is None


def test_loaded_catalogue_cannot_revert_to_identity_only_when_its_registry_disappears(catalog):
    assert catalog.summary()["total"] == 5
    del catalog.member_ids
    assert catalog.article_for_member("one") is None
    assert not catalog.eligible_entity_ids(CatalogQuery())
    assert not _options(_search(catalog, {"one", "two"}))
    assert catalog.summary()["total"] == 0


@pytest.mark.parametrize("request_fields", [
    {}, {"exact_names": ["短剑"]}, {"query": "别称", "name_only": True},
    {"query": "短剑 独立说明", "require_all_terms": True}, {"scope": "dlc"},
    {"numeric_conditions": [{"field": "weight", "operator": "lt", "value": 4}]},
    {"regions": ["A"], "acquisition_types": ["merchant"]},
])
def test_withdrawal_applies_to_every_query_path_and_survives_cache_reuse(catalog, request_fields):
    query = CatalogQuery(**request_fields)
    before = catalog.eligible_entity_ids(query)
    assert "two" in before
    first = catalog.browse(query)
    assert catalog.summary()["total"] == 5
    saved = catalog.member_ids.pop("two")
    assert catalog.article_for_member("two") is None
    assert catalog.eligible_entity_ids(query) == before - {"two"}
    assert "two" not in search_catalog_members(catalog, query, public=False)
    result = catalog.browse(query)
    assert result["total"] == first["total"] - 1
    assert all(item["id"] != "two" for item in result["items"])
    assert catalog.summary()["total"] == result["category_counts"]["all"] == 4
    assert result["type_counts"]["weapon"] == 1
    assert _options(result["facets"]).get("weapon", 0) == (result["total"] if request_fields else 1)
    catalog.member_ids["two"] = saved
    assert catalog.browse(query) == first
    assert catalog.summary()["total"] == 5 and catalog.eligible_entity_ids(query) == before


def test_public_title_facets_use_only_visible_primary_titles_in_the_selected_scope(catalog):
    ids = {"one", "form", "two", "bell", "stone", "absent"}
    del catalog.member_ids["stone"]
    actual = _search(catalog, ids, query=CatalogQuery(types=["item"]))
    assert _options(actual) == {"weapon": 2, "item": 1}
    assert _options(actual, "subcategories") == {"items.bell_bearings": 1}
    assert not {"weapon_types", "armor_slots", "effects"} & actual.keys()
    assert not _options(_search(catalog, {"stone"}), "subcategories")
    assert not _options(_search(catalog, ids, query=CatalogQuery(types=["weapon"])), "subcategories")
    assert not _options(_search(catalog, ids, query=CatalogQuery(subcategories=["items.bell_bearings"]),
                                strong={"stone"}), "subcategories")


def test_unavailable_owners_are_removed_before_folding_and_manual_counts(catalog):
    ids = {"one", "form", "two"}
    query = CatalogQuery(weapon_types=["3"])
    assert _options(_search(catalog, ids, query=query, public=False), "weapon_types") == {"3": 2}
    catalog.member_ids["two"] = ()
    assert _options(_search(catalog, ids, query=query, public=False), "weapon_types") == {"3": 1}
    assert _options(_search(catalog, ids, query=query, public=False, strong={"two"}), "weapon_types") == {"3": 0}
    assert _options(_search(catalog, ids, public=False)) == {"weapon": 1}
    del catalog.member_ids["one"]
    assert not _options(_search(catalog, ids, public=False))
    assert not catalog.eligible_entity_ids(CatalogQuery(types=["weapon"]))


def test_a_removed_variant_cannot_still_admit_the_primary_by_its_inverted_index(catalog):
    narrow = CatalogQuery(numeric_conditions=[dict(field="weight", operator="lt", value=3)])
    assert catalog.eligible_entity_ids(narrow) == {"form"}
    assert _options(_search(catalog, {"form"})) == {"weapon": 1}
    catalog.member_ids["one"] = ("one",)
    assert catalog.article_for_member("form") is None
    assert catalog.article_for_member("one") == "one"
    assert not _options(_search(catalog, {"form"}))
    assert not catalog.eligible_entity_ids(narrow)
    assert not catalog.browse(narrow)["items"]
    assert catalog.eligible_entity_ids(CatalogQuery(types=["weapon"])) == {"one", "two"}


@pytest.mark.parametrize("fields", [
    {"query": "冰晶", "name_only": True}, {"query": "寒冷长剑", "require_all_terms": True},
    {"query": "寒冷长剑"},
])
def test_withdrawn_form_cannot_supply_a_cached_name_or_text_match(catalog, fields):
    request = CatalogQuery(**fields)
    before = catalog.browse(request)
    assert [r["id"] for r in before["items"]] == ["one"]
    saved = catalog.member_ids["one"]
    catalog.member_ids["one"] = ("one",)
    assert catalog.browse(request)["total"] == 0
    if request.name_only or request.require_all_terms:
        assert not catalog.eligible_entity_ids(request)
    assert "one" not in catalog._public_browse_ids("寒冷长剑")
    catalog.member_ids["one"] = saved
    assert catalog.browse(request) == before


def test_newly_inserted_member_cannot_transfer_visibility_to_another_group(catalog):
    del catalog.member_ids["two"]
    catalog.member_ids["one"] = ("one", "two", "other", "form")
    assert catalog.eligible_entity_ids(CatalogQuery(types=["weapon"])) == {"one", "form"}
    assert not catalog.article_for_member("two")
    assert not catalog.article_for_member("other")
    assert not _options(_search(catalog, {"two", "other"}))


def test_scope_flag_requires_a_live_member_in_that_scope(catalog):
    query = CatalogQuery(scope="dlc")
    saved = catalog.member_ids["one"]
    assert catalog.eligible_entity_ids(query) == {"one", "form", "two"}
    catalog.member_ids["one"] = ("one",)
    assert catalog.eligible_entity_ids(query) == {"two"}
    assert _options(_search(catalog, {"one", "two"}, query=query)) == {"weapon": 1}
    assert catalog.browse(query)["total"] == 1
    assert catalog.browse(CatalogQuery(scope="dlc", query="长剑"))["total"] == 0
    assert catalog.browse(CatalogQuery(scope="base", query="长剑"))["total"] == 1
    catalog.member_ids["one"] = saved
    assert catalog.browse(query)["total"] == 2


@pytest.mark.parametrize("warm", [False, True])
def test_local_repair_cache_does_not_retain_a_withdrawn_form_or_hide_its_restoration(catalog, warm):
    row = dict(acquisition_id="fix", build_id=catalog.build_id, entity_id="form",
               region="C", acquisition_type="boss_reward",
               source_refs=[dict(source_id="local_regulation", kind="fact", license="synthetic",
                                 usage_restrictions="local", game_version="1.17.1")])
    plan = AcquisitionRepairs(replacements={"old": row}, excluded=frozenset({"old"}),
                              by_id={"fix": row}, by_entity={"form": (row,)}, _originals={})
    query = CatalogQuery(regions=["C"], acquisition_types=["boss_reward"])
    saved = catalog.member_ids["one"]
    with use_repairs((catalog.repository, plan)):
        if warm:
            assert catalog.browse(query)["total"] == 1
        catalog.member_ids["one"] = ("one",)
        assert catalog.browse(query)["total"] == 0
        assert not catalog.eligible_entity_ids(query)
        catalog.member_ids["one"] = saved
        assert catalog.browse(query)["total"] == 1
        assert catalog.eligible_entity_ids(query) == {"one", "form"}


def test_removing_a_title_alone_hides_the_whole_group_and_selected_zero_is_preserved(catalog):
    catalog.summary()
    del catalog.article_names["one"]
    request = CatalogQuery(types=["weapon"])
    assert catalog.eligible_entity_ids(request) == {"two"}
    assert not catalog.article_for_member("form")
    assert _options(_search(catalog, {"one", "form"}, query=request)) == {"weapon": 0}
    assert catalog.summary()["total"] == 4


def test_article_totals_keep_the_same_route_intersection_when_a_neighbour_is_unlisted(catalog):
    del catalog.member_ids["two"]
    query = CatalogQuery(regions=["A"], acquisition_types=["merchant"])
    page = catalog.browse(query)
    assert not page["items"] and not catalog.eligible_entity_ids(query)
    assert _options(page["facets"], "regions") == {"A": 0, "B": 1}
    assert _options(page["facets"], "acquisition_types") == {"chest": 1, "merchant": 0}


def test_browse_filters_pages_and_global_counts_do_not_resurrect_invisible_articles(catalog):
    catalog.bind_illustrations({"one", "two"})
    catalog.summary()
    del catalog.member_ids["two"]
    del catalog.member_ids["place"]
    assert "two" not in catalog.public_search_members("长剑")
    assert "place" not in catalog.public_search_members("古塔")
    assert {r["id"] for r in catalog.names_for_browse("default")} == {"one", "bell", "stone"}
    query = CatalogQuery(types=["weapon"], limit=1, offset=1)
    page = catalog.browse(query)
    assert page["items"] == [] and page["total"] == page["type_unfiltered_total"] == 1
    assert page["category_counts"]["all"] == 3 and page["illustrated"] == 1
    assert _options(page["facets"]) == {"weapon": 1, "item": 1, "material": 1}
    assert catalog.summary()["illustrated"] == 1
    assert catalog.browse(CatalogQuery(), title_ids=frozenset({"two"}))["total"] == 0
    assert all(row["id"] not in {"two", "place"} for row in catalog.nearby_articles("one", CatalogQuery()))
