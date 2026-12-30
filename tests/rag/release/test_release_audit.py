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
RELEASE = ROOT / "tests/fixtures/synthetic_release/release-manifest.json"
EXTERNAL = {"base_url": "https://wiki.example", "client": ("192.0.2.1", 3210)}
DIRECT = {"base_url": "http://127.0.0.1", "client": ("127.0.0.1", 3210)}
WEAPON = "/v1/entities/demo%3Aweapon%3Aember-blade"


@pytest.fixture
def client():
    with ReadOnlyRepository.open_manifest(RELEASE, public_only=True) as repository:
        service = SearchService(repository)
        runtime = AnswerRuntime(AnswerService(FakeProvider(provider_id="synthetic-fake"), search_service=service, remote=True))
        with TestClient(create_app(service, answer_runtime=runtime, mcp_enabled=False), **EXTERNAL) as client:
            yield client


def test_public_release_audit_passes() -> None:
    report = audit_release(ROOT)

    assert report.ok
    assert report.status == "passed"
    assert report.database_counts["entities"] == 5
    assert report.database_counts["chunks"] == 5
    assert report.violations == ()


def test_legacy_notice_requires_the_live_public_catalogue_and_all_permissions(monkeypatch):
    from elden_rag.retrieval.base import current_record

    with ReadOnlyRepository.open_manifest(RELEASE, public_only=True) as reader:
        evidence_id = "demo:acquisition:ember-blade"
        row = reader.get_evidence_many([evidence_id])[evidence_id]
        source, = row["source_refs"]
        assert current_record(reader, row)
        for changes in (
            {"revoked": True}, {"withdrawn": True}, {"display_allowed": False},
            {"reviewed": False}, {"publicly_releasable": 0}, {"usage_restrictions": "local"},
            {"usage_restrictions": source["usage_restrictions"] + "?"}, {"revision": "stale"},
            {"dataset": "different"}, {"source_id": "different"}, {"license": "unknown"},
        ):
            assert not current_record(reader, {**row, "source_refs": [{**source, **changes}]})
        assert not current_record(reader, {**row, "publicly_releasable": 0})
        monkeypatch.setattr(reader, "verified_database_identity", None)
        assert not current_record(reader, row)


@pytest.mark.parametrize("at_mount", [False, True])
def test_public_title_listing_cannot_survive_manifest_drift(tmp_path, at_mount):
    root = tmp_path / "release"
    shutil.copytree(RELEASE.parent, root)
    path = root / RELEASE.name
    if at_mount:
        path.write_text(json.dumps({**json.loads(path.read_bytes()), "build_id": "outer"}), encoding="utf-8")
    with ReadOnlyRepository.open_manifest(path, public_only=True) as reader:
        with TestClient(create_app(SearchService(reader), mcp_enabled=False), **EXTERNAL) as client:
            if at_mount:
                _assert_player_only(client)
            for changes in ({"build_id": "later"}, {"withdrawn": True}, {"options": {"revoked": True}}):
                original = reader._current_manifest
                try:
                    reader._current_manifest = {**original, **changes}
                    response = client.post("/v1/search", json={"query": "焰星短刃"})
                    assert response.status_code == 503 and "no-store" in response.headers["cache-control"]
                finally:
                    reader._current_manifest = original


def test_public_acquisition_must_still_match_live_sources(monkeypatch):
    from elden_rag.answering.acquisition_gate import acquisition_page
    from elden_rag.retrieval import SearchRequest

    with ReadOnlyRepository.open_manifest(RELEASE, public_only=True) as reader:
        with SearchService(reader) as service:
            page = service.search(SearchRequest(query="焰星短刃在哪里获得"))
            assert acquisition_page(page, reader).require_route
            read = reader.get_evidence_many

            def changed(ids):
                rows = read(ids)
                value = rows["demo:acquisition:ember-blade"]
                value["source_refs"] = [{**value["source_refs"][0], "record_ids": ["different"]}]
                return rows

            with monkeypatch.context() as edits:
                edits.setattr(reader, "get_evidence_many", changed)
                assert acquisition_page(page, reader).page is None
            monkeypatch.setattr(reader, "verified_database_identity", None)
            assert acquisition_page(page, reader).page is None


def test_public_reader_opens_the_literal_verified_path(tmp_path):
    selected = tmp_path / "资料%20#1"
    sibling = tmp_path / "资料 #1"
    for path in (selected, sibling):
        shutil.copytree(RELEASE.parent, path)
    database = json.loads(RELEASE.read_bytes())["database_path"]
    other = sqlite3.connect(sibling / database)
    try:
        with other:
            other.execute("UPDATE acquisitions SET region = 'UnverifiedSibling'")
    finally:
        other.close()
    with ReadOnlyRepository.open_manifest(selected / RELEASE.name, public_only=True) as reader:
        actual = reader._connection.execute("PRAGMA database_list").fetchone()[2]
        assert reader.verified_public_release and (selected / database).samefile(actual)
        with SearchService(reader, defer_retrieval=True) as service:
            detail = service.get_entity("demo:weapon:ember-blade")
            assert detail.acquisitions and "UnverifiedSibling" not in str(detail.acquisitions)


def test_public_named_questions_keep_only_their_titled_summary(client):
    for query, expected in [
        ("焰星短刃在哪里获得", {"demo:weapon:ember-blade"}),
        ("焰星短刃 雾谷观测台", {"demo:weapon:ember-blade", "demo:location:mist-observatory"}),
    ]:
        response = client.post("/v1/search", json={"query": query})
        assert response.status_code == 200
        assert not {"request", "query_plan", "channel_latency_ms"} & response.json().keys()
        results = [hit for group in response.json()["groups"] for hit in group["results"]]
        assert {hit["entity_id"] for hit in results} == expected
        for hit in results:
            assert "preview" not in hit
            assert all(ev["publicly_releasable"] is True and ev["entity_id"] == hit["entity_id"]
                       and not ev["source_refs"] for ev in hit["evidence"])
            public = [ev["evidence_id"] for ev in hit["evidence"] if ev.get("chunk_id")]
            assert public == ["demo:evidence:" + hit["entity_id"].split(":")[-1]]
            if "获得" in query:
                assert any(ev["evidence_id"] == "demo:acquisition:ember-blade" for ev in hit["evidence"])
        player = client.post("/v1/search?view=player", json={"query": query})
        assert player.status_code == 200
        assert {hit["entity_id"] for group in player.json()["groups"] for hit in group["results"]} == expected
        assert all("evidence" not in hit for group in player.json()["groups"] for hit in group["results"])


def _assert_player_only(client):
    assert client.get(WEAPON).status_code == 404
    for path in ("/v1/search", "/v1/search?view=full"):
        response = client.post(path, json={"query": "焰星短刃"})
        assert response.status_code == 200
        first = response.json()["groups"][0]["results"][0]
        assert first["entity_id"] == "demo:weapon:ember-blade"
        assert not {"preview", "evidence"} & first.keys()


@pytest.mark.parametrize("change", [
    "reader", "external", "internal", "profile", "release_id", "build_id", "digest", "catalog_digest",
])
def test_public_evidence_requires_bound_release_metadata(tmp_path, change):
    root = tmp_path / "release"
    shutil.copytree(RELEASE.parent, root)
    manifest = json.loads(RELEASE.read_text(encoding="utf-8"))
    if change == "internal":
        # The outer manifest still declares a release with valid hashes, but
        # the database itself was built without public approval.
        database = root / manifest["database_path"]
        connection = sqlite3.connect(database)
        try:
            payload = json.loads(connection.execute("SELECT manifest_json FROM build_manifest").fetchone()[0])
            payload["public_only"] = False
            encoded = json.dumps(payload, ensure_ascii=False, separators=(",", ":"), sort_keys=True)
            digest = hashlib.sha256(encoded.encode()).hexdigest()
            connection.execute("UPDATE build_manifest SET manifest_json=?, manifest_sha256=?", (encoded, digest))
            connection.commit()
        finally:
            connection.close()
        manifest["manifest_sha256"] = digest
        manifest["database_sha256"] = hashlib.sha256(database.read_bytes()).hexdigest()
    elif change == "external":
        manifest["public_only"] = False
    elif change == "digest":
        del manifest["database_sha256"]
    elif change == "catalog_digest":
        manifest["source_catalog_sha256"] = "0" * 64
    elif change != "reader":
        manifest[change] = "different"
    path = root / RELEASE.name
    path.write_text(json.dumps(manifest), encoding="utf-8")
    with ReadOnlyRepository.open_manifest(path, public_only=change != "reader") as repo:
        assert not repo.verified_public_release
        service = SearchService(repo)
        if repo.public_only:
            for read in (service.get_entity, service.get_entity_projection):
                doc = read("demo:weapon:ember-blade")
                assert doc.status == "found"
                assert not doc.stats and not doc.facts and not doc.acquisitions
        with TestClient(create_app(service, mcp_enabled=False), **EXTERNAL) as external:
            _assert_player_only(external)


def test_verified_public_structured_rows_require_a_live_file_binding(client, monkeypatch):
    from elden_rag.storage import overlay

    service = client.app.state.search_service
    key = "demo:weapon:ember-blade"
    original = service.get_entity(key)
    assert original.stats or original.acquisitions
    assert service.get_entity_projection(key, include_relations=False).stats == original.stats

    def missing(_path):
        raise FileNotFoundError("release withdrawn")

    monkeypatch.setattr(overlay, "file_identity", missing)
    assert not service.repository.verified_public_release
    restricted = service.get_entity(key)
    assert not restricted.stats and not restricted.facts and not restricted.acquisitions


@pytest.mark.parametrize("component", ["facade", "catalog", "quest", "exact", "file"])
def test_public_release_rejects_mixed_readers_even_with_identical_build_ids(client, monkeypatch, component):
    state = client.app.state
    service = state.search_service
    assert service.repository.verified_public_release
    with ReadOnlyRepository.open_manifest(RELEASE) as private:
        assert private.build_id == service.build_id
        if component == "facade":
            monkeypatch.setattr(state.knowledge_facade, "search_service", SearchService(private))
        elif component == "catalog":
            monkeypatch.setattr(state.catalog_service, "repository", private)
        elif component == "quest":
            monkeypatch.setattr(service, "quest_projection_repository", private)
        elif component == "exact":
            monkeypatch.setattr(service.retrievers["exact"], "repository", private)
        else:
            monkeypatch.setattr(service.repository, "verified_database_identity", None)
        _assert_player_only(client)


def test_public_release_rejects_foreign_response_build(client, monkeypatch):
    facade = client.app.state.knowledge_facade
    search = facade.search
    monkeypatch.setattr(facade, "search", lambda query: search(query).model_copy(update={"build_id": "different"}))
    response = client.post("/v1/search", json={"query": "焰星短刃"})
    assert response.status_code == 503
    assert "demo:evidence" not in response.text


def test_release_does_not_restore_an_unlisted_entity(client, monkeypatch):
    catalog = client.app.state.catalog_service
    assert client.get(WEAPON).status_code == 200
    monkeypatch.delitem(catalog.member_ids, "demo:weapon:ember-blade")
    assert client.get(WEAPON).status_code == 404
    result = client.post("/v1/search", json={"query": "焰星短刃"})
    assert result.status_code == 200
    assert "demo:weapon:ember-blade" not in result.text
    assert "demo:evidence:ember-blade" not in result.text


def test_release_search_rechecks_secondary_evidence_and_drops_private_fields(client, monkeypatch):
    facade = client.app.state.knowledge_facade
    search = facade.search

    def with_extra_evidence(query):
        response = search(query)
        hit = response.groups[0].results[0]
        summary = next(row for row in hit.evidence if row.chunk_id)
        acquisition = next(row for row in hit.evidence if row.evidence_type == "acquisition")
        hit.evidence = [
            summary,
            summary.model_copy(update={"publicly_releasable": False, "text": "PRIVATE-HIDDEN"}),
            summary.model_copy(update={"entity_id": "another", "text": "PRIVATE-OWNER"}),
            summary.model_copy(update={"source_refs": [], "text": "PRIVATE-NO-SOURCE"}),
            summary.model_copy(update={"text": "PRIVATE-LONG" * 40}),
            acquisition.model_copy(update={"structured_fact": {"revoked": True, "region": "PRIVATE-REVOKED"}}),
            acquisition.model_copy(update={"structured_fact": {
                "location": "雾谷观测台", "payload": {"path": "PRIVATE-NESTED"}, "path": "PRIVATE-PATH",
            }}),
        ]
        response.weak_results = [hit]
        return response

    monkeypatch.setattr(facade, "search", with_extra_evidence)
    result = client.post("/v1/search", json={"query": "焰星短刃在哪里获得"})
    assert result.status_code == 200 and "PRIVATE-" not in result.text
    data = result.json()
    for row in (data["groups"][0]["results"][0], data["weak_results"][0]):
        summary, acquisition = row["evidence"]
        assert "焰星短刃" in summary["text"]
        assert acquisition["structured_fact"] == {"location": "雾谷观测台"}


def test_loopback_cannot_expand_an_explicit_public_reader(client, monkeypatch):
    monkeypatch.delenv("ELDEN_RAG_PUBLIC_BASE_URL", raising=False)
    local = TestClient(client.app, **DIRECT)
    try:
        query = {"query": "焰星短刃在哪里获得"}
        for reader in (local, client):
            response = reader.post("/v1/search?view=full", json=query)
            assert response.status_code == 200 and "request" not in response.json()
            assert response.json()["groups"][0]["results"][0]["evidence"]
            assert reader.get(WEAPON).json()["entity"]["description"] is None
        monkeypatch.setattr(client.app.state.search_service.repository, "verified_database_identity", None)
        _assert_player_only(local)
    finally:
        local.close()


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
    detail = client.get(WEAPON)
    assert answer.status_code == 200
    answer_payload = answer.json()
    assert answer_payload["status"] == "ok"
    assert answer_payload["model"]["provider_id"] == "synthetic-fake"
    assert answer_payload["claims"]
    assert answer_payload["evidence"]
    assert answer_payload["evidence"][0]["structured_fact"]["location"] == "雾谷观测台"
    assert "D:/" not in answer.text
    assert "ELDEN_RAG_DATA_ROOT" not in answer.text
    assert detail.status_code == 200
    detail_payload = detail.json()
    assert detail_payload["entity"]["description"] is None
    assert not detail_payload["entity"]["source_refs"]
    assert detail_payload["facts"]
    assert detail_payload["acquisitions"]
    assert "local_param_row_id" not in detail.text
    assert '"path"' not in detail.text

    health = client.get("/v1/health")
    diagnostics = client.get("/v1/diagnostics")
    assert health.status_code == diagnostics.status_code == 200
    assert health.json()["profile"] == "local-full"
    assert diagnostics.json()["answering"]["status"] == "ready"


def test_local_runtime_uses_full_index_and_serves_entity_details(monkeypatch) -> None:
    monkeypatch.delenv("ELDEN_RAG_PUBLIC_BASE_URL", raising=False)
    with (SearchService.open(output_root=ROOT / "artifacts/rag") as service,
          TestClient(create_app(service, mcp_enabled=False), **DIRECT) as client):
        health = client.get("/v1/health")
        broad_search = client.post("/v1/search", json={"query": "剑"})
        exact_search = client.post("/v1/search", json={"query": "名刀月隐"})
        detail = client.get("/v1/entities/er:weapon:9060000")
        edge = {"Via": "edge"}
        assert client.get("/v1/entities/er:weapon:9060000", headers=edge).status_code == 404
        remote = client.post("/v1/search?view=full", json={"query": "名刀月隐"}, headers=edge)
        assert remote.status_code == 200
        assert "evidence" not in remote.json()["groups"][0]["results"][0]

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
