"""Grace pins use exact warp members, while filters apply to linked item routes."""
from __future__ import annotations

from threading import RLock

import pytest

from elden_rag.application import world_landmarks as world
from elden_rag.storage.world_landmarks import WorldReference
from tests.rag.interfaces.test_map_graces import ARMOR, FIRST, SECOND, TEXT, client
from tests.rag.interfaces.test_map_routes import AREA, ITEM, OTHER, PLACE, TWIN, VARIANT, mounted


pytestmark = pytest.mark.synthetic_contract
PATH = "/v1/map/grace-pins"


@pytest.fixture
def layer(client, monkeypatch):
    catalog = client.app.state.catalog_service
    catalog._member_dlc[TWIN] = 0
    catalog._name_lock = RLock()
    catalog._name_variants = {key: () for key in catalog.article_names}
    catalog._name_variants[ITEM] = ("Star staff", "杖别名", "token=private")
    refs = [
        WorldReference(PLACE, "M10", 321, 15.5),
        WorldReference(PLACE, "M10", 321, 15.5),
        WorldReference(TWIN, "M01", 321, 15.5),
        WorldReference(AREA, "M00", 44, 44),
        WorldReference(ITEM, "M00", 10, 10),
    ]
    monkeypatch.setattr(world, "world_grace_snapshot", lambda repo: ("verified",))
    monkeypatch.setattr(world, "world_graces", lambda repo: tuple(refs))
    monkeypatch.setattr(world, "world_landmarks", lambda repo: (WorldReference(PLACE, "M00", 99, 100),))
    return client, refs


def _pins(client, status=200, headers=None, params=None, **filters):
    response = client.get(PATH, params=params or filters, headers=headers)
    assert response.status_code == status, response.text[:140]
    assert response.headers["cache-control"] == "private, no-store"
    assert "private" not in response.text and "never-return" not in response.text
    result = response.json()
    if status != 200:
        assert result["build_id"] is None and set(result) == {"schema_version", "build_id", "code", "message"}
        return {}
    assert result["build_id"] == "detail" and result["dataset_id"] == "eldenring"
    assert result["availability"] == ("available" if result["items"] else "empty")
    by_id = {pin["grace_id"]: pin for pin in result["items"]}
    assert result["total"] == len(result["items"]) == len(by_id)
    return by_id


def test_grace_locations_are_not_inherited_by_same_name_text_groups_or_other_members(layer):
    client, refs = layer
    by_id = _pins(client)
    assert by_id.keys() == {FIRST, SECOND}
    assert by_id[FIRST] == {
        "entity_id": PLACE, "grace_id": FIRST, "name": "双塔", "name_en": "Twin Towers",
        "scope": "dlc", "region": "North", "entity_type": "location", "kind": "grace",
        "layer": "M10", "x": 321, "y": 15.5, "route_total": 4,
    }
    assert by_id[SECOND] == {
        **by_id[FIRST], "entity_id": TWIN, "grace_id": SECOND, "layer": "M01",
        "scope": "base", "region": None, "route_total": 1,
    }
    assert not _pins(client, grace_id=TEXT)
    catalog = client.app.state.catalog_service
    catalog._canonical_by_member[TWIN] = PLACE
    assert _pins(client) == by_id
    twin = refs.pop(2)
    assert _pins(client).keys() == {FIRST}
    refs.append(twin)
    refs.append(WorldReference(PLACE, "M01", 500, 501))
    assert _pins(client).keys() == {SECOND}
    refs[-1] = WorldReference(PLACE, "M00", float("nan"), 501)
    assert _pins(client) == by_id
    catalog._member_dlc.pop(TWIN)
    assert _pins(client)[SECOND]["scope"] == "unknown"


def test_grace_name_item_query_and_route_filters_compose_without_counting_distances_twice(layer):
    client, _ = layer

    def counts(**params):
        return {key: pin["route_total"] for key, pin in _pins(client, **params).items()}

    assert counts(q="双塔") == counts(q="tWiN tOWers") == {FIRST: 4, SECOND: 1}
    assert counts(q="Long staff") == counts(item_q="Twin Towers") == counts(item_q="Cellar") == {}
    assert counts(item_q="private") == counts(item_q="North") == {}
    assert counts(item_q="Star staff") == counts(item_q="长杖") == counts(item_q="杖别名") == {FIRST: 3, SECOND: 1}
    assert counts(q="Twin", item_q="Armor") == counts(entity_type="armor") == {FIRST: 1}
    assert counts(item_q="Armor", method="merchant") == {}
    assert counts(entity_id=ITEM) == counts(scope="base") == {FIRST: 3, SECOND: 1}
    assert counts(entity_id=VARIANT) == counts(method="merchant") == {FIRST: 1}
    assert counts(entity_id=OTHER) == counts(region="South") == {}
    assert counts(scope="dlc") == {FIRST: 1}
    assert counts(regions="South|North") == counts(region="北方") == {FIRST: 4, SECOND: 1}
    assert counts(acquisition_id="row-5") == counts(route_id="5" * 64) == {FIRST: 1, SECOND: 1}
    assert counts(grace_id=FIRST, within_m="10") == {FIRST: 3}
    assert counts(grace_id=SECOND, entity_id=ITEM, within_m="1") == {SECOND: 1}
    assert counts(grace_id=SECOND, item_q="Armor") == {}
    assert counts(grace_id=FIRST, item_q="Long Staff", scope="base", within_m=10) == {FIRST: 2}
    assert counts(grace_id=FIRST, location="Cellar", method="pickup", entity_type="weapon") == {FIRST: 2}
    assert _pins(client, scope="base")[FIRST]["scope"] == "dlc"


def test_grace_filters_are_closed_private_and_never_fall_back_to_unfiltered_points(layer):
    client, _ = layer
    fields = client.app.openapi()["paths"][PATH]["get"]["parameters"]
    assert {"grace_id", "q", "item_q", "within_m", "entity_id"} <= {p["name"] for p in fields}
    for params in (
        {"grace_id": "private"}, {"grace_id": "A" * 64}, {"item_q": " "}, {"item_q": "x" * 121},
        {"within_m": "10"}, {"grace_id": FIRST, "within_m": "01"}, {"grace_id": FIRST, "within_m": "10001"},
        {"grace_id": FIRST, "within_m": "0"}, {"region": "North", "regions": "North|South"},
        {"regions": "North|North"}, {"scope": "private"}, {"entity_type": "location"},
        {"limit": 1}, {"cursor": "private"}, [("item_q", "private"), ("item_q", "duplicate")],
    ):
        _pins(client, 422, params=params)
    _pins(client, 404, entity_id="er:weapon:missing")
    _pins(client, 404, place_id=ITEM)
    assert client.get("/v1/map/landmarks", params={"grace_id": FIRST}).status_code == 422
    assert client.get("/v1/map/landmarks", params={"item_q": "Long staff"}).status_code == 422


def test_world_grace_revocation_only_blocks_the_optional_layer_and_never_leaks_warm_hits(layer, monkeypatch):
    client, refs = layer
    expected = _pins(client)
    state = client.app.state
    for headers in ({"Forwarded": "for=127.0.0.1"}, {"Origin": "https://example.invalid"},
                    {"CF-Connecting-IP": "localhost"}, {"Sec-Fetch-Site": "cross-site"}):
        _pins(client, 404, headers=headers, item_q="private")
    with monkeypatch.context() as patch:
        patch.setenv("ELDEN_RAG_PUBLIC_BASE_URL", "https://example.invalid")
        _pins(client, 404)
    with monkeypatch.context() as patch:
        patch.setattr(state, "dataset_id", "convergence")
        _pins(client, 404)
    with monkeypatch.context() as patch:
        patch.setattr(state.search_service.repository, "verified_database_identity", None)
        _pins(client, 404)
    with monkeypatch.context() as patch:
        patch.setattr(world, "world_grace_snapshot", lambda repo: None)
        _pins(client, 503)
        assert client.get("/v1/map/landmarks").json()["total"] == 1
        assert client.get("/v1/map/graces").json()["total"] == 4
    with monkeypatch.context() as patch:
        patch.setattr(world, "world_graces", lambda repo: ())
        _pins(client, 503)
    with monkeypatch.context() as patch:
        generations = iter((("one",), ("two",)))
        patch.setattr(world, "world_grace_snapshot", lambda repo: next(generations))
        _pins(client, 503)
    assert _pins(client) == expected
