from __future__ import annotations

from dataclasses import dataclass
from types import SimpleNamespace
from typing import Any

import pytest
from pydantic import ValidationError

from elden_rag.application import (
    FacadeErrorCode,
    KnowledgeFacade,
    KnowledgeFacadeError,
)
from elden_rag.application.entry_chapters import compose_entry
from elden_rag.application.entry_detail_service import EntryDetailService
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


def _story_boss():
    repo = _Repository()
    boss, child = "er:npc:b", "er:npc:a"
    for entity in repo.entities.values():
        entity["build_id"] = repo.build_id
    repo.entities[boss].update(entity_type="boss", subcategory="boss")
    repo.rows = (
        {**_relation("rel:kin", child, boss), "relationship_type": "child_of", "build_id": repo.build_id},
    )
    reviews = {
        eid: {"entity_id": eid, "build_id": repo.build_id, "classification": "story_actor",
              "relation_review": "reviewed", "relation_review_result": "evidenced_subset",
              "evidence_ids": ["name:" + eid]} for eid in repo.entities
    }
    repo.character_directory_reviews = lambda: reviews
    service = SimpleNamespace(
        repository=repo, build_id=repo.build_id, profile="local-full",
        get_entity=lambda eid: {
            "build_id": repo.build_id, "status": "found", "entity": repo.entities[eid],
            "related_entities": [row for key, row in repo.entities.items() if key != eid],
            "relations": repo.relation_adjacency((eid,))[eid],
        },
    )
    return EntryDetailService(service), repo, reviews


def test_boss_chapter_requires_a_reviewed_direct_relationship_and_preserves_its_direction():
    reader, repo, _ = _story_boss()
    detail = reader.get_detail("er:npc:b")
    assert [s.kind for s in detail.sections] == ["overview", "enemy", "relationship_summary", "evidence"]
    section = detail.sections[2]
    assert section.availability == "available" and section.data.related_entity_ids == ("er:npc:a",)
    assert section.data.relation_count == 1
    only = reader.get_detail({"entity_id": "er:npc:b", "include": ["relationship_summary"]})
    assert only.sections == (section,)
    for eid in ("er:npc:b", "er:npc:a"):
        graph = reader.get_relation_graph(eid)
        assert graph.center.entity_id == eid and len(graph.edges) == 1
        edge = graph.edges[0]
        assert (edge.source_entity_id, edge.target_entity_id) == ("er:npc:a", "er:npc:b")
    repo.entities["er:npc:c"].update(entity_type="boss", subcategory="boss")
    repo.entities["er:npc:c"]["identity_id"] = repo.entities["er:npc:b"]["identity_id"] = "er:identity:combined"
    assert all(s.kind != "relationship_summary" for s in reader.get_detail("er:npc:c").sections)


@pytest.mark.parametrize("cause", [
    "creature", "anonymous", "unreviewed", "no_identity_evidence", "no_endpoint", "unresolved_endpoint",
    "unverified_endpoint", "missing_document", "missing_source", "opinion", "inference", "unknown_type",
    "stale_relation", "stale_review", "stale_entity", "public", "guide", "missing_directory", "withdrawn",
])
def test_unqualified_boss_gets_no_relationship_chapter(cause):
    reader, repo, reviews = _story_boss()
    row = repo.rows[0]
    if cause == "creature":
        repo.entities["er:npc:b"]["entity_type"] = "creature"
    elif cause == "anonymous":
        reviews["er:npc:b"]["classification"] = "anonymous_or_type_actor"
    elif cause == "unreviewed":
        reviews["er:npc:b"]["relation_review"] = "pending"
    elif cause == "no_identity_evidence":
        reviews["er:npc:b"]["evidence_ids"] = []
    elif cause == "no_endpoint":
        del repo.entities["er:npc:a"]
    elif cause == "unresolved_endpoint":
        repo.entities["er:npc:a"]["subcategory"] = "unresolved_actor_name"
    elif cause == "unverified_endpoint":
        reviews["er:npc:a"]["relation_review_result"] = "ambiguous_identity"
    elif cause == "missing_document":
        row["evidence"] = [{"document_id": "  "}]
    elif cause == "missing_source":
        row["source_refs"] = []
    elif cause == "opinion":
        row["source_refs"][0]["kind"] = "opinion"
    elif cause == "inference":
        row.update(assertion_type="plot_inference", certainty="high", inference_note="共现")
    elif cause == "unknown_type":
        row["relationship_type"] = "co_occurrence"
    elif cause == "stale_relation":
        row["build_id"] = "another"
    elif cause == "stale_review":
        reviews["er:npc:a"]["build_id"] = "another"
    elif cause == "stale_entity":
        repo.entities["er:npc:b"]["build_id"] = "another"
    elif cause == "public":
        repo.public_only = True
    elif cause == "guide":
        repo.is_mod_guide = True
    elif cause == "missing_directory":
        del repo.character_directory_reviews
    elif cause == "withdrawn":
        row["visibility"] = "withdrawn"
    assert all(s.kind != "relationship_summary" for s in reader.get_detail("er:npc:b").sections)
    requested = reader.get_detail({"entity_id": "er:npc:b", "include": ["relationship_summary"]})
    assert requested.sections[0].availability == "not_applicable"


@pytest.mark.parametrize("lang", ["zh", "en"])
def test_public_reading_never_publishes_a_boss_chapter_even_with_displayable_references(lang):
    reader, _, _ = _story_boss()
    for eid, expected in (("er:npc:b", False), ("er:npc:a", True)):
        raw = reader.get_detail(eid).model_dump(mode="json")
        assert any(section["kind"] == "relationship_summary" for section in raw["sections"])
        public = compose_entry(raw, dataset_id="eldenring", lang=lang, guide=False)
        assert bool(public.data("relationship_summary")) is expected
