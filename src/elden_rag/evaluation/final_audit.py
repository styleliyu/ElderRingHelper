"""Deterministic P3 acceptance and final project audit.

The final audit deliberately reuses the provider-independent answer boundary
with a local fixture provider.  It verifies status, citation, conflict and
failure semantics without making a network request or fixing natural-language
wording.  Historical one-shot P2 acceptance is inspected, never rerun here.
"""

from __future__ import annotations

from collections import Counter
from collections.abc import Mapping
from dataclasses import dataclass
import hashlib
import json
from pathlib import Path
import re
import subprocess
import tomllib
from typing import Any

from elden_rag import __version__
from elden_rag.answering import (
    AnswerService,
    BaseAnswerProvider,
    CitationAuditPolicy,
    FakeProvider,
)
from elden_rag.application import SearchResponse
from elden_rag.application.search_service import EvidenceView, ResultGroup, ResultView
from elden_rag.domain.answer import Evidence, EvidenceBundle, ModelMetadata
from elden_rag.evaluation.answer_metrics import (
    AnswerEvaluation,
    evaluate_answer_case,
    macro_answer_metrics,
)
from elden_rag.evaluation.release_audit import audit_release


FINAL_AUDIT_VERSION = "p3-final-audit-v1"
P3_ACCEPTANCE_REPORT_VERSION = "p3-answer-acceptance-v1"
P3_ACCEPTANCE_BUILD_ID = "p3-acceptance-fixture-v1"
P3_ACCEPTANCE_PROVIDER_ID = "p3-acceptance-fake"
P3_ACCEPTANCE_MODEL_ID = "p3-acceptance-answer-v1"
P3_CODE_PATHS = (
    "src/elden_rag/answering/acquisition_gate.py",
    "src/elden_rag/answering/answer_service.py",
    "src/elden_rag/answering/bundle.py",
    "src/elden_rag/answering/citations.py",
    "src/elden_rag/answering/condition_gate.py",
    "src/elden_rag/answering/evidence_scope.py",
    "src/elden_rag/answering/evidence_selector.py",
    "src/elden_rag/answering/fallback.py",
    "src/elden_rag/answering/generator.py",
    "src/elden_rag/answering/prompt.py",
    "src/elden_rag/answering/provenance.py",
    "src/elden_rag/answering/providers/base.py",
    "src/elden_rag/answering/providers/fake.py",
    "src/elden_rag/answering/text_support.py",
    "src/elden_rag/answering/token_budget.py",
    "src/elden_rag/application/acquisition_presentation.py",
    "src/elden_rag/application/acquisition_search.py",
    "src/elden_rag/application/search_keyword_evidence.py",
    "src/elden_rag/application/search_public_stats.py",
    "src/elden_rag/application/search_relationships.py",
    "src/elden_rag/storage/detail_repository.py",
    "src/elden_rag/storage/equipment_sources.py",
    "src/elden_rag/storage/equipment_filtering.py",
    "src/elden_rag/domain/detail_mechanics.py",
    "src/elden_rag/application/configuration_evidence.py",
    "src/elden_rag/domain/equipment_evidence.py",
    "src/elden_rag/domain/acquisition.py",
    "src/elden_rag/domain/answer.py",
    "src/elden_rag/domain/search.py",
    "src/elden_rag/retrieval/route_query.py",
    "src/elden_rag/domain/equipment.py",
    "src/elden_rag/domain/search_scope.py",
    "src/elden_rag/evaluation/answer_metrics.py",
    "src/elden_rag/evaluation/answer_replay.py",
    "src/elden_rag/evaluation/final_audit.py",
    "src/elden_rag/retrieval/acquisition_language.py",
    "src/elden_rag/retrieval/description_target.py",
    "src/elden_rag/retrieval/base.py",
)
P3_REQUIRED_DESIGN_IDS = (
    "REQ-001",
    "REQ-003",
    "REQ-005",
    "REQ-006",
    "REQ-007",
    "REQ-008",
    "DEC-001",
    "DEC-009",
    "DEC-011",
    "INV-006",
    "INV-008",
    "INV-010",
    "IF-006",
)


class FinalAuditError(RuntimeError):
    """Raised when a final-audit input is malformed or unavailable."""


@dataclass(frozen=True, slots=True)
class _Check:
    check_id: str
    passed: bool
    detail: str

    def as_dict(self) -> dict[str, Any]:
        return {
            "check_id": self.check_id,
            "passed": self.passed,
            "detail": self.detail,
        }


class _AcceptanceProvider(BaseAnswerProvider):
    """A deterministic adapter whose prose is exactly its fixture evidence."""

    def __init__(self) -> None:
        self.metadata = ModelMetadata(
            provider_id=P3_ACCEPTANCE_PROVIDER_ID,
            model_id=P3_ACCEPTANCE_MODEL_ID,
            protocol_version="p3-provider-v1",
            revision="fixture-v1",
        )

    def generate(
        self,
        bundle: EvidenceBundle,
        *,
        timeout_seconds: float | None = None,
    ) -> Mapping[str, Any]:
        del timeout_seconds
        evidence_ids = list(bundle.evidence_ids)
        claim_text = "；".join(item.text or "" for item in bundle.evidence)
        has_conflict = len(bundle.evidence) > 1
        confidence = "qualified" if has_conflict else "supported"
        return {
            "schema_version": 1,
            "status": "ok",
            "answer": claim_text,
            "claims": [
                {
                    "schema_version": 1,
                    "claim_id": f"claim:{bundle.bundle_id}",
                    "text": claim_text,
                    "evidence_ids": evidence_ids,
                    "confidence": confidence,
                }
            ],
            "refusal_reason": None,
        }


class _FailingSearchService:
    profile = "local-full"
    build_id = P3_ACCEPTANCE_BUILD_ID

    @staticmethod
    def search(_request: object) -> object:
        raise RuntimeError("synthetic retrieval outage")


class _StaticSearchService:
    profile = "local-full"
    build_id = P3_ACCEPTANCE_BUILD_ID

    def __init__(self, response: SearchResponse) -> None:
        self.response = response

    def search(self, _request: object) -> SearchResponse:
        return self.response


def _sha256(path: Path) -> str:
    digest = hashlib.sha256()
    with path.open("rb") as handle:
        for block in iter(lambda: handle.read(1024 * 1024), b""):
            digest.update(block)
    return digest.hexdigest()


def _read_json(path: Path) -> dict[str, Any]:
    try:
        value = json.loads(path.read_text(encoding="utf-8"))
    except (OSError, UnicodeError, json.JSONDecodeError) as exc:
        raise FinalAuditError(f"invalid JSON audit input: {path.as_posix()}") from exc
    if not isinstance(value, dict):
        raise FinalAuditError(f"audit input must contain an object: {path.as_posix()}")
    return value


def _code_binding(root: Path) -> dict[str, Any]:
    inputs = [
        {"path": relative, "sha256": _sha256(root / relative)}
        for relative in P3_CODE_PATHS
    ]
    serialized = json.dumps(
        inputs,
        ensure_ascii=False,
        sort_keys=True,
        separators=(",", ":"),
    ).encode("utf-8")
    return {
        "sha256": hashlib.sha256(serialized).hexdigest(),
        "inputs": inputs,
    }


def _p3_code_matches(root: Path, report: Mapping[str, Any]) -> bool:
    """Recompute only the local allowlist. Report paths never select files to read."""
    bindings = report.get("bindings")
    if not isinstance(bindings, Mapping) or not isinstance(bindings.get("code"), Mapping):
        return False
    try:
        return bindings["code"] == _code_binding(root)
    except OSError:
        return False


def _read_jsonl(path: Path) -> list[dict[str, Any]]:
    records: list[dict[str, Any]] = []
    try:
        lines = path.read_text(encoding="utf-8").splitlines()
    except (OSError, UnicodeError) as exc:
        raise FinalAuditError(f"unable to read acceptance set: {path.as_posix()}") from exc
    for line_number, line in enumerate(lines, start=1):
        if not line.strip():
            continue
        try:
            value = json.loads(line)
        except json.JSONDecodeError as exc:
            raise FinalAuditError(
                f"invalid acceptance JSON at line {line_number}: {path.as_posix()}"
            ) from exc
        if not isinstance(value, dict):
            raise FinalAuditError(
                f"acceptance line {line_number} must contain an object"
            )
        records.append(value)
    return records


def _case_number(case: Mapping[str, Any]) -> str:
    return str(case.get("case_id", "case-000")).rsplit("-", 1)[-1]


def _fixture_evidence(evidence_id: str, case: Mapping[str, Any], *, variant: str | None = None) -> Evidence:
    number = _case_number(case)
    if variant is None:
        text = f"公开验收案例 {number} 的事实值为 {number}。"
    else:
        offset = int(number) + (1 if variant == "b" else 0)
        text = f"公开验收案例 {number} 的版本 {variant.upper()} 事实值为 {offset}。"
    return Evidence(
        evidence_id=evidence_id,
        chunk_id=f"chunk:p3:{number}:{variant or 'direct'}",
        entity_id=f"entity:p3:{number}",
        evidence_type="description",
        evidence_kind="original_text",
        text=text,
        source_refs=[{"source_id": f"source:p3:{number}:{variant or 'direct'}"}],
        game_version="fixture-1.0",
        data_version="p3-acceptance-v1",
        build_id=P3_ACCEPTANCE_BUILD_ID,
        strength=(
            "inference"
            if case.get("scenario") == "evidence_insufficient"
            else "direct"
        ),
        publicly_releasable=True,
    )


def _bundle_for_case(case: Mapping[str, Any]) -> EvidenceBundle:
    scenario = str(case.get("scenario"))
    retrieval_status = str(case.get("expected_retrieval_status"))
    required = [str(item) for item in case.get("required_evidence_ids", ())]
    forbidden = [str(item) for item in case.get("forbidden_evidence_ids", ())]
    number = _case_number(case)
    evidence: list[Evidence]
    status = "ready"
    if scenario == "conflict":
        evidence = [
            _fixture_evidence(evidence_id, case, variant=("a" if index == 0 else "b"))
            for index, evidence_id in enumerate(required)
        ]
    elif scenario == "ambiguous":
        evidence = [
            _fixture_evidence(evidence_id, case, variant=("a" if index == 0 else "b"))
            for index, evidence_id in enumerate(forbidden)
        ]
        status = "insufficient_evidence"
    elif scenario == "no_results":
        evidence = []
        status = "no_evidence"
    else:
        evidence_ids = required or [f"evidence:p3:fixture:{number}"]
        evidence = [_fixture_evidence(evidence_ids[0], case)]
        if scenario == "evidence_insufficient":
            status = "insufficient_evidence"

    source_status = "no_results" if retrieval_status == "no_evidence" else retrieval_status
    diagnostics: dict[str, Any] = {"source": {"status": source_status}}
    if scenario == "conflict":
        diagnostics["conflicts"] = {
            f"conflict:p3:{number}": {
                "evidence_ids": required,
                "reason": "fixture_version_conflict",
            }
        }
    return EvidenceBundle(
        bundle_id=f"bundle:p3:{number}",
        query=str(case["query"]),
        build_id=P3_ACCEPTANCE_BUILD_ID,
        status=status,  # type: ignore[arg-type]
        evidence=evidence,
        retrieval_profile="p1",
        data_scope="local-full",
        diagnostics=diagnostics,
    )


def _provider_for_case(case: Mapping[str, Any]) -> BaseAnswerProvider | None:
    mode = str(case.get("provider_mode", "normal"))
    if mode == "normal":
        return _AcceptanceProvider()
    if mode == "disabled":
        return None
    if mode in {"forged_citation", "timeout", "invalid_format"}:
        return FakeProvider(
            mode=mode,
            provider_id=P3_ACCEPTANCE_PROVIDER_ID,
            model_id=P3_ACCEPTANCE_MODEL_ID,
        )
    raise FinalAuditError(f"unsupported P3 acceptance provider mode: {mode}")


def _ambiguous_search_response(case: Mapping[str, Any]) -> SearchResponse:
    bundle = _bundle_for_case(case)
    results: list[ResultView] = []
    for index, item in enumerate(bundle.evidence):
        results.append(
            ResultView(
                group_id=f"group:p3:{_case_number(case)}:{index}",
                entity_id=item.entity_id or f"entity:p3:{index}",
                entity_type="fixture",
                display_name=f"歧义候选 {index + 1}",
                score=1.0 - (index * 0.1),
                channels=["exact"],
                matched_fields=["name"],
                reasons=["synthetic ambiguity fixture"],
                variants=[],
                evidence=[
                    EvidenceView(
                        evidence_id=item.evidence_id,
                        chunk_id=item.chunk_id,
                        entity_id=item.entity_id,
                        evidence_type=item.evidence_type,
                        evidence_kind=item.evidence_kind,
                        text=item.text,
                        source_refs=[source.model_dump(mode="json", exclude_none=True) for source in item.source_refs],
                        game_version=item.game_version,
                        strength=item.strength,
                        publicly_releasable=True,
                    )
                ],
            )
        )
    return SearchResponse(
        build_id=P3_ACCEPTANCE_BUILD_ID,
        status="ambiguous",
        request={"query": case["query"]},
        query_plan={"intent": "entity_lookup", "normalized_query": case["query"]},
        total=len(results),
        group_totals={"fixture": len(results)},
        groups=[ResultGroup(name="fixture", total=len(results), results=results)],
        weak_total=0,
        weak_results=[],
        retrieval_profile="p1",
        backend="p1",
    )


def _evaluate_acceptance_case(
    case: Mapping[str, Any],
) -> tuple[dict[str, Any], list[dict[str, Any]], AnswerEvaluation]:
    mode = str(case.get("provider_mode", "normal"))
    if mode == "retrieval_error":
        response = AnswerService(
            _AcceptanceProvider(),
            search_service=_FailingSearchService(),
            remote=True,
        ).answer(str(case["query"]))
        bundle = None
    elif case.get("scenario") == "ambiguous":
        response = AnswerService(
            _AcceptanceProvider(),
            search_service=_StaticSearchService(_ambiguous_search_response(case)),
            remote=True,
        ).answer(str(case["query"]))
        bundle = None
    else:
        bundle = _bundle_for_case(case)
        policy = CitationAuditPolicy(
            required_evidence_ids=tuple(str(item) for item in case.get("required_evidence_ids", ())),
            forbidden_evidence_ids=tuple(str(item) for item in case.get("forbidden_evidence_ids", ())),
            require_all_conflict_variants=True,
        )
        response = AnswerService(
            _provider_for_case(case),
            citation_policy=policy,
            remote=True,
        ).answer(bundle)

    evaluation = evaluate_answer_case(case, response, bundle=bundle)
    requirements = case.get("evidence_requirements", {})
    minimum_claims = int(requirements.get("minimum_claims", 0)) if isinstance(requirements, Mapping) else 0
    minimum_claims_passed = len(response.claims) >= minimum_claims
    answer_claim_alignment = (
        response.status != "ok"
        or response.answer == "；".join(claim.text for claim in response.claims)
    )
    passed = evaluation.passed and minimum_claims_passed and answer_claim_alignment
    row = {
        **evaluation.as_dict(),
        "scenario": case.get("scenario"),
        "provider_mode": mode,
        "minimum_claims": minimum_claims,
        "minimum_claims_passed": minimum_claims_passed,
        "answer_claim_alignment": answer_claim_alignment,
        "passed": passed,
    }

    fact_reviews: list[dict[str, Any]] = []
    if response.status == "ok" and bundle is not None:
        evidence_by_id = {item.evidence_id: item for item in bundle.evidence}
        for claim in response.claims:
            cited = [evidence_by_id[item] for item in claim.evidence_ids if item in evidence_by_id]
            exact_support = bool(cited) and all(
                item.text is not None and item.text in claim.text for item in cited
            )
            fact_reviews.append(
                {
                    "case_id": case["case_id"],
                    "claim_id": claim.claim_id,
                    "decision": "supported" if exact_support else "unsupported",
                    "evidence_ids": list(claim.evidence_ids),
                    "review_method": "deterministic_exact_fixture_comparison",
                    "answer_claim_aligned": answer_claim_alignment,
                    "qualified_conflict": (
                        str(case.get("scenario")) != "conflict"
                        or claim.confidence == "qualified"
                    ),
                }
            )
    return row, fact_reviews, evaluation


def _git_value(root: Path, *args: str) -> str | None:
    try:
        result = subprocess.run(
            ["git", "-C", str(root), *args],
            check=True,
            capture_output=True,
            text=True,
            encoding="utf-8",
        )
    except (OSError, subprocess.CalledProcessError, UnicodeError):
        return None
    return result.stdout.strip()


def run_p3_acceptance(
    project_root: str | Path = Path.cwd(),
    *,
    report_path: str | Path | None = None,
) -> dict[str, Any]:
    """Run the frozen, public-safe 64-case P3 answer acceptance set."""

    root = Path(project_root).resolve()
    suite_path = root / "evals" / "p3" / "acceptance.jsonl"
    schema_path = root / "schemas" / "rag" / "p3-acceptance.schema.json"
    answer_schema_path = root / "schemas" / "rag" / "answer.schema.json"
    evaluator_path = root / "src" / "elden_rag" / "evaluation" / "final_audit.py"
    cases = _read_jsonl(suite_path)
    rows: list[dict[str, Any]] = []
    fact_reviews: list[dict[str, Any]] = []
    evaluations: list[AnswerEvaluation] = []
    for case in cases:
        row, reviews, evaluation = _evaluate_acceptance_case(case)
        rows.append(row)
        fact_reviews.extend(reviews)
        evaluations.append(evaluation)
    metrics = macro_answer_metrics(evaluations).as_dict()
    # The rows above carry two additional gates that the reusable metrics
    # object intentionally does not know about.
    metrics["failed_cases"] = sum(not bool(row["passed"]) for row in rows)
    fact_review_passed = all(
        review["decision"] == "supported"
        and review["answer_claim_aligned"]
        and review["qualified_conflict"]
        for review in fact_reviews
    )
    gates = {
        "case_count_at_least_60": len(cases) >= 60,
        "all_cases_passed": metrics["failed_cases"] == 0,
        "citation_coverage_100_percent": metrics["answer_citation_coverage"] == 1.0,
        "no_evidence_statements_zero": metrics["no_evidence_statements"] == 0,
        "status_accuracy_100_percent": metrics["status_accuracy"] == 1.0,
        "retrieval_generation_errors_distinguished": metrics["error_stage_accuracy"] == 1.0,
        "fact_review_passed": fact_review_passed,
        "answer_claim_alignment_passed": all(bool(row["answer_claim_alignment"]) for row in rows),
    }
    report = {
        "schema_version": 1,
        "report_version": P3_ACCEPTANCE_REPORT_VERSION,
        "status": "passed" if all(gates.values()) else "failed",
        "scope": "p3_frozen_acceptance",
        "bindings": {
            "application_version": __version__,
            "git_commit": _git_value(root, "rev-parse", "HEAD"),
            "worktree_dirty": bool(_git_value(root, "status", "--porcelain")),
            "code": _code_binding(root),
            "build_id": P3_ACCEPTANCE_BUILD_ID,
            "retrieval_profile": "p1",
            "provider_id": P3_ACCEPTANCE_PROVIDER_ID,
            "model_id": P3_ACCEPTANCE_MODEL_ID,
            "provider_revision": "fixture-v1",
            "acceptance_set": {
                "path": "evals/p3/acceptance.jsonl",
                "sha256": _sha256(suite_path),
                "case_count": len(cases),
            },
            "acceptance_schema": {
                "path": "schemas/rag/p3-acceptance.schema.json",
                "sha256": _sha256(schema_path),
            },
            "answer_schema": {
                "path": "schemas/rag/answer.schema.json",
                "sha256": _sha256(answer_schema_path),
            },
            "evaluator": {
                "path": "src/elden_rag/evaluation/final_audit.py",
                "sha256": _sha256(evaluator_path),
            },
        },
        "scenario_counts": dict(sorted(Counter(str(case["scenario"]) for case in cases).items())),
        "metrics": metrics,
        "gates": gates,
        "fact_review": {
            "status": "passed" if fact_review_passed else "failed",
            "reviewed_case_count": len({str(item["case_id"]) for item in fact_reviews}),
            "reviewed_claim_count": len(fact_reviews),
            "unsupported_claim_count": sum(item["decision"] != "supported" for item in fact_reviews),
            "method": "Every successful synthetic claim was compared with every cited fixture; conflict claims had to quote both variants and remain qualified.",
            "items": fact_reviews,
        },
        "per_query": rows,
        "limitations": [
            "The frozen provider is deterministic and offline; this report evaluates contracts and failure semantics, not the prose quality of a hosted model.",
            "No real vendor SDK or credential is required or exercised by the public acceptance run.",
            "P2.4 remains experimental until the independent sealed F5 acceptance is performed outside this workspace.",
        ],
    }
    if report_path is not None:
        target = Path(report_path)
        if not target.is_absolute():
            target = root / target
        target.parent.mkdir(parents=True, exist_ok=True)
        target.write_text(
            json.dumps(report, ensure_ascii=False, indent=2) + "\n",
            encoding="utf-8",
        )
    return report


_MARKDOWN_LINK = re.compile(r"(?<!!)\[[^\]]+\]\(([^)]+)\)")


def _broken_document_links(root: Path) -> list[str]:
    broken: list[str] = []
    listed = _git_value(
        root,
        "-c",
        "core.quotepath=false",
        "ls-files",
        "--cached",
        "--others",
        "--exclude-standard",
        "--",
        "*.md",
    )
    documents = (
        [root / item for item in listed.splitlines() if item.strip()]
        if listed is not None
        else list(root.rglob("*.md"))
    )
    for document in sorted(documents):
        # A local move leaves the old tracked path in the index until staging.
        # Incoming links to a missing document are still checked below.
        if not document.exists():
            continue
        relative_document = document.relative_to(root).as_posix()
        try:
            text = document.read_text(encoding="utf-8")
        except (OSError, UnicodeError):
            broken.append(f"{relative_document}:unreadable")
            continue
        for raw_target in _MARKDOWN_LINK.findall(text):
            target = raw_target.strip().strip("<>").split("#", 1)[0]
            if not target or re.match(r"^[a-z][a-z0-9+.-]*:", target, re.IGNORECASE):
                continue
            resolved = (document.parent / target).resolve()
            if not resolved.is_relative_to(root) or not resolved.exists():
                broken.append(f"{relative_document}:{raw_target}")
    return broken


def _recorded_design_hash(execution_text: str) -> str | None:
    match = re.search(r"设计契约指纹：sha256:([0-9a-fA-F]{64})", execution_text)
    return match.group(1).casefold() if match else None


def _check_final_inputs(root: Path, p3_report: Mapping[str, Any]) -> tuple[list[_Check], dict[str, Any]]:
    # P3 aggregates the immutable, formally accepted P1 evidence. A newer
    # development build may be active for local feature work, but must never
    # silently replace the frozen audit inputs.
    build_id = "p1-4529453fc01e697b"
    report_root = root / "artifacts" / "rag" / build_id / "reports"
    p1 = _read_json(report_root / "p1-evaluation.json")
    p2 = _read_json(report_root / "p2-final-audited-v3.json")
    p24_dev = _read_json(report_root / "p2_4-dev-r2.json")
    p24_performance = _read_json(report_root / "p2_4-performance-r2.json")
    release = audit_release(root)
    execution_path = root / "docs" / "project" / "EXECUTION.md"
    design_path = root / "docs" / "project" / "DESIGN.md"
    final_report_path = root / "docs" / "evaluation" / "P3-FINAL.md"
    execution_text = execution_path.read_text(encoding="utf-8")
    final_report_text = final_report_path.read_text(encoding="utf-8") if final_report_path.is_file() else ""
    design_hash = _sha256(design_path)
    recorded_hash = _recorded_design_hash(execution_text)
    missing_design_ids = [item for item in P3_REQUIRED_DESIGN_IDS if item not in final_report_text]
    broken_links = _broken_document_links(root)
    with (root / "config" / "rag" / "hybrid.toml").open("rb") as handle:
        hybrid_config = tomllib.load(handle)
    p1_metrics = p1.get("metrics", {})
    name_metrics = p1_metrics.get("name_at_5", {}) if isinstance(p1_metrics, Mapping) else {}
    overall_metrics = p1_metrics.get("overall_at_20", {}) if isinstance(p1_metrics, Mapping) else {}
    p1_gate = p1.get("gate", {})
    p1_boundaries = p1.get("boundaries", {})
    boundary_keys = (
        "content_scope_contamination",
        "forbidden_hits",
        "identity_form_cross_evidence",
        "invalid_relationship_evidence",
        "missing_required_relationships",
        "pvp_contamination",
    )
    p1_boundaries_clear = isinstance(p1_boundaries, Mapping) and all(
        p1_boundaries.get(key) == 0 for key in boundary_keys
    )
    p2_decision = p2.get("final_decision", {})
    checks = [
        _Check("p1_frozen_gate", isinstance(p1_gate, Mapping) and p1_gate.get("passed") is True, "P1 frozen acceptance gate passed"),
        _Check("p1_boundaries", p1_boundaries_clear, "P1 identity, scope, PvP, forbidden-hit, and relationship boundaries are clear"),
        _Check("p1_name_recall", float(name_metrics.get("recall_at_k", 0.0)) >= 0.95, "P1 name Recall@5 >= 0.95"),
        _Check("p1_overall_recall", float(overall_metrics.get("recall_at_k", 0.0)) >= 0.90, "P1 overall Recall@20 >= 0.90"),
        _Check("p1_evidence_coverage", p1_metrics.get("result_row_evidence_coverage") == 1.0, "P1 result-row evidence coverage = 1.0"),
        _Check("p2_phase_frozen", p2.get("status") == "completed", "P2 audited final report is complete"),
        _Check("p24_public_gates", p24_dev.get("status") == "selected" and p24_performance.get("status") == "passed", "P2.4 public dev and performance evidence passed"),
        _Check("formal_profile_p1", isinstance(p2_decision, Mapping) and p2_decision.get("formal_profile") == "p1", "Formal retrieval profile remains P1"),
        _Check("hybrid_disabled", hybrid_config.get("enabled") is False, "Formal Hybrid configuration remains disabled"),
        _Check("p3_acceptance", p3_report.get("status") == "passed", "P3 frozen answer acceptance passed"),
        _Check("p3_code_binding", _p3_code_matches(root, p3_report), "P3 code and inputs match this checkout"),
        _Check("release_boundary", release.ok, "Public-demo release audit passed"),
        _Check("design_fingerprint", recorded_hash == design_hash, "Recorded design fingerprint matches DESIGN.md"),
        _Check("design_id_coverage", not missing_design_ids, "All P3-T7 design IDs are traced in the final report"),
        _Check("document_links", not broken_links, "Repository Markdown links resolve locally"),
    ]
    evidence = {
        "build_id": build_id,
        "design": {
            "path": "docs/project/DESIGN.md",
            "sha256": design_hash,
            "recorded_sha256": recorded_hash,
            "missing_ids": missing_design_ids,
        },
        "documents": {"broken_links": broken_links},
        "release": release.as_dict(),
        "frozen_reports": {
            "p1": {"path": str((report_root / "p1-evaluation.json").relative_to(root)).replace("\\", "/"), "sha256": _sha256(report_root / "p1-evaluation.json")},
            "p2": {"path": str((report_root / "p2-final-audited-v3.json").relative_to(root)).replace("\\", "/"), "sha256": _sha256(report_root / "p2-final-audited-v3.json")},
            "p24_dev": {"path": str((report_root / "p2_4-dev-r2.json").relative_to(root)).replace("\\", "/"), "sha256": _sha256(report_root / "p2_4-dev-r2.json")},
            "p24_performance": {"path": str((report_root / "p2_4-performance-r2.json").relative_to(root)).replace("\\", "/"), "sha256": _sha256(report_root / "p2_4-performance-r2.json")},
        },
        "dependency_lock": {"path": "uv.lock", "sha256": _sha256(root / "uv.lock")},
        "worktree": {
            "dirty": bool(_git_value(root, "status", "--porcelain")),
            "staged": bool(_git_value(root, "diff", "--cached", "--name-only")),
            "note": "The audit records and preserves the pre-existing dirty worktree; release safety is enforced separately.",
        },
    }
    return checks, evidence


def run_final_audit(
    project_root: str | Path = Path.cwd(),
    *,
    report_path: str | Path | None = None,
    p3_report_path: str | Path | None = None,
) -> dict[str, Any]:
    """Aggregate frozen P1/P2 evidence with a fresh P3 and release audit."""

    root = Path(project_root).resolve()
    manifest = _read_json(root / "artifacts" / "rag" / "current-manifest.json")
    build_id = str(manifest.get("active_build_id") or manifest.get("build_id") or "")
    default_report = root / "artifacts" / "rag" / build_id / "reports" / "final-audit.json"
    target = Path(report_path) if report_path is not None else default_report
    if not target.is_absolute():
        target = root / target
    p3_target = (
        Path(p3_report_path)
        if p3_report_path is not None
        else target.with_name("p3-answer-acceptance.json")
    )
    if not p3_target.is_absolute():
        p3_target = root / p3_target
    p3_report = run_p3_acceptance(root, report_path=p3_target)
    checks, evidence = _check_final_inputs(root, p3_report)
    evidence["p3_acceptance_report"] = {
        "path": (
            p3_target.relative_to(root).as_posix()
            if p3_target.is_relative_to(root)
            else None
        ),
        "report_version": p3_report["report_version"],
        "sha256": _sha256(p3_target),
    }
    report = {
        "schema_version": 1,
        "report_version": FINAL_AUDIT_VERSION,
        "status": "passed" if all(check.passed for check in checks) else "failed",
        "formal_retrieval_profile": "p1",
        "checks": [check.as_dict() for check in checks],
        "p3_metrics": p3_report["metrics"],
        "evidence": evidence,
        "limitations": [
            "P2.4 is not the formal profile because independent sealed F5 acceptance has not run.",
            "The public demo uses synthetic data and a deterministic offline provider.",
            "A hosted-model quality study and real vendor SDK are optional future integrations, not P1-P3 completion gates.",
            "P4 build recommendations and P5 narrative event reconstruction remain unimplemented candidates.",
        ],
        "owner_confirmation_required": True,
    }
    target.parent.mkdir(parents=True, exist_ok=True)
    target.write_text(
        json.dumps(report, ensure_ascii=False, indent=2) + "\n",
        encoding="utf-8",
    )
    return report


__all__ = [
    "FINAL_AUDIT_VERSION",
    "FinalAuditError",
    "P3_ACCEPTANCE_BUILD_ID",
    "P3_ACCEPTANCE_REPORT_VERSION",
    "P3_CODE_PATHS",
    "P3_REQUIRED_DESIGN_IDS",
    "run_final_audit",
    "run_p3_acceptance",
]
