from __future__ import annotations

import json
from pathlib import Path

from elden_rag.evaluation.final_audit import run_final_audit, run_p3_acceptance


ROOT = Path(__file__).resolve().parents[3]


def test_frozen_p3_acceptance_passes_all_contract_and_fact_gates(tmp_path: Path) -> None:
    report_path = tmp_path / "p3-answer-acceptance.json"

    report = run_p3_acceptance(ROOT, report_path=report_path)

    assert report["status"] == "passed"
    assert report["metrics"]["case_count"] == 64
    assert report["metrics"]["failed_cases"] == 0
    assert report["metrics"]["answer_citation_coverage"] == 1.0
    assert report["metrics"]["no_evidence_statements"] == 0
    assert report["metrics"]["status_accuracy"] == 1.0
    assert report["metrics"]["error_stage_accuracy"] == 1.0
    assert report["fact_review"]["reviewed_case_count"] == 28
    assert report["fact_review"]["unsupported_claim_count"] == 0
    assert len(report["bindings"]["code"]["sha256"]) == 64
    assert {
        item["path"] for item in report["bindings"]["code"]["inputs"]
    } >= {
        "src/elden_rag/answering/answer_service.py",
        "src/elden_rag/domain/answer.py",
        "src/elden_rag/evaluation/final_audit.py",
    }
    assert {row["scenario"] for row in report["per_query"]} == {
        "evidence_sufficient",
        "evidence_insufficient",
        "conflict",
        "ambiguous",
        "no_results",
        "provider_violation",
        "provider_failure",
    }
    assert all(row["passed"] for row in report["per_query"])
    assert json.loads(report_path.read_text(encoding="utf-8"))["status"] == "passed"


def test_p3_acceptance_report_has_no_local_path_or_secret_values(tmp_path: Path) -> None:
    report_path = tmp_path / "p3-answer-acceptance.json"
    run_p3_acceptance(ROOT, report_path=report_path)

    text = report_path.read_text(encoding="utf-8").casefold()

    assert "d:\\" not in text
    assert "c:\\users" not in text
    assert "elden_rag_data_root" not in text
    assert "api_key" not in text


def test_final_audit_aggregates_frozen_reports_and_release_boundary(tmp_path: Path) -> None:
    report = run_final_audit(
        ROOT,
        report_path=tmp_path / "final-audit.json",
        p3_report_path=tmp_path / "p3-answer-acceptance.json",
    )

    assert report["status"] == "passed"
    assert report["formal_retrieval_profile"] == "p1"
    assert report["owner_confirmation_required"] is True
    assert all(check["passed"] for check in report["checks"])
    assert {check["check_id"] for check in report["checks"]} >= {
        "p1_frozen_gate",
        "p1_boundaries",
    }
    assert len(report["evidence"]["p3_acceptance_report"]["sha256"]) == 64
    assert report["evidence"]["p3_acceptance_report"]["path"] is None
    assert report["evidence"]["worktree"]["staged"] is False
