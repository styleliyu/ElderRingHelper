"""Offline metrics for P3 answer status and citation contracts."""

from __future__ import annotations

from collections.abc import Iterable, Mapping
from dataclasses import dataclass
from statistics import fmean
from typing import Any

from elden_rag.domain.answer import AnswerResponse, EvidenceBundle

from elden_rag.answering.citations import CitationAuditResult, audit_citations


ANSWER_METRICS_VERSION = "p3-answer-metrics-v1"


def _as_response(value: AnswerResponse | Mapping[str, Any]) -> AnswerResponse:
    if isinstance(value, AnswerResponse):
        return value
    if isinstance(value, Mapping):
        return AnswerResponse.model_validate(value)
    raise TypeError("answer evaluation requires an AnswerResponse or mapping")


@dataclass(frozen=True, slots=True)
class AnswerEvaluation:
    """Per-case metrics retained before macro averaging."""

    case_id: str
    expected_status: str
    actual_status: str
    status_correct: bool
    expected_confidence: str | None
    actual_confidence: str
    confidence_correct: bool | None
    expected_retrieval_status: str | None
    actual_retrieval_status: str | None
    retrieval_status_correct: bool | None
    citation_coverage: float | None
    claim_count: int
    valid_claim_count: int
    no_evidence_statements: int
    forbidden_evidence_hits: int
    missing_required_evidence_ids: tuple[str, ...]
    expected_error_stage: str | None
    actual_error_stage: str | None
    error_stage_correct: bool | None
    passed: bool
    audit: Mapping[str, Any] | None = None

    @property
    def coverage(self) -> float | None:
        return self.citation_coverage

    @property
    def unsupported_claim_count(self) -> int:
        return max(self.claim_count - self.valid_claim_count, 0)

    def as_dict(self) -> dict[str, Any]:
        return {
            "version": ANSWER_METRICS_VERSION,
            "case_id": self.case_id,
            "expected_status": self.expected_status,
            "actual_status": self.actual_status,
            "status_correct": self.status_correct,
            "expected_confidence": self.expected_confidence,
            "actual_confidence": self.actual_confidence,
            "confidence_correct": self.confidence_correct,
            "expected_retrieval_status": self.expected_retrieval_status,
            "actual_retrieval_status": self.actual_retrieval_status,
            "retrieval_status_correct": self.retrieval_status_correct,
            "citation_coverage": self.citation_coverage,
            "claim_count": self.claim_count,
            "valid_claim_count": self.valid_claim_count,
            "unsupported_claim_count": self.unsupported_claim_count,
            "no_evidence_statements": self.no_evidence_statements,
            "forbidden_evidence_hits": self.forbidden_evidence_hits,
            "missing_required_evidence_ids": list(self.missing_required_evidence_ids),
            "expected_error_stage": self.expected_error_stage,
            "actual_error_stage": self.actual_error_stage,
            "error_stage_correct": self.error_stage_correct,
            "passed": self.passed,
            "audit": dict(self.audit) if self.audit is not None else None,
        }

    to_dict = as_dict


@dataclass(frozen=True, slots=True)
class AnswerMacroEvaluation:
    """Macro metrics for a P3 answer set."""

    answer_citation_coverage: float | None
    status_accuracy: float | None
    confidence_accuracy: float | None
    retrieval_status_accuracy: float | None
    error_stage_accuracy: float | None
    no_evidence_statements: int
    forbidden_evidence_hits: int
    failed_cases: int
    case_count: int
    coverage_case_count: int

    @property
    def citation_coverage(self) -> float | None:
        return self.answer_citation_coverage

    @property
    def no_evidence_claims(self) -> int:
        return self.no_evidence_statements

    def as_dict(self) -> dict[str, Any]:
        return {
            "version": ANSWER_METRICS_VERSION,
            "answer_citation_coverage": self.answer_citation_coverage,
            "citation_coverage": self.answer_citation_coverage,
            "status_accuracy": self.status_accuracy,
            "confidence_accuracy": self.confidence_accuracy,
            "retrieval_status_accuracy": self.retrieval_status_accuracy,
            "error_stage_accuracy": self.error_stage_accuracy,
            "no_evidence_statements": self.no_evidence_statements,
            "forbidden_evidence_hits": self.forbidden_evidence_hits,
            "failed_cases": self.failed_cases,
            "case_count": self.case_count,
            "coverage_case_count": self.coverage_case_count,
        }

    to_dict = as_dict


def _audit_for_response(
    response: AnswerResponse,
    *,
    bundle: EvidenceBundle | None,
    audit: CitationAuditResult | None,
) -> CitationAuditResult | None:
    if audit is not None:
        return audit
    if bundle is not None:
        return audit_citations(response, bundle)
    payload = response.generation_diagnostics.get("citation_audit")
    if isinstance(payload, CitationAuditResult):
        return payload
    if isinstance(payload, Mapping):
        return CitationAuditResult.from_mapping(payload)
    return None


def _actual_retrieval_status(response: AnswerResponse) -> str | None:
    if response.status == "retrieval_error":
        return "retrieval_error"
    source = response.retrieval_diagnostics.get("source")
    if isinstance(source, Mapping):
        source_status = source.get("status")
        if source_status == "no_results":
            return "no_evidence"
        if source_status == "ambiguous":
            return "ambiguous"
        if source_status == "ok":
            return "ready"
        if source_status in {"ready", "insufficient_evidence", "no_evidence"}:
            return str(source_status)
    if response.status in {"no_evidence", "insufficient_evidence"}:
        return response.status
    return "ready" if response.status in {"ok", "provider_error", "refused"} else None


def evaluate_answer_case(
    case: Mapping[str, Any],
    response: AnswerResponse | Mapping[str, Any],
    *,
    bundle: EvidenceBundle | None = None,
    audit: CitationAuditResult | None = None,
) -> AnswerEvaluation:
    """Evaluate one answer without fixing the provider's prose wording."""

    value = _as_response(response)
    case_id = str(case.get("case_id") or case.get("query_id") or "<unknown-case>")
    if bundle is not None:
        if value.build_id != bundle.build_id or value.query != bundle.query:
            raise ValueError(f"{case_id}: response and evidence bundle belong to different builds or queries")
        if any(item.build_id not in (None, bundle.build_id) for item in value.evidence):
            raise ValueError(f"{case_id}: response contains evidence from another build")
        # Text may be shortened for context limits and local source paths may be redacted.
        selected = {item.evidence_id: item for item in bundle.evidence}
        for item in value.evidence:
            source = selected.get(item.evidence_id)
            if source is None or (
                source.chunk_id != item.chunk_id
                or source.entity_id != item.entity_id
                or source.game_version != item.game_version
                or source.data_version != item.data_version
                or source.structured_fact != item.structured_fact
                or {ref.dataset for ref in source.source_refs} != {ref.dataset for ref in item.source_refs}
            ):
                raise ValueError(f"{case_id}: response evidence does not match the selected source")
    expected_status = str(case.get("expected_status") or "ok")
    actual_status = str(value.status)
    status_correct = actual_status == expected_status
    expected_confidence_raw = case.get("expected_confidence")
    expected_confidence = (
        str(expected_confidence_raw) if expected_confidence_raw is not None else None
    )
    confidence_correct = (
        value.confidence == expected_confidence
        if expected_confidence is not None
        else None
    )
    expected_retrieval_raw = case.get("expected_retrieval_status")
    expected_retrieval = (
        str(expected_retrieval_raw) if expected_retrieval_raw is not None else None
    )
    actual_retrieval = _actual_retrieval_status(value)
    retrieval_correct = (
        actual_retrieval == expected_retrieval
        if expected_retrieval is not None
        else None
    )
    required = tuple(dict.fromkeys(str(item) for item in case.get("required_evidence_ids", ()) if str(item)))
    forbidden = {str(item) for item in case.get("forbidden_evidence_ids", ()) if str(item)}
    cited = {
        str(evidence_id)
        for claim in value.claims
        for evidence_id in claim.evidence_ids
    }
    missing_required = tuple(item for item in required if item not in cited)
    forbidden_hits = len(cited & forbidden)
    result = _audit_for_response(value, bundle=bundle, audit=audit)
    claim_count = len(value.claims)
    valid_count = result.valid_claim_count if result is not None else (
        claim_count if value.status != "ok" else 0
    )
    coverage = result.citation_coverage if result is not None else None
    no_evidence_statements = max(claim_count - valid_count, 0)
    expected_stage = case.get("expected_error_stage")
    expected_stage_value = str(expected_stage) if expected_stage is not None else None
    actual_stage = value.error.stage if value.error is not None else None
    stage_correct = (
        actual_stage == expected_stage_value
        if expected_stage_value is not None
        else None
    )
    passed = (
        status_correct
        and (confidence_correct is not False)
        and (retrieval_correct is not False)
        and no_evidence_statements == 0
        and forbidden_hits == 0
        and not missing_required
        and (stage_correct is not False)
    )
    return AnswerEvaluation(
        case_id=case_id,
        expected_status=expected_status,
        actual_status=actual_status,
        status_correct=status_correct,
        expected_confidence=expected_confidence,
        actual_confidence=value.confidence,
        confidence_correct=confidence_correct,
        expected_retrieval_status=expected_retrieval,
        actual_retrieval_status=actual_retrieval,
        retrieval_status_correct=retrieval_correct,
        citation_coverage=coverage,
        claim_count=claim_count,
        valid_claim_count=valid_count,
        no_evidence_statements=no_evidence_statements,
        forbidden_evidence_hits=forbidden_hits,
        missing_required_evidence_ids=missing_required,
        expected_error_stage=expected_stage_value,
        actual_error_stage=actual_stage,
        error_stage_correct=stage_correct,
        passed=passed,
        audit=result.as_dict() if result is not None else None,
    )


def macro_answer_metrics(rows: Iterable[AnswerEvaluation]) -> AnswerMacroEvaluation:
    """Macro-average answer coverage and status, retaining failure counts."""

    values = tuple(rows)
    coverages = [row.citation_coverage for row in values if row.citation_coverage is not None]
    statuses = [row.status_correct for row in values]
    confidences = [row.confidence_correct for row in values if row.confidence_correct is not None]
    retrieval_statuses = [
        row.retrieval_status_correct
        for row in values
        if row.retrieval_status_correct is not None
    ]
    stage_values = [row.error_stage_correct for row in values if row.error_stage_correct is not None]
    return AnswerMacroEvaluation(
        answer_citation_coverage=fmean(coverages) if coverages else None,
        status_accuracy=fmean(statuses) if statuses else None,
        confidence_accuracy=fmean(confidences) if confidences else None,
        retrieval_status_accuracy=fmean(retrieval_statuses) if retrieval_statuses else None,
        error_stage_accuracy=fmean(stage_values) if stage_values else None,
        no_evidence_statements=sum(row.no_evidence_statements for row in values),
        forbidden_evidence_hits=sum(row.forbidden_evidence_hits for row in values),
        failed_cases=sum(not row.passed for row in values),
        case_count=len(values),
        coverage_case_count=len(coverages),
    )


def evaluate_answers(
    cases: Iterable[Mapping[str, Any]],
    responses: Mapping[str, AnswerResponse | Mapping[str, Any]],
) -> tuple[AnswerEvaluation, ...]:
    """Evaluate cases by their stable case ID."""

    return tuple(
        evaluate_answer_case(case, responses[str(case["case_id"])])
        for case in cases
    )


evaluate_answer = evaluate_answer_case
evaluate_case = evaluate_answer_case
answer_metrics = macro_answer_metrics
macro_average_answers = macro_answer_metrics


__all__ = [
    "ANSWER_METRICS_VERSION",
    "AnswerEvaluation",
    "AnswerMacroEvaluation",
    "answer_metrics",
    "evaluate_answer",
    "evaluate_answer_case",
    "evaluate_answers",
    "evaluate_case",
    "macro_answer_metrics",
    "macro_average_answers",
]
