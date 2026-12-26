"""Build tiny real guide projections, replacing only CPU model inference."""
from __future__ import annotations

from hashlib import sha256
import json
from pathlib import Path
from types import SimpleNamespace

import numpy as np
import pytest

from elden_rag.evaluation.build import derived, guide_vector_reuse as reuse, package
from scripts import prepare_mod_collection as prepare

pytestmark = pytest.mark.synthetic_contract


def _write(path: Path, obj: dict) -> Path:
    path.write_text(json.dumps(obj, ensure_ascii=False) + "\n", encoding="utf-8")
    return path


def _report(capsys) -> dict:
    # The existing fuzzy-index builder prints its progress before the CLI result.
    return json.loads(capsys.readouterr().out.splitlines()[-1])


@pytest.fixture
def env(tmp_path, monkeypatch):
    (tmp_path / ".git").mkdir()
    root = tmp_path / "artifacts/rag"
    cards = root / "reviewed"
    cards.mkdir(parents=True)
    _write(cards / "collection.json", dict(
        dataset="cove-guide", label="水湾", label_en="Cove",
        source_hosts=["guide.example"], uses=["local", "display"], license="local guide", reviewed=True,
    ))
    _write(cards / "items.jsonl", dict(
        slug="shell", zh="雾螺", en="Mist Shell", aliases=["雾海螺"], kind="item",
        summary_zh="在水岸拾取。", summary_en="Pick it up by the shore.", facts=[],
        sources=[dict(url="https://guide.example/shell", revision="1", locator="Cove")],
    ))
    (root / "test-model").write_bytes(b"synthetic")
    (root / "test-tokenizer").write_bytes(b"synthetic")
    digest = sha256(b"synthetic").hexdigest()
    runtime = _write(root / "runtime.json", dict(
        schema_version=1, runtime_version=reuse.OnnxEmbeddingAdapter._RUNTIME_VERSION,
        model_id="local/encoder", revision="a" * 40, precision="float32", pooling="cls",
        normalization="l2", model_file="test-model", tokenizer_file="test-tokenizer",
        model_sha256=digest, tokenizer_sha256=digest,
    ))
    vector_config = _write(root / "config.json", dict(
        candidate=dict(candidate_id="test", model_id="local/encoder", revision="a" * 40,
                       embedding_dimension=2, max_sequence_length=32),
        protocol=dict(device="cpu", dtype="float32", max_input_tokens=32, primary_batch_size=2,
                      fallback_batch_sizes=[], query_instruction_modes=["plain"],
                      official_zh_retrieval_instruction=""),
        chunk_schema_sha256="3" * 64,
        vector_cache_in=str(root / "untrusted"), vector_cache_out=str(root / "untrusted-output"),
        build_cpu_threads=4,
    ))
    calls, threads = [], []

    def encode(rows, settings, **kwargs):
        assert len(rows) == 2
        assert {row["language"] for row in rows} == {"zh-CN", "en"}
        calls.append(len(rows))
        threads.append(kwargs.get("build_cpu_threads", 1))
        values = np.eye(2, dtype=np.float32)
        if done := kwargs.get("batch_completed"):
            order = sorted(range(len(rows)), key=lambda i: len(rows[i]["title"] + "\n" + rows[i]["text"]))
            done(order, values[order])
        return values

    monkeypatch.setattr(derived, "encode_chunks", encode)
    monkeypatch.setattr(reuse, "version", lambda _: "test")
    monkeypatch.setattr(package, "require_ignored", lambda path, project: None)
    cli = ["--cards", str(cards), "--runtime", str(runtime), "--vector-config", str(vector_config),
           "--captured-at", "2026-12-26"]

    def run(edition="one", *, source=None, cache_in=None, cache_out=None, destination=None, progress=None,
            build_threads=None):
        args = cli + ["--output", str(destination or root / edition), "--edition", edition]
        args += ["--guide", str(source)] if source else ["--new"]
        if cache_in:
            args += ["--vector-cache-in", str(cache_in)]
        if cache_out:
            args += ["--vector-cache-out", str(cache_out)]
        if progress:
            args += ["--vector-cache-progress", str(progress)]
        if build_threads is not None:
            args += ["--build-cpu-threads", str(build_threads)]
        prepare.main(args)

    return SimpleNamespace(run=run, root=root, cards=cards, calls=calls, threads=threads,
                           a=root / "private-only-a", b=root / "private-only-b")


def test_cpu_threads_are_explicit_cli_only_and_leave_cache_and_serving_contracts_unchanged(env, capsys):
    env.run(build_threads=4, cache_out=env.a)
    assert _report(capsys)["vector_cache"]["build_cpu_threads"] == 4
    assert env.threads == [4]
    env.run("two", cache_in=env.a)
    assert _report(capsys)["vector_cache"]["reused_rows"] == 2
    assert env.threads == [4]
    for name in ("one", "two"):
        assert b"build_cpu_threads" not in (env.root / name / "registration.json").read_bytes()
    env.run("three", build_threads=2)
    assert env.threads == [4, 2]
    with pytest.raises(SystemExit):
        env.run("four", build_threads=16)
    assert not (env.root / "four").exists()


def test_explicit_progress_is_private_even_if_later_image_work_fails(env, capsys, monkeypatch):
    progress = env.root / "private-progress"
    with monkeypatch.context() as patch:
        def fail_images(*args):
            raise ValueError("after encoding")

        patch.setattr(prepare, "_images", fail_images)
        with pytest.raises(ValueError, match="after encoding"):
            env.run(progress=progress, cache_out=env.a)
    assert not (env.root / "one").exists() and not env.a.exists()
    assert len(list(progress.glob("*/vectors.f32"))) == 1
    env.run(progress=progress, cache_out=env.a)
    report = _report(capsys)
    assert report["vector_cache"]["resumed_rows"] == 2 and env.calls == [2]
    assert not list((env.root / "one").rglob("vectors.f32"))
    assert b"private-progress" not in (env.root / "one/registration.json").read_bytes()


def test_export_and_explicit_reuse_leave_fresh_bound_serving_artifacts(env, capsys):
    env.run(cache_out=env.a)
    first = _report(capsys)
    assert first["vector_cache"] == dict(reused_rows=0, encoded_rows=2, reused_batches=0, encoded_batches=1)
    env.run("two", source=env.root / "one/source", cache_in=env.a, cache_out=env.b)
    second = _report(capsys)
    assert second["vector_cache"] == dict(reused_rows=2, encoded_rows=0, reused_batches=1, encoded_batches=0)
    assert env.calls == [2]
    assert (env.a / "vectors.f32").read_bytes() == (env.b / "vectors.f32").read_bytes()
    builds = set()
    for edition in ("one", "two"):
        folder = env.root / edition
        registration = json.loads((folder / "registration.json").read_bytes())
        builds.add(registration["rag_build_id"])
        assert registration["version"] == edition
        for field in ("data_root", "rag_root", "detail_root", "mod_items_manifest", "vector_manifest_path"):
            path = Path(registration[field])
            assert path.is_relative_to(folder) and path.exists()
        vector_manifest = Path(registration["vector_manifest_path"])
        vector = json.loads(vector_manifest.read_bytes())
        assert vector["build_id"] == registration["rag_build_id"]
        assert vector["database_sha256"] == registration["publication"]["rag_sha256"]
        assert vector["plan_id"] == edition
        assert vector["selection"]["dataset_id"] == "cove-guide"
        assert not list(folder.rglob("vectors.f32"))
        for path in (folder / "registration.json", folder / "package/report.json", vector_manifest):
            raw = path.read_bytes()
            assert b"vector_cache" not in raw and b"private-only" not in raw and b".guide-build-" not in raw
        prepare.check_guide(folder / "package", folder / "source")
    assert len(builds) == 2
    env.run("three", cache_in=env.b)
    assert _report(capsys)["vector_cache"]["reused_rows"] == 2
    assert env.calls == [2]


def test_no_explicit_flags_keep_the_original_path_even_with_untrusted_settings(env, capsys, monkeypatch):
    monkeypatch.setattr(reuse, "encode_guide_chunks", lambda *a, **k: pytest.fail("unexpected cache access"))
    env.run()
    assert env.calls == [2]
    assert "vector_cache" not in _report(capsys)
    assert env.threads == [1]
    assert not (env.root / "untrusted-output").exists()


@pytest.mark.parametrize("bad", ["inside-cards", "inside-output", "same-output", "existing",
                                 "outside", "inside-cache", "read-cards", "missing"])
def test_cache_bounds_are_checked_before_building(env, bad):
    env.a.mkdir()
    sentinel = env.a / "sentinel"
    sentinel.write_bytes(b"preserve")
    options = {
        "inside-cards": dict(cache_out=env.cards / "new"),
        "inside-output": dict(cache_out=env.root / "one/cache"),
        "same-output": dict(cache_out=env.root / "one"),
        "existing": dict(cache_out=env.a),
        "outside": dict(cache_out=env.root.parents[1] / "exposed"),
        "inside-cache": dict(cache_in=env.a, cache_out=env.a / "nested"),
        "read-cards": dict(cache_in=env.cards),
        "missing": dict(cache_in=env.b),
    }
    with pytest.raises((ValueError, OSError)):
        env.run(**options[bad])
    assert sentinel.read_bytes() == b"preserve"
    assert not env.calls and not (env.root / "one").exists()
    assert not list(env.root.rglob(".guide-build-*"))


@pytest.mark.parametrize("failure", ["after-encoding", "publish-collection", "invalid-cache"])
def test_failed_build_publishes_neither_output_and_preserves_earlier_inputs(env, monkeypatch, failure):
    if failure == "after-encoding":
        def fail_image(*args):
            raise ValueError("invalid icon after encoding")

        monkeypatch.setattr(prepare, "_images", fail_image)
    elif failure == "publish-collection":
        rename = Path.rename

        def fail_publish(path, target):
            if target == env.root / "one":
                assert env.b.is_dir()
                raise OSError("simulated publication race")
            return rename(path, target)

        monkeypatch.setattr(Path, "rename", fail_publish)
    else:
        env.a.mkdir()
        _write(env.a / "manifest.json", {"format": "foreign"})
    with pytest.raises((ValueError, OSError)):
        env.run(cache_in=env.a if failure == "invalid-cache" else None, cache_out=env.b)
    assert not (env.root / "one").exists() and not env.b.exists()
    assert not list(env.root.rglob(".guide-build-*"))
    if failure == "invalid-cache":
        assert not env.calls and json.loads((env.a / "manifest.json").read_bytes()) == {"format": "foreign"}
    else:
        assert env.calls == [2]


@pytest.mark.parametrize(("chunk_version", "base", "vectors"), [
    ("vanilla", None, {}), ("mod-guide-v1", object(), {}), ("mod-guide-v1", None, None),
])
def test_cache_request_never_routes_vanilla_overlay_or_non_hybrid_builds(env, chunk_version, base, vectors):
    with pytest.raises(ValueError, match="independent hybrid guide"):
        package.build_package(
            env.cards, env.root / "package", populate=lambda _: pytest.fail("unexpected build"),
            purpose="evaluation", transfer_sha256="a" * 64, category="test", chunk_version=chunk_version,
            base=base, vectors=vectors, vector_cache=reuse.GuideVectorCache(output=env.a),
        )
    assert not env.a.exists()
