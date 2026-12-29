"""Local vanilla route discovery, identity and privacy with synthetic SQLite geography."""
from __future__ import annotations

from base64 import urlsafe_b64encode
from contextlib import closing
import json
import sqlite3
from types import SimpleNamespace

from fastapi.testclient import TestClient
import pytest

from elden_rag.application.catalog import CatalogService
from elden_rag.application.facade import KnowledgeFacade
from elden_rag.config import Profile
from elden_rag.interfaces.api import create_app


pytestmark = pytest.mark.synthetic_contract
ROUTES = "/v1/map/routes"
PLACES = "/v1/map/places"
PICKER = "/v1/datasets?include_unavailable=true"
ITEM, VARIANT, OTHER = "er:weapon:1", "er:weapon:2", "er:weapon:3"
PLACE, TWIN, AREA, ELSEWHERE = (f"er:place:{n}" for n in range(1, 5))
ENEMY = "er:creature:1"


def _source(source_id="local_regulation", **changes):
    return {
        "source_id": source_id, "kind": "fact", "game_version": "1.17.1",
        "license": "local-only", "usage_restrictions": "local", **changes,
    }


def _row(key, member=ITEM, method="pickup", **fields):
    return {
        "acquisition_id": key, "entity_id": member, "acquisition_type": method, "build_id": "detail",
        "source_refs": [_source()], "source_record_id": "never-return", "local_param_row_id": "never-return",
        **fields,
    }


def _section(db, member, links, *, refs=None, visibility="local_only", build="detail"):
    payload = {
        "kind": "geography", "availability": "partial",
        "source_refs": [_source("local_original_game_geography")] if refs is None else refs,
        "data": {
            "links": links, "map_images": [{"path": "never-return"}],
            "positions": [
                {"role": "pickup", "map_id": "m10_00_00_00", "map_layer": None, "x": 1, "y": 2, "z": 3},
                {"role": "reference", "map_id": "m10_00_00_00", "map_layer": "underground", "x": 1, "y": 2, "z": 3},
            ],
        },
    }
    db.execute("INSERT INTO entry_enrichments VALUES (?,?,'geography',?,?)",
               (member, build, visibility, json.dumps(payload)))


def _place(place, note="宝箱；never-return"):
    return {"entity_id": place, "relation": "location", "note": note}


@pytest.fixture
def mounted(tmp_path, monkeypatch):
    monkeypatch.delenv("ELDEN_RAG_PUBLIC_BASE_URL", raising=False)
    monkeypatch.delenv("ELDEN_RAG_DATASETS_CONFIG", raising=False)
    spec = {"detail": ["detail", "a" * 64], "rag": ["rag", "b" * 64]}
    pins = tmp_path / "config/rag/catalog-release.json"
    pins.parent.mkdir(parents=True)
    pins.write_text(json.dumps({"player-v5": {"eldenring": spec, "convergence": spec}}), encoding="utf-8")
    app = create_app(facade=KnowledgeFacade(), detail_enabled=True, mcp_enabled=False, project_root=tmp_path)
    state = app.state

    def service(layer):
        build, digest = spec[layer]
        repo = SimpleNamespace(build_id=build, manifest={"database_sha256": digest}, public_only=False,
                               is_mod_guide=False, verified_database_identity=(1, 2, 3, 4))
        return SimpleNamespace(repository=repo, profile=Profile.LOCAL_FULL, serving_dataset_id="eldenring")

    state.search_service = service("rag")
    state.detail_projection_service = service("detail")
    state.detail_diagnostics = {"status": "ready"}
    state.dataset_choices = lambda include: [
        {"id": key, "available": True, "capabilities": {}} for key in ("eldenring", "convergence")
    ]
    repo = state.detail_projection_service.repository
    repo.manifest.update({
        "rag_baseline": {"build_id": "rag", "database_sha256": "b" * 64},
        "options": {"detail_game_version": "1.17.1", "entry_content": {
            "version": "entry-content-build-v1", "enrichments": "c" * 64,
        }},
    })
    catalog = state.catalog_service = object.__new__(CatalogService)
    catalog.repository, catalog.build_id = repo, repo.build_id
    catalog.article_types = {
        ITEM: ["weapon"], OTHER: ["weapon"], ENEMY: ["creature"], PLACE: ["location"],
        TWIN: ["location"], AREA: ["location"], ELSEWHERE: ["location"],
    }
    catalog.article_names = {
        ITEM: "同名武器", OTHER: "同名武器", ENEMY: "守卫", PLACE: "同名洞窟",
        TWIN: "同名洞窟", AREA: "北方", ELSEWHERE: "南方",
    }
    catalog.article_names_en = {ITEM: "Long staff", PLACE: "Cave", TWIN: "Cave", AREA: "North", ELSEWHERE: "South"}
    catalog._all_entity_ids = frozenset(catalog.article_names)
    catalog._canonical_by_member = {**{key: key for key in catalog.article_names}, VARIANT: ITEM}
    catalog._member_dlc = {ITEM: 0, VARIANT: 1, OTHER: 1, PLACE: 1, TWIN: 1}
    catalog.region_labels = {"North": "北方", "South": "南方"}
    catalog.faction_labels = {"nomadic": "流浪商人"}
    rows = [
        _row("row-1", region="North", location="Near Tower",
             verification_status="verified_item_id_with_derived_region"),
        _row("row-2", VARIANT, "merchant", region="South", location="Road", source_entity_id=ENEMY,
             prerequisites=[{"summary_zh": "never-return"}]),
        _row("row-3", OTHER, "crafting"),
        _row("row-4", OTHER, "starting_equipment"),
        _row("row-5", OTHER, "pickup", location="Near Cave"),
    ]
    repo.iter_acquisitions = lambda: iter(rows)
    with closing(sqlite3.connect(":memory:", check_same_thread=False)) as db:
        db.executescript("""
            CREATE TABLE entry_enrichments(entity_id,build_id,kind,visibility,section_json);
            CREATE TABLE entities(entity_id,build_id,entity_type,name_zh,name_zh_normalized,name_en_normalized);
            INSERT INTO entities VALUES ('a','detail','location','高塔','高塔','tower'),
                ('b','detail','location','洞窟一','洞窟一','cave'), ('c','detail','location','洞窟二','洞窟二','cave'),
                ('d','old','location','never-return','never-return','tower');
        """)
        repo._ro_conn = lambda: db
        for member in (ITEM, VARIANT):
            _section(db, member, [_place(PLACE), _place(TWIN, "场景事件奖励；never-return"),
                                  {"entity_id": ELSEWHERE, "relation": "region"}])
        _section(db, OTHER, [_place(PLACE, "场景宝物；never-return")])
        _section(db, ENEMY, [_place(PLACE)])
        _section(db, PLACE, [{"entity_id": AREA, "relation": "region"}])
        _section(db, TWIN, [{"entity_id": OTHER, "relation": "item"}])
        with TestClient(app, base_url="http://127.0.0.1", client=("127.0.0.1", 44321)) as client:
            yield client, db, rows


def _get(client, path=ROUTES, **params):
    response = client.get(path, params=params or None)
    assert response.status_code == 200, response.text
    assert response.headers["cache-control"] == "private, no-store"
    return response.json()


def test_loot_presets_filter_before_grouping_and_bind_cursors(mounted):
    client, _, rows = mounted
    catalog = client.app.state.catalog_service
    bone, seed = "er:goods:15340", "er:goods:10010"
    for key in (bone, seed):
        catalog.article_types[key] = ["material"]
        catalog.article_names[key] = "Same label"
        catalog._canonical_by_member[key] = key
        catalog._member_dlc[key] = 0
        rows.append(_row(key, key, region="North"))
    catalog._all_entity_ids = frozenset(catalog.article_names)
    complete = _get(client)
    assert _get(client, loot="all") == complete
    assert _get(client, loot="common", group_by="article")["article_route_totals"] == {bone: 1}
    assert _get(client, loot="upgrades", group_by="article")["article_route_totals"] == {seed: 1}
    assert _get(client, loot="growth", group_by="article")["article_route_totals"] == {seed: 1}
    assert _get(client, loot="stones")["total"] == 0
    assert _get(client, loot="compact", entity_type="material")["items"] == _get(client, entity_id=seed)["items"]
    assert _get(client, loot="gear")["items"] == [r for r in complete["items"] if r["entity_type"] == "weapon"]
    assert _get(client, PLACES, loot="gear") == _get(client, PLACES)
    assert _get(client, PLACES, loot="magic")["total"] == 0
    token = _get(client, loot="compact", limit=1)["next_cursor"]
    assert token and client.get(ROUTES, params={"cursor": token, "loot": "gear"}).status_code == 409
    assert client.get(ROUTES, params={"cursor": token}).status_code == 409
    for path in (ROUTES, PLACES, "/v1/map/graces", "/v1/map/landmarks", "/v1/map/grace-pins", "/v1/map/markers"):
        for query in ("loot=other", "loot=gear&loot=magic"):
            assert client.get(f"{path}?{query}").status_code == 422


def test_reused_inputs_recheck_each_record_and_refresh_when_repository_changes(mounted):
    from elden_rag.retrieval.pagination import filter_hash

    client, db, rows = mounted
    db.execute("DELETE FROM entry_enrichments")
    rows[:] = [
        _row("empty"), _row("a", location="Tower"), _row("b", location="Tower", withdrawn=True),
        _row("c", VARIANT, location="Tower"), _row("other", OTHER, location="Tower"),
        _row("bad", location="Tower", source_refs=[_source(revoked=True)]),
        _row("typed", location="Tower", source_refs=[_source(uses=["local"])]),
        _row("prerequisite", prerequisites=["Defeat the guard"]),
        _row("requirement", requirements=[{"summary_zh": "护符"}]),
        _row("provider", source_entity=ENEMY), _row("stage", earliest_stage="early"),
        _row("craft", method="crafting"), _row("start", method="starting_equipment"),
    ]
    first = {row["acquisition_id"]: row for row in _get(client)["items"]}
    assert set(first) == {"a", "c", "other", "typed", "prerequisite", "requirement",
                          "provider", "stage", "craft", "start"}
    assert first["a"]["member_id"] == ITEM and first["c"]["member_id"] == VARIANT
    for key, row in first.items():
        assert row["route_id"] == filter_hash(("map-routes-v1", "eldenring", "detail", "a" * 64, "acquisition", key))
    assert first["other"]["entity_id"] == OTHER and first["provider"]["source_entity_id"] == ENEMY
    assert all(first[key]["has_conditions"] for key in ("prerequisite", "requirement", "stage"))
    repo = client.app.state.detail_projection_service.repository
    repo.verified_database_identity = (1, 2, 3, 5)
    rows[1]["source_refs"][0]["withdrawn"] = True
    rows[3]["location"] = "River"
    client.app.state.catalog_service.article_names[ITEM] = "重载武器"
    second = {row["acquisition_id"]: row for row in _get(client)["items"]}
    assert set(second) == set(first) - {"a"}
    assert second["c"]["location"] == "River" and second["c"]["name"] == "重载武器"


def test_geography_batch_keeps_only_compatible_typed_sections(mounted):
    client, db, rows = mounted
    rows.clear()
    db.execute("DELETE FROM entry_enrichments")
    baseline = {
        "kind": "geography", "availability": "available",
        "source_refs": [_source("local_original_game_geography")], "data": {"links": [_place(PLACE)]},
    }
    for invalid in (
        {"kind": "plot"}, {"availability": "no_data"}, {"context": {"game_version": "1.17.0"}},
        {"context": {"dataset_id": "elsewhere"}}, {"data": {"links": json.dumps([_place(PLACE)])}},
        {"source_refs": json.dumps(baseline["source_refs"])}, {"data": {"links": None}}, {"source_refs": None},
    ):
        db.execute("INSERT INTO entry_enrichments VALUES (?, 'detail', 'geography', 'local_only', ?)",
                   (ITEM, json.dumps({**baseline, **invalid})))
    valid = {**baseline, "context": {"game_version": "1.17.1", "dataset_id": "eldenring"}}
    db.execute("INSERT INTO entry_enrichments VALUES (?, 'detail', 'geography', 'local_only', ?)",
               (OTHER, json.dumps(valid)))
    assert [(r["entity_id"], r["place_id"]) for r in _get(client)["items"]] == [(OTHER, PLACE)]


def test_failed_concurrent_geography_read_never_installs_a_partial_index(mounted, monkeypatch):
    from elden_rag.application import map_routes

    client, _, _ = mounted
    repo = client.app.state.detail_projection_service.repository
    monkeypatch.setattr(map_routes, "DetailReadOnlyRepository", type(repo))

    def unavailable(repo):
        yield from ()
        raise sqlite3.OperationalError("never-return")

    with monkeypatch.context() as patch:
        patch.setattr(map_routes, "place_evidence", unavailable)
        failure = client.get(ROUTES)
        assert failure.status_code == 503 and "never-return" not in failure.text
        assert not client.app.state.map_reader._rows
    assert _get(client)["total"] == 8


def test_distinct_shop_view_filters_then_counts_pairs_before_paging(mounted, monkeypatch):
    from elden_rag.application import map_routes

    client, _, rows = mounted
    rows.extend([
        _row("offer-1", ITEM, "merchant", earliest_stage="At start"),
        _row("offer-2", ITEM, "merchant", region="North", location="Market", earliest_stage="At start"),
    ])
    monkeypatch.setattr(map_routes, "shop_counterparts", lambda _: {"offer-1": "offer-2"})
    raw = _get(client, method="merchant")
    assert raw["total"] == 3
    assert all("unlocated_offer" not in row for row in raw["items"])
    args = dict(method="merchant", offers="distinct")
    first = _get(client, limit=1, **args)
    last = _get(client, cursor=first["next_cursor"], limit=1, **args)
    assert not last["next_cursor"] and first["total"] == last["total"] == 2
    assert first["methods"] == {"merchant": 2}
    assert {row["acquisition_id"] for row in first["items"] + last["items"]} == {"row-2", "offer-2"}
    assert _get(client, group_by="article", **args)["article_route_totals"] == {ITEM: 2}
    assert _get(client, region="North", **args)["items"][0]["acquisition_id"] == "offer-2"
    bare = next(row for row in raw["items"] if row["acquisition_id"] == "offer-1")
    for field in ("route_id", "acquisition_id"):
        assert _get(client, **args, **{field: bare[field]})["items"] == [bare]
    assert _get(client, method="merchant") == raw
    raw_cursor = _get(client, method="merchant", limit=1)["next_cursor"]
    assert client.get(ROUTES, params={**args, "cursor": raw_cursor}).status_code == 409
    assert client.get(ROUTES, params={"method": "merchant", "cursor": first["next_cursor"]}).status_code == 409


@pytest.mark.parametrize("path", [
    ROUTES + "?offers=anything", ROUTES + "?offers=distinct&offers=distinct",
    PLACES + "?offers=distinct", "/v1/map/graces?offers=distinct",
])
def test_unknown_or_misplaced_offer_views_are_rejected(mounted, path):
    assert mounted[0].get(path).status_code == 422


def test_article_pages_keep_all_filtered_facets_and_real_representative_routes(mounted):
    client, _, _ = mounted
    all_routes = _get(client)
    assert all_routes.get("article_route_totals") is None
    first = _get(client, group_by="article", limit=1)
    second = _get(client, group_by="article", cursor=first["next_cursor"])
    assert second["next_cursor"] is None
    assert first["article_route_totals"] == {ITEM: 4}
    assert second["article_route_totals"] == {OTHER: 4}
    for page in (first, second):
        assert page["total"] == 8 and page["article_total"] == 2
        for field in ("entity_types", "methods", "regions", "scopes"):
            assert page[field] == all_routes[field]
        representative, = page["items"]
        assert representative in all_routes["items"]
        assert representative["source_kind"] == "acquisition" and representative["location"]
        details = _get(client, entity_id=representative["entity_id"])
        assert details["total"] == 4 and representative in details["items"]
    assert second["items"][0]["acquisition_id"] == "row-5"
    assert first["items"] + second["items"] == _get(client, group_by="article")["items"]
    for usual, grouped in ((_get(client, limit=1), {"group_by": "article"}), (first, {})):
        response = client.get(ROUTES, params={**grouped, "cursor": usual["next_cursor"]})
        assert response.status_code == 409


def test_article_route_totals_count_only_the_requested_scope_and_do_not_hide_place_links(mounted):
    client, _, _ = mounted
    for filters in ({"region": "North"}, {"place_id": PLACE}, {"q": "cave"}, {"scope": "base"},
                    {"method": "merchant"}, {"entity_id": VARIANT}, {"acquisition_id": "row-3"}):
        raw = _get(client, **filters)
        grouped = _get(client, **filters, group_by="article")
        assert grouped["article_total"] == len(grouped["items"]) == len(grouped["article_route_totals"])
        assert grouped["total"] == sum(grouped["article_route_totals"].values()) == raw["total"]
        for item in grouped["items"]:
            matches = [row for row in raw["items"] if row["entity_id"] == item["entity_id"]]
            assert item in matches and len(matches) == grouped["article_route_totals"][item["entity_id"]]
            if filters.get("place_id"):
                assert item["source_kind"] == "place_link"
    empty = _get(client, group_by="article", q="no-such-location")
    assert empty["availability"] == "empty" and empty["article_route_totals"] == {}


def test_marker_subset_and_provider_lookups_use_the_same_visible_rows(mounted):
    from elden_rag.application.map_routes import MapQuery, UnknownMapEntry

    client, _, _ = mounted
    state = client.app.state
    catalog = state.catalog_service
    repo = catalog.repository
    reader = state.map_reader
    provided = reader.by_provider(catalog, repo, entity_id=ENEMY)
    assert [(r.member_id, r.acquisition_id) for r in provided] == [(VARIANT, "row-2")]
    assert not reader.by_provider(catalog, repo, entity_id="")
    assert not reader.by_provider(catalog, repo, entity_id=ITEM)
    rows = _get(client)["items"]
    selection = frozenset(r["route_id"] for r in rows if r["acquisition_id"] in {"row-1", "row-2", "row-5"})
    assert len(selection) == 3
    assert not reader.select(catalog, repo, query=MapQuery(), route_ids=frozenset())
    for filters in ({}, {"scope": "base"}, {"method": "pickup", "q": "Cave"}, {"region": "North"},
                    {"entity_type": "weapon", "scope": "dlc"}, {"place_id": PLACE}, {"entity_id": VARIANT},
                    {"entity_id": ITEM, "location": "Tower"}, {"route_id": provided[0].route_id}):
        actual = reader.select(catalog, repo, query=MapQuery(**filters), route_ids=selection)
        expected = [r for r in _get(client, **filters)["items"] if r["route_id"] in selection]
        assert sorted((r.model_dump(mode="json") for r in actual), key=lambda r: r["route_id"]) == sorted(
            expected, key=lambda r: r["route_id"]
        )
    with pytest.raises(UnknownMapEntry):
        reader.select(catalog, repo, query=MapQuery(entity_id="missing"), route_ids=selection)
    catalog.build_id = "other"
    assert not reader.select(catalog, repo, query=MapQuery(), route_ids=selection)
    assert not reader.by_provider(catalog, repo, entity_id=ENEMY)


def test_places_reverse_to_the_same_article_clues_without_claiming_an_item_pin(mounted):
    client, db, _ = mounted
    db.execute("PRAGMA query_only=ON")
    reads = []
    db.set_trace_callback(reads.append)
    caps = _get(client, PICKER)["datasets"]
    assert [row["capabilities"]["map_routes"] for row in caps] == [True, False]
    assert not any(row["capabilities"]["map_markers"] for row in caps)
    assert reads == []
    routes = _get(client)
    assert (routes["dataset_id"], routes["build_id"], routes["availability"]) == ("eldenring", "detail", "available")
    assert routes["marker_status"] == "no_verified_positions"
    assert routes["total"] == 8 and routes["article_total"] == 2
    assert sum(routes["methods"].values()) == routes["total"]
    assert routes["regions"] == [{"id": "North", "name": "北方", "total": 3},
                                 {"id": "South", "name": "南方", "total": 1}]
    places = _get(client, PLACES, q="同名")
    assert places["total"] == 2 and {item["id"] for item in places["items"]} == {PLACE, TWIN}
    north, = _get(client, PLACES, region="北方")["items"]
    assert north["region_id"] == AREA and north["total"] == north["article_total"] == 2
    assert north["methods"] == {"pickup": 1, "chest": 1}
    for item in places["items"]:
        back = _get(client, place_id=item["id"])
        expected = [r for r in routes["items"] if r["place_id"] == item["id"]]
        assert back["items"] == expected and back["total"] == item["total"]
        for clue in back["items"]:
            assert clue["acquisition_id"] is clue["member_id"] is None
            assert (clue["source_kind"], clue["precision"], clue["evidence_scope"]) == ("place_link", "place", "article")
            assert _get(client, entity_id=clue["entity_id"], route_id=clue["route_id"])["items"] == [clue]
    event, = _get(client, place_id=TWIN)["items"]
    assert event["method"] == "unknown" and event["region"] is None
    assert _get(client, entity_id=VARIANT, place_id=PLACE)["availability"] == "empty"
    assert _get(client, place_id=PLACE, region="South")["total"] == 0
    assert _get(client, entity_id=ENEMY)["total"] == 0
    assert sum("FROM entities" in sql for sql in reads) == sum("FROM entry_enrichments" in sql for sql in reads) == 1
    text = json.dumps([places, routes])
    assert all(word not in text for word in ("map_layer", "map_id", '"positions"', "map_images", "never-return",
                                              "local_regulation", "source_refs", "local_param_row_id"))


def test_each_predicate_applies_to_one_route_and_text_is_not_a_place_id(mounted):
    client, _, _ = mounted
    pickup, = _get(client, entity_id=ITEM, region="北方", location="高塔", method="pickup")["items"]
    assert pickup["place_id"] is None and pickup["acquisition_id"] == "row-1"
    assert pickup["region_status"] == "derived" and pickup["precision"] == "text"
    assert pickup["location_zh"] == "高塔附近" and pickup["evidence_scope"] == "member"
    assert _get(client, region="north", q="ＬＯＮＧ", location="tower", method="pickup")["items"] == [pickup]
    variant, = _get(client, entity_id=VARIANT)["items"]
    assert variant["member_id"] == VARIANT and variant["entity_id"] == ITEM
    assert variant["source_entity_id"] == ENEMY and variant["has_conditions"] is True
    assert variant["region_status"] == "unconfirmed"
    assert _get(client, route_id=variant["route_id"])["items"] == [variant]
    assert _get(client, acquisition_id=variant["acquisition_id"], entity_id=ITEM)["items"] == [variant]
    assert _get(client, acquisition_id=variant["acquisition_id"], entity_id=OTHER)["items"] == []
    assert _get(client, acquisition_id=variant["acquisition_id"], route_id=pickup["route_id"])["items"] == []
    assert _get(client, entity_id=ITEM, location="Tower", method="merchant")["total"] == 0
    assert _get(client, entity_id=ITEM, region="North", location="Road")["total"] == 0
    assert _get(client, entity_id=OTHER, route_id=variant["route_id"])["total"] == 0
    assert _get(client, place_id=PLACE, method="merchant")["total"] == 0
    ambiguous, = _get(client, location="Near Cave")["items"]
    assert ambiguous["location_zh"] is ambiguous["place_id"] is None
    for method in ("crafting", "starting_equipment"):
        unlocated, = _get(client, method=method)["items"]
        assert unlocated["precision"] == "unknown" and unlocated["region_status"] == "missing"


def test_item_type_and_content_scope_count_clues_across_pages_and_places(mounted):
    client, _, _ = mounted
    catalog = client.app.state.catalog_service
    catalog.article_types[OTHER] = ["shield"]
    first = _get(client, limit=1)
    assert first["entity_types"] == {"weapon": 4, "shield": 4}
    assert first["scopes"] == {"base": 4, "dlc": 4}
    assert _get(client, scope="all", cursor=first["next_cursor"])["total"] == 8
    places = _get(client, PLACES, limit=1)
    assert places["total"] == 2 and places["route_total"] == 3
    assert places["entity_types"] == {"weapon": 2, "shield": 1}
    assert places["scopes"] == {"base": 2, "dlc": 1}
    cave = places["items"][0]
    assert cave["entity_types"] == {"weapon": 1, "shield": 1}
    assert cave["scopes"] == {"base": 1, "dlc": 1}
    # The place and alias are DLC, but the displayed weapon is a base-game article.
    variant, = _get(client, entity_id=VARIANT, scope="base", entity_type="weapon")["items"]
    assert variant["member_id"] == VARIANT and variant["scope"] == "base"
    assert _get(client, scope="dlc", entity_id=VARIANT)["total"] == 0
    for endpoint in (PLACES, ROUTES):
        params = dict(region="北方", entity_type="shield", scope="dlc", method="pickup", q="同名洞窟")
        page = _get(client, endpoint, **params)
        assert page["total"] == 1 and page["entity_types"] == {"shield": 1} and page["scopes"] == {"dlc": 1}
        assert _get(client, endpoint, **{**params, "scope": "base"})["total"] == 0
        assert _get(client, endpoint, **{**params, "method": "chest"})["total"] == 0
        empty = _get(client, endpoint, entity_type="weapon", scope="dlc")
        assert empty["availability"] == "empty" and empty["scopes"] == empty["entity_types"] == {}
        cursor = first["next_cursor"] if endpoint == ROUTES else places["next_cursor"]
        for condition in ({"scope": "base"}, {"scope": "dlc"}, {"entity_type": "weapon"}):
            assert client.get(endpoint, params={"cursor": cursor, **condition}).status_code == 409
        for invalid in ({"scope": "yes"}, {"entity_type": "creature"}, {"entity_type": "weapon,shield"},
                        [("scope", "base"), ("scope", "dlc")]):
            assert client.get(endpoint, params=invalid).status_code == 422


def test_local_labels_use_canonical_identity_preserve_qualifiers_and_never_create_edges(mounted):
    client, db, rows = mounted
    catalog = client.app.state.catalog_service
    catalog._canonical_by_member.update({
        "gate-1": PLACE, "gate-2": PLACE, "mine-1": PLACE, "mine-2": TWIN,
        "lake-1": PLACE, "lake-2": PLACE, "seller-1": ENEMY, "seller-2": ENEMY, "host": ENEMY,
    })
    db.executescript("""
        INSERT INTO entities VALUES
            ('gate-1','detail','location','北门','北门','gate'),
            ('gate-2','detail','location','北门','北门','gate'),
            ('mine-1','detail','location','矿洞','矿洞','mine'),
            ('mine-2','detail','location','矿洞','矿洞','mine'),
            ('lake-1','detail','location','湖岸甲','湖岸甲','bank'),
            ('lake-2','detail','location','湖岸乙','湖岸乙','bank'),
            ('seller-1','detail','creature','流浪民族的商人','流浪民族的商人','nomadic merchant'),
            ('seller-2','detail','creature','流浪民族的商人','流浪民族的商人','nomadic merchant'),
            ('host','detail','character','向导','向导','the guide'),
            ('capital','detail','location','灰城罗德尔','灰城罗德尔','leyndell, ashen capital'),
            ('capital-2','detail','location','王城罗德尔','王城罗德尔','leyndell, royal capital'),
            ('product','detail','weapon','同名武器','同名武器','long staff');
        CREATE TABLE aliases(entity_id,build_id,alias_type,normalized_alias);
        INSERT INTO aliases VALUES ('host','detail','alias','guide'), ('host','detail','evidence_alias','guide'),
            ('host','detail','alias','uncertain'), ('host','old','evidence_alias','uncertain');
    """)
    refs = [_source(), _source("er_archipelago_locations", game_version=None)]
    examples = {
        "gate": "Near Gate (2) (region unconfirmed)", "mine": "Near Mine", "bank": "Around Bank",
        "treasure": "treasure · Gate", "corpse": "corpse near Gate", "actor": "from Guide at Gate",
        "uncertain": "from Uncertain at Gate", "defeat": "defeat Guide at the Gate (region unconfirmed)",
        "tile": "m30_17", "tile-uncertain": "treasure · m60_18_29 (region unconfirmed) (2)",
    }
    rows.extend(_row(key, location=f"North :: Long staff - {text}", region="North", source_refs=refs)
                for key, text in examples.items())
    rows.extend([
        _row("title", location="North :: Long staff", region="North", source_refs=refs),
        _row("region", location="Ashen Capital :: Long staff - Near Gate", region="Ashen Capital", source_refs=refs),
        _row("vendor", method="merchant", location="North :: Long staff - from Nomadic Merchant",
             region="North", source_refs=refs),
    ])
    items = {row["acquisition_id"]: row for row in _get(client, limit=50)["items"] if row["acquisition_id"]}
    assert items["gate"]["location_zh"] == "北门附近（第 2 处）（区域待确认）"
    assert items["gate"]["location"] == "Near Gate (2) (region unconfirmed)"
    assert items["treasure"]["location_zh"] == "北门的宝物"
    assert items["corpse"]["location_zh"] == "北门附近的遗体"
    assert items["actor"]["location_zh"] == "在北门从向导处获得"
    assert items["defeat"]["location_zh"] == "在北门击败向导（区域待确认）"
    assert all(items[key]["location_zh"] is None for key in ("mine", "bank", "uncertain"))
    assert all(row["place_id"] is None and row["region_id"] is None for row in items.values())
    assert items["actor"]["source_entity_id"] is items["vendor"]["source_entity_id"] is None
    assert items["region"]["region_zh"] == "灰城罗德尔"
    assert _get(client, region="灰城罗德尔")["items"] == [items["region"]]
    assert _get(client, region="王城罗德尔")["total"] == 0
    assert _get(client, method="merchant", location="流浪商人")["items"] == [items["vendor"]]
    assert "具体商人待确认" in items["vendor"]["location_zh"]
    for key in ("tile", "tile-uncertain", "title"):
        assert items[key]["location"] is None and items[key]["precision"] == "region"
    assert _get(client, PLACES)["route_total"] == 3


@pytest.mark.parametrize("flag", [None, "0", 2, 0.0])
def test_unknown_article_scope_cannot_borrow_the_members_or_places_dlc_flag(mounted, flag):
    client, _, _ = mounted
    client.app.state.catalog_service._member_dlc[ITEM] = flag
    for endpoint, expected in ((ROUTES, 4), (PLACES, 2)):
        page = _get(client, endpoint, scope="unknown")
        assert page["scopes"] == {"unknown": expected}
        assert page["entity_types"] == {"weapon": expected}
        assert _get(client, endpoint, scope="base")["total"] == 0
        assert "unknown" not in _get(client, endpoint, scope="dlc")["scopes"]
    assert _get(client, entity_id=VARIANT)["items"][0]["scope"] == "unknown"


def test_paging_cannot_change_query_kind_digest_or_source_article(mounted):
    client, _, rows = mounted
    rows.extend(_row(f"extra-{index}", OTHER, region="North") for index in range(60))
    full = _get(client, limit=50)
    rest = _get(client, limit=50, cursor=full["next_cursor"])
    assert full["total"] == rest["total"] == 68
    assert len({row["route_id"] for row in full["items"] + rest["items"]}) == 68
    assert rest["next_cursor"] is None and any(row["precision"] == "region" for row in full["items"])
    token = full["next_cursor"]
    one = _get(client, PLACES, limit=1)
    two = _get(client, PLACES, limit=2, cursor=one["next_cursor"])
    assert one["items"] + two["items"] == _get(client, PLACES)["items"]
    for path, condition in [(PLACES, {}), (ROUTES, {"method": "pickup"}), (ROUTES, {"entity_id": OTHER}),
                            (ROUTES, {"region": "North"}), (ROUTES, {"q": "other"})]:
        response = client.get(path, params={"cursor": token, **condition})
        assert response.status_code == 409 and response.headers["cache-control"] == "private, no-store"
    state = client.app.state
    state.detail_projection_service.repository.manifest["database_sha256"] = "d" * 64
    state.local_entry_pins["eldenring"]["detail"][1] = "d" * 64
    assert client.get(ROUTES, params={"cursor": token}).status_code == 409
    assert _get(client, route_id=full["items"][0]["route_id"])["availability"] == "empty"


def test_withdrawn_unknown_and_cross_build_sources_never_enter_either_direction(mounted):
    client, db, rows = mounted
    denied = [
        None, [None], [], [_source(" ")], [_source("unknown")], [_source("er_archipelago_locations")],
        [_source(reviewed=0)], [_source(withdrawn=True)], [_source(revoked=True)], [_source(uses="not-local")],
        [_source(uses=["public"])], [_source(game_version="1.17.0")], [_source(game_version=None)],
        [_source(dataset="convergence")], [_source(kind="opinion")], [_source(license="")],
        [_source(usage_restrictions=" ")], [_source(), _source("questpath_lang_en")],
    ]
    rows.extend(_row(f"bad-{i}", source_refs=refs, region="never-return") for i, refs in enumerate(denied))
    rows.extend([
        _row("old", build_id="old", region="never-return"),
        _row("wrong-game", game_version="2.0", region="never-return"),
        _row("withdrawn", withdrawn=True, region="never-return"),
        _row("other", member="missing", region="never-return"),
        _row("enemy", member=ENEMY, region="never-return"),
        _row("unsupported", method="boss_guess", region="never-return"),
        _row("bad-id/unsafe", region="never-return"),
        _row("no-region", location="unknown", region="unmapped"),
        _row("technical", location="ItemLotParam_map 123"),
        _row("path", location="C:\\never-return\\db.sqlite"),
        _row("url", location="https://never-return.example"),
        _row("secret", location="token=never-return"),
        _row("safe", location="Hills", source_refs=[_source(uses=["local"]),
             _source("er_archipelago_locations", game_version=None)]),
    ])
    _section(db, OTHER, [_place(TWIN)], refs=[_source("local_original_game_geography", withdrawn=True)])
    _section(db, OTHER, [_place(TWIN)], refs=[_source("vanilla_verified_marker")])
    _section(db, OTHER, [_place(TWIN)], refs=[None])
    _section(db, OTHER, [_place(TWIN)], visibility="public")
    _section(db, OTHER, [_place(TWIN)], build="old")
    _section(db, OTHER, [{**_place(TWIN), "withdrawn": True}])
    _section(db, OTHER, [None, _place(ENEMY), _place("missing")])
    _section(db, TWIN, [{"entity_id": AREA, "relation": "region"}],
             refs=[_source("local_original_game_geography", uses=["public"])])
    page = _get(client)
    assert {r["acquisition_id"] for r in page["items"] if r["acquisition_id"]} == {
        "row-1", "row-2", "row-3", "row-4", "row-5", "safe",
    }
    assert page["total"] == 9 and "never-return" not in json.dumps(page)
    twin, = _get(client, place_id=TWIN)["items"]
    assert twin["entity_id"] == ITEM and twin["region_id"] is None


def test_ambiguous_parent_is_not_borrowed_from_item_or_sibling_place(mounted):
    client, db, _ = mounted
    _section(db, PLACE, [{"entity_id": ELSEWHERE, "relation": "region"}])
    links = _get(client, place_id=PLACE)["items"]
    assert len(links) == 2
    assert all(row["region_id"] is row["region"] is None for row in links)
    assert _get(client, PLACES, region="North")["total"] == 0
    assert _get(client, region="North")["total"] == 1


def test_gate_applies_to_cold_reads_picker_and_previously_cached_routes(mounted, monkeypatch):
    client, db, _ = mounted
    remote = TestClient(client.app, base_url="http://127.0.0.1", client=("192.0.2.11", 2000))
    reads = []
    db.set_trace_callback(reads.append)
    assert not _get(remote, PICKER)["datasets"][0]["capabilities"]["map_routes"]
    assert _get(remote, entity_id="unknown")["availability"] == "no_data"
    assert _get(remote, PLACES)["items"] == [] and reads == []
    assert _get(client)["total"] == 8
    reads.clear()
    for headers in [
        {"X-Forwarded-For": "127.0.0.1"}, {"Via": "proxy"}, {"Origin": "https://outside.example"},
        {"Host": "outside.example"}, {"Sec-Fetch-Site": "cross-site"},
    ]:
        response = client.get(ROUTES, headers=headers)
        assert response.json()["availability"] == "no_data" and response.json()["items"] == []
        assert response.headers["cache-control"] == "private, no-store"
    monkeypatch.setenv("ELDEN_RAG_PUBLIC_BASE_URL", "https://outside.example")
    assert _get(client, PLACES)["availability"] == "no_data"
    assert not _get(client, PICKER)["datasets"][0]["capabilities"]["map_routes"]
    assert reads == []


def test_pins_game_version_and_current_catalog_are_rechecked_on_every_read(mounted, monkeypatch):
    client, _, _ = mounted
    state = client.app.state
    repo = state.detail_projection_service.repository
    assert _get(client)["availability"] == "available"
    for owner, attr, value in [
        (repo, "is_mod_guide", True), (repo, "public_only", True), (repo, "verified_database_identity", None),
        (repo, "_overlay_mode", True), (state, "local_entry_pins", {}), (state.catalog_service, "build_id", "old"),
        (state.catalog_service, "repository", object()), (state.search_service, "serving_dataset_id", "convergence"),
    ]:
        with monkeypatch.context() as context:
            context.setattr(owner, attr, value, raising=False)
            assert _get(client)["availability"] == "no_data"
            assert not _get(client, PICKER)["datasets"][0]["capabilities"]["map_routes"]
    for target, key, value in [
        (repo.manifest["options"], "detail_game_version", "old"),
        (repo.manifest["options"], "entry_content", None), (repo.manifest, "options", "bad"),
        (repo.manifest, "database_sha256", "9" * 64),
        (repo.manifest["rag_baseline"], "database_sha256", "9" * 64),
        (state.search_service.repository.manifest, "database_sha256", "9" * 64),
    ]:
        with monkeypatch.context() as context:
            context.setitem(target, key, value)
            assert _get(client, PLACES)["availability"] == "no_data"
    state.dataset_id = state.detail_projection_service.serving_dataset_id = state.search_service.serving_dataset_id = "convergence"
    assert _get(client)["availability"] == "no_data"


def test_bad_input_and_storage_failure_never_echo_private_details(mounted, monkeypatch):
    client, db, _ = mounted
    malformed = urlsafe_b64encode(b'{"build_id":"x","filter_hash":"x","position":1e999}').decode()
    reads = []
    db.set_trace_callback(reads.append)
    for params in (
        {"method": "token=never-return"}, {"cursor": "never-return"}, {"limit": 0}, {"limit": 51},
        {"cursor": malformed},
        {"limit": "never-return"}, {"q": "  "}, {"q": "never-return" * 11}, {"place_id": ""},
        {"route_id": "never-return"}, {"acquisition_id": "path/never-return"},
        {"unknown": "never-return"}, {"region": "x\ny"},
        {"entity_id": " never-return"}, [("method", "chest"), ("method", "pickup")],
    ):
        response = client.get(ROUTES, params=params)
        assert response.status_code == 422 and "never-return" not in response.text
        assert response.headers["cache-control"] == "private, no-store"
    for params in ({"place_id": ITEM}, {"entity_id": "never-return"}, {"place_id": "never-return"}):
        response = client.get(ROUTES, params=params)
        assert response.status_code == 404 and "never-return" not in response.text
        assert response.headers["cache-control"] == "private, no-store"
    assert client.get(PLACES, params={"entity_id": ITEM}).status_code == 422
    assert not reads

    def unavailable():
        raise OSError("never-return.sqlite")

    with monkeypatch.context() as context:
        context.setattr(client.app.state.detail_projection_service.repository, "_ro_conn", unavailable)
        failure = client.get(ROUTES)
        assert failure.status_code == 503 and "never-return" not in failure.text
    db.execute("DROP TABLE entry_enrichments")
    client.app.state.detail_projection_service.repository.verified_database_identity = (1, 2, 3, 5)
    failure = client.get(PLACES)
    assert failure.status_code == 503 and "entry_enrichments" not in failure.text
    assert failure.headers["cache-control"] == "private, no-store"
    client.app.state.detail_diagnostics = {"status": "unavailable"}
    assert client.get(ROUTES).status_code == 503
