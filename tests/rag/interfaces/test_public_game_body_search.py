"""A public request must not identify a game entry by its local-only body."""
from __future__ import annotations

import re
from unittest.mock import Mock

import pytest

from tests.rag.interfaces.test_map_routes_current import current_vanilla
from tests.rag.interfaces.test_public_read import PROXY, site


def _private_phrase(repo, member: str, title: str) -> str:
    texts = [
        row["text"] for row in repo.chunks_for_entity(member, limit=60)
        if row["content_type"] == "item_description" and row["language"] == "zh-CN"
        and row["title"] == title and row["publicly_releasable"] == 0
    ]
    if len(texts) != 1 or not (match := re.search(r"[\u4e00-\u9fff]{9}", texts[0])):
        pytest.fail(f"Missing unique local description for {member}")
    return match.group()


def _search(client, text: str, *, public: bool, retain: bool, facets: bool, **options) -> dict:
    response = client.post("/v1/search?view=player", headers=PROXY if public else {}, json={
        "query": text, "retain_results": retain, "include_facets": facets, **options,
    })
    assert response.status_code == 200
    return response.json()


def _hits(data: dict) -> dict[str, list[str]]:
    return {row["entity_id"]: row["hit_channels"] for group in data["groups"] for row in group["results"]}


@pytest.mark.synthetic_contract
def test_public_search_skips_unfiltered_bm25_for_results_and_relaxed_facets(site, monkeypatch):
    app, client = site
    bm25 = app.state.search_service.retrievers["bm25"]
    retrieve = Mock(wraps=bm25.retrieve)
    monkeypatch.setattr(bm25, "retrieve", retrieve)
    for phrase in ("旷野远处云雾中的山顶", "合成 全文 线索"):
        _search(client, phrase, public=False, retain=False, facets=False, entity_types=["weapon"])
        assert retrieve.called
        retrieve.reset_mock()
        result = _search(client, phrase, public=True, retain=True, facets=True, entity_types=["weapon"])
        assert result["facet_scope"] == "strong_matches"
        retrieve.assert_not_called()


@pytest.mark.private_current
def test_public_search_does_not_recall_local_game_bodies_or_count_them_in_facets(current_vanilla, monkeypatch):
    monkeypatch.delenv("ELDEN_RAG_PUBLIC_BASE_URL", raising=False)
    client = current_vanilla
    repo = client.app.state.search_service.repository
    for member in ("er:weapon:15030000", "er:weapon:17060000", "er:weapon:21100000"):
        title = repo.get_entity(member)["name_zh"]
        phrase = _private_phrase(repo, member, title)
        local = _hits(_search(client, phrase, public=False, retain=True, facets=True))
        assert "bm25" in local[member]
        for retain, facets, filters in (
            (False, False, {}),
            (True, True, {}),
            # Relaxing this filter for facet counts must not restore the hidden matches.
            (False, True, {"entity_types": ["armor"]}),
        ):
            result = _search(client, phrase, public=True, retain=retain, facets=facets, **filters)
            assert result["total"] == 0 and not _hits(result)
            assert not result["weak_results"] and not result["ordered_result_ids"]
            assert result["next_cursor"] is None
            if facets:
                assert result["facet_scope"] == "strong_matches"
                counts = [item["count"] for group in result["facets"].values() for item in group]
                assert not any(counts)
            else:
                assert result["facets"] is None
        names = _hits(_search(client, title, public=True, retain=True, facets=True))
        assert "exact" in names[member]
        again = _hits(_search(client, phrase, public=False, retain=False, facets=False))
        assert "bm25" in again[member]
