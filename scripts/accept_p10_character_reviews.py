"""Check the isolated P10 character review build and its public/legacy boundaries."""

from __future__ import annotations

import argparse
import json
from pathlib import Path

from fastapi.testclient import TestClient

from elden_rag.application import KnowledgeFacade, SearchService
from elden_rag.application.relation_graph_service import RelationGraphService
from elden_rag.config import Profile
from elden_rag.interfaces.api import create_app
from elden_rag.storage.detail_repository import DetailReadOnlyRepository


ROOT = Path(__file__).resolve().parents[1]


def _all_nodes(service: RelationGraphService) -> tuple[str, ...]:
    ids: list[str] = []
    cursor = None
    while True:
        page = service.get_character_directory({"limit": 100, "cursor": cursor})
        ids.extend(node.entity_id for node in page.nodes)
        if page.next_cursor is None:
            break
        cursor = page.next_cursor
    if len(ids) != 484 or len(set(ids)) != 484:
        raise AssertionError("directory pagination does not preserve 484 unique candidates")
    return tuple(ids)


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument(
        "--manifest", type=Path,
        default=ROOT / "artifacts/rag/p10/p3/character-reviews-v3/detail/current-manifest.json",
    )
    parser.add_argument(
        "--legacy-manifest", type=Path,
        default=ROOT / "artifacts/rag/p10/p3/wiki-v1/detail/p5-537db4bd7c10f002/build-manifest.json",
    )
    parser.add_argument(
        "--report", type=Path,
        default=ROOT / "artifacts/rag/p10/p3/character-reviews-v3/acceptance.json",
    )
    args = parser.parse_args()
    if args.report.exists():
        parser.error(f"report already exists: {args.report}")
    with DetailReadOnlyRepository.open_manifest(args.manifest) as repository:
        service = RelationGraphService(repository)
        nodes = _all_nodes(service)
        page = service.get_character_directory({"limit": 200})
        coverage = page.coverage
        if (
            coverage.available_candidate_count != 484
            or coverage.classification_reviewed_count != 484
            or coverage.relation_reviewed_count != 484
            or coverage.reviewed_relation_count != 76
            or coverage.status != "incomplete"
        ):
            raise AssertionError("character review counts or incomplete status differ")
        reviews = repository.character_directory_reviews()
        if set(reviews) != set(nodes) or any(
            row["relation_review"] != "reviewed" or not row["relation_review_result"]
            or not row["relation_review_note"] for row in reviews.values()
        ):
            raise AssertionError("classification or relation status differs from frozen candidates")
        relation_rows = repository._connection.execute(
            "SELECT relationship_id, source_entity_id, target_entity_id "
            "FROM character_relation_reviews ORDER BY relationship_id"
        ).fetchall()
        if len(relation_rows) != 54:
            raise AssertionError("54 local relationship reviews were not imported")
        for row in relation_rows:
            edge = repository.get_relation(row["relationship_id"])
            if edge is None or not edge["evidence"] or not edge["source_refs"]:
                raise AssertionError(f"relationship evidence missing: {row['relationship_id']}")
            graph = service.get_graph(row["source_entity_id"])
            if row["relationship_id"] not in {item.relationship_id for item in graph.edges}:
                raise AssertionError(f"relationship not navigable: {row['relationship_id']}")
        if service.get_character_directory({"relation_type": "consort_of"}).total_nodes == 0:
            raise AssertionError("new relationship type filter is unavailable")
        facade = KnowledgeFacade(SearchService(repository, profile=Profile.LOCAL_FULL))
        with TestClient(create_app(facade=facade, mcp_enabled=False)) as client:
            rest = client.get("/v1/characters/graph", params={"limit": 200})
            if rest.status_code != 200 or rest.json()["coverage"]["classification_reviewed_count"] != 484:
                raise AssertionError("reviewed classifications unavailable from REST")
            graph = client.get(f"/v1/entries/{relation_rows[0]['source_entity_id']}/relations")
            if graph.status_code != 200 or relation_rows[0]["relationship_id"] not in {
                edge["relationship_id"] for edge in graph.json()["edges"]
            }:
                raise AssertionError("reviewed local relationship unavailable from REST")
        connection = repository._connection
        if connection.execute("PRAGMA integrity_check").fetchone()[0] != "ok":
            raise AssertionError("detail SQLite integrity check failed")
        if connection.execute("PRAGMA foreign_key_check").fetchall():
            raise AssertionError("detail SQLite foreign keys failed")
        build_id = repository.build_id

    with DetailReadOnlyRepository.open_manifest(args.manifest, public_only=True) as repository:
        service = RelationGraphService(repository)
        public_ids = _all_nodes(service)
        page = service.get_character_directory({"limit": 200})
        if set(public_ids) != set(nodes) or page.coverage.reviewed_relation_count != 22:
            raise AssertionError("public candidate set or relation boundary differs")
        if repository.get_relation(relation_rows[0]["relationship_id"]) is not None:
            raise AssertionError("local-only relationship can be read in public profile")
        for row in relation_rows:
            graph = service.get_graph(row["source_entity_id"])
            if row["relationship_id"] in {edge.relationship_id for edge in graph.edges}:
                raise AssertionError("local-only relationship leaked into public graph")
        public_json = page.model_dump_json()
        if page.coverage.relation_reviewed_count != 0 or any(node.relation_review_note for node in page.nodes):
            raise AssertionError("local review conclusions leaked into public directory")
        if "data/sources/" in public_json or "local-game-text:" in public_json:
            raise AssertionError("local source locator leaked into public directory")
        facade = KnowledgeFacade(SearchService(repository, profile=Profile.PUBLIC_DEMO))
        with TestClient(create_app(facade=facade, mcp_enabled=False)) as client:
            rest = client.get("/v1/characters/graph", params={"limit": 200})
            if rest.status_code != 200 or rest.json()["coverage"]["reviewed_relation_count"] != 22:
                raise AssertionError("public REST relationship boundary differs")
            graph = client.get(f"/v1/entries/{relation_rows[0]['source_entity_id']}/relations")
            if graph.status_code != 200 or relation_rows[0]["relationship_id"] in {
                edge["relationship_id"] for edge in graph.json()["edges"]
            }:
                raise AssertionError("local-only relationship leaked through public REST")

    with DetailReadOnlyRepository.open_manifest(args.legacy_manifest) as repository:
        legacy_page = RelationGraphService(repository).get_character_directory()
        if (
            legacy_page.coverage.classification_reviewed_count != 0
            or legacy_page.coverage.reviewed_relation_count != 22
            or repository.character_directory_reviews()
        ):
            raise AssertionError("legacy detail build lost compatibility")

    report = {
        "status": "passed",
        "build_id": build_id,
        "candidate_count": 484,
        "classification_reviewed_count": 484,
        "relation_reviewed_count": 484,
        "local_relation_count": 76,
        "new_local_relation_count": 54,
        "public_relation_count": 22,
        "legacy_relation_count": 22,
        "per_candidate_relation_coverage_complete": False,
    }
    args.report.parent.mkdir(parents=True, exist_ok=True)
    args.report.write_text(json.dumps(report, ensure_ascii=False, sort_keys=True) + "\n", encoding="utf-8")
    print(json.dumps(report, ensure_ascii=True, sort_keys=True))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
