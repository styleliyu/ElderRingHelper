"""Synthetic startup and ownership contracts. No real database or model is opened."""
from __future__ import annotations

from concurrent.futures import ThreadPoolExecutor
import json
import os
from threading import Barrier
from types import SimpleNamespace
from unittest.mock import Mock

import pytest

from elden_rag.application import search_resources as resources


def _handle(**attrs):
    return SimpleNamespace(close=Mock(), **attrs)


@pytest.fixture
def boot(tmp_path, monkeypatch):
    monkeypatch.delenv("ELDEN_RAG_SCALING_MANIFEST", raising=False)
    monkeypatch.delenv("ELDEN_RAG_SCALING_SHA256", raising=False)
    monkeypatch.delenv("ELDEN_RAG_VECTOR_MANIFEST", raising=False)
    monkeypatch.delenv("ELDEN_RAG_ONNX_MANIFEST", raising=False)
    monkeypatch.delenv("UNIT_DATA", raising=False)
    candidate = resources.EmbeddingCandidate("fixture", "local", "a" * 40, 2, 128)
    protocol = resources.EmbeddingProtocol("v1", "cpu", "float32", 128, 8, (4,), ("plain", "task"), "test")
    manifest = {
        "candidate": candidate.as_dict(), "protocol": protocol.as_dict(),
        "backend": "numpy_mmap_sidecar", "selection": {"runtime_manifest_path": "selected.json"},
        "query_instruction_mode": "task", "vector_top_k": 7,
    }
    root = tmp_path / "rag"
    vector_path = root / "selected/hybrid/vector-manifest.json"
    vector_path.parent.mkdir(parents=True)
    vector_path.write_text(json.dumps(manifest), encoding="utf-8")
    current = root / "current-manifest.json"
    current.write_text(json.dumps({"database_path": "selected/knowledge.sqlite3"}), encoding="utf-8")
    config = SimpleNamespace(
        profile=resources.Profile.LOCAL_FULL, root_env="UNIT_DATA",
        detail=SimpleNamespace(enabled=True, output_root="detail"),
        search=SimpleNamespace(
            player_results_enabled=False, quest_enabled=True, quest_search_enabled=False, hybrid_enabled=True,
        ),
    )
    main = _handle(database_path=root / "selected/knowledge.sqlite3", build_id="fixture")
    detail = _handle()
    store = _handle(manifest=manifest, build_id=main.build_id)
    adapter = _handle(candidate=candidate, protocol=protocol)
    supplied = _handle(candidate=candidate, protocol=protocol)
    mount = _handle()
    args = dict(output_root=root, project_root=tmp_path, config_path="config.toml", mount_context=mount)
    state = SimpleNamespace(
        main=main, detail=detail, store=store, adapter=adapter, supplied=supplied, mount=mount,
        config=config, args=args, vector_path=vector_path, current=current, root=tmp_path,
    )
    for handle, module, name, result in (
        ("load", resources, "load_config", config),
        ("access", resources, "resolve_data_access", None),
        ("hybrid", resources.HybridConfig, "from_toml", SimpleNamespace(enabled=True)),
        ("primary", resources.ReadOnlyRepository, "open_current", main),
        ("projection", resources.DetailReadOnlyRepository, "open_current", detail),
        ("numpy", resources.NumpyVectorStore, "open", store),
        ("overlay", resources.OverlayNumpyVectorStore, "open", store),
        ("generic", resources, "open_vector_store", store),
        ("onnx", resources, "OnnxEmbeddingAdapter", adapter),
        ("transformers", resources, "SentenceTransformerEmbeddingAdapter", adapter),
    ):
        opener = Mock(return_value=result)
        setattr(state, handle, opener)
        monkeypatch.setattr(module, name, opener)
    yield state
    supplied.close.assert_not_called()
    mount.close.assert_not_called()


def _assert_closed(*handles):
    for resource in handles:
        resource.close.assert_called_once_with()


def _assert_live(*handles):
    for resource in handles:
        resource.close.assert_not_called()


def test_unconfigured_search_is_serial_and_transfers_only_primary(boot, monkeypatch):
    monkeypatch.setattr(resources, "ThreadPoolExecutor", Mock(side_effect=AssertionError("no parallel work")))
    monkeypatch.setenv("ELDEN_RAG_VECTOR_MANIFEST", str(boot.vector_path))
    with resources.open_search_resources(output_root="index", mount_context=boot.mount) as opened:
        assert opened.repository is boot.main and opened.profile is resources.Profile.LOCAL_FULL
        assert opened.player_results_enabled and not opened.quest_enabled
        assert opened.quest_search_enabled is None and opened.quest_projection_repository is None
        assert opened.hybrid_engine is opened.vector_retriever is None
    boot.primary.assert_called_once_with("index", mount_context=boot.mount)
    for opener in (boot.load, boot.access, boot.projection, boot.hybrid, boot.generic, boot.numpy):
        opener.assert_not_called()
    _assert_live(boot.main)


def test_automatic_open_overlaps_all_four_verified_sources(boot):
    ready = Barrier(4, timeout=10)
    for opener in (boot.primary, boot.projection, boot.onnx, boot.numpy):
        def synchronized(*args, value=opener.return_value, **kwargs):
            ready.wait()
            return value

        opener.side_effect = synchronized
    with resources.open_search_resources(**boot.args) as opened:
        assert opened.repository is boot.main and opened.quest_projection_repository is boot.detail
        assert opened.quest_enabled and not opened.quest_search_enabled and not opened.player_results_enabled
        assert opened.vector_retriever.repository is boot.main
        assert opened.vector_retriever.store is boot.store
        assert opened.vector_retriever.adapter is boot.adapter
        assert opened.vector_retriever.instruction_mode == "task"
        assert opened.vector_retriever.search_k == 7
    boot.primary.assert_called_once_with(boot.root / "rag", mount_context=boot.mount)
    boot.projection.assert_called_once_with(boot.root / "detail", mount_context=boot.mount)
    boot.numpy.assert_called_once_with(boot.vector_path)
    boot.hybrid.assert_called_once_with(boot.root / "config/rag/hybrid-serving.toml")
    assert boot.onnx.call_args.kwargs == {"runtime_manifest_path": "selected.json"}
    _assert_live(boot.main, boot.detail, boot.store, boot.adapter)


def test_explicit_switches_roots_and_disabled_hybrid_override_configuration(boot):
    with resources.open_search_resources(
        **boot.args, quest_enabled=False, quest_search_enabled=True, player_results_enabled=True,
        hybrid_enabled=False, data_root=boot.root / "local", detail_output_root=boot.root / "extra",
    ) as opened:
        assert not opened.quest_enabled and opened.quest_search_enabled and opened.player_results_enabled
        assert opened.hybrid_engine is None
    assert boot.access.call_args.kwargs["environ"]["UNIT_DATA"] == str(boot.root / "local")
    assert "UNIT_DATA" not in os.environ
    boot.projection.assert_called_once_with(boot.root / "extra", mount_context=boot.mount)
    boot.hybrid.assert_not_called()
    boot.onnx.assert_not_called()


def test_explicit_disabled_engine_retains_settings_and_skips_preloads(boot):
    boot.config.detail.enabled = False
    with resources.open_search_resources(
        **boot.args, hybrid_config_path="explicit.toml", vector_manifest_path=boot.vector_path,
        hybrid_enabled=False, detail_output_root=boot.root / "ignored",
    ) as opened:
        assert not opened.hybrid_engine.enabled
        assert opened.quest_projection_repository is opened.vector_retriever is None
    boot.hybrid.assert_called_once_with("explicit.toml")
    for opener in (boot.projection, boot.numpy, boot.onnx, boot.generic):
        opener.assert_not_called()


def test_serial_assembly_failure_closes_only_the_primary(boot):
    with pytest.raises(LookupError), resources.open_search_resources(output_root="index"):
        raise LookupError("assembly")
    _assert_closed(boot.main)
    _assert_live(boot.detail, boot.store, boot.adapter)


def test_data_access_is_checked_before_starting_any_reader(boot):
    boot.access.side_effect = ValueError("local data required")
    with pytest.raises(ValueError, match="local data required"), resources.open_search_resources(**boot.args):
        pytest.fail("unauthorized source access")
    boot.primary.assert_not_called()
    boot.projection.assert_not_called()
    boot.hybrid.assert_not_called()


@pytest.mark.parametrize("override", [None, "manual.json"])
def test_environment_and_explicit_manifest_order_and_overlay_context(boot, monkeypatch, override):
    boot.current.unlink()
    manifest = boot.store.manifest
    manifest["backend"] = "numpy_overlay_mmap_sidecar"
    alternate = boot.root / "external.json"
    alternate.write_text(json.dumps(manifest), encoding="utf-8")
    monkeypatch.setenv("ELDEN_RAG_VECTOR_MANIFEST", str(alternate))
    monkeypatch.setenv("ELDEN_RAG_ONNX_MANIFEST", "environment.json")
    with resources.open_search_resources(**boot.args, runtime_manifest_path=override) as opened:
        assert opened.vector_retriever.store is boot.store
    boot.overlay.assert_called_once_with(alternate, mount_context=boot.mount)
    assert boot.onnx.call_args.kwargs == {"runtime_manifest_path": override or "environment.json"}
    boot.numpy.assert_not_called()


def test_manual_vector_manifest_beats_environment_and_current_pointer(boot, monkeypatch):
    monkeypatch.setenv("ELDEN_RAG_VECTOR_MANIFEST", "unavailable.json")
    alternate = boot.root / "requested.json"
    alternate.write_text(json.dumps(boot.store.manifest), encoding="utf-8")
    with resources.open_search_resources(**boot.args, vector_manifest_path=alternate) as opened:
        assert opened.vector_retriever.store is boot.store
    boot.numpy.assert_called_once_with(alternate)


@pytest.mark.parametrize("detail", [True, False])
@pytest.mark.parametrize("pointer", [None, "invalid", "[]", '{"database_path":"../outside.sqlite3"}'])
def test_unusable_pointer_retries_from_verified_primary_in_both_modes(boot, detail, pointer):
    boot.config.detail.enabled = detail
    if pointer is None:
        boot.current.unlink()
    else:
        boot.current.write_text(pointer, encoding="utf-8")
    with resources.open_search_resources(**boot.args) as opened:
        assert opened.vector_retriever.store is boot.store
        assert (opened.quest_projection_repository is boot.detail) is detail
    boot.generic.assert_called_once_with(str(boot.vector_path), mount_context=boot.mount)
    boot.numpy.assert_not_called()


@pytest.mark.parametrize("contents", [None, "no-json", "[]", '{"selection":null}', '{"candidate":{}}'])
def test_invalid_explicit_manifest_does_not_fall_back_to_another_build(boot, contents, caplog):
    invalid = boot.root / "manual.json"
    if contents is not None:
        invalid.write_text(contents, encoding="utf-8")
    with resources.open_search_resources(**boot.args, vector_manifest_path=invalid) as opened:
        assert opened.hybrid_engine.enabled and opened.vector_retriever is None
        assert opened.repository is boot.main and opened.quest_projection_repository is boot.detail
    boot.generic.assert_not_called()
    boot.numpy.assert_not_called()
    boot.onnx.assert_not_called()
    assert caplog.text.count("Hybrid unavailable") == 1


def test_explicit_hybrid_ignores_auto_environment_and_uses_cache_when_no_runtime(boot, monkeypatch):
    monkeypatch.setenv("ELDEN_RAG_ONNX_MANIFEST", "ignored.json")
    manifest = {**boot.store.manifest, "selection": {}}
    boot.vector_path.write_text(json.dumps(manifest), encoding="utf-8")
    with resources.open_search_resources(
        **boot.args, vector_manifest_path=boot.vector_path, hybrid_config_path="custom.toml", model_cache_dir="cache",
    ) as opened:
        assert opened.vector_retriever.adapter is boot.adapter
    boot.hybrid.assert_called_once_with("custom.toml")
    assert boot.transformers.call_args.kwargs == {"model_cache_dir": "cache"}
    boot.onnx.assert_not_called()


@pytest.mark.parametrize(
    "error", [OSError("missing"), ValueError("invalid"), resources.RepositoryVersionError("version")],
)
def test_expected_detail_error_is_optional(boot, error):
    boot.projection.side_effect = error
    with resources.open_search_resources(**boot.args) as opened:
        assert opened.quest_projection_repository is None
        assert opened.repository is boot.main and opened.vector_retriever.store is boot.store
    _assert_live(boot.main, boot.adapter, boot.store)


@pytest.mark.parametrize("fault", ["primary", "projection"])
def test_primary_or_unexpected_detail_failure_closes_all_other_successful_tasks(boot, fault):
    getattr(boot, fault).side_effect = RuntimeError("startup aborted")
    with pytest.raises(RuntimeError, match="startup aborted"), resources.open_search_resources(**boot.args):
        pytest.fail("unavailable build")
    _assert_closed(boot.detail if fault == "primary" else boot.main, boot.adapter, boot.store)
    _assert_live(boot.main if fault == "primary" else boot.detail)


@pytest.mark.parametrize("fault", ["onnx", "numpy"])
def test_preload_failure_disposes_the_other_vector_task_before_yield(boot, fault):
    getattr(boot, fault).side_effect = RuntimeError("optional component missing")
    with resources.open_search_resources(**boot.args) as opened:
        assert opened.vector_retriever is None and opened.hybrid_engine.enabled
        _assert_closed(boot.store if fault == "onnx" else boot.adapter)
    _assert_live(boot.main, boot.detail)


@pytest.mark.parametrize("backend", ["numpy_mmap_sidecar", "qdrant_flat_payload"])
def test_binding_failure_closes_store_once_without_closing_external_adapter(boot, monkeypatch, backend):
    boot.config.detail.enabled = False
    boot.store.manifest["backend"] = backend
    boot.store.build_id = "other"
    boot.vector_path.write_text(json.dumps(boot.store.manifest), encoding="utf-8")
    if backend == "qdrant_flat_payload":
        monkeypatch.setattr(resources, "ThreadPoolExecutor", Mock(side_effect=AssertionError("serial binding")))
    with resources.open_search_resources(**boot.args, embedding_adapter=boot.supplied) as opened:
        assert opened.vector_retriever is None
    _assert_closed(boot.store)
    _assert_live(boot.main)
    boot.onnx.assert_not_called()


@pytest.mark.parametrize("deferred", [False, True])
def test_caller_construction_failure_rolls_back_before_ownership_transfer(boot, deferred):
    if deferred:
        boot.current.unlink()
    with pytest.raises(LookupError, match="assembly"), resources.open_search_resources(**boot.args):
        raise LookupError("assembly")
    _assert_closed(boot.main, boot.detail, boot.store, boot.adapter)


def test_caller_failure_does_not_release_shared_or_injected_handles_twice(boot):
    boot.projection.return_value = boot.main
    with pytest.raises(LookupError), resources.open_search_resources(**boot.args, embedding_adapter=boot.supplied):
        raise LookupError("assembly")
    _assert_closed(boot.main, boot.store)
    _assert_live(boot.adapter, boot.detail)


def test_submission_failure_still_reclaims_earlier_tasks(boot, monkeypatch):
    class RejectFourth(ThreadPoolExecutor):
        count = 0

        def submit(self, *args, **kwargs):
            self.count += 1
            if self.count == 4:
                raise RuntimeError("submission rejected")
            return super().submit(*args, **kwargs)

    monkeypatch.setattr(resources, "ThreadPoolExecutor", RejectFourth)
    with pytest.raises(RuntimeError, match="submission rejected"), resources.open_search_resources(**boot.args):
        pytest.fail("incomplete executor")
    _assert_closed(boot.main, boot.detail, boot.adapter)
    boot.numpy.assert_not_called()


def test_cleanup_error_does_not_hide_the_primary_failure(boot, caplog):
    boot.primary.side_effect = ValueError("primary failed")
    boot.store.close.side_effect = RuntimeError("close failed")
    with pytest.raises(ValueError, match="primary failed"), resources.open_search_resources(**boot.args):
        pytest.fail("unavailable build")
    _assert_closed(boot.detail, boot.adapter, boot.store)
    assert "cleanup failed" in caplog.text


@pytest.mark.parametrize("state", ["ready", "missing_pin", "missing_manifest", "invalid", "guide", "off"])
def test_scaling_is_optional_and_preserves_detail_ownership(boot, monkeypatch, caplog, state):
    manifest, pin = boot.root / "index.json", "1" * 64
    if state not in ("off", "missing_manifest"):
        monkeypatch.setenv("ELDEN_RAG_SCALING_MANIFEST", str(manifest))
    if state not in ("off", "missing_pin"):
        monkeypatch.setenv("ELDEN_RAG_SCALING_SHA256", pin)
    attach = boot.detail.attach_scaling_bundle = Mock(return_value=True)
    boot.detail.is_mod_guide = state == "guide"
    if state == "invalid":
        attach.side_effect = ValueError("private path to release")
    with resources.open_search_resources(**boot.args, hybrid_enabled=False) as opened:
        assert opened.quest_projection_repository is boot.detail
    if state in ("ready", "invalid"):
        attach.assert_called_once_with(manifest, pin)
    else:
        attach.assert_not_called()
    assert ("Scaling index unavailable" in caplog.text) == (state in {"invalid", "missing_pin", "missing_manifest"})
    assert "private path" not in caplog.text
    _assert_live(boot.main, boot.detail)
