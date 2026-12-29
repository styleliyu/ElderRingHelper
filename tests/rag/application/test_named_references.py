"""Named map navigation is separate from measured grace groups and item coordinates."""
from __future__ import annotations

import json
from types import SimpleNamespace

import pytest

from elden_rag.application import map_routes, named_references as named, world_landmarks as world
from elden_rag.storage.local_repairs import LocalRepairPair, use_repairs
from elden_rag.storage.world_graces import world_graces
from elden_rag.storage.world_landmarks import WorldReference, world_landmarks
from tests.rag.interfaces.test_map_graces import FIRST, SECOND, _ref, _route
from tests.rag.interfaces.test_map_routes import AREA, ITEM, OTHER, PLACE, TWIN, VARIANT, _source, mounted
from tests.rag.interfaces.test_map_routes_current import current_vanilla
from tests.rag.storage.test_acquisition_quarantine import HIDDEN as WITHDRAWN_PICKUPS, KEPT as PICKUP_CONTROLS


AP = f"er-ap:55:42:{VARIANT}"
LAND = "landmarks"
PINS = "grace-pins"


def _get(client, endpoint, **params):
    response = client.get(f"/v1/map/{endpoint}", params=params)
    assert response.status_code == 200
    assert response.headers["cache-control"] == "private, no-store"
    page = response.json()
    assert page["dataset_id"] == "eldenring"
    assert page["total"] == len(page["items"])
    return page["items"]


@pytest.fixture
def references(mounted, monkeypatch):
    client, db, _ = mounted
    state = client.app.state
    catalog, repo = state.catalog_service, state.catalog_service.repository
    catalog.article_names.update({ITEM: "长杖", PLACE: "双塔"})
    catalog.article_names_en[PLACE] = "Twin Towers"
    catalog.member_ids = {ITEM: (ITEM, VARIANT)}
    catalog._member_dlc[PLACE] = 0
    regulation, location = _source(), _source("er_archipelago_locations")
    geography = _source("local_original_game_geography")
    labels = [_source("local_game_en_text"), _source("local_game_zh_text")]
    monkeypatch.setattr(named, "_DETAIL", ("detail", "a" * 64))
    monkeypatch.setattr(named, "_RAG", ("rag", "b" * 64))
    monkeypatch.setattr(named, "_REGULATION", named._digest(regulation))
    monkeypatch.setattr(named, "_LOCATION", named._digest(location))
    monkeypatch.setattr(named, "_LANGUAGES", {named._digest(source) for source in labels})
    monkeypatch.setattr(named, "_GEOGRAPHY", named._digest(geography))
    registered = {named._REGULATION, named._LOCATION}
    monkeypatch.setattr(named, "_registered", lambda connection, build: registered)
    db.executescript("""
        ALTER TABLE entities ADD COLUMN name_en TEXT;
        ALTER TABLE entities ADD COLUMN verification_status TEXT;
        ALTER TABLE entities ADD COLUMN source_refs_json TEXT;
    """)

    def insert(member, kind, zh, en, sources):
        db.execute("INSERT INTO entities VALUES (?, 'detail', ?, ?, ?, ?, ?, 'verified_by_game_id', ?)",
                   (member, kind, zh, zh, en.casefold(), en, json.dumps(sources)))

    insert(PLACE, "location", "双塔", "Twin Towers", labels)
    insert(AREA, "location", "北方", "North", labels)
    for item in (ITEM, VARIANT):
        insert(item, "weapon", "长杖", "Long staff", [*labels, regulation])
    section = {
        "kind": "geography", "availability": "partial", "context": {"game_version": "1.17.1"},
        "source_refs": [geography],
        "data": {"links": [{"entity_id": AREA, "name": "北方", "relation": "region"}]},
    }

    def set_section():
        db.execute("UPDATE entry_enrichments SET section_json=? WHERE entity_id=?", (json.dumps(section), PLACE))

    set_section()
    raw = dict(
        build_id="detail", entity_id=VARIANT, acquisition_id=AP, acquisition_type="pickup",
        source_record_id="55", local_param_row_id="42", region="North",
        location="North :: Long staff - near Twin Towers", source_refs=[regulation, location],
        verification_status="verified_item_id_with_derived_region",
    )
    repo.excluded_acquisition_ids = frozenset()
    repo.acquisitions_for_entities = lambda members: {VARIANT: (raw,)} if VARIANT in members else {}
    clue = _route(1, ITEM, member=VARIANT).model_copy(update={
        "acquisition_id": AP, "location": "near Twin Towers", "location_zh": "双塔附近", "region_status": "derived",
    })
    measured = _route(2, OTHER, _ref(FIRST, 17)).model_copy(update={"name": "短杖", "name_en": "Wand"})
    edge = _route(3, ITEM).model_copy(update={
        "source_kind": "place_link", "evidence_scope": "article", "member_id": None, "acquisition_id": None,
        "precision": "place", "place_id": PLACE, "region_id": AREA, "location": "Twin Towers",
        "location_zh": "双塔", "method": "unknown",
    })
    routes = [clue, measured, edge]
    monkeypatch.setattr(map_routes, "_project", lambda c, r: tuple(routes))
    landmarks = [WorldReference(PLACE, "M00", 13, 16)]
    graces = [WorldReference(PLACE, "M00", 90, 30)]
    monkeypatch.setattr(world, "world_landmarks", lambda r: tuple(landmarks))
    monkeypatch.setattr(world, "world_grace_snapshot", lambda r: ("fixture",))
    monkeypatch.setattr(world, "world_graces", lambda r: tuple(graces))
    return SimpleNamespace(
        client=client, repo=repo, catalog=catalog, db=db, raw=raw, row=clue, routes=routes,
        registrations=registered, section=section, save=set_section, labels=labels, insert=insert,
        landmarks=landmarks, graces=graces,
    )


@pytest.mark.synthetic_contract
def test_place_edge_and_literal_mention_keep_separate_counts_members_and_coordinates(references):
    client = references.client
    before = _get(client, LAND)
    point, = before
    assert "named_only" not in point and point["route_total"] == 1
    assert _get(client, LAND, route_id="3" * 64) == before
    combined, = _get(client, LAND, entity_id=ITEM)
    assert combined["named_only"] is False and combined["route_total"] == 1
    single, = _get(client, LAND, entity_id=VARIANT)
    assert single == {**combined, "named_only": True, "route_total": 0}
    assert single == _get(client, LAND, acquisition_id=AP)[0] == _get(client, LAND, route_id="1" * 64)[0]
    assert (single["kind"], single["entity_type"], single["entity_id"], single["x"]) == ("place", "location", PLACE, 13)
    assert single["named_references"] == [{
        "entity_id": ITEM, "member_id": VARIANT, "route_id": "1" * 64, "acquisition_id": AP,
        "evidence_scope": "member", "name": "长杖", "name_en": "Long staff", "region": "North", "method": "pickup",
    }]
    assert _get(client, LAND, q="长杖", entity_type="location", method="pickup") == [single]
    assert not _get(client, LAND, entity_id=VARIANT, route_id="3" * 64)
    assert not _get(client, LAND, entity_id=VARIANT, place_id=PLACE)
    assert _get(client, LAND) == before
    assert _get(client, "routes", acquisition_id=AP)[0]["place_id"] is None


@pytest.mark.synthetic_contract
def test_named_grace_respects_item_and_pin_filters_without_adding_distance(references):
    client = references.client
    baseline = _get(client, PINS)
    group, = _get(client, "graces")
    assert group["total"] == 1 and group["distance_min_m"] == 17
    pin, = _get(client, PINS, item_q="long STAFF")
    assert pin["named_only"] is True
    assert pin["named_references"][0]["member_id"] == VARIANT
    assert {k: pin[k] for k in baseline[0]} == baseline[0]
    assert (pin["x"], pin["entity_id"], pin["route_total"]) == (90, PLACE, 1)
    assert [pin] == _get(client, PINS, q="Twin", item_q="长杖", grace_id=FIRST, region="北方",
                         entity_type="weapon", scope="base", method="pickup", location="Twin")
    assert [pin] == _get(client, PINS, entity_id=VARIANT, regions="North|South")
    for filters in (
        {"item_q": "staff"}, {"q": "South"}, {"region": "South"}, {"regions": "north|South"},
        {"scope": "dlc"}, {"method": "merchant"}, {"location": "North"}, {"entity_type": "armor"},
        {"grace_id": SECOND}, {"grace_id": FIRST, "within_m": 10000}, {"acquisition_id": "row-2"},
    ):
        assert not _get(client, PINS, entity_id=VARIANT, **filters)
    assert not _get(client, "routes", grace_id=FIRST, entity_id=VARIANT)
    assert _get(client, "graces") == [group] and _get(client, PINS) == baseline


@pytest.mark.synthetic_contract
def test_homonyms_other_members_and_multiple_positions_are_not_alternate_evidence(references):
    v = references
    assert _get(v.client, PINS, acquisition_id=AP)
    v.insert(TWIN, "location", "双塔", "Twin Towers", v.labels)
    assert not _get(v.client, LAND, acquisition_id=AP)
    assert not _get(v.client, PINS, acquisition_id=AP)
    v.catalog._canonical_by_member[TWIN] = PLACE
    assert _get(v.client, LAND, acquisition_id=AP)
    assert not _get(v.client, PINS, acquisition_id=AP)
    v.landmarks[0] = WorldReference(TWIN, "M00", 13, 16)
    assert not _get(v.client, LAND, acquisition_id=AP)
    v.landmarks.append(WorldReference(PLACE, "M00", 17, 6))
    assert not _get(v.client, LAND, acquisition_id=AP)
    v.landmarks.pop(0)
    v.insert("er:creature:7", "creature", "双塔", "Twin Towers", v.labels)
    assert not _get(v.client, LAND, acquisition_id=AP)


@pytest.mark.synthetic_contract
def test_source_identity_and_region_are_rechecked_on_warm_hits(references, monkeypatch):
    v = references
    assert _get(v.client, PINS, route_id="1" * 64)
    for key, value in (
        ("build_id", "other"), ("entity_id", ITEM), ("acquisition_id", AP + "x"), ("source_record_id", "54"),
        ("region", "South"), ("local_param_row_id", "41"), ("location", "North :: Wand - near Twin Towers"),
        ("location", "North :: Long staff - near Twin Towers exit"), ("withdrawn", True),
        ("verification_status", "pending_region"), ("source_refs", [_source()]),
        ("source_refs", [_source(), _source("er_archipelago_locations", uses=["public"])]),
    ):
        with monkeypatch.context() as patch:
            patch.setitem(v.raw, key, value)
            assert not _get(v.client, PINS, route_id="1" * 64)
    with monkeypatch.context() as patch:
        patch.setattr(v.repo, "excluded_acquisition_ids", {AP})
        assert not _get(v.client, PINS, route_id="1" * 64)
    with monkeypatch.context() as patch:
        patch.setattr(v.catalog, "_all_entity_ids", v.catalog._all_entity_ids - {ITEM})
        assert not _get(v.client, PINS, route_id="1" * 64)
    for key, value in (
        ("context", {"game_version": "old"}), ("withdrawn", True), ("source_refs", []),
        ("data", {"links": []}), ("data", {"links": v.section["data"]["links"] * 2}),
    ):
        with monkeypatch.context() as patch:
            patch.setitem(v.section, key, value)
            v.save()
            assert not _get(v.client, PINS, acquisition_id=AP)
    v.save()
    assert _get(v.client, PINS, acquisition_id=AP)
    v.registrations.remove(named._LOCATION)
    assert not _get(v.client, PINS, acquisition_id=AP)
    assert _get(v.client, PINS)[0]["route_total"] == 1


@pytest.mark.synthetic_contract
def test_mixed_measured_and_textual_matches_count_only_the_matching_distance(references):
    references.routes.append(_route(4, ITEM, _ref(FIRST, 56)))
    client = references.client
    pin, = _get(client, PINS, entity_id=ITEM)
    assert pin["named_only"] is False and pin["route_total"] == len(pin["named_references"]) == 1
    assert _get(client, PINS)[0]["route_total"] == 2
    limited, = _get(client, PINS, entity_id=ITEM, grace_id=FIRST, within_m=56)
    assert limited["route_total"] == 1 and "named_references" not in limited
    assert not _get(client, PINS, entity_id=ITEM, grace_id=FIRST, within_m=55)


@pytest.mark.synthetic_contract
def test_direct_warp_requires_original_target_id_and_unambiguous_source_member(references):
    v = references
    v.routes[2] = v.routes[2].model_copy(update={"method": "pickup"})
    v.insert(TWIN, "location", "双塔", "Twin Towers", v.labels)
    v.catalog._canonical_by_member[TWIN] = PLACE

    def point_to(member):
        raw = {**v.section, "data": {"links": [
            {"relation": "location", "entity_id": member, "name": "双塔", "note": "场景宝物；测试"},
        ]}}
        v.db.execute("UPDATE entry_enrichments SET section_json=? WHERE entity_id=?", (json.dumps(raw), ITEM))

    point_to(PLACE)
    assert not _get(v.client, PINS, route_id="3" * 64)
    v.catalog.member_ids[ITEM] = (ITEM,)
    v.catalog._canonical_by_member.pop(VARIANT)
    pin, = _get(v.client, PINS, route_id="3" * 64)
    link, = pin["named_references"]
    assert pin["named_only"] and pin["route_total"] == 1
    assert link["member_id"] == link["entity_id"] == ITEM
    assert link["evidence_scope"] == "article" and link["acquisition_id"] is None
    assert not _get(v.client, PINS, route_id="3" * 64, grace_id=FIRST, within_m=100)
    point_to(TWIN)
    assert not _get(v.client, PINS, route_id="3" * 64)


@pytest.mark.synthetic_contract
def test_pending_event_needs_the_same_chinese_label_source_page_region_and_method(references, monkeypatch):
    v = references
    key = f"p10-event:boss_reward:41:42:1:{ITEM}"
    v.catalog.member_ids[ITEM] = (ITEM,)
    slots, completion = _source("p10_archipelago_vanilla_tables"), _source("local_original_game")
    monkeypatch.setattr(named, "_SLOTS", named._digest(slots))
    monkeypatch.setattr(named, "_COMPLETION", named._digest(completion))
    v.registrations.add(named._SLOTS)
    v.raw["source_refs"].extend((slots, completion))
    v.raw.update(
        entity_id=ITEM, acquisition_id=key, location="双塔", verification_status="pending_region",
        source_record_id=f"er-ap:55:41:{OTHER}", acquisition_type="boss_reward",
    )
    v.repo.acquisitions_for_entities = lambda members: {ITEM: (v.raw,)}
    v.routes[0] = v.row.model_copy(update={
        "member_id": ITEM, "acquisition_id": key, "region_status": "unconfirmed", "location": "双塔",
        "method": "boss_reward",
    })

    def item_edge(target, note):
        section = {**v.section, "data": {"links": [
            {"relation": "location", "name": "双塔", "entity_id": target, "note": note},
        ]}}
        v.db.execute("UPDATE entry_enrichments SET section_json=? WHERE entity_id=?", (json.dumps(section), ITEM))

    item_edge(PLACE, "场景事件奖励；测试")
    hit, = _get(v.client, LAND, acquisition_id=key)
    assert hit["named_only"] and hit["route_total"] == 0 and hit["entity_id"] == PLACE
    assert not _get(v.client, PINS, acquisition_id=key)
    item_edge(PLACE, "宝箱；测试")
    assert not _get(v.client, LAND, acquisition_id=key)
    item_edge(TWIN, "场景事件奖励；测试")
    assert not _get(v.client, LAND, acquisition_id=key)


@pytest.mark.synthetic_contract
def test_access_and_active_pair_are_checked_before_reusing_named_navigation(references, monkeypatch):
    client = references.client
    state = client.app.state
    for endpoint in (LAND, PINS):
        assert _get(client, endpoint, acquisition_id=AP)
        path = f"/v1/map/{endpoint}"
        params = {"acquisition_id": AP}
        assert client.get(path, params=params, headers={"Via": "localhost"}).status_code == 404
        with monkeypatch.context() as patch:
            patch.setattr(state.search_service.repository, "public_only", True)
            assert client.get(path, params=params).status_code == 404
        with monkeypatch.context() as patch:
            patch.setitem(references.repo.manifest["rag_baseline"], "database_sha256", "c" * 64)
            assert client.get(path, params=params).status_code == 404
        with monkeypatch.context() as patch:
            patch.setattr(named, "_RAG", ("other", "b" * 64))
            assert not _get(client, endpoint, acquisition_id=AP)
        assert _get(client, endpoint, acquisition_id=AP)


@pytest.mark.private_current
def test_current_named_and_direct_places_include_the_selected_member_only(current_vanilla):
    client = current_vanilla
    baseline = _get(client, LAND)
    assert len(baseline) == 729 and len({p["entity_id"] for p in baseline}) == 727
    assert not any("named_references" in p or "named_only" in p for p in baseline)
    moonveil = "er:weapon:9060000"
    direct, = _get(client, LAND, q="月隐")
    assert (direct["entity_id"], direct["kind"], direct["route_total"]) == ("er:place:32070", "place", 1)
    selected, = _get(client, LAND, entity_id=moonveil)
    assert selected["named_only"] is False and {k: selected[k] for k in direct} == direct
    route, = _get(client, "routes", entity_id=moonveil, place_id=direct["entity_id"])
    assert route["source_kind"] == "place_link" and route["acquisition_id"] is None
    assert _get(client, LAND, route_id=route["route_id"]) == [direct]
    event = "p10-event:boss_reward:20660:20661:1:er:weapon:9060000"
    record, = _get(client, "routes", acquisition_id=event)
    assert record["place_id"] is None and record["region_status"] == "unconfirmed"
    text_only, = _get(client, LAND, route_id=record["route_id"])
    assert text_only == {**selected, "route_total": 0, "named_only": True}
    assert _get(client, LAND, acquisition_id=event) == [text_only]
    assert not _get(client, LAND, acquisition_id=event, route_id=route["route_id"])
    assert not _get(client, LAND, entity_id=moonveil, region="Altus")
    for member, target in (("er:weapon:2180000", "er:place:620042"), ("er:weapon:1040000", "er:place:31000"),
                           ("er:goods:8976", "er:place:640005")):
        hits = _get(client, LAND, entity_id=member)
        point, = (p for p in hits if p["entity_id"] == target)
        assert point["named_only"] and point["route_total"] == 0 and point["kind"] == "place"
        link, = point["named_references"]
        assert link["member_id"] == member
        original, = _get(client, "routes", route_id=link["route_id"])
        assert not original["grace_refs"] and not original["place_id"]
        assert link == {key: original[key] for key in link}
    for member in ("er:weapon:3150000", "er:weapon:4100000", "er:weapon:8030000"):
        assert not _get(client, LAND, entity_id=member)
    assert _get(client, LAND) == baseline


@pytest.mark.private_current
def test_current_marais_is_a_named_warp_without_distance_or_a_new_group(current_vanilla):
    client = current_vanilla
    if world.world_grace_snapshot(client.app.state.catalog_service.repository) is None:
        pytest.skip("requires the approved vanilla warp sources")
    baseline = _get(client, PINS)
    assert len(baseline) == 349 and all("named_references" not in p for p in baseline)
    weapon = "er:weapon:3150000"
    old, = (p for p in baseline if p["entity_id"] == "er:place:630051")
    pin, = _get(client, PINS, item_q="玛雷家行刑剑")
    assert {key: pin[key] for key in old} == old and old["route_total"] == 44
    assert pin["named_only"] and pin["region"] == "Altus"
    link, = pin["named_references"]
    assert link["member_id"] == link["entity_id"] == weapon
    assert link["evidence_scope"] == "member"
    assert link["acquisition_id"] == "er-ap:7773802:10820:er:weapon:3150000"
    clue, = _get(client, "routes", route_id=link["route_id"])
    assert clue["precision"] == "text" and not clue["grace_refs"] and clue["place_id"] is None
    assert link == {key: clue[key] for key in link}
    for params in (
        {"entity_id": weapon}, {"route_id": link["route_id"]}, {"acquisition_id": link["acquisition_id"]},
        {"item_q": link["name_en"], "q": pin["name"], "method": "boss_reward", "region": "Altus"},
    ):
        assert _get(client, PINS, **params) == [pin]
    assert not _get(client, PINS, entity_id=weapon, grace_id=pin["grace_id"], within_m=10000)
    assert not _get(client, "routes", entity_id=weapon, grace_id=pin["grace_id"])
    group, = _get(client, "graces", q=pin["name"])
    assert group["id"] == pin["grace_id"] and group["total"] == 44
    for member in ("er:weapon:4100000", "er:weapon:8030000"):
        assert not _get(client, PINS, entity_id=member)
    storehouse = "er:place:210201"
    warp, = (p for p in baseline if p["entity_id"] == storehouse)
    edges = _get(client, "routes", place_id=storehouse)
    assert len(edges) == 14 and warp["route_total"] == 16
    for edge in edges:
        focused, = _get(client, PINS, route_id=edge["route_id"])
        assert focused["named_only"] and {key: focused[key] for key in warp} == warp
        link, = focused["named_references"]
        assert link["member_id"] == link["entity_id"] == edge["entity_id"]
        assert link["evidence_scope"] == "article" and link["acquisition_id"] is None
        assert not _get(client, "routes", route_id=edge["route_id"], grace_id=warp["grace_id"])
    assert _get(client, PINS) == baseline


@pytest.mark.private_current
def test_current_named_reference_coverage_and_exact_reverse_lookups(current_vanilla):
    state = current_vanilla.app.state
    catalog, reader = state.catalog_service, state.map_reader
    search, detail = state.search_service.repository, catalog.repository
    if world.world_grace_snapshot(detail) is None:
        pytest.skip("requires the approved vanilla warp sources")
    plan = LocalRepairPair(search, detail)
    with use_repairs((search, plan), (detail, plan)):
        rows = tuple(reader._candidates(catalog, detail, {}))
        refs, warps = world_landmarks(detail), world_graces(detail)
        points = world._project(catalog, refs, rows).points
        places = [p for p in points if p.kind == "place"]
        pins = world._grace_index(catalog, warps, rows)
        place_ids = {p.entity_id for p in places}
        existing = {p.entity_id for p in points if p.kind == "item_reference"}
        existing.update(r.entity_id for r in rows if r.place_id in place_ids or any(g.id in pins for g in r.grace_refs))
        by_route = {r.route_id: r for r in rows}
        assert len(by_route) == len(rows) == 8108
        assert WITHDRAWN_PICKUPS.isdisjoint(r.acquisition_id for r in rows)
        assert sum(row.method == "merchant" for row in rows) == 940
        kept = "er-ap:7772748:1039530050:er:goods:4660"
        binding = ("map-routes-v1", "eldenring", detail.build_id, detail.manifest["database_sha256"], "acquisition")
        matched = set()
        for endpoint, source, targets, projection, expected in (
            (LAND, refs, places, world.WorldLandmarkReader(), (73, 186, 158)),
            (PINS, warps, pins.values(), world.WorldGracePinReader(), (72, 236, 192)),
        ):
            named_points = named.named_references(catalog, rows, source, targets)
            hits = [(eid, link) for eid, group in named_points.items() for link in group]
            assert (len(named_points), len(hits), len({link.entity_id for _, link in hits})) == expected
            # Only the retained spell has a verified literal mention. The independent chests are measured.
            assert [(eid, link.acquisition_id) for eid, link in hits if link.acquisition_id in PICKUP_CONTROLS] == (
                [("er:place:630010", kept)] if endpoint == PINS else []
            )
            for key in WITHDRAWN_PICKUPS:
                for query in (
                    map_routes.MapQuery(acquisition_id=key),
                    map_routes.MapQuery(route_id=map_routes.filter_hash((*binding, key))),
                ):
                    assert not projection.read(catalog, detail, reader, query=query).items
            if endpoint == PINS:
                for key, target in (
                    (kept, "er:place:630010"),
                    ("er-ap:7771862:20010480:er:goods:2003310", "er:place:200104"),
                    ("p10-event:chest:2049430500:2049430500:1:er:goods:2003310", "er:place:690010"),
                    ("p10-event:chest:2049430500:2049430501:1:er:goods:10106", "er:place:690010"),
                ):
                    query = map_routes.MapQuery(acquisition_id=key)
                    pin, = projection.read(catalog, detail, reader, query=query).items
                    assert pin.entity_id == target
                    if key == kept:
                        link, = pin.named_references
                        assert pin.named_only and link.acquisition_id == kept and link.member_id == "er:goods:4660"
                        assert link.route_id == map_routes.filter_hash((*binding, kept))
                    else:
                        assert pin.route_total == 1 and not hasattr(pin, "named_references")
            for eid, link in hits:
                row = by_route[link.route_id]
                assert not row.grace_refs and row.entity_id == link.entity_id and row.region == link.region
                assert (row.member_id or row.entity_id) == link.member_id
                assert row.acquisition_id == link.acquisition_id and row.evidence_scope == link.evidence_scope
                matched.add(link.entity_id)
                for query in (
                    map_routes.MapQuery(route_id=row.route_id), map_routes.MapQuery(entity_id=link.member_id),
                ):
                    result = projection.read(catalog, detail, reader, query=query)
                    point, = (p for p in result.items if p.entity_id == eid)
                    assert link in point.named_references
                    if query.route_id:
                        assert point.named_only
                        assert point.route_total == (0 if endpoint == LAND else pins[point.grace_id].route_total)
        weapons = {r.entity_id for r in rows if r.entity_type == "weapon"}
        assert (len(matched), len(matched - existing), len((matched - existing) & weapons)) == (318, 144, 29)
