"""Native-only guide cache migration, with synthetic images and no model session."""
from __future__ import annotations

from copy import deepcopy
from hashlib import sha256
import json
from types import SimpleNamespace

import numpy as np
import pytest

from scripts import reuse_illustrated_vectors as tool

pytestmark = pytest.mark.synthetic_contract
cache, prepare = tool.cache, tool.prepare


def _write(path, obj):
    path.parent.mkdir(exist_ok=True, parents=True)
    path.write_bytes(cache._canonical(obj) + b"\n")
    return path


@pytest.fixture
def bundle(tmp_path, monkeypatch):
    image = pytest.importorskip("PIL.Image")
    (tmp_path / ".git").mkdir()
    root = tmp_path / "artifacts/rag"
    old, review, exports = root / "previous", root / "review", root / "exports"
    cards = review / "cove-guide"
    url = "https://www.nexusmods.com/eldenring/mods/123?tab=files"
    dataset, slug, edition = cards.name, "shell", "1.0-guide-one"
    _write(cards / "collection.json", dict(dataset=dataset, label="水湾", label_en="Cove",
                                           source_hosts=["www.nexusmods.com"], license="local only",
                                           uses=["local", "display"], reviewed=True))
    card = dict(slug=slug, kind="item", zh="雾螺", en="Shell", aliases=["雾海螺"], facts=[],
                summary_zh="在岸边拾取。", summary_en="Found by the shore.",
                sources=[dict(url=url, locator="Cove", revision="1.0")])
    _write(cards / "items.jsonl", card)
    rows = prepare._prepare_source(None, cards, old / "source", edition)
    builds = dict(rag_build_id="p1-abc", detail_build_id="p5-def")
    prior = tool.ModItemManifest(format="mod-items-v1", dataset=dataset, edition=edition,
                                 images_sha256=None, items={k: c.display for k, c in rows.items()}, **builds)
    digest = prepare._write(old / "mod-items.json", prior.model_dump(mode="json"))
    publication = dict(rag_sha256="a" * 64)
    verified = SimpleNamespace(report=builds, publication=SimpleNamespace(model_dump=lambda **kw: publication))
    monkeypatch.setattr(prepare, "check_guide", lambda *args: verified)
    monkeypatch.setattr("elden_rag.evaluation.build.package.require_ignored", lambda *args: None)

    runtime = _write(root / "runtime.json", {"fixture": True})
    monkeypatch.setattr(cache, "_encoder_binding", lambda *args: ("b" * 64, {runtime: cache._identity(runtime)}))
    _write(old / "registration.json", dict(id=dataset, version=edition, mod_items_sha256=digest,
                                            publication=publication, runtime_manifest_path=str(runtime), **builds))
    config = dict(
        candidate=dict(candidate_id="local", model_id="tiny/model", revision="c" * 40,
                       embedding_dimension=2, max_sequence_length=128),
        protocol=dict(device="cpu", dtype="float32", max_input_tokens=128, primary_batch_size=32,
                      fallback_batch_sizes=[16], query_instruction_modes=["plain"],
                      official_zh_retrieval_instruction=""),
        chunk_schema_sha256="d" * 64, build_id="p1-abc", database_sha256=publication["rag_sha256"],
        selection=dict(dataset_id=dataset, runtime_manifest_path=str(runtime)),
    )
    _write(old / "package/rag/p1-abc/hybrid/vector-manifest.json", config)
    source = root / "cache"
    chunks = tool.estimate._project(tool.load_guide(old / "source"))
    protocol = cache.EmbeddingProtocol.from_mapping(config["protocol"])
    batches = cache._batches(chunks, dataset, protocol)
    header = dict(format=cache._FORMAT, dataset=dataset, encoder_sha256="b" * 64, dimension=2,
                  batch_size=32, dtype="<f4")
    cache._publish(source, header, batches, np.eye(2, dtype=np.float32))

    raw = image.new("RGBA", (160, 160))
    raw.putpixel((50, 50), (1, 2, 3, 255))
    path = cards / "images/shell.png"
    path.parent.mkdir()
    raw.save(path)
    png = sha256(path.read_bytes()).hexdigest()
    _write(exports / "source.json", dict(dataset=dataset, source_url=url, version="1.0",
                                         language="engus", source_sha256="1" * 64))
    local = dict(row_id=8, icon_id=9, name="Shell", language="engus", param_file="params/EquipParamGoods.csv",
                 fmg_file="fmg/engus/GoodsName.csv", table="EquipParamGoods", family="GoodsName",
                 fields=dict(iconId=9), status="matching")
    _write(exports / "items.jsonl", local)
    candidate = dict(
        card=cache._digest(card), item=cache._digest(local), dataset=dataset, slug=slug, version="1.0",
        package="1" * 64, tpf="2" * 64, dds="3" * 64, icon_id=9, row_id=8, fmg_name="Shell",
        fmg_file=local["fmg_file"], param_file=local["param_file"], method="fingerprint",
        file="SB_Icon_00.dds", xy=[0, 0], box=[0, 0, 160, 160], png_sha256=png,
        rgba_sha256=sha256(raw.tobytes()).hexdigest(),
    )
    candidate["review_key"] = cache._digest(candidate)
    _write(review / "candidates.jsonl", candidate)
    _write(review / "decisions.jsonl", dict(slug=slug, icon_id=9, review_key=candidate["review_key"],
                                           approved=True, reason="Reviewed the native row"))
    card["sources"].append(dict(url=url, revision="Cove · 1.0 · local item identity and icon only", locator=(
        "Native menu atlas · 01_common · GoodsName.csv → EquipParamGoods.csv / 8 → SB_Icon_00.dds · "
        "ID fingerprint · iconId 9 · x=0, y=0, 160×160 px")))
    card.update(image="images/shell.png", image_url=url)
    _write(cards / "items.jsonl", card)
    _write(cards / "reviewed-icons.jsonl", dict(slug=slug, image=card["image"], image_url=url, sha256=png))
    args = dict(previous=old, cards=cards, native_exports=exports, edition="1.0-guide-two",
                vector_cache_in=source, output=root / "new-cache")
    return SimpleNamespace(args=args, card=card, image=path, header=header, protocol=protocol)


def test_new_cache_has_identical_vectors_and_exact_new_evidence_keys(bundle, tmp_path):
    args = bundle.args
    source, output = args["vector_cache_in"], args["output"]
    before = {file.name: file.read_bytes() for file in source.iterdir()}
    assert tool.reuse(**args) == dict(dataset="cove-guide", edition="1.0-guide-two", rows=2,
                                     batches=1, added_icons=1, encoded_rows=0)
    assert {file.name: file.read_bytes() for file in source.iterdir()} == before
    assert (output / "vectors.f32").read_bytes() == before["vectors.f32"]
    assert (output / "manifest.json").read_bytes() != before["manifest.json"]
    prepare._prepare_source(None, args["cards"], tmp_path / "current", args["edition"])
    chunks = tool.estimate._project(tool.load_guide(tmp_path / "current"))
    batches = cache._batches(chunks, "cove-guide", bundle.protocol)
    matrix = np.empty((2, 2), dtype=np.float32)
    assert cache._restore(output, bundle.header, batches, matrix) == {batches[0].key}
    np.testing.assert_array_equal(matrix, np.eye(2, dtype=np.float32))
    with pytest.raises(FileExistsError):
        tool.reuse(**args)


@pytest.mark.parametrize("change", [
    "alias", "summary_zh", "summary_en", "revision", "locator", "reorder", "identity", "png",
    "scope", "review", "unapproved", "unrelated-item", "cache", "model", "version", "no-review",
])
def test_rejects_non_icon_changes_and_unverified_reviews_before_publication(bundle, change):
    args = bundle.args
    cards, previous = args["cards"], args["previous"]
    card = deepcopy(bundle.card)
    if change == "alias":
        card["aliases"].append("Sea Shell")
    elif change in ("summary_zh", "summary_en"):
        card[change] += "X"
    elif change in ("revision", "locator"):
        card["sources"][0][change] += "X"
    elif change == "reorder":
        card["sources"].reverse()
    elif change == "identity":
        card["sources"][-1]["locator"] = card["sources"][-1]["locator"].replace("iconId 9", "iconId 10")
    elif change == "png":
        bundle.image.write_bytes(b"unreviewed")
    elif change == "scope":
        path = cards / "collection.json"
        _write(path, dict(tool._json(path), license="changed"))
    elif change == "review":
        path = cards.parent / "candidates.jsonl"
        _write(path, dict(tool._json(path), row_id=99))
    elif change == "unapproved":
        path = cards.parent / "decisions.jsonl"
        _write(path, dict(tool._json(path), approved=False))
    elif change == "unrelated-item":
        path = args["native_exports"] / "items.jsonl"
        _write(path, dict(tool._json(path), name="other"))
    elif change == "cache":
        (args["vector_cache_in"] / "vectors.f32").write_bytes(b"bad")
    elif change == "model":
        path = previous / "package/rag/p1-abc/hybrid/vector-manifest.json"
        _write(path, dict(tool._json(path), build_id="another"))
    elif change == "version":
        args["edition"] = "2.0-guide-three"
    elif change == "no-review":
        (cards / "reviewed-icons.jsonl").unlink()
    _write(cards / "items.jsonl", card)
    with pytest.raises((OSError, ValueError)):
        tool.reuse(**args)
    assert not args["output"].exists()
