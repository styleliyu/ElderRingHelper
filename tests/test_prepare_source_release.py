import importlib.util
from pathlib import Path
import shutil

import pytest


SCRIPT = Path(__file__).resolve().parents[1] / "scripts/prepare_source_release.py"
spec = importlib.util.spec_from_file_location("prepare_source_release", SCRIPT)
release = importlib.util.module_from_spec(spec)
spec.loader.exec_module(release)


def candidate(root):
    values = {
        "dataset/dataset.json": {"dataset_id": "convergence", "rag_build_id": "test",
                                 "vector_manifest": "rag/test/hybrid/vector-manifest.json",
                                 "database": "rag/test/knowledge.sqlite3"},
        "dataset/embedding-config.json": {"runtime_manifest_path": "../runtime/runtime-manifest.json"},
        "runtime/runtime-manifest.json": {"model_file": "model.onnx", "tokenizer_file": "tokenizer.json"},
    }
    for name, value in values.items():
        path = root / name
        path.parent.mkdir(parents=True, exist_ok=True)
        release.write_json(path, value)
    files = [{"path": path.relative_to(root).as_posix(), "bytes": path.stat().st_size,
              "sha256": release.digest(path)} for path in sorted(root.rglob("*")) if path.is_file()]
    release.write_json(root / "bundle-manifest.json", {"bundle_version": "source-assets-v1",
        "dataset_id": "convergence", "build_id": "test", "activation_allowed": False, "files": files})
    return root


def test_asset_inventory_remains_valid_after_moving_the_directory(tmp_path, monkeypatch):
    root = candidate(tmp_path / "first")
    moved = tmp_path / "another location" / "candidate"
    shutil.copytree(root, moved)
    monkeypatch.chdir(tmp_path)
    assert release.validate_files(moved)["activation_allowed"] is False


@pytest.mark.parametrize("change", ["corrupt", "remove", "extra", "duplicate", "activate", "escape"])
def test_asset_inventory_rejects_incomplete_corrupt_or_unsafe_candidates(tmp_path, change):
    root = candidate(tmp_path / "candidate")
    if change == "corrupt":
        path = root / "dataset/dataset.json"
        original = path.read_bytes()
        path.write_bytes(b"!" + original[1:])  # Same length: checksum must catch it.
    elif change == "remove":
        (root / "dataset/dataset.json").unlink()
    elif change == "extra":
        (root / "unexpected-private-file").write_text("unlisted", encoding="utf-8")
    else:
        manifest = release.read_json(root / "bundle-manifest.json")
        if change == "duplicate":
            manifest["files"].append(manifest["files"][0])
        elif change == "activate":
            manifest["activation_allowed"] = True
        else:
            manifest["files"][0]["path"] = "../outside-file"
        release.write_json(root / "bundle-manifest.json", manifest)
    with pytest.raises(ValueError):
        release.validate_files(root)


@pytest.mark.parametrize("name", ["../outside", "C:/absolute", "/absolute", "folder\\file"])
def test_bundle_paths_never_resolve_against_the_current_working_directory(tmp_path, name):
    with pytest.raises(ValueError):
        release.member(tmp_path, name)


def test_build_refuses_existing_output_and_source_overlap_without_overwriting(tmp_path):
    root = tmp_path / "original"
    runtime = tmp_path / "runtime"
    root.mkdir()
    runtime.mkdir()
    release.write_json(root / "dataset.json", {})
    release.write_json(root / "embedding-config.json", {"runtime_manifest_path": "../runtime/runtime-manifest.json"})
    release.write_json(runtime / "runtime-manifest.json", {"model_file": "model.onnx", "tokenizer_file": "tokenizer.json"})
    existing = tmp_path / "existing"
    existing.mkdir()
    marker = existing / "keep"
    marker.write_text("existing output", encoding="utf-8")
    with pytest.raises(FileExistsError):
        release.build(root, existing)
    for output in (root / "nested", root.parent, runtime / "nested"):
        with pytest.raises(ValueError, match="separate"):
            release.build(root, output)
    assert marker.read_text(encoding="utf-8") == "existing output"


def test_a_missing_prepared_cache_never_passes_source_asset_verification(tmp_path, monkeypatch):
    class UncachedSession:
        projection_cache_status = "built"

        def __enter__(self):
            return self

        def __exit__(self, *args):
            pass

    monkeypatch.setattr(release, "validate_files", lambda *args: {})
    monkeypatch.setattr(release.SourceSearchService, "open", lambda *args, **kwargs: UncachedSession())
    with pytest.raises(ValueError, match="cache"):
        release.verify(tmp_path, name_query="晨星长剑", description_query="哪把剑会发出蓝色光芒")
