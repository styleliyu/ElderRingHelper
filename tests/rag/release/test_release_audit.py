from __future__ import annotations

import hashlib
import json
from pathlib import Path
import shutil
import sqlite3

from fastapi.testclient import TestClient

from elden_rag.evaluation.release_audit import audit_release
from elden_rag.application import SearchService, AnswerRuntime
from elden_rag.answering import AnswerService, FakeProvider
from elden_rag.interfaces.api import create_app
from elden_rag.storage import ReadOnlyRepository
import pytest


ROOT = Path(__file__).resolve().parents[3]
@pytest.fixture
def client():
    with ReadOnlyRepository.open_manifest(
        ROOT / "tests/fixtures/synthetic_release/release-manifest.json", public_only=True
    ) as repository:
        service = SearchService(repository)
        runtime = AnswerRuntime(AnswerService(FakeProvider(provider_id="synthetic-fake"), search_service=service, remote=True))
        with TestClient(create_app(service, answer_runtime=runtime, mcp_enabled=False)) as client:
            yield client


def test_public_release_audit_passes() -> None:
    report = audit_release(ROOT)

    assert report.ok
    assert report.status == "passed"
    assert report.database_counts["entities"] == 5
    assert report.database_counts["chunks"] == 5
    assert report.violations == ()


def test_public_named_questions_keep_only_their_titled_summary(client):
    for query, expected in [
        ("焰星短刃在哪里获得", {"demo:weapon:ember-blade"}),
        ("焰星短刃 雾谷观测台", {"demo:weapon:ember-blade", "demo:location:mist-observatory"}),
    ]:
        response = client.post("/v1/search", json={"query": query})
        assert response.status_code == 200
        results = [hit for group in response.json()["groups"] for hit in group["results"]]
        assert {hit["entity_id"] for hit in results} == expected
        for hit in results:
            public = [ev["evidence_id"] for ev in hit["evidence"] if ev.get("chunk_id")]
            assert public == ["demo:evidence:" + hit["entity_id"].split(":")[-1]]
            if "获得" in query:
                assert any(ev["evidence_id"] == "demo:acquisition:ember-blade" for ev in hit["evidence"])


@pytest.mark.parametrize("patch", [
    {"entity_ids": ["someone-else"]}, {"entity_ids": "demo:weapon:ember-blade"},
    {"title": "另一个标题"}, {"text": "只写了一个地名。"}, {"publicly_releasable": 0},
])
def test_public_summary_fallback_requires_title_text_ownership_and_visibility(patch):
    from elden_rag.retrieval.exact import ExactRetriever

    with ReadOnlyRepository.open_manifest(
        ROOT / "tests/fixtures/synthetic_release/release-manifest.json", public_only=True
    ) as repo:
        reader = ExactRetriever(repo)
        eid = "demo:weapon:ember-blade"
        entity = repo.get_entity(eid)
        chunk, = repo.chunks_for_entity(eid, limit=2)
        assert reader._evidence_ids(eid, entity, chunks=(chunk,)) == ("demo:evidence:ember-blade",)
        assert not reader._evidence_ids(eid, entity, chunks=({**chunk, **patch},))


def test_synthetic_repository_serves_representative_journeys(client) -> None:
    journeys = (
        "月冠学者",
        "火焰",
        "雾谷观测台",
        "焰星短刃 雾谷观测台",
    )

    for query in journeys:
        response = client.post("/v1/search", json={"query": query})
        assert response.status_code == 200
        payload = response.json()
        assert payload["status"] == "ok"
        assert payload["total"] >= 1
        assert payload["build_id"].startswith("p1-")

    answer = client.post(
        "/v1/answer", json={"query": "焰星短刃在哪里获得"}
    )
    detail = client.get("/v1/entities/demo%3Aweapon%3Aember-blade")
    assert answer.status_code == 200
    answer_payload = answer.json()
    assert answer_payload["status"] == "ok"
    assert answer_payload["model"]["provider_id"] == "synthetic-fake"
    assert answer_payload["claims"]
    assert answer_payload["evidence"]
    assert answer_payload["evidence"][0]["structured_fact"]["location"] == "雾谷观测台"
    assert "D:/" not in answer.text
    assert "ELDEN_RAG_DATA_ROOT" not in answer.text
    detail_payload = detail.json()
    assert detail_payload["facts"]
    assert detail_payload["acquisitions"]
    assert "local_param_row_id" not in detail.text
    assert '"path"' not in detail.text

    health = client.get("/v1/health")
    diagnostics = client.get("/v1/diagnostics")
    assert health.status_code == diagnostics.status_code == 200
    assert health.json()["profile"] == "local-full"
    assert diagnostics.json()["answering"]["status"] == "ready"


def test_local_runtime_uses_full_index_and_serves_entity_details() -> None:
    with SearchService.open(output_root=ROOT / "artifacts/rag") as service, TestClient(create_app(service, mcp_enabled=False)) as client:
        health = client.get("/v1/health")
        broad_search = client.post("/v1/search", json={"query": "剑"})
        exact_search = client.post("/v1/search", json={"query": "名刀月隐"})
        detail = client.get("/v1/entities/er:weapon:9060000")

    assert health.status_code == 200
    assert health.json()["profile"] == "local-full"
    assert broad_search.status_code == 200
    assert broad_search.json()["total"] >= 1
    assert exact_search.json()["status"] == "ok"
    assert exact_search.json()["groups"][0]["results"][0]["entity_id"] == (
        "er:weapon:9060000"
    )
    assert detail.json()["entity"]["name_en"] == "Moonveil"
    assert detail.json()["stats"]


def test_release_audit_blocks_local_path_in_public_catalog(tmp_path: Path) -> None:
    demo_root = tmp_path / "tests/fixtures/synthetic_release"
    shutil.copytree(ROOT / "tests/fixtures/synthetic_release", demo_root)

    catalog_path = demo_root / "catalog.json"
    catalog = json.loads(catalog_path.read_text(encoding="utf-8"))
    catalog["source"]["path"] = "D:/private/full-data/catalog.json"
    catalog_path.write_text(
        json.dumps(catalog, ensure_ascii=False, indent=2), encoding="utf-8"
    )

    report = audit_release(tmp_path)

    assert not report.ok
    assert any(item["code"] == "sensitive_text" for item in report.violations)


def test_release_audit_blocks_schema_v2_local_rows_paths_and_record_ids(
    tmp_path: Path,
) -> None:
    demo_root = tmp_path / "tests/fixtures/synthetic_release"
    shutil.copytree(ROOT / "tests/fixtures/synthetic_release", demo_root)

    database_path = demo_root / "public-demo.sqlite3"
    connection = sqlite3.connect(database_path)
    try:
        connection.execute(
            "CREATE TABLE detail_records (visibility TEXT, source_refs_json TEXT)"
        )
        connection.execute(
            "INSERT INTO detail_records VALUES (?, ?)",
            ("local_only", '{"source_row_id":"EquipParamWeapon:9060000"}'),
        )
        connection.execute(
            "UPDATE acquisitions SET local_param_row_id = ?",
            ("EquipParamWeapon:9060000",),
        )
        connection.execute(
            "UPDATE sources SET path = ?",
            ("D:/private/eldenring-local-params/regulation.bin",),
        )
        connection.commit()
    finally:
        connection.close()

    manifest_path = demo_root / "release-manifest.json"
    manifest = json.loads(manifest_path.read_text(encoding="utf-8"))
    manifest["database_sha256"] = hashlib.sha256(database_path.read_bytes()).hexdigest()
    manifest_path.write_text(
        json.dumps(manifest, ensure_ascii=False, indent=2) + "\n",
        encoding="utf-8",
    )

    report = audit_release(tmp_path)
    codes = {item["code"] for item in report.violations}

    assert not report.ok
    assert {"restricted_detail_rows", "local_record_ids", "sensitive_database_text"} <= codes
