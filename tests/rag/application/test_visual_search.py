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
from elden_rag.storage.visual_store import VisualManifest, VisualStore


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
