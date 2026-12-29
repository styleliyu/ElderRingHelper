"""Opt-in local projection audit. Point ELDEN_RAG_MAP_TEST_ROOT at the vanilla rag/detail parent."""
from __future__ import annotations

from collections import Counter, defaultdict
from contextlib import closing
import json
import os
from pathlib import Path
import re

from fastapi.testclient import TestClient
import pytest

from elden_rag.application.search_service import SearchService
from elden_rag.config import FeedbackConfig, Profile
from elden_rag.ingest.player_acquisition import file_hash, read_param, read_tsv, verify_snapshot
from elden_rag.interfaces.api import create_app
from elden_rag.storage import ReadOnlyRepository

pytestmark = pytest.mark.private_current


def _get(client: TestClient, endpoint: str, **params: str) -> dict:
    response = client.get(f"/v1/map/{endpoint}", params={"limit": 50, **params})
    assert response.status_code == 200
    assert response.headers.get("cache-control") == "private, no-store"
    return response.json()


def _walk(client: TestClient, endpoint: str, **params: str) -> tuple[dict, list[dict]]:
    page = first = _get(client, endpoint, **params)
    items = []
    while True:
        assert page["dataset_id"] == "eldenring" and page["build_id"] == first["build_id"]
        assert page["total"] == first["total"] and 0 < len(page["items"]) <= 50
        items.extend(page["items"])
        if not page["next_cursor"]:
            assert len(items) == first["total"]
            return first, items
        assert len(items) < first["total"]
        page = _get(client, endpoint, cursor=page["next_cursor"], **params)


def _check_counts(page: dict, rows: list[dict]) -> None:
    assert page["scopes"] == Counter(row["scope"] for row in rows)
    assert page["entity_types"] == Counter(row["entity_type"] for row in rows)
    assert page.get("route_total", page["total"]) == len(rows)


def _check_filters(client: TestClient, routes: list[dict]) -> None:
    # Compare against the independent main-article table, including members whose flag differs.
    catalog = client.app.state.catalog_service
    recorded = {key: (kind, {0: "base", 1: "dlc"}.get(dlc, "unknown"))
                for key, kind, dlc in catalog.db.execute("SELECT id, type, dlc FROM entity")}
    assert all(recorded[row["entity_id"]] == (row["entity_type"], row["scope"]) for row in routes)
    for scope in ("all", "base", "dlc", "unknown"):
        for kind in [None, *sorted({row["entity_type"] for row in routes})]:
            params = {"scope": scope, **({"entity_type": kind} if kind else {})}
            expected = [row for row in routes if (not kind or kind == row["entity_type"])
                        and (scope == "all" or scope == row["scope"])]
            _check_counts(_get(client, "routes", **params), expected)
            places = _get(client, "places", **params)
            named = [row for row in expected if row["place_id"]]
            _check_counts(places, named)
            assert places["total"] == len({row["place_id"] for row in named})
            for place in places["items"]:
                _check_counts(place, [row for row in named if row["place_id"] == place["id"]])


def _weapon_rows(client: TestClient) -> tuple[list[dict], list[dict]]:
    catalog = client.app.state.catalog_service
    detail = catalog.repository
    candidates = {row[0] for row in catalog.db.execute("""
        SELECT DISTINCT e.id FROM entity e JOIN acquisition a ON a.entity_id=e.id
        WHERE e.type='weapon' AND a.method IN ('pickup','chest')
    """)}
    geography, points = set(), set()
    for member, positions in detail._ro_conn().execute("""
        SELECT entity_id, json_extract(section_json,'$.data.positions') FROM entry_enrichments
        WHERE build_id=? AND visibility='local_only' AND kind='geography'
    """, (detail.build_id,)):
        owner = catalog.article_for_member(member)
        geography.add(owner)
        if any(p.get("role") == "pickup" for p in json.loads(positions or "[]")):
            points.add(owner)
    missing = candidates - points
    assert (len(candidates), len(missing), len(missing & geography)) == (171, 87, 0)
    rows = [row for row in detail.iter_acquisitions() if row["acquisition_type"] in ("pickup", "chest")
            and catalog.article_for_member(row["entity_id"]) in candidates]
    missing_rows = [row for row in rows if catalog.article_for_member(row["entity_id"]) in missing]
    assert Counter(row["acquisition_type"] for row in missing_rows) == {"pickup": 94, "chest": 15}
    return rows, missing_rows


def _weapon_clues(client: TestClient, routes: list[dict]) -> None:
    rows, missing_rows = _weapon_rows(client)
    visible = {row["acquisition_id"]: row for row in routes if row["acquisition_id"]}
    states = Counter()
    for raw in rows:
        clue = visible.get(raw["acquisition_id"])
        if not clue:
            assert not raw["region"] and not raw["location"]
            states["unresolved"] += 1
            continue
        assert clue["place_id"] is None
        if clue["precision"] == "region":
            assert clue["region_zh"] and not clue["location"]
            states["region_only"] += 1
        else:
            assert re.search(r"[\u3400-\u9fff]", clue["location_zh"] or clue["location"] or "")
            states["readable_zh"] += 1
    assert sum(states.values()) == len(rows)
    ashen = [row for row in routes if row["region"] == "Ashen Capital"]
    assert ashen and all(row["region_zh"] == "灰城罗德尔" for row in ashen)
    vendors = [row for row in routes if row["method"] == "merchant" and "Nomadic Merchant" in (row["location"] or "")]
    assert vendors and all("流浪商人" in row["location_zh"] and not row["place_id"] for row in vendors)
    print("pickup rows", len(rows), "without geography", len(missing_rows), "clues", dict(states),
          "nomadic merchant clues", len(vendors), "ashen capital clues", len(ashen))


def _cross_check(client: TestClient) -> None:
    picker = client.get("/v1/datasets?include_unavailable=true").json()["datasets"]
    caps = next(item["capabilities"] for item in picker if item["id"] == "eldenring")
    assert caps["map_routes"] and not caps["map_markers"]
    summary, routes = _walk(client, "routes")
    assert summary["marker_status"] == "no_verified_positions"
    assert len({row["route_id"] for row in routes}) == len(routes)
    assert len({row["entity_id"] for row in routes}) == summary["article_total"]
    assert Counter(row["method"] for row in routes) == summary["methods"]
    _check_filters(client, routes)
    _weapon_clues(client, routes)
    links, anchors, by_article = defaultdict(set), defaultdict(set), defaultdict(set)
    geography = defaultdict(set)
    for row in routes:
        assert not {"positions", "map_layer", "map_id", "x", "y", "z", "map_images", "source_refs"} & row.keys()
        by_article[row["entity_id"]].add(row["route_id"])
        if row["source_kind"] == "place_link":
            assert row["place_id"] and row["member_id"] is row["acquisition_id"] is None
            links[row["place_id"]].add(row["route_id"])
            geography[row["entity_id"]].add(("location", row["place_id"]))
            geography[row["place_id"]].add(("item", row["entity_id"]))
        else:
            assert row["place_id"] is None and row["member_id"] and row["acquisition_id"]
            anchors[row["entity_id"]].add(row["acquisition_id"])
    _, places = _walk(client, "places")
    assert len(links) == len(places)
    for place in places:
        header, matches = _walk(client, "routes", place_id=place["id"])
        assert all(header[field] == place[field] for field in ("total", "article_total", "methods", "scopes", "entity_types"))
        assert {row["route_id"] for row in matches} == links[place["id"]]
    for region in summary["regions"]:
        for label in (region["id"], region["name"]):
            assert _get(client, "routes", region=label)["total"] == region["total"]
    for row in routes[::85]:
        params = {"entity_id": row["entity_id"], "route_id": row["route_id"]}
        if row["acquisition_id"]:
            params["acquisition_id"] = row["acquisition_id"]
        assert _get(client, "routes", **params)["total"] == 1
    for article, expected in by_article.items():
        _, matches = _walk(client, "routes", entity_id=article)
        assert {row["route_id"] for row in matches} == expected
    # Validate exact acquisition IDs on the main article, and each explicit geographic edge at both ends.
    for article in sorted(anchors.keys() | geography.keys()):
        include = ["acquisition"] if article in anchors else []
        if article in geography:
            include.append("geography")
        response = client.get(f"/v1/entries/{article}/detail", params={"include": include})
        assert response.status_code == 200
        detail = response.json()
        assert detail["build_id"] == summary["build_id"]
        sections = {value["kind"]: value.get("data") or {} for value in detail["sections"]}
        ids = {item["acquisition_id"] for item in sections.get("acquisition", {}).get("records", [])}
        edges = {(link["relation"], link["entity_id"]) for link in sections.get("geography", {}).get("links", [])}
        assert len(anchors.get(article, set()) - ids) == 0
        assert len(geography.get(article, set()) - edges) == 0
    print("map routes", dict(Counter(row["source_kind"] for row in routes)), "scopes", summary["scopes"],
          "articles", summary["article_total"], "places", len(places), "regions", len(summary["regions"]),
          "detail anchors checked", sum(map(len, anchors.values())))


@pytest.fixture
def current_vanilla(monkeypatch):
    root = os.environ.get("ELDEN_RAG_MAP_TEST_ROOT")
    if not root:
        pytest.skip("requires the current local vanilla rag/detail parent")
    monkeypatch.delenv("ELDEN_RAG_DATASETS_CONFIG", raising=False)
    with ReadOnlyRepository.open_current(Path(root) / "rag") as repo, closing(
        SearchService(repo, profile=Profile.LOCAL_FULL, defer_retrieval=True)
    ) as search:
        app = create_app(
            service=search, config_path=Path("config/rag/local-full.toml"), detail_output_root=Path(root) / "detail",
            mcp_enabled=False, mcp_http_enabled=False, ui_enabled=False, ui_default_entry=False,
            feedback_config=FeedbackConfig(),
        )
        with TestClient(app, base_url="http://127.0.0.1", client=("127.0.0.1", 4456)) as client:
            yield client


def test_current_vanilla_map_lookups(current_vanilla):
    _cross_check(current_vanilla)


def test_map_loot_presets_keep_exact_targets_and_preserve_reference_identity(current_vanilla):
    client = current_vanilla
    for view, totals in {
        "all": (7707, 2294), "compact": (7329, 2279), "common": (378, 15),
        "gear": (2821, 1231), "magic": (420, 287), "upgrades": (996, 43),
        "growth": (141, 6), "stones": (725, 19), "gloveworts": (144, 20),
        "tears": (40, 37), "fragments": (48, 24), "cookbooks": (109, 97), "bearings": (105, 62),
    }.items():
        page = _get(client, "routes", loot=view, offers="distinct", group_by="article")
        assert (page["total"], page["article_total"]) == totals
        if view in ("upgrades", "common", "stones", "gloveworts"):
            assert page["entity_types"] == {"material": page["total"]}
            assert sum(page["article_route_totals"].values()) == page["total"]
        if view in ("tears", "fragments", "cookbooks", "bearings"):
            assert page["entity_types"] == {"item": page["total"]}
        if view == "growth":
            assert set(page["article_route_totals"]) == {
                f"er:goods:{key}" for key in (10010, 10020, 10030, 10040, 2010000, 2010100)
            }
    _, everyday = _walk(client, "routes", loot="common", offers="distinct")
    common = Counter(row["entity_id"] for row in everyday)
    assert common["er:goods:15340"] == 15 and min(common.values()) >= 10
    for target in ({"q": "细小兽骨"}, {"q": "Thin Beast Bones"}, {"entity_id": "er:goods:15340"}):
        assert _get(client, "routes", **target)["total"] == 15
    assert _get(client, "routes", loot="compact", q="细小兽骨")["total"] == 0
    assert _get(client, "routes", loot="compact", entity_id="er:goods:10106")["total"] == 102
    dlc = _get(client, "routes", loot="upgrades", group_by="article", scope="dlc")
    assert dlc["article_route_totals"] == {"er:goods:2010000": 45, "er:goods:2010100": 23}

    def pins(endpoint, view):
        response = client.get("/v1/map/" + endpoint, params={"loot": view})
        assert response.status_code == 200
        return {(p["entity_id"], p["layer"], p["x"], p["y"]) for p in response.json()["items"]}

    before = pins("landmarks", "all")
    after = pins("landmarks", "compact")
    assert after == {p for p in before if p[0] not in common}
    assert len(before - after) == 9
    assert pins("grace-pins", "compact") == pins("grace-pins", "all")
    assert len(pins("grace-pins", "upgrades")) == 174


def test_withdrawn_pickups_do_not_remove_independent_routes_on_the_same_lot(current_vanilla):
    for item, withdrawn, retained in (
        ("4660", "er-ap:7900245:1039530050", "er-ap:7772748:1039530050"),
        ("2003310", "er-ap:7773538:2049430500", "p10-event:chest:2049430500:2049430500:1"),
        ("10106", "p10-event:pickup:2049430500:2049430501:1", "p10-event:chest:2049430500:2049430501:1"),
    ):
        entity_id = f"er:goods:{item}"
        rejected = f"{withdrawn}:{entity_id}"
        assert _get(current_vanilla, "routes", acquisition_id=rejected)["total"] == 0
        _, routes = _walk(current_vanilla, "routes", entity_id=entity_id, offers="distinct")
        ids = {route["acquisition_id"] for route in routes}
        assert rejected not in ids
        assert f"{retained}:{entity_id}" in ids


def test_distinct_view_counts_trades_and_keeps_direct_source_links(current_vanilla):
    client = current_vanilla
    view = _get(client, "routes", offers="distinct", group_by="article")
    assert (view["total"], view["article_total"], view["methods"]["merchant"]) == (7707, 2294, 539)
    raw, rows = _walk(client, "routes", method="merchant")
    compact, trades = _walk(client, "routes", offers="distinct", method="merchant")
    assert (raw["total"], raw["article_total"]) == (940, 393)
    assert compact["article_total"] == raw["article_total"]
    assert not any("unlocated_offer" in row for row in rows + trades)
    _check_counts(compact, trades)
    ids = {row["acquisition_id"] for row in trades}
    omitted = [row for row in rows if row["acquisition_id"] not in ids]
    assert len(omitted) == 401 and Counter(row["scope"] for row in omitted) == {"base": 383, "dlc": 18}
    assert len({row["entity_id"] for row in omitted}) == 312
    for row in omitted:
        assert row["acquisition_id"].startswith("p10-shop:") and not row["region"] and not row["location"]
        suffix = row["acquisition_id"].removeprefix("p10-shop:")
        partner, = [trade for trade in trades if trade["acquisition_id"].startswith("er-ap:")
                    and trade["acquisition_id"].split(":", 2)[-1] == suffix]
        assert partner["member_id"] == row["member_id"] and partner["entity_id"] == row["entity_id"]

    item = "er:goods:8500"
    located = f"er-ap:7770013:100501:{item}"
    standby = f"p10-shop:101879:{item}"
    bare, = [r for r in omitted if r["acquisition_id"] == f"p10-shop:100501:{item}"]
    assert {r["acquisition_id"] for r in trades if r["entity_id"] == item} == {located, standby}
    assert _get(client, "routes", entity_id=item, offers="distinct", region="Limgrave")["total"] == 1
    for field in ("route_id", "acquisition_id"):
        assert _get(client, "routes", offers="distinct", **{field: bare[field]})["items"] == [bare]


def test_current_weapon_pickup_evidence(current_vanilla):
    """Inspect the bound local inputs only. A matching lot is not a point or a travel route."""
    sources = Path("data/sources")
    ap = sources / "p10-acquisition/archipelago-b8173e6-tables"
    params = sources / "eldenring-local-params"
    if not (ap / "manifest.json").is_file() or not (params / "regulation.bin").is_file():
        pytest.skip("requires the private P10 snapshot and matching local regulation")
    assert _get(current_vanilla, "routes", entity_type="weapon")["availability"] == "available"
    rows, missing = _weapon_rows(current_vanilla)
    tables = ("flag_lots.tsv", "nearest_grace.tsv", "item_grace_coords.tsv")
    manifest = verify_snapshot(ap, required=tuple(f"greenfield/{name}" for name in tables))
    revision = "sha256:" + file_hash(params / "regulation.bin")
    lots = read_param(params / "regulation-bin/ItemLotParam_map.param.xml")
    slots, nearest, positions = defaultdict(list), defaultdict(list), defaultdict(list)
    for slot in read_tsv(ap / "greenfield/flag_lots.tsv"):
        if slot["table"] == "map" and slot["category"] == "2":
            slots[slot["flag"], slot["lot"], "er:weapon:" + slot["item_id"]].append(slot)
    for near in read_tsv(ap / "greenfield/nearest_grace.tsv"):
        nearest[near["flag"]].append(near)
    for position in read_tsv(ap / "greenfield/item_grace_coords.tsv"):
        positions[position["kind"], position["key"]].append(position["map_id"])
    for row in rows:
        refs = {ref["source_id"]: ref["revision"] for ref in row["source_refs"]}
        assert refs["local_regulation"] == revision
        assert refs.get("er_archipelago_locations", refs.get("p10_archipelago_vanilla_tables")) == manifest["revision"]
        flag, key = row["source_flag_id"], row["local_param_row_id"]
        slot, = slots[flag, key, row["entity_id"]]
        suffix = f"{int(slot['slot']):02}"
        lot = lots[key]
        assert lot["getItemFlagId"] == flag and lot["lotItemCategory" + suffix] == "2"
        assert lot["lotItemId" + suffix] == slot["item_id"]
        assert lot["lotItemNum" + suffix] == slot["num"] and int(slot["num"]) > 0
        assert int(lot["lotItemBasePoint" + suffix]) > 0
    reasons = Counter()
    for row in missing:
        if row["location"]:
            continue
        flag = row["source_flag_id"]
        near = nearest[flag]
        items = positions["item", flag]
        if not near:
            reasons["no_reference"] += 1
        elif len(near) != 1 or near[0]["via"]:
            reasons["indirect_or_multiple_references"] += 1
        elif len(items) != 1:
            reasons["nonunique_item_positions"] += 1
        elif positions["grace", near[0]["grace_key"]] != items:
            reasons["different_or_unconfirmed_frame"] += 1
        else:
            reasons["requires_independent_review"] += 1
    print("confirmed item and lot slots", len(rows), "unlocated rows without geography", dict(reasons))
