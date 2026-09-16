from __future__ import annotations

from pathlib import Path

from elden_rag.storage import ReadOnlyRepository


ROOT = Path(__file__).resolve().parents[3]
ARTIFACTS = ROOT / "artifacts" / "rag"


def test_repository_relation_adjacency_is_batched_and_keeps_reviewed_rows() -> None:
    repository = ReadOnlyRepository.open_current(ARTIFACTS)
    try:
        center = "er:npc:110600"
        adjacency = repository.relation_adjacency((center,))
        rows = adjacency[center]
        assert rows
        assert repository.relation_count() == 22
        assert all(
            center in {row["source_entity_id"], row["target_entity_id"]}
            for row in rows
        )
        assert all(row["relationship_id"].startswith("rel:") for row in rows)

        batched = repository.relation_adjacency((center, "er:npc:121600"))
        assert set(batched) == {center, "er:npc:121600"}
        assert any(
            row["relationship_id"] == "rel:blaidd:serves:ranni"
            for row in batched[center]
        )
    finally:
        repository.close()


def test_repository_relation_query_uses_endpoint_indexes() -> None:
    repository = ReadOnlyRepository.open_current(ARTIFACTS)
    try:
        plan = repository._connection.execute(
            """
            EXPLAIN QUERY PLAN
            SELECT * FROM relations
            WHERE build_id = ? AND (source_entity_id = ? OR target_entity_id = ?)
            """,
            (repository.build_id, "er:npc:110600", "er:npc:110600"),
        ).fetchall()
        detail = " ".join(str(row[3]).casefold() for row in plan)
        assert "idx_relations_source" in detail or "idx_relations_target" in detail
    finally:
        repository.close()
