"""Exercise the live vanilla catalogue and the same batch card lookup used by the reader."""
from dataclasses import asdict
import json

import pytest

from tests.rag.interfaces.test_map_routes_current import current_vanilla


pytestmark = pytest.mark.private_current


def test_collections_reference_only_current_articles_and_resolvable_cards(current_vanilla):
    from elden_rag.application.topic_legendaries import LEGENDARIES
    from elden_rag.application.topic_motifs import MOTIFS

    client = current_vanilla
    response = client.get("/v1/topics/collections")
    assert response.status_code == 200
    assert response.headers["cache-control"] == "private, no-store"
    payload = response.json()
    catalog = client.app.state.catalog_service
    assert payload["dataset_id"] == "eldenring"
    assert payload["build_id"] == catalog.build_id == catalog.repository.build_id
    expected = [asdict(card) for card in (*LEGENDARIES, *MOTIFS)]
    assert expected and payload["items"] == json.loads(json.dumps(expected))
    keys = sorted({eid for card in payload["items"] for chapter in card["chapters"] for eid in chapter["entries"]})
    assert all(catalog.article_for_member(eid) == eid for eid in keys)
    for start in range(0, len(keys), 100):
        batch = keys[start:start + 100]
        result = client.post("/v1/entries/summary", json={"entity_ids": batch})
        assert result.status_code == 200
        assert [item["entity_id"] for item in result.json()["items"]] == batch


def test_collection_acquisitions_match_every_current_detail_and_link_to_the_same_record(current_vanilla):
    client = current_vanilla
    directory = client.get("/v1/topics/collections").json()
    checked = set()
    all_records = set()
    for card in directory["items"]:
        response = client.get(f"/v1/topics/collections/{card['slug']}/acquisitions")
        assert response.headers["cache-control"] == "private, no-store"
        if not card["target"]:
            assert response.status_code == 404
            continue
        assert response.status_code == 200
        page = response.json()
        assert page["slug"] == card["slug"]
        assert page["dataset_id"] == "eldenring" and page["build_id"] == directory["build_id"]
        ids = [eid for chapter in card["chapters"] for eid in chapter["entries"]]
        assert [item["entity_id"] for item in page["items"]] == ids
        assert len(ids) == card["target"]
        for item in page["items"]:
            eid = item["entity_id"]
            detail = client.get(f"/v1/entries/{eid}/detail", params={"include": "acquisition"})
            assert detail.status_code == 200
            body = detail.json()
            assert body["build_id"] == page["build_id"] and body["entry"]["entity_id"] == eid
            section, = body["sections"]
            assert section["kind"] == "acquisition" and section["availability"] in ("available", "no_data")
            rows = section["data"]["records"] if section["availability"] == "available" else []
            assert item["records"] == [
                {key: row[key] for key in ("acquisition_id", "region", "region_zh", "acquisition_type")}
                for row in rows
            ]
            assert all(row["acquisition_id"].endswith(":" + eid) for row in rows)
            assert len({row["acquisition_id"] for row in rows}) == len(rows)
            assert rows
            all_records.update(row["acquisition_id"] for row in rows)
            checked.add(eid)
    assert len(checked) == 30 and len(all_records) == 35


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
