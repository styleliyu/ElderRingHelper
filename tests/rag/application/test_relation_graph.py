from __future__ import annotations

from dataclasses import dataclass
from typing import Any

import pytest
from pydantic import ValidationError

from elden_rag.application import (
    FacadeErrorCode,
    KnowledgeFacade,
    KnowledgeFacadeError,
)
from elden_rag.application.relation_graph_service import (
    RelationGraphNotFound,
    RelationGraphService,
)
from elden_rag.domain.relation_graph import RelationGraphRequest
from elden_rag.retrieval.pagination import CursorMismatch


def _source(source_id: str = "reviewed-relationship") -> dict[str, str]:
    return {"source_id": source_id, "kind": "fact", "revision": "fixture-v1"}


def _relation(
    relationship_id: str,
    source: str,
    target: str,
    *,
    assertion_type: str = "direct_fact",
    certainty: str = "confirmed",
    directionality: str = "directed",
    inference_note: str | None = None,
) -> dict[str, Any]:
    return {
        "relationship_id": relationship_id,
        "source_entity_id": source,
        "target_entity_id": target,
        "relationship_type": "serves" if assertion_type == "direct_fact" else "hostile_to",
        "relationship_category": "allegiance" if assertion_type == "direct_fact" else "hostility",
        "directionality": directionality,
        "confidence": 1.0 if assertion_type == "direct_fact" else 0.85,
        "certainty": certainty,
        "assertion_type": assertion_type,
        "inference_note": inference_note,
        "event_name": None,
        "evidence": [
            {
                "document_id": f"doc:{relationship_id}",
                "quote": f"证据 {relationship_id}",
                "source_url": "https://example.test/reviewed",
                "source_table": "fixture",
                "source_ref": _source(),
            }
        ],
        "source_refs": [_source()],
    }


@dataclass
class _Repository:
    build_id: str = "fixture-build"
    public_only: bool = False

    def __post_init__(self) -> None:
        self.manifest = {"release_id": "fixture-release"}
        self.entities: dict[str, dict[str, Any]] = {
            entity_id: {
                "entity_id": entity_id,
                "game_id": entity_id.replace("er:npc:", "Npc:"),
                "entity_type": "character",
                "subcategory": "character",
                "name_zh": name,
                "name_en": f"{name} EN",
                "source_refs": [_source("entity-source")],
            }
            for entity_id, name in {
                "er:npc:a": "甲",
                "er:npc:b": "乙",
                "er:npc:c": "丙",
                "er:npc:d": "丁",
                "er:npc:e": "戊",
                "er:npc:z": "己",
            }.items()
        }
        self.rows = (
            _relation("rel:direct:a-b", "er:npc:a", "er:npc:b"),
            _relation("rel:incoming:c-a", "er:npc:c", "er:npc:a"),
            _relation(
                "rel:inference:b-d",
                "er:npc:b",
                "er:npc:d",
                assertion_type="plot_inference",
                certainty="high",
                inference_note="由审核文本中的共同事件推断",
            ),
            _relation(
                "rel:symmetric:b-e",
                "er:npc:b",
                "er:npc:e",
                directionality="symmetric",
            ),
        )

    def get_entity(self, entity_id: str) -> dict[str, Any] | None:
        return self.entities.get(entity_id)

    def iter_entities(self):
        yield from self.entities.values()

    def get_entities_many(self, entity_ids: tuple[str, ...]) -> dict[str, dict[str, Any]]:
        return {entity_id: self.entities[entity_id] for entity_id in entity_ids if entity_id in self.entities}

    def relation_adjacency(
        self,
        entity_ids: tuple[str, ...],
        *,
        limit: int = 10000,
    ) -> dict[str, tuple[dict[str, Any], ...]]:
        return {
            entity_id: tuple(
                row
                for row in self.rows
                if entity_id in {row["source_entity_id"], row["target_entity_id"]}
            )[:limit]
            for entity_id in entity_ids
        }

    def relation_count(self) -> int:
        return len(self.rows)


def test_character_directory_pages_candidates_and_preserves_unreviewed_status() -> None:
    repository = _Repository()
    service = RelationGraphService(repository)
    first = service.get_character_directory({"limit": 2})
    assert first.total_nodes == 6
    assert first.truncated is True
    assert first.next_cursor
    assert all(node.relation_review == "pending" for node in first.nodes)
    assert first.coverage.reviewed_relation_count == 4
    assert first.coverage.status == "incomplete"
    assert all(
        {edge.source_entity_id, edge.target_entity_id}
        <= {node.entity_id for node in first.nodes}
        for edge in first.edges
    )
    second = service.get_character_directory({"limit": 2, "cursor": first.next_cursor})
    assert {node.entity_id for node in first.nodes}.isdisjoint(
        node.entity_id for node in second.nodes
    )
    with pytest.raises(CursorMismatch):
        service.get_character_directory({"limit": 2, "name": "甲", "cursor": first.next_cursor})


def test_character_directory_filters_and_keeps_isolated_candidate() -> None:
    repository = _Repository(public_only=True)
    repository.entities["er:npc:z"]["is_dlc"] = True
    repository.entities["er:npc:z"]["entity_type"] = "boss"
    service = RelationGraphService(repository)
    isolated = service.get_character_directory({"name": "己", "scope": "dlc", "entity_type": "boss"})
    assert [node.entity_id for node in isolated.nodes] == ["er:npc:z"]
    assert isolated.nodes[0].reviewed_edge_count == 0
    assert isolated.edges == ()
    assert isolated.profile == "public-demo"
    filtered = service.get_character_directory({"relation_type": "serves"})
    assert {node.entity_id for node in filtered.nodes} == {"er:npc:a", "er:npc:b", "er:npc:c", "er:npc:e"}
    assert all(evidence.quote is None for edge in filtered.edges for evidence in edge.evidence)
    with pytest.raises(ValueError, match="unknown relation type"):
        service.get_character_directory({"relation_type": "made_up"})


def test_character_directory_projects_build_bound_classifications_and_new_relation_types() -> None:
    repository = _Repository()
    repository.character_directory_reviews = lambda: {  # type: ignore[attr-defined]
        entity_id: {"classification": "story_actor", "relation_review": "pending"}
        for entity_id in repository.entities
    }
    consort = _relation("rel:p10:consort", "er:npc:a", "er:npc:b")
    consort["relationship_type"] = "consort_of"
    consort["relationship_category"] = "consort"
    repository.rows += (consort,)

    service = RelationGraphService(repository)
    page = service.get_character_directory({"relation_type": "consort_of"})
    assert {node.entity_id for node in page.nodes} == {"er:npc:a", "er:npc:b"}
    assert all(node.classification == "story_actor" for node in page.nodes)
    assert all(node.classification_review == "reviewed" for node in page.nodes)
    assert page.coverage.classification_reviewed_count == 6
    assert page.coverage.relation_reviewed_count == 0
    assert page.coverage.reviewed_relation_count == 5
    assert page.coverage.status == "incomplete"


def test_unknown_relation_decision_stays_visible_without_claiming_complete_coverage() -> None:
    repository = _Repository()
    repository.character_directory_reviews = lambda: {  # type: ignore[attr-defined]
        "er:npc:z": {
            "classification": "story_actor", "relation_review": "reviewed",
            "relation_review_result": "unknown", "relation_review_note": "当前资料不足，关系未知。",
        }
    }
    page = RelationGraphService(repository).get_character_directory()
    node = next(node for node in page.nodes if node.entity_id == "er:npc:z")
    assert node.reviewed_edge_count == 0
    assert node.relation_review_result == "unknown"
    assert node.relation_review_note == "当前资料不足，关系未知。"
    assert page.coverage.relation_reviewed_count == 1
    assert page.coverage.status == "incomplete"
    assert "不代表全部剧情关系已穷尽" in page.coverage.note


def test_graph_preserves_direction_assertion_and_deduplicates_nodes() -> None:
    repository = _Repository()
    graph = RelationGraphService(repository).get_graph(
        RelationGraphRequest(entity_id="er:npc:a", depth=2, limit=50)
    )

    assert graph.center_entity_id == "er:npc:a"
    assert graph.coverage.scope == "reviewed_p0_relationships"
    assert [node.entity_id for node in graph.nodes] == [
        "er:npc:a",
        "er:npc:b",
        "er:npc:c",
        "er:npc:d",
        "er:npc:e",
    ]
    assert len({node.entity_id for node in graph.nodes}) == len(graph.nodes)
    assert {edge.relationship_id for edge in graph.edges} == {
        "rel:direct:a-b",
        "rel:incoming:c-a",
        "rel:inference:b-d",
        "rel:symmetric:b-e",
    }
    incoming = next(edge for edge in graph.edges if edge.relationship_id == "rel:incoming:c-a")
    assert (incoming.source_entity_id, incoming.target_entity_id) == ("er:npc:c", "er:npc:a")
    assert incoming.path == ("er:npc:a", "er:npc:c")
    inference = next(edge for edge in graph.edges if edge.assertion_type == "plot_inference")
    assert inference.depth == 2
    assert inference.certainty == "high"
    assert inference.inference_note
    assert inference.evidence[0].quote == "证据 rel:inference:b-d"
    assert graph.coverage.is_complete is True
    assert "覆盖有限" in graph.coverage.note


def test_graph_cursor_is_stable_and_bound_to_build_and_query() -> None:
    repository = _Repository()
    service = RelationGraphService(repository)
    first = service.get_graph({"entity_id": "er:npc:a", "depth": 2, "limit": 2})
    assert first.next_cursor
    second = service.get_graph(
        {
            "entity_id": "er:npc:a",
            "depth": 2,
            "limit": 2,
            "cursor": first.next_cursor,
        }
    )
    assert set(edge.relationship_id for edge in first.edges).isdisjoint(
        edge.relationship_id for edge in second.edges
    )

    repository.build_id = "another-build"
    with pytest.raises(CursorMismatch):
        service.get_graph(
            {
                "entity_id": "er:npc:a",
                "depth": 2,
                "limit": 2,
                "cursor": first.next_cursor,
            }
        )


def test_graph_empty_and_unknown_semantics_are_distinct() -> None:
    service = RelationGraphService(_Repository())
    empty = service.get_graph("er:npc:z")
    assert empty.edges == ()
    assert [node.entity_id for node in empty.nodes] == ["er:npc:z"]
    assert empty.next_cursor is None
    assert "没有可达" in empty.coverage.note

    with pytest.raises(RelationGraphNotFound):
        service.get_graph("er:npc:missing")


def test_graph_request_is_strictly_bounded() -> None:
    with pytest.raises(ValidationError):
        RelationGraphRequest(entity_id="er:npc:a", depth=3)
    with pytest.raises(ValidationError):
        RelationGraphRequest(entity_id="er:npc:a", limit=201)
    with pytest.raises(ValidationError):
        RelationGraphRequest(entity_id="er:npc:a", depth=True)  # type: ignore[arg-type]


def test_facade_exposes_graph_and_maps_missing_center() -> None:
    repository = _Repository()
    facade = KnowledgeFacade(relation_graph_service=RelationGraphService(repository))
    graph = facade.get_entry_graph("er:npc:a")
    assert graph.build_id == "fixture-build"
    with pytest.raises(KnowledgeFacadeError) as caught:
        facade.get_entry_graph("er:npc:missing")
    assert caught.value.code is FacadeErrorCode.NOT_FOUND


def test_public_graph_drops_local_evidence_text_and_provenance() -> None:
    repository = _Repository(public_only=True)
    graph = RelationGraphService(repository).get_graph("er:npc:a")
    edge = graph.edges[0]
    assert edge.evidence[0].quote is None
    assert edge.evidence[0].source_table is None
    assert edge.source_refs[0].source_id == "release:fixture-release"
    wire = str(graph.model_dump(mode="json"))
    assert "record_id" not in wire
    assert "D:\\" not in wire
    assert "private" not in wire.casefold()
