from concurrent.futures import ThreadPoolExecutor
from hashlib import sha256
import json
from pathlib import Path
from types import SimpleNamespace

import numpy as np
import pytest

from elden_rag.application import visual_search_service as service
from elden_rag.domain.multimodal import VisualBuild
from elden_rag.retrieval.visual import IconNames, rank_icons
from elden_rag.storage.entry_images import EntryImageStore
from elden_rag.storage.visual_store import IconManifest, VisualEntry, VisualManifest, VisualStore


def _package(root: Path) -> EntryImageStore:
    version = "ei-" + "a" * 16
    folder = root / "eldenring"
    folder.mkdir()
    image = {}
    for kind, size in (("detail", 1024), ("thumb", 160)):
        path = folder / version / kind / "00001.webp"
        path.parent.mkdir(parents=True)
        path.write_bytes(kind.encode())
        image["thumbnail" if kind == "thumb" else kind] = {
            "url": f"/media/entry-images/{version}/{kind}/00001.webp", "width": size, "height": size,
        }
    (folder / "manifest.json").write_text(json.dumps({
        "schema_version": 1, "asset_version": version, "rag_build_id": "rag",
        "detail_build_ids": ["detail"], "entries": {"a": image, "b": image},
    }))
    images = EntryImageStore(folder, rag_build_id="rag")
    rows = [
        dict(asset_sha256=sha256(b"detail").hexdigest(), name=name, entity_id=key, entity_type=kind)
        for key, name, kind in (("a", "石像鬼剑", "weapon"), ("b", "旋风", "skill"))
    ]
    (folder / "entries.json").write_text(json.dumps(rows))
    np.save(folder / "vectors.npy", np.eye(1, 768, dtype=np.float16))
    manifest = VisualManifest(
        schema_version=1, build=VisualBuild(
            dataset_id="eldenring", rag_build_id="rag", detail_build_id="detail",
            image_manifest_sha256=images.manifest_sha256,
        ), model="google/siglip2-base-patch16-224", revision="abc",
        preprocessing="black-premultiplied-bilinear-224-v1",
        encoder_sha256="a" * 64, tokenizer_sha256="b" * 64,
        vectors_sha256=sha256((folder / "vectors.npy").read_bytes()).hexdigest(),
        entries_sha256=sha256((folder / "entries.json").read_bytes()).hexdigest(),
        threshold=0.1, strong_threshold=0.2,
    )
    (folder / "visual-manifest.json").write_text(manifest.model_dump_json())
    return images


def test_icon_name_and_visible_siblings(tmp_path, monkeypatch):
    images = _package(tmp_path)
    store = VisualStore.open(tmp_path, images, "detail")
    visual = service.VisualSearchService(store, images, tmp_path)
    assert visual.search("旋风", frozenset(), 1) == []
    encoder = SimpleNamespace(scores=lambda q, matrix, check_current: [0.01])
    monkeypatch.setattr(visual.encoders, "get", lambda *args: encoder)
    cards = visual.search("旋风", frozenset("ab"), 1)
    assert len(cards) == 1 and cards[0]["match"] == "strong"
    assert [item["id"] for item in cards[0]["entries"]] == ["b", "a"]
    assert visual.search("旋风", frozenset("a"), 1) == []


def _encoder_files(root: Path):
    images = _package(root)
    ids = {}
    for key, name in (("encoder_sha256", "int8.onnx"), ("tokenizer_sha256", "tokens.json")):
        (root / name).write_bytes(name.encode())
        ids[key] = sha256(name.encode()).hexdigest()
    manifest = root / "eldenring/visual-manifest.json"
    data = VisualManifest.model_validate_json(manifest.read_bytes()).model_copy(update=ids)
    manifest.write_text(data.model_dump_json())
    return images, data


def test_tower_files_verified_once_per_app_and_loaded_once_per_first_request(tmp_path, monkeypatch):
    from elden_rag.storage import visual_store

    _, manifest = _encoder_files(tmp_path)
    digests = []
    actual = visual_store.file_digest
    calls = []

    def track(stream, algorithm):
        digests.append(Path(stream.name).name)
        return actual(stream, algorithm)

    def encoder(model, tokens):
        calls.append((model, tokens))
        return object()

    monkeypatch.setattr(visual_store, "file_digest", track)
    monkeypatch.setattr(service, "VisualEncoder", encoder)
    pool = service.VisualEncoderPool()
    for _ in range(3):
        pool.verify(tmp_path, manifest)
    assert digests == ["int8.onnx", "tokens.json"] and not calls
    with ThreadPoolExecutor(max_workers=4) as threads:
        models = list(threads.map(lambda _: pool.get(tmp_path, manifest), range(12)))
    assert len(calls) == 1 and len({id(model) for model in models}) == 1 and len(digests) == 2
    other = service.VisualEncoderPool()
    assert other.get(tmp_path, manifest) is not models[0] and len(digests) == 4
    pool.clear()
    assert pool.get(tmp_path, manifest) is not models[0] and len(digests) == 6


@pytest.mark.parametrize("filename", ["int8.onnx", "tokens.json"])
def test_tower_same_path_replacement_is_verified_again(tmp_path, monkeypatch, filename):
    _, manifest = _encoder_files(tmp_path)
    pool = service.VisualEncoderPool()
    monkeypatch.setattr(service, "VisualEncoder", lambda *args: object())
    first = pool.get(tmp_path, manifest)
    with pytest.raises(ValueError, match="digest"):
        pool.get(tmp_path, manifest.model_copy(update={"encoder_sha256": "c" * 64}))
    target = tmp_path / filename
    replacement = tmp_path / "replacement"
    replacement.write_bytes(b"x" * len(filename))
    replacement.replace(target)
    with pytest.raises(ValueError, match="digest"):
        pool.get(tmp_path, manifest)
    target.write_bytes(filename.encode())
    assert pool.get(tmp_path, manifest) is not first


@pytest.mark.parametrize("name", ["int8.onnx", "tokens.json", "tokens.u8", "encoder-layout.json"])
@pytest.mark.parametrize("stage", ["before", "queued", "inference", "cards"])
def test_changed_tower_retires_the_session_and_can_recover(tmp_path, monkeypatch, name, stage):
    from weakref import ref

    images, manifest = _encoder_files(tmp_path)
    pin = _external_layout(tmp_path, manifest, monkeypatch) if name in ("tokens.u8", "encoder-layout.json") else None
    pool = service.VisualEncoderPool(layout_sha256=pin)
    visual = service.VisualSearchService(VisualStore.open(tmp_path, images, "detail"), images, tmp_path, encoders=pool)
    file = tmp_path / name
    original = file.read_bytes()
    sessions, runs = [], []

    def change():
        replacement = tmp_path / "replacement"
        replacement.write_bytes(b"x" * len(original))
        replacement.replace(file)

    class Session:
        def __init__(self, *_):
            sessions.append(ref(self))

        def scores(self, _query, _vectors, check_current):
            if stage == "queued":
                change()
            check_current()
            runs.append(1)
            if stage == "inference":
                change()
            check_current()
            return [0.01]

    def assemble(*args):
        cards = original_cards(*args)
        change()
        return cards

    monkeypatch.setattr(service, "VisualEncoder", Session)
    pool.get(tmp_path, manifest)
    # Another library's mismatched manifest cannot evict a healthy shared session.
    with pytest.raises(ValueError):
        pool.get(tmp_path, manifest.model_copy(update={"tokenizer_sha256": "c" * 64}))
    assert sessions[0]() is not None
    original_cards = visual.cards
    with monkeypatch.context() as patch:
        if stage == "before":
            change()
        if stage == "cards":
            patch.setattr(visual, "cards", assemble)
        with pytest.raises(ValueError):
            visual.search("旋风", frozenset("ab"), 1)
    assert len(runs) == int(stage in ("inference", "cards"))
    assert pool._encoder is pool._binding is sessions[0]() is None
    stage = "restored"
    file.write_bytes(original)
    assert visual.search("旋风", frozenset("ab"), 1)[0]["entries"][0]["id"] == "b"
    assert len(sessions) == 2


@pytest.mark.parametrize("fault", ["zero", "integer", "complex", "nan", "width", "empty", "batch", "missing"])
def test_invalid_visual_output_cannot_become_an_exact_name_hit(tmp_path, monkeypatch, fault):
    from threading import Lock
    from elden_rag.retrieval.visual import VisualEncoder

    images = _package(tmp_path)
    visual = service.VisualSearchService(VisualStore.open(tmp_path, images, "detail"), images, tmp_path)
    encoder = VisualEncoder.__new__(VisualEncoder)
    encoder._lock = Lock()
    encoder._tokens = SimpleNamespace(encode=lambda _: SimpleNamespace(ids=[1] * 64))
    valid = np.eye(1, 768, dtype=np.float32)
    invalid = {
        "zero": [np.zeros_like(valid)], "integer": [valid.astype(np.int32)],
        "complex": [valid.astype(np.complex64)], "nan": [valid * np.nan], "width": [valid[:, :-1]],
        "empty": [valid[:0]], "batch": [np.repeat(valid, 2, axis=0)], "missing": [],
    }[fault]
    encoder._session = SimpleNamespace(run=lambda *_: invalid)
    monkeypatch.setattr(visual.encoders, "get", lambda *_: encoder)
    with pytest.raises(ValueError, match="embedding"):
        visual.search("旋风", frozenset("ab"), 1)
    encoder._session.run = lambda *_: [valid]
    assert visual.search("旋风", frozenset("ab"), 1)[0]["entries"][0]["id"] == "b"


def test_model_replacement_during_initialization_cannot_publish_a_session(tmp_path, monkeypatch):
    _, manifest = _encoder_files(tmp_path)
    pool = service.VisualEncoderPool()

    def replace(model, tokens):
        model.write_bytes(b"different file")
        return object()

    monkeypatch.setattr(service, "VisualEncoder", replace)
    with pytest.raises(ValueError, match="digest"):
        pool.get(tmp_path, manifest)
    assert pool._encoder is None


def _external_layout(folder, manifest, monkeypatch, **overrides):
    from elden_rag.storage import visual_encoder

    graph, table = b"external graph", b"tokens"
    monkeypatch.setattr(visual_encoder, "_TABLE_BYTES", len(table))
    (folder / "int8.onnx").write_bytes(graph)
    (folder / "tokens.u8").write_bytes(table)
    data = {
        "schema": "m1-external-token-v1", "source_sha256": manifest.encoder_sha256,
        "tokenizer_sha256": manifest.tokenizer_sha256, "graph_sha256": sha256(graph).hexdigest(),
        "table_sha256": sha256(table).hexdigest(), **overrides,
    }
    raw = json.dumps(data).encode()
    (folder / "encoder-layout.json").write_bytes(raw)
    return sha256(raw).hexdigest()


def test_external_layout_shares_exactly_one_lazy_encoder_and_checks_each_catalog(tmp_path, monkeypatch):
    _, manifest = _encoder_files(tmp_path)
    pin = _external_layout(tmp_path, manifest, monkeypatch)
    loaded = []
    monkeypatch.setattr(service, "VisualEncoder", lambda *args: loaded.append(args) or object())
    pool = service.VisualEncoderPool(layout_sha256=pin)
    for _ in range(3):
        pool.verify(tmp_path, manifest)
    assert not loaded
    with ThreadPoolExecutor(max_workers=4) as threads:
        towers = list(threads.map(lambda _: pool.get(tmp_path, manifest), range(8)))
    assert len(set(towers)) == 1
    assert loaded == [(tmp_path / "int8.onnx", tmp_path / "tokens.json")]
    for key in ("encoder_sha256", "tokenizer_sha256"):
        with pytest.raises(ValueError):
            pool.get(tmp_path, manifest.model_copy(update={key: "b" * 64}))
    with pytest.raises(ValueError):
        service.VisualEncoderPool().get(tmp_path, manifest)
    with pytest.raises(ValueError):
        service.VisualEncoderPool(layout_sha256="").get(tmp_path, manifest)
    assert len(loaded) == 1


@pytest.mark.parametrize("override", [
    {"schema": "unknown"}, {"extra": ""}, {"source_sha256": "e" * 64},
    {"tokenizer_sha256": "d" * 64}, {"graph_sha256": "e" * 64}, {"table_sha256": "b" * 64},
    {"graph_sha256": "f" * 65}, {"table_sha256": ["invalid"]},
])
def test_external_layout_rejects_invalid_or_mismatched_metadata(tmp_path, monkeypatch, override):
    _, manifest = _encoder_files(tmp_path)
    pin = _external_layout(tmp_path, manifest, monkeypatch, **override)
    with pytest.raises(ValueError):
        service.VisualEncoderPool(layout_sha256=pin).verify(tmp_path, manifest)


@pytest.mark.parametrize("fault", ["duplicate", "oversize", "wrong_pin", "wrong_table_size", "missing_table"])
def test_external_tower_needs_a_bounded_pinned_layout_and_full_table(tmp_path, monkeypatch, fault):
    _, manifest = _encoder_files(tmp_path)
    pin = _external_layout(tmp_path, manifest, monkeypatch)
    target = tmp_path / "encoder-layout.json"
    if fault in {"duplicate", "oversize"}:
        raw = target.read_bytes()
        raw = b'{"schema":"m1-external-token-v1",' + raw[1:] if fault == "duplicate" else raw + b" " * 4096
        target.write_bytes(raw)
        pin = sha256(raw).hexdigest()
    elif fault == "wrong_pin":
        pin = "f" * 64
    elif fault == "missing_table":
        (tmp_path / "tokens.u8").unlink()
    else:
        from elden_rag.storage import visual_encoder
        monkeypatch.setattr(visual_encoder, "_TABLE_BYTES", 7)
    with pytest.raises((OSError, ValueError)):
        service.VisualEncoderPool(layout_sha256=pin).verify(tmp_path, manifest)


@pytest.mark.parametrize("name", ["encoder-layout.json", "int8.onnx", "tokens.u8", "tokens.json"])
def test_external_files_replaced_during_loading_cannot_publish_the_model(tmp_path, monkeypatch, name):
    _, manifest = _encoder_files(tmp_path)
    pool = service.VisualEncoderPool(layout_sha256=_external_layout(tmp_path, manifest, monkeypatch))

    def replace(*_args):
        path = tmp_path / name
        other = tmp_path / "replacement"
        other.write_bytes(b"x" * path.stat().st_size)
        other.replace(path)
        return object()

    monkeypatch.setattr(service, "VisualEncoder", replace)
    with pytest.raises(ValueError):
        pool.get(tmp_path, manifest)
    assert pool._encoder is None


@pytest.mark.parametrize("problem", ["no_setting", "missing", "corrupt", "none", "external", "bad_layout", "bad_table"])
def test_model_fault_disables_only_text_search(tmp_path, monkeypatch, problem):
    from fastapi import FastAPI
    from elden_rag.interfaces.catalog_routes import install_catalog_routes
    from elden_rag.interfaces.datasets import _dataset_capabilities

    images, manifest = _encoder_files(tmp_path)
    folder = tmp_path / "eldenring"
    np.save(folder / "gallery.npy", np.zeros((1, 32, 32, 4), dtype=np.uint8))
    icons = IconManifest(
        schema_version=2, build=manifest.build, model=manifest.model, revision=manifest.revision,
        preprocessing="charcoal-34-bilinear-224-v1", entries_sha256=manifest.entries_sha256,
        vectors_sha256=manifest.vectors_sha256, gallery_sha256=sha256((folder / "gallery.npy").read_bytes()).hexdigest(),
        threshold=0.8,
    )
    (folder / "icon-manifest.json").write_text(icons.model_dump_json())
    for setting in ("VISUAL_ROOT", "VISUAL_ENCODER_ROOT", "ICON_ROOT", "ICON_GALLERY_ROOT"):
        monkeypatch.setenv("ELDEN_RAG_" + setting, str(tmp_path))
    monkeypatch.delenv("ELDEN_RAG_VISUAL_ENCODER_LAYOUT_SHA256", raising=False)
    if problem in {"external", "bad_layout", "bad_table"}:
        pin = _external_layout(tmp_path, manifest, monkeypatch)
        monkeypatch.setenv("ELDEN_RAG_VISUAL_ENCODER_LAYOUT_SHA256", "x" if problem == "bad_layout" else pin)
        if problem == "bad_table":
            (tmp_path / "tokens.u8").write_bytes(b"broken")
    if problem == "no_setting":
        monkeypatch.delenv("ELDEN_RAG_VISUAL_ENCODER_ROOT")
    elif problem == "missing":
        (tmp_path / "int8.onnx").unlink()
    elif problem == "corrupt":
        (tmp_path / "tokens.json").write_bytes(b"other")
    app = FastAPI()
    app.state.dataset_id = "eldenring"
    app.state.entry_images = images
    app.state.catalog_service = SimpleNamespace(build_id="detail")
    monkeypatch.setattr(service, "VisualEncoder", lambda *args: pytest.fail("tower initialization was not lazy"))
    install_catalog_routes(app)
    caps = _dataset_capabilities(app)
    assert caps.get("visual_search", False) is (problem in {"none", "external"})
    if problem == "external":
        assert app.state.visual_search.encoders.layout_sha256 == pin
    assert caps.get("similar_icons") and caps.get("icon_search")


@pytest.mark.parametrize("change", ["detail", "mapping", "entries.json", "vectors.npy", "image"])
def test_incompatible_package_is_rejected(tmp_path, change):
    images = _package(tmp_path)
    if change == "mapping":
        images.mapping_sha256 = "f" * 64
    elif change == "image":
        images.detail_path(images.images["a"]).write_bytes(b"other icon")
    elif change.endswith((".json", ".npy")):
        (tmp_path / "eldenring" / change).write_bytes(b"other")
    with pytest.raises(ValueError):
        VisualStore.open(tmp_path, images, "other" if change == "detail" else "detail")


def test_family_and_alias_evidence_survive_rejection_but_fragments_do_not():
    names = IconNames([
        ("a", "1", "石像鬼大剑", ("Stone Blade",)),
        ("b", "2", "石像鬼戟", ()),
        ("c", "3", "黄金大剑", ()),
    ])
    def ranked(query):
        return rank_icons(dict(a=0.0, b=0.01, c=0.02), names.search(query, frozenset("123")),
                          threshold=0.1, strong_threshold=0.2)

    assert [row[0] for row in ranked("石像鬼的那把大剑")] == ["a", "b"]
    assert ranked("STONE BLADE")[0] == ("a", "1", True)
    assert ranked("黄金圆环") == []


@pytest.mark.parametrize("query", ["金色手镯", "silver bracelet", "一个带银环的手镯"])
def test_appearance_words_cannot_override_visual_ranking(query):
    names = IconNames([
        ("a", "1", "金色盔甲", ("Silver Armor", "银环盔甲")),
        ("b", "2", "金色大剑", ("Silver Sword", "银环大剑")),
    ])
    matches = names.search(query, frozenset("12"))
    assert matches and not any(match.family for match in matches)
    assert rank_icons(dict(a=0.1, b=0.10000001), matches, threshold=0.1, strong_threshold=0.2) == []
    ranked = rank_icons(dict(a=0.2, b=0.21, c=0.25), matches, threshold=0.1, strong_threshold=0.2)
    assert ranked[0] == ("c", None, True)


def test_query_gate_candidate_window_and_name_fallback_are_independent():
    names = IconNames([("asset-99", "owner", "紫色行囊", ("旅行袋",))])
    allowed = frozenset({"owner"})
    scores = {f"asset-{i}": 0.2 - i * 0.001 for i in range(100)}

    def ranked(query):
        return rank_icons(scores, names.search(query, allowed), threshold=0.3, strong_threshold=0.6)

    assert names.search("紫色图案", allowed)
    scores["asset-0"] = 0.3 + 1e-7
    assert ranked("紫色图案") == []
    assert ranked("旅行袋") == [("asset-99", "owner", True)]
    # The gate applies to the query. The remaining weak neighbours can still
    # be returned, while exact names have an independent route into the list.
    scores["asset-0"] = 0.31
    assert ranked("紫色图案") == [(f"asset-{i}", None, False) for i in range(80)]
    assert ranked("旅行袋")[0] == ("asset-99", "owner", True)


@pytest.mark.parametrize(("score", "allowed", "expected", "level"), [
    (0.01, "ab", ["b", "a"], "strong"),
    (0.01, "a", [], None),
    (0.15, "a", ["a"], "possible"),
])
def test_shared_image_does_not_transfer_a_filtered_owners_exact_match(
    tmp_path, monkeypatch, score, allowed, expected, level,
):
    images = _package(tmp_path)
    visual = service.VisualSearchService(VisualStore.open(tmp_path, images, "detail"), images, tmp_path)
    monkeypatch.setattr(visual.encoders, "get", lambda *_: SimpleNamespace(scores=lambda *_: [score]))
    cards = visual.search("旋风", frozenset(allowed), 1)
    assert [entry["id"] for card in cards for entry in card["entries"]] == expected
    assert [card["match"] for card in cards] == ([level] if level else [])


def test_similar_icons_skip_shared_source_without_loading_tower(tmp_path):
    images = _package(tmp_path)
    store = VisualStore.open(tmp_path, images, "detail")
    sibling = VisualEntry(asset_sha256="f" * 64, name="另一把剑", entity_id="c", entity_type="weapon")
    images.images["c"] = images.images["a"]
    extended = VisualStore(store.manifest, (*store.entries, sibling), (*store.keys, sibling.asset_sha256), None)
    visual = service.VisualSearchService(extended, images, tmp_path)
    tmp_path = tmp_path / "icons"
    folder = tmp_path / images.dataset_id
    folder.mkdir(parents=True)
    np.save(folder / "vectors.npy", np.eye(2, 768, dtype=np.float16))
    gallery = np.zeros((2, 32, 32, 3), dtype=np.uint8)
    gallery[0, :16] = 200
    gallery[1, :, :16] = 200
    rgba = np.pad(gallery, ((0, 0), (0, 0), (0, 0), (0, 1)), constant_values=255)
    np.save(folder / "gallery.npy", rgba)
    manifest = IconManifest(
        schema_version=2, model=store.manifest.model, revision=store.manifest.revision,
        build=store.manifest.build, entries_sha256=store.manifest.entries_sha256,
        preprocessing="charcoal-34-bilinear-224-v1", gallery_sha256=sha256((folder / "gallery.npy").read_bytes()).hexdigest(),
        vectors_sha256=sha256((folder / "vectors.npy").read_bytes()).hexdigest(), threshold=0.8,
    )
    path = folder / "icon-manifest.json"
    path.write_text(manifest.model_dump_json())
    icons = service.IconSearchService(visual, tmp_path)
    cards = icons.search(entity_id="a", pixels=None, allowed=frozenset("abc"), limit=10)
    assert [[e["id"] for e in c["entries"]] for c in cards] == [["c"]]
    assert icons.search(entity_id="a", pixels=None, allowed=frozenset("ab"), limit=10) == []
    assert icons.search(entity_id="missing", pixels=None, allowed=frozenset("abc"), limit=10) == []
    with pytest.raises(FileNotFoundError):
        icons.enable_upload(tmp_path / "missing")
    assert icons.matcher is None
    pixels = gallery[0].repeat(7, axis=0).repeat(7, axis=1).tobytes()
    icons.enable_upload(tmp_path)
    assert icons.search(entity_id=None, pixels=pixels, allowed=frozenset("c"), limit=5) == []
    assert icons.search(entity_id=None, pixels=bytes(len(pixels)), allowed=frozenset("ab"), limit=5) == []
    hits = icons.search(entity_id=None, pixels=pixels, allowed=frozenset("bc"), limit=5)
    assert len(hits) == 1
    assert hits[0]["entries"][0]["id"] == "b"
    path.write_text(manifest.model_copy(update={"revision": "other"}).model_dump_json())
    with pytest.raises(ValueError, match="incompatible icon manifest"):
        service.IconSearchService(visual, tmp_path)

def test_offset_crop_matches_within_selected_icons():
    from elden_rag.retrieval.icon_match import IconMatcher

    gallery = np.full((3, 32, 32, 3), 34, dtype=np.uint8)
    gallery[1, 6:15, 12:23, 1] = 230
    gallery[1, 14:23, 15:18, 0] = 180
    gallery[2, 4:15, 4:12, 2] = 230
    crop = gallery[1, 1:29, 3:31].repeat(8, axis=0).repeat(8, axis=1)
    rgba = np.pad(gallery, ((0, 0), (0, 0), (0, 0), (0, 1)), constant_values=255)
    scores = IconMatcher(rgba).scores(crop.tobytes(), [1, 2])
    assert set(scores) == {1, 2}
    assert scores[1] > 0.98 > scores[2]


@pytest.mark.parametrize("level", [8, 34, 80])
def test_transparent_gallery_adapts_to_flat_background(level):
    from elden_rag.retrieval.icon_match import IconMatcher

    gallery = np.zeros((1, 32, 32, 4), dtype=np.uint8)
    gallery[0, 3:25, 10:18] = (90, 100, 20, 255)
    gallery[0, 24:30, 7:20] = (30, 25, 5, 128)
    rgb = gallery[0, ..., :3] + (1 - gallery[0, ..., 3:] / 255) * level
    pixels = rgb.astype(np.uint8).repeat(7, axis=0).repeat(7, axis=1).tobytes()
    assert IconMatcher(gallery).scores(pixels, [0])[0] > 0.99
