from __future__ import annotations

import hashlib
import json
from pathlib import Path

import pytest

from elden_rag.evaluation.p2_freeze import P2FreezeError, freeze_p2


BUILD_ID = "p1-4529453fc01e697b"


def _write_json(path: Path, value: object) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(json.dumps(value, ensure_ascii=False), encoding="utf-8")


def _sha256(path: Path) -> str:
    return hashlib.sha256(path.read_bytes()).hexdigest()


def _prepare_frozen_inputs(root: Path) -> Path:
    output_root = root / "artifacts" / "rag"
    build_root = output_root / BUILD_ID
    reports_root = build_root / "reports"

    dataset = root / "evals" / "p2" / "acceptance.jsonl"
    dataset.parent.mkdir(parents=True, exist_ok=True)
    dataset.write_text('{"query_id":"fixture"}\n', encoding="utf-8")
    build_manifest = build_root / "build-manifest.json"
    _write_json(build_manifest, {"build_id": BUILD_ID})
    plan_path = root / "evals" / "p2" / "experiment-plan.yaml"
    _write_json(
        plan_path,
        {
            "status": "pre_registered",
            "plan_id": "p2-hybrid-v1",
            "baseline": {
                "build_id": BUILD_ID,
                "build_manifest_sha256": _sha256(build_manifest),
            },
            "datasets": {
                "p2_acceptance": {
                    "path": "evals/p2/acceptance.jsonl",
                    "sha256": _sha256(dataset),
                }
            },
        },
    )
    _write_json(
        build_root / "vector-manifest.json",
        {
            "build_id": BUILD_ID,
            "plan_sha256": _sha256(plan_path),
            "candidate": {"model_id": "fixture", "revision": "abc"},
        },
    )

    config_root = root / "config" / "rag"
    config_root.mkdir(parents=True, exist_ok=True)
    (config_root / "hybrid.toml").write_text("enabled = false\n", encoding="utf-8")
    (config_root / "reranker.toml").write_text(
        'enabled = false\n[decision]\nstatus = "not_triggered"\n',
        encoding="utf-8",
    )
    dev_report = reports_root / "p2-hybrid-dev.json"
    _write_json(dev_report, {"status": "completed"})
    per_query = [
        {"metrics_at_20": {"reciprocal_rank": 1.0}},
        {"metrics_at_20": {"reciprocal_rank": 0.25}},
        {"metrics_at_20": {"reciprocal_rank": 0.0}},
        {"metrics_at_20": {"reciprocal_rank": None}},
    ]
    _write_json(
        reports_root / "p2-hybrid.json",
        {
            "task": "P2-T4",
            "split": "acceptance",
            "status": "completed",
            "gate": {
                "passed": False,
                "quality_gain": {"macro_mrr": 0.12, "recall_at_20": 0.0},
            },
            "decision": {
                "adopt_hybrid": False,
                "formal_profile": "p1",
                "reranker_allowed": False,
            },
            "report_correction": {"acceptance_rerun": False},
            "completion": {"parameters_changed_after_acceptance": False},
            "plan": {"sha256": _sha256(plan_path)},
            "selection": {
                "dev_report_path": f"artifacts/rag/{BUILD_ID}/reports/p2-hybrid-dev.json",
                "dev_report_sha256": _sha256(dev_report),
            },
            "baseline_p1_on_p2_acceptance": {
                "metrics": {"mrr": 0.68, "recall_at_20": 0.92}
            },
            "hybrid_on_p2_acceptance": {
                "metrics": {"mrr": 0.80, "recall_at_20": 0.92},
                "timing_ms": {"hybrid_total": {"p95_ms": 514.0}},
                "per_query": per_query,
            },
        },
    )
    _write_json(
        reports_root / "p2-hybrid-remediation.json",
        {
            "formal_profile": "p1",
            "corrected_acceptance": {
                "quality_gate_passed": True,
                "latency_gate_passed": False,
                "overall_gate_passed": False,
            },
        },
    )
    acceptance_report = reports_root / "p2-hybrid.json"
    _write_json(
        reports_root / "p2-evidence-audit-v2.json",
        {
            "method": {
                "acceptance_rerun": False,
                "retrieval_or_model_execution": False,
                "source_per_query_rows_reused": True,
            },
            "inputs": {
                "acceptance_report": {"sha256": _sha256(acceptance_report)},
                "build_manifest": {"sha256": _sha256(build_manifest)},
            },
            "quality_reassessment": {
                "ranking_gain_passed": True,
                "evidence_contract_passed": False,
                "quality_gate_passed": False,
                "latency_gate_passed": False,
                "overall_gate_passed": False,
                "hybrid_status_errors": 1,
                "hybrid_forbidden_hits": 1,
                "hybrid_boundary_errors": 1,
            },
            "decision": {"formal_profile": "p1", "adopt_hybrid": False},
        },
    )
    (root / "fixture.py").write_text("# frozen P2 code\n", encoding="utf-8")
    return output_root


def test_freeze_p2_records_no_reranker_and_binds_artifacts(tmp_path: Path) -> None:
    output_root = _prepare_frozen_inputs(tmp_path)

    result = freeze_p2(
        project_root=tmp_path,
        output_root=output_root,
        code_paths=("fixture.py",),
        support_paths=(),
    )

    report = result["report"]
    manifest = result["manifest"]
    assert report["reranker_gate"]["triggered"] is False
    assert report["reranker_gate"]["candidate_comparison_count"] == 0
    assert report["reranker_gate"]["preconditions"] == {
        "formal_hybrid_admitted": False,
        "positive_queries": 3,
        "rank_one": 1,
        "correct_candidate_in_top20_below_rank_one": 1,
        "top20_misses": 1,
    }
    assert report["acceptance_policy"]["acceptance_rerun"] is False
    assert manifest["status"] == "frozen"
    assert manifest["final_retrieval_profile"] == {
        "profile": "p1",
        "hybrid_enabled": False,
        "reranker_enabled": False,
    }
    final_path = output_root / BUILD_ID / "reports" / "p2-final-audited-v3.json"
    assert manifest["reports"]["p2_final"]["sha256"] == _sha256(final_path)

    first_manifest = Path(result["manifest_path"]).read_bytes()
    freeze_p2(
        project_root=tmp_path,
        output_root=output_root,
        code_paths=("fixture.py",),
        support_paths=(),
    )
    assert Path(result["manifest_path"]).read_bytes() == first_manifest


def test_freeze_p2_rejects_enabled_reranker(tmp_path: Path) -> None:
    output_root = _prepare_frozen_inputs(tmp_path)
    (tmp_path / "config" / "rag" / "reranker.toml").write_text(
        'enabled = true\n[decision]\nstatus = "not_triggered"\n',
        encoding="utf-8",
    )

    with pytest.raises(P2FreezeError, match="must remain disabled"):
        freeze_p2(
            project_root=tmp_path,
            output_root=output_root,
            code_paths=("fixture.py",),
            support_paths=(),
        )


def test_freeze_p2_refuses_to_replace_changed_frozen_output(tmp_path: Path) -> None:
    output_root = _prepare_frozen_inputs(tmp_path)
    result = freeze_p2(
        project_root=tmp_path,
        output_root=output_root,
        code_paths=("fixture.py",),
        support_paths=(),
    )
    Path(result["report_path"]).write_text("{}\n", encoding="utf-8")

    with pytest.raises(P2FreezeError, match="refusing to overwrite immutable"):
        freeze_p2(
            project_root=tmp_path,
            output_root=output_root,
            code_paths=("fixture.py",),
            support_paths=(),
        )
