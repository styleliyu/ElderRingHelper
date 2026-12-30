"""Offline icon permissions must describe one intact source release."""
from hashlib import sha256
import json
import os
from pathlib import Path

import pytest

from elden_rag.ingest.image_mapping import build_cross_dataset_image_mapping, rebind_image_manifest


_VERSION = "ei-aaaaaaaaaaaaaaaa"
_SOURCE = "er:weapon:1"
_TARGET = "er:weapon:2"


def _entry(icon: int = 1) -> dict:
    return {
        key: {"url": f"/media/entry-images/{_VERSION}/{role}/{icon:05}.webp", "width": 4, "height": 4}
        for key, role in (("thumbnail", "thumb"), ("detail", "detail"))
    }


@pytest.fixture
def source(tmp_path: Path) -> Path:
    path = tmp_path / "source.json"
    path.write_bytes(json.dumps({
        "schema_version": 1, "asset_version": _VERSION,
        "rag_build_id": "base", "detail_build_ids": ["details"],
        "entries": {_SOURCE: _entry()},
    }).encode())
    return path


def _map(source: Path, **kwargs):
    inputs = {
        "target_entities": [{"entity_id": _TARGET}],
        "identity_relations": {_TARGET: ("same_entity", _SOURCE)},
        "source_icon_ids": {_SOURCE: 1}, "target_icon_ids": {_TARGET: 1},
    }
    return build_cross_dataset_image_mapping(
        target_dataset="mod", target_release="release", target_rag_build_id="rag",
        target_detail_build_ids=["detail"], source_manifest_path=source, **(inputs | kwargs),
    )


def _rebind(source: Path, output: Path, **kwargs):
    return rebind_image_manifest(
        source_manifest_path=source, target_rag_build_id="next",
        target_detail_build_ids=["next-detail"], output_manifest_path=output, **kwargs,
    )


def test_mapping_hashes_and_decodes_one_read(source, monkeypatch):
    expected = sha256(source.read_bytes()).hexdigest()
    original = Path.open
    reads = []

    def count(path, *args, **kwargs):
        if path == source:
            reads.append(path)
        return original(path, *args, **kwargs)

    monkeypatch.setattr(Path, "open", count)
    doc, report = _map(source)
    assert reads == [source]
    assert doc["source_manifest_sha256"] == expected
    assert doc["entries"][_TARGET]["source_entity_id"] == _SOURCE
    assert report["counts"]["mapped_entries"] == 1


@pytest.mark.parametrize("during", ["source", "target"])
def test_mapping_rejects_replaced_source(source, monkeypatch, during):
    original = Path.read_bytes

    def changed(path):
        raw = original(path)
        if path == source and during == "source":
            path.write_bytes(raw.replace(b'"base"', b'"superseded"'))
        return raw

    def targets():
        if during == "target":
            source.write_bytes(original(source).replace(b'"base"', b'"superseded"'))
        yield {"entity_id": _TARGET}

    monkeypatch.setattr(Path, "read_bytes", changed)
    with pytest.raises(ValueError, match="changed"):
        _map(source, target_entities=targets())


@pytest.mark.parametrize("invalid", [
    b'"schema_version": true', b'"schema_version": 1.0',
    b'"schema_version": 2, "schema_version": 1',
    b'"schema_version": 1, "entries": {}',
])
@pytest.mark.parametrize("operation", ["map", "rebind"])
def test_invalid_source_cannot_issue_a_new_version(source, tmp_path, invalid, operation):
    source.write_bytes(source.read_bytes().replace(b'"schema_version": 1', invalid))
    output = tmp_path / "current.json"
    output.write_bytes(b"prior")
    with pytest.raises(ValueError):
        _map(source) if operation == "map" else _rebind(source, output)
    assert output.read_bytes() == b"prior"


@pytest.mark.parametrize("invalid", [True, 1.0, "1"])
@pytest.mark.parametrize("side", ["source", "target"])
def test_non_integer_evidence_is_not_an_icon_id(source, invalid, side):
    key = _SOURCE if side == "source" else _TARGET
    doc, report = _map(source, **{f"{side}_icon_ids": {key: invalid}})
    assert not doc["entries"]
    assert report["counts"]["skipped_missing_icon_id"] == 1


@pytest.mark.parametrize(("expected", "unexpected"), [
    (b"/thumb/", b"/detail/"), (b"/detail/", b"/thumb/"),
    (b"detail/00001", b"detail/00002"), (b"00001.webp", b"00002.webp"),
])
def test_icon_evidence_must_match_both_resources(source, expected, unexpected):
    source.write_bytes(source.read_bytes().replace(expected, unexpected))
    doc, report = _map(source)
    assert not doc["entries"]
    assert report["counts"]["blocked_source_icon_mismatch"] == 1


@pytest.mark.parametrize("failure", ["sync", "withdrawal"])
def test_interrupted_rebind_preserves_previous_version_and_can_retry(source, tmp_path, monkeypatch, failure):
    output = tmp_path / "current.json"
    output.write_bytes(b"prior")
    raw = source.read_bytes()

    def interrupt(_fd):
        if failure == "sync":
            raise OSError("sync interrupted")
        source.write_bytes(raw + b" ")

    with monkeypatch.context() as patch:
        patch.setattr(os, "fsync", interrupt)
        with pytest.raises(OSError if failure == "sync" else ValueError, match="interrupted|changed"):
            _rebind(source, output)
    assert output.read_bytes() == b"prior"
    assert set(tmp_path.iterdir()) == {source, output}
    source.write_bytes(raw)
    report = _rebind(source, output)
    assert report["manifest_sha256"] == sha256(output.read_bytes()).hexdigest()
    assert json.loads(output.read_bytes())["rag_build_id"] == "next"


def test_rebound_skill_cannot_mix_two_icons(source, tmp_path):
    extra = dict(_entry(), detail=_entry(2)["detail"])
    output = tmp_path / "current.json"
    with pytest.raises(ValueError, match="icon"):
        _rebind(source, output, extra_entries={"er:skill:11": extra})
    assert not output.exists()
