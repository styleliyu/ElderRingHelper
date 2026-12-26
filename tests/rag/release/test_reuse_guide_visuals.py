"""Synthetic guide editions with a shared picture, two gallery rows and no model."""
from __future__ import annotations

from dataclasses import replace
from hashlib import sha256
import json
from pathlib import Path
import shutil
from types import SimpleNamespace

import numpy as np
import pytest

from elden_rag.evaluation.build import package
from elden_rag.evaluation.build.mod_guide import build_guide
from elden_rag.storage.visual_store import VisualStore
from scripts import prepare_mod_collection as prepare, reuse_guide_visuals as reuse

pytestmark = pytest.mark.synthetic_contract
DS = "cove-guide"


def _collection(root: Path, edition: str, added: bool) -> None:
    image = pytest.importorskip("PIL.Image")
    cards = root.parent / ("cards-" + edition)
    cards.mkdir()
    prepare._write(cards / "collection.json", dict(
        dataset=DS, label="水湾", label_en="Cove", source_hosts=["docs.example.org"],
        uses=["local", "display"], license="local guide", reviewed=True,
    ))
    records, icons = [], []
    for index, slug in enumerate(("shell", "ring", "bell", "stone") if added else ("shell", "ring", "bell")):
        row = dict(slug=slug, kind="item", zh="水湾" + slug, en=slug.title(),
                   aliases=["Cove " + slug], summary_zh="在水岸拾取。", summary_en="By the shore.",
                   facts=[], sources=[dict(url="https://docs.example.org/cove", locator=slug, revision="1")])
        if slug != "stone":
            path = cards / (slug + ".png")
            rgba = image.new("RGBA", (32, 32))
            rgba.putpixel((16, 16), (255, 220 if index % 2 == 0 else 0, 0, 255))
            rgba.save(path)
            row.update(image=path.name, image_url="https://docs.example.org/" + path.name)
            icons.append(dict(slug=slug, image=path.name, image_url=row["image_url"],
                              sha256=sha256(path.read_bytes()).hexdigest()))
        records.append(row)
    for name, lines in (("items", records), ("reviewed-icons", icons)):
        (cards / (name + ".jsonl")).write_text("".join(json.dumps(row) + "\n" for row in lines), encoding="utf8")
    rows = prepare._prepare_source(None, cards, root / "source", edition)
    report = build_guide(root / "source", root / "package")
    builds = {key: report[key] for key in ("rag_build_id", "detail_build_id")}
    images = prepare._images(rows, cards, root / "images", report)
    items = prepare._write(root / "mod-items.json", dict(
        format="mod-items-v1", dataset=DS, edition=edition, items={k: c.display.model_dump() for k, c in rows.items()},
        images_sha256=images, **builds,
    ))
    prepare._write(root / "registration.json", dict(
        id=DS, version=edition, publication=json.loads((root / "package/publication.json").read_bytes()),
        mod_items_sha256=items, **builds,
    ))


@pytest.fixture(scope="module")
def pair(tmp_path_factory):
    project = tmp_path_factory.mktemp("guide-visuals")
    (project / ".git").mkdir()
    root = project / "artifacts/rag"
    root.mkdir(parents=True)
    old, current, index = root / "old", root / "current", root / "index"
    with pytest.MonkeyPatch.context() as context:
        context.setattr(package, "require_ignored", lambda *a: None)
        _collection(old, "guide-one", False)
        _collection(current, "guide-two", True)
    source = reuse.visuals.read_collection(old)

    def tiny(batch):
        matrix = np.zeros((2, 768), dtype=np.float32)
        position = int(batch[0, 1].max() > -0.5)
        matrix[0, position] = matrix[1, position + 2] = 1
        return matrix

    reuse.visuals._write(index, source, tiny)
    pin = reuse.inspect(old, index)["index_sha256"]
    return SimpleNamespace(previous=old, collection=current, index=index, index_sha256=pin)


@pytest.fixture
def request_args(pair, tmp_path, monkeypatch):
    monkeypatch.setattr(package, "require_ignored", lambda *a: None)
    monkeypatch.setattr(reuse.visuals, "_encoder", lambda *a: pytest.fail("unexpected model"))
    monkeypatch.setattr(reuse.visuals, "_features", lambda *a: pytest.fail("unexpected feature extraction"))
    project = tmp_path / "repo"
    (project / ".git").mkdir(parents=True)
    return dict(**vars(pair), output=project / "artifacts/rag/out")


def test_add_text_only_entry_retains_every_visual_payload_and_binds_both_readers(request_args):
    args = request_args
    report = reuse.reuse(**args)
    assert (report["entries"], report["icons"], report["added_cards"], report["encoded_icons"]) == (3, 2, 1, 0)
    for mode, (manifest, *files) in reuse._FILES.items():
        old = args["index"] / mode / DS
        new = args["output"] / mode / DS
        for name in files:
            assert (new / name).read_bytes() == (old / name).read_bytes()
            assert not (new / name).samefile(old / name)
        before = json.loads((old / manifest).read_bytes())
        after = json.loads((new / manifest).read_bytes())
        assert before.pop("build") != after.pop("build")
        assert before == after
    current = reuse.visuals.read_collection(args["collection"])
    store = VisualStore.open(args["output"] / "m1", current.images, current.build.detail_build_id)
    meta, matrix = store.open_icons(args["output"] / "m2")
    assert matrix.shape == (2, 768)
    assert store.open_gallery(args["output"] / "m2", meta).shape == (2, 32, 32, 4)
    assert reuse.inspect(args["collection"], args["output"])["index_sha256"] == report["index_sha256"]
    with pytest.raises(FileExistsError):
        reuse.reuse(**args)


@pytest.mark.parametrize("change", ["model", "calibration", "order", "extra", "vector", "gallery", "pin"])
def test_rejects_invalid_or_rewritten_indexes_even_if_internal_digests_were_recomputed(request_args, tmp_path, change):
    args = request_args
    args["index"] = shutil.copytree(args["index"], tmp_path / "modified")
    m1, m2 = (args["index"] / name / DS for name in ("m1", "m2"))
    vm, im = m1 / "visual-manifest.json", m2 / "icon-manifest.json"
    visual, icon = json.loads(vm.read_bytes()), json.loads(im.read_bytes())
    if change == "model":
        visual["revision"] = icon["revision"] = "a" * 40
    elif change == "calibration":
        icon["threshold"] = 0.90
    elif change == "extra":
        (m1 / "extra.data").write_bytes(b"foreign")
    elif change == "order":
        path = m1 / "entries.json"
        rows = json.loads(path.read_bytes())
        path.write_bytes(json.dumps(rows[::-1], ensure_ascii=False, sort_keys=True).encode())
        visual["entries_sha256"] = icon["entries_sha256"] = reuse.visuals._digest(path)
    elif change in ("vector", "gallery"):
        name = "vectors" if change == "vector" else "gallery"
        path = m2 / (name + ".npy")
        matrix = np.load(path, allow_pickle=False)
        matrix[0], matrix[1] = matrix[1].copy(), matrix[0].copy()
        np.save(path, matrix, allow_pickle=False)
        icon[name + "_sha256"] = reuse.visuals._digest(path)
    else:
        args["index_sha256"] = "f" * 64
    vm.write_text(json.dumps(visual), encoding="utf8")
    im.write_text(json.dumps(icon), encoding="utf8")
    if change not in ("vector", "gallery", "pin"):
        with pytest.raises(ValueError):
            reuse.inspect(args["previous"], args["index"])
    with pytest.raises(ValueError):
        reuse.reuse(**args)
    assert not args["output"].exists()


@pytest.mark.parametrize("variant", ["detail", "thumb"])
def test_changed_illustration_or_thumbnail_aborts_before_publication(request_args, tmp_path, variant):
    args = request_args
    args["collection"] = shutil.copytree(args["collection"], tmp_path / "changed")
    path = next((args["collection"] / "images").glob("*/" + variant + "/*.webp"))
    path.write_bytes(path.read_bytes() + b"edited")
    with pytest.raises(ValueError):
        reuse.reuse(**args)
    assert not args["output"].exists()


@pytest.mark.parametrize("side", ["previous", "collection"])
def test_mid_copy_thumbnail_drift_leaves_no_index_or_stage(request_args, tmp_path, monkeypatch, side):
    args = request_args
    args[side] = shutil.copytree(args[side], tmp_path / "changed")
    thumbnail = next((args[side] / "images").glob("*/thumb/*.webp"))
    copyfile = shutil.copyfile

    def change_thumbnail(source, output):
        if output.name == "entries.json":
            thumbnail.write_bytes(thumbnail.read_bytes() + b"edited")
        return copyfile(source, output)

    monkeypatch.setattr(shutil, "copyfile", change_thumbnail)
    with pytest.raises(ValueError, match="guide changed"):
        reuse.reuse(**args)
    assert not list(args["output"].parent.iterdir())


def test_alias_drift_rejected_even_if_icon_hashes_match(request_args, monkeypatch):
    real = reuse.visuals.read_collection

    def altered(root):
        source = real(root)
        if root == request_args["collection"]:
            first, *rest = source.entries
            return replace(source, entries=(first.model_copy(update={"aliases": ("another",)}), *rest))
        return source

    monkeypatch.setattr(reuse.visuals, "read_collection", altered)
    with pytest.raises(ValueError, match="changed visual entry"):
        reuse.reuse(**request_args)
    assert not request_args["output"].exists()
