import pytest

from elden_rag.evaluation.metrics import (
    evaluate_query,
    evidence_coverage,
    macro_average,
)


def test_query_metrics_use_required_and_acceptable_contract() -> None:
    result = evaluate_query(
        query_id="q1",
        ranked_entity_ids=["er:acceptable", "er:noise", "er:required"],
        required_entity_ids=["er:required"],
        acceptable_entity_ids=["er:acceptable"],
        forbidden_entity_ids=["er:forbidden"],
        k=2,
    )

    assert result.recall_at_k == 0.0
    assert result.precision_at_k == 0.5
    assert result.reciprocal_rank == 1.0
    assert result.status_correct is None


def test_no_positive_query_is_status_only() -> None:
    result = evaluate_query(
        query_id="empty",
        ranked_entity_ids=[],
        required_entity_ids=[],
        k=5,
        expected_status="empty",
        actual_status="empty",
    )

    assert result.recall_at_k is None
    assert result.precision_at_k is None
    assert result.reciprocal_rank is None
    assert result.status_correct is True


def test_ambiguous_query_keeps_retrieval_and_status_metrics() -> None:
    result = evaluate_query(
        query_id="ambiguous",
        ranked_entity_ids=["er:a", "er:b"],
        required_entity_ids=["er:a", "er:b"],
        k=2,
        expected_status="ambiguous",
        actual_status="ambiguous",
    )

    assert result.recall_at_k == 1.0
    assert result.status_correct is True


def test_macro_average_is_per_query_and_keeps_status_separate() -> None:
    rows = [
        evaluate_query(
            query_id="q1",
            ranked_entity_ids=["er:a"],
            required_entity_ids=["er:a"],
            k=2,
        ),
        evaluate_query(
            query_id="q2",
            ranked_entity_ids=[],
            required_entity_ids=["er:b", "er:c"],
            k=2,
        ),
        evaluate_query(
            query_id="q3",
            ranked_entity_ids=[],
            required_entity_ids=[],
            k=2,
            expected_status="empty",
            actual_status="empty",
        ),
    ]

    summary = macro_average(rows)

    assert summary.recall_at_k == 0.5
    assert summary.precision_at_k == 0.25
    assert summary.mean_reciprocal_rank == 0.5
    assert summary.retrieval_query_count == 2
    assert summary.status_accuracy == 1.0
    assert summary.status_query_count == 1


def test_forbidden_hits_and_invalid_inputs_are_explicit() -> None:
    result = evaluate_query(
        query_id="boundary",
        ranked_entity_ids=["er:forbidden", "er:required"],
        required_entity_ids=["er:required"],
        forbidden_entity_ids=["er:forbidden"],
        k=2,
    )
    assert result.forbidden_hits == 1

    with pytest.raises(ValueError, match="disjoint"):
        evaluate_query(
            query_id="bad",
            ranked_entity_ids=[],
            required_entity_ids=["er:same"],
            forbidden_entity_ids=["er:same"],
            k=1,
        )


def test_evidence_coverage_has_defined_empty_semantics() -> None:
    assert evidence_coverage(3, 4) == 0.75
    assert evidence_coverage(0, 0) is None
    with pytest.raises(ValueError):
        evidence_coverage(2, 1)
