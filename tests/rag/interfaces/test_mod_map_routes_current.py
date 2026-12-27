"""Opt-in local game builds. All requests stay inside the test process."""
from __future__ import annotations

from collections import Counter, defaultdict
from contextlib import closing
import os
from pathlib import Path

from fastapi.testclient import TestClient
import pytest

from elden_rag.application.search_service import SearchService
from elden_rag.config import FeedbackConfig, Profile
from elden_rag.interfaces.api import create_app
from elden_rag.storage import ReadOnlyRepository


pytestmark = pytest.mark.private_current
_URL = "/v1/map/routes"
_BUILDS = {
    "convergence": (907, 785, {"unknown": 790, "merchant": 68, "enemy_drop": 40, "chest": 9},
                    {"weapon": 308, "armor": 497, "consumable": 90, "shield": 9, "item": 3}),
    "the-hollow-throne": (16, 16, {"author_guide": 16},
                          {"spirit_ash": 7, "talisman": 3, "incantation": 3, "ash_of_war": 2, "consumable": 1}),
}


def _page(client, **query):
    response = client.get(_URL, params={"limit": 50, **query})
    assert response.status_code == 200 and response.headers["cache-control"] == "private, no-store"
    return response.json()


def _walk(client, **query):
    first = page = _page(client, **query)
    rows = []
    seen = set()
    while True:
        assert page["availability"] == "available"
        for field in ("dataset_id", "build_id", "methods", "entity_types", "text_locations", "total", "article_total"):
            assert page[field] == first[field]
        assert 0 < len(page["items"]) <= 50
        rows.extend(page["items"])
        if query.get("group_by"):
            counts = page["article_route_totals"]
            assert counts.keys() == {row["entity_id"] for row in page["items"]}
            for row in page["items"]:
                assert counts[row["entity_id"]] >= 1
        cursor = page["next_cursor"]
        if not cursor:
            break
        assert cursor not in seen
        seen.add(cursor)
        page = _page(client, **query, cursor=cursor)
    assert len(rows) == first["article_total" if query.get("group_by") else "total"]
    return first, rows


def _anchors(client, rows):
    by_member = defaultdict(dict)
    for row in rows:
        assert row["entity_id"] == row["member_id"]
        by_member[row["member_id"]][row["acquisition_id"]] = row
    for member, expected in by_member.items():
        response = client.get(f"/v1/entries/{member}/detail", params={"include": "acquisition"})
        assert response.status_code == 200
        detail = response.json()
        assert detail["build_id"] == client.app.state.catalog_service.build_id
        section, = [s for s in detail["sections"] if s["kind"] == "acquisition"]
        records = [r for r in section["data"]["records"] if r["acquisition_id"] in expected]
        assert len(records) == len(expected) == len({r["acquisition_id"] for r in records})
        for record in records:
            row = expected[record["acquisition_id"]]
            assert row["method"] == record["acquisition_type"]
            assert row["location"] == record["location"]
            field = "requirements" if row["guide_source"] == "author_guide" else "prerequisites"
            assert row["guide_hint_zh"] == record[field][0]["summary_zh"]
        reverse = _page(client, entity_id=member)
        assert {item["acquisition_id"] for item in reverse["items"]} == expected.keys()


def _labels(client, page, rows):
    named = [r for r in rows if r["location"]]
    labels = page["text_locations"]
    if page["dataset_id"] == "the-hollow-throne":
        assert not labels and not named
        return
    assert len(labels) == 139 and len(named) == 403 and len({r["entity_id"] for r in named}) == 360
    assert Counter(r["location"] for r in named) == {group["name"]: group["total"] for group in labels}
    for group in labels:
        matches = [r for r in named if r["location"] == group["name"]]
        assert group["article_total"] == len({r["entity_id"] for r in matches})
        result, recovered = _walk(client, location=group["name"])
        assert result["text_locations"] == [group]
        assert recovered == matches
    label = next(group["name"] for group in labels if len(group["name"]) > 1)
    assert _page(client, location=label + " ")["total"] == 0
    assert _page(client, q=label[:1])["total"] >= sum(r["location"] == label for r in rows)


def _boundaries(client, page, rows):
    row = rows[0]
    for key in ("route_id", "acquisition_id"):
        assert _page(client, **{key: row[key]})["items"] == [row]
    for params in ({"region": "Limgrave"}, {"regions": "Limgrave|Stormhill"}, {"scope": "base"}, {"scope": "dlc"}):
        assert _page(client, **params)["availability"] == "empty"
    for params in ({"place_id": "er:place:6301700"}, {"grace_id": "a" * 64}):
        assert _page(client, **params)["availability"] == "no_data"
    for endpoint in ("graces", "places", "markers"):
        response = client.get(f"/v1/map/{endpoint}")
        assert response.status_code == 200 and response.json()["availability"] == "no_data"
    for headers in ({"Via": "proxy"}, {"X-Forwarded-For": "127.0.0.1"}, {"Sec-Fetch-Site": "cross-site"}):
        response = client.get(_URL, params={"group_by": "article"}, headers=headers)
        assert response.status_code == 200 and response.headers["cache-control"] == "private, no-store"
        denied = response.json()
        assert denied["availability"] == "no_data" and not denied["items"] and not denied["text_locations"]
        assert denied["article_route_totals"] == {} and not denied["methods"]
    assert _page(client) == page
    cursor = _page(client, limit=1)["next_cursor"]
    for change in ({"location": "unmatched"}, {"entity_type": row["entity_type"]}, {"group_by": "article"}):
        assert client.get(_URL, params={"cursor": cursor, **change}).status_code == 409


@pytest.mark.parametrize("dataset", _BUILDS)
def test_current_mod_routes_match_every_visible_detail_and_have_no_inherited_geography(dataset, monkeypatch):
    configured = os.environ.get("ELDEN_RAG_MAP_TEST_ROOT")
    if not configured:
        pytest.skip("set ELDEN_RAG_MAP_TEST_ROOT to the vanilla rag/detail parent in a three-game release")
    root = Path(configured).resolve().parent / dataset
    if not (root / "detail/current-manifest.json").is_file():
        pytest.skip("requires the matching game sibling of the vanilla test root")
    monkeypatch.delenv("ELDEN_RAG_DATASETS_CONFIG", raising=False)
    with ReadOnlyRepository.open_current(root / "rag") as rag, closing(
        SearchService(rag, profile=Profile.LOCAL_FULL, defer_retrieval=True)
    ) as search:
        app = create_app(
            service=search, dataset_id=dataset, config_path=Path("config/rag/local-full.toml"),
            detail_output_root=root / "detail", mcp_enabled=False, mcp_http_enabled=False,
            ui_enabled=False, ui_default_entry=False, feedback_config=FeedbackConfig(),
        )
        with TestClient(app, base_url="http://127.0.0.1", client=("127.0.0.1", 4456)) as client:
            page, rows = _walk(client)
            total, articles, methods, kinds = _BUILDS[dataset]
            assert page["dataset_id"] == dataset and page["build_id"] == app.state.catalog_service.build_id
            assert page["marker_status"] == "no_verified_positions" and not page["regions"]
            assert page["scopes"] == {"unknown": total} and page["methods"] == methods
            assert page["entity_types"] == kinds and page["article_total"] == articles
            assert len({r["route_id"] for r in rows}) == len({r["acquisition_id"] for r in rows}) == total
            assert all(r["guide_source"] == ("in_game_guide" if dataset == "convergence" else "author_guide")
                       for r in rows)
            assert all(r["region_status"] == "missing" and r["precision"] == ("text" if r["location"] else "unknown")
                       and not any(r[k] for k in ("place_id", "region_id", "region", "region_zh", "location_zh",
                                                 "source_entity_id", "grace_refs")) for r in rows)
            assert all(not {"source_refs", "source_tags", "positions", "x", "y", "map_id"} & r.keys() for r in rows)
            grouped, items = _walk(client, group_by="article")
            assert grouped["total"] == total and len({r["entity_id"] for r in items}) == articles
            assert {r["entity_id"] for r in rows} == {r["entity_id"] for r in items}
            for method in methods:
                for kind in kinds:
                    matching = [r for r in rows if r["method"] == method and r["entity_type"] == kind]
                    part = _page(client, entity_type=kind, method=method, group_by="article")
                    assert part["total"] == len(matching)
                    assert part["article_total"] == len({r["entity_id"] for r in matching})
            _labels(client, page, rows)
            _boundaries(client, page, rows)
            _anchors(client, rows)
