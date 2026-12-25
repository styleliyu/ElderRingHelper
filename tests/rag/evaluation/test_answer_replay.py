"""Replays verify source identity independently of the recorded success trace."""
from __future__ import annotations

import pytest

from elden_rag.answering import AnswerService, FakeProvider, audit_citations
from elden_rag.answering.token_budget import TRUNCATION_MARKER
from elden_rag.domain.answer import Evidence, EvidenceBundle
from elden_rag.evaluation.answer_metrics import evaluate_answer_case


CASE = {"case_id": "replay-binding", "expected_status": "ok"}


def test_report_code_binding_includes_selection_and_replay_rules():
    from elden_rag.evaluation.final_audit import P3_CODE_PATHS

    assert {
        "src/elden_rag/answering/condition_gate.py",
        "src/elden_rag/answering/evidence_scope.py",
        "src/elden_rag/answering/evidence_selector.py",
        "src/elden_rag/answering/provenance.py",
        "src/elden_rag/answering/token_budget.py",
        "src/elden_rag/evaluation/answer_replay.py",
    } <= set(P3_CODE_PATHS)


@pytest.fixture
def replay():
    evidence = Evidence(
        evidence_id="e1", entity_id="id", entity_ids=("id", "peer"), chunk_id="c1",
        build_id="fixture", evidence_type="description", text="value 10 in the northern gate",
        source_refs=[{"source_id": "source", "dataset": "archive", "revision": "release-a",
                      "file": "test.txt", "path": "private/test.txt", "record_ids": ["row1"]}],
        publicly_releasable=True,
    )
    bundle = EvidenceBundle(bundle_id="b1", query="gate", build_id="fixture", evidence=(evidence,))
    result = AnswerService(FakeProvider()).answer(bundle)
    return bundle, result


@pytest.mark.parametrize("change", [
    {"text": "value 99 in the northern gate"},
    {"text": "value 99" + TRUNCATION_MARKER},
    {"text": TRUNCATION_MARKER},
    {"entity_ids": ("id", "another")},
    {"strength": "inference"},
    {"evidence_type": "alias"},
    {"publicly_releasable": False},
])
def test_replay_rejects_changed_evidence_content(replay, change):
    bundle, response = replay
    item = response.evidence[0].model_copy(update=change)
    with pytest.raises(ValueError, match="replay-binding"):
        evaluate_answer_case(CASE, response.model_copy(update={"evidence": (item,)}), bundle=bundle)


@pytest.mark.parametrize("change", [
    {"revision": "release-b"}, {"record_ids": ("row2",)}, {"source_id": "same-dataset-another-source"},
    {"table": "another-table"}, {"path": "different.txt"}, {"url": "https://example.invalid/wrong"},
])
def test_replay_rejects_replaced_source_with_the_same_dataset_name(replay, change):
    bundle, response = replay
    item = response.evidence[0]
    changed = item.model_copy(update={"source_refs": (item.source_refs[0].model_copy(update=change),)})
    with pytest.raises(ValueError, match="replay-binding"):
        evaluate_answer_case(CASE, response.model_copy(update={"evidence": (changed,)}), bundle=bundle)


def test_replay_allows_real_truncation_and_redaction(replay):
    bundle, response = replay
    item = response.evidence[0]
    source = item.source_refs[0].model_copy(update={"path": None, "file": None})
    visible = item.model_copy(update={"text": "value 10" + TRUNCATION_MARKER, "source_refs": (source,)})
    row = evaluate_answer_case(CASE, response.model_copy(update={"evidence": (visible,)}), bundle=bundle)
    assert row.passed


@pytest.mark.parametrize("count", [0, 2])
def test_replay_requires_one_visible_evidence_item_per_claim_target(replay, count):
    bundle, response = replay
    unavailable = response.model_copy(update={"evidence": response.evidence * count})
    for known in (bundle, None):
        with pytest.raises(ValueError, match="replay-binding"):
            evaluate_answer_case(CASE, unavailable, bundle=known)


def test_replay_cannot_inherit_a_previous_audit_for_foreign_claims(replay):
    bundle, response = replay
    changed = response.claims[0].model_copy(update={"evidence_ids": ("not-selected",)})
    with pytest.raises(ValueError, match="replay-binding"):
        evaluate_answer_case(CASE, response.model_copy(update={"claims": (changed,)}),
                             audit=audit_citations(response, bundle), bundle=bundle)


def test_replay_honors_an_explicit_failed_audit_even_if_claim_count_is_valid(replay):
    bundle, response = replay
    strict = audit_citations(response, bundle, required_evidence_ids=["also-required"])
    assert not strict.passed
    assert not evaluate_answer_case(CASE, response, audit=strict, bundle=bundle).passed


@pytest.mark.parametrize("change", [
    {"dataset_id": "other"}, {"build_id": "other"}, {"entity_id": "peer"},
    {"chunk_id": "other"}, {"file": "private.txt"},
])
def test_replay_requires_citation_targets_to_match_the_serving_dataset_and_evidence(replay, change):
    bundle, response = replay
    target = {"dataset_id": "selected", "build_id": "fixture", "entity_id": "id", "chunk_id": "c1"}
    diagnostics = {"dataset_id": "selected", "citation_targets": {"e1": target}}
    case = {**CASE, "expected_dataset_id": "selected", "expected_build_id": "fixture"}
    good = response.model_copy(update={"retrieval_diagnostics": diagnostics})
    assert evaluate_answer_case(case, good, bundle=bundle).passed
    with pytest.raises(ValueError, match="replay-binding"):
        evaluate_answer_case(case, response, bundle=bundle)
    with pytest.raises(ValueError, match="replay-binding"):
        evaluate_answer_case({**case, "expected_dataset_id": "other"}, good, bundle=bundle)
    with pytest.raises(ValueError, match="replay-binding"):
        evaluate_answer_case({**case, "expected_build_id": "other"}, good, bundle=bundle)
    wrong = {**diagnostics, "citation_targets": {"e1": {**target, **change}}}
    with pytest.raises(ValueError, match="replay-binding"):
        evaluate_answer_case(case, response.model_copy(update={"retrieval_diagnostics": wrong}), bundle=bundle)
