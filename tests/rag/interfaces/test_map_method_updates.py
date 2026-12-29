"""Opt-in round trips for the pinned vanilla AP method corrections."""
from collections import Counter
from functools import cache

import pytest

from elden_rag.storage.landmark_acquisitions import landmark_acquisitions
from elden_rag.storage.local_repairs import active_repairs, use_repairs
from tests.rag.interfaces.test_map_routes_current import _get, current_vanilla
from tests.rag.storage.test_acquisition_quarantine import HIDDEN as WITHDRAWN_PICKUPS


pytestmark = pytest.mark.private_current

# Four grace names and four place names on chests, plus one separate dialogue grant.
_NAMED = {
    "7772819": ("grace-pins", "610007"),
    "7772820": ("grace-pins", "610009"),
    "7774227": ("grace-pins", "630000"),
    "7774420": ("grace-pins", "640001"),
    "7772263": ("landmarks", "32020"),
    "7774203": ("landmarks", "620002"),
    "7774421": ("landmarks", "640005"),
    "7774430": ("landmarks", "640005"),
    "7773729": ("landmarks", "640005"),
}


def _points(client, endpoint, **filters):
    response = client.get(f"/v1/map/{endpoint}", params=filters)
    assert response.status_code == 200
    return response.json()["items"]


def _check_named(client, routes):
    for source, (endpoint, target) in _NAMED.items():
        row = routes[source]
        method = "quest_reward" if source == "7773729" else "chest"
        assert row.method == method and row.precision == "text" and not row.grace_refs
        params = {"acquisition_id": row.acquisition_id, "method": method}
        point, = _points(client, endpoint, **params)
        assert point["named_only"] and point["entity_id"] == f"er:place:{target}"
        link, = point["named_references"]
        assert (link["acquisition_id"], link["route_id"], link["method"]) == (
            row.acquisition_id, row.route_id, method,
        )
        match = {"grace_id": point["grace_id"]} if endpoint == "grace-pins" else {"place_id": point["entity_id"]}
        assert not _get(client, "routes", **params, **match)["total"]


def _event_pairs(detail, updates):
    # Match the original P10 rows independently of the corrected AP projection.
    rows = detail._ro_conn().execute("""
        SELECT a.acquisition_id,b.acquisition_id FROM acquisitions a JOIN acquisitions b
        USING (build_id,entity_id,local_param_row_id,source_flag_id)
        WHERE a.build_id=? AND a.acquisition_type='pickup' AND a.acquisition_id LIKE 'er-ap:%'
          AND b.acquisition_id LIKE 'p10-event:%' AND b.acquisition_type IN ('chest','quest_reward','enemy_drop')
    """, (detail.build_id,))
    pairs = [(ap, event) for ap, event in rows if ap in updates]
    events = dict(pairs)
    assert len(pairs) == len(events) == len(set(events.values())) == 122
    return events


def _check_bottle(client, bottle, event):
    # Only the AP has a measured grace. Only the P10 row owns the item landmark.
    ref, = bottle.grace_refs
    assert ref.entity_id == "er:place:311800" and not event.grace_refs
    filters = dict(acquisition_id=bottle.acquisition_id, grace_id=ref.id, method="chest")
    assert not _get(client, "routes", **filters, within_m=124)["total"]
    assert _get(client, "routes", **filters, within_m=125)["items"] == [bottle.model_dump(mode="json")]
    assert not _points(client, "landmarks", acquisition_id=bottle.acquisition_id)
    point, = _points(client, "landmarks", acquisition_id=event.acquisition_id, method="chest")
    assert (point["kind"], point["entity_id"]) == ("item_reference", bottle.entity_id)


def test_warm_requests_recheck_proof_files_without_losing_unrelated_repairs(current_vanilla, monkeypatch, tmp_path):
    from elden_rag.storage import chest_proof, dialogue_proof, npc_drop_proof

    client = current_vanilla
    state = client.app.state
    chest = "er-ap:7774176:1035500900:er:weapon:2140000"
    gift = "er-ap:7770624:104700:er:accessory:1032"
    drop = "er-ap:7773702:110410:er:goods:8920"

    def read():
        methods = []
        for key in (chest, gift, drop):
            item, = _get(client, "routes", acquisition_id=key)["items"]
            methods.append(item["method"])
        assert not _get(client, "routes", acquisition_id="er-ap:7770013:101879:er:goods:8500")["total"]
        return tuple(methods)

    assert read() == ("chest", "quest_reward", "enemy_drop")
    initial = state.repair_pair
    with monkeypatch.context() as patch:
        patch.setattr(npc_drop_proof, "_PARAM", tmp_path / "absent.xml")
        assert read() == ("chest", "quest_reward", "pickup")
        patch.setattr(chest_proof, "_GATED", tmp_path / "missing.tsv")
        assert read() == ("pickup", "quest_reward", "pickup")
        partial = state.repair_pair
        assert partial.revision and partial.revision != initial.revision
        assert len(initial.for_repository(initial.search).method_updates) == 122
        patch.setattr(dialogue_proof, "_ROOT", tmp_path)
        assert read() == ("pickup", "pickup", "pickup")
        assert state.repair_pair.revision not in ("", initial.revision, partial.revision)
    assert read() == ("chest", "quest_reward", "enemy_drop")
    assert state.repair_pair.revision == initial.revision


def test_current_method_updates_keep_the_original_map_evidence_and_detail_anchors(current_vanilla):
    client = current_vanilla
    state = client.app.state
    catalog = state.catalog_service
    rag, detail, pair = state.search_service.repository, catalog.repository, state.repair_pair

    def routes():
        rows = state.map_reader._candidates(catalog, detail, {})
        return {r.acquisition_id: r for r in rows if r.acquisition_id}

    @cache
    def records(article):
        response = client.get(f"/v1/entries/{article}/detail", params={"include": "acquisition"})
        assert response.status_code == 200
        section, = (s for s in response.json()["sections"] if s["kind"] == "acquisition")
        return section["data"]["records"]

    before = routes()
    with use_repairs((rag, pair), (detail, pair)):
        search, plan = active_repairs(rag), active_repairs(detail)
        assert search is not None and plan is not None
        updates = plan.method_updates
        assert updates.keys() == search.method_updates.keys()
        assert Counter(r["acquisition_type"] for r in updates.values()) == {"chest": 97, "quest_reward": 6, "enemy_drop": 19}
        after = routes()
        bound = {key for _, key in landmark_acquisitions(detail).values()}

    events = _event_pairs(detail, updates)
    peers = set(events.values())
    assert not bound.intersection(updates) and len(bound & peers) == 36
    assert len(bound & peers & after.keys()) == 28
    assert Counter(after[k].method for k in peers & after.keys()) == {"chest": 68, "enemy_drop": 1}
    assert set(plan.npc_events) == {events[k] for k in updates if updates[k]["acquisition_type"] == "enemy_drop"}
    assert peers & before.keys() == peers & after.keys()
    for key in peers & after.keys():
        assert after[key] == before[key].model_copy(update={"via_npc": key in plan.npc_events})
    translated = updates.keys() & plan.location_labels.keys()
    if plan.location_labels:
        assert {key.split(":")[1] for key in translated} == {"7772445", "7772449", "7773771", "7773779"}

    measured = set()
    for key, update in updates.items():
        original, route = before[key], after[key]
        method = update["acquisition_type"]
        assert original.method == "pickup" and original.place_id is None
        expected = {"method": method, "via_dialogue": method == "quest_reward", "via_npc": method == "enemy_drop"}
        if key in translated:
            assert original.location_zh is None
            expected["location_zh"] = plan.location_labels[key][1]
        assert route == original.model_copy(update=expected)
        if route.grace_refs:
            ref, = route.grace_refs
            assert method in ("chest", "enemy_drop") and ref.source == "nearest_grace"
            measured.add(key)
        page = _get(client, "routes", route_id=original.route_id, acquisition_id=key, method=method)
        assert page["marker_status"] == "no_verified_positions"
        assert page["items"] == [route.model_dump(mode="json")]
        items = records(route.entity_id)
        record, = (r for r in items if r["acquisition_id"] == key)
        assert record.get("via_dialogue", False) is route.via_dialogue
        assert record.get("via_npc", False) is route.via_npc
        assert (record["acquisition_type"], record["region"], record["location"]) == (
            method, update["region"], update["location"],
        )
        assert not (record["requirements"] or record["prerequisites"] or record["source_entity_id"])
        event = events[key]
        for item in items:
            if item["acquisition_id"] == event:
                assert item.get("via_npc", False) is (event in plan.npc_events)
        assert [r["acquisition_type"] for r in items if r["acquisition_id"] == event] == (
            [method] if event in before else []
        )
    assert Counter(after[key].method for key in measured) == {"chest": 66, "enemy_drop": 1}
    assert sum(not after[events[key]].grace_refs for key in measured) == 24
    assert Counter((after[k].method, after[k].precision) for k in updates) == {
        ("chest", "text"): 95, ("chest", "region"): 2, ("quest_reward", "text"): 2, ("quest_reward", "region"): 4,
        ("enemy_drop", "text"): 17, ("enemy_drop", "region"): 2,
    }
    sources = {key.split(":")[1]: row for key, row in after.items() if key.startswith("er-ap:")}
    merchant = sources["7773779"]
    peer = after[events[merchant.acquisition_id]]
    assert merchant.via_npc and peer.via_npc and merchant.grace_refs[0].distances_m == (9,)
    assert not _points(client, "landmarks", acquisition_id=merchant.acquisition_id)
    _check_named(client, sources)
    bottle = sources["7770075"]
    _check_bottle(client, bottle, after[events[bottle.acquisition_id]])
    milady = sources["7773427"]
    assert (milady.entity_id, milady.method, milady.precision) == ("er:weapon:67500000", "chest", "text")
    assert not milady.grace_refs and not _points(client, "landmarks", acquisition_id=milady.acquisition_id)
    for row in (bottle, sources["7773729"], milady):
        assert not _get(client, "routes", acquisition_id=row.acquisition_id, method="pickup")["total"]

    assert WITHDRAWN_PICKUPS <= before.keys() and not WITHDRAWN_PICKUPS & after.keys()
    for key in WITHDRAWN_PICKUPS:
        assert not _get(client, "routes", acquisition_id=key)["total"]
        assert all(r["acquisition_id"] != key for r in records(before[key].entity_id))
    for lot, member in (("2049430500", "2003310"), ("2049430501", "10106")):
        key = f"p10-event:chest:2049430500:{lot}:1:er:goods:{member}"
        assert after[key] == before[key]

    # Preserve the independent AP assignment and keep the disputed cross-region hints suppressed.
    for source in ("7772748", "7770602", "7773743", "7773758"):
        row = sources[source]
        assert row.method == "pickup" and row == before[row.acquisition_id]
        if source in ("7770602", "7773743", "7773758"):
            record, = (r for r in records(row.entity_id) if r["acquisition_id"] == row.acquisition_id)
            assert row.precision == "region" and not row.grace_refs
            assert row.location is row.location_zh is record["location"] is record["location_zh"] is None
