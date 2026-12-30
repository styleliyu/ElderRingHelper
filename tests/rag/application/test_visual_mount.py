"""Physical image reuse is confined to a mount. Uploaded pixel indexes stay optional."""
from concurrent.futures import ThreadPoolExecutor
from hashlib import sha256
import json
import os
from pathlib import Path
from threading import Event
from types import SimpleNamespace
from weakref import ref

import numpy as np
import pytest

from elden_rag.application import visual_search_service as service
from elden_rag.storage import visual_store
from elden_rag.storage.entry_images import EntryImageStore
from elden_rag.storage.visual_store import IconManifest, MountedIconFiles, VisualStore
from .test_visual_search import _encoder_files, _package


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


@pytest.mark.parametrize("redirected", [False, True])
def test_bulk_icon_verification_checks_each_parent_at_both_boundaries(tmp_path, monkeypatch, redirected):
    images = _package(tmp_path)
    detail = images.detail_path(images.images["a"])
    checked = []
    original = Path.resolve

    def resolve(path, *args, **kwargs):
        if path == detail.parent:
            checked.append(path)
            if redirected and len(checked) == 2:
                return tmp_path / "outside"
        if path == detail:
            pytest.fail("bulk verification must not resolve every individual WebP")
        return original(path, *args, **kwargs)

    monkeypatch.setattr(Path, "resolve", resolve)
    if redirected:
        with pytest.raises(ValueError, match="directory changed"):
            VisualStore.open(tmp_path, images, "detail")
    else:
        VisualStore.open(tmp_path, images, "detail")
    assert checked == [detail.parent, detail.parent]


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
    # Exercise construction even with the constant-colour fast path enabled.
    pixels = bytes(224 * 112 * 3) + b"\x10\x20\x30" * (224 * 112)
    return icons.search(entity_id=None, pixels=pixels, allowed=frozenset("ab"), limit=3)


def test_text_name_index_is_lazy_local_and_built_once_per_visual_catalog(tmp_path, monkeypatch):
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


@pytest.mark.parametrize("index,score", [
    (-1, 1.0), (False, 1.0), (1, 1.0), (0, np.nan), (0, np.inf), (0, -np.inf),
])
def test_malformed_upload_scores_cannot_choose_an_icon_or_claim_no_match(tmp_path, monkeypatch, index, score):
    icons, _ = _upload(tmp_path)
    icons.enable_upload(tmp_path)
    answers = iter(({index: score}, {0: icons.manifest.threshold}))
    monkeypatch.setattr(icons.matcher, "match", lambda *_args, **_kwargs: next(answers))
    with pytest.raises(ValueError, match="score"):
        _pixels(icons)
    assert [row["id"] for row in _pixels(icons)[0]["entries"]] == ["a", "b"]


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


@pytest.mark.parametrize("field", ["build", "revision", "entries_sha256"])
def test_gallery_rechecks_its_own_manifest_before_reading_pixels(tmp_path, field):
    icons, _ = _upload(tmp_path)
    manifest = icons.manifest
    replacement = {
        "build": manifest.build.model_copy(update={"detail_build_id": "other"}),
        "revision": "other", "entries_sha256": "c" * 64,
    }[field]
    with pytest.raises(ValueError, match="incompatible icon manifest"):
        icons.visual.store.open_gallery(tmp_path, manifest.model_copy(update={field: replacement}))


@pytest.mark.parametrize("fault", ["role", "number", "labels", "builds", "duplicate"])
def test_image_bindings_reject_ambiguous_edition_or_resource(tmp_path, fault):
    _package(tmp_path)
    root = tmp_path / "eldenring"
    path = root / "manifest.json"
    data = json.loads(path.read_bytes())
    image = data["entries"]["a"]
    if fault == "role":
        image["thumbnail"] = image["detail"]
    elif fault == "number":
        image["thumbnail"]["url"] = image["thumbnail"]["url"].replace("00001", "00002")
        (root / data["asset_version"] / "thumb" / "00002.webp").write_bytes(b"other")
    elif fault == "labels":
        image["alternatives"] = [dict(image, label="same")] * 2
    elif fault == "builds":
        data["detail_build_ids"] = "detail"
    raw = json.dumps(data)
    if fault == "duplicate":
        raw = '{"rag_build_id":"old",' + raw[1:]
    path.write_text(raw)
    if fault == "number":
        images = EntryImageStore(root, rag_build_id="rag")
        assert images.get("a", build_id="detail") is None
        assert images.get("b", build_id="detail") is not None
        assert images.file(data["asset_version"], "thumb", "00002.webp") is None
        _rebind_image_digest(root, images)
        with pytest.raises(ValueError, match="unbound icon"):
            VisualStore.open(tmp_path, images, "detail")
        return
    with pytest.raises(ValueError):
        EntryImageStore(root, rag_build_id="rag")


def _rebind_image_digest(root: Path, images: EntryImageStore) -> None:
    path = root / "visual-manifest.json"
    manifest = json.loads(path.read_bytes())
    manifest["build"]["image_manifest_sha256"] = images.manifest_sha256
    path.write_text(json.dumps(manifest))


@pytest.mark.parametrize("fault", ["wrong-store", "builds", "variant", "derived-kind"])
def test_mapping_rejects_wrong_owner_or_ambiguous_permission(tmp_path, fault):
    images = _package(tmp_path)
    _mapped(tmp_path, images)
    path = tmp_path / "second" / "image-mapping.json"
    data = json.loads(path.read_bytes())
    item = data["entries"]["other"]
    if fault == "wrong-store":
        images.dataset_id = "wrong"
    elif fault == "builds":
        data["target_detail_build_ids"] = {"detail2": False}
    elif fault == "variant":
        item["source_alternatives"] = ["unknown"]
    else:
        item.update(verification_basis="skill_direct_ash", derived_via_kind="weapon", derived_via_entity_id="a")
    path.write_text(json.dumps(data))
    with pytest.raises(ValueError):
        EntryImageStore(path.parent, rag_build_id="next", dataset_id="second",
                        mapping_manifest_path=path, source_stores={"eldenring": images})


def test_mapped_detail_uses_the_approved_store_even_if_versions_and_numbers_collide(tmp_path):
    source = _package(tmp_path)
    _mapped(tmp_path, source)
    root = tmp_path / "second"
    manifest = json.loads((tmp_path / "eldenring" / "manifest.json").read_bytes())
    manifest.update(rag_build_id="next", detail_build_ids=["detail2"])
    (root / "manifest.json").write_text(json.dumps(manifest))
    for kind in ("detail", "thumb"):
        path = root / manifest["asset_version"] / kind / "00001.webp"
        path.parent.mkdir(parents=True)
        path.write_bytes(b"native")
    target = EntryImageStore(root, rag_build_id="next", dataset_id="second", api_prefix="/datasets/second",
                             source_stores={"eldenring": source})
    mapped = target.get("other", build_id="detail2")
    native = target.get("a", build_id="detail2")
    assert target.detail_path(mapped) == source.detail_path(source.images["a"])
    assert target.detail_path(native).read_bytes() == b"native"


@pytest.mark.parametrize("filename", ["entries.json", "vectors.npy"])
def test_verified_catalog_files_cannot_change_before_use(tmp_path, monkeypatch, filename):
    images = _package(tmp_path)
    original = visual_store.VisualFileVerifier.require

    def change(self, folder, name, expected):
        asset = original(self, folder, name, expected)
        if name == filename:
            if name == "entries.json":
                rows = json.loads(asset.path.read_bytes())
                rows[0]["name"] = "wrong"
                asset.path.write_text(json.dumps(rows))
            else:
                np.save(asset.path, np.eye(1, 768, k=1, dtype=np.float16))
                os.utime(asset.path, ns=(asset.identity[-1], asset.identity[-1] + 10**9))
        return asset

    monkeypatch.setattr(visual_store.VisualFileVerifier, "require", change)
    with pytest.raises(ValueError, match="changed"):
        VisualStore.open(tmp_path, images, "detail")


@pytest.mark.parametrize("fault", ["repeated-binding", "duplicate-field", "not-array"])
def test_ambiguous_visual_records_are_not_accepted(tmp_path, fault):
    images = _package(tmp_path)
    root = tmp_path / "eldenring"
    path = root / "entries.json"
    rows = json.loads(path.read_bytes())
    if fault == "repeated-binding":
        rows.append(dict(rows[0], name="unrelated"))
        raw = json.dumps(rows)
    elif fault == "duplicate-field":
        raw = '[{"entity_id":"wrong",' + json.dumps(rows)[2:]
    else:
        raw = "null"
    path.write_text(raw)
    manifest = root / "visual-manifest.json"
    data = json.loads(manifest.read_bytes())
    data["entries_sha256"] = sha256(path.read_bytes()).hexdigest()
    manifest.write_text(json.dumps(data))
    with pytest.raises(ValueError):
        VisualStore.open(tmp_path, images, "detail")


def _mounted_text(tmp_path, monkeypatch):
    from fastapi import FastAPI
    from elden_rag.interfaces.visual_setup import install_visual_services

    app = FastAPI()
    images, _ = _encoder_files(tmp_path)
    app.state.dataset_id = "eldenring"
    app.state.entry_images = images
    app.state.catalog_service = SimpleNamespace(
        build_id="detail", repository=SimpleNamespace(build_id="detail"),
        article_names={"a": "石像鬼剑", "b": "旋风"},
        _sorted_rows=[{"id": "a"}, {"id": "b"}],
    )
    for key in ("VISUAL_ROOT", "VISUAL_ENCODER_ROOT"):
        monkeypatch.setenv("ELDEN_RAG_" + key, str(tmp_path))
    for key in ("VISUAL_ENCODER_LAYOUT_SHA256", "ICON_ROOT", "ICON_GALLERY_ROOT"):
        monkeypatch.delenv("ELDEN_RAG_" + key, raising=False)
    install_visual_services(app)
    assert app.state.visual_search is not None
    return app


@pytest.mark.parametrize("change", ["dataset", "detail", "repo", "closed", "images", "mapping", "release"])
def test_text_search_rechecks_mount_before_loading_encoder(tmp_path, monkeypatch, change):
    from elden_rag.interfaces.visual_setup import release_visual_services

    app = _mounted_text(tmp_path, monkeypatch)
    visual = app.state.visual_search
    calls = []
    monkeypatch.setattr(visual.encoders, "get", lambda *_: calls.append(1) or SimpleNamespace(scores=lambda *_: [1]))
    if change == "dataset":
        app.state.dataset_id = "other"
    elif change == "detail":
        app.state.catalog_service.build_id = "other"
    elif change == "repo":
        app.state.catalog_service.repository.build_id = "other"
    elif change == "closed":
        app.state.catalog_service.repository._closed = True
    elif change == "images":
        app.state.entry_images = None
    elif change == "mapping":
        app.state.entry_images.mapping_sha256 = "f" * 64
    else:
        release_visual_services(app)
    with pytest.raises(ValueError):
        visual.search("旋风", frozenset("ab"), 1)
    assert not calls


@pytest.mark.parametrize("fault", [FileNotFoundError, PermissionError, ImportError, ValueError])
def test_visual_mount_logs_only_the_failure_class_and_can_remount(tmp_path, monkeypatch, caplog, fault):
    from elden_rag.interfaces.visual_setup import install_visual_services, release_visual_services

    app = _mounted_text(tmp_path, monkeypatch)
    previous = app.state.visual_search
    secret = "PRIVATE_PATH_OR_QUERY"

    def fail(*_args):
        raise fault(secret)

    with monkeypatch.context() as patch:
        patch.setattr(service.VisualEncoderPool, "verify", fail)
        install_visual_services(app)
    assert app.state.visual_search is None and previous._mounted is None
    records = [r for r in caplog.records if r.name == "elden_rag.interfaces.visual_setup"]
    assert len(records) == 1 and records[0].exc_info is None
    assert records[0].getMessage() == f"Visual text encoder disabled for eldenring ({fault.__name__})"
    assert secret not in caplog.text and str(tmp_path) not in caplog.text
    install_visual_services(app)
    assert app.state.visual_search is not None
    release_visual_services(app)


@pytest.mark.parametrize("value", [np.nan, np.inf, -np.inf])
def test_nonfinite_text_scoring_cannot_fall_back_to_a_name(tmp_path, monkeypatch, value):
    visual_app = _mounted_text(tmp_path, monkeypatch)
    visual = visual_app.state.visual_search
    outputs = iter(([value], [0.01]))
    monkeypatch.setattr(visual.encoders, "get", lambda *_: SimpleNamespace(scores=lambda *_: next(outputs)))
    with pytest.raises(ValueError, match="score"):
        visual.search("旋风", frozenset("ab"), 1)
    assert visual.search("旋风", frozenset("ab"), 1)[0]["entries"][0]["id"] == "b"


def test_text_search_rechecks_shared_binding_after_inference(tmp_path, monkeypatch):
    app = _mounted_text(tmp_path, monkeypatch)
    visual = app.state.visual_search

    def scores(*_):
        app.state.catalog_service._sorted_rows[1]["withdrawn"] = True
        return [0.01]

    monkeypatch.setattr(visual.encoders, "get", lambda *_: SimpleNamespace(scores=scores))
    assert visual.search("旋风", frozenset("ab"), 1) == []


@pytest.mark.parametrize("filename", ["manifest.json", "visual-manifest.json", "entries.json", "vectors.npy"])
@pytest.mark.parametrize("during", [False, True])
def test_text_search_refuses_replaced_package_before_and_after_scoring(tmp_path, monkeypatch, filename, during):
    app = _mounted_text(tmp_path, monkeypatch)
    visual = app.state.visual_search
    asset = tmp_path / "eldenring" / filename
    calls = []

    def change():
        if filename == "vectors.npy":  # Windows holds the mapped file open.
            stamp = asset.stat()
            os.utime(asset, ns=(stamp.st_atime_ns, stamp.st_mtime_ns + 2_000_000_000))
        else:
            asset.write_bytes(b'{"new_release":true}')

    def scores(*_):
        calls.append(1)
        if during:
            change()
        return [1]

    monkeypatch.setattr(visual.encoders, "get", lambda *_: SimpleNamespace(scores=scores))
    if not during:
        change()
    with pytest.raises((OSError, ValueError)):
        visual.search("旋风", frozenset("ab"), 1)
    assert len(calls) == int(during)


@pytest.mark.parametrize("source", [False, True])
def test_mapping_withdrawal_cancels_shared_icon_results(tmp_path, source):
    base = _package(tmp_path)
    images = _mapped(tmp_path, base)
    visual = service.VisualSearchService(VisualStore.open(tmp_path, images, "detail2"), images, None)
    ids = frozenset({"other"})
    assert visual.visible(ids) == ids
    (tmp_path / ("eldenring/manifest.json" if source else "second/image-mapping.json")).unlink()
    with pytest.raises((OSError, ValueError)):
        visual.visible(ids)


def test_a_changed_catalogue_type_cannot_lend_text_evidence_to_a_shared_sibling(tmp_path, monkeypatch):
    app = _mounted_text(tmp_path, monkeypatch)
    visual = app.state.visual_search
    types = {"a": ("weapon",), "b": ("skill",)}
    app.state.catalog_service.article_types = types

    def scores(*_):
        types["b"] = ("weapon",)
        return [0.01]

    monkeypatch.setattr(visual.encoders, "get", lambda *_: SimpleNamespace(scores=scores))
    assert visual.search("旋风", frozenset("ab"), 1) == []
    assert visual.visible(frozenset("ab")) == frozenset("a")


def test_rgb_does_not_use_either_indexed_matrix_and_rejects_a_stale_icon_manifest(tmp_path, monkeypatch):
    icons, gallery = _upload(tmp_path)
    icons.enable_upload(tmp_path)
    monkeypatch.setattr(icons.matcher, "match", lambda *_args, **_kwargs: {0: 1.0})
    assert _pixels(icons)
    path = gallery.with_name("vectors.npy")
    stamp = path.stat()
    os.utime(path, ns=(stamp.st_atime_ns, stamp.st_mtime_ns + 2_000_000_000))
    assert _pixels(icons)
    with pytest.raises(ValueError, match="changed"):
        icons.search(entity_id="a", pixels=None, allowed=frozenset("ab"), limit=1)
    with pytest.raises(ValueError, match="changed"):
        icons.visual.search("旋风", frozenset("ab"), 1)
    gallery.with_name("icon-manifest.json").unlink()
    with pytest.raises(OSError):
        _pixels(icons)


@pytest.mark.parametrize("when", ["waiting", "scoring", "names"])
def test_withdrawn_text_search_does_not_load_or_publish_after_detach(tmp_path, monkeypatch, when):
    app = _mounted_text(tmp_path, monkeypatch)
    visual = app.state.visual_search
    calls = []
    names = service.IconNames

    def detach():
        app.state.visual_search = None

    def construct(*args):
        detach()
        return names(*args)

    def scores(*_):
        calls.append("inference")
        if when == "scoring":
            detach()
        return [0.01]

    if when == "waiting":
        detach()
    if when == "names":
        monkeypatch.setattr(service, "IconNames", construct)
    monkeypatch.setattr(visual.encoders, "get", lambda *_: calls.append("load") or SimpleNamespace(scores=scores))
    with pytest.raises(ValueError):
        visual.search("旋风", frozenset("ab"), 1)
    assert calls == ([] if when == "waiting" else ["load", "inference"])
    assert visual._active.names is None


def test_queued_pixel_query_does_not_start_matching_after_release(tmp_path, monkeypatch):
    from fastapi import FastAPI
    from elden_rag.interfaces.visual_setup import release_visual_services

    icons, _ = _upload(tmp_path)
    icons.enable_upload(tmp_path)
    app = FastAPI()
    app.state.icon_search = icons
    app.state.visual_search = None
    waiting = Event()
    resume = Event()
    calls = []

    class Gate:
        def __enter__(self):
            waiting.set()
            assert resume.wait(5)

        def __exit__(self, *_):
            pass

    monkeypatch.setattr(service, "_MATCH_LOCK", Gate())
    monkeypatch.setattr(icons.matcher, "match", lambda *_a, **_kw: calls.append(1) or {})
    with ThreadPoolExecutor(max_workers=1) as pool:
        future = pool.submit(_pixels, icons)
        assert waiting.wait(5)
        release_visual_services(app)
        resume.set()
        with pytest.raises(ValueError):
            future.result(timeout=5)
    assert not calls


@pytest.mark.parametrize("withdraw", ["candidates", "gallery"])
def test_queued_pixels_do_not_outlive_their_gallery_or_candidates(tmp_path, monkeypatch, withdraw):
    from contextlib import contextmanager

    icons, _ = _upload(tmp_path)
    icons.enable_upload(tmp_path)
    calls = []

    @contextmanager
    def gate():
        if withdraw == "gallery":
            icons.enable_upload(tmp_path)
        else:
            icons.visual.images.images.clear()
        yield

    monkeypatch.setattr(service, "_MATCH_LOCK", gate())
    monkeypatch.setattr(service._UploadMatcher, "match", lambda *_a, **_kw: calls.append(1) or {})
    if withdraw == "gallery":
        with pytest.raises(ValueError, match="binding changed"):
            _pixels(icons)
    else:
        assert _pixels(icons) == []
    assert not calls


@pytest.mark.parametrize("withdraw", ["queued", "inference"])
def test_live_text_encoder_stops_at_the_next_work_boundary(tmp_path, monkeypatch, withdraw):
    from contextlib import contextmanager
    from elden_rag.interfaces.visual_setup import release_visual_services
    from elden_rag.retrieval import visual as retrieval

    app = _mounted_text(tmp_path, monkeypatch)
    visual = app.state.visual_search
    calls, refs = [], []

    @contextmanager
    def gate():
        if withdraw == "queued":
            release_visual_services(app)
        yield

    def run(*_):
        calls.append("run")
        release_visual_services(app)
        return [np.ones((1, 768), dtype=np.float32)]

    def load(*_):
        encoder = retrieval.VisualEncoder.__new__(retrieval.VisualEncoder)
        encoder._lock = gate()
        encoder._tokens = SimpleNamespace(encode=lambda _: SimpleNamespace(ids=[1] * 64))
        encoder._session = SimpleNamespace(run=run)
        refs.extend([ref(encoder), ref(visual.store.vectors)])
        return encoder

    monkeypatch.setattr(visual.encoders, "get", load)
    monkeypatch.setattr(retrieval, "matrix_scores", lambda *_: calls.append("rank") or [1])
    with pytest.raises(ValueError, match="released") as caught:
        visual.search("旋风", frozenset("ab"), 1)
    assert calls == ([] if withdraw == "queued" else ["run"])
    assert caught.value.__traceback__ is not None and all(link() is None for link in refs)


def test_pixel_and_entity_sources_are_mutually_exclusive_in_the_service(tmp_path):
    icons, _ = _upload(tmp_path)
    icons.enable_upload(tmp_path)
    with pytest.raises(ValueError):
        icons.search(entity_id="a", pixels=bytes(224 * 224 * 3), allowed=frozenset("ab"), limit=1)


def test_release_drops_arrays_even_when_peer_retains_old_index(tmp_path):
    from fastapi import FastAPI
    from elden_rag.interfaces.visual_setup import release_visual_services

    icons, _ = _upload(tmp_path)
    icons.enable_upload(tmp_path)
    query = bytes((0, 10, 20)) * (224 * 223) + bytes(224 * 3)
    icons.search(entity_id=None, pixels=query, allowed=frozenset("ab"), limit=3)
    arrays = [ref(icons.vectors), ref(icons.visual.store.vectors), ref(icons.matcher._index._gallery)]
    app = FastAPI()
    app.state.icon_search = icons
    app.state.visual_search = None
    app.state.indexed_icon_sources = {"eldenring": (icons, {})}
    peer = app.state.indexed_icon_sources
    release_visual_services(app)
    release_visual_services(app)
    assert peer["eldenring"][0] is icons
    assert all(array() is None for array in arrays)
    for path in tmp_path.rglob("*.npy"):
        path.rename(path.with_suffix(".released"))


def test_retired_peer_index_does_not_pin_catalogue_images_and_encoder_pool(tmp_path):
    from elden_rag.interfaces.visual_setup import release_visual_services

    icons, _ = _upload(tmp_path)
    visual = icons.visual
    refs = [ref(obj) for obj in (visual.images, visual.catalog, visual.encoders)]
    peer = {"eldenring": (icons, {})}
    app = SimpleNamespace(state=SimpleNamespace(icon_search=icons, visual_search=visual,
                                                indexed_icon_sources=peer))
    release_visual_services(app)
    assert peer["eldenring"][0] is icons
    assert all(link() is None for link in refs)
    assert not visual.entries and not visual._bound_images
    assert not icons._primary and not icons._variants


def test_closing_icons_while_enabling_upload_cannot_publish_a_new_matcher(tmp_path, monkeypatch):
    icons, _ = _upload(tmp_path)
    original = service._UploadMatcher

    def prepare(*args):
        matcher = original(*args)
        icons.close()
        return matcher

    monkeypatch.setattr(service, "_UploadMatcher", prepare)
    with pytest.raises(ValueError, match="released"):
        icons.enable_upload(tmp_path)
    assert icons.matcher is None
    assert icons.visual.store is not None


def test_superseded_gallery_cannot_overwrite_a_newer_upload_binding(tmp_path, monkeypatch):
    icons, _ = _upload(tmp_path)
    original = service._UploadMatcher
    installed = []

    def prepare(*args):
        matcher = original(*args)
        monkeypatch.setattr(service, "_UploadMatcher", original)
        icons.enable_upload(tmp_path)
        installed.append(icons.matcher)
        return matcher

    monkeypatch.setattr(service, "_UploadMatcher", prepare)
    with pytest.raises(ValueError, match="binding changed"):
        icons.enable_upload(tmp_path)
    assert icons.matcher is installed[0]
    assert _pixels(icons) == []


@pytest.mark.parametrize("stage", ["gallery", "matching"])
def test_failed_pixel_work_does_not_own_the_retired_maps(tmp_path, monkeypatch, stage):
    icons, _ = _upload(tmp_path)
    icons.enable_upload(tmp_path)
    refs = [ref(icons.matcher), ref(icons.visual.store.vectors)]

    def fail(gallery):
        refs.append(ref(gallery))
        raise RuntimeError("pixel work failed")

    def score(index, *_args, **_kwargs):
        fail(index._gallery)

    if stage == "gallery":
        monkeypatch.setattr(service, "IconMatcher", fail)
    else:
        monkeypatch.setattr(service.IconMatcher, "match", score)
    with pytest.raises(RuntimeError, match="pixel work failed") as caught:
        _pixels(icons)
    icons.close()
    icons.visual.close()
    assert caught.value.__traceback__ is not None and len(refs) == 3
    assert all(link() is None for link in refs)


@pytest.mark.parametrize("stage", ["loading", "inference", "scoring"])
def test_failed_text_work_does_not_own_the_retired_session(tmp_path, monkeypatch, stage):
    from elden_rag.interfaces.visual_setup import release_visual_services
    from elden_rag.retrieval import visual as retrieval

    app = _mounted_text(tmp_path, monkeypatch)
    visual = app.state.visual_search
    pool = visual.encoders
    refs = [ref(visual.store.vectors)]

    def fail(*_args):
        raise RuntimeError("numeric work failed")

    class Session:
        def run(self, *_args):
            if stage == "inference":
                fail()
            return [np.eye(1, 768, dtype=np.float32)]

    class Tower(retrieval.VisualEncoder):
        def __init__(self, *_args):
            self._session = Session()
            refs.extend((ref(self), ref(self._session)))
            if stage == "loading":
                fail()
            self._tokens = SimpleNamespace(encode=lambda _: SimpleNamespace(ids=[1] * 64))
            self._lock = retrieval.VisualWorkLock()

    monkeypatch.setattr(service, "VisualEncoder", Tower)
    monkeypatch.setattr(retrieval, "matrix_scores", fail)
    with pytest.raises(RuntimeError, match="numeric work failed") as caught:
        visual.search("旋风", frozenset("ab"), 1)
    release_visual_services(app)
    pool.clear()
    assert caught.value.__traceback__ is not None and len(refs) == 3
    assert all(link() is None for link in refs)


def test_retaining_cancelled_upload_error_does_not_pin_gallery_or_vector_maps(tmp_path, monkeypatch):
    from elden_rag.interfaces.visual_setup import release_visual_services

    icons, _ = _upload(tmp_path)
    icons.enable_upload(tmp_path)
    app = SimpleNamespace(state=SimpleNamespace(icon_search=icons))
    refs = [ref(icons.vectors), ref(icons.visual.store.vectors), ref(icons.matcher)]
    original = service.IconMatcher.match

    def match(index, *args, **kwargs):
        scores = original(index, *args, **kwargs)
        refs.append(ref(index._gallery))
        release_visual_services(app)
        return scores

    monkeypatch.setattr(service.IconMatcher, "match", match)
    with pytest.raises(ValueError, match="released") as caught:
        _pixels(icons)
    assert caught.value.__traceback__ is not None and len(refs) == 4
    assert all(link() is None for link in refs)


@pytest.mark.parametrize("stage", ["initialization", "inference"])
def test_retaining_withdrawn_text_error_does_not_pin_the_encoder(tmp_path, monkeypatch, stage):
    from elden_rag.interfaces.visual_setup import release_visual_services

    app = _mounted_text(tmp_path, monkeypatch)
    visual = app.state.visual_search
    pool = visual.encoders
    refs = []

    class Session:
        def __init__(self, *_):
            refs.append(ref(self))
            if stage == "initialization":
                release_visual_services(app)

        def scores(self, *_):
            release_visual_services(app)
            return [0.01]

    monkeypatch.setattr(service, "VisualEncoder", Session)
    with pytest.raises(ValueError, match="released") as caught:
        visual.search("旋风", frozenset("ab"), 1)
    pool.clear()
    assert caught.value.__traceback__ is not None
    assert len(refs) == 1 and refs[0]() is None


@pytest.mark.parametrize("mask", range(8))
def test_visual_release_attempts_independent_owners_and_preserves_failures(mask):
    from asyncio import CancelledError
    from unittest.mock import Mock
    from elden_rag.interfaces.visual_setup import release_visual_services

    icons = Mock(spec=service.IconSearchService)
    icons.visual = Mock(spec=service.VisualSearchService)
    visual = Mock(spec=service.VisualSearchService)
    state = SimpleNamespace(icon_search=icons, visual_search=visual, indexed_icon_sources={"old": (icons, {})})
    app = SimpleNamespace(state=state)
    original = ValueError("previous failure")
    failures = [OSError("gallery"), CancelledError("embedded"), RuntimeError("text")]
    failures[0].__cause__ = original
    called = []

    def close(index):
        assert state.icon_search is state.visual_search is None and not state.indexed_icon_sources
        called.append(index)
        if mask & (1 << index):
            raise failures[index]

    for i, owner in enumerate((icons, icons.visual, visual)):
        owner.close.side_effect = lambda i=i: close(i)
    errors = [failure for i, failure in enumerate(failures) if mask & (1 << i)]
    if errors:
        with pytest.raises(type(errors[0])) as caught:
            release_visual_services(app)
        assert caught.value is errors[0]
        if len(errors) > 1:
            secondary = ([original] if mask & 1 else []) + errors[1:]
            assert isinstance(caught.value.__cause__, BaseExceptionGroup)
            assert list(caught.value.__cause__.exceptions) == secondary
    else:
        release_visual_services(app)
    release_visual_services(app)
    assert called == [0, 1, 2]


@pytest.mark.parametrize("text_enabled", [False, True])
@pytest.mark.parametrize("fail_icon", [False, True])
def test_visual_release_closes_shared_store_once_even_if_icon_close_fails(
    tmp_path, monkeypatch, text_enabled, fail_icon,
):
    from unittest.mock import Mock
    from elden_rag.interfaces.visual_setup import release_visual_services

    icons, _ = _upload(tmp_path)
    text = icons.visual
    close = Mock(wraps=text.close)
    monkeypatch.setattr(text, "close", close)
    app = SimpleNamespace(state=SimpleNamespace(icon_search=icons, visual_search=text if text_enabled else None))
    if fail_icon:
        monkeypatch.setattr(icons, "close", Mock(side_effect=OSError("icon close")))
        with pytest.raises(OSError, match="icon close"):
            release_visual_services(app)
    else:
        release_visual_services(app)
    release_visual_services(app)
    close.assert_called_once_with()
    with pytest.raises(ValueError, match="released"):
        _ = text.store


def test_failed_upload_replacement_detaches_previous_matcher(tmp_path):
    icons, _ = _upload(tmp_path)
    icons.enable_upload(tmp_path)
    with pytest.raises(FileNotFoundError):
        icons.enable_upload(tmp_path / "gone")
    assert icons.matcher is None
    assert icons.search(entity_id="a", pixels=None, allowed=frozenset("ab"), limit=1) == []


@pytest.mark.parametrize("mode", ["both", "text", "icons", "disabled"])
@pytest.mark.parametrize("change", ["detach", "borrow", "reinstall", "replace_embedded"])
def test_shutdown_uses_mounted_visual_owners_instead_of_mutable_state(tmp_path, monkeypatch, mode, change):
    from fastapi import FastAPI
    from unittest.mock import Mock
    from elden_rag.interfaces.visual_setup import install_visual_services, release_visual_services

    app = FastAPI()
    state = app.state
    state.dataset_id = "eldenring"
    state.catalog_service = SimpleNamespace(build_id="detail")
    state.entry_images, _ = _encoder_files(tmp_path)
    root = tmp_path / "eldenring"
    manifest = VisualStore.open(tmp_path, state.entry_images, "detail").manifest
    icon_manifest = IconManifest(
        schema_version=2, build=manifest.build, model=manifest.model, revision=manifest.revision,
        preprocessing="charcoal-34-bilinear-224-v1", entries_sha256=manifest.entries_sha256,
        vectors_sha256=manifest.vectors_sha256, gallery_sha256="a" * 64, threshold=0.8,
    )
    (root / "icon-manifest.json").write_text(icon_manifest.model_dump_json())
    for key in ("VISUAL_ENCODER_LAYOUT_SHA256", "ICON_GALLERY_ROOT", "VISUAL_ENCODER_ROOT", "ICON_ROOT"):
        monkeypatch.delenv("ELDEN_RAG_" + key, raising=False)
    monkeypatch.setenv("ELDEN_RAG_VISUAL_ROOT", str(tmp_path))
    if mode in {"text", "both"}:
        monkeypatch.setenv("ELDEN_RAG_VISUAL_ENCODER_ROOT", str(tmp_path))
    if mode in {"icons", "both"}:
        monkeypatch.setenv("ELDEN_RAG_ICON_ROOT", str(tmp_path))
    pool = service.VisualEncoderPool()
    monkeypatch.setattr(pool, "clear", Mock())
    install_visual_services(app, encoders=pool)
    icons = state.icon_search
    text = state.visual_search
    assert bool(icons) == (mode in {"icons", "both"})
    assert bool(text) == (mode in {"text", "both"})
    original = text or (icons.visual if icons else None)
    arrays = [ref(original.store.vectors)] if original else []
    if icons:
        arrays.append(ref(icons.vectors))
    replacement = Mock(spec=service.IconSearchService)
    borrowed = Mock(spec=service.VisualSearchService)
    replacement.visual = borrowed
    state.icon_search = replacement if change == "borrow" else None
    state.visual_search = borrowed if change == "borrow" else None
    if change == "replace_embedded" and icons:
        state.icon_search = icons
        icons.visual = borrowed
    if change == "reinstall":
        monkeypatch.delenv("ELDEN_RAG_VISUAL_ROOT")
        install_visual_services(app, encoders=pool)
    release_visual_services(app)
    state.icon_search = replacement
    state.visual_search = borrowed
    release_visual_services(app)
    assert state.icon_search is state.visual_search is None
    assert not state.indexed_icon_sources
    replacement.close.assert_not_called()
    borrowed.close.assert_not_called()
    pool.clear.assert_not_called()
    assert all(array() is None for array in arrays)


def test_gallery_replacement_during_index_build_is_never_published(tmp_path, monkeypatch):
    icons, path = _upload(tmp_path)
    icons.enable_upload(tmp_path)
    original = service.IconMatcher

    def replace(gallery):
        index = original(gallery)
        stamp = path.stat()
        os.utime(path, ns=(stamp.st_atime_ns, stamp.st_mtime_ns + 10**9))
        return index

    with monkeypatch.context() as patch:
        patch.setattr(service, "IconMatcher", replace)
        with pytest.raises(ValueError, match="changed"):
            _pixels(icons)
    assert icons.matcher._index is None
    assert _pixels(icons) == []


def test_model_reload_failure_releases_the_obsolete_session_and_can_retry(tmp_path, monkeypatch):
    _, manifest = _encoder_files(tmp_path)
    pool = service.VisualEncoderPool()

    class Session:
        pass

    monkeypatch.setattr(service, "VisualEncoder", lambda *_: Session())
    previous = ref(pool.get(tmp_path, manifest))
    model = tmp_path / "int8.onnx"
    stamp = model.stat()
    os.utime(model, ns=(stamp.st_atime_ns, stamp.st_mtime_ns + 10**9))

    def fail(*_):
        assert previous() is None
        raise ValueError("load failed")

    with monkeypatch.context() as patch:
        patch.setattr(service, "VisualEncoder", fail)
        with pytest.raises(ValueError, match="load failed"):
            pool.get(tmp_path, manifest)
    assert pool._encoder is pool._binding is None
    assert isinstance(pool.get(tmp_path, manifest), Session)


@pytest.mark.parametrize("color", [bytes(3), b"\x14\x22\x33", b"\xff" * 3])
def test_uniform_crop_rejects_without_building_an_index_but_still_checks_the_gallery(tmp_path, color):
    icons, path = _upload(tmp_path)
    icons.enable_upload(tmp_path)
    pixels = color * (224 * 224)

    def blank():
        return icons.search(entity_id=None, pixels=pixels, allowed=frozenset("ab"), limit=3)

    assert blank() == []
    assert icons.matcher._index is None
    original = path.read_bytes()
    path.write_bytes(b"broken")
    with pytest.raises(ValueError, match="digest mismatch"):
        blank()
    path.write_bytes(original)
    assert blank() == []
    assert icons.matcher._index is None
    assert _pixels(icons) == []
    assert icons.matcher._index is not None


def test_warm_upload_revalidates_changed_gallery_and_recovers(tmp_path, monkeypatch):
    icons, path = _upload(tmp_path)
    icons.enable_upload(tmp_path)
    assert _pixels(icons) == []
    previous = ref(icons.matcher._index)
    stamp = path.stat()
    os.utime(path, ns=(stamp.st_atime_ns, stamp.st_mtime_ns + 10**9))
    with monkeypatch.context() as patch:
        def reject(*_args):
            raise ValueError("test verification failure")

        patch.setattr(visual_store, "file_digest", reject)
        with pytest.raises(ValueError, match="test verification failure"):
            _pixels(icons)
    assert previous() is None and icons.matcher._index is None
    assert _pixels(icons) == []
    assert icons.matcher._index is not None


@pytest.mark.parametrize("stage", ["names", "thumbnail"])
def test_final_name_withdrawal_does_not_promote_an_unmatched_sibling(tmp_path, monkeypatch, stage):
    app = _mounted_text(tmp_path, monkeypatch)
    visual = app.state.visual_search
    row = app.state.catalog_service._sorted_rows[1]
    monkeypatch.setattr(visual.encoders, "get", lambda *_: SimpleNamespace(scores=lambda *_: [0.01]))
    target, method = (visual.names, "search") if stage == "names" else (visual.images, "thumbnail_path")
    original = getattr(target, method)

    def withdraw(*args):
        result = original(*args)
        row["withdrawn"] = True
        return result

    monkeypatch.setattr(target, method, withdraw)
    assert visual.search("旋风", frozenset("ab"), 1) == []
    assert row["withdrawn"]


@pytest.mark.parametrize("change", ["retry", "disabled", "failed", "file"])
def test_upload_gallery_must_survive_candidate_assembly(tmp_path, monkeypatch, change):
    icons, path = _upload(tmp_path)
    icons.enable_upload(tmp_path)
    original = icons.visual.cards

    def replace(*args):
        cards = original(*args)
        assert cards
        if change == "retry":
            icons.enable_upload(tmp_path)
        elif change == "disabled":
            icons.matcher = None
        elif change == "failed":
            with pytest.raises((OSError, ValueError)):
                icons.enable_upload(tmp_path / "missing")
        else:
            stamp = path.stat()
            os.utime(path, ns=(stamp.st_atime_ns, stamp.st_mtime_ns + 10**9))
        return cards

    with monkeypatch.context() as patch:
        patch.setattr(icons.matcher, "match", lambda *_args, **_kwargs: {0: 1.0})
        patch.setattr(icons.visual, "cards", replace)
        with pytest.raises(ValueError, match="changed"):
            _pixels(icons)
    icons.enable_upload(tmp_path)
    assert _pixels(icons) == []


def test_reinstall_without_images_disables_previous_text_service(tmp_path, monkeypatch):
    from elden_rag.interfaces.visual_setup import install_visual_services

    app = _mounted_text(tmp_path, monkeypatch)
    previous = app.state.visual_search
    calls = []
    monkeypatch.setattr(previous.encoders, "get", lambda *_: calls.append(1) or SimpleNamespace(scores=lambda *_: [1]))
    monkeypatch.delenv("ELDEN_RAG_VISUAL_ROOT")
    install_visual_services(app)
    assert app.state.visual_search is None
    with pytest.raises(ValueError):
        previous.search("旋风", frozenset("ab"), 1)
    assert not calls


@pytest.mark.parametrize("stage", ["waiting", "initializing"])
def test_cancelled_text_query_never_publishes_a_session(tmp_path, monkeypatch, stage):
    from elden_rag.interfaces.visual_setup import release_visual_services

    app = _mounted_text(tmp_path, monkeypatch)
    visual = app.state.visual_search
    pool = visual.encoders
    ready, resume = Event(), Event()
    calls = []

    def pause():
        ready.set()
        assert resume.wait(5)

    class Gate:
        def __enter__(self):
            pause()

        def __exit__(self, *_):
            pass

    def create(*_):
        calls.append("init")
        if stage == "initializing":
            pause()
        return SimpleNamespace(scores=lambda *_: calls.append("inference") or [1])

    if stage == "waiting":
        monkeypatch.setattr(pool, "_lock", Gate())
    monkeypatch.setattr(service, "VisualEncoder", create)
    with ThreadPoolExecutor(max_workers=1) as workers:
        future = workers.submit(visual.search, "旋风", frozenset("ab"), 1)
        assert ready.wait(5)
        release_visual_services(app)
        resume.set()
        with pytest.raises(ValueError):
            future.result(timeout=5)
    assert calls == (["init"] if stage == "initializing" else [])
    assert pool._encoder is pool._binding is None


@pytest.mark.parametrize(("size", "blocks"), [
    (1, [1]), (256, [256]), (257, [240, 17]), (513, [256, 240, 17]), (518, [256, 256, 6]),
])
def test_visual_encoder_contracts_float16_rows_in_bounded_blocks(size, blocks):
    from threading import Lock
    from elden_rag.retrieval.visual import VisualEncoder

    rng = np.random.default_rng(16)
    vectors = rng.normal(size=(size, 768)).astype(np.float16)
    embedding = rng.normal(size=768).astype(np.float32)
    calls = []

    class Rows(np.ndarray):
        def __matmul__(self, vector):
            calls.append(len(self))
            return np.asarray(self) @ vector

    encoder = VisualEncoder.__new__(VisualEncoder)
    encoder._tokens = SimpleNamespace(encode=lambda _: SimpleNamespace(ids=[1] * 64))
    encoder._session = SimpleNamespace(run=lambda *_: [embedding[None]])
    encoder._lock = Lock()
    actual = encoder.scores("silver sword", vectors.view(Rows))
    assert actual == (vectors @ embedding).tolist()
    assert calls == blocks
