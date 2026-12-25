"""Release checks are offline unless a specific author channel is selected."""
from __future__ import annotations

from email.message import Message
from io import BytesIO
import json
from pathlib import Path
import tomllib
from types import SimpleNamespace

import pytest

from scripts.check_mod_versions import main
from scripts.mod_versions import compare, http
from scripts.mod_versions.convergence import HEAD_URL
from scripts.mod_versions.hollow_throne import GUIDE, inspect_guide


def _publication(dataset, label):
    return {
        "identity": {"game": "eldenring", "dataset": dataset, "release": label},
        "scope": "excerpt", "languages": ["en"], "label_en": "private-marker",
        "rag_sha256": "d" * 64, "detail_sha256": "f" * 64,
    }


def _write(tmp_path, *, base="1.17.1", mod="convergence-3.0.2.0/regulation-11711000",
           tht="tht-1.17.1-2026.09.28/regulation-11711000"):
    path = tmp_path / "registry.json"
    original = _publication("eldenring", base)
    pub = _publication("the-hollow-throne", tht)
    pub.update(scope="overlay", baseline=original["identity"])
    path.write_text(json.dumps({
        "schema_version": 2, "base": original,
        "datasets": [
            {"id": "convergence", "publication": _publication("convergence", mod), "root": "private-marker"},
            {"id": "the-hollow-throne", "publication": pub},
        ],
    }), encoding="utf-8")
    return path


def test_default_cli_reads_labels_without_network_or_local_file_disclosure(tmp_path, capsys, monkeypatch):
    path = _write(tmp_path)
    original = path.read_bytes()
    monkeypatch.setattr(http.request, "build_opener", lambda *_: pytest.fail("network must be opt-in"))
    assert main(["--registry", str(path)]) == 0
    raw = capsys.readouterr().out
    assert "private-marker" not in raw and "d" * 64 not in raw and str(tmp_path) not in raw
    report = json.loads(raw)
    assert report["needs_review"] and not report["live_failures"]
    datasets = report["datasets"]
    assert {d["source_status"] for d in datasets.values()} == {"reviewed"}
    assert datasets["convergence"]["registry"] == {"regulation_id": "11711000", "version": "3.0.2.0"}
    assert datasets["the-hollow-throne"]["registry"]["edition_date"] == "2026-09-28"
    assert datasets["reforged"]["comparison"] == "unregistered"
    assert datasets["eldenring"]["comparison"] == "upstream_newer"
    assert main(["--registry", str(path), "--fail-on-change"]) == 1
    assert path.read_bytes() == original


@pytest.mark.parametrize("case", ["legacy", "missing", "duplicate", "key", "overlay", "duplicate_key", "mismatch"])
def test_bad_registries_never_trigger_an_online_request(tmp_path, monkeypatch, capsys, case):
    path = _write(tmp_path)
    body = json.loads(path.read_text(encoding="utf-8"))
    if case == "legacy":
        body["schema_version"] = 1
    if case == "missing":
        del body["datasets"][0]["publication"]
    if case == "duplicate":
        body["datasets"].append(body["datasets"][1])
    if case == "key":
        body["datasets"][0]["id"] = "other"
    if case == "overlay":
        body["datasets"][1]["publication"]["baseline"]["release"] = "other"
    if case == "mismatch":
        body["base"]["identity"]["dataset"] = "not-the-base"
    text = json.dumps(body)
    if case == "duplicate_key":
        text = '{"base": null,' + text[1:]
    path.write_text(text, encoding="utf-8")
    monkeypatch.setattr(http.request, "build_opener", lambda *_: pytest.fail("unexpected network"))
    assert main(["--registry", str(path), "--online", "convergence"]) == 2
    captured = capsys.readouterr()
    assert not captured.out and "private-marker" not in captured.err and str(tmp_path) not in captured.err


def _html(version="1.18.0", day="2026.12.21"):
    return (
        "<title>重回巅峰 教程</title>"
        "<script>v1.0.0 · Transient Moon</script>"
        f"<header>v{version} · Transient Moon</header>"
        f"<table><tr><td>版 本 ：</td><td>{version} ({day})</td></tr></table>"
    ).encode()


@pytest.mark.parametrize("case", [
    b"", b"\xff", _html("1.2"), _html(day="2026.13.21"), _html() + _html("1.19.0"),
    _html().replace(b"v1.18.0", b"v1.17.2"), _html().replace("重回巅峰".encode(), b"?"),
])
def test_author_guide_requires_matching_project_banner_and_dated_table(case):
    with pytest.raises(ValueError, match="could not be verified"):
        inspect_guide(lambda _: case)


@pytest.mark.parametrize(("label", "expected"), [
    ("tht-1.18.0-2026.12.21", "version_label_matches"),
    ("tht-1.18.0-2026.9.29", "upstream_newer"),
    ("tht-1.18.0-2026.12.22", "registry_newer"),
    ("tht-1.18.0", "edition_unknown"),
    ("tht-1.18.0-2026.11.31", "unrecognized_label"),
    ("tht-1.9.2-2026.12.22", "upstream_newer"),
    ("private-marker", "unrecognized_label"),
])
def test_date_and_version_comparisons_are_not_string_or_path_comparisons(tmp_path, label, expected):
    calls = []

    def fetch(url):
        calls.append(url)
        return _html()

    report = compare.version_report(_write(tmp_path, tht=label), online=["the-hollow-throne"], fetch=fetch)
    assert calls == [GUIDE]
    assert "private-marker" not in json.dumps(report)
    record = report["datasets"]["the-hollow-throne"]
    assert record["comparison"] == expected and record["source_status"] == "live"
    assert report["datasets"]["convergence"]["source_status"] == "reviewed"
    assert record["reference"]["edition_date"] == "2026-12-21"


def test_failure_in_one_channel_is_reported_without_losing_other_results(tmp_path, monkeypatch, capsys):
    def fetch(url):
        if url == GUIDE:
            return _html()
        raise OSError("private-marker")

    monkeypatch.setattr("scripts.check_mod_versions.fetch_metadata", fetch)
    assert main(["--registry", str(_write(tmp_path)), "--online", "convergence",
                 "--online", "the-hollow-throne"]) == 2
    raw = capsys.readouterr().out
    assert "private-marker" not in raw
    report = json.loads(raw)
    assert report["live_failures"] == ["convergence"]
    assert report["datasets"]["convergence"]["source_status"] == "live_check_failed"
    assert report["datasets"]["the-hollow-throne"]["source_status"] == "live"


def test_repack_with_the_same_version_and_a_new_translation_is_detected(tmp_path, monkeypatch):
    reviewed = tomllib.loads(compare.PINS.read_text(encoding="utf-8"))["convergence"]
    files = {key: {"sha256": digest} for key, digest in reviewed["files"].items()}
    files["regulation"] = {"sha256": "0" * 64}
    live = {
        "commit_sha": "f" * 40, "file_count": 4093, "version": reviewed["version"],
        "manifest_sha256": "0" * 64, "sources": files,
        "translation": {"version": reviewed["version"], "tag": "test", "sha256": "1" * 64},
    }
    monkeypatch.setitem(compare.LIVE, "convergence", lambda _: live)
    report = compare.version_report(
        _write(tmp_path, mod="convergence-" + reviewed["version"]), online=["convergence"], fetch=lambda _: b"",
    )
    row = report["datasets"]["convergence"]
    assert row["comparison"] == "version_label_matches" and row["translation_label_matches"]
    assert {"files.regulation", "manifest_sha256", "translation_sha256"} <= set(row["changes_since_review"])
    assert compare.needs_review(report)


def test_unregistered_future_datasets_do_not_require_local_inputs(tmp_path):
    path = _write(tmp_path)
    root = json.loads(path.read_text(encoding="utf-8"))
    root["datasets"] = []
    root["base"]["identity"]["release"] = tomllib.loads(compare.PINS.read_text(encoding="utf-8"))["eldenring"]["version"]
    path.write_text(json.dumps(root), encoding="utf-8")
    assert not compare.needs_review(compare.version_report(path))
    root["datasets"].append({"id": "private-marker", "publication": _publication("private-marker", "test")})
    path.write_text(json.dumps(root), encoding="utf-8")
    report = compare.version_report(path)
    assert report["untracked_registrations"] == 1 and "private-marker" not in json.dumps(report)
    assert compare.needs_review(report)


def test_fixed_author_urls_are_the_only_allowed_requests(monkeypatch):
    monkeypatch.setattr(http.request, "build_opener", lambda *_: pytest.fail("unexpected network"))
    for url in ("http://thehollowthrone.top/", GUIDE + "file", HEAD_URL + "?test", "https://example.test/"):
        with pytest.raises(ValueError, match="unsupported"):
            http.fetch_metadata(url)
    assert http._NoRedirect().redirect_request(None) is None


@pytest.mark.parametrize("case", ["valid", "large", "redirect", "status", "mime", "encoding", "empty"])
def test_metadata_reads_are_bounded_and_strict(monkeypatch, case):
    request_body = b"x" * (http._MAX_BYTES + 1) if case == "large" else _html()
    response = BytesIO(b"" if case == "empty" else request_body)
    response.headers = Message()
    response.headers["Content-Type"] = "application/octet-stream" if case == "mime" else "text/html; charset=UTF-8"
    if case == "encoding":
        response.headers["Content-Encoding"] = "gzip"
    response.status = 206 if case == "status" else 200
    response.url = GUIDE + "other" if case == "redirect" else GUIDE

    def open_response(req, *, timeout):
        assert req.full_url == GUIDE and timeout > 0
        assert req.data is None and req.get_header("Authorization") is None
        return response

    monkeypatch.setattr(http.request, "build_opener", lambda *_: SimpleNamespace(open=open_response))
    if case == "valid":
        assert http.fetch_metadata(GUIDE) == request_body
    else:
        with pytest.raises(ValueError, match="unavailable or invalid"):
            http.fetch_metadata(GUIDE)
    assert response.closed
