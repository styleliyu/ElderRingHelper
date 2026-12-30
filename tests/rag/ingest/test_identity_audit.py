"""Only explicit, version-matched decisions can authorize identity reuse."""
import os
from pathlib import Path

import pytest

from elden_rag.ingest import identity_audit as audit


_ID = "er:weapon:11"
_CHILD = "keen:+4"
_MATCH = dict(mapping_status="matched", diff_status="modified", original_entity_id=_ID)
_NEW = dict(mapping_status="new", diff_status="added")


def _decisions(metadata, *, review=None, children=(_CHILD,), vanilla=(_ID,)):
    return audit.build_identity_decisions(
        dataset="the-hollow-throne", release="fixture", mode="standard",
        vanilla_entities=[{"entity_id": eid} for eid in vanilla],
        mod_entities=[{"entity_id": _ID}],
        review={"entities": {_ID: metadata}, **(review or {})},
        vanilla_variants=[(_ID, _CHILD)], mod_variants=[(_ID, key) for key in children],
    )


@pytest.mark.parametrize("metadata", [
    _NEW, dict(_NEW, reason="not a replacement"), dict(_NEW, replacement_of="er:weapon:999"),
    dict(_NEW, compared_dimensions=["reused_id_review"], replacement_of="er:weapon:999"),
    dict(_MATCH, diff_status="added"), dict(_MATCH, diff_status="partial"),
    dict(_MATCH, reviewed=False), dict(_MATCH, revoked=True), dict(_MATCH, withdrawn=True),
    dict(_MATCH, review_status="pending"), dict(_MATCH, replacement_of=_ID),
])
def test_incomplete_or_conflicting_primary_cannot_promote_an_exact_variant(metadata):
    parent, variant = _decisions(metadata)
    assert parent.review_status != "approved"
    assert variant.review_status != "approved"


@pytest.mark.parametrize(("metadata", "relation"), [
    (_MATCH, "same_entity"),
    (dict(_NEW, replacement_of=_ID), "replaced"),
    (dict(_NEW, compared_dimensions=["reused_id_review"]), "replaced"),
    (dict(_NEW, compared_dimensions=["vanilla_placeholder_audit"]), "added"),
])
def test_explicit_replacement_and_reviewed_placeholder_are_distinct(metadata, relation):
    parent, child = _decisions(metadata)
    assert (parent.relation, parent.review_status) == (relation, "approved")
    assert parent.base_id == (None if relation == "added" else _ID)
    assert child.relation == relation


@pytest.mark.parametrize("header", [
    {"target_release": {"game": "eldenring", "dataset": "the-hollow-throne", "release": "old"}},
    {"target_release": {"game": "eldenring", "dataset": "convergence", "release": "fixture"}},
    {"base_release": {"game": "eldenring", "dataset": "convergence", "release": "fixture"}},
    {"mode": "other"}, {"revoked": True}, {"withdrawn": True},
])
def test_review_cannot_be_relabelled_as_the_requested_version(header):
    with pytest.raises(ValueError):
        _decisions(_MATCH, review=header)


def test_unbound_tombstone_remains_pending_and_cannot_authorize_removal():
    tomb = dict(tombstone_id="er:tombstone:missing", original_entity_id="er:goods:999", reason="removed")
    removed, *_ = _decisions(_MATCH, review={"removed_tombstones": [tomb]})
    assert (removed.relation, removed.review_status) == ("unresolved", "pending")


@pytest.mark.parametrize("reason", [True, 42, ["removed"], " pending ", "待定", " "])
def test_tombstone_requires_a_reason_not_a_coercion_or_placeholder(reason):
    tomb = dict(tombstone_id="er:tombstone:missing", original_entity_id=_ID, reason=reason)
    removed, *_ = _decisions(_MATCH, review={"removed_tombstones": [tomb]})
    assert (removed.relation, removed.review_status) == ("unresolved", "pending")


@pytest.mark.parametrize("dimensions", [
    ["vanilla_1.16_raw_check"], ["vanilla_1.17.1_raw_presence_check"],
    ["vanilla_1.17.1_raw_check", "vanilla_1.16_raw_check"],
])
def test_an_approval_flag_cannot_override_mismatched_raw_evidence(dimensions):
    review = {"base_release": dict(game="eldenring", dataset="eldenring", release="1.17.1")}
    decisions = _decisions(dict(_NEW, reviewed=True, compared_dimensions=dimensions), vanilla=(), review=review)
    assert all(row.review_status == "pending" for row in decisions)


def test_reserved_primary_key_cannot_shadow_the_reviewed_parent():
    with pytest.raises(ValueError):
        _decisions(_MATCH, children=("primary",))


@pytest.mark.parametrize("status", [None, [], ["vanilla_1.17.1_raw_presence_check"]])
def test_an_incomplete_vanilla_projection_is_not_proof_of_an_addition(status):
    metadata = dict(_NEW, compared_dimensions=status) if status is not None else _NEW
    parent, child = _decisions(metadata, vanilla=())
    assert parent.review_status == child.review_status == "pending"
    assert child.relation == "unresolved"


def test_raw_absence_and_explicit_replacement_have_separate_variant_requirements():
    metadata = dict(_NEW, compared_dimensions=["vanilla_1.17.1_raw_check"])
    base = dict(game="eldenring", dataset="eldenring", release="1.17.1")
    parent, child = _decisions(metadata, vanilla=(), review={"base_release": base})
    assert parent.relation == child.relation == "added"
    assert parent.review_status == child.review_status == "approved"
    stale = _decisions(metadata, vanilla=(), review={"base_release": dict(base, release="1.16")})
    assert all(row.review_status == "pending" for row in stale)
    parent, child = _decisions(dict(_NEW, replacement_of=_ID), children=("heavy:+25",))
    assert parent.relation == "replaced" and parent.review_status == "approved"
    assert child.relation == "unresolved" and child.review_status == "pending"


@pytest.mark.parametrize("fault", ["sync", "replace"])
def test_last_complete_identity_report_survives_io_failure(tmp_path: Path, monkeypatch, fault):
    path = tmp_path / "identity.jsonl"
    original = audit.write_identity_table(path, _decisions(_MATCH)).read_bytes()

    def fail(*_args):
        raise OSError("injected failure")

    with monkeypatch.context() as failure:
        if fault == "sync":
            failure.setattr(os, "fsync", fail)
        else:
            failure.setattr(Path, "replace", fail)
        with pytest.raises(OSError, match="injected"):
            audit.write_identity_table(path, _decisions(_NEW))
    assert path.read_bytes() == original
    assert list(tmp_path.iterdir()) == [path]


def test_interrupted_incremental_report_preserves_old_bytes_and_retries(tmp_path: Path, monkeypatch):
    path = tmp_path / "identity.jsonl"
    old = audit.write_identity_table(path, _decisions(_MATCH)).read_bytes()
    revised = _decisions(dict(_NEW, replacement_of=_ID))
    original = audit.IdentityDecision.to_dict

    def interrupt_variant(self):
        if self.variant_key == _CHILD:
            raise KeyboardInterrupt
        return original(self)

    with monkeypatch.context() as failure:
        failure.setattr(audit.IdentityDecision, "to_dict", interrupt_variant)
        with pytest.raises(KeyboardInterrupt):
            audit.write_identity_table(path, revised)
    assert path.read_bytes() == old
    assert list(tmp_path.iterdir()) == [path]
    assert audit.write_identity_table(path, revised).read_bytes() != old
