"""Physical image reuse is confined to a mount. Uploaded pixel indexes stay optional."""
from concurrent.futures import ThreadPoolExecutor
from hashlib import sha256
import json
import os
from pathlib import Path

import numpy as np
import pytest

from elden_rag.application import visual_search_service as service
from elden_rag.storage import visual_store
from elden_rag.storage.entry_images import EntryImageStore
from elden_rag.storage.visual_store import IconManifest, MountedIconFiles, VisualStore
from .test_visual_search import _package


def _mapped(root: Path, source: EntryImageStore):
    folder = root / "second"
    folder.mkdir()
    (folder / "manifest.json").write_text(json.dumps({
        "schema_version": 1, "asset_version": "ei-" + "b" * 16,
        "rag_build_id": "next", "detail_build_ids": ["detail2"], "entries": {},
    }))
    mapping = folder / "image-mapping.json"
    mapping.write_text(json.dumps({
        "schema_version": 1, "target_dataset": "second", "target_rag_build_id": "next",
        "target_detail_build_ids": ["detail2"], "source_dataset": source.dataset_id,
        "source_asset_version": source.version, "source_manifest_sha256": source.manifest_sha256,
        "entries": {"other": {"source_dataset": "eldenring", "source_entity_id": "a",
                              "verification_basis": "same_entity_verified_icon_id_match", "icon_id": 1}},
    }))
    second = EntryImageStore(folder, rag_build_id="next", dataset_id="second", mapping_manifest_path=mapping,
                             source_stores={source.dataset_id: source})
    original = root / "eldenring"
    manifest = json.loads((original / "visual-manifest.json").read_bytes())
    manifest["build"].update(dataset_id="second", rag_build_id="next", detail_build_id="detail2",
                             image_manifest_sha256=second.manifest_sha256, mapping_manifest_sha256=second.mapping_sha256)
    row = json.loads((original / "entries.json").read_bytes())[0]
    (folder / "entries.json").write_text(json.dumps([{**row, "entity_id": "other"}]))
    manifest["entries_sha256"] = sha256((folder / "entries.json").read_bytes()).hexdigest()
    (folder / "visual-manifest.json").write_text(json.dumps(manifest))
    (folder / "vectors.npy").write_bytes((original / "vectors.npy").read_bytes())
    return second


def test_only_approved_mapping_reuses_a_verified_detail_within_one_mount(tmp_path, monkeypatch):
    images = _package(tmp_path)
    mapped = _mapped(tmp_path, images)
    icon = images.detail_path(images.images["a"])
    opens = []
    original = visual_store.file_digest

    def record(handle, algo):
        if Path(handle.name) == icon:
            opens.append(handle.name)
        return original(handle, algo)

    monkeypatch.setattr(visual_store, "file_digest", record)
    scope = MountedIconFiles()
    base = VisualStore.open(tmp_path, images, "detail", icon_files=scope)
    other = VisualStore.open(tmp_path, mapped, "detail2", icon_files=scope)
    assert len(opens) == 1
    assert base.keys == other.keys and base.vectors is not other.vectors
    assert [row.entity_id for row in other.entries] == ["other"]
    with pytest.raises(ValueError, match="incompatible visual manifest"):
        VisualStore.open(tmp_path, mapped, "detail", icon_files=scope)
    mapped.mapped_images.clear()
    with pytest.raises(ValueError, match="unbound icon"):
        VisualStore.open(tmp_path, mapped, "detail2", icon_files=scope)
    scope.clear()
    VisualStore.open(tmp_path, images, "detail", icon_files=scope)
    VisualStore.open(tmp_path, images, "detail", icon_files=MountedIconFiles())
    assert len(opens) == 3


@pytest.mark.parametrize("change", ["mtime", "different-file-same-size-and-mtime", "size", "digest"])
def test_cached_icon_cannot_mask_changed_file_or_expected_digest(tmp_path, change):
    images = _package(tmp_path)
    mapped = _mapped(tmp_path, images)
    scope = MountedIconFiles()
    VisualStore.open(tmp_path, images, "detail", icon_files=scope)
    icon = images.detail_path(images.images["a"])
    before = icon.stat()
    if change == "different-file-same-size-and-mtime":
        replacement = tmp_path / "new.webp"
        replacement.write_bytes(b"broken")
        os.utime(replacement, ns=(before.st_atime_ns, before.st_mtime_ns))
        replacement.replace(icon)
    elif change == "digest":
        folder = tmp_path / "second"
        records = folder / "entries.json"
        rows = json.loads(records.read_bytes())
        rows[0]["asset_sha256"] = "f" * 64
        records.write_text(json.dumps(rows))
        manifest = folder / "visual-manifest.json"
        payload = json.loads(manifest.read_bytes())
        payload["entries_sha256"] = sha256(records.read_bytes()).hexdigest()
        manifest.write_text(json.dumps(payload))
    else:
        icon.write_bytes(b"broken" if change == "mtime" else b"wrong length")
        ns = before.st_mtime_ns + (10**9 if change == "mtime" else 0)
        os.utime(icon, ns=(before.st_atime_ns, ns))
    with pytest.raises(ValueError, match="visual icon does not match"):
        VisualStore.open(tmp_path, mapped, "detail2", icon_files=scope)


def test_icon_changed_while_hashing_is_rejected_and_not_cached(tmp_path, monkeypatch):
    file = tmp_path / "icon.webp"
    file.write_bytes(b"before")
    digest = sha256(b"before").hexdigest()
    scope = MountedIconFiles()
    original = visual_store.file_digest

    def change(handle, algorithm):
        actual = original(handle, algorithm)
        with file.open("ab") as output:
            output.write(b"-changed")
        return actual

    with monkeypatch.context() as patch:
        patch.setattr(visual_store, "file_digest", change)
        with pytest.raises(ValueError, match="changed during verification"):
            scope.digest(file, digest)
    assert scope.digest(file, digest) != digest


@pytest.mark.parametrize("invalid", [False, True])
def test_application_discards_icon_checks_after_registration_even_on_failure(tmp_path, monkeypatch, invalid):
    from elden_rag.application import SearchService
    from elden_rag.interfaces import api
    from elden_rag.storage import ReadOnlyRepository

    fixture = Path(__file__).resolve().parents[2] / "fixtures/synthetic_release/release-manifest.json"
    registry = tmp_path / "registry.json"
    registry.write_text(json.dumps({"schema_version": 0 if invalid else 1, "datasets": []}))
    _package(tmp_path)
    folder = tmp_path / "eldenring"
    released = []

    class Checks(MountedIconFiles):
        def clear(self):
            released.append(self)
            assert len(self._seen) == 1
            super().clear()

    monkeypatch.setattr(api, "MountedIconFiles", Checks)
    monkeypatch.setenv("ELDEN_RAG_VISUAL_ROOT", str(tmp_path))
    monkeypatch.setenv("ELDEN_RAG_ICON_ROOT", str(tmp_path))
    monkeypatch.delenv("ELDEN_RAG_VISUAL_ENCODER_ROOT", raising=False)
    monkeypatch.delenv("ELDEN_RAG_OPTIONAL_DATASETS", raising=False)
    with SearchService(ReadOnlyRepository.open_manifest(fixture), owns_repository=True) as search:
        raw = folder / "manifest.json"
        metadata = json.loads(raw.read_bytes())
        metadata["rag_build_id"] = search.build_id
        raw.write_text(json.dumps(metadata))
        visual = folder / "visual-manifest.json"
        package = json.loads(visual.read_bytes())
        package["build"].update(rag_build_id=search.build_id, detail_build_id=search.build_id,
                                image_manifest_sha256=sha256(raw.read_bytes()).hexdigest())
        visual.write_text(json.dumps(package))

        def create():
            return api.create_app(search, mcp_enabled=False, mcp_http_enabled=False,
                                  entry_images_root=folder, datasets_config_path=registry)

        if invalid:
            with pytest.raises(ValueError, match="dataset registry"):
                create()
        else:
            app = create()
            app.state.catalog_service.close()
        assert len(released) == 1 and not released[0]._seen


@pytest.mark.parametrize("bad", [0, float("nan"), float("inf")])
def test_matrix_validation_checks_the_last_partial_batch(tmp_path, bad, monkeypatch):
    rows = np.zeros((513, 768), dtype=np.float16)
    rows[:, 0] = 1
    rows[-1, 0] = bad
    path = tmp_path / "vectors.npy"
    np.save(path, rows)
    sizes = []
    norm = np.linalg.norm

    def inspect(batch, axis):
        sizes.append(batch.shape[0])
        assert batch.dtype == np.float32
        return norm(batch, axis=axis)

    monkeypatch.setattr(np.linalg, "norm", inspect)
    with pytest.raises(ValueError, match="normalized"):
        visual_store._matrix(tmp_path, sha256(path.read_bytes()).hexdigest(), len(rows))
    assert sizes == [256, 256, 1]


def _upload(root):
    images = _package(root)
    store = VisualStore.open(root, images, "detail")
    gallery = root / "eldenring" / "gallery.npy"
    np.save(gallery, np.zeros((1, 32, 32, 4), dtype=np.uint8))
    manifest = IconManifest(
        schema_version=2, build=store.manifest.build, model=store.manifest.model, revision=store.manifest.revision,
        preprocessing="charcoal-34-bilinear-224-v1", entries_sha256=store.manifest.entries_sha256,
        vectors_sha256=store.manifest.vectors_sha256, gallery_sha256=sha256(gallery.read_bytes()).hexdigest(),
        threshold=0.8,
    )
    gallery.with_name("icon-manifest.json").write_text(manifest.model_dump_json())
    visual = service.VisualSearchService(store, images, None)
    return service.IconSearchService(visual, root), gallery


def _pixels(icons):
    return icons.search(entity_id=None, pixels=bytes(224 * 224 * 3), allowed=frozenset("ab"), limit=3)


def test_text_name_index_is_lazy_local_and_built_once_per_visual_catalog(tmp_path, monkeypatch):
    from types import SimpleNamespace

    calls = []
    original = service.IconNames

    def construct(records):
        calls.append(True)
        return original(records)

    monkeypatch.setattr(service, "IconNames", construct)
    images = _package(tmp_path)
    store = VisualStore.open(tmp_path, images, "detail")
    visual = service.VisualSearchService(store, images, tmp_path)
    other = service.VisualSearchService(store, images, tmp_path)
    monkeypatch.setattr(visual.encoders, "get", lambda *_: SimpleNamespace(scores=lambda *_: [0.01]))
    assert visual.search("旋风", frozenset(), 1) == []
    assert calls == []
    with ThreadPoolExecutor(max_workers=2) as pool:
        cards = list(pool.map(lambda _: visual.search("旋风", frozenset("ab"), 1), range(2)))
    assert len(calls) == 1
    assert cards[0] == cards[1] and [row["id"] for row in cards[0][0]["entries"]] == ["b", "a"]
    assert other.names is not visual.names and len(calls) == 2


def test_derived_index_is_built_once_only_for_eligible_pixel_queries(tmp_path, monkeypatch):
    icons, _ = _upload(tmp_path)
    calls = []
    original = service.IconMatcher

    def construct(gallery):
        calls.append(gallery.shape)
        return original(gallery)

    monkeypatch.setattr(service, "IconMatcher", construct)
    icons.enable_upload(tmp_path)
    assert icons.matcher is not None
    assert icons.search(entity_id="a", pixels=None, allowed=frozenset("ab"), limit=2) == []
    assert icons.search(entity_id=None, pixels=b"", allowed=frozenset(), limit=2) == []
    assert calls == []
    with ThreadPoolExecutor(max_workers=2) as pool:
        assert list(pool.map(_pixels, [icons, icons])) == [[], []]
    assert calls == [(1, 32, 32, 4)]


def test_upload_rechecks_gallery_and_never_publishes_a_partial_index(tmp_path, monkeypatch):
    icons, gallery = _upload(tmp_path)
    original = gallery.read_bytes()
    gallery.write_bytes(b"bad")
    with pytest.raises(ValueError, match="digest mismatch"):
        icons.enable_upload(tmp_path)
    assert icons.matcher is None
    gallery.write_bytes(original)
    icons.enable_upload(tmp_path)
    gallery.write_bytes(b"tampered")
    with pytest.raises(ValueError, match="digest mismatch"):
        _pixels(icons)
    gallery.write_bytes(original)
    with monkeypatch.context() as patch:
        def fail(_):
            raise ValueError("construction failed")

        patch.setattr(service, "IconMatcher", fail)
        with pytest.raises(ValueError, match="construction failed"):
            _pixels(icons)
    assert _pixels(icons) == []
