"""Synthetic local-atlas registrations with real guide databases, sources and projections."""
from __future__ import annotations

from copy import deepcopy
from hashlib import sha256
import json
from pathlib import Path
import shutil
import sys

import pytest

from elden_rag.evaluation import atlas_release as atlas
from elden_rag.evaluation import catalog_release as release
from elden_rag.storage.entry_images import EntryImageStore
from scripts import check_serving_tree as tree
from scripts import verify_catalog_release as http
from .test_guide_tree import ENTITY, GUIDE, _write, package
from .test_verify_catalog_release import ICON, Registry, picture


pytestmark = pytest.mark.synthetic_contract


def _digest(path: Path) -> str:
    return sha256(path.read_bytes()).hexdigest()


def _make_icons(folder: Path, originals: Path, build: dict) -> dict:
    root = folder / "images"
    root.mkdir()
    entry = picture(GUIDE, ENTITY)
    for key in ("detail", "thumbnail"):
        url = entry[key]["url"].removeprefix(http.prefix(GUIDE))
        entry[key]["url"] = url
        version, kind, file = url.split("/")[-3:]
        dest = root / version / kind
        dest.mkdir(parents=True)
        (dest / file).write_bytes(ICON)
    _write(root / "manifest.json", dict(
        schema_version=1, asset_version=version, entries={ENTITY: entry},
        rag_build_id=build["rag_build_id"], detail_build_ids=[build["detail_build_id"]],
    ))
    originals.mkdir()
    original = originals / "bell.webp"
    original.write_bytes(ICON)
    return dict(image=original.name, slug="bell", image_url="https://example.org/bell", sha256=_digest(original))


@pytest.fixture
def assembled(tmp_path, package, monkeypatch, request):
    original, old_pin = package
    tree_root = original.parent
    # local_atlas can shadow a previous text guide. The sibling package is authoritative.
    folder = tmp_path / "collections" / GUIDE
    selected = folder / "package"
    shutil.copytree(original, selected)
    binding = atlas.read_object(old_pin)
    for key in ("format", "report_sha256", "transfer_sha256"):
        binding.pop(key)
    spec = release.expectations(guide_pins=(old_pin,))[GUIDE]
    game = {key: spec[key] for key in ("total", "rag", "detail")}
    for name in ("eldenring", "baseline"):
        shutil.copytree(original, tree_root / name)
    monkeypatch.setattr(release, "MANIFEST", _write(tmp_path / "catalog.json", {
        "player-v5": {"eldenring": game, "baseline": game},
    }))
    version = binding["publication"]["identity"]["release"]
    illustrated = getattr(request, "param", True)
    monkeypatch.setattr(atlas, "CURRENT_ATLAS", {"eldenring": ("1.17.1", 1, 0), GUIDE: (version, 1, int(illustrated))})
    rights = dict(license="Synthetic review", reviewed=True, uses=["local", "display"])
    icons = image_sha = image_url = None
    if illustrated:
        originals = tmp_path / "originals"
        record = _make_icons(folder, originals, binding)
        image_url = record["image_url"]
        image_sha = _digest(folder / "images/manifest.json")
        reviews = _write(originals / "reviewed-icons.jsonl", record)
        store = EntryImageStore(folder / "images", dataset_id=GUIDE, rag_build_id=binding["rag_build_id"])
        icons = dict(directory=str(originals), review_sha256=_digest(reviews),
                     rendered_sha256=atlas.image_digest(store), **rights)
    entry = atlas.read_object(tmp_path / "source/entries.jsonl")
    card = {key: entry[key] for key in ("summary_zh", "summary_en", "sources")}
    builds = {key: binding[key] for key in ("rag_build_id", "detail_build_id")}
    items = _write(folder / "mod-items.json", dict(
        format="mod-items-v1", dataset=GUIDE, edition=version, items={ENTITY: dict(card, facts=[], image_url=image_url)},
        images_sha256=image_sha, **builds,
    ))
    runtime = _write(tmp_path / "runtime-manifest.json", {})
    game_images = tmp_path / "game-images"
    game_images.mkdir()
    game_data = tmp_path / "data"
    game_data.mkdir()
    _make_icons(tmp_path, tmp_path / "base-originals", binding)
    (tmp_path / "images").rename(game_images / "eldenring")
    game_store = EntryImageStore(game_images / "eldenring", rag_build_id=binding["rag_build_id"])
    pin = dict(**binding, directory=str(folder), mod_items_sha256=_digest(items), approval=rights, icons=icons)
    review = _write(tmp_path / "atlas-review.json", dict(
        format="atlas-review-v1", tree=str(tree_root), game_images=str(game_images),
        game_data=str(game_data), game_approvals={"eldenring": dict(rendered_sha256=atlas.image_digest(game_store),
                                                                  **rights)},
        runtime_manifest=str(runtime), guides=[pin],
    ))
    base = deepcopy(binding["publication"])
    base["identity"].update(dataset="eldenring", release="1.17.1")
    row = dict(
        id=GUIDE, publication=binding["publication"], version=version, label=binding["label"], **builds,
        project_root=str(release.REPO_ROOT), feedback_root=str(tmp_path / "feedback" / GUIDE),
        config_path=str(release.REPO_ROOT / "config/rag/local-full.toml"),
        hybrid_config_path=str(release.REPO_ROOT / "config/rag/hybrid-serving.toml"),
        data_root=str(selected), rag_root=str(selected / "rag"), detail_root=str(selected / "detail"),
        vector_manifest_path=str(selected / "rag" / builds["rag_build_id"] / "hybrid/vector-manifest.json"),
        runtime_manifest_path=str(runtime), mod_items_manifest=str(items), mod_items_sha256=_digest(items),
    )
    if illustrated:
        row["images_root"] = str(folder / "images")
    _write(folder / "registration.json", {key: row[key] for key in (
        "id", "label", "version", "publication", "rag_build_id", "detail_build_id", "mod_items_sha256",
    )})
    registry = _write(tmp_path / "registry.json", dict(schema_version=2, base=base, datasets=[row]))
    return tree_root, registry, review


def test_game_image_permissions_remain_bound_to_source_and_target(tmp_path):
    builds = {"rag_build_id": "p1-test", "detail_build_id": "p5-test"}
    _make_icons(tmp_path, tmp_path / "originals", builds)
    base = tmp_path / "images/manifest.json"
    spec = {}
    for key in ("eldenring", "convergence", "the-hollow-throne"):
        shutil.copytree(base.parent, tmp_path / key)
        spec[key] = {"rag": ["p1-test"], "detail": ["p5-test"]}
        if key == "eldenring":
            continue
        mapping = _write(tmp_path / f"{key}.json", dict(
            schema_version=1, target_dataset=key, target_rag_build_id="p1-test", target_detail_build_ids=["p5-test"],
            source_dataset="eldenring", source_asset_version=atlas.read_object(base)["asset_version"],
            source_manifest_sha256=_digest(base), target_release=atlas.CURRENT_ATLAS[key][0],
            entries={"er:weapon:1": dict(source_dataset="eldenring", source_entity_id=ENTITY,
                                         verification_basis="same_entity_verified_icon_id_match", icon_id=1)},
        ))
        spec[key]["aliases_sha256"] = _digest(mapping)
    atlas.check_game_images(tmp_path, spec)
    _write(mapping, {**atlas.read_object(mapping), "target_release": "earlier"})
    spec[key]["aliases_sha256"] = _digest(mapping)
    with pytest.raises(ValueError, match="permission binding"):
        atlas.check_game_images(tmp_path, spec)


def _inspect(assembled):
    root, registry, review = assembled
    return release.inspect_serving_tree(root, registry_path=registry, catalog_version="player-v5", atlas_review=review)


@pytest.mark.parametrize("assembled", [True, False], indirect=True)
def test_check_assembled_catalog_uses_selected_package_and_projections(assembled):
    root, registry, review = assembled
    (root / GUIDE / "rag/current-manifest.json").write_bytes(b"{}")
    result = _inspect(assembled)
    assert result["ok"], result["errors"]
    assert result["scope"] == "current-atlas"
    assert result["collections"][GUIDE] == {
        "items": 1, "illustrated": int("images_root" in atlas.read_object(registry)["datasets"][0]),
    }
    assert len(result["files"]) == 6
    assert result["datasets"][GUIDE]["vector"]["loaded"]
    with pytest.raises(ValueError):
        release.check_registry(registry, catalog_version="player-v5")
    with pytest.raises(ValueError):
        release.check_registry(registry, atlas_review=review)


@pytest.mark.parametrize("change", [
    "drop", "duplicate", "version", "pub_version", "sha", "foreign_root", "path_parent",
    "images_removed", "mapping", "alias", "overlay", "rag", "runtime", "vector", "items", "game",
    "project_root", "config_path", "feedback_root", "hybrid_config_path",
])
def test_assembled_registry_cannot_rebind_any_input(assembled, change):
    root, registry, review = assembled
    data = atlas.read_object(registry)
    row = data["datasets"][0]
    if change == "drop":
        data["datasets"] = []
    elif change == "duplicate":
        data["datasets"].append(row)
    elif change == "version":
        row["version"] = "wrong"
    elif change == "pub_version":
        row["publication"]["identity"]["release"] = "wrong"
    elif change == "sha":
        row["mod_items_sha256"] = "0" * 64
    elif change == "foreign_root":
        foreign = root / "other" / "images"
        shutil.copytree(row["images_root"], foreign)
        row["images_root"] = str(foreign)
    elif change == "path_parent":
        row["mod_items_manifest"] = str(Path(row["data_root"]) / "../mod-items.json")
    elif change == "images_removed":
        row.pop("images_root")
    elif change == "mapping":
        row["image_mapping_manifest"] = "mapping.json"
    elif change == "alias":
        row["data_root"] = str(root / GUIDE)
    elif change == "overlay":
        row["overlay_base"] = {}
    elif change == "game":
        data["base"]["identity"]["release"] = "earlier"
    elif change in ("project_root", "config_path", "feedback_root", "hybrid_config_path"):
        row[change] = row["data_root"]
    else:
        key = {"rag": "rag_root", "runtime": "runtime_manifest_path",
               "vector": "vector_manifest_path", "items": "mod_items_manifest"}[change]
        row[key] = str(root / "missing")
    _write(registry, data)
    result = release.check_registry(registry, catalog_version="player-v5", atlas_review=review, raise_on_error=False)
    assert not result["ok"] and not result["collections"]


@pytest.mark.parametrize("change", [
    "missing_pin", "duplicate_pin", "text_revoked", "no_display", "no_local", "no_approval", "placeholder",
    "icon_drift", "missing_icon", "raw_icon", "other_slug", "other_url", "outside", "webp", "extra_file",
    "db", "card", "source", "item_version", "foreign_image", "missing_binding", "unauthorized_icon",
    "shadowed_version", "duplicate_key", "game_file", "game_revoked", "game_missing", "rendered_drift",
])
def test_rights_and_files_are_independent_of_registry_claims(assembled, change):
    _, registry, review = assembled
    metadata = atlas.read_object(review)
    pin = metadata["guides"][0]
    folder = Path(pin["directory"])
    approved = Path(pin["icons"]["directory"]) / "reviewed-icons.jsonl"
    if change == "missing_pin":
        metadata["guides"] = []
    elif change == "duplicate_pin":
        metadata["guides"].append(pin)
    elif change == "text_revoked":
        pin["approval"]["reviewed"] = False
    elif change == "game_revoked":
        metadata["game_approvals"]["eldenring"]["reviewed"] = False
    elif change == "game_missing":
        metadata["game_approvals"].clear()
    elif change == "game_file":
        next(Path(metadata["game_images"]).glob("eldenring/*/thumb/*.webp")).write_bytes(b"changed")
    elif change == "rendered_drift":
        pin["icons"]["rendered_sha256"] = metadata["game_approvals"]["eldenring"]["rendered_sha256"]
    elif change in ("no_display", "no_local"):
        pin["icons"]["uses"] = ["local" if change == "no_display" else "display"]
    elif change == "no_approval":
        pin["icons"] = None
    elif change == "placeholder":
        pin["icons"]["license"] = "pending"
    elif change == "icon_drift":
        approved.write_bytes(approved.read_bytes() + b"\n")
    elif change == "missing_icon":
        approved.unlink()
    elif change == "raw_icon":
        (approved.parent / "bell.webp").write_bytes(b"changed")
    elif change in ("other_slug", "other_url", "outside"):
        record = atlas.read_object(approved)
        if change == "outside":
            (review.parent / "copy.webp").write_bytes(ICON)
            record["image"] = "../copy.webp"
        else:
            record.update({"slug": "other"} if change == "other_slug" else {"image_url": "https://example.org/x"})
        pin["icons"]["review_sha256"] = _digest(_write(approved, record))
    elif change == "webp":
        next((folder / "images").glob("*/thumb/*.webp")).write_bytes(b"changed")
    elif change == "extra_file":
        (folder / "images/image-mapping.json").write_bytes(b"{}")
    elif change == "db":
        next((folder / "package/detail").glob("*/knowledge.sqlite3")).write_bytes(b"changed")
    elif change == "shadowed_version":
        selected = folder / "registration.json"
        _write(selected, {**atlas.read_object(selected), "version": "stale"})
    elif change == "duplicate_key":
        registry.write_bytes(b'{"schema_version":2,' + registry.read_bytes()[1:])
    else:
        items = folder / "mod-items.json"
        payload = atlas.read_object(items)
        card = payload["items"][ENTITY]
        if change == "source":
            card["sources"][0]["locator"] = "Unreviewed location"
        elif change == "card":
            card["summary_en"] = "Other text"
        elif change == "item_version":
            payload["edition"] = "old"
        elif change == "unauthorized_icon":
            card["image_url"] = None
        else:
            manifest = folder / "images/manifest.json"
            image = atlas.read_object(manifest)
            if change == "foreign_image":
                image["entries"]["er:mechanic:another-guide-bell"] = image["entries"].pop(ENTITY)
            else:
                image["detail_build_ids"] = []
            payload["images_sha256"] = _digest(_write(manifest, image))
        reg = atlas.read_object(registry)
        reg["datasets"][0]["mod_items_sha256"] = pin["mod_items_sha256"] = _digest(_write(items, payload))
        _write(folder / "registration.json", reg["datasets"][0])
        _write(registry, reg)
    _write(review, metadata)
    result = _inspect(assembled)
    assert not result["ok"] and not result["files"] and result["errors"]
    assert str(review.parent) not in json.dumps(result["errors"])


def test_atlas_cli_requires_a_separate_read_only_verification(tmp_path, monkeypatch):
    argv = ["check_serving_tree", str(tmp_path / "tree"), "--report", str(tmp_path / "out.json"),
            "--atlas-review", "review.json", "--catalog-version", "player-v5"]
    for args in ([], ["--registry", "registry", "--guide-pin", "other"], ["--registry", "registry", "--build-to", "b"]):
        monkeypatch.setattr(sys, "argv", argv + args)
        with pytest.raises(SystemExit) as error:
            tree.main()
        assert error.value.code == 2


def test_atlas_cli_never_writes_into_approved_assets(assembled, monkeypatch):
    root, registry, review = assembled
    for directory in atlas.load_review(review).asset_roots():
        report = directory / "audit.json"
        monkeypatch.setattr(sys, "argv", [
            "check_serving_tree", str(root), "--report", str(report), "--registry", str(registry),
            "--atlas-review", str(review), "--catalog-version", "player-v5",
        ])
        with pytest.raises(SystemExit) as error:
            tree.main()
        assert error.value.code == 2
        assert not report.exists()


def test_exact_ten_deep_http_check_has_no_optional_datasets(monkeypatch):
    expected = http.CURRENT_ATLAS
    assert len(expected) == 10 and sum(row[1] for row in expected.values()) == 17608
    assert sum(row[2] for row in expected.values()) == 11100
    assert sum(row[2] for name, row in expected.items() if name.endswith("-guide")) == 922
    service = Registry(*expected)
    monkeypatch.setattr(http, "CURRENT_ATLAS", {key: ("v1", 2, 0) for key in expected})
    assert http.verify(service, [], True, current_atlas=True)["passed"]
    assert not http.verify(service, [], False, current_atlas=True)["passed"]
    for key in expected:
        missing = Registry(*(name for name in expected if name != key))
        assert http.verify(missing, [], True, current_atlas=True)["error"] == "registry.wrong_atlas_registry"
    extra = Registry(*expected, "foreign-guide")
    assert http.verify(extra, [], True, current_atlas=True)["error"] == "registry.wrong_atlas_registry"
    for field, update in (("release", {"release": "v2"}), ("catalog_summary", {"total": 3}),
                          ("catalog_summary", {"illustrated": 1}), ("mod_collection", {"items": 1})):
        service = Registry(*expected)
        service.rows[-1][field].update(update)
        assert not http.verify(service, [], True, current_atlas=True)["passed"]
