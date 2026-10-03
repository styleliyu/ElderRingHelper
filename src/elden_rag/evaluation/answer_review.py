"""Import human judgments without mistaking citation structure for semantics."""

from __future__ import annotations

from collections import Counter
from pathlib import Path
from typing import Literal

from pydantic import Field

from elden_rag.evaluation.answer_live import LivePlan, digest, read_json, save_new
from elden_rag.evaluation.player_coverage import require_ignored
from elden_rag.evaluation.player_records import DraftModel
from elden_rag.evaluation.trial_records import Identifier, SHA256, Text, _check_sensitive


class SpanReview(DraftModel):
    start: int = Field(ge=0)
    end: int = Field(ge=1)
    judgment: Literal["supported", "unsupported", "uncertain", "nonfactual"]
    evidence_ids: list[Text]
    note: Text


class ClaimReview(DraftModel):
    claim_index: int = Field(ge=0)
    judgment: Literal["supported", "unsupported", "uncertain"]
    evidence_ids: list[Text]
    note: Text


class CaseReview(DraftModel):
    case_id: Identifier
    answer_sha256: SHA256
    bundle_sha256: SHA256
    full_answer_read: Literal[True]
    spans: list[SpanReview]
    claims: list[ClaimReview]
    condition_omission: bool
    overcertainty: bool
    major_misleading: bool
    expected_behavior_met: bool
    note: Text


class HumanReview(DraftModel):
    schema_version: Literal[1]
    review_id: Identifier
    run_id: Identifier
    manifest_sha256: SHA256
    reviewer: Text
    reviewer_kind: Literal["human"]
    reviewed_on: Text
    cases: list[CaseReview]


def export_review_template(*, run_dir: Path, destination: Path, project: Path) -> dict:
    """Emit deliberately invalid, unreviewed fields; never invent a reviewer."""
    manifest = read_json(run_dir / "manifest.json")
    plan = LivePlan.model_validate(manifest["plan"])
    rows = []
    for case in plan.cases:
        result = read_json(run_dir / f"result-{case.case_id}.json")
        if "output" not in result:
            continue
        answer = result["output"].get("answer") or ""
        rows.append({
            "case_id": case.case_id, "answer_sha256": result["answer_sha256"],
            "bundle_sha256": result["bundle_sha256"], "full_answer_read": False,
            "spans": ([{"start": 0, "end": len(answer), "judgment": "uncertain",
                        "evidence_ids": [], "note": ""}] if answer else []),
            "claims": [{"claim_index": i, "judgment": "uncertain", "evidence_ids": [], "note": ""}
                       for i in range(len(result["output"]["claims"]))],
            "condition_omission": None, "overcertainty": None, "major_misleading": None,
            "expected_behavior_met": None, "note": ""})
    template = {"schema_version": 1, "review_id": "", "run_id": manifest["run_id"],
                "manifest_sha256": digest(manifest), "reviewer": "", "reviewer_kind": "human",
                "reviewed_on": "", "cases": rows}
    require_ignored(destination, project)
    save_new(destination, template)
    return {"mode": "review_template", "case_count": len(rows), "semantic_quality": "unreviewed"}


def review_run(*, run_dir: Path, review_path: Path, project: Path) -> dict:
    from datetime import date
    raw = read_json(review_path)
    _check_sensitive(raw)
    review = HumanReview.model_validate(raw)
    date.fromisoformat(review.reviewed_on)
    manifest = read_json(run_dir / "manifest.json")
    if review.run_id != manifest["run_id"] or review.manifest_sha256 != digest(manifest):
        raise ValueError("review belongs to another run")
    plan = LivePlan.model_validate(manifest["plan"])
    if len({r.case_id for r in review.cases}) != len(review.cases):
        raise ValueError("duplicate case review")
    cases = {c.case_id: c for c in plan.cases}
    results = {key: read_json(run_dir / f"result-{key}.json") for key in cases}
    passed, supported, factual, claims_supported, claims_total = 0, 0, 0, 0, 0
    for row in review.cases:
        if row.case_id not in cases:
            raise ValueError("unknown review case")
        result = results[row.case_id]
        output = result.get("output")
        if not output or (row.answer_sha256 != digest(output)
                or row.answer_sha256 != result["answer_sha256"]
                or row.bundle_sha256 != cases[row.case_id].bundle_sha256
                or row.bundle_sha256 != result["bundle_sha256"]):
            raise ValueError("answer or evidence changed since review")
        answer = output.get("answer") or ""
        position = 0
        allowed = set(cases[row.case_id].bundle.evidence_ids)
        for span in row.spans:
            if span.start != position or not span.start < span.end <= len(answer):
                raise ValueError("review spans must partition the entire answer")
            position = span.end
        if position != len(answer):
            raise ValueError("full answer review incomplete")
        if sorted(c.claim_index for c in row.claims) != list(range(len(output["claims"]))):
            raise ValueError("every structured claim must be reviewed exactly once")
        for item in [*row.spans, *row.claims]:
            if set(item.evidence_ids) - allowed:
                raise ValueError("review cites unknown evidence")
            if item.judgment == "supported" and not item.evidence_ids:
                raise ValueError("supported judgment requires evidence")
        supported += sum(s.judgment == "supported" for s in row.spans)
        factual += sum(s.judgment != "nonfactual" for s in row.spans)
        claims_supported += sum(c.judgment == "supported" for c in row.claims)
        claims_total += len(row.claims)
        good = (result["status"] == "ok" and not row.condition_omission
                and not row.overcertainty and not row.major_misleading and row.expected_behavior_met
                and all(s.judgment in {"supported", "nonfactual"} for s in row.spans)
                and all(c.judgment == "supported" for c in row.claims))
        passed += good
    reviewed = {r.case_id for r in review.cases}
    successful = {key for key, r in results.items() if r["status"] == "ok"}
    statuses = dict(Counter(r["status"] for r in results.values()))
    processed = not any(r["status"] in {"budget_stopped", "interrupted_unknown"} for r in results.values())
    attempts = [read_json(p) for p in run_dir.glob("attempt-*.json")]
    attempted_cases = {a["case_id"] for a in attempts}
    citation_claims = sum(r.get("citation_audit", {}).get("claim_count", 0) for r in results.values())
    citation_valid = sum(r.get("citation_audit", {}).get("valid_claim_count", 0) for r in results.values())
    report = {
        "schema_version": 1, "run_id": review.run_id, "review_id": review.review_id,
        "review_sha256": digest(raw), "manifest_sha256": review.manifest_sha256,
        "case_count": len(cases), "statuses": statuses,
        "request_count": len(attempts), "cases_without_model_request": len(set(cases) - attempted_cases),
        "reviewed_cases": len(reviewed), "unreviewed_successes": len(successful - reviewed),
        "span_judgments": dict(Counter(s.judgment for r in review.cases for s in r.spans)),
        "claim_judgments": dict(Counter(c.judgment for r in review.cases for c in r.claims)),
        "complete_answer_pass_count": passed, "complete_answer_denominator": len(cases),
        "complete_answer_pass_rate": passed / len(cases),
        "supported_span_count": supported, "reviewed_factual_span_count": factual,
        "supported_span_rate": supported / factual if factual else None,
        "supported_claim_count": claims_supported, "reviewed_claim_count": claims_total,
        "supported_claim_rate": claims_supported / claims_total if claims_total else None,
        "citation_valid_claim_count": citation_valid, "citation_claim_count": citation_claims,
        "citation_rate": citation_valid / citation_claims if citation_claims else None,
        "non_ok_count": len(cases) - len(successful),
        "non_ok_rate": (len(cases) - len(successful)) / len(cases),
        "condition_omissions": sum(r.condition_omission for r in review.cases),
        "overcertainty": sum(r.overcertainty for r in review.cases),
        "major_misleading": sum(r.major_misleading for r in review.cases),
        "workflow_status": "complete" if attempts and processed and not successful - reviewed else "incomplete",
        "quality_status": "passed" if passed == len(cases) else "not_passed",
        "independent_evaluation": "incomplete",
    }
    destination = run_dir / f"review-{review.review_id}"
    require_ignored(destination / "report.json", project)
    destination.mkdir(exist_ok=False)
    save_new(destination / "review.json", raw)
    save_new(destination / "report.json", report)
    return report
