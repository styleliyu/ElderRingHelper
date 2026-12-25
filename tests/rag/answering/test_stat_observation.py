"""Repeated observations are compared independently of their row IDs."""
from __future__ import annotations

import pytest

from elden_rag.answering import EvidenceCandidate, audit_citations, build_evidence_bundle
from elden_rag.domain.answer import Evidence, ProviderOutput


def _stat(key: str, **fact) -> Evidence:
    return Evidence(
        evidence_id=key, entity_id="item", evidence_type="stat", build_id="build",
        game_version="fixture", publicly_releasable=True,
        structured_fact={"stat_id": f"row:{key}", "context": "pve", "weight": 8, **fact},
        source_refs=[{"source_id": "reference", "revision": "one"}],
    )


def _claim(*ids: str, confidence: str = "supported") -> ProviderOutput:
    return ProviderOutput(status="ok", answer="Weight.", claims=[
        {"claim_id": "weight", "text": "Weight.", "evidence_ids": ids, "confidence": confidence}
    ])


@pytest.mark.parametrize("limit", [1, 2])
def test_equal_observations_dont_become_conflicts_just_because_the_row_ids_differ(limit: int) -> None:
    records = [_stat("a"), _stat("b")]
    bundle = build_evidence_bundle(records, query="weight", max_evidence=limit)
    assert bundle.status == "ready"
    assert not bundle.diagnostics["conflicts"]
    assert bundle.evidence == tuple(records[:limit])
    assert audit_citations(_claim("a"), bundle).passed
    assert audit_citations(_claim("a"), bundle.model_copy(update={"diagnostics": {}})).passed


@pytest.mark.parametrize("extra", [
    {"weight": 9},
    {"weight": 8.0},
    {"weight": 9, "stat_id": "row:a"},
    {"weight": 8, "stat_id": None},
    {"weight": 8, "stat_id": " "},
    {"fp_cost": 8},
    {"requirements": {"strength": 3}},
])
def test_missing_identity_or_any_other_changed_value_remains_a_conflict(extra) -> None:
    bundle = build_evidence_bundle([_stat("a"), _stat("b", **extra)], query="weight")
    assert bundle.diagnostics["conflicts"]
    assert not audit_citations(_claim("a"), bundle).passed
    assert not audit_citations(_claim("a"), bundle.model_copy(update={"diagnostics": {}})).passed


@pytest.mark.parametrize("change", ["visibility", "source", "strength", "chunk"])
def test_repeated_ids_only_relax_exactly_matching_provenance(change: str) -> None:
    other = _stat("b")
    reference = other.source_refs[0].model_copy(update={"revision": "another"})
    updates = {
        "visibility": {"publicly_releasable": False},
        "source": {"source_refs": (reference,)},
        "strength": {"strength": "cooccurrence"},
        "chunk": {"chunk_id": "another"},
    }
    bundle = build_evidence_bundle([_stat("a"), other.model_copy(update=updates[change])], query="weight")
    assert bundle.diagnostics["conflicts"]
    assert not audit_citations(_claim("a"), bundle).passed


@pytest.mark.parametrize("explicit", ["candidate", "fact"])
def test_explicit_conflict_is_retained_even_for_equal_looking_values(explicit: str) -> None:
    if explicit == "candidate":
        items = [EvidenceCandidate(_stat(key), conflict_group_id="declared") for key in ("a", "b")]
    else:
        items = [_stat(key, conflict_group_id="declared") for key in ("a", "b")]
    bundle = build_evidence_bundle(items, query="weight")
    assert bundle.diagnostics["conflicts"]
    assert not audit_citations(_claim("a"), bundle).passed
    assert audit_citations(_claim("a", "b", confidence="qualified"), bundle).passed


def test_a_third_value_cannot_be_hidden_by_two_equivalent_observations() -> None:
    items = [_stat("a"), _stat("b"), _stat("c", weight=9)]
    partial = build_evidence_bundle(items, query="weight", max_evidence=2)
    assert partial.status == "insufficient_evidence"
    complete = build_evidence_bundle(items, query="weight")
    assert not audit_citations(_claim("a", "b", confidence="qualified"), complete).passed
    assert audit_citations(_claim("a", "b", "c", confidence="qualified"), complete).passed


def test_a_pair_of_identifiers_and_no_value_do_not_prove_equal_observations() -> None:
    records = [_stat("a", weight=None), _stat("b", weight=None)]
    partial = build_evidence_bundle(records, query="weight", max_evidence=1)
    assert partial.status == "insufficient_evidence"


@pytest.mark.parametrize("extra", [{"weight": 0}, {"weight": None, "requirements": {"strength": 0}}])
def test_zero_is_an_observed_value(extra) -> None:
    records = [_stat("a", **extra), _stat("b", **extra)]
    assert build_evidence_bundle(records, query="amount", max_evidence=1).status == "ready"
