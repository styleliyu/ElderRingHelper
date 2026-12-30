"""Manual claims and mechanic declarations must bind exactly the evidence projected."""
from collections import Counter, defaultdict
from copy import deepcopy
from hashlib import sha256
import json
from pathlib import Path

import pytest

from elden_rag.ingest.mechanics import load_mechanic_declarations, load_tutorial_claims
from elden_rag.ingest.tht_snapshot import inject_mechanics_into_snapshot, project_tutorial_claims


_DATASET = "the-hollow-throne"
_DIGEST = "sha256:" + "1" * 64
_CLAIM = dict(claim_id="guide", dataset=_DATASET, release="r1", mode="standard", subject="item",
              predicate="acquisition_route", value="Find the key", page_or_table="p1",
              review_status="approved", source_digest=_DIGEST)
_MECHANIC = dict(mechanic_id="er:mechanic:test", dataset_id=_DATASET, release="r1",
                 status="published", name_zh="规则", summary_zh="说明",
                 rules=[dict(title="规则", description="条件")], evidence_level="author_manual",
                 source_refs=[dict(source_id="manual", locator="source", revision="r1")])


def _snapshot():
    return dict(entity_map={"item": {"source_refs": []}}, entities=[], aliases_by_entity=defaultdict(list),
                acquisitions=[], enrichments=[])


def _inputs(folder: Path):
    path = folder / "declarations.jsonl"
    claims = folder / "tutorial-claims.jsonl"
    manifest = folder / "manifest.json"
    path.write_bytes(json.dumps(_MECHANIC).encode() + b"\r\n")
    claims.write_bytes(json.dumps(_CLAIM).encode() + b"\r\n")
    manifest.write_bytes(json.dumps(dict(dataset_id=_DATASET, release="r1", manual_source_digest=_DIGEST)).encode())
    return path, claims, manifest


@pytest.mark.parametrize("array", [False, True])
@pytest.mark.parametrize("record,field,earlier,loader", [
    (_MECHANIC, "status", "excluded", load_mechanic_declarations),
    (_CLAIM, "review_status", "excluded", load_tutorial_claims),
])
def test_conflicting_review_fields_cannot_promote_an_excluded_record(
    tmp_path, array, record, field, earlier, loader,
):
    path = tmp_path / "ambiguous.json"
    text = json.dumps({field: earlier})[:-1] + ", " + json.dumps(record)[1:]
    path.write_text("[" + text + "]" if array else text, encoding="utf-8")
    with pytest.raises(ValueError, match="duplicate JSON key"):
        loader(path)


@pytest.mark.parametrize("field", ["source_id", "revision", "locator"])
def test_blank_proof_does_not_satisfy_published_mechanic(tmp_path, field):
    path, _, _ = _inputs(tmp_path)
    data = deepcopy(_MECHANIC)
    data["source_refs"][0][field] = "  "
    path.write_bytes(json.dumps(data).encode())
    with pytest.raises(ValueError):
        load_mechanic_declarations(path)


@pytest.mark.parametrize("version", [True, 1.0])
@pytest.mark.parametrize("record,loader", [(_MECHANIC, load_mechanic_declarations), (_CLAIM, load_tutorial_claims)])
def test_schema_version_cannot_be_a_boolean_or_float(tmp_path, version, record, loader):
    path = tmp_path / "version.json"
    path.write_bytes(json.dumps(dict(record, schema_version=version)).encode())
    with pytest.raises(ValueError):
        loader(path)


@pytest.mark.parametrize("field", ["claim_id", "page_or_table", "value", "source_digest"])
def test_blank_reviewed_claim_has_no_usable_proof(tmp_path, field):
    path = tmp_path / "claims.json"
    path.write_bytes(json.dumps(dict(_CLAIM, **{field: " " * 20})).encode())
    with pytest.raises(ValueError):
        load_tutorial_claims(path)


def test_projection_hashes_the_exact_bytes_parsed_once(tmp_path, monkeypatch):
    path, claims, manifest = _inputs(tmp_path)
    hashes = [sha256(p.read_bytes()).hexdigest() for p in (path, claims)]
    original = Path.open
    reads = Counter()

    def count(p, *args, **kwargs):
        reads[p] += 1
        return original(p, *args, **kwargs)

    monkeypatch.setattr(Path, "open", count)
    snapshot = _snapshot()
    digest, count_mechanics = inject_mechanics_into_snapshot(snapshot, path, "r1")
    assert count_mechanics == 1 and len(snapshot["acquisitions"]) == 1
    assert digest == sha256("".join(hashes).encode()).hexdigest()
    assert reads == {path: 1, claims: 1, manifest: 1}


@pytest.mark.parametrize("fault", ["digest", "subject", "language", "manifest", "declaration"])
def test_bad_later_input_does_not_leave_a_partial_manual_route_on_retry(tmp_path, fault):
    path, claims, manifest = _inputs(tmp_path)
    late = dict(_CLAIM, claim_id="second")
    if fault == "digest":
        late["source_digest"] = "sha256:" + "2" * 64
    elif fault == "subject":
        late["subject"] = "missing"
    elif fault == "language":
        late["locale"] = "en"
    elif fault == "manifest":
        manifest.write_bytes(b'{"release":"stale",' + manifest.read_bytes()[1:])
    else:
        path.write_bytes(b"{}")
    claims.write_bytes(json.dumps([_CLAIM, late]).encode())
    snapshot = _snapshot()
    with pytest.raises(ValueError):
        inject_mechanics_into_snapshot(snapshot, path, "r1")
    assert snapshot == _snapshot()
    _inputs(tmp_path)
    assert inject_mechanics_into_snapshot(snapshot, path, "r1")[1] == 1
    assert len(snapshot["acquisitions"]) == len(snapshot["entity_map"]["item"]["source_refs"]) == 1


def test_foreign_unapproved_and_nonstandard_claims_still_skip(tmp_path):
    _, claims, _ = _inputs(tmp_path)
    claims.write_bytes(json.dumps([
        dict(_CLAIM, claim_id="other", release="r2"),
        dict(_CLAIM, claim_id="random", mode="randomizer"),
        dict(_CLAIM, claim_id="excluded", review_status="excluded"),
        dict(_CLAIM, claim_id="pending", review_status="pending_review"),
    ]).encode())
    snapshot = _snapshot()
    assert project_tutorial_claims(snapshot, claims, _DATASET, "r1") == sha256(claims.read_bytes()).hexdigest()
    assert snapshot == _snapshot()
