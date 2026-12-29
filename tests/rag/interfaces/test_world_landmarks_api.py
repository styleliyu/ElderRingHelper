"""Local reference API keeps article landmarks distinct from exact route evidence."""
from __future__ import annotations

from collections import Counter
from threading import RLock

import pytest

from elden_rag.application import world_landmarks as landmarks
from elden_rag.storage.world_landmarks import WorldReference
from tests.rag.interfaces.test_map_routes import AREA, ENEMY, ITEM, OTHER, PLACE, TWIN, VARIANT, mounted


pytestmark = pytest.mark.synthetic_contract
PATH = "/v1/map/landmarks"
_KEY_FIELDS = {
    "entity_id", "name", "name_en", "entity_type", "scope", "kind", "layer", "x", "y", "region", "route_total",
}


@pytest.fixture
def world(mounted, monkeypatch):
    client, db, rows = mounted
    state = client.app.state
    catalog = state.catalog_service
    catalog._name_lock = RLock()
    catalog._name_variants = {eid: () for eid in catalog.article_names}
    catalog._name_variants[ITEM] = ("Weapon alias", "暗杖", "token=private")
    catalog._name_variants[TWIN] = ("Hidden lair",)
    refs = [
        WorldReference(ITEM, "M00", 32.25, 150),
        WorldReference(VARIANT, "M00", 32.25, 150),
        WorldReference(ITEM, "M01", 32.25, 150),
        WorldReference(OTHER, "M00", 32.25, 150),
        WorldReference(PLACE, "M00", 72, 110),
        WorldReference(TWIN, "M00", 72, 110),
        WorldReference(AREA, "M10", 0, 10495.5),
        WorldReference(ENEMY, "M00", 5, 5),
        WorldReference("er:weapon:000", "M00", 18, 18),
        WorldReference(PLACE, "M00", 10496, 110),
        WorldReference(PLACE, "M00", 0, -1),
        WorldReference(TWIN, "M01", float("nan"), 1),
        WorldReference(ITEM, "M10", True, 1),
        WorldReference(OTHER, "invalid", 1, 1),
    ]
    monkeypatch.setattr(landmarks, "world_landmarks", lambda repo: tuple(refs))
    monkeypatch.setattr("elden_rag.storage.landmark_acquisitions.landmark_acquisitions", lambda repo: {
        WorldReference(ITEM, "M00", 32.25, 150): (ITEM, "row-1"),
        WorldReference(OTHER, "M00", 32.25, 150): (OTHER, "row-5"),
    })
    return client, state, refs


def _get(client, status=200, *, headers=None, params=None, **filters):
    response = client.get(PATH, params=params or filters, headers=headers)
    assert response.status_code == status, response.text[:150]
    assert response.headers["cache-control"] == "private, no-store"
    data = response.json()
    assert all(value not in response.text for value in ("private", "never-return", "C:/", "secret="))
    if status != 200:
        assert data["build_id"] is None and set(data) == {"schema_version", "code", "message", "build_id"}
        return data
    assert data["dataset_id"] == "eldenring" and data["build_id"] == "detail"
    assert set(data) == {"dataset_id", "build_id", "availability", "total", "items"}
    assert data["availability"] == ("available" if data["items"] else "empty")
    assert data["total"] == len(data["items"])
    assert all(set(p) == _KEY_FIELDS for p in data["items"])
    return data["items"]


def _ids(rows):
    return {p["entity_id"] for p in rows}


def test_world_points_deduplicate_only_same_article_layer_and_pixel_and_keep_singletons(world):
    client, _, _ = world
    params = client.app.openapi()["paths"][PATH]["get"]["parameters"]
    assert {p["name"] for p in params} == {
        "q", "entity_id", "place_id", "region", "regions", "location", "method", "entity_type",
        "scope", "route_id", "acquisition_id", "loot",
    }
    points = _get(client)
    assert Counter(p["entity_id"] for p in points) == {ITEM: 2, OTHER: 1, PLACE: 1, TWIN: 1, AREA: 1}
    assert [(p["layer"], p["x"], p["y"]) for p in points if p["entity_id"] == ITEM] == [
        ("M00", 32.25, 150), ("M01", 32.25, 150),
    ]
    assert {p["entity_id"]: p["route_total"] for p in points} == {ITEM: 4, OTHER: 4, PLACE: 2, TWIN: 1, AREA: 0}
    assert {p["entity_id"]: p["region"] for p in points} == {
        ITEM: None, OTHER: "North", PLACE: "North", TWIN: None, AREA: "North",
    }
    assert all(p["kind"] == ("place" if p["entity_type"] == "location" else "item_reference") for p in points)
    assert all(p["scope"] == "base" for p in points if p["entity_id"] == ITEM)
    assert _get(client) == points
    assert _get(client, loot="compact") == points
    assert _ids(_get(client, loot="gear")) == {ITEM, OTHER, PLACE, TWIN}
    assert not _get(client, loot="common")
    _get(client, 422, loot="typo")
    assert _get(client, entity_id=AREA) == _get(client, place_id=AREA)
    point, = _get(client, place_id=AREA)
    assert point["entity_id"] == AREA and point["route_total"] == 0 and point["layer"] == "M10"


def test_world_name_search_never_conflates_identically_named_places_or_uses_hidden_aliases(world):
    client, _, _ = world
    for word in ("同名洞窟", "cAvE"):
        places = _get(client, q=word, entity_type="location")
        assert len(places) == 2 and _ids(places) == {PLACE, TWIN}
    assert _ids(_get(client, q="Hidden lair", entity_type="location")) == {TWIN}
    for word in ("Long Staff", "暗杖", "Weapon Alias"):
        assert _ids(_get(client, q=word, entity_type="weapon")) == {ITEM}
    assert _ids(_get(client, q="同名武器", entity_type="weapon")) == {ITEM, OTHER}
    assert not _get(client, q="private")
    assert _ids(_get(client, q="北方", entity_type="location")) == {PLACE, AREA}
    assert _ids(_get(client, q="North", place_id=AREA)) == {AREA}
    assert not _get(client, q="cave", place_id=AREA)


def test_same_name_place_hints_are_local_labels_not_search_or_coordinate_evidence(world, monkeypatch):
    client, state, refs = world
    original = _get(client)
    hints = {
        PLACE: {"zh": "湖区 · 地图地标 · 近「高塔」", "en": "Lakes · Landmark · Near Tower"},
        TWIN: {"zh": "高原", "en": "Plateau"},
        ITEM: {"zh": "武器", "en": "Weapon"},
        AREA: {"zh": "单独地名", "en": "Singleton"},
    }
    monkeypatch.setattr(state.catalog_service, "article_disambiguation", hints, raising=False)
    regions = {PLACE: ("湖区", "Lakes"), TWIN: ("高原", "Plateau")}
    monkeypatch.setattr(landmarks, "_resolve_region_from_geo_and_id", lambda eid, *_: regions[eid])

    def labels(**filters):
        response = client.get(PATH, params=filters)
        assert response.status_code == 200 and response.headers["cache-control"] == "private, no-store"
        points = response.json()["items"]
        return {
            p["entity_id"]: (p["disambiguation_hint"], p["disambiguation_hint_en"])
            for p in points if "disambiguation_hint" in p
        }

    assert labels() == regions
    assert labels(place_id=PLACE) == {PLACE: ("湖区", "Lakes")}
    regions[PLACE] = ("湖区", "Other")
    assert labels() == {TWIN: ("高原", "Plateau")}
    regions[PLACE] = ("湖区", "Lakes")
    assert _ids(_get(client, q="Near Tower")) == {ITEM}
    assert _ids(_get(client, q="高塔")) == {ITEM}
    assert not _get(client, q="Plateau")
    assert not _get(client, q="高原")
    _get(client, 404, headers={"Via": "localhost"})
    with monkeypatch.context() as patch:
        patch.setenv("ELDEN_RAG_PUBLIC_BASE_URL", "https://example.invalid")
        _get(client, 404)
    for invalid in ("token=private", "", None, ["word"]):
        hints[PLACE]["en"] = invalid
        assert labels() == {TWIN: ("高原", "Plateau")}
    refs.append(WorldReference(TWIN, "M00", 42, 82))
    assert not labels()
    refs.pop()
    hints.clear()
    assert _get(client) == original


def test_world_filters_use_same_route_evidence_and_preserve_multiregion_uncertainty(world):
    client, _, _ = world
    assert _ids(_get(client, place_id=PLACE)) == {PLACE}
    assert _ids(_get(client, entity_id=PLACE)) == {PLACE}
    assert _ids(_get(client, place_id=TWIN)) == {TWIN}
    assert not _get(client, entity_id=VARIANT)
    assert _ids(_get(client, scope="base")) == {ITEM}
    assert _ids(_get(client, scope="dlc")) == {OTHER, PLACE, TWIN}
    assert _ids(_get(client, scope="unknown")) == {AREA}
    assert not _get(client, method="merchant", entity_id=ITEM)
    assert not _get(client, method="merchant", entity_id=OTHER)
    assert not _get(client, method="merchant", place_id=AREA)
    assert not _get(client, region="South", method="pickup")
    assert _ids(_get(client, region="North", entity_type="location")) == {PLACE, AREA}
    assert not _get(client, regions="North|South", method="merchant")
    assert not _get(client, regions="north|south")
    assert _get(client, regions="North|South") == _get(client, regions="South|North")
    assert _ids(_get(client, region="北方", location="Tower")) == {ITEM}
    response = client.get("/v1/map/routes", params={"acquisition_id": "row-1"}).json()
    route, = response["items"]
    selected = _get(client, route_id=route["route_id"])
    assert _ids(selected) == {ITEM}
    assert all(p["route_total"] == 1 and p["region"] is None for p in selected)
    assert [p["layer"] for p in selected] == ["M00"]
    assert selected == _get(client, acquisition_id="row-1")
    assert not _get(client, route_id=route["route_id"], acquisition_id="row-2")
    assert not _get(client, route_id="f" * 64)
    assert not _get(client, place_id=TWIN, entity_id=OTHER)


def test_world_filters_never_borrow_a_pickup_reference_from_another_source(world, monkeypatch):
    client, _, _ = world
    assert {p["layer"] for p in _get(client, entity_id=ITEM)} == {"M00", "M01"}
    assert not _get(client, acquisition_id="row-2")
    assert not _get(client, q="Road")
    assert not _get(client, method="crafting")
    assert not _get(client, region="South")
    assert [p["layer"] for p in _get(client, q="Tower", entity_type="weapon")] == ["M00"]
    for binding in ((OTHER, "row-1"), (ITEM, "row-2"), (VARIANT, "row-1"), None):
        ref = WorldReference(ITEM, "M00", 32.25, 150)
        monkeypatch.setattr("elden_rag.storage.landmark_acquisitions.landmark_acquisitions",
                            lambda repo, value=binding: {ref: value} if value else {})
        assert not _get(client, method="pickup", entity_id=ITEM)
        assert Counter(p["entity_id"] for p in _get(client, entity_id=ITEM)) == {ITEM: 2, PLACE: 1, TWIN: 1}


def test_world_does_not_borrow_points_when_the_matching_route_has_only_text(world):
    client, _, refs = world
    assert _ids(_get(client, acquisition_id="row-1")) == {ITEM}
    refs[:] = [ref for ref in refs if ref.member_id not in {ITEM, VARIANT}]
    assert not _get(client, acquisition_id="row-1")
    route, = client.get("/v1/map/routes", params={"acquisition_id": "row-1"}).json()["items"]
    assert route["entity_id"] == ITEM and route["location"] == "Near Tower"


@pytest.mark.parametrize("params", [
    [("q", "private"), ("q", "private")], {"q": " "}, {"q": "a" * 121}, {"q": "private\n"},
    {"method": "author_guide"}, {"scope": "private"}, {"entity_type": "creature"}, {"entity_id": " er:place:1"},
    {"place_id": "a" * 257}, {"unknown": "private"}, {"cursor": "private"}, {"limit": "1"}, {"region": "A|B"},
    {"regions": "A"}, {"regions": "A|A"}, {"regions": "a| b"}, {"region": "A", "regions": "A|B"},
    {"regions": "|".join("r" + str(n) for n in range(41))}, {"route_id": "private"}, {"acquisition_id": "a/b"},
])
def test_world_invalid_queries_are_private_and_never_broadened(world, params):
    client, _, _ = world
    _get(client, 422, params=params)


def test_world_rechecks_current_visibility_sources_and_permissions_including_warm_hits(world, monkeypatch):
    client, state, refs = world
    base = _get(client)
    _get(client, 404, place_id=ITEM)
    _get(client, 404, entity_id="er:weapon:private")
    for headers in ({"Via": "localhost"}, {"X-Real-IP": "127.0.0.1"}, {"CF-Connecting-IP": "127.0.0.1"},
                    {"X-Forwarded-Host": "localhost"}, {"Origin": "https://example.invalid"},
                    {"Sec-Fetch-Site": "cross-site"}, {"Host": "example.invalid"}):
        _get(client, 404, headers=headers, q="private")
    with monkeypatch.context() as patch:
        patch.setenv("ELDEN_RAG_PUBLIC_BASE_URL", "https://example.invalid")
        _get(client, 404)
    repo = state.detail_projection_service.repository
    catalog = state.catalog_service
    for obj, key, value in (
        (state, "dataset_id", "convergence"), (state.search_service, "serving_dataset_id", "convergence"),
        (state.search_service.repository, "public_only", True), (repo, "public_only", True),
        (repo, "verified_database_identity", None), (repo, "is_mod_guide", True), (repo, "build_id", "private"),
        (state, "local_entry_pins", {}), (catalog, "build_id", "private"),
    ):
        with monkeypatch.context() as patch:
            patch.setattr(obj, key, value)
            _get(client, 404)
    with monkeypatch.context() as patch:
        patch.setitem(repo.manifest["rag_baseline"], "build_id", "private")
        _get(client, 404)
    with monkeypatch.context() as patch:
        patch.setitem(repo.manifest["options"]["entry_content"], "withdrawn", True)
        _get(client, 503)
    with monkeypatch.context() as patch:
        patch.setattr(catalog, "_all_entity_ids", catalog._all_entity_ids - {ITEM})
        assert ITEM not in _ids(_get(client))
    with monkeypatch.context() as patch:
        patch.setitem(catalog.article_names, ITEM, "C:/private")
        assert ITEM not in _ids(_get(client))
    assert _get(client) == base
    refs.clear()
    _get(client, 503)


@pytest.mark.parametrize("change", ["edition", "membership"])
def test_world_projection_rejects_a_mid_read_edition_swap(world, monkeypatch, change):
    client, state, _ = world
    base = _get(client)
    previous = state.map_reader._matching

    def changed(*args, **kwargs):
        rows = previous(*args, **kwargs)
        if change == "edition":
            state.detail_projection_service.repository.verified_database_identity = (2, 3, 4, 5)
        else:
            catalog = state.catalog_service
            patch.setattr(catalog, "_all_entity_ids", catalog._all_entity_ids - {PLACE})
        return rows

    with monkeypatch.context() as patch:
        patch.setattr(state.map_reader, "_matching", changed)
        _get(client, 503, method="merchant")
    assert _get(client) == base
