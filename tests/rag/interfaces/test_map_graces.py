"""Synthetic grace groups are searchable references, never item coordinates."""
from __future__ import annotations

from fastapi.testclient import TestClient
import pytest

from elden_rag.application import map_routes
from tests.rag.interfaces.test_map_routes import (
    ITEM, OTHER, PLACE, PLACES, ROUTES, TWIN, VARIANT, _get, mounted,
)


pytestmark = pytest.mark.synthetic_contract
GRACES = "/v1/map/graces"
MARKERS = "/v1/map/markers"
FIRST, SECOND, TEXT, SOUTH = (letter * 64 for letter in "abcd")
ARMOR = "er:armor:1"


def _ref(key, *distances):
    place = {FIRST: PLACE, SECOND: TWIN}.get(key)
    return map_routes.GraceReference(
        id=key, name="南岸" if key == SOUTH else "双塔", name_en="Twin Towers" if place else None,
        entity_id=place, identity="entity" if place else "text",
        source="nearest_grace" if place else "recorded_location", distances_m=distances,
    )


def _route(number, item, *refs, member=None, method="pickup"):
    south = item == OTHER
    return map_routes.MapRoute(
        route_id=str(number) * 64, acquisition_id=f"row-{number}", entity_id=item, member_id=member or item,
        name="护甲" if item == ARMOR else "长杖", name_en="Armor" if item == ARMOR else "Long staff",
        entity_type="armor" if item == ARMOR else "weapon", scope="base" if item == ITEM else "dlc",
        method=method, source_kind="acquisition", evidence_scope="member", precision="text",
        region="South" if south else "North", region_zh="南方" if south else "北方", region_status="recorded",
        location="Cellar", location_zh="地窖", grace_refs=refs,
    )


@pytest.fixture
def client(mounted, monkeypatch):
    monkeypatch.delenv("ELDEN_RAG_MAP_POINTS", raising=False)
    client, _, _ = mounted
    catalog = client.app.state.catalog_service
    catalog._canonical_by_member[ARMOR] = ARMOR
    catalog._all_entity_ids |= {ARMOR}
    catalog.article_names[ARMOR] = "护甲"
    catalog.article_types[ARMOR] = ["armor"]
    rows = (
        _route(5, ITEM, _ref(FIRST, 30, 60), _ref(SECOND, 1, 2)),
        _route(4, ITEM, _ref(FIRST, 10)),
        _route(9, ARMOR, _ref(FIRST, 10)),
        _route(3, ITEM, _ref(FIRST, 10), member=VARIANT, method="merchant"),
        _route(1, OTHER, _ref(TEXT, 70), _ref(SOUTH, 11)),
        _route(6, OTHER, _ref(SOUTH, 9, 50)),
        _route(8, OTHER),
    )
    monkeypatch.setattr(map_routes, "_project", lambda catalog, repo: rows)
    return client


def test_homonyms_keep_distinct_entities_and_text_without_double_counting_routes(client):
    page = _get(client, GRACES)
    assert (page["dataset_id"], page["build_id"], page["availability"]) == ("eldenring", "detail", "available")
    assert page["marker_status"] == "no_verified_positions"
    assert (page["total"], page["route_total"], page["article_total"]) == (4, 6, 3)
    assert page["entity_types"] == {"weapon": 5, "armor": 1}
    assert page["scopes"] == {"base": 3, "dlc": 3}
    groups = {row["id"]: row for row in page["items"]}
    assert set(groups) == {FIRST, SECOND, TEXT, SOUTH}
    assert sum(row["total"] for row in groups.values()) == 8
    assert groups[FIRST] == {
        "id": FIRST, "name": "双塔", "name_en": "Twin Towers", "entity_id": PLACE, "identity": "entity",
        "total": 4, "article_total": 2, "methods": {"pickup": 3, "merchant": 1},
        "entity_types": {"weapon": 3, "armor": 1}, "scopes": {"base": 3, "dlc": 1},
        "distance_min_m": 10, "distance_max_m": 60, "distance_total": 5,
    }
    assert groups[SECOND]["entity_id"] == TWIN and groups[SECOND]["distance_min_m"] == 1
    assert groups[TEXT]["identity"] == "text" and groups[TEXT]["entity_id"] is groups[TEXT]["name_en"] is None
    for key, group in groups.items():
        back = _get(client, grace_id=key)
        for field in ("total", "article_total", "methods", "entity_types", "scopes"):
            assert back[field] == group[field]
        assert all([ref["id"] for ref in row["grace_refs"]] == [key] for row in back["items"])
        assert all(row["precision"] == "text" and row["place_id"] is None for row in back["items"])
    assert _get(client, PLACES)["route_total"] == 0
    assert _get(client)["total"] == 7


def test_graces_search_names_only_and_recount_after_cross_filters(client):
    same = _get(client, GRACES, q="双塔")
    assert (same["total"], same["route_total"], same["article_total"]) == (3, 5, 3)
    assert {row["id"] for row in _get(client, GRACES, q="TWIN")["items"]} == {FIRST, SECOND}
    for text in ("北方", "地窖", "staff"):
        assert _get(client, GRACES, q=text)["availability"] == "empty"
    page = _get(client, GRACES, q="双塔", region="北方", method="pickup", entity_type="weapon", scope="base")
    assert (page["total"], page["route_total"], page["article_total"]) == (2, 2, 1)
    assert page["entity_types"] == {"weapon": 2} and page["scopes"] == {"base": 2}
    first = next(row for row in page["items"] if row["id"] == FIRST)
    assert first["methods"] == {"pickup": 2} and first["distance_total"] == 3
    text, = _get(client, GRACES, region="South", q="双塔")["items"]
    assert text["id"] == TEXT and text["distance_min_m"] == text["distance_max_m"] == 70
    shore, = _get(client, GRACES, q="南岸")["items"]
    assert (shore["id"], shore["total"], shore["article_total"], shore["distance_total"]) == (SOUTH, 2, 1, 3)
    assert _get(client, GRACES, region="South", entity_type="armor")["total"] == 0


def test_routes_sort_by_selected_grace_distance_then_article_and_route(client):
    page = _get(client, grace_id=FIRST)
    assert [row["acquisition_id"] for row in page["items"]] == ["row-9", "row-3", "row-4", "row-5"]
    assert page["items"][-1]["grace_refs"] == [_ref(FIRST, 30, 60).model_dump(mode="json")]
    second, = _get(client, grace_id=SECOND, acquisition_id="row-5")["items"]
    assert second["grace_refs"] == [_ref(SECOND, 1, 2).model_dump(mode="json")]
    both, = _get(client, route_id=second["route_id"])["items"]
    assert {ref["id"] for ref in both["grace_refs"]} == {FIRST, SECOND}
    assert _get(client, grace_id=FIRST, q="staff", location="地窖", entity_id=VARIANT)["items"] == [page["items"][1]]
    assert _get(client, grace_id=FIRST, q="Cellar", scope="dlc")["items"] == page["items"][:1]
    for query in ({"grace_id": "e" * 64}, {"grace_id": TEXT, "entity_id": ITEM},
                  {"grace_id": SECOND, "acquisition_id": "row-4"}, {"grace_id": FIRST, "q": "Twin"}):
        empty = _get(client, **query)
        assert empty["availability"] == "empty" and empty["items"] == [] and empty["total"] == 0


def test_grace_radius_is_inclusive_and_projects_only_matching_distances_without_changing_cache(client):
    full = _get(client, grace_id=FIRST)
    assert full["items"][-1]["grace_refs"][0]["distances_m"] == [30, 60]
    clipped = _get(client, grace_id=FIRST, within_m=30)
    assert clipped["total"] == 4 and clipped["items"][-1]["grace_refs"][0]["distances_m"] == [30]
    assert clipped["items"][-1]["route_id"] == full["items"][-1]["route_id"]
    below = _get(client, grace_id=FIRST, within_m=29)
    assert below["items"] == full["items"][:-1]
    assert below["methods"] == {"pickup": 2, "merchant": 1}
    assert below["scopes"] == {"base": 2, "dlc": 1}
    assert below["regions"] == [{"id": "North", "name": "北方", "total": 3}]
    assert _get(client, grace_id=FIRST, within_m=1)["total"] == 0
    assert _get(client, grace_id=FIRST, within_m=10000) == full
    assert _get(client, grace_id=FIRST) == full
    second, = _get(client, grace_id=SECOND, within_m=1)["items"]
    assert second["grace_refs"] == [_ref(SECOND, 1).model_dump(mode="json")]
    assert len(_get(client, route_id=second["route_id"])["items"][0]["grace_refs"]) == 2


def test_article_grouping_uses_the_nearest_matching_reference_and_stable_ties(client):
    grouped = _get(client, grace_id=FIRST, group_by="article", within_m=30)
    assert [row["acquisition_id"] for row in grouped["items"]] == ["row-9", "row-3"]
    assert grouped["article_route_totals"] == {ARMOR: 1, ITEM: 3}
    page = _get(client, grace_id=FIRST, group_by="article", method="pickup", scope="base", within_m=10)
    assert page["article_route_totals"] == {ITEM: 1} and page["items"][0]["acquisition_id"] == "row-4"
    south = _get(client, grace_id=SOUTH, group_by="article", within_m=11)
    assert south["article_route_totals"] == {OTHER: 2}
    assert south["items"][0]["acquisition_id"] == "row-6"
    assert south["items"][0]["grace_refs"][0]["distances_m"] == [9]
    empty = _get(client, grace_id=SOUTH, group_by="article", within_m=8)
    assert empty["article_route_totals"] == {} and empty["article_total"] == 0


def test_radius_matches_the_nearest_value_before_paging_and_only_trims_visible_rows(client, monkeypatch):
    rows = (
        _route(1, ITEM, _ref(FIRST, 75, 15)),
        _route(2, OTHER, _ref(FIRST, 5, 70)),
        _route(3, ITEM, _ref(FIRST, 30)),
    )
    monkeypatch.setattr(map_routes, "_project", lambda *_: rows)
    trimmed = []
    project = map_routes._within_radius

    def record(row, radius):
        trimmed.append(row.acquisition_id)
        return project(row, radius)

    monkeypatch.setattr(map_routes, "_within_radius", record)
    filters = dict(grace_id=FIRST, within_m=15, group_by="article", limit=1)
    first = _get(client, **filters)
    assert first["total"] == 2 and trimmed == ["row-2"]
    second = _get(client, **filters, cursor=first["next_cursor"])
    assert trimmed == ["row-2", "row-1"] and second["items"][0]["grace_refs"][0]["distances_m"] == [15]
    assert rows[0].grace_refs[0].distances_m == (75, 15)


def test_radius_cursor_cannot_switch_to_another_radius_or_group(client):
    params = {"grace_id": FIRST, "within_m": 30, "group_by": "article"}
    first = _get(client, **params, limit=1)
    token = first["next_cursor"]
    second = _get(client, **params, cursor=token)
    assert first["article_route_totals"] == {ARMOR: 1} and second["article_route_totals"] == {ITEM: 3}
    assert first["items"] + second["items"] == _get(client, **params)["items"]
    for other in ({"within_m": 31, "group_by": "article"}, {"group_by": "article"}, {"within_m": 30}, {}):
        response = client.get(ROUTES, params={"grace_id": FIRST, "cursor": token, **other})
        assert response.status_code == 409


def test_radius_and_grouping_never_enable_unavailable_data_or_other_endpoints(mounted, monkeypatch):
    client, _, _ = mounted
    monkeypatch.setattr(map_routes, "_project", lambda *_: pytest.fail("forbidden projection"))
    filters = {"grace_id": FIRST, "within_m": 30, "group_by": "article"}
    response = client.get(ROUTES, params=filters, headers={"Via": "proxy"})
    assert response.status_code == 200 and response.json()["availability"] == "no_data"
    assert response.json()["article_route_totals"] == {} and response.json()["items"] == []
    assert response.json()["marker_status"] == "no_verified_positions"
    for path in (PLACES, MARKERS, GRACES):
        for params in ({"within_m": 1}, {"group_by": "article"}, filters):
            assert client.get(path, params=params).status_code == 422
    for params in (
        {"within_m": 10}, {"group_by": "item"}, {"group_by": "never-return"},
        [("group_by", "article"), ("group_by", "article")],
        [("grace_id", FIRST), ("within_m", 1), ("within_m", 2)],
        *({"grace_id": FIRST, "within_m": bad}
          for bad in (0, -1, 10001, 1.5, "2.0", "02", "+3", "true", "", "never-return")),
    ):
        error = client.get(ROUTES, params=params)
        assert error.status_code == 422 and "never-return" not in error.text
        assert error.headers["cache-control"] == "private, no-store"


def test_pagination_binds_group_filter_grace_id_snapshot_and_verified_build(client, monkeypatch):
    for path, filters in ((GRACES, {}), (ROUTES, {"grace_id": FIRST})):
        full = _get(client, path, **filters)
        first = _get(client, path, limit=1, **filters)
        token = first["next_cursor"]
        rest = _get(client, path, cursor=token, **filters)
        assert first["items"] + rest["items"] == full["items"] and rest["next_cursor"] is None
        assert first["total"] == rest["total"] == 4 and first["article_total"] == full["article_total"]
        assert first["entity_types"] == rest["entity_types"] == full["entity_types"]
        if path == GRACES:
            assert first["route_total"] == rest["route_total"] == 6
        for endpoint, params in (
            (PLACES, {}), (ROUTES, {}), (ROUTES, {"grace_id": SECOND}),
            (path, {**filters, "scope": "base"}), (path, {**filters, "q": "塔"}),
        ):
            response = client.get(endpoint, params={"cursor": token, **params})
            assert response.status_code == 409 and response.headers["cache-control"] == "private, no-store"
        with monkeypatch.context() as patch:
            patch.setattr(map_routes, "snapshot_identity", lambda repo: ("changed",))
            assert client.get(path, params={"cursor": token, **filters}).status_code == 409
    token = _get(client, GRACES, limit=1)["next_cursor"]
    state = client.app.state
    state.detail_projection_service.repository.manifest["database_sha256"] = "d" * 64
    state.local_entry_pins["eldenring"]["detail"][1] = "d" * 64
    assert client.get(GRACES, params={"cursor": token}).status_code == 409


def test_grace_id_cannot_be_applied_to_markers_or_places(mounted, monkeypatch):
    client, _, _ = mounted
    monkeypatch.setattr(map_routes, "_project", lambda *_: pytest.fail("invalid query reached projection"))
    for path in (MARKERS, PLACES):
        assert client.get(path, params={"grace_id": FIRST}).status_code == 422


def test_invalid_grace_inputs_are_rejected_without_projection(mounted, monkeypatch):
    client, _, _ = mounted
    monkeypatch.setattr(map_routes, "_project", lambda *_: pytest.fail("invalid query reached projection"))
    for path, params in (
        (GRACES, {"grace_id": FIRST}), (GRACES, {"limit": 0}), (GRACES, {"q": "never-return" * 11}),
        (GRACES, {"entity_id": ITEM}), (GRACES, {"limit": 51}), (GRACES, {"q": "  "}),
        (GRACES, {"scope": "never-return"}), (GRACES, {"entity_type": "location"}),
        (GRACES, [("method", "pickup"), ("method", "merchant")]),
        (ROUTES, {"grace_id": FIRST.upper()}), (ROUTES, {"grace_id": FIRST[:-1]}),
        (ROUTES, {"grace_id": "never-return"}), (ROUTES, [("grace_id", FIRST), ("grace_id", SECOND)]),
    ):
        response = client.get(path, params=params)
        assert response.status_code == 422 and "never-return" not in response.text
        assert response.headers["cache-control"] == "private, no-store"


def test_cold_and_cached_grace_queries_require_local_pinned_vanilla(client, monkeypatch):
    endpoints = ((GRACES, {}), (ROUTES, {"grace_id": FIRST}))
    remote = TestClient(client.app, base_url="http://127.0.0.1", client=("192.0.2.1", 3000))
    with monkeypatch.context() as patch:
        patch.setattr(map_routes, "_project", lambda *_: pytest.fail("unauthorized projection"))
        for path, params in endpoints:
            assert _get(remote, path, **params)["availability"] == "no_data"
    assert _get(client, GRACES)["total"] == 4
    for path, params in endpoints:
        denied = client.get(path, params=params, headers={"Via": "proxy"})
        assert denied.json()["availability"] == "no_data" and denied.json()["items"] == []
        assert denied.headers["cache-control"] == "private, no-store"
        with monkeypatch.context() as patch:
            patch.setenv("ELDEN_RAG_PUBLIC_BASE_URL", "https://outside.example")
            assert _get(client, path, **params)["availability"] == "no_data"
        with monkeypatch.context() as patch:
            patch.setattr(client.app.state, "local_entry_pins", {})
            assert _get(client, path, **params)["availability"] == "no_data"
    state = client.app.state
    state.dataset_id = "convergence"
    state.search_service.serving_dataset_id = state.detail_projection_service.serving_dataset_id = state.dataset_id
    for path, params in endpoints:
        assert _get(client, path, **params)["availability"] == "no_data"
