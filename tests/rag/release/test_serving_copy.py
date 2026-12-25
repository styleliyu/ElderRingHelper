import hashlib
import json
from pathlib import Path

import pytest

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
