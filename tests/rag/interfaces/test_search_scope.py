"""Hermetic HTTP checks for the shared browsing/retrieval range."""
from pathlib import Path

import pytest
from fastapi.testclient import TestClient

from elden_rag.application import SearchService
from elden_rag.interfaces.api import create_app
from elden_rag.retrieval import SearchRequest
from elden_rag.retrieval.pagination import filter_hash
from elden_rag.storage import ReadOnlyRepository


ROOT = Path(__file__).resolve().parents[3]
WEAPON = "demo:weapon:ember-blade"


@pytest.fixture
def client(monkeypatch):
    monkeypatch.delenv("ELDEN_RAG_PUBLIC_BASE_URL", raising=False)
    with ReadOnlyRepository.open_manifest(
        ROOT / "tests/fixtures/synthetic_release/release-manifest.json"
    ) as repository:
        source_stats = ({'stat_id': 'synthetic:weapon', 'entity_id': WEAPON, 'context': 'shared',
                         'weight': 1, 'status_buildup': {'bleed': 50}},)
        monkeypatch.setattr(repository, 'iter_retrieval_stats', lambda: iter([
            {**row, 'status_buildup': {'bleed': 50}} if row['entity_id'] == WEAPON else row
            for row in source_stats
        ]))
        # Synthetic mechanics establish an explicit, independently selected
        # range without shipping game data or depending on ignored local files.
        monkeypatch.setattr(repository, "iter_detail_records", lambda: iter([{
            "entity_id": WEAPON, "detail_kind": "weapon",
            "base": {"categories": {"weapon_type": 14}},
            "computed": {"equipment": {"rows": [{
                "affinity": "standard", "upgrade_level": 0,
                "status_buildup": {"bleed": 50},
            }]}},
        }]), raising=False)
        with TestClient(create_app(SearchService(repository), mcp_enabled=False),
                        base_url="http://127.0.0.1", client=("127.0.0.1", 3210)) as client:
            yield client


@pytest.mark.parametrize("types", [[], ["weapon"]])
def test_keyword_and_empty_keyword_browse_share_detailed_range(client, types):
    filters = {"weapon_types": ["14"], "effects": ["bleed"]}
    catalogue = client.post("/v1/catalog", json={"types": types, **filters}).json()
    assert {row["id"] for row in catalogue["items"]} == {WEAPON}
    response = client.post("/v1/search", json={
        "query": "焰星短刃", "entity_types": types, "catalog_filters": filters,
    })
    assert response.status_code == 200
    body = response.json()
    assert body["total"] == 1
    assert body["ordered_result_ids"] == [WEAPON]
    assert body["request"]["catalog_filters"] == filters


def test_empty_selected_range_cannot_reopen_global_exact_or_fuzzy_search(client):
    for query in ["焰星短刃", "火焰"]:
        response = client.post("/v1/search", json={"query": query,
            "catalog_filters": {"effects": ["frost"]}})
        assert response.status_code == 200
        assert response.json()["total"] == response.json()["weak_total"] == 0


def test_selected_range_is_bound_to_cursor_and_cannot_be_supplied_as_arbitrary_ids(client):
    first = SearchRequest("火焰", allowed_entity_ids=frozenset({WEAPON}))
    assert filter_hash(first) != filter_hash(SearchRequest("火焰"))
    assert filter_hash(first) != filter_hash(SearchRequest("火焰", allowed_entity_ids=frozenset()))
    response = client.post("/v1/search", json={"query": "火焰", "allowed_entity_ids": [WEAPON]})
    assert response.status_code == 422
