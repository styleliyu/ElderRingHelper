"""A viewport selects exact region facets. It can neither mint nor request precise positions."""
from __future__ import annotations

from collections import Counter

import pytest

from elden_rag.application import map_routes
from elden_rag.interfaces import map_points
from tests.rag.interfaces.test_map_graces import FIRST, GRACES, MARKERS, SECOND, _ref, _route
from tests.rag.interfaces.test_map_points import _bundle, _pin, atlas
from tests.rag.interfaces.test_map_routes import (
    AREA, ELSEWHERE, ITEM, OTHER, PLACE, PLACES, ROUTES, TWIN, VARIANT, _get, mounted,
)


pytestmark = pytest.mark.synthetic_contract
SELECTION = "North|South"


def test_union_uses_region_facets_and_keeps_source_and_article_identity(mounted):
    client, _, _ = mounted
    before = _get(client)
    rows = [row for row in before["items"] if row["region"] in {"North", "South"}]
    page = _get(client, regions=SELECTION)
    assert page["items"] == rows
    assert (page["total"], page["article_total"]) == (4, 2)
    assert page["methods"] == Counter(r["method"] for r in rows)
    assert page["entity_types"] == {"weapon": 4}
    assert page["scopes"] == {"base": 3, "dlc": 1}
    assert page["regions"] == [{"id": "North", "name": "北方", "total": 3},
                               {"id": "South", "name": "南方", "total": 1}]
    grouped = _get(client, regions=SELECTION, group_by="article")
    assert grouped["article_route_totals"] == {ITEM: 3, OTHER: 1}
    for field in ("methods", "scopes", "entity_types", "regions", "total", "article_total"):
        assert grouped[field] == page[field]
    assert all(r in rows for r in grouped["items"])
    variant, = _get(client, regions=SELECTION, entity_id=VARIANT, scope="base", entity_type="weapon",
                    method="merchant", q="同名武器", location="Road")["items"]
    assert variant["region"] == "South" and variant["region_id"] is None
    assert variant["entity_id"] == ITEM and variant["member_id"] == VARIANT
    assert not _get(client, regions="North|West", route_id=variant["route_id"])["items"]
    assert not _get(client, regions="North|West", acquisition_id=variant["acquisition_id"])["items"]
    at_place = _get(client, PLACES, regions=SELECTION, q="洞窟", scope="dlc")
    assert at_place["total"] == at_place["route_total"] == 1
    assert at_place["items"][0]["id"] == PLACE and at_place["items"][0]["region_id"] == AREA
    assert not _get(client, regions=f"{AREA}|{ELSEWHERE}", place_id=PLACE)["items"]
    assert _get(client) == before


def test_exact_keys_do_not_normalize_aliases_translations_or_unknown_values(mounted):
    client, _, rows = mounted
    rows.append(dict(rows[0], acquisition_id="extra", region="Scadu Altus"))
    assert _get(client, region="北方") == _get(client, region="north")
    assert _get(client, regions="North|north")["total"] == 3
    assert _get(client, regions="North|Scadu Altus")["total"] == 4
    assert _get(client, regions="North|never-return")["total"] == 3
    for path in (ROUTES, PLACES, GRACES):
        for selection in ("north|北方", "Ｎｏｒｔｈ|SOUTH", "Unknown|never-return", "Scadu  Altus|unmapped"):
            empty = _get(client, path, regions=selection)
            assert empty["availability"] == "empty" and empty["total"] == 0 and not empty["items"]
            assert not empty["next_cursor"] and not empty["scopes"] and not empty["entity_types"]
            assert "never-return" not in str(empty)


@pytest.fixture
def regional_client(mounted, monkeypatch):
    client, _, _ = mounted
    # One article spans two regions and has closer but out-of-selection references.
    rows = (
        _route(1, ITEM, _ref(FIRST, 10, 40)),
        _route(2, ITEM, _ref(FIRST, 4, 20), _ref(SECOND, 12), member=VARIANT).model_copy(
            update={"region": "South", "region_zh": "南方"}),
        _route(3, OTHER, _ref(FIRST, 15)),
        _route(4, ITEM, _ref(FIRST, 1)).model_copy(update={"region": None, "region_zh": "北方"}),
        _route(5, ITEM, _ref(FIRST, 2)).model_copy(update={"region": "West"}),
        *(_route(number, article).model_copy(update={
            "acquisition_id": None, "member_id": None, "source_kind": "place_link", "evidence_scope": "article",
            "precision": "place", "place_id": place, "region_id": parent,
        }) for number, article, place, parent in ((6, ITEM, PLACE, AREA), (7, OTHER, TWIN, ELSEWHERE))),
    )
    monkeypatch.setattr(map_routes, "_project", lambda *_: rows)
    monkeypatch.setattr(map_points, "map_points_available", lambda _: True)
    return client


def test_graces_filter_before_distance_and_grouping_without_counting_other_references(regional_client):
    client = regional_client
    page = _get(client, GRACES, regions=SELECTION, q="双塔", method="pickup", entity_type="weapon")
    assert (page["total"], page["route_total"], page["article_total"]) == (2, 3, 2)
    assert page["scopes"] == {"base": 2, "dlc": 1}
    first = next(item for item in page["items"] if item["id"] == FIRST)
    assert (first["distance_min_m"], first["distance_max_m"], first["distance_total"]) == (4, 40, 5)
    assert _get(client, GRACES, regions="South|Unknown", scope="base")["route_total"] == 1
    assert _get(client, GRACES, regions="north|Unknown")["route_total"] == 0
    params = dict(regions=SELECTION, group_by="article", grace_id=FIRST, within_m=15)
    grouped = _get(client, **params)
    assert grouped["total"] == 3 and grouped["article_route_totals"] == {ITEM: 2, OTHER: 1}
    assert [row["acquisition_id"] for row in grouped["items"]] == ["row-2", "row-3"]
    assert [row["grace_refs"][0]["distances_m"] for row in grouped["items"]] == [[4], [15]]
    assert all(len(row["grace_refs"]) == 1 for row in grouped["items"])
    assert _get(client, regions=SELECTION, grace_id=FIRST, within_m=3)["total"] == 0
    assert _get(client, grace_id=FIRST, within_m=3)["total"] == 2


@pytest.mark.parametrize(("path", "filters"), [
    (ROUTES, {}), (PLACES, {}), (GRACES, {}), (ROUTES, {"group_by": "article"}),
    (ROUTES, {"group_by": "article", "grace_id": FIRST, "within_m": 15}),
])
def test_pagination_binds_the_complete_case_sensitive_set_independent_of_order(regional_client, path, filters):
    client = regional_client
    full = _get(client, path, regions=SELECTION, **filters)
    first = _get(client, path, regions=SELECTION, limit=1, **filters)
    cursor = first["next_cursor"]
    assert cursor and first["marker_status"] == "no_verified_positions"
    assert _get(client, path, region="North")["marker_status"] == "verified_subset"
    rest = _get(client, path, regions="South|North", cursor=cursor, **filters)
    assert not rest["next_cursor"] and first["items"] + rest["items"] == full["items"]
    for page in (first, rest):
        for key in ("total", "entity_types", "scopes"):
            assert page[key] == full[key]
    for replacement in ({}, {"region": "North"}, {"regions": "north|South"}, {"regions": "North|South|Unknown"},
                        {"regions": "North|West"}, {"regions": SELECTION, "scope": "dlc"}):
        response = client.get(path, params={**filters, "cursor": cursor, **replacement})
        assert response.status_code == 409
    if "within_m" in filters:
        response = client.get(path, params={**filters, "regions": SELECTION, "within_m": 16, "cursor": cursor})
        assert response.status_code == 409


def test_invalid_region_sets_never_read_or_fall_back_to_all_routes(mounted, monkeypatch):
    client, _, _ = mounted
    monkeypatch.setattr(map_routes, "_project", lambda *_: pytest.fail("invalid selection read routes"))
    monkeypatch.setattr(map_points, "_active", lambda *_: pytest.fail("invalid selection read points"))
    for path in (ROUTES, PLACES, GRACES):
        for params in (
            {"region": "North", "regions": SELECTION}, {"region": SELECTION},
            [("regions", SELECTION), ("regions", "East|West")],
            *({"regions": value} for value in (
                "", "North", "North|", "|South", "North||South", "North|South|North", "North| South",
                "North |South", " North|South", "North|South ", "North|\tSouth", "North|\u200bSouth",
                "North|never-return\n", "North|" + "x" * 97, "|".join(str(i) for i in range(41)),
            )),
        ):
            response = client.get(path, params=params)
            assert response.status_code == 422 and "never-return" not in response.text
            assert response.headers["cache-control"] == "private, no-store"
        denied = client.get(path, params={"regions": SELECTION}, headers={"Via": "proxy"}).json()
        assert denied["availability"] == "no_data" and not denied["items"]


def test_maximum_region_selection_and_explicit_marker_refusal(mounted, monkeypatch):
    client, _, _ = mounted
    monkeypatch.setattr(map_points, "_active", lambda *_: pytest.fail("multi-region query read points"))
    for path in (ROUTES, PLACES, GRACES):
        assert _get(client, path, regions=SELECTION)["marker_status"] == "no_verified_positions"
    maximum = "|".join(str(i).zfill(96) for i in range(40))
    assert _get(client, regions=maximum)["total"] == 0
    assert _get(client, regions="North|" + maximum.split("|", 1)[1])["total"] == 3
    assert _get(client, regions="North|" + "🌙" * 96)["total"] == 3
    assert client.get(ROUTES, params={"regions": "North|" + "🌙" * 97}).status_code == 422
    for params in ({"regions": SELECTION}, {"regions": "North"}, {"regions": maximum},
                   {"region": SELECTION}, {"region": "North", "regions": SELECTION},
                   [("regions", "North"), ("regions", "South")]):
        response = client.get(MARKERS, params=params)
        assert response.status_code == 422 and "sheets" not in response.text


def test_direct_map_query_cannot_express_empty_or_ambiguous_sets():
    for keys in ((), ("North",), ("North", "North"), ("North", "South|West"), ("North", " ")):
        with pytest.raises(map_routes.InvalidMapRegions):
            map_routes.MapQuery(regions=keys)
    with pytest.raises(map_routes.InvalidMapRegions):
        map_routes.MapQuery(region="North", regions=("North", "South"))


def test_verified_single_region_points_stay_isolated_from_viewport_reads(atlas, tmp_path, monkeypatch):
    _pin(tmp_path, monkeypatch, *_bundle())
    client = atlas.client
    assert _get(client, region="North")["marker_status"] == "verified_subset"
    north = _get(client, MARKERS, region="North")
    assert north["availability"] == "available"
    with monkeypatch.context() as context:
        context.setattr(map_points, "_active", lambda *_: pytest.fail("viewport touched the verified point package"))
        selected = _get(client, regions=SELECTION)
        assert selected["total"] == 4 and selected["marker_status"] == "no_verified_positions"
        assert _get(client, regions="South|Unknown", scope="dlc")["total"] == 1
        assert client.get(MARKERS, params={"regions": SELECTION}).status_code == 422
    assert _get(client, MARKERS, region="North") == north
    assert atlas.scans == ["detail"]
