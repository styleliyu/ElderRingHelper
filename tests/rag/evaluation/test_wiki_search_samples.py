"""Public dev lookup and synthetic text batches only. No historical answers or real sessions."""
from __future__ import annotations

from hashlib import sha256
import json

import pytest

from scripts import check_wiki_search_samples as checks

pytestmark = pytest.mark.synthetic_contract


def asset(root, raw, suffix):
    digest = sha256(raw).hexdigest()
    (root / f"{digest}.{suffix}").write_bytes(raw)
    return digest


def receipt(identity, sample):
    fields = ["wiki-search-samples-v1", identity["game"], identity["dataset"], identity["release"],
              sample["session"], sample["group"], sample["query"], sample["annotation_sha256"]]
    return sha256(json.dumps(fields, ensure_ascii=False, separators=(",", ":")).encode("utf-8")).hexdigest()


@pytest.fixture
def batch(tmp_path, monkeypatch):
    monkeypatch.setattr(checks, "ROOT", tmp_path)
    root = tmp_path / "candidate"
    root.mkdir()
    identity = dict(game="eldenring", dataset="eldenring", release="1.17.1")
    sample = dict(session=sha256(b"private-session").hexdigest(), query="Private 蓝杖 +12",
                  group=sha256(b"private-group").hexdigest(),
                  annotation_sha256=asset(root, b"\xffprivate-annotations", "labels"))
    sample["binding_sha256"] = receipt(identity, sample)
    source = dict(kind="player_query", reviewer="private-name", permission="approved_local_evaluation",
                  proof_sha256=asset(root, b"private-permission", "proof"), exposure="unseen")
    return root, {
        "format": "wiki-search-samples-v1", "identity": identity, "sources": {sample["session"]: source},
        "samples": [sample], "prior_use": dict(reviewer="private-operator", queries=[], groups=[],
                                                sessions=[], annotations=[]),
    }


def run(batch, capsys, *, expected=1, pin=None, name="candidate", raw=None):
    root, manifest = batch
    if raw is None:
        raw = json.dumps(manifest, ensure_ascii=False).encode()
    (root / "manifest.json").write_bytes(raw)
    status = checks.main(["--batch", name, "--manifest-sha256", pin or sha256(raw).hexdigest()])
    result = capsys.readouterr()
    assert not result.err and status == expected
    secrets = ["private", "Private", "蓝杖", str(root), "candidate", "eldenring"]
    secrets.extend(s["annotation_sha256"] for s in manifest["samples"])
    assert all(s not in result.out for s in secrets)
    report = json.loads(result.out)
    assert report["independent_evaluation"] == "incomplete"
    assert report["precheck"] == ("checked" if not expected else "blocked")
    return report


def another(batch, **updates):
    root, data = batch
    sample = dict(data["samples"][0], query="私有 蓝杖 +12",
                  annotation_sha256=asset(root, b"another-private-annotation", "labels"))
    sample.update(updates)
    sample["binding_sha256"] = receipt(data["identity"], sample)
    data["samples"].append(sample)
    return sample


def test_paraphrases_stay_together_and_answers_remain_opaque(batch, capsys):
    root, data = batch
    another(batch)
    (root / "manifest.json").write_bytes(json.dumps(data, ensure_ascii=False).encode())
    before = {p: p.read_bytes() for p in root.iterdir()}
    assert run(batch, capsys, expected=0) == {
        "queries": 2, "sessions": 1, "equivalence_groups": 1, "precheck": "checked",
        "independent_evaluation": "incomplete",
    }
    assert before == {p: p.read_bytes() for p in root.iterdir()}


@pytest.mark.parametrize("blank", ["", "　", " \t ", "\u3164\ufe0f", "\u200b"])
def test_group_identifier_must_be_visible(blank):
    with pytest.raises(checks.Blocked, match="invalid_group"):
        checks.group_digest(blank)


@pytest.mark.parametrize("field", ["session", "group"])
def test_consistently_bound_empty_identifier_is_not_a_sampling_unit(batch, capsys, field):
    _, manifest = batch
    sample = manifest["samples"][0]
    empty = sha256(b"").hexdigest()
    if field == "session":
        manifest["sources"][empty] = manifest["sources"].pop(sample["session"])
    sample[field] = empty
    sample["binding_sha256"] = receipt(manifest["identity"], sample)
    assert run(batch, capsys)["reason"] == "invalid_" + field


def test_normalization_preserves_signs_numeric_constraints_and_decimal_points():
    key = checks.query_digest
    assert key("ＰＲＩＶＡＴＥ、蓝杖　＋１２？") == key("private 蓝杖 + 12")
    assert key("重量 ＜ ５．３") == key("重量<5.3")
    assert len({key("重量" + s) for s in ("+12", "12", "<12", ">12", ">=12", "<=12", "1.2")}) == 7


@pytest.mark.parametrize("query", [
    "", "， ; /", " + ?", "\u3164\ufe0f", "a\u200b", "\x00",
    "\t \r\n\u3000", "\u2800\u115f\u1160\uffa0", "\ufeff\u2060\u200b",
])
def test_empty_or_invisible_queries_are_not_blind_samples(batch, capsys, query):
    batch[1]["samples"][0]["query"] = query
    assert run(batch, capsys)["reason"] == "invalid_query"


@pytest.mark.parametrize("value", [None, 5, False, ["private"], {"private": "value"}])
def test_non_text_input_is_never_coerced_or_echoed(batch, capsys, value):
    batch[1]["samples"][0]["query"] = value
    assert run(batch, capsys)["reason"] == "invalid_manifest_or_file"


def test_text_queries_do_not_inherit_suggestion_length_limit(batch, capsys):
    _, data = batch
    sample = data["samples"][0]
    sample["query"] = "蓝" * 201
    sample["binding_sha256"] = receipt(data["identity"], sample)
    assert run(batch, capsys, expected=0)["queries"] == 1


@pytest.mark.parametrize("field,reason", [
    ("queries", "exposed_sample"), ("groups", "exposed_group"),
    ("sessions", "exposed_session"), ("annotations", "exposed_sample"),
])
def test_prior_use_rejects_the_entire_batch(batch, capsys, field, reason):
    _, manifest = batch
    sample = another(batch)
    manifest["prior_use"][field].append(dict(
        queries=checks.query_digest("私有，蓝杖＋１２？"), groups=checks.group_digest("  Private-GROUP "),
        sessions=sample["session"], annotations=sample["annotation_sha256"],
    )[field])
    assert run(batch, capsys)["reason"] == reason


@pytest.mark.parametrize("suite", ("p1", "p2_1", "p2_5"))
def test_public_dev_queries_and_equivalence_groups_are_automatically_blocked(batch, capsys, suite):
    record = checks.dev.load_questions(suite)[1][0]
    _, data = batch
    sample = data["samples"][0]
    original = sample["query"]
    sample["query"] = record["query"].upper() + " ？"
    sample["binding_sha256"] = receipt(data["identity"], sample)
    assert run(batch, capsys)["reason"] == "exposed_sample"
    sample["query"] = original
    sample["group"] = checks.group_digest(record["equivalence_group"])
    sample["binding_sha256"] = receipt(data["identity"], sample)
    assert run(batch, capsys)["reason"] == "exposed_group"


def test_known_probes_and_only_the_three_public_suites_are_read(batch, capsys, monkeypatch):
    seen = []
    original = checks.dev.load_questions

    def load(suite):
        seen.append(suite)
        return original(suite)

    monkeypatch.setattr(checks.dev, "load_questions", load)
    batch[1]["samples"][0]["query"] = " HEAVY   Greatswords＋１２？"
    assert run(batch, capsys)["reason"] == "exposed_sample"
    assert seen == ["p1", "p2_1", "p2_5"]


@pytest.mark.parametrize("field", ["query", "annotation_sha256"])
def test_duplicate_labels_or_normalized_queries_are_not_independent(batch, capsys, field):
    original = batch[1]["samples"][0]
    other = another(batch)
    other[field] = original[field].upper() + "？" if field == "query" else original[field]
    assert run(batch, capsys)["reason"] == "duplicate_sample"


@pytest.mark.parametrize("field", ["session", "query", "group", "edition", "labels", "binding"])
def test_annotator_receipt_prevents_reassigning_opaque_answers(batch, capsys, field):
    _, data = batch
    sample = data["samples"][0]
    if field == "edition":
        data["identity"].update(dataset="reforged-guide", release=checks.CURRENT_ATLAS["reforged-guide"][0])
    elif field == "labels":
        other = another(batch)
        key = "annotation_sha256"
        other[key], sample[key] = sample[key], other[key]
    elif field == "binding":
        sample["binding_sha256"] = "a" * 64
    elif field == "session":
        data["sources"]["b" * 64] = data["sources"].pop(sample[field])
        sample[field] = "b" * 64
    else:
        sample[field] = sample[field].upper() if field == "query" else "a" * 64
    assert run(batch, capsys)["reason"] == "annotation_mismatch"


@pytest.mark.parametrize("field,value,reason", [
    ("kind", "synthetic", "unsupported_source"), ("permission", "pending", "unapproved_permission"),
    ("exposure", "dev", "exposed_session"), ("reviewer", "未知", "missing_review"),
    ("reviewer", "Ｔ\ufe0fＢＤ", "missing_review"), ("reviewer", "   ", "missing_review"),
])
def test_source_needs_real_review_and_local_evaluation_permission(batch, capsys, field, value, reason):
    next(iter(batch[1]["sources"].values()))[field] = value
    assert run(batch, capsys)["reason"] == reason


def test_history_review_exact_source_set_release_and_nonempty_batch_required(batch, capsys):
    _, data = batch
    data["prior_use"]["reviewer"] = "pending"
    assert run(batch, capsys)["reason"] == "missing_review"
    data["prior_use"]["reviewer"] = "private-reviewer"
    data["sources"].clear()
    assert run(batch, capsys)["reason"] == "source_mismatch"
    data["identity"]["release"] = "unregistered"
    assert run(batch, capsys)["reason"] == "wrong_release"
    data["samples"].clear()
    assert run(batch, capsys)["reason"] == "no_samples"


@pytest.mark.parametrize("suffix,role", [("proof", "permission"), ("labels", "annotation")])
def test_empty_changed_or_missing_file_cannot_pass(batch, capsys, suffix, role):
    path = next(batch[0].glob(f"*.{suffix}"))
    path.write_bytes(b"")
    assert run(batch, capsys)["reason"] == f"empty_{role}"
    path.write_bytes(b"private change")
    assert run(batch, capsys)["reason"] == f"{role}_digest_mismatch"
    path.unlink()
    assert run(batch, capsys)["reason"] == f"missing_{role}"


def test_current_or_previously_used_labels_cannot_supply_permission(batch, capsys):
    root, data = batch
    source = next(iter(data["sources"].values()))
    source["proof_sha256"] = asset(root, b" \r\n\t", "proof")
    assert run(batch, capsys)["reason"] == "empty_permission"
    source["proof_sha256"] = data["samples"][0]["annotation_sha256"]
    assert run(batch, capsys)["reason"] == "reused_artifact"
    source["proof_sha256"] = "d" * 64
    data["prior_use"]["annotations"].append(source["proof_sha256"])
    assert run(batch, capsys)["reason"] == "reused_artifact"


@pytest.mark.parametrize("field", ["queries", "sessions", "groups"])
@pytest.mark.parametrize("as_proof", [False, True])
def test_historical_input_cannot_be_used_as_labels_or_permission(batch, capsys, field, as_proof):
    _, data = batch
    proof = next(iter(data["sources"].values()))["proof_sha256"]
    data["prior_use"][field].append(proof if as_proof else data["samples"][0]["annotation_sha256"])
    assert run(batch, capsys)["reason"] == "reused_artifact"


def test_missing_batch_pin_duplicate_key_and_unknown_fields_are_blocked(batch, capsys):
    assert checks.main(["--batch", "absent"]) == 1
    assert json.loads(capsys.readouterr().out)["reason"] == "missing_batch_or_file"
    assert checks.main([]) == 1
    assert json.loads(capsys.readouterr().out)["reason"] == "missing_or_invalid_pin"
    assert run(batch, capsys, pin="0" * 64)["reason"] == "manifest_digest_mismatch"
    manifest = json.dumps(batch[1]).encode()
    for raw in (b'{"samples":[],' + manifest[1:], b'{"private":2,' + manifest[1:], b"private-invalid"):
        assert run(batch, capsys, raw=raw)["reason"] == "invalid_manifest_or_file"


@pytest.mark.parametrize("name", ["../private", "/private", "C:\\private", "//private/share", "nul", "file:stream"])
def test_batch_name_cannot_select_an_external_path(batch, capsys, name):
    assert run(batch, capsys, name=name)["reason"] == "invalid_batch"


@pytest.mark.parametrize("name", ["manifest.json", "*.proof", "*.labels"])
def test_private_inputs_cannot_be_hardlinked(batch, capsys, name):
    root, _ = batch
    run(batch, capsys, expected=0)
    try:
        (root.parent / "second-name").hardlink_to(next(root.glob(name)))
    except OSError as exc:
        pytest.skip(f"Hard links unavailable on temporary filesystem: {exc}")
    assert run(batch, capsys)["reason"] == "linked_input"


def test_linked_inputs_are_blocked(batch, capsys, monkeypatch):
    path = next(batch[0].glob("*.labels"))
    original = type(path).is_symlink
    monkeypatch.setattr(type(path), "is_symlink", lambda p: p == path or original(p))
    assert run(batch, capsys)["reason"] == "invalid_manifest_or_file"


def test_malformed_options_cannot_echo_private_arguments(capsys):
    assert checks.main(["--private-name"]) == 1
    result = capsys.readouterr()
    assert not result.err and "private" not in result.out
    assert json.loads(result.out)["reason"] == "invalid_arguments"
