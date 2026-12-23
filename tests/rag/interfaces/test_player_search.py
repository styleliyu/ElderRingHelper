"""Player result order, complete pagination and rollback contracts."""

from pathlib import Path

import pytest

from elden_rag.application import SearchService
from elden_rag.application.search_service import EvidenceView
from elden_rag.retrieval import SearchRequest
from elden_rag.retrieval.pagination import CursorMismatch


ROOT = Path(__file__).resolve().parents[3]


@pytest.fixture
def service():
    active = SearchService.open(output_root=ROOT / "artifacts/rag")
    yield active
    active.close()


@pytest.mark.parametrize("query", ["米莉森", "盖利德", "大剑", "菈妮"])
def test_all_pages_are_unique_complete_and_names_precede_body(service, query):
    cursor = None
    seen = []
    tiers = []
    exact = {row["entity_id"] for row in service.repository.find_alias_matches(query, limit=10000)}
    while True:
        response = service.search(SearchRequest(query, cursor=cursor, limit_per_group=2))
        by_id = {r.entity_id: r for g in response.groups for r in g.results}
        assert set(response.ordered_result_ids) == set(by_id)
        assert [group.name for group in response.groups] == list(dict.fromkeys(
            by_id[entity_id].entity_type for entity_id in response.ordered_result_ids
        ))
        assert sum(response.group_totals.values()) == response.total
        for entity_id in response.ordered_result_ids:
            result = by_id[entity_id]
            seen.append(entity_id)
            ids = {str(v["entity_id"]) for v in result.variants}
            names = [str(v.get("name_zh") or "") for v in result.variants]
            tiers.append(0 if ids & exact else 1 if any(query in name for name in names) else 2)
        cursor = response.next_cursor
        if cursor is None:
            break
    assert len(seen) == len(set(seen)) == response.total
    assert tiers == sorted(tiers)


def test_exact_alias_precedes_name_contains_across_categories(service, monkeypatch):
    original = service.repository.find_alias_matches
    target = service.repository.find_name_contains("大剑", limit=10000)[-1]
    # Verified alias fixture: an exact alternate name must win over a partial
    # official name regardless of the older fusion priority.
    def matches(query, *, limit=100, entity_types=(), content_scope="all"):
        return (*original(query, limit=limit, entity_types=entity_types, content_scope=content_scope), {
            **target, "alias": query, "alias_type": "alias",
        })
    monkeypatch.setattr(service.repository, "find_alias_matches", matches)
    response = service.search(SearchRequest("大剑", limit=100, limit_per_group=100))
    ordered = response.ordered_result_ids
    assert ordered.index(target["entity_id"]) < 2


def test_rollback_preserves_results_evidence_and_rejects_other_order_cursor(service):
    request = SearchRequest("盖利德", limit_per_group=1)
    current = service.search(request)
    service.player_results_enabled = False
    legacy = service.search(request)
    assert legacy.ordered_result_ids is None
    assert current.total == legacy.total
    with pytest.raises(CursorMismatch):
        service.search(SearchRequest("盖利德", limit_per_group=1, cursor=current.next_cursor))
    service.player_results_enabled = True
    with pytest.raises(CursorMismatch):
        service.search(SearchRequest("盖利德", limit_per_group=1, cursor=legacy.next_cursor))


def test_preview_requires_own_description_and_accessible_support():
    entity = {"entity_id": "one", "description": "这个物品的用途。"}
    evidence = EvidenceView(evidence_id="text", evidence_type="chunk", text="别的战技介绍。")
    rows = {"text": {"evidence_type": "chunk", "entity_ids": ["one", "skill"]}}
    assert SearchService._result_preview(entity, [evidence], rows) is None
    evidence.text = "这个物品的用途。"
    rows["text"]["entity_ids"] = ["other"]
    assert SearchService._result_preview(entity, [evidence], rows) is None
    rows["text"]["entity_ids"] = ["one"]
    preview = SearchService._result_preview(entity, [evidence], rows)
    assert preview.text == entity["description"]
    assert preview.evidence_ids == ["text"]
    assert SearchService._result_preview(entity, [], rows) is None
    assert SearchService._result_preview({"entity_id": "one"}, [evidence], rows) is None
