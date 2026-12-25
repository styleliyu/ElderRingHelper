import hashlib
import sys
import json
from pathlib import Path

import pytest

from scripts import check_serving_tree as tree
from scripts.check_serving_tree import copy_serving_inputs


def _inputs(root: Path) -> Path:
    baseline = root / "baseline" / "baseline-manifest.json"
    baseline.parent.mkdir(parents=True)
    baseline.write_bytes(b'{"release": "example"}')
    for name in ("baseline", "eldenring", "convergence", "the-hollow-throne"):
        for layer in ("rag", "detail"):
            directory = root / name / layer
            folder = directory / "build"
            folder.mkdir(parents=True)
            (folder / "knowledge.sqlite3").write_bytes(b"input")
            (folder / "serving-reads.sqlite3").write_bytes(b"old")
            (folder / "reports").mkdir()
            manifest = {"database_path": "build/knowledge.sqlite3"}
            if name == "the-hollow-throne":
                manifest["overlay_base"] = {
                    "database_path": f"../../baseline/{layer}/build/knowledge.sqlite3",
                    "baseline_manifest_path": "../../baseline/baseline-manifest.json",
                    "baseline_manifest_sha256": hashlib.sha256(baseline.read_bytes()).hexdigest(),
                }
            (directory / "current-manifest.json").write_text(json.dumps(manifest), encoding="utf-8")
    return baseline


@pytest.mark.parametrize("version", ["player-v3", "player-v4"])
def test_fresh_projection_tree_preserves_shared_attestation_and_omits_stale_files(tmp_path, version):
    original, copy = tmp_path / "source", tmp_path / "work"
    baseline = _inputs(original)
    copy_serving_inputs(original, copy, catalog_version=version)
    assert (copy / "baseline" / baseline.name).read_bytes() == baseline.read_bytes()
    assert len(list(copy.rglob("knowledge.sqlite3"))) == 8
    assert not list(copy.rglob("serving-reads.sqlite3"))
    assert not list(copy.rglob("reports"))
    assert len(list(original.rglob("serving-reads.sqlite3"))) == 8
    with pytest.raises(FileExistsError):
        copy_serving_inputs(original, copy, catalog_version=version)
    with pytest.raises(ValueError, match="separate"):
        copy_serving_inputs(original, original / "work", catalog_version=version)


@pytest.mark.parametrize("corruption", ["absolute", "wrong_layer", "missing", "digest"])
def test_unportable_overlay_fails_before_creating_an_output_tree(tmp_path, corruption):
    original, copy = tmp_path / "source", tmp_path / "work"
    baseline = _inputs(original)
    path = original / "the-hollow-throne" / "detail" / "current-manifest.json"
    manifest = json.loads(path.read_bytes())
    binding = manifest["overlay_base"]
    if corruption == "absolute":
        binding["baseline_manifest_path"] = str(baseline)
    elif corruption == "wrong_layer":
        binding["database_path"] = "../../baseline/rag/build/knowledge.sqlite3"
    elif corruption == "missing":
        baseline.unlink()
    else:
        binding["baseline_manifest_sha256"] = "a" * 64
    path.write_text(json.dumps(manifest), encoding="utf-8")
    with pytest.raises(ValueError):
        copy_serving_inputs(original, copy, catalog_version="player-v4")
    assert not copy.exists()


@pytest.mark.parametrize("failure", ["none", "busy", "check", "probe"])
def test_relocation_only_uses_a_disposable_copy_even_when_inputs_are_busy(tmp_path, monkeypatch, failure):
    root = tmp_path / "serving"
    marker = _inputs(root)
    runtime = root / "runtime.json"
    runtime.write_text("{}", encoding="utf-8")
    original = {f: (f.stat().st_ino, f.read_bytes()) for f in root.rglob("*") if f.is_file()}
    output = tmp_path / "report.json"
    seen = []

    def check(directory, *, runtime_manifest_path, **kwargs):
        assert root.is_dir() and marker.is_file()
        if directory != root:
            seen.append(directory)
            copy = directory / marker.relative_to(root)
            assert copy.read_bytes() == marker.read_bytes() and not copy.samefile(marker)
            assert runtime_manifest_path == directory / runtime.name
            if failure == "check":
                raise RuntimeError("private diagnostic")
            if failure == "probe":
                return {"ok": False, "files": [], "errors": ["unavailable"]}
        return {"ok": True, "files": [], "errors": []}

    def busy(*args, **kwargs):
        raise PermissionError("file occupied")

    monkeypatch.setattr(tree, "inspect_serving_tree_subprocess", check)
    monkeypatch.setattr(tree.shutil, "move", lambda *a: pytest.fail("must not move a serving tree"))
    if failure == "busy":
        monkeypatch.setattr(tree.shutil, "copytree", busy)
    monkeypatch.setattr(sys, "argv", ["check", str(root), "--verify-relocation", "--report", str(output),
                                     "--runtime-manifest", str(runtime)])
    with marker.open("rb") as held:
        assert tree.main() == (failure != "none")
        assert held.read() == original[marker][1]
    report = json.loads(output.read_bytes())
    assert report["relocation_verified"] is (failure == "none")
    assert report["ok"] == report["relocation_verified"]
    assert not list(tmp_path.glob(".reloc-check-*"))
    assert len(seen) == (0 if failure == "busy" else 1)
    assert "private diagnostic" not in output.read_text(encoding="utf-8")
    assert {f: (f.stat().st_ino, f.read_bytes()) for f in root.rglob("*") if f.is_file()} == original


@pytest.mark.parametrize("key", ["database_path", "baseline_manifest_path", "build_manifest_path"])
def test_relocation_rejects_a_reference_still_pointing_to_the_live_tree(tmp_path, key):
    root = tmp_path / "serving"
    marker = _inputs(root)
    path = root / "the-hollow-throne/detail/current-manifest.json"
    manifest = json.loads(path.read_bytes())
    if key == "baseline_manifest_path":
        manifest["overlay_base"][key] = str(marker)
    else:
        manifest[key] = str((path.parent / manifest["database_path"]).resolve())
    path.write_text(json.dumps(manifest), encoding="utf-8")
    with pytest.raises(ValueError, match="non-portable"):
        tree.verify_relocation(root, catalog_version="player-v5", guide_pins=(), runtime_manifest=None)
    assert path.is_file() and marker.is_file()


def test_report_cannot_overwrite_a_serving_input(tmp_path, monkeypatch):
    root = tmp_path / "serving"
    marker = _inputs(root)
    original = marker.read_bytes()
    monkeypatch.setattr(sys, "argv", ["check", str(root), "--report", str(marker)])
    with pytest.raises(SystemExit) as err:
        tree.main()
    assert err.value.code == 2 and marker.read_bytes() == original
