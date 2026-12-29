"""Opt-in, same-release checks for viewport queries. No requests leave the test process."""
from __future__ import annotations

from collections import Counter, defaultdict
import os
from pathlib import Path

import pytest

from elden_rag.storage.entry_images import EntryImageStore
from elden_rag.storage.map_grace_snapshot import snapshot_identity
from tests.rag.interfaces.test_map_routes_current import _check_counts, _get, _walk, current_vanilla


pytestmark = pytest.mark.private_current
REGIONS = ("Limgrave", "Stormhill", "Weeping")
VIEW = "|".join(REGIONS)


@pytest.fixture(params=[False, True], ids=["original", "local-repairs"])
def viewport_reader(current_vanilla, request, monkeypatch):
    if not request.param:
        monkeypatch.delattr(current_vanilla.app.state, "repair_pair")
    return current_vanilla, request.param


def test_current_view_is_the_exact_union_before_grouping_and_paging(viewport_reader):
    client, repaired = viewport_reader
    baseline = _get(client, "routes")
    # Nine duplicate merchant rows and three pickups are withdrawn. All retain other sources.
    expected_routes = 8108 if repaired else 8120
    assert (baseline["total"], baseline["article_total"]) == (expected_routes, 2294 if repaired else 2285)
    assert baseline["methods"]["merchant"] == (940 if repaired else 949)
    # The unregioned child is a base material even though its AP parent is a DLC item.
    assert baseline["scopes"] == ({"base": 6772, "dlc": 1336} if repaired else {"base": 6783, "dlc": 1337})
    altus = _get(client, "routes", region="Altus")
    assert (altus["total"], altus["article_total"]) == ((401, 199) if repaired else (402, 197))
    kept = "er-ap:7772748:1039530050:er:goods:4660"
    disputed = "er-ap:7900245:1039530050:er:goods:4660"
    _, pickups = _walk(client, "routes", entity_id="er:goods:4660", method="pickup")
    assert Counter(r["acquisition_id"] for r in pickups) == Counter([kept] if repaired else [kept, disputed])
    assert all(r["region"] == "Altus" and r["scope"] == "base" and not r["grace_refs"] for r in pickups)
    bosses = _get(client, "routes", region="Altus", method="boss_reward")
    assert (bosses["total"], bosses["article_total"]) == (31, 26 if repaired else 24)
    known = [r["id"] for r in baseline["regions"]]
    assert len(known) == 37
    maximum = _get(client, "routes", regions="|".join([*known, "unmapped-1", "unmapped-2", "unmapped-3"]))
    # Twelve menu rows lose the Hold. Of the three withdrawn pickups, only the child lacked a region.
    assert maximum["total"] == expected_routes - (2802 if repaired else 2791)
    assert maximum["scopes"] == ({"base": 4378, "dlc": 928} if repaired else {"base": 4400, "dlc": 929})
    assert maximum["regions"] == baseline["regions"]
    singles = {}
    for region, total in zip(REGIONS, (330 if repaired else 328, 5, 180), strict=True):
        _, rows = _walk(client, "routes", region=region)
        assert len(rows) == total and all(row["region"] == region for row in rows)
        singles.update({row["route_id"]: row for row in rows})
    page, union = _walk(client, "routes", regions=VIEW)
    assert page["build_id"] == baseline["build_id"]
    assert page["marker_status"] == "no_verified_positions"
    assert (page["total"], page["article_total"]) == ((515, 244) if repaired else (513, 241))
    assert len(singles) == len(union) and all(singles[row["route_id"]] == row for row in union)
    assert Counter(row["source_kind"] for row in union) == {"acquisition": 448 if repaired else 446, "place_link": 67}
    church_offers = {
        "er-ap:7770506:101980:er:goods:7000",
        "er-ap:7770517:101975:er:goods:7060",
        "er-ap:7770518:101976:er:goods:7080",
    }
    church = {row["acquisition_id"] for row in union if row["region"] == "Limgrave" and row["method"] == "merchant"}
    assert church & church_offers == (church_offers if repaired else set())
    assert {r["id"]: r["total"] for r in page["regions"]} == Counter(r["region"] for r in union)
    articles = Counter(r["entity_id"] for r in union)
    seen = {}
    cursor = None
    while True:
        grouped = _get(client, "routes", regions="|".join(reversed(REGIONS)) if cursor else VIEW,
                       group_by="article", limit=17, **({"cursor": cursor} if cursor else {}))
        for key in ("regions", "scopes", "entity_types", "methods", "article_total", "total"):
            assert grouped[key] == page[key]
        assert grouped["article_route_totals"] == {r["entity_id"]: articles[r["entity_id"]] for r in grouped["items"]}
        for row in grouped["items"]:
            assert row["entity_id"] not in seen and singles[row["route_id"]] == row
            seen[row["entity_id"]] = row
        cursor = grouped["next_cursor"]
        if not cursor:
            break
    assert seen.keys() == articles.keys()
    weapon = "er:weapon:9000000"
    assert articles[weapon] == 2 and seen[weapon]["source_kind"] == "acquisition"
    assert {(r["region"], r["source_kind"]) for r in union if r["entity_id"] == weapon} == {
        ("Limgrave", "acquisition"), ("Stormhill", "place_link"),
    }
    accessory = "er:accessory:6070"
    assert articles[accessory] == 2 and _get(client, "routes", entity_id=accessory)["total"] == 26
    links, places = _walk(client, "places", regions=VIEW)
    named = [r for r in union if r["place_id"]]
    assert (len(places), len(named), len({r["entity_id"] for r in named})) == (13, 67, 49)
    assert {r["id"]: r["total"] for r in places} == Counter(r["place_id"] for r in named)
    _check_counts(links, named)
    params = dict(regions=VIEW, scope="base", entity_type="weapon")
    all_weapons = _get(client, "routes", **params)
    assert (all_weapons["total"], all_weapons["article_total"]) == (40, 36)
    weapons = _get(client, "routes", **params, method="pickup")
    assert (weapons["total"], weapons["article_total"]) == ((15, 13) if repaired else (19, 17))
    assert weapons["items"] == [r for r in union if r["entity_type"] == "weapon" and r["method"] == "pickup"]
    # These four scene objects have independent chest evidence. The route set must remain intact.
    chests = _get(client, "routes", **params, method="chest")
    assert (chests["total"], chests["article_total"]) == ((4, 4) if repaired else (0, 0))
    assert chests["items"] == [r for r in union if r["entity_type"] == "weapon" and r["method"] == "chest"]
    chest_ids = {
        "er-ap:7772819:942370060:er:weapon:13010000",
        "er-ap:7772820:942370070:er:weapon:3030000",
        "er-ap:7772869:1043310910:er:weapon:3180000",
        "er-ap:7774368:1044350900:er:weapon:6020000",
    }
    assert {r["acquisition_id"] for r in chests["items"]} == (chest_ids if repaired else set())
    routes = [*weapons["items"], *chests["items"]]
    assert len({r["route_id"] for r in routes}) == 19
    assert len({r["entity_id"] for r in routes}) == 17
    assert chest_ids <= {r["acquisition_id"] for r in routes}
    assert not _get(client, "routes", regions=VIEW, scope="dlc")["total"]
    assert _get(client, "routes", regions="limgrave|Weeping Peninsula")["total"] == 0
    assert _get(client, "routes") == baseline


def test_current_cross_region_article_media_stays_on_the_same_build(current_vanilla):
    client = current_vanilla
    images = Path(os.environ["ELDEN_RAG_MAP_TEST_ROOT"]).resolve().parents[1] / "images" / "eldenring"
    if not (images / "manifest.json").is_file():
        pytest.skip("requires the matching local vanilla image package")
    store = EntryImageStore(images, rag_build_id=client.app.state.search_service.repository.build_id)
    page, rows = _walk(client, "routes", regions=VIEW)
    owners = defaultdict(set)
    for row in rows:
        owners[row["entity_id"]].add(row["region"])
    assert Counter(map(len, owners.values())) == {1: 202, 2: 42}
    assert all(owners[f"er:goods:{item}"] == {"Limgrave"} for item in (7000, 7060, 7080))
    for owner in owners:
        image = store.get(owner, build_id=page["build_id"])
        assert image and store.get(owner, build_id="unrelated-build") is None
        for variant in (image.thumbnail, image.detail):
            version, kind, filename = variant.url.rsplit("/", 3)[1:]
            assert store.file(version, kind, filename).is_file()


def test_current_graces_count_only_matching_rows_and_distances(current_vanilla):
    client = current_vanilla
    if snapshot_identity(client.app.state.detail_projection_service.repository) is None:
        pytest.skip("requires the pinned local grace references")
    _, rows = _walk(client, "routes", regions=VIEW)
    linked = [r for r in rows if r["grace_refs"]]
    page, groups = _walk(client, "graces", regions=VIEW)
    assert (page["total"], page["route_total"], page["article_total"]) == (35, 139, 72)
    assert {r["id"]: r["total"] for r in groups} == Counter(ref["id"] for r in linked for ref in r["grace_refs"])
    _check_counts(page, linked)
    gate, = _get(client, "graces", q="Gatefront", regions=VIEW)["items"]
    radius = _get(client, "routes", regions=VIEW, grace_id=gate["id"], within_m=50, group_by="article")
    expected = Counter(r["entity_id"] for r in linked
                       if any(ref["id"] == gate["id"] and min(ref["distances_m"]) <= 50 for ref in r["grace_refs"]))
    assert radius["total"] == 2 and radius["article_route_totals"] == expected
    assert all(row["region"] == "Limgrave" for row in radius["items"])


def test_current_shadow_regions_do_not_imply_item_scope(viewport_reader):
    client, repaired = viewport_reader
    view = "Gravesite|Scadu Altus"
    page, rows = _walk(client, "routes", regions=view)
    # The corrected Gravesite reward adds one DLC article. Scadu Altus loses its only route
    # for another DLC article, whose independent pickup is outside this view.
    assert (page["total"], page["article_total"]) == (580 if repaired else 581, 255)
    assert page["scopes"] == {"base": 185, "dlc": 395 if repaired else 396}
    assert Counter(r["region"] for r in rows) == {"Gravesite": 232, "Scadu Altus": 348 if repaired else 349}
    for region, count in (("Gravesite", 115 if repaired else 114), ("Scadu Altus", 177 if repaired else 178)):
        assert len({r["entity_id"] for r in rows if r["region"] == region}) == count
    rewards = {r["acquisition_id"] for r in rows if r["region"] == "Gravesite" and r["method"] == "boss_reward"}
    assert "er-ap:7900143:20701:er:accessory:7000" in rewards
    assert ("er-ap:7770691:20700:er:weapon:14510000" in rewards) == repaired
    assert ("er-ap:7770691:20701:er:accessory:7000" in rewards) != repaired
    disputed = "er-ap:7773538:2049430500:er:goods:2003310"
    item = "er:goods:2003310"
    assert [r["acquisition_id"] for r in rows if r["entity_id"] == item] == ([] if repaired else [disputed])
    _, pickups = _walk(client, "routes", entity_id=item, method="pickup")
    expected = {"er-ap:7771862:20010480:er:goods:2003310": "Enir Ilim"}
    if not repaired:
        expected[disputed] = "Scadu Altus"
    assert Counter((r["acquisition_id"], r["region"]) for r in pickups) == Counter(expected.items())
    assert all(r["scope"] == "dlc" and r["member_id"] == item for r in pickups)
    for scope, count in (("base", 58), ("dlc", 197)):
        filtered, items = _walk(client, "routes", regions=view, scope=scope)
        assert filtered["article_total"] == count
        assert items == [row for row in rows if row["scope"] == scope]


def test_current_region_corrections_follow_the_request_on_the_same_app(current_vanilla):
    client = current_vanilla
    query = {"regions": ["Altus"], "acquisition_types": ["boss_reward"], "limit": 100}
    corrections = {
        "er:weapon:3150000": "er-ap:7773802:10820:er:weapon:3150000",
        "er:weapon:3060000": "er-ap:7773810:20100:er:weapon:3060000",
    }
    for headers in ({}, {"Via": "proxy"}, {}, {"Sec-Fetch-Site": "cross-site"}):
        local = not headers
        response = client.post("/v1/catalog", json=query, headers=headers)
        assert response.status_code == 200 and response.headers["cache-control"] == "private, no-store"
        result = response.json()
        assert result["total"] == (26 if local else 24)
        present = corrections.keys() & {item["id"] for item in result["items"]}
        assert present == (corrections.keys() if local else set())
        counts = {option["value"]: option["count"] for option in result["facets"]["regions"]}
        assert counts["Altus"] == result["total"]
        for member, corrected in corrections.items():
            page = client.get("/v1/map/routes", params={"acquisition_id": corrected}, headers=headers)
            assert page.status_code == 200 and page.headers["cache-control"] == "private, no-store"
            routes = page.json()
            if local:
                route, = routes["items"]
                assert route["acquisition_id"] == corrected
                assert (route["member_id"], route["region"], route["method"]) == (member, "Altus", "boss_reward")
            else:
                assert routes["availability"] == "no_data" and not routes["items"]
