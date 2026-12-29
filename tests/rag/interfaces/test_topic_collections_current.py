"""Exercise the live vanilla catalogue and the same batch card lookup used by the reader."""
from collections import Counter
from dataclasses import asdict
from itertools import permutations
import json
import re

import pytest

from elden_rag.application.topic_motifs import MOTIFS
from elden_rag.application.topic_playstyles import PLAYSTYLES
from elden_rag.storage.local_repairs import use_repairs
from elden_rag.storage.map_routes import acquisition_evidence
from tests.rag.interfaces.test_map_routes_current import current_vanilla


pytestmark = pytest.mark.private_current


def test_collections_reference_only_current_articles_and_resolvable_cards(current_vanilla):
    from elden_rag.application.topic_legendaries import LEGENDARIES

    client = current_vanilla
    response = client.get("/v1/topics/collections")
    assert response.status_code == 200
    assert response.headers["cache-control"] == "private, no-store"
    payload = response.json()
    catalog = client.app.state.catalog_service
    assert payload["dataset_id"] == "eldenring"
    assert payload["build_id"] == catalog.build_id == catalog.repository.build_id
    expected = [asdict(card) for card in (*LEGENDARIES, *MOTIFS, *PLAYSTYLES)]
    assert len(expected) == 95 and payload["items"] == json.loads(json.dumps(expected))
    chapters = [chapter["entries"] for card in payload["items"] for chapter in card["chapters"]]
    assert len(chapters) == 1910 and sum(map(len, chapters)) == 10256
    pairs = {pair for entries in chapters for pair in permutations(entries, 2)}
    assert len(pairs) == 31186 and all(source != target for source, target in pairs)
    keys = sorted({eid for entries in chapters for eid in entries})
    assert len(keys) == 2814
    assert all(catalog.article_for_member(eid) == eid for eid in keys)
    scopes = Counter()
    for start in range(0, len(keys), 100):
        batch = keys[start:start + 100]
        result = client.post("/v1/entries/summary", json={"entity_ids": batch})
        assert result.status_code == 200
        body = result.json()
        assert body["build_id"] == payload["build_id"]
        assert [item["entity_id"] for item in body["items"]] == batch
        scopes.update(item["is_dlc"] for item in body["items"])
    assert scopes == {False: 2060, True: 754}


def test_collection_acquisitions_match_every_current_detail_and_link_to_the_same_record(current_vanilla):
    client = current_vanilla
    directory = client.get("/v1/topics/collections").json()
    checked = set()
    all_records = set()
    styles = {card.slug for card in (*MOTIFS, *PLAYSTYLES)}
    catalog = client.app.state.catalog_service
    seen_styles = set()
    recipes = set()
    for card in directory["items"]:
        response = client.get(f"/v1/topics/collections/{card['slug']}/acquisitions")
        assert response.headers["cache-control"] == "private, no-store"
        playstyle = card["slug"] in styles
        assert response.status_code == 200, card["slug"]
        page = response.json()
        assert page["slug"] == card["slug"]
        assert page["dataset_id"] == "eldenring" and page["build_id"] == directory["build_id"]
        ids = [eid for chapter in card["chapters"] for eid in chapter["entries"]]
        assert [item["entity_id"] for item in page["items"]] == ids
        if playstyle:
            assert not card["target"]
            assert any(item["records"] for item in page["items"])
            seen_styles.add(card["slug"])
            with use_repairs((catalog.repository, client.app.state.repair_pair)):
                evidence = catalog.repository.acquisitions_for_entities(ids)
        else:
            assert len(ids) == card["target"]
        for item in page["items"]:
            eid = item["entity_id"]
            detail = client.get(f"/v1/entries/{eid}/detail", params={"include": "acquisition"})
            assert detail.status_code == 200
            body = detail.json()
            assert body["build_id"] == page["build_id"] and body["entry"]["entity_id"] == eid
            section, = body["sections"]
            assert section["kind"] == "acquisition"
            state = section["availability"]
            if playstyle and state == "not_applicable":
                assert not section.get("data") and not item["records"]
                continue
            assert state in ("available", "no_data") or playstyle and state == "partial"
            rows = section["data"]["records"] if state != "no_data" else []
            if playstyle:
                direct = {r["acquisition_id"]: r for r in evidence[eid]}
                expected = []
                for row in rows:
                    key = row.get("acquisition_id")
                    if not key:
                        assert state == "partial" and row["acquisition_type"] == "unknown"
                    elif key not in direct:
                        assert any(key.endswith(":" + other) for other in catalog.member_ids[eid] if other != eid)
                    elif key.startswith("p10-local-replacement:"):
                        assert row["acquisition_type"] == "unknown"
                    elif any(ref["source_id"] == f"acquisition_review:{eid}" for ref in direct[key]["source_refs"]):
                        assert not acquisition_evidence(direct[key])
                    elif not acquisition_evidence(direct[key]):
                        assert key.startswith(("er:quest-acquisition:", "p10-placement:unknown:"))
                        assert row["acquisition_type"] == "quest_reward"
                    else:
                        assert row["acquisition_type"] == direct[key]["acquisition_type"]
                        expected.append(row)
                rows = expected
            assert item["records"] == [
                {key: row[key] for key in ("acquisition_id", "region", "region_zh", "acquisition_type")}
                for row in rows
            ]
            for row in rows:
                key = row["acquisition_id"]
                if playstyle and row["acquisition_type"] == "crafting":
                    assert re.fullmatch(r"p10-crafting:er:recipe:[0-9]+", key)
                    assert any(r["entity_id"] == eid and r["build_id"] == page["build_id"]
                               and r["acquisition_id"] == key and r["acquisition_type"] == "crafting"
                               for r in evidence[eid])
                    recipes.add(key)
                else:
                    assert key.endswith(":" + eid)
            assert len({row["acquisition_id"] for row in rows}) == len(rows)
            if not playstyle:
                assert rows
                all_records.update(row["acquisition_id"] for row in rows)
                checked.add(eid)
    assert len(checked) == 30 and len(all_records) == 35
    assert seen_styles == styles and len(styles) == len(MOTIFS) + len(PLAYSTYLES) == 91
    assert "p10-crafting:er:recipe:30100" in recipes


def test_repaired_records_are_consistent_across_local_readers_and_isolated_from_other_requests(current_vanilla):
    client = current_vanilla
    record = "er-ap:7773802:10820:er:weapon:3150000"
    legacy = "/v1/entities/er:weapon:3150000"
    detail = "/v1/entries/er:weapon:3150000/detail?include=acquisition"
    series = "/v1/topics/collections/legendary-armaments/acquisitions"
    for headers in ({}, {"via": "proxy"}, {"X-Client-IP": "192.0.2.1"}, {"Sec-Fetch-Site": "cross-site"}, {}):
        entity = client.get(legacy, headers=headers)
        page = client.get(detail, headers=headers)
        listing = client.get(series, headers=headers)
        assert page.status_code == 200
        section, = page.json()["sections"]
        if headers:
            assert entity.status_code == listing.status_code == 404
            assert section["availability"] == "no_data"
            assert record not in page.text
            continue
        assert entity.status_code == listing.status_code == 200
        assert all(res.headers["cache-control"] == "private, no-store" for res in (entity, page, listing))
        assert section["availability"] == "available"
        assert record in {a["acquisition_id"] for a in entity.json()["acquisitions"]}
        assert record in {a["acquisition_id"] for a in section["data"]["records"]}
        item, = [item for item in listing.json()["items"] if item["entity_id"] == "er:weapon:3150000"]
        assert [row["acquisition_id"] for row in item["records"]] == [record]
