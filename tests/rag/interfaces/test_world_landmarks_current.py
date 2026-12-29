"""Read the pinned local atlas and its actual item filters in-process."""
from collections import Counter

import pytest

from elden_rag.storage.world_landmarks import world_landmarks
from elden_rag.storage.world_graces import world_grace_snapshot, world_graces
from tests.rag.interfaces.test_map_routes_current import _get, _walk, current_vanilla


pytestmark = pytest.mark.private_current


def test_current_world_references_names_ambiguous_places_and_filtered_route_links(current_vanilla):
    client = current_vanilla
    catalog = client.app.state.catalog_service
    refs = world_landmarks(catalog.repository)

    def points(**filters):
        result = client.get("/v1/map/landmarks", params=filters)
        assert result.status_code == 200 and result.headers["cache-control"] == "private, no-store"
        response = result.json()
        assert response["build_id"] == catalog.build_id and response["dataset_id"] == "eldenring"
        assert response["total"] == len(response["items"])
        assert response["availability"] == ("available" if response["items"] else "empty")
        return response["items"]

    raw = {(catalog.article_for_member(ref.member_id), ref.layer, ref.x, ref.y) for ref in refs}
    all_points = points()
    assert len(refs) == 961
    assert len(all_points) == len(raw) == 729
    assert {(p["entity_id"], p["layer"], p["x"], p["y"]) for p in all_points} == raw
    assert Counter(p["kind"] for p in all_points) == {"place": 281, "item_reference": 448}
    assert Counter(p["layer"] for p in all_points) == {"M00": 599, "M01": 66, "M10": 64}
    ids = Counter(p["entity_id"] for p in all_points)
    assert len(ids) == 727 and {eid for eid, n in ids.items() if n > 1} == {"er:goods:8109", "er:place:6654604"}
    assert len({(p["layer"], p["x"], p["y"]) for p in all_points}) == 728
    regions = {r["id"] for r in _get(client, "routes")["regions"]}
    for p in all_points:
        assert p["region"] is None or p["region"] in regions
        assert p["name"] == catalog.article_names[p["entity_id"]]
        assert "acquisition_id" not in p and "route_id" not in p and "location" not in p
    for key, zh, en, layer in (
        ("er:place:10000", "史东薇尔城", "Stormveil Castle", "M00"),
        ("er:place:120105", "诺克史黛拉", "Nokstella", "M01"),
    ):
        by_id = points(place_id=key)
        point, = by_id
        assert by_id == points(entity_id=key)
        assert point["entity_id"] == key and point["kind"] == "place" and point["layer"] == layer
        assert point["route_total"] == 0 and not _get(client, "routes", place_id=key)["items"]
        assert zh in point["name"] and en in point["name_en"]
        assert points(q=zh)[0] == points(q=en)[0] == point
    huts = points(q="画家的破屋", entity_type="location")
    assert {p["entity_id"] for p in huts} == {"er:place:6100600", "er:place:6200602", "er:place:6805901"}
    assert {p["layer"] for p in huts} == {"M00", "M10"}
    assert points(q="Artist's Shack", entity_type="location") == huts
    for name, total in (("小黄金树", 11), ("米凯拉的十字记号", 13)):
        group = [p for p in points(q=name, entity_type="location") if p["name"] == name]
        assert len(group) == total
        assert group == [p for p in all_points if p["name"] == name]
        for field in ("disambiguation_hint", "disambiguation_hint_en"):
            assert all(p[field] for p in group)
            assert len({p[field] for p in group}) == total
        assert all("近「" not in p["disambiguation_hint"] and "Near " not in p["disambiguation_hint_en"] for p in group)
    altus = [p for p in all_points if p["name"] == "小黄金树" and
             p.get("disambiguation_hint", "").startswith("亚坛高原")]
    west, east = sorted(altus, key=lambda p: p["x"])
    assert west["disambiguation_hint_en"] == "Altus Plateau · West"
    assert east["disambiguation_hint_en"] == "Altus Plateau · East"
    assert points(place_id=east["entity_id"]) == [east]
    assert all("disambiguation_hint" not in p for p in all_points if ids[p["entity_id"]] > 1)
    dlc = points(scope="dlc")
    assert [p["entity_id"] for p in dlc] == [p["entity_id"] for p in all_points if p["scope"] == "dlc"]
    forge = "er:place:42030"
    for items, scope, expected in ((all_points, "all", 8), (dlc, "dlc", 4)):
        point, = (p for p in items if p["entity_id"] == forge)
        assert point["route_total"] == _get(client, "routes", place_id=forge, scope=scope)["total"] == expected
    assert points(entity_type="weapon") == [p for p in all_points if p["entity_type"] == "weapon"]
    filters = {"method": "pickup", "regions": "Altus|Limgrave", "entity_type": "weapon"}
    rows = points(**filters)
    assert rows and points(**{**filters, "regions": "Limgrave|Altus"}) == rows
    examples = []
    for row in rows:
        match = _get(client, "routes", **filters, entity_id=row["entity_id"])
        assert row["route_total"] == match["total"] > 0
        examples.extend(r for r in match["items"] if r["acquisition_id"])
    assert examples
    example = examples[0]
    member = example["entity_id"]
    focused = points(route_id=example["route_id"])
    assert focused == points(acquisition_id=example["acquisition_id"])
    assert focused and all(p["entity_id"] == member and p["route_total"] == 1 for p in focused)
    assert not points(acquisition_id="private-missing")
    for method in ("merchant", "crafting", "boss_reward", "enemy_drop"):
        assert not any(p["kind"] == "item_reference" for p in points(method=method))
    assert not points(acquisition_id="p10-shop:1600409:er:protector:980000")
    # Two keys share the same article, but have distinct members and acquisition records.
    primary = points(entity_id="er:goods:8109")
    assert len(primary) == 2
    west = points(acquisition_id="er-ap:7772493:1034450100:er:goods:8109")
    inside = points(acquisition_id="p10-local:pickup:14000930:14000930:1:er:goods:8174")
    # The other key is recorded as pickup in one source and a chest in another.
    assert not west
    assert len(inside) == 1 and inside[0]["entity_id"] == "er:goods:8109"
    assert {(p["layer"], p["x"], p["y"]) for p in inside} < {
        (p["layer"], p["x"], p["y"]) for p in primary
    }
    assert points(entity_id="er:goods:8174", method="pickup") == inside
    assert not points(acquisition_id="p10-placement:unknown:14000930:14000930:1:er:goods:8174")
    assert points() == all_points


def test_current_grace_pins_reverse_only_exact_visible_warp_members(current_vanilla):
    client = current_vanilla
    catalog = client.app.state.catalog_service
    if world_grace_snapshot(catalog.repository) is None:
        pytest.skip("requires pinned warp and grace evidence")
    refs = {p.member_id: p for p in world_graces(catalog.repository)}

    def pins(**filters):
        response = client.get("/v1/map/grace-pins", params=filters)
        assert response.status_code == 200 and response.headers["cache-control"] == "private, no-store"
        data = response.json()
        assert data["dataset_id"] == "eldenring" and data["build_id"] == catalog.build_id
        assert data["availability"] == ("available" if data["items"] else "empty")
        by_id = {p["grace_id"]: p for p in data["items"]}
        assert data["total"] == len(by_id) == len(data["items"])
        return by_id

    def checked(**filters):
        _page, groups = _walk(client, "graces", **filters)
        expected = {g["id"]: g for g in groups if g["identity"] == "entity" and g["entity_id"] in refs}
        visible = pins(**filters)
        assert visible.keys() == expected.keys()
        for key, point in visible.items():
            group = expected[key]
            assert (point["kind"], point["entity_type"]) == ("grace", "location")
            assert point["route_total"] == group["total"]
            assert all(point[k] == group[k] for k in ("entity_id", "name", "name_en"))
            ref = refs[point["entity_id"]]
            assert (point["layer"], point["x"], point["y"]) == (ref.layer, ref.x, ref.y)
            assert point["scope"] == {0: "base", 1: "dlc"}.get(catalog._member_dlc.get(ref.member_id), "unknown")
        return visible

    all_pins = checked()
    assert len(all_pins) in (215, 349)
    assert any(p["entity_id"] != catalog.article_for_member(p["entity_id"]) for p in all_pins.values())
    assert all(p["entity_id"] != "er:place:111000" for p in all_pins.values())
    if len(all_pins) == 349:
        assert Counter(p["layer"] for p in all_pins.values()) == {"M00": 232, "M01": 23, "M10": 94}
    area = checked(regions="Limgrave|Stormhill|Weeping")
    assert all(all_pins[key]["region"] == p["region"] for key, p in area.items())
    checked(region="Limgrave", entity_type="weapon", method="pickup", scope="base")
    gate, = checked(q="Gatefront").values()
    key = gate["grace_id"]
    assert gate["entity_id"] == "er:place:610009" and gate["route_total"] == 61
    assert pins(q="关卡前方") == pins(grace_id=key) == {key: gate}
    radius = _get(client, "routes", grace_id=key, within_m=50)
    assert pins(grace_id=key, within_m=50)[key]["route_total"] == radius["total"] == 25
    sample = radius["items"][0]
    route = pins(route_id=sample["route_id"])
    assert route == pins(acquisition_id=sample["acquisition_id"])
    assert route[key]["route_total"] == 1
    owner = {"grace_id": key, "entity_id": sample["entity_id"]}
    named = pins(**owner, item_q=sample["name"])
    assert named == pins(**owner) and named[key]["route_total"] == _get(client, "routes", **owner)["total"]
    assert not pins(**owner, item_q="nonexistent-item-999")
    assert pins() == all_pins
