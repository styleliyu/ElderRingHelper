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
    encoder = SimpleNamespace(scores=lambda q, matrix: [0.01])
    monkeypatch.setattr(service, "_shared_encoder", lambda *args: encoder)
    cards = visual.search("旋风", frozenset("ab"), 1)
    assert len(cards) == 1 and cards[0]["match"] == "strong"
    assert [item["id"] for item in cards[0]["entries"]] == ["b", "a"]
    assert visual.search("旋风", frozenset("a"), 1) == []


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
