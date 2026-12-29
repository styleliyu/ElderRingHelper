"""Exercise restricted guides through the real HTTP boundary, including cursor reuse."""
from pathlib import Path

from fastapi.testclient import TestClient
import pytest

from elden_rag.application import SearchService
from elden_rag.interfaces.api import create_app
from elden_rag.storage import ReadOnlyRepository


ROOT = Path(__file__).resolve().parents[3]
PROXY = {"Forwarded": "for=127.0.0.1"}


@pytest.fixture
def guide(monkeypatch):
    monkeypatch.delenv("ELDEN_RAG_PUBLIC_BASE_URL", raising=False)
    with ReadOnlyRepository.open_manifest(ROOT / "tests/fixtures/synthetic_release/release-manifest.json") as repo:
        app = create_app(SearchService(repo), mcp_enabled=False, detail_enabled=True, dataset_id="erte-guide")
        with TestClient(app, base_url="http://127.0.0.1", client=("127.0.0.1", 3255)) as client:
            catalog = app.state.catalog_service
            monkeypatch.setattr(catalog, "public_names_only", True)
            yield app, client


def test_only_catalogue_names_and_types_can_supply_public_hits(guide, monkeypatch):
    app, client = guide
    catalog = app.state.catalog_service
    catalog.summary()
    query = {"query": "焰星短刃"}
    assert "evidence" in client.post("/v1/search", json=query).json()["groups"][0]["results"][0]

    def private_index(*args, **kwargs):
        pytest.fail("a public title query reached the private index")

    monkeypatch.setattr(app.state.knowledge_facade, "search", private_index)
    monkeypatch.setattr(catalog, "browse", private_index)
    monkeypatch.setattr(catalog, "eligible_entity_ids", private_index)
    for view in ("player", "full"):
        response = client.post(f"/v1/search?view={view}", headers=PROXY, json=query)
        assert response.status_code == 200
        result = response.json()
        hit = result["groups"][0]["results"][0]
        assert hit["entity_id"] == "demo:weapon:ember-blade"
        assert hit["hit_channels"] == ["exact"] and hit["equipment_hint"] is None
        assert not {"preview", "mod_item", "evidence"} & hit.keys()
        assert set(result["facets"]) == {"types"}
    response = client.post("/v1/catalog", headers=PROXY, json={"exact_names": [query["query"]]})
    assert response.status_code == 200
    listing = response.json()
    assert listing["total"] == 1 and listing["items"][0]["id"] == hit["entity_id"]
    assert set(listing["items"][0]) == {"id", "type", "types", "name", "name_en", "dlc"}
    assert listing["illustrated"] == 0 and listing["numeric_fields"] == {}
    assert set(listing["facets"]) == {"types"}
    for filters in ({"guide_roles": ["fixed_art"]}, {"regions": ["PRIVATE"]}, {"effects": ["bleed"]}):
        for endpoint, payload in (("search", {"catalog_filters": filters}), ("catalog", filters)):
            result = client.post(f"/v1/{endpoint}", headers=PROXY, json={**query, **payload})
            assert result.status_code == 200 and result.json()["total"] == 0
    for body in ({"filters": {"relation": "built_in"}}, {"query": "哪些武器自带焰星短刃"}):
        assert client.post("/v1/search", headers=PROXY, json={**query, **body}).json()["total"] == 0


def test_public_paging_and_language_match_only_current_names(guide, monkeypatch):
    app, client = guide
    catalog = app.state.catalog_service
    rows = [
        {"id": str(i), "name": name, "name_en": en, "type": kind, "types": [kind], "dlc": None}
        for i, (name, en, kind) in enumerate([
            ("冰刀", "Ice Blade", "weapon"), ("刀", "Blade", "weapon"), ("刀术", "Blade Art", "skill"),
        ])
    ]
    monkeypatch.setattr(catalog, "names_for_browse", lambda sort: iter(rows))
    monkeypatch.setattr(catalog, "member_ids", {row["id"]: (row["id"],) for row in rows})
    monkeypatch.setattr(catalog, "article_for_member", lambda i: i)
    query = {"query": "BLADE", "limit_per_group": 1, "retain_results": True}
    cursor = None
    seen = []
    for _ in rows:
        response = client.post("/v1/search", headers=PROXY, json={**query, "cursor": cursor}).json()
        assert response["total"] == len(rows)
        seen.extend(response["ordered_result_ids"])
        cursor = response["next_cursor"]
        if cursor and len(seen) == 1:
            stale = client.post("/v1/search", headers=PROXY, json={**query, "query": "刀", "cursor": cursor})
            assert stale.status_code == 409
            assert client.post("/v1/search", json={**query, "cursor": cursor}).status_code in {400, 409, 422}
    assert cursor is None and seen == ["1", "2", "0"]
    for endpoint in ("catalog", "search"):
        body = {"query": "blade ice", "require_all_terms": True}
        result = client.post(f"/v1/{endpoint}", headers=PROXY, json=body).json()
        assert result["total"] == 1
        body["types" if endpoint == "catalog" else "entity_types"] = ["skill"]
        assert client.post(f"/v1/{endpoint}", headers=PROXY, json=body).json()["total"] == 0
