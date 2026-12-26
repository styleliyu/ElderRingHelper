"""Exercise the actual length bucketing with a tiny batch-sensitive fake encoder."""
from __future__ import annotations

from copy import deepcopy
from hashlib import sha256
import json
from pathlib import Path
from types import SimpleNamespace

import numpy as np
import pytest

from elden_rag.evaluation.build import derived, guide_vector_reuse as cache, package

pytestmark = pytest.mark.synthetic_contract


def chunks(size=67, dataset="wild-guide") -> list[dict]:
    records = []
    for i in range(size):
        eid = f"er:item:{dataset}-plant-{i}"
        language = "zh-CN" if i % 2 else "en"
        doc = f"{dataset}:entry:{eid}:{language}"
        text = f"private body {i:03d}" + "." * (i % 9)
        digest = sha256(f"{doc}|{text}".encode()).hexdigest()
        source = dict(dataset=dataset, record_ids=[eid], table="mod_guide",
                      file="edition-1", url="https://private.example", revision="source-a")
        records.append(dict(
            entity_ids=[eid], language=language, title="private title", text=text, subcategory="item",
            rule_version="mod-guide-v1", sources=[source], chunk_id="chunk:" + digest[:32],
            content_hash="sha256:" + digest, evidence_id="evidence:" + digest[:32], document_ids=[doc],
            content_type="item_description", evidence_kind="original_text", evidence_strength="direct",
        ))
    return sorted(records, key=lambda row: row["chunk_id"])


@pytest.fixture
def env(tmp_path, monkeypatch):
    (tmp_path / ".git").mkdir()
    root = tmp_path / "artifacts/rag"
    root.mkdir(parents=True)
    runtime = root / "runtime.json"
    model, tokenizer = root / "model.bin", root / "tokenizer.bin"
    model.write_bytes(b"synthetic model")
    tokenizer.write_bytes(b"synthetic tokenizer")
    data = dict(schema_version=1, runtime_version=cache.OnnxEmbeddingAdapter._RUNTIME_VERSION,
                model_id="local/encoder", revision="2" * 40, precision="float32", pooling="cls",
                normalization="l2", model_file=model.name, tokenizer_file=str(tokenizer),
                model_sha256=sha256(model.read_bytes()).hexdigest(),
                tokenizer_sha256=sha256(tokenizer.read_bytes()).hexdigest())
    runtime.write_text(json.dumps(data), encoding="utf-8")
    settings = dict(
        candidate=dict(candidate_id="local-cpu", model_id=data["model_id"], revision=data["revision"],
                       embedding_dimension=4, max_sequence_length=512),
        protocol=dict(device="cpu", dtype="float32", max_input_tokens=512, primary_batch_size=32,
                      fallback_batch_sizes=[16], query_instruction_modes=["plain"],
                      official_zh_retrieval_instruction="private instruction"),
        selection={"runtime_manifest_path": str(runtime)}, chunk_schema_sha256="f" * 64,
    )
    calls, sessions = [], []

    class TinyEncoder:
        def __init__(self, candidate, protocol, *, runtime_manifest_path, build_cpu_threads=1):
            assert runtime_manifest_path == runtime
            sessions.append(build_cpu_threads)

        def encode(self, texts, *, batch_size):
            assert batch_size == len(texts) <= 32
            calls.append(tuple(texts))
            # Changing neighboring rows or their order deliberately changes every output.
            context = json.dumps(texts).encode()
            matrix = np.asarray([list(sha256(context + text.encode()).digest()[:4]) for text in texts],
                                dtype=np.float32)
            return matrix / np.linalg.norm(matrix, axis=1, keepdims=True)

    monkeypatch.setattr(derived, "OnnxEmbeddingAdapter", TinyEncoder)
    monkeypatch.setattr(cache, "version", lambda name: "synthetic-v1")
    monkeypatch.setattr(package, "require_ignored", lambda path, project: None)

    def run(rows, *, dataset="wild-guide", **kwargs):
        return cache.encode_guide_chunks(rows, settings, dataset_id=dataset, **kwargs)

    return SimpleNamespace(run=run, calls=calls, sessions=sessions, model=model, tokenizer=tokenizer, runtime=runtime,
                           settings=settings, first=root / "cache-a", second=root / "cache-b")


@pytest.mark.parametrize("threads", [2, 4])
def test_build_threads_apply_only_to_cache_misses_in_one_session(env, threads):
    rows = chunks()
    env.run(rows, output=env.first)
    assert env.sessions == [1]
    rows[0]["sources"][0]["revision"] = "amended"
    expected = derived.encode_chunks(rows, env.settings, max_workers=1)
    env.sessions.clear()
    env.calls.clear()
    actual, stats = env.run(rows, source=env.first, output=env.second, build_cpu_threads=threads)
    np.testing.assert_array_equal(actual, expected)
    assert env.sessions == [threads] and len(env.calls) == 1
    assert stats["reused_batches"] == 2 and stats["build_cpu_threads"] == threads
    assert json.loads((env.second / "manifest.json").read_bytes())["format"] == "guide-vector-batches-v1"
    env.sessions.clear()
    env.calls.clear()
    for requested in (1, threads):
        result, stats = env.run(rows, source=env.second, build_cpu_threads=requested)
        np.testing.assert_array_equal(result, expected)
        assert not env.sessions and not env.calls and stats["encoded_rows"] == 0
        assert stats.get("build_cpu_threads", 0) == 0


@pytest.mark.parametrize("value", [0, -1, 3, 5, 32, True, 2.0, "4"])
def test_invalid_build_threads_rejected_even_without_cache(env, value):
    with pytest.raises(ValueError, match="CPU threads"):
        env.run(chunks(1), build_cpu_threads=value)
    assert not env.sessions


def test_no_worker_multiplication_for_opt_in_build_threads(env):
    with pytest.raises(ValueError, match="single worker"):
        env.run(chunks(), build_cpu_threads=4, max_workers=2)
    assert not env.sessions


def test_exact_batches_can_cross_editions_without_exposing_text_or_loading_an_encoder(env, monkeypatch):
    rows = chunks()
    expected, stats = env.run(rows, output=env.first)
    assert stats == dict(reused_rows=0, encoded_rows=67, reused_batches=0, encoded_batches=3)
    assert [len(batch) for batch in env.calls] == [3, 32, 32]
    for row in rows:
        row["build_id"] = "another-edition"
        row["sources"][0]["file"] = "edition-2"
    monkeypatch.setattr(derived, "encode_chunks", lambda *a, **k: pytest.fail("unexpected encode"))
    actual, stats = env.run(rows, source=env.first, output=env.second)
    assert stats == dict(reused_rows=67, encoded_rows=0, reused_batches=3, encoded_batches=0)
    np.testing.assert_array_equal(actual, expected)
    assert {f.name for f in env.second.iterdir()} == {"manifest.json", "vectors.f32"}
    for f in env.first.iterdir():
        assert (env.second / f.name).read_bytes() == f.read_bytes()
        assert all(key not in f.read_bytes() for key in (b"private", b"https://", b"er:item:", b"runtime.json"))


@pytest.mark.parametrize("mutation", ["title", "revision", "last", "length", "new_batch"])
def test_partial_reuse_preserves_padding_peers_and_sorted_row_alignment(env, mutation):
    rows = chunks()
    env.run(rows, output=env.first)
    order = sorted(range(len(rows)), key=lambda i: len(rows[i]["text"]))
    target = rows[order[-1] if mutation == "last" else order[2]]
    if mutation == "revision":
        target["sources"][0]["revision"] = "source-b"
    elif mutation == "new_batch":
        rows = chunks(79)
    else:
        target["title"] = "revised title" if mutation != "length" else "much longer private title"
    expected = derived.encode_chunks(rows, env.settings, max_workers=1)
    env.calls.clear()
    actual, stats = env.run(rows, source=env.first, output=env.second)
    np.testing.assert_array_equal(actual, expected)
    assert stats["encoded_rows"] == sum(map(len, env.calls))
    assert stats["encoded_rows"] + stats["reused_rows"] == len(rows)
    if mutation in {"title", "revision", "last"}:
        assert stats["encoded_rows"] == (3 if mutation == "last" else 32)
        assert stats["reused_batches"] == 2
    env.calls.clear()
    np.testing.assert_array_equal(env.run(rows, source=env.second)[0], expected)
    assert not env.calls


@pytest.mark.parametrize("mismatch", ["dataset", "candidate", "schema", "protocol", "runtime",
                                      "model", "tokenizer", "dependency", "changed_model"])
def test_rejects_foreign_cache_or_changed_encoder_before_encoding(env, monkeypatch, mismatch):
    env.run(chunks(3), output=env.first)
    env.calls.clear()
    dataset = "wild-guide"
    if mismatch == "dataset":
        dataset = "another-guide"
    elif mismatch == "candidate":
        env.settings["candidate"]["max_sequence_length"] = 2048
    elif mismatch == "protocol":
        env.settings["protocol"]["max_input_tokens"] = 256
    elif mismatch == "schema":
        env.settings["chunk_schema_sha256"] = "3" * 64
    elif mismatch == "runtime":
        env.runtime.write_bytes(env.runtime.read_bytes() + b"\n")
    elif mismatch == "dependency":
        monkeypatch.setattr(cache, "version", lambda name: "synthetic-v2")
    elif mismatch == "changed_model":
        env.model.write_bytes(b"new weights")
        data = json.loads(env.runtime.read_bytes())
        data["model_sha256"] = sha256(env.model.read_bytes()).hexdigest()
        env.runtime.write_text(json.dumps(data), encoding="utf-8")
    else:
        getattr(env, mismatch).write_bytes(b"stale")
    with pytest.raises(ValueError):
        env.run(chunks(3, dataset), dataset=dataset, source=env.first, output=env.second)
    assert not env.calls and not env.second.exists()


@pytest.mark.parametrize("bad", ["text", "evidence", "source", "foreign", "empty", "duplicate", "order", "base"])
def test_only_verified_unique_sorted_guide_rows_are_eligible(env, bad):
    rows = chunks(2)
    if bad == "text":
        rows[0]["text"] += "changed without updating evidence"
    elif bad == "evidence":
        rows[0]["evidence_id"] = rows[1]["evidence_id"]
    elif bad == "source":
        rows[0]["sources"][0]["record_ids"] = rows[1]["entity_ids"]
    elif bad == "foreign":
        rows[0]["sources"][0]["dataset"] = "other-guide"
    elif bad == "empty":
        rows[0]["sources"] = []
    elif bad == "duplicate":
        rows.append(deepcopy(rows[-1]))
    elif bad == "order":
        rows.reverse()
    else:
        rows[0]["rule_version"] = "baseline"
    with pytest.raises(ValueError):
        env.run(rows, output=env.first)
    assert not env.calls and not env.first.exists()


@pytest.mark.parametrize("corruption", ["manifest", "trailing", "flip", "truncated", "nonfinite", "zero"])
def test_rejects_corrupted_cache_even_for_batches_not_requested(env, corruption):
    env.run(chunks(4), output=env.first)
    env.calls.clear()
    manifest = env.first / "manifest.json"
    vectors = env.first / "vectors.f32"
    data = json.loads(manifest.read_bytes())
    raw = vectors.read_bytes()
    if corruption == "manifest":
        data["batches"][0]["key"] = "1" * 64
    elif corruption == "trailing":
        raw += b"\x00"
    elif corruption == "flip":
        raw = bytes([raw[0] ^ 1]) + raw[1:]
    elif corruption == "truncated":
        raw = raw[:-1]
    else:
        raw = np.full((4, 4), np.nan if corruption == "nonfinite" else 0, dtype="<f4").tobytes()
        data["batches"][0]["sha256"] = sha256(raw).hexdigest()
        data.pop("manifest_sha256")
        data["manifest_sha256"] = cache._digest(data)
    vectors.write_bytes(raw)
    manifest.write_text(json.dumps(data), encoding="utf-8")
    with pytest.raises(ValueError):
        env.run(chunks(5), source=env.first, output=env.second)
    assert not env.calls and not env.second.exists()


def test_requires_explicit_separate_private_destination_and_preserves_the_old_cache(env):
    env.run(chunks(2), output=env.first)
    old = (env.first / "vectors.f32").read_bytes()
    env.calls.clear()
    for dest in (env.first, env.first / "nested", env.first.parents[2] / "untracked"):
        with pytest.raises((ValueError, FileExistsError)):
            env.run(chunks(2), source=env.first, output=dest)
    assert not env.calls and (env.first / "vectors.f32").read_bytes() == old


def test_unchanged_call_path_is_used_without_explicit_cache_and_runtime_changes_abort_publication(env, monkeypatch):
    rows = chunks(2)
    _, stats = env.run(rows)
    assert not stats and len(env.calls) == 1
    original = derived.encode_chunks

    def encode(*args, **kwargs):
        result = original(*args, **kwargs)
        env.tokenizer.write_bytes(b"different bytes during a long encode")
        return result

    monkeypatch.setattr(derived, "encode_chunks", encode)
    with pytest.raises(ValueError, match="changed during"):
        env.run(rows, output=env.first)
    assert not env.first.exists()


def test_progress_survives_interruption_and_resumes_exact_rows_including_short_tail(env, monkeypatch):
    rows = chunks(99)
    baseline, _ = env.run(rows, output=env.first)
    env.calls.clear()
    progress = env.first.parent / "resume"
    publish = cache._publish

    def interrupt(path, *args):
        publish(path, *args)
        if len(env.calls) == 2:
            raise InterruptedError("simulated cancellation")

    with monkeypatch.context() as context:
        context.setattr(cache, "_publish", interrupt)
        with pytest.raises(InterruptedError):
            env.run(rows, output=env.second, progress=progress)
    assert not env.second.exists() and [len(batch) for batch in env.calls] == [3, 32]
    assert len(list(progress.glob("*/vectors.f32"))) == 2
    (progress / ".guide-vectors-interrupted").mkdir()
    env.calls.clear()
    result, stats = env.run(rows, output=env.second, progress=progress)
    assert stats == dict(reused_rows=35, encoded_rows=64, reused_batches=2,
                         encoded_batches=2, resumed_batches=2, resumed_rows=35)
    np.testing.assert_array_equal(result, baseline)
    assert [len(batch) for batch in env.calls] == [32, 32]
    for filename in ("manifest.json", "vectors.f32"):
        assert (env.first / filename).read_bytes() == (env.second / filename).read_bytes()
    env.calls.clear()
    result, stats = env.run(rows, progress=progress)
    assert stats["resumed_rows"] == 99 and not env.calls
    np.testing.assert_array_equal(result, baseline)


def test_progress_combines_with_verified_cache_and_never_reuses_changed_peers(env):
    rows = chunks()
    env.run(rows, output=env.first)
    rows[0]["sources"][0]["revision"] = "revised"
    progress = env.first.parent / "resume"
    expected, first = env.run(rows, source=env.first, progress=progress)
    assert first["reused_batches"] == 2 and first["resumed_batches"] == 0
    env.calls.clear()
    actual, second = env.run(rows, source=env.first, progress=progress)
    assert second["resumed_batches"] == 1 and second["reused_batches"] == 3 and not env.calls
    np.testing.assert_array_equal(actual, expected)
    rows[0]["title"] += " changed"
    actual, _ = env.run(rows, source=env.first, progress=progress)
    assert env.calls
    np.testing.assert_array_equal(actual, derived.encode_chunks(rows, env.settings, max_workers=1))


@pytest.mark.parametrize("bad", ["damaged", "contract", "dataset", "unrelated", "outside", "overlap"])
def test_progress_is_private_and_fails_closed_before_encoding(env, bad):
    progress = env.first.parent / "resume"
    rows = chunks(2)
    env.run(rows, progress=progress)
    env.calls.clear()
    dataset = "wild-guide"
    output = env.second
    if bad == "damaged":
        next(progress.glob("*/vectors.f32")).write_bytes(b"bad")
    if bad == "contract":
        (progress / "contract.json").write_bytes(b"{}")
    if bad == "dataset":
        dataset = "another-guide"
        rows = chunks(2, dataset)
    if bad == "unrelated":
        progress = env.first
        progress.mkdir()
    if bad == "outside":
        progress = env.first.parents[2] / "public"
    if bad == "overlap":
        output = progress / "nested"
    with pytest.raises(ValueError):
        env.run(rows, progress=progress, output=output, dataset=dataset)
    assert not env.calls and not output.exists()
