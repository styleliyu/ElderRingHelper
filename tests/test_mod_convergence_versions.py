"""Offline metadata contracts for the Convergence channel and independent translation."""

from __future__ import annotations

import base64
import hashlib
import json
from typing import Any

import pytest

from scripts.mod_versions.convergence import (
    HEAD_URL,
    MANIFEST_URL,
    TRANSLATION_URL,
    VERSION_URL,
    inspect_convergence,
    is_convergence_url,
)


_REF = "1" * 40
_REPO = "https://github.com/The-Convergence-Team/ConvergenceER-Public"
_TAG = "v1.2.3.0_zhoCN-20260404"
_VERSION = VERSION_URL.format(ref=_REF)
_MANIFEST = MANIFEST_URL.format(ref=_REF)
_FILES = (
    "mod/regulation.bin",
    "mod/msg/engus/item_dlc02.msgbnd.dcx", "mod/msg/engus/menu_dlc02.msgbnd.dcx",
    "mod/msg/zhocn/item_dlc02.msgbnd.dcx", "mod/msg/zhocn/menu_dlc02.msgbnd.dcx",
    "mod/extra.bin",
)


def _json(value: Any) -> bytes:
    return json.dumps(value).encode("utf-8")


def _blob(name: str, data: bytes) -> dict[str, Any]:
    path = "DownloaderContent/" + name
    return {
        "type": "file", "path": path, "size": len(data), "encoding": "base64",
        "sha": hashlib.sha1(b"blob %d\0" % len(data) + data, usedforsecurity=False).hexdigest(),
        "html_url": f"{_REPO}/blob/{_REF}/{path}", "content": base64.encodebytes(data).decode("ascii"),
    }


def _manifest() -> dict[str, Any]:
    return {
        "commitHash": "b" * 40,
        "files": {name: {"size": i, "sha256": str(i) * 64} for i, name in enumerate(_FILES, 1)},
    }


@pytest.fixture
def responses() -> dict[str, dict[str, Any]]:
    return {
        HEAD_URL: {
            "sha": _REF, "html_url": f"{_REPO}/commit/{_REF}",
            "commit": {"committer": {"date": "2026-04-05T01:00:00Z"}, "message": "private-marker"},
        },
        _VERSION: _blob("version.txt", b"1.2.3.4\r\n"),
        _MANIFEST: _blob("manifest_v2.json", _json(_manifest())),
        TRANSLATION_URL: {
            "draft": False, "prerelease": False, "tag_name": _TAG,
            "published_at": "2026-04-04T12:00:00Z",
            "html_url": f"https://github.com/soarqin/ConvergenceER_CN/releases/tag/{_TAG}",
            "assets": [{
                "id": 12, "state": "uploaded", "name": f"ConvergenceER_{_TAG}.zip",
                "size": 456, "digest": "sha256:" + "a" * 64, "browser_download_url": "private-marker",
            }],
        },
    }


def test_pins_metadata_to_main_and_returns_only_verified_fields(responses, capsys):
    calls = []

    def fetch(url: str) -> bytes:
        calls.append(url)
        return _json(responses[url])

    report = inspect_convergence(fetch)
    assert calls == [HEAD_URL, _VERSION, _MANIFEST, TRANSLATION_URL, HEAD_URL]
    assert all(map(is_convergence_url, calls))
    assert report == {
        "version": "1.2.3.4", "commit_sha": _REF, "committed_at": "2026-04-05T01:00:00Z",
        "manifest_sha256": hashlib.sha256(_json(_manifest())).hexdigest(),
        "content_commit_sha": "b" * 40, "file_count": 6,
        "sources": {
            key: {"size": i, "sha256": str(i) * 64}
            for i, key in enumerate(("regulation", "engus_item", "engus_menu", "zhocn_item", "zhocn_menu"), 1)
        },
        "translation": {
            "version": "1.2.3.0", "tag": _TAG, "published_at": "2026-04-04T12:00:00Z",
            "asset_id": 12, "size": 456, "sha256": "a" * 64,
        },
    }
    assert capsys.readouterr() == ("", "")


@pytest.mark.parametrize("url", [
    HEAD_URL + "?branch=main", TRANSLATION_URL + "/assets", HEAD_URL.replace("https", "http"),
    HEAD_URL.replace("github.com", "github.com.invalid"), _VERSION.replace("version.txt", "version_ea.txt"),
    _MANIFEST.replace("manifest_v2", "manifest"), _MANIFEST.replace(_REF, "main"),
    _VERSION + "&more=1", _MANIFEST + "#anchor", _VERSION + "\n", VERSION_URL.format(ref="f" * 39),
    VERSION_URL.format(ref="../main"), VERSION_URL.format(ref="z" * 40),
])
def test_no_alternate_origin_channel_path_or_query(url):
    assert not is_convergence_url(url)


@pytest.mark.parametrize("target, field, value", [
    (HEAD_URL, "sha", "main"), (HEAD_URL, "html_url", "other"), (HEAD_URL, "commit", None),
    (_VERSION, "type", "symlink"), (_VERSION, "path", "DownloaderContent/version_ea.txt"),
    (_VERSION, "encoding", "raw"), (_VERSION, "size", True), (_VERSION, "content", "!!"),
    (_MANIFEST, "sha", "d" * 40), (_MANIFEST, "html_url", f"{_REPO}/blob/main/DownloaderContent/manifest_v2.json"),
    (TRANSLATION_URL, "draft", True), (TRANSLATION_URL, "prerelease", True),
    (TRANSLATION_URL, "tag_name", "v1.2.3.4_EA-20260404"),
    (TRANSLATION_URL, "tag_name", "v1.2.3.4_zhoCN-20260230"),
    (TRANSLATION_URL, "published_at", "2026-02-30T00:00:00Z"),
    (TRANSLATION_URL, "html_url", "https://example.invalid"), (TRANSLATION_URL, "assets", []),
])
def test_rejects_wrong_origin_or_incomplete_metadata(responses, target, field, value):
    responses[target][field] = value
    with pytest.raises(ValueError):
        inspect_convergence(lambda url: _json(responses[url]))


@pytest.mark.parametrize("value", [b"v1.2.3.4", b"1.2.3.4-ea", b"1.2.3.4\n2.0.0.0", b"1.2.3", b"\xff"])
def test_stable_version_requires_one_four_part_number(responses, value):
    responses[_VERSION] = _blob("version.txt", value)
    with pytest.raises(ValueError, match="stable version"):
        inspect_convergence(lambda url: _json(responses[url]))


@pytest.mark.parametrize("field, value", [
    ("id", -1), ("size", False), ("state", "starter"), ("name", "different.zip"),
    ("digest", None), ("digest", "sha256:" + "z" * 64), ("digest", "sha1:" + "a" * 40),
])
def test_translation_requires_an_uploaded_exact_asset_with_digest(responses, field, value):
    responses[TRANSLATION_URL]["assets"][0][field] = value
    with pytest.raises(ValueError, match="Chinese translation"):
        inspect_convergence(lambda url: _json(responses[url]))


def test_identically_named_translation_assets_are_ambiguous(responses):
    responses[TRANSLATION_URL]["assets"] *= 2
    with pytest.raises(ValueError, match="Chinese translation"):
        inspect_convergence(lambda url: _json(responses[url]))


@pytest.mark.parametrize("failure", ["missing", "negative", "digest", "ref", "case", "duplicate", "path"])
def test_checks_the_complete_file_manifest_without_exposing_its_contents(responses, failure):
    manifest = _manifest()
    files = manifest["files"]
    if failure == "missing":
        del files[_FILES[2]]
    elif failure == "negative":
        files[_FILES[-1]]["size"] = -1
    elif failure == "digest":
        files[_FILES[0]]["sha256"] = "bad"
    elif failure == "ref":
        manifest["commitHash"] = "main"
    elif failure == "case":
        files[_FILES[0].upper()] = files[_FILES[0]]
    elif failure == "path":
        files["../private-marker"] = files[_FILES[-1]]
    data = _json(manifest)
    if failure == "duplicate":
        data = b'{"commitHash": "bad",' + data[1:]
    responses[_MANIFEST] = _blob("manifest_v2.json", data)
    with pytest.raises(ValueError, match="file manifest"):
        inspect_convergence(lambda url: _json(responses[url]))


def test_detects_head_moving_during_the_snapshot(responses):
    def fetch(url: str) -> bytes:
        if url == TRANSLATION_URL:
            ref = "c" * 40
            responses[HEAD_URL].update(sha=ref, html_url=f"{_REPO}/commit/{ref}")
        return _json(responses[url])

    with pytest.raises(ValueError, match="main commit stability"):
        inspect_convergence(fetch)


def test_transport_failures_expose_no_payload_query_or_path(responses, capsys):
    def fetch(url: str) -> bytes:
        if url == _VERSION:
            raise OSError("private-marker " + url)
        return _json(responses[url])

    with pytest.raises(ValueError) as caught:
        inspect_convergence(fetch)
    assert str(caught.value) == "Convergence metadata check failed at stable version"
    assert capsys.readouterr() == ("", "")
