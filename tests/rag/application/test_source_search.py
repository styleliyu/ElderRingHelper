import json
from pathlib import Path

import numpy as np
import pytest

from elden_rag.application.source_search import SourceSearchService
from elden_rag.retrieval.fuzzy import FuzzySearchConfig
from elden_rag.retrieval.tokenization import get_candidate


ROOT = Path(__file__).resolve().parents[3]


def row(key, title, body, *, table="WeaponCaption", record_id="100", language="zh-CN", folder="zhocn", dataset="convergence"):
    return {"chunk_id": key, "title": title, "text": body, "language": language,
            "sources": [{"dataset": dataset, "file": f"msg/{folder}/item/{table}.fmg.xml",
                         "table": f"{table}.fmg.xml", "record_ids": [record_id]}]}


class Repository:
    build_id = "source-test"

    def __init__(self, rows):
        self.rows = {item["chunk_id"]: item for item in rows}
        self.closed = 0

    def iter_chunks(self):
        return iter(self.rows.values())

    def get_chunk(self, key):
        return self.rows.get(key)

    def close(self):
        self.closed += 1


class Store:
    build_id = "source-test"

    def __init__(self, rows):
        self.chunk_ids = sorted(item["chunk_id"] for item in rows)
        self.vectors = np.tile(np.array([[1.0, 0]], dtype=np.float32), (len(rows), 1))
        self.closed = 0

    def close(self):
        self.closed += 1


class Adapter:
    def __init__(self):
        self.calls = 0

    def encode(self, *args, **kwargs):
        self.calls += 1
        return np.array([[1.0, 0]], dtype=np.float32)


def service(rows):
    return SourceSearchService(Repository(rows), Store(rows), Adapter(), dataset_id="convergence",
        lexical=get_candidate("cjk-bigram-v1"), fuzzy=FuzzySearchConfig.from_toml(ROOT / "config/rag/fuzzy.toml"))


def examples():
    return [row("a-name", "晨星长剑", "晨星长剑", table="WeaponName"),
            row("b-caption", "晨星长剑", "古老咒文覆盖剑身，黑夜里会发出蓝色光芒。"),
            row("c-other-id", "沉默长剑", "火焰覆盖剑身。", record_id="200"),
            row("d-other-layer", "晨星长剑", "此为不同文本层的说明。", table="WeaponCaption_dlc01"),
            row("e-other-language", "Morning Sword", "A different language.", language="en-US", folder="engus"),
            row("f-other-family", "晨星长剑", "此为道具说明而非武器说明。", table="GoodsCaption")]


def test_named_lookup_supplements_description_without_crossing_source_boundaries():
    with service(examples()) as search:
        response = search.search("晨星长剑")
        assert response["status"] == "matched"
        assert response["results"][0]["chunk_id"] == "b-caption"
        assert response["results"][0]["evidence_kind"] == "description"
        assert {item["chunk_id"] for item in response["results"]} == {"a-name", "b-caption"}
        assert search.adapter.calls == 0


def test_name_only_sources_are_explicit_and_all_repeated_records_are_retained():
    rows = [row("name-1", "晨星长剑", "晨星长剑", table="WeaponName"),
            row("name-2", "晨星长剑", "晨星长剑", table="WeaponName")]
    with service(rows) as search:
        response = search.search("晨星长剑")
        assert len(response["results"]) == 2
        assert all(item["evidence_kind"] == "name_only" for item in response["results"])
        assert all(item["layer_resolution"] == "deferred" for item in response["results"])


def test_unknown_names_are_rejected_but_real_partial_names_and_typos_remain_supported():
    with service(examples()) as search:
        assert search.search("量子咖啡巨炮")["results"] == []
        assert search.search("量子咖啡巨炮")["status"] == "no_match"
        assert search.search("晨星")["match_kind"] == "partial"
        typo = search.search("晨星长劍")
        assert typo["match_kind"] == "fuzzy"
        assert typo["results"][0]["title"] == "晨星长剑"


def test_fuzzy_lookup_does_not_silently_change_a_requested_upgrade_number():
    rows = [row("level", "晨星长剑＋２", "晨星长剑＋２", table="WeaponName")]
    with service(rows) as search:
        assert search.search("晨星长剑+2")["match_kind"] == "exact"
        assert search.search("晨星长剑+9")["status"] == "no_match"


def test_description_query_and_literal_excerpt_return_body_evidence_not_only_names():
    with service(examples()) as search:
        for query in ("黑夜里会发出蓝色光芒的长剑", "古老咒文覆盖剑身"):
            response = search.search(query)
            assert response["results"][0]["chunk_id"] == "b-caption"
            assert all(item["evidence_kind"] == "description" for item in response["results"])
        assert search.adapter.calls == 1  # Literal source evidence needs no semantic fallback.


def test_one_session_keeps_resources_and_close_is_idempotent():
    search = service(examples())
    adapter = search.adapter
    search.search("黑夜里会发出蓝色光芒的长剑")
    search.search("哪把剑上覆盖古老咒文")
    assert search.adapter is adapter and adapter.calls == 2
    search.close()
    search.close()
    assert search.repository.closed == search.store.closed == 1
    with pytest.raises(RuntimeError, match="closed"):
        search.search("晨星长剑")


def test_embedding_failure_is_not_reported_as_no_matching_evidence():
    with service(examples()) as search:
        def fail(*args, **kwargs):
            raise RuntimeError("encoder unavailable")
        search.adapter.encode = fail
        with pytest.raises(RuntimeError, match="encoder unavailable"):
            search.search("哪把剑会发出光芒")


def test_literal_zero_values_survive_and_body_conditions_outrank_generic_name_overlap():
    rows = [row("name", "蓝光古剑", "蓝光古剑", table="WeaponName"),
            row("body", "蓝光古剑", "古老咒文在寒霜里发出蓝色光芒，出血累积0。"),
            row("generic", "寒霜剑", "此剑只适合普通挥砍。", record_id="200")]
    with service(rows) as search:
        assert "累积0" in search.search("出血累积0")["results"][0]["text"]
        assert search.adapter.calls == 0
        assert search.search("寒霜里会发出蓝色光芒的古老咒文长剑")["results"][0]["chunk_id"] == "body"


def test_missing_evidence_and_close_failures_remain_observable_and_release_repository():
    search = service(examples())
    search.repository.rows.pop("b-caption")
    with pytest.raises(ValueError, match="disappeared"):
        search.search("晨星长剑")
    def fail_close():
        raise RuntimeError("store close failed")
    search.store.close = fail_close
    with pytest.raises(RuntimeError, match="store close failed"):
        search.close()
    assert search.repository.closed == 1
    assert not search._records


@pytest.mark.parametrize("query,limit", [("", 8), (None, 8), ("晨星长剑", 0), ("晨星长剑", True), ("晨星长剑", "8")])
def test_invalid_inputs_are_rejected(query, limit):
    with service(examples()) as search, pytest.raises(ValueError):
        search.search(query, limit=limit)


def test_source_projection_refuses_cross_dataset_content_and_mismatched_builds():
    with pytest.raises(ValueError, match="dataset"):
        service([row("foreign", "外来长剑", "不能混入的原文", dataset="original")])
    rows = examples()
    store = Store(rows)
    store.build_id = "different"
    with pytest.raises(ValueError, match="build differ"):
        SourceSearchService(Repository(rows), store, Adapter(), dataset_id="convergence",
            lexical=get_candidate("cjk-bigram-v1"), fuzzy=FuzzySearchConfig.from_toml(ROOT / "config/rag/fuzzy.toml"))


@pytest.mark.parametrize("relative", [False, True])
def test_open_loads_one_encoder_for_multiple_queries_and_cleans_up_invalid_binding(tmp_path, monkeypatch, relative):
    from elden_rag.retrieval import embedding
    from elden_rag.storage import ReadOnlyRepository
    from elden_rag.storage.vector_store import NumpyVectorStore
    root = tmp_path / "dataset"
    root.mkdir()
    path = root / "rag/source-test/hybrid/vector-manifest.json"
    settings = {
        "candidate": {"candidate_id": "test", "model_id": "test", "revision": "a" * 40, "embedding_dimension": 2, "max_sequence_length": 512},
        "protocol": {"protocol_version": "test", "device": "cpu", "dtype": "float32", "max_input_tokens": 512,
                     "primary_batch_size": 32, "fallback_batch_sizes": [16, 8, 4], "query_instruction_modes": ["plain"], "official_zh_retrieval_instruction": ""},
        "runtime_manifest_path": str(root / "unused-test-runtime.json")}
    metadata = {"dataset_id": "convergence", "rag_build_id": "source-test", "vector_manifest": str(path)}
    if relative:
        metadata["vector_manifest"] = path.relative_to(root).as_posix()
        settings["runtime_manifest_path"] = "../runtime/runtime-manifest.json"
    monkeypatch.chdir(tmp_path)
    (root / "dataset.json").write_text(json.dumps(metadata), encoding="utf-8")
    (root / "embedding-config.json").write_text(json.dumps(settings), encoding="utf-8")
    repository, store = Repository(examples()), Store(examples())
    repository.database_path = path.parent.parent / "knowledge.sqlite3"
    repository.manifest = {"database_sha256": "bound"}
    store.manifest = {**settings, "database_sha256": "bound"}
    created = []
    def make_adapter(*args, **kwargs):
        assert kwargs["runtime_manifest_path"] == (root / settings["runtime_manifest_path"]).resolve()
        created.append(Adapter())
        return created[-1]
    monkeypatch.setattr(ReadOnlyRepository, "open_current", lambda *args, **kwargs: repository)
    monkeypatch.setattr(NumpyVectorStore, "open", lambda *args, **kwargs: store)
    monkeypatch.setattr(embedding, "OnnxEmbeddingAdapter", make_adapter)
    with SourceSearchService.open(root, cache_root=tmp_path / "cache") as search:
        search.search("晨星长剑")
        search.search("晨星")
        assert not created
        search.search("哪把剑会发出蓝色光芒")
        search.search("哪把剑有古老咒文")
        assert len(created) == 1 and created[0].calls == 2
    metadata["rag_build_id"] = "wrong"
    (root / "dataset.json").write_text(json.dumps(metadata), encoding="utf-8")
    with pytest.raises(ValueError, match="metadata"):
        SourceSearchService.open(root, cache_root=tmp_path / "cache")
    assert repository.closed == store.closed == 2


def test_projection_cache_reuses_only_its_exact_dataset_and_database_binding(tmp_path):
    lexical = get_candidate("cjk-bigram-v1")
    fuzzy = FuzzySearchConfig.from_toml(ROOT / "config/rag/fuzzy.toml")
    def make(rows, binding, forbid_read=False):
        repository = Repository(rows)
        repository.manifest = {"database_sha256": binding}
        if forbid_read:
            def fail():
                raise AssertionError("unchanged cached projection must not rebuild")
            repository.iter_chunks = fail
        return SourceSearchService(repository, Store(rows), Adapter(), dataset_id="convergence",
            lexical=lexical, fuzzy=fuzzy, cache_root=tmp_path)
    with make(examples(), "original-binding") as search:
        assert search.projection_cache_status == "built"
    with make(examples(), "original-binding", forbid_read=True) as search:
        assert search.projection_cache_status == "hit"
        assert search.search("晨星长剑")["results"][0]["chunk_id"] == "b-caption"
    changed = examples()
    changed[1]["text"] = "此为新构建的真实说明。"
    with make(changed, "different-binding") as search:
        assert search.projection_cache_status == "bypassed_existing"
        assert search.search("晨星长剑")["results"][0]["text"] == "此为新构建的真实说明。"
    stored = json.loads(next(tmp_path.glob("*/records.json")).read_text(encoding="utf-8"))
    assert stored["binding"]["database_sha256"] == "original-binding"
