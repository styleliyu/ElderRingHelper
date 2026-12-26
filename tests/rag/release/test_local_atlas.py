"""Local atlas staging keeps private operator state and reader dependencies separate."""
from hashlib import sha256
import json
from pathlib import Path

import pytest

from scripts.local_atlas import Atlas, MEDIA

pytestmark = pytest.mark.synthetic_contract


def _file(path: Path, value: object) -> None:
    path.parent.mkdir(exist_ok=True, parents=True)
    path.write_text(json.dumps(value), encoding="utf8")


def _entry(key: str) -> dict:
    return {
        "id": key, "label": key,
        "rag_build_id": "p1-aaaaaaaaaaaaaaaa", "detail_build_id": "p5-bbbbbbbbbbbbbbbb",
        "publication": {"identity": {"dataset": key}}, "runtime_manifest_path": "stale/runtime.json",
        "project_root": "stale/original", "feedback_root": "stale/feedback",
    }


def _input(tmp_path: Path) -> tuple[Path, Path, Path, Path]:
    tree = tmp_path / "old"
    selected = tmp_path / "revision"
    inputs = tmp_path / "assets"
    ui = tmp_path / "web"
    _file(tree / "registry.json", {
        "schema_version": 1, "base": {}, "datasets": [_entry("first"), _entry("second-guide")],
    })
    for key in ("eldenring", "baseline", "first", "second-guide"):
        _file(tree / key / "rag/current-manifest.json", {})
    for kind in ("rag", "detail"):
        _file(selected / "package" / kind / "current-manifest.json", {})
    _file(selected / "mod-items.json", {"items": {}})
    digest = sha256((selected / "mod-items.json").read_bytes()).hexdigest()
    _file(selected / "registration.json", {**_entry("second-guide"), "mod_items_sha256": digest})
    _file(selected / "images/manifest.json", {})
    _file(selected / "source/private.json", {})
    _file(inputs / "feedback/private.json", {})
    for name in MEDIA:
        _file(inputs / name / "input.json", {})
    _file(inputs / "images/first.json", {})
    _file(ui / "index.html", {})
    return tree, selected, inputs, ui


def test_moving_the_bundle_rebinds_all_paths_and_omits_source_and_old_guide(tmp_path, monkeypatch):
    from elden_rag.evaluation.build import package

    tree, selected, inputs, ui = _input(tmp_path)
    monkeypatch.setattr(package, "require_private_output", lambda path: None)
    atlas = Atlas.from_roots(tree, inputs, [selected], ui)
    original = (tree / "registry.json").read_bytes()
    atlas.stage(tmp_path / "new")
    dest = (tmp_path / "new").rename(tmp_path / "relocated")
    assert (tree / "registry.json").read_bytes() == original
    assert not list(dest.rglob("private.json"))
    assert not (dest / "tree/second-guide").exists()
    assert "stale" not in (dest / "tree/registry.json").read_text()
    moved = Atlas.from_bundle(dest)
    one, two = moved.registry(dest / "inputs/data", tmp_path / "operator")["datasets"]
    assert Path(one["image_mapping_manifest"]) == dest / "inputs/images/first.json"
    assert Path(one["runtime_manifest_path"]) == dest / "inputs/bge/runtime-manifest.json"
    assert Path(two["mod_items_manifest"]).is_file()
    assert Path(two["images_root"]) == dest / "collections/second-guide/images"
    assert Path(two["detail_root"]).is_relative_to(dest / "collections/second-guide/package")
    assert Path(two["feedback_root"]) == tmp_path / "operator/feedback/second-guide"
    assert moved.ui == dest / "ui"


def test_inconsistent_or_incomplete_release_is_not_staged(tmp_path, monkeypatch):
    from elden_rag.evaluation.build import package

    tree, selected, inputs, ui = _input(tmp_path)
    with pytest.raises(ValueError, match="duplicate"):
        Atlas.from_roots(tree, inputs, [selected, selected], ui)
    atlas = Atlas.from_roots(tree, inputs, [selected], ui)
    monkeypatch.setattr(package, "require_private_output", lambda path: None)
    _file(selected / "mod-items.json", {"items": {"other": 1}})
    with pytest.raises(ValueError, match="changed"):
        atlas.stage(tmp_path / "out")
    assert not (tmp_path / "out").exists()
    _file(selected / "registration.json", _entry("wrong-guide"))
    with pytest.raises(ValueError, match="wrong guide"):
        atlas.registrations()


def test_original_guide_can_be_loaded_without_any_overrides(tmp_path):
    tree, _, inputs, ui = _input(tmp_path)
    old = Atlas.from_roots(tree, inputs, [], ui).registry(inputs / "data", tmp_path / "state")
    guide = old["datasets"][1]
    assert guide["data_root"] == str(tree / "second-guide")
    assert "mod_items_manifest" not in guide and "images_root" not in guide


def test_new_guide_appends_without_altering_the_original_registry(tmp_path, monkeypatch):
    from elden_rag.evaluation.build import package

    tree, selected, inputs, ui = _input(tmp_path)
    registry = tree / "registry.json"
    _file(registry, {**json.loads(registry.read_bytes()), "schema_version": 2})
    original = registry.read_bytes()
    reg = _entry("third-guide")
    reg.update(version="guide-2026-12-26", publication={
        "identity": {"game": "eldenring", "dataset": reg["id"], "release": "guide-2026-12-26"},
        "languages": ["zh-CN", "en"], "label_en": "Trial", "scope": "excerpt",
        "rag_sha256": "1" * 64, "detail_sha256": "2" * 64,
    })
    _file(selected / "mod-items.json", {
        "format": "mod-items-v1", "dataset": reg["id"], "edition": reg["version"],
        "rag_build_id": reg["rag_build_id"], "detail_build_id": reg["detail_build_id"],
        "images_sha256": None,
        "items": {"er:weapon:third-guide-bell": {
            "summary_zh": "试验钟锤", "summary_en": "Trial bell", "facts": [],
            "sources": [{"url": "https://docs.example.org/guide", "revision": "r3", "locator": "bell"}],
        }},
    })
    reg["mod_items_sha256"] = sha256((selected / "mod-items.json").read_bytes()).hexdigest()
    _file(selected / "registration.json", reg)
    atlas = Atlas.from_roots(tree, inputs, [selected], ui)
    assert [entry["id"] for entry in atlas.registrations()["datasets"]] == ["first", "second-guide", "third-guide"]
    monkeypatch.setattr(package, "require_private_output", lambda path: None)
    atlas.stage(tmp_path / "staged")
    assert Atlas.from_bundle(tmp_path / "staged").registrations() == atlas.registrations()
    assert registry.read_bytes() == original
    _file(selected / "registration.json", {**reg, "version": "older"})
    with pytest.raises(ValueError, match="independent bilingual"):
        atlas.registrations()
    _file(selected / "registration.json", {**reg, "detail_build_id": "p5-cccccccccccccccc"})
    with pytest.raises(ValueError, match="identity mismatch"):
        atlas.registrations()


@pytest.mark.parametrize(("m1", "m2", "message"), [
    ("second-guide", "first", "same datasets"),
    ("first", "first", "unexpected or repeated"),
    ("Upper", "Upper", "invalid dataset name"),
])
def test_index_must_cover_the_same_selected_guide(tmp_path, m1, m2, message):
    tree, selected, inputs, ui = _input(tmp_path)
    atlas = Atlas.from_roots(tree, inputs, [selected], ui)
    index = tmp_path / "index"
    (index / "m1" / m1).mkdir(parents=True)
    (index / "m2" / m2).mkdir(parents=True)
    with pytest.raises(ValueError, match=message):
        atlas.add_visuals(tmp_path / "dest", [index])
    assert not (tmp_path / "dest").exists()
