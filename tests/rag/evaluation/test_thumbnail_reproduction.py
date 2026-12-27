"""Exercise release bindings and private output without depending on Pillow."""
from __future__ import annotations

from hashlib import sha256
import json
from pathlib import Path

import pytest

from scripts import audit_wiki_thumbnail_reproduction as tool

pytestmark = pytest.mark.synthetic_contract


def _write(path: Path, obj: dict) -> str:
    data = json.dumps(obj).encode()
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_bytes(data)
    return sha256(data).hexdigest()


@pytest.fixture()
def pack(tmp_path, monkeypatch):
    root = tmp_path / "collection"
    review = tmp_path / "inputs/reviewed-icons.jsonl"
    rag, detail = "p1-" + "a" * 16, "p5-" + "b" * 16
    dataset = "demo-guide"
    eid = f"er:item:{dataset}-alpha"
    url = "https://images.example/alpha"
    _write(review, dict(slug="alpha", image="private.bin", image_url=url, sha256=sha256(b"input").hexdigest()))
    (review.parent / "private.bin").write_bytes(b"input")

    replay = {"detail": (b"detail", 640, 640), "thumb": (b"thumb", 320, 320)}
    signature = sha256(eid.encode())
    for data, _, _ in replay.values():
        signature.update(sha256(data).digest())
    asset = "ei-" + signature.hexdigest()[:16]
    resources = {}
    for kind, (data, width, height) in replay.items():
        name = f"{asset}/{kind}/00001.webp"
        file = root / "images" / name
        file.parent.mkdir(parents=True)
        file.write_bytes(data)
        resources["thumbnail" if kind == "thumb" else kind] = dict(
            width=width, height=height, url=f"/media/entry-images/{name}")
    images = _write(root / "images/manifest.json", dict(
        schema_version=1, asset_version=asset, rag_build_id=rag, detail_build_ids=[detail],
        entries={eid: resources}))
    card = dict(summary_zh="合成", summary_en="Synthetic", image_url=url, acquisition_types=[],
                facts=[dict(label_zh="属性", label_en="Trait", value_zh="内容", value_en="Value")],
                sources=[dict(url="https://sources.example/a", revision="1", locator="private locator")])
    digest = _write(root / "mod-items.json", dict(
        format="mod-items-v1", dataset=dataset, edition="v1", rag_build_id=rag,
        detail_build_id=detail, items={eid: card}, images_sha256=images))
    _write(root / "registration.json", dict(
        id=dataset, version="v1", rag_build_id=rag, detail_build_id=detail, mod_items_sha256=digest,
        publication=dict(identity=dict(dataset=dataset, release="v1", game="eldenring"))))

    def encode(folder, icon):
        if sha256((folder / icon.image).read_bytes()).hexdigest() != icon.sha256:
            raise ValueError("private input changed")
        return replay

    monkeypatch.setattr(tool, "_encoder", lambda: {"pillow": "synthetic", "libwebp": "synthetic"})
    monkeypatch.setattr(tool, "_webp", encode)
    return root, review, replay


def _run(pack, capsys, *args, status=0):
    root, review, _ = pack
    assert tool.main(["--collection", str(root), "--reviewed-icons", str(review), *args]) == status
    result = capsys.readouterr()
    assert not result.err
    assert all(value not in result.out for value in ("private", "https", ".example", "jsonl", str(root)))
    return json.loads(result.out)


def test_exact_reproduction_checks_release_without_writing(pack, capsys, tmp_path):
    def snapshot():
        return {f: f.read_bytes() for f in tmp_path.rglob("*") if f.is_file()}

    before = snapshot()
    report = _run(pack, capsys)
    assert snapshot() == before
    assert report["stored_version_matches"] is True
    assert report["renditions_matched"] == report["renditions_checked"] == 2
    assert report["originals_checked"] == 1
    assert report["authorization"] == "not_assessed"
    assert report["review_sha256"] == sha256(pack[1].read_bytes()).hexdigest()
    assert _run(pack, capsys, "--slot", "1")["stored_version_matches"] is None


@pytest.mark.parametrize("rendition", [(b"different", 320, 320), (b"thumb", 321, 320)])
def test_encoder_drift_independent_of_version(pack, capsys, rendition):
    pack[2]["thumb"] = rendition
    report = _run(pack, capsys, status=1)
    assert report["stored_version_matches"] is True
    assert report["renditions_matched"] == 1
    assert report["difference_samples"] == ["thumb/00001.webp"]


def test_unversioned_edit_detected_even_when_encoder_matches(pack, capsys):
    root, _, replay = pack
    next(root.glob("images/*/thumb/00001.webp")).write_bytes(b"edited")
    replay["thumb"] = (b"edited", 320, 320)
    report = _run(pack, capsys, status=1)
    assert report["stored_version_matches"] is False
    assert not report["difference_samples"]


@pytest.mark.parametrize("slot", ["0", "-1", "2"])
def test_missing_slot_is_incomplete(pack, capsys, slot):
    assert _run(pack, capsys, "--slot", slot, status=2)["error"] == "reproduction_incomplete"


@pytest.mark.parametrize("field,value", [
    ("image", "../inputs/private.bin"), ("image", r"C:\private.bin"),
    ("image_url", "https://images.example/other"), ("slug", "other"), ("sha256", "c" * 64),
])
def test_unbound_or_unsafe_original_is_incomplete(pack, capsys, field, value):
    review = pack[1]
    _write(review, json.loads(review.read_bytes()) | {field: value})
    assert _run(pack, capsys, status=2)["error"] == "reproduction_incomplete"


def test_codec_error_does_not_disclose_inputs(pack, capsys, monkeypatch):
    class ImageError(Exception):
        pass

    def fail(folder, icon):
        raise ImageError(str(folder / icon.image))

    monkeypatch.setattr(tool, "_webp", fail)
    assert _run(pack, capsys, status=2) == {"error": "reproduction_incomplete", "reason": "ImageError"}
