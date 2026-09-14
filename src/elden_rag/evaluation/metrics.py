"""Deterministic per-query and macro retrieval metrics for frozen golden sets."""

from __future__ import annotations

from dataclasses import dataclass
from statistics import fmean
from typing import Iterable, Sequence


@dataclass(frozen=True, slots=True)
class QueryEvaluation:
    query_id: str
    recall_at_k: float | None
    precision_at_k: float | None
    reciprocal_rank: float | None
    forbidden_hits: int
    status_correct: bool | None


@dataclass(frozen=True, slots=True)
class MacroEvaluation:
    recall_at_k: float | None
    precision_at_k: float | None
    mean_reciprocal_rank: float | None
    forbidden_hits: int
    status_accuracy: float | None
    retrieval_query_count: int
    status_query_count: int


def evaluate_query(
    *,
    query_id: str,
    ranked_entity_ids: Sequence[str],
    required_entity_ids: Iterable[str],
    acceptable_entity_ids: Iterable[str] = (),
    forbidden_entity_ids: Iterable[str] = (),
    k: int,
    expected_status: str = "results",
    actual_status: str = "results",
) -> QueryEvaluation:
    """Evaluate one query before macro averaging.

    Required IDs define Recall@K. Required plus acceptable IDs are relevant for
    Precision@K and MRR. Queries with no positive IDs are excluded from retrieval
    metrics and evaluated only by their business status.
    """

    if k <= 0:
        raise ValueError("k must be positive")
    if len(set(ranked_entity_ids)) != len(ranked_entity_ids):
        raise ValueError("ranked_entity_ids must not contain duplicates")

    required = frozenset(required_entity_ids)
    acceptable = frozenset(acceptable_entity_ids)
    forbidden = frozenset(forbidden_entity_ids)
    if required & acceptable or required & forbidden or acceptable & forbidden:
        raise ValueError("required, acceptable, and forbidden IDs must be disjoint")

    relevant = required | acceptable
    top_k = tuple(ranked_entity_ids[:k])
    forbidden_hits = len(set(top_k) & forbidden)
    status_correct = (
        actual_status == expected_status if expected_status != "results" else None
    )

    if not relevant:
        return QueryEvaluation(
            query_id=query_id,
            recall_at_k=None,
            precision_at_k=None,
            reciprocal_rank=None,
            forbidden_hits=forbidden_hits,
            status_correct=status_correct,
        )

    recall = len(set(top_k) & required) / len(required) if required else None
    precision = len(set(top_k) & relevant) / k
    reciprocal_rank = next(
        (
            1.0 / rank
            for rank, entity_id in enumerate(ranked_entity_ids, 1)
            if entity_id in relevant
        ),
        0.0,
    )
    return QueryEvaluation(
        query_id=query_id,
        recall_at_k=recall,
        precision_at_k=precision,
        reciprocal_rank=reciprocal_rank,
        forbidden_hits=forbidden_hits,
        status_correct=status_correct,
    )


def macro_average(results: Iterable[QueryEvaluation]) -> MacroEvaluation:
    """Average query metrics; never micro-average IDs across queries."""

    rows = tuple(results)
    recall = [row.recall_at_k for row in rows if row.recall_at_k is not None]
    precision = [row.precision_at_k for row in rows if row.precision_at_k is not None]
    reciprocal_rank = [
        row.reciprocal_rank for row in rows if row.reciprocal_rank is not None
    ]
    status = [row.status_correct for row in rows if row.status_correct is not None]
    return MacroEvaluation(
        recall_at_k=fmean(recall) if recall else None,
        precision_at_k=fmean(precision) if precision else None,
        mean_reciprocal_rank=fmean(reciprocal_rank) if reciprocal_rank else None,
        forbidden_hits=sum(row.forbidden_hits for row in rows),
        status_accuracy=fmean(status) if status else None,
        retrieval_query_count=len(reciprocal_rank),
        status_query_count=len(status),
    )


def evidence_coverage(rows_with_valid_evidence: int, total_result_rows: int) -> float | None:
    """Return result-row citation coverage; no result rows produce no metric."""

    if rows_with_valid_evidence < 0 or total_result_rows < 0:
        raise ValueError("evidence counts must be non-negative")
    if rows_with_valid_evidence > total_result_rows:
        raise ValueError("valid evidence rows cannot exceed total result rows")
    if total_result_rows == 0:
        return None
    return rows_with_valid_evidence / total_result_rows
