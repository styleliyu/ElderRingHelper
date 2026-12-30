"""Hermetic app-routing/session contracts; real data acceptance is separate."""
import json
import sqlite3
from pathlib import Path
from types import SimpleNamespace

from fastapi.testclient import TestClient
import pytest

from elden_rag.application import SearchService
from elden_rag.interfaces import api as api_module
from elden_rag.storage import ReadOnlyRepository


ROOT = Path(__file__).resolve().parents[1]
FIXTURE = ROOT / "tests/fixtures/synthetic_release/release-manifest.json"


def setup_registry(tmp_path, monkeypatch, *, foreign=False, wrong_build=False):
    repository = ReadOnlyRepository.open_manifest(FIXTURE)
    service = SearchService(repository, owns_repository=True)
    original_chunks = list(repository.iter_chunks())
    # Edit only an in-memory copy of the already validated synthetic fixture.
    connection = sqlite3.connect(":memory:", check_same_thread=False)
    repository._connection.backup(connection)
    repository._connection.close()
    connection.row_factory = sqlite3.Row
    repository._connection = connection
    for row in original_chunks:
        sources = [{**source, "dataset": "other" if foreign else "convergence"} for source in row["sources"]]
        connection.execute("UPDATE chunks SET sources_json = ? WHERE chunk_id = ?",
                           (json.dumps(sources), row["chunk_id"]))
    connection.commit()
    connection.execute("PRAGMA query_only = ON")
    opened = []
    def open_dataset(**options):
        opened.append(options)
        return service
    monkeypatch.setattr(SearchService, "open", open_dataset)
    actual_create = api_module.create_app
    def child_app(*args, **kwargs):
        # The registry propagates the parent's HTTP restriction into the factory.
        assert kwargs["mcp_http_enabled"] is False
        child = actual_create(*args, **kwargs, mcp_enabled=False,
                             answer_provider_probe=lambda *args: None)
        # This unit test substitutes only the already validated detail binding.
        # Full detail/RAG compatibility is exercised by the local real-data run.
        child.state.detail_diagnostics = {"status": "ready", "build_id": "test-detail"}
        child.state.detail_projection_service = SimpleNamespace(
            repository=SimpleNamespace(manifest={"rag_baseline": {"build_id": repository.build_id,
                "database_sha256": repository.manifest["database_sha256"]}}), close=lambda: None)
        return child
    monkeypatch.setattr(api_module, "create_app", child_app)
    (tmp_path / "data").mkdir()
    fields = {key: str(tmp_path / key) for key in ("rag_root", "detail_root", "feedback_root", "hybrid_config_path", "vector_manifest_path", "runtime_manifest_path")}
    entry = {**fields, "id": "convergence", "label": "法魂", "config_path": str(ROOT / "config/rag/local-full.toml"),
        "project_root": str(ROOT), "data_root": "data", "rag_build_id": "wrong" if wrong_build else repository.build_id,
        "detail_build_id": "test-detail", "require_hybrid": False}
    path = tmp_path / "datasets.json"
    path.write_text(json.dumps({"schema_version": 1, "datasets": [entry]}), encoding="utf-8")
    root_repository = ReadOnlyRepository.open_manifest(FIXTURE)
    app = actual_create(SearchService(root_repository), mcp_enabled=False, mcp_http_enabled=False,
        datasets_config_path=path, answer_provider_probe=lambda *args: None)
    return app, opened, service, root_repository


def test_registered_app_uses_scoped_paths_and_independent_answer_sessions(tmp_path, monkeypatch):
    app, opened, child_service, root_repository = setup_registry(tmp_path, monkeypatch)
    try:
        with TestClient(app, base_url="https://testserver") as client:
            choices = client.get("/v1/datasets").json()
            assert [row["id"] for row in choices["datasets"]] == ["eldenring", "convergence"]
            assert client.get("/datasets/convergence/v1/health").headers["x-elden-dataset"] == "convergence"
            assert client.get("/v1/health").headers["x-elden-dataset"] == "eldenring"
            assert client.get("/datasets/missing/v1/health").status_code == 404
            updated = client.put("/datasets/convergence/v1/settings/answering", json={
                "credential": "synthetic-test-key", "allow_local_text": True})
            assert updated.status_code == 200
            assert "/datasets/convergence/v1" in updated.headers["set-cookie"]
            assert client.get("/datasets/convergence/v1/settings/answering").json()["configured"] is True
            assert client.get("/v1/settings/answering").json()["configured"] is False
            assert opened[0]["data_root"] == tmp_path / "data"
            assert opened[0]["detail_output_root"] == tmp_path / "detail_root"
    finally:
        root_repository.close()


def test_visual_encoder_pool_belongs_to_the_root_app_only(tmp_path, monkeypatch):
    app, _, _, root_repository = setup_registry(tmp_path, monkeypatch)
    pool = app.state.visual_encoders
    releases = []
    monkeypatch.setattr(pool, "clear", lambda: releases.append("released"))
    try:
        with TestClient(app):
            assert app.state.dataset_apps["convergence"].state.visual_encoders is pool
            assert releases == []
        assert releases == ["released"]
    finally:
        root_repository.close()


@pytest.mark.parametrize("failure", ["foreign", "wrong_build"])
def test_registration_never_falls_back_to_another_corpus(tmp_path, monkeypatch, failure):
    with pytest.raises(ValueError, match="ownership|build"):
        setup_registry(tmp_path, monkeypatch, **{failure: True})


@pytest.mark.parametrize("source", [{"dataset": "other"}, {"dataset": None}, {}, None])
def test_ownership_rejects_foreign_or_missing_dataset_without_reading_chunks(tmp_path, monkeypatch, source):
    app, _, service, root_repository = setup_registry(tmp_path, monkeypatch)
    try:
        repository = service.repository
        monkeypatch.setattr(repository, "iter_chunks", lambda: pytest.fail("ownership must not load chunk bodies"))
        assert repository.has_foreign_chunk_sources("convergence") is False
        repository._connection.execute("PRAGMA query_only = OFF")
        repository._connection.execute("UPDATE chunks SET sources_json = ?", (json.dumps([source] if source is not None else []),))
        repository._connection.commit()
        repository._connection.execute("PRAGMA query_only = ON")
        assert repository.has_foreign_chunk_sources("convergence") is True
    finally:
        service.close()
        root_repository.close()


def test_shared_encoder_requires_matching_runtime_and_intact_dataset_model(tmp_path):
    import hashlib
    from elden_rag.interfaces.datasets import _shared_encoder
    from elden_rag.retrieval.embedding import EmbeddingModelUnavailable, OnnxEmbeddingAdapter

    (tmp_path / "model.onnx").write_bytes(b"model")
    (tmp_path / "tokenizer.json").write_bytes(b"tokenizer")
    adapter = object.__new__(OnnxEmbeddingAdapter)
    adapter.candidate = SimpleNamespace(model_id="test", revision="revision")
    adapter.protocol = SimpleNamespace(dtype="float32")
    adapter.runtime_binding = {
        "runtime_version": "p2_3-onnx-fp32-v1",
        "model_sha256": hashlib.sha256(b"model").hexdigest(),
        "tokenizer_sha256": hashlib.sha256(b"tokenizer").hexdigest(),
    }
    runtime = {**adapter.runtime_binding, "model_id": "test", "revision": "revision",
        "precision": "float32", "pooling": "cls", "normalization": "l2",
        "model_file": "model.onnx", "tokenizer_file": "tokenizer.json"}
    path = tmp_path / "runtime.json"
    path.write_text(json.dumps(runtime), encoding="utf-8")
    service = SimpleNamespace(vector_retriever=SimpleNamespace(adapter=adapter))
    assert _shared_encoder(service, path) is adapter
    path.write_text(json.dumps({**runtime, "revision": "other"}), encoding="utf-8")
    assert _shared_encoder(service, path) is None
    path.write_text(json.dumps(runtime), encoding="utf-8")
    (tmp_path / "model.onnx").write_bytes(b"changed")
    with pytest.raises(EmbeddingModelUnavailable, match="hash mismatch"):
        _shared_encoder(service, path)

@pytest.mark.parametrize("mutation,reason", [
    ("wrong_rag", "publication"), ("wrong_detail", "publication"),
    ("wrong_base", "baseline"), ("shared_feedback", "overlapping"),
    ("nested_feedback", "overlapping"), ("shared_index", "overlapping"),
])
def test_v2_registry_rejects_mismatch_before_open(tmp_path, monkeypatch, mutation, reason):
    from fastapi import FastAPI
    from elden_rag.interfaces.datasets import install_datasets

    app = FastAPI()
    def service(name, sha):
        return SimpleNamespace(repository=SimpleNamespace(
            manifest_path=tmp_path / name / "current-manifest.json",
            manifest={"database_sha256": sha}), vector_retriever=None)

    app.state.search_service = service("rag", "a" * 64)
    app.state.detail_projection_service = service("detail", "b" * 64)
    app.state.catalog_service = None
    app.state.feedback_directory = tmp_path / "feedback"
    base = dict(identity=dict(game="eldenring", dataset="eldenring", release="1"),
                scope="snapshot", languages=["zh"], label_en="Base", rag_sha256="a"*64, detail_sha256="b"*64)
    pub = dict(base, identity=dict(game="eldenring", dataset="third", release="3"),
               baseline=base["identity"], scope="overlay")
    child = dict(id="third", publication=pub, rag_root="third/rag", detail_root="third/detail",
                 data_root="data", feedback_root="third/feedback")
    if mutation == "wrong_rag":
        base["rag_sha256"] = "f"*64
    elif mutation == "wrong_detail":
        base["detail_sha256"] = "f"*64
    elif mutation == "wrong_base":
        pub["baseline"] = dict(base["identity"], release="2")
    elif mutation == "shared_feedback":
        child["feedback_root"] = "feedback"
    elif mutation == "nested_feedback":
        child["feedback_root"] = "detail/output"
    else:
        child["detail_root"] = "rag"
    path = tmp_path / "v2.json"
    path.write_text(json.dumps(dict(schema_version=2, base=base, datasets=[child])), encoding="utf8")
    monkeypatch.setattr(SearchService, "open", lambda **kwargs: pytest.fail("unexpected child open"))
    with pytest.raises(ValueError, match=reason):
        install_datasets(app, path)
    assert app.state.dataset_apps == {}


@pytest.mark.parametrize("failure", ["missing", "mismatch", "unverified", "duplicate", "overlap"])
def test_optional_mount_rejects_bad_assets_without_hiding_invalid_registry(tmp_path, failure):
    from fastapi import FastAPI
    from elden_rag.interfaces.datasets import install_datasets

    def service(name, digest):
        return SimpleNamespace(repository=SimpleNamespace(
            manifest_path=tmp_path / name / "current-manifest.json",
            manifest={"database_sha256": digest}), vector_retriever=None)

    app = FastAPI()
    app.state.search_service = service("rag", "1" * 64)
    app.state.detail_projection_service = service("detail", "2" * 64)
    app.state.catalog_service = None
    app.state.feedback_directory = tmp_path / "feedback"
    base = dict(identity=dict(game="eldenring", dataset="eldenring", release="v1"), scope="excerpt",
                languages=["en"], label_en="Base", rag_sha256="1"*64, detail_sha256="2"*64)
    target = dict(base, identity=dict(base["identity"], dataset="reforged"), baseline=base["identity"])
    child = dict(id="reforged", publication=target, data_root="missing", feedback_root="fourth/feedback",
                 rag_root="fourth/rag", detail_root="fourth/detail", config_path="absent",
                 project_root=".", label="Optional")
    if failure == "mismatch":
        target["baseline"] = dict(base["identity"], release="wrong")
    if failure == "overlap":
        child["rag_root"] = "rag"
    config = tmp_path / "registry.json"
    config.write_text(json.dumps(dict(schema_version=1 if failure == "unverified" else 2, base=base,
                                      datasets=[child] * (2 if failure == "duplicate" else 1))))
    if failure in ("duplicate", "overlap", "unverified"):
        with pytest.raises(ValueError, match="duplicate|overlapping|versioned"):
            install_datasets(app, config, optional=frozenset({"reforged"}))
        return
    install_datasets(app, config, optional=frozenset({"reforged"}))
    assert app.state.dataset_apps == {}
    assert set(app.state.dataset_publications) == {"eldenring"}
    assert list(app.state.dataset_mount_errors) == ["reforged"]
    with TestClient(app) as client:
        assert [r["id"] for r in client.get("/v1/datasets").json()["datasets"]] == ["eldenring"]
        assert client.get("/datasets/reforged/v1/health").status_code == 404


def test_large_catalog_scope_includes_tail_without_relaxing_public_batch_limits():
    with ReadOnlyRepository.open_manifest(FIXTURE) as repository:
        entities = list(repository.iter_entities())
        first = entities[0]
        last = next(e for e in entities if e["entity_type"] != first["entity_type"])
        scope = [first["entity_id"], *(f"er:weapon:unused-{i}" for i in range(10000)), last["entity_id"]]
        with pytest.raises(ValueError, match="batch ID count"):
            repository._normalise_id_batch(scope)
        assert repository.entity_types_for_ids(iter(scope)) == tuple(sorted([first["entity_type"], last["entity_type"]]))
