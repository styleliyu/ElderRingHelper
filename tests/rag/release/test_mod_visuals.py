"""Exercise private guide bindings and M1/M2 compatibility without loading any model."""
from __future__ import annotations

from hashlib import sha256
import json
from pathlib import Path
import shutil

import numpy as np
import pytest

from elden_rag.application.visual_search_service import IconSearchService, VisualSearchService
from elden_rag.evaluation.build.mod_guide import build_guide
from elden_rag.storage.visual_store import VisualStore

with pytest.MonkeyPatch.context() as imports:
    imports.syspath_prepend(str(Path(__file__).resolve().parents[3]))
    from scripts import build_mod_visuals as visuals
    from scripts.local_atlas import Atlas, VISUAL_FILES


pytestmark = pytest.mark.synthetic_contract
DATASET = "tidal-guide"
EDITION = "guide-2026-01-01"


def _write(path: Path, data: dict) -> str:
    raw = json.dumps(data, ensure_ascii=False).encode()
    path.write_bytes(raw)
    return sha256(raw).hexdigest()


@pytest.fixture(scope="module")
def collection(tmp_path_factory):
    folder = tmp_path_factory.mktemp("collection")
    source = folder / "source"
    source.mkdir()
    rows, cards, content = [], {}, {}
    for slug, color in (("bell", "gold"), ("mace", "red"), ("chime", "gold"), ("plain", "")):
        eid = f"er:weapon:{DATASET}-{slug}"
        card = dict(summary_zh=f"在试验岛拾取{slug}。", summary_en=f"Find the {slug} on Test Island.",
                    sources=[dict(url="https://docs.example.org/tide", revision="r4", locator=slug)])
        rows.append(dict(slug=slug, kind="weapon", zh="试验" + slug, en=slug.title(),
                         aliases=[f"Tidal {slug}"], **card))
        cards[eid] = dict(facts=[], **card)
        if color:
            cards[eid]["image_url"] = f"https://docs.example.org/{color}.webp"
            content[eid] = color.encode()
    records = b"".join(json.dumps(row).encode() + b"\n" for row in rows)
    (source / "entries.jsonl").write_bytes(records)
    _write(source / "manifest.json", dict(
        format="mod-guide-v1", purpose="evaluation", dataset=DATASET, edition=EDITION, captured_at="2026-01-01",
        label="试验岛图鉴", label_en="Tidal Guide", source_hosts=["docs.example.org"],
        license="original editorial summary", uses=["local", "display"], reviewed=True,
        entries_sha256=sha256(records).hexdigest(),
    ))
    package = folder / "package"
    report = build_guide(source, package)
    builds = {k: report[k] for k in ("rag_build_id", "detail_build_id")}
    signature = sha256()
    for eid, data in sorted(content.items()):
        signature.update(eid.encode())
        for kind in (b"detail", b"thumb"):
            signature.update(sha256(kind + data).digest())
    version = "ei-" + signature.hexdigest()[:16]
    entries = {}
    for i, (eid, data) in enumerate(sorted(content.items()), 1):
        entries[eid] = {}
        for kind in ("detail", "thumb"):
            path = folder / "images" / version / kind / f"{i:05d}.webp"
            path.parent.mkdir(parents=True, exist_ok=True)
            path.write_bytes(kind.encode() + data)
            entries[eid]["detail" if kind == "detail" else "thumbnail"] = dict(
                url=f"/media/entry-images/{version}/{kind}/{path.name}", width=32, height=32,
            )
    images = _write(folder / "images/manifest.json", dict(
        schema_version=1, asset_version=version, entries=entries,
        rag_build_id=builds["rag_build_id"], detail_build_ids=[builds["detail_build_id"]],
    ))
    manifest = _write(folder / "mod-items.json", dict(
        format="mod-items-v1", dataset=DATASET, edition=EDITION, items=cards, images_sha256=images, **builds,
    ))
    _write(folder / "registration.json", dict(
        id=DATASET, version=EDITION, publication=json.loads((package / "publication.json").read_bytes()),
        mod_items_sha256=manifest, **builds,
    ))
    return folder


def _pixels(path, expected):
    assert visuals._digest(path) == expected
    result = np.zeros((224, 224, 4), dtype=np.uint8)
    result[7:14, 7:14] = [255, 0, 0, 255] if path.read_bytes().endswith(b"red") else [255, 220, 0, 255]
    return result


def test_consumer_opens_both_indexes_and_selects_only_reviewed_bindings(collection, tmp_path, monkeypatch):
    batches = []

    def encode(batch):
        batches.append(batch)
        assert batch.shape == (2, 3, 224, 224) and batch.dtype == np.float32
        assert batch[0, 0, 0, 0] == -1 and batch[1, 0, 0, 0] == pytest.approx(34 / 127.5 - 1)
        assert batch[0, 0, 7, 7] == batch[1, 0, 7, 7] == 1
        values = np.zeros((2, 768), dtype=np.float32)
        values[0, 0] = values[1, 1] = 5
        return values

    monkeypatch.setattr(visuals, "_encoder", lambda *_: encode)
    monkeypatch.setattr(visuals, "_pixels", _pixels)
    monkeypatch.setattr(visuals, "require_private_output", lambda _: None)
    destination = tmp_path / "new"
    report = visuals.build(collection, destination, collection, "cpu")
    assert report["icons"] == len(batches) == 2 and report["entries"] == 3
    source = visuals.read_collection(collection)
    store = VisualStore.open(destination / "m1", source.images, source.build.detail_build_id)
    assert store.keys == tuple(sorted(source.assets))
    assert all(e.name_en and e.name_en in e.aliases for e in store.entries)
    assert all(not e.entity_id.endswith("-plain") for e in store.entries)
    manifest, vectors = store.open_icons(destination / "m2")
    assert np.all(store.vectors[:, 0] == 1) and np.all(vectors[:, 1] == 1)
    gallery = store.open_gallery(destination / "m2", manifest)
    for index, digest in enumerate(store.keys):
        assert np.array_equal(gallery[index, 1, 1], _pixels(source.assets[digest], digest)[7, 7])
    service = IconSearchService(VisualSearchService(store, source.images, None), destination / "m2")
    service.enable_upload(destination / "m2")
    mace = f"er:weapon:{DATASET}-mace"
    chime = f"er:weapon:{DATASET}-chime"
    hits = service.search(entity_id=mace, pixels=None, allowed=frozenset([chime]), limit=3)
    assert [entry["id"] for entry in hits[0]["entries"]] == [chime]
    assert hits[0]["thumbnail"].startswith(f"/datasets/{DATASET}/media/")
    assert not service.search(entity_id="er:weapon:other-guide-mace", pixels=None, allowed=frozenset([chime]), limit=3)
    assert not service.search(entity_id=None, pixels=bytes(224 * 224 * 3), allowed=frozenset([chime]), limit=3)


def test_visual_index_import_binds_both_readers_and_excludes_private_files(collection, tmp_path, monkeypatch):
    monkeypatch.setattr(visuals, "_encoder", lambda *_: lambda _: np.ones((2, 768), dtype=np.float32))
    monkeypatch.setattr(visuals, "_pixels", _pixels)
    monkeypatch.setattr(visuals, "require_private_output", lambda _: None)
    index, dest = tmp_path / "index", tmp_path / "inputs"
    visuals.build(collection, index, collection, "cpu")
    (index / "m1" / DATASET / "private.json").write_text("{}")
    atlas = Atlas.from_roots(collection, collection, [collection])
    assert atlas.add_visuals(dest, [index]) == {DATASET}
    for mode, names in VISUAL_FILES.items():
        assert {p.name for p in (dest / mode / DATASET).iterdir()} == set(names)
    with pytest.raises(ValueError, match="unexpected or repeated"):
        atlas.add_visuals(dest, [index])


@pytest.mark.parametrize("field", ["id", "version", "rag_build_id", "detail_build_id", "image_mapping_manifest"])
def test_registration_conflicts_prevent_loading_the_model(collection, tmp_path, monkeypatch, field):
    copy = Path(shutil.copytree(collection, tmp_path / "copy"))
    path = copy / "registration.json"
    _write(path, {**json.loads(path.read_bytes()), field: "other-guide"})
    monkeypatch.setattr(visuals, "_encoder", lambda *_: pytest.fail("model should not be loaded"))
    monkeypatch.setattr(visuals, "require_private_output", lambda _: None)
    with pytest.raises(ValueError, match="registration"):
        visuals.build(copy, tmp_path / "new", collection)
    assert not (tmp_path / "new").exists()


@pytest.mark.parametrize("kind", ["detail", "thumb"])
def test_swapped_or_replaced_pixels_are_rejected_even_with_original_manifest(collection, tmp_path, kind):
    copy = Path(shutil.copytree(collection, tmp_path / "copy"))
    next(copy.glob(f"images/ei-*/{kind}/*.webp")).write_bytes(b"borrowed")
    with pytest.raises(ValueError, match="image content"):
        visuals.read_collection(copy)


def test_item_from_competing_guide_cannot_enter_the_same_release(collection, tmp_path):
    copy = Path(shutil.copytree(collection, tmp_path / "copy"))
    path = copy / "mod-items.json"
    items = json.loads(path.read_bytes())
    items["items"]["er:weapon:foreign-guide-bell"] = items["items"].pop("er:weapon:tidal-guide-bell")
    digest = _write(path, items)
    reg = copy / "registration.json"
    _write(reg, {**json.loads(reg.read_bytes()), "mod_items_sha256": digest})
    with pytest.raises(ValueError, match="unbound mod item"):
        visuals.read_collection(copy)


def test_mid_build_thumbnail_change_is_detected_before_publication(collection, tmp_path, monkeypatch):
    copy = Path(shutil.copytree(collection, tmp_path / "copy"))
    output = tmp_path / "new"
    thumbnail = next(copy.glob("images/ei-*/thumb/*.webp"))

    def encode(_batch):
        thumbnail.write_bytes(b"different")
        return np.ones((2, 768), dtype=np.float32)

    monkeypatch.setattr(visuals, "_encoder", lambda *_: encode)
    monkeypatch.setattr(visuals, "_pixels", _pixels)
    monkeypatch.setattr(visuals, "require_private_output", lambda _: None)
    with pytest.raises(ValueError, match="image content"):
        visuals.build(copy, output, collection)
    assert not output.exists()


def test_wrong_local_model_or_text_tower_digest_is_rejected_before_loading(tmp_path):
    meta = tmp_path / "revision.json"
    _write(meta, dict(id=visuals.MODEL, sha="unknown"))
    with pytest.raises(ValueError, match="revision"):
        visuals._encoder(tmp_path, "cuda")
    _write(meta, dict(id=visuals.MODEL, sha=visuals.REVISION))
    (tmp_path / "text").mkdir()
    (tmp_path / "text/int8.onnx").write_bytes(b"unrelated")
    with pytest.raises(ValueError, match="digest"):
        visuals._encoder(tmp_path, "cpu")


def test_rejects_unregistered_output_and_preserves_inputs_on_failure(collection, tmp_path, monkeypatch):
    out = tmp_path / "new"
    # An isolated copy of this suite can itself live under artifacts/rag.
    # Exercise the actual checkout's tests directory for the private-output guard.
    source = Path(__file__).resolve()
    checkout = next((p for p in source.parents if (p / ".git").exists()), source.parents[3])
    unregistered = checkout / "tests" / "rag" / "release"
    assert unregistered.is_dir()
    with pytest.raises(ValueError, match="private output"):
        visuals.build(collection, unregistered, collection)
    if source.is_relative_to(checkout / "artifacts" / "rag"):
        with pytest.raises(FileExistsError, match="already exists"):
            visuals.build(collection, source.parent, collection)
    monkeypatch.setattr(visuals, "require_private_output", lambda _: None)
    with pytest.raises(ValueError, match="separate"):
        visuals.build(collection, collection / "new", collection)
    monkeypatch.setattr(visuals, "_encoder", lambda *_: lambda _: np.zeros((2, 768)))
    monkeypatch.setattr(visuals, "_pixels", _pixels)
    with pytest.raises(ValueError, match="empty SigLIP2"):
        visuals.build(collection, out, collection)
    assert not list(tmp_path.iterdir())


def test_webp_decoder_preserves_premultiplied_alpha_and_refuses_opaque_images(tmp_path):
    image = pytest.importorskip("PIL.Image")
    file = tmp_path / "icon.webp"
    patch = image.new("RGBA", (224, 224), (255, 0, 0, 128))
    patch.save(file, lossless=True)
    with pytest.raises(ValueError, match="transparent"):
        visuals._pixels(file, visuals._digest(file))
    patch.putpixel((0, 0), (0, 0, 0, 0))
    patch.save(file, lossless=True)
    pixels = visuals._pixels(file, visuals._digest(file))
    assert pixels[0, 0].tolist() == [0, 0, 0, 0]
    assert pixels[1, 1].tolist() == [128, 0, 0, 128]
