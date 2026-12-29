"""Synthetic preflight inputs only. No game assets, browser or private annotations."""
from __future__ import annotations

from hashlib import sha256
import json
import struct
import zlib

import pytest

from scripts import check_wiki_visual_samples as checks

pytestmark = pytest.mark.synthetic_contract


def png(tone: int, *, size: int = 16) -> bytes:
    def chunk(kind: bytes, data: bytes) -> bytes:
        return struct.pack(">I", len(data)) + kind + data + struct.pack(">I", zlib.crc32(kind + data))

    header = struct.pack(">IIBBBBB", size, size, 8, 0, 0, 0, 0)
    rows = (b"\0" + bytes([tone]) * size) * size
    data = zlib.compress(rows, level=0)
    return b"\x89PNG\r\n\x1a\n" + chunk(b"IHDR", header) + chunk(b"IDAT", data) + chunk(b"IEND", b"")


def asset(path, raw, suffix):
    digest = sha256(raw).hexdigest()
    (path / f"{digest}.{suffix}").write_bytes(raw)
    return digest


@pytest.fixture
def bundle(tmp_path, monkeypatch):
    monkeypatch.setattr(checks, "ROOT", tmp_path)
    root = tmp_path / "candidate"
    root.mkdir()
    sample = dict(group=asset(root, png(2), "origin"), extension="png", image_sha256=asset(root, png(0), "png"),
                  annotation_sha256=asset(root, b"private-labels\xff", "labels"))
    source = dict(kind="game_capture", permission="approved_local_evaluation",
                  reviewer="private-reviewer", proof_sha256=asset(root, b"private-proof", "proof"), exposure="unseen")
    return root, {
        "format": "wiki-visual-samples-v1",
        "identity": dict(game="eldenring", dataset="eldenring", release="1.17.1"),
        "sources": {sample["group"]: source}, "samples": [sample],
        "prior_use": dict(reviewer="private-operator", groups=[], images=[], annotations=[]),
    }


def run(bundle, capsys, *, pin=None, batch="candidate", raw=None, expected=1):
    root, manifest = bundle
    if raw is None:
        raw = json.dumps(manifest).encode()
    (root / "manifest.json").write_bytes(raw)
    result = checks.main(["--batch", batch, "--manifest-sha256", pin or sha256(raw).hexdigest()])
    output = capsys.readouterr()
    assert result == expected and not output.err
    assert all(secret not in output.out for secret in ("private", str(root), "candidate", "eldenring", ".png"))
    report = json.loads(output.out)
    assert report["independent_evaluation"] == "incomplete"
    assert report["precheck"] == ("checked" if expected == 0 else "blocked")
    return report


def test_two_captures_in_one_group_leave_blind_labels_opaque_and_unchanged(bundle, capsys):
    root, manifest = bundle
    second = dict(manifest["samples"][0], image_sha256=asset(root, png(1), "png"),
                  annotation_sha256=asset(root, b"private-second-labels", "labels"))
    manifest["samples"].append(second)
    before = {p: p.read_bytes() for p in root.iterdir()}
    assert run(bundle, capsys, expected=0) == {
        "precheck": "checked", "screenshots": 2, "source_groups": 1, "independent_evaluation": "incomplete",
    }
    assert before == {p: p.read_bytes() for p in root.iterdir() if p.name != "manifest.json"}


def test_missing_or_empty_batch_cannot_pass(bundle, capsys):
    assert checks.main(["--batch", "absent"]) == 1
    assert json.loads(capsys.readouterr().out)["reason"] == "missing_batch_or_file"
    bundle[1]["samples"].clear()
    assert run(bundle, capsys)["reason"] == "no_samples"


@pytest.mark.parametrize("key", ["groups", "images", "annotations"])
def test_prior_use_excludes_entire_source_and_renamed_files(bundle, capsys, key):
    _, manifest = bundle
    sample = manifest["samples"][0]
    field = {"groups": "group", "images": "image_sha256", "annotations": "annotation_sha256"}[key]
    manifest["prior_use"][key].append(sample[field])
    assert run(bundle, capsys)["reason"] == ("exposed_group" if key == "groups" else "exposed_sample")


@pytest.mark.parametrize("key,value,reason", [
    ("kind", "gallery", "unsupported_source"), ("kind", "synthetic", "unsupported_source"),
    ("permission", "pending", "unapproved_permission"), ("permission", "revoked", "unapproved_permission"),
    ("exposure", "dev", "exposed_group"), ("exposure", "previously_evaluated", "exposed_group"),
    ("reviewer", "待定", "missing_review"),
])
def test_requires_declared_origin_permissions_and_non_exposure(bundle, capsys, key, value, reason):
    next(iter(bundle[1]["sources"].values()))[key] = value
    assert run(bundle, capsys)["reason"] == reason


@pytest.mark.parametrize("scope", ["prior_use", "source"])
@pytest.mark.parametrize("name", [
    "\u200b", "\u2060", "\ufeff", "\ufe0f", "\u200b待定", "待\u200b定", "Ｎ／Ａ", "ＴＢＤ", "未审核",
    "\u115f", "\u1160", "\u3164", "\uffa0", "待\ufe0f定", "未\u034f审核", "N\U000e0100/A",
    "T\u180bBD", "\u17b4pending", "待\u2800定", "™", "№\u3164",
])
def test_hidden_or_placeholder_reviewer_blocks_the_whole_batch(bundle, capsys, scope, name):
    manifest = bundle[1]
    row = manifest["prior_use"] if scope == "prior_use" else next(iter(manifest["sources"].values()))
    row["reviewer"] = name
    assert run(bundle, capsys)["reason"] == "missing_review"


@pytest.mark.parametrize("name", ["李明", "김민준", "葛\U000e0100城", "ᠪ\u180bᠠᠲᠤ", "Мари́я", "नीरज", "أمل", "Jean-Luc"])
def test_reviewer_names_keep_meaningful_multilingual_marks(bundle, capsys, name):
    manifest = bundle[1]
    manifest["prior_use"]["reviewer"] = name
    next(iter(manifest["sources"].values()))["reviewer"] = name
    run(bundle, capsys, expected=0)


@pytest.mark.parametrize("suffix,kind", [
    ("png", "image"), ("labels", "annotation"), ("proof", "permission"), ("origin", "origin"),
])
def test_tampered_missing_and_empty_inputs_are_blocked(bundle, capsys, suffix, kind):
    path = next(bundle[0].glob(f"*.{suffix}"))
    path.write_bytes(b"private-change")
    assert run(bundle, capsys)["reason"] == f"{kind}_digest_mismatch"
    path.write_bytes(b"")
    assert run(bundle, capsys)["reason"] == f"empty_{kind}"
    path.unlink()
    assert run(bundle, capsys)["reason"] == f"missing_{kind}"


def test_refuses_missing_pin_tampering_and_ambiguous_manifest_without_echoing_inputs(bundle, capsys):
    assert checks.main([]) == 1
    assert json.loads(capsys.readouterr().out)["reason"] == "missing_or_invalid_pin"
    assert run(bundle, capsys, pin="0" * 64)["reason"] == "manifest_digest_mismatch"
    raw = json.dumps(bundle[1]).encode()
    for invalid in (b'{"private-field":42,' + raw[1:], b'{"samples":[],' + raw[1:], b'private-invalid'):
        assert run(bundle, capsys, raw=invalid)["reason"] == "invalid_manifest_or_file"


def test_rejects_wrong_release_missing_source_and_duplicate_files(bundle, capsys):
    _, manifest = bundle
    original = manifest["identity"].copy()
    manifest["identity"]["release"] = "unregistered"
    assert run(bundle, capsys)["reason"] == "wrong_release"
    manifest["identity"] = original
    other = "1" * 64
    manifest["samples"].append(dict(manifest["samples"][0], group=other))
    assert run(bundle, capsys)["reason"] == "source_mismatch"
    manifest["sources"][other] = next(iter(manifest["sources"].values()))
    assert run(bundle, capsys)["reason"] == "duplicate_sample"


def test_original_can_be_its_own_input_but_a_used_image_cannot_become_a_new_source(bundle, capsys):
    root, manifest = bundle
    sample = manifest["samples"][0]
    next(root.glob("*.origin")).unlink()
    sample["group"] = sample["image_sha256"]
    manifest["sources"] = {sample["group"]: next(iter(manifest["sources"].values()))}
    run(bundle, capsys, expected=0)
    manifest["prior_use"]["images"].append(sample["image_sha256"])
    assert run(bundle, capsys)["reason"] == "exposed_group"


def test_image_cannot_double_as_its_own_permission_or_annotation(bundle, capsys):
    sample = bundle[1]["samples"][0]
    sample["annotation_sha256"] = sample["image_sha256"]
    assert run(bundle, capsys)["reason"] == "reused_artifact"


@pytest.mark.parametrize("prior,field", [
    ("groups", "annotation_sha256"), ("images", "annotation_sha256"),
    ("annotations", "group"), ("annotations", "image_sha256"),
    ("groups", "proof_sha256"), ("images", "proof_sha256"), ("annotations", "proof_sha256"),
])
def test_historical_artifacts_cannot_change_roles(bundle, capsys, prior, field):
    _, manifest = bundle
    source = next(iter(manifest["sources"].values()))
    record = source if field == "proof_sha256" else manifest["samples"][0]
    manifest["prior_use"][prior].append(record[field])
    assert run(bundle, capsys)["reason"] == "reused_artifact"


@pytest.mark.parametrize("raw", [
    pytest.param(b" ", id="space"),
    pytest.param(b"\r\n\t" * 5000, id="multiple-blocks"),
    pytest.param("\ufeff\u3000\xa0\n".encode(), id="unicode-whitespace"),
])
def test_whitespace_cannot_serve_as_permission_even_if_the_digest_matches(bundle, capsys, raw):
    root, manifest = bundle
    next(iter(manifest["sources"].values()))["proof_sha256"] = asset(root, raw, "proof")
    assert run(bundle, capsys)["reason"] == "empty_permission"


@pytest.mark.parametrize("raw", [b"not a screenshot", b"\x89PNG\r\n\x1a\n", b"RIFF1234WAVE"])
def test_separate_original_requires_a_supported_image_header(bundle, capsys, raw):
    root, manifest = bundle
    sample = manifest["samples"][0]
    old = sample["group"]
    sample["group"] = asset(root, raw, "origin")
    manifest["sources"][sample["group"]] = manifest["sources"].pop(old)
    assert run(bundle, capsys)["reason"] == "unsupported_origin"


def test_multiple_originals_can_share_binary_permission_and_only_inputs_have_upload_limits(bundle, capsys):
    root, manifest = bundle
    source = next(iter(manifest["sources"].values()))
    source["proof_sha256"] = asset(root, b" " * 9000 + b"\xff\x00", "proof")
    capture = png(3, size=1500)
    assert len(capture) > 2 * 1024 * 1024
    group = asset(root, capture, "origin")
    manifest["sources"][group] = dict(source)
    manifest["samples"].append(dict(
        group=group, extension="png", image_sha256=asset(root, png(3), "png"),
        annotation_sha256=asset(root, b"private-other-labels", "labels"),
    ))
    assert run(bundle, capsys, expected=0)["source_groups"] == 2
    manifest["samples"][1]["image_sha256"] = asset(root, capture, "png")
    assert run(bundle, capsys)["reason"] == "unsupported_image"


@pytest.mark.parametrize("name", ["../private", "C:\\private", "//private/share", "nul", "file:stream"])
def test_batch_cannot_address_another_directory_or_device(bundle, capsys, name):
    assert run(bundle, capsys, batch=name)["reason"] == "invalid_batch"


@pytest.mark.parametrize("args", [
    ["--private-switch"], ["--batch", "private-batch", "--manifest-sha256"],
    ["--manifest-sha256", "private-pin", "private-path"], ["--manifest-sha", "private-pin"],
])
def test_invalid_arguments_cannot_echo_private_values(capsys, args):
    assert checks.main(args) == 1
    out = capsys.readouterr()
    assert not out.err and "private" not in out.out
    assert json.loads(out.out) == {
        "precheck": "blocked", "independent_evaluation": "incomplete", "reason": "invalid_arguments",
    }


def test_symlink_is_rejected_even_if_target_hash_matches(bundle, capsys, monkeypatch):
    root, _ = bundle
    path = next(root.glob("*.labels"))
    target = root.parent / "private"
    path.rename(target)
    try:
        path.symlink_to(target)
    except OSError:
        # Non-developer Windows accounts cannot create symlinks.
        target.rename(path)
        original = type(path).is_symlink
        monkeypatch.setattr(type(path), "is_symlink", lambda p: p == path or original(p))
    assert run(bundle, capsys)["reason"] == "invalid_manifest_or_file"


@pytest.mark.parametrize("problem", ["unknown-format", "oversize"])
def test_browser_upload_constraints_are_checked_before_evaluation(bundle, capsys, problem):
    root, manifest = bundle
    payload = b"not an image" if problem == "unknown-format" else png(0) + bytes(2 * 1024 * 1024)
    manifest["samples"][0]["image_sha256"] = asset(root, payload, "png")
    assert run(bundle, capsys)["reason"] == "unsupported_image"
