"""Freeze the evidence-backed P2 exit decision without rerunning acceptance."""

from __future__ import annotations

from collections.abc import Mapping, Sequence
import hashlib
import json
import os
from pathlib import Path
import tomllib
from typing import Any

from elden_rag.evaluation.search_sources import SEARCH_CODE_PATHS


_ROOT = Path(__file__).resolve().parents[3]
_BUILD_ID = "p1-4529453fc01e697b"
_P2_CODE_PATHS = (
    *SEARCH_CODE_PATHS,
    "src/elden_rag/evaluation/acceptance.py",
    "src/elden_rag/evaluation/metrics.py",
    "src/elden_rag/evaluation/p2_evidence.py",
    "src/elden_rag/retrieval/embedding.py",
    "src/elden_rag/retrieval/base.py",
    "src/elden_rag/retrieval/bm25.py",
    "src/elden_rag/retrieval/exact.py",
    "src/elden_rag/retrieval/fusion.py",
    "src/elden_rag/retrieval/vector.py",
    "src/elden_rag/retrieval/hybrid.py",
    "src/elden_rag/retrieval/intent.py",
    "src/elden_rag/retrieval/planner.py",
    "src/elden_rag/retrieval/query.py",
    "src/elden_rag/retrieval/ranking.py",
    "src/elden_rag/retrieval/structured.py",
    "src/elden_rag/storage/vector_store.py",
    "src/elden_rag/evaluation/vector_benchmark.py",
    "src/elden_rag/evaluation/hybrid_benchmark.py",
    "src/elden_rag/evaluation/p2_freeze.py",
    "src/elden_rag/interfaces/cli.py",
)
_P2_SUPPORT_PATHS = (
    "pyproject.toml",
    "uv.lock",
    "schemas/rag/p2-golden-set.schema.json",
    "schemas/rag/p2-experiment-plan.schema.json",
    "evals/p2/manifest.json",
    "tests/rag/evaluation/test_hybrid_benchmark.py",
    "tests/rag/evaluation/test_p2_evidence.py",
    "tests/rag/evaluation/test_p2_freeze.py",
    "tests/rag/evaluation/test_p2_protocol.py",
    "tests/rag/retrieval/test_vector.py",
)


class P2FreezeError(ValueError):
    """Raised when the frozen P2 evidence is missing or inconsistent."""


def _sha256(path: Path) -> str:
    digest = hashlib.sha256()
    try:
        with path.open("rb") as handle:
            for block in iter(lambda: handle.read(1024 * 1024), b""):
                digest.update(block)
    except OSError as exc:
        raise P2FreezeError(f"cannot fingerprint P2 input {path}: {exc}") from exc
    return digest.hexdigest()


def _load_json(path: Path) -> dict[str, Any]:
    try:
        value = json.loads(path.read_text(encoding="utf-8"))
    except (OSError, UnicodeError, json.JSONDecodeError) as exc:
        raise P2FreezeError(f"invalid P2 JSON input {path}: {exc}") from exc
    if not isinstance(value, dict):
        raise P2FreezeError(f"P2 JSON input must be an object: {path}")
    return value


def _load_toml(path: Path) -> dict[str, Any]:
    try:
        value = tomllib.loads(path.read_text(encoding="utf-8"))
    except (OSError, UnicodeError, tomllib.TOMLDecodeError) as exc:
        raise P2FreezeError(f"invalid P2 TOML input {path}: {exc}") from exc
    if not isinstance(value, dict):  # pragma: no cover - tomllib always returns a dict
        raise P2FreezeError(f"P2 TOML input must be a table: {path}")
    return value


def _display(path: Path, *, project_root: Path) -> str:
    try:
        return path.resolve().relative_to(project_root.resolve()).as_posix()
    except ValueError:
        return path.resolve().as_posix()


def _require_mapping(value: object, label: str) -> Mapping[str, Any]:
    if not isinstance(value, Mapping):
        raise P2FreezeError(f"missing or invalid {label}")
    return value


def _assert_hash(path: Path, expected: object, label: str) -> str:
    actual = _sha256(path)
    if not isinstance(expected, str) or actual != expected:
        raise P2FreezeError(f"{label} hash does not match the frozen P2 evidence: {path}")
    return actual


def _artifact(path: Path, *, project_root: Path) -> dict[str, Any]:
    return {
        "path": _display(path, project_root=project_root),
        "sha256": _sha256(path),
        "size_bytes": path.stat().st_size,
    }


def _write_json_immutable(path: Path, value: Mapping[str, Any]) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    payload = json.dumps(value, ensure_ascii=False, indent=2, sort_keys=True) + "\n"
    if path.exists():
        if path.read_text(encoding="utf-8") == payload:
            return
        raise P2FreezeError(f"refusing to overwrite immutable P2 freeze artifact: {path}")
    temporary = path.with_suffix(path.suffix + ".tmp")
    temporary.write_text(payload, encoding="utf-8", newline="\n")
    os.replace(temporary, path)


def _ranking_diagnostics(report: Mapping[str, Any]) -> dict[str, int]:
    hybrid = _require_mapping(report.get("hybrid_on_p2_acceptance"), "Hybrid P2 result")
    per_query = hybrid.get("per_query")
    if not isinstance(per_query, list) or not per_query:
        raise P2FreezeError("Hybrid P2 result has no per-query evidence")

    positive_queries = 0
    rank_one = 0
    in_top20_below_first = 0
    top20_misses = 0
    for row in per_query:
        row = _require_mapping(row, "Hybrid per-query row")
        metrics = _require_mapping(row.get("metrics_at_20"), "Hybrid metrics_at_20")
        reciprocal_rank = metrics.get("reciprocal_rank")
        if reciprocal_rank is None:
            continue
        if not isinstance(reciprocal_rank, (int, float)):
            raise P2FreezeError("Hybrid reciprocal_rank must be numeric or null")
        positive_queries += 1
        if reciprocal_rank == 1.0:
            rank_one += 1
        elif reciprocal_rank > 0.0:
            in_top20_below_first += 1
        else:
            top20_misses += 1
    return {
        "positive_queries": positive_queries,
        "rank_one": rank_one,
        "correct_candidate_in_top20_below_rank_one": in_top20_below_first,
        "top20_misses": top20_misses,
    }


def _validate_exit_decision(
    report: Mapping[str, Any],
    remediation: Mapping[str, Any],
    evidence_audit: Mapping[str, Any],
    hybrid_config: Mapping[str, Any],
    reranker_config: Mapping[str, Any],
) -> None:
    if report.get("task") != "P2-T4" or report.get("split") != "acceptance":
        raise P2FreezeError("P2 freeze requires the completed P2-T4 acceptance report")
    if report.get("status") != "completed":
        raise P2FreezeError("P2-T4 acceptance report is not completed")
    gate = _require_mapping(report.get("gate"), "P2-T4 gate")
    decision = _require_mapping(report.get("decision"), "P2-T4 decision")
    correction = _require_mapping(report.get("report_correction"), "P2 correction audit")
    completion = _require_mapping(report.get("completion"), "P2-T4 completion")
    if gate.get("passed") is not False:
        raise P2FreezeError("P2-T5 no-reranker exit is valid only after Hybrid gate failure")
    if decision.get("adopt_hybrid") is not False or decision.get("formal_profile") != "p1":
        raise P2FreezeError("P2-T4 decision must retain the formal P1 profile")
    if decision.get("reranker_allowed") is not False:
        raise P2FreezeError("P2-T4 unexpectedly allows a Reranker")
    if correction.get("acceptance_rerun") is not False:
        raise P2FreezeError("corrected P2 evidence must prove acceptance was not rerun")
    if completion.get("parameters_changed_after_acceptance") is not False:
        raise P2FreezeError("P2 parameters changed after acceptance")
    if hybrid_config.get("enabled") is not False:
        raise P2FreezeError("formal Hybrid configuration must remain disabled")
    if reranker_config.get("enabled") is not False:
        raise P2FreezeError("formal Reranker configuration must remain disabled")
    reranker_decision = _require_mapping(
        reranker_config.get("decision"), "Reranker configuration decision"
    )
    if reranker_decision.get("status") != "not_triggered":
        raise P2FreezeError("Reranker configuration must record not_triggered")
    if remediation.get("formal_profile") != "p1":
        raise P2FreezeError("P2 remediation evidence does not retain P1")
    corrected_acceptance = _require_mapping(
        remediation.get("corrected_acceptance"), "corrected P2 acceptance evidence"
    )
    if corrected_acceptance.get("overall_gate_passed") is not False:
        raise P2FreezeError("P2 remediation evidence unexpectedly passes the Hybrid gate")
    method = _require_mapping(evidence_audit.get("method"), "P2 offline evidence-audit method")
    if (
        method.get("acceptance_rerun") is not False
        or method.get("retrieval_or_model_execution") is not False
        or method.get("source_per_query_rows_reused") is not True
    ):
        raise P2FreezeError("P2 evidence audit must reuse saved rows without rerunning acceptance")
    reassessment = _require_mapping(
        evidence_audit.get("quality_reassessment"), "P2 evidence quality reassessment"
    )
    if (
        reassessment.get("quality_gate_passed") is not False
        or reassessment.get("overall_gate_passed") is not False
    ):
        raise P2FreezeError("P2 evidence audit unexpectedly passes the Hybrid gate")
    audit_decision = _require_mapping(evidence_audit.get("decision"), "P2 evidence decision")
    if audit_decision.get("formal_profile") != "p1" or audit_decision.get("adopt_hybrid") is not False:
        raise P2FreezeError("P2 evidence audit must retain the P1 profile")


def freeze_p2(
    *,
    project_root: Path | str = _ROOT,
    output_root: Path | str = "artifacts/rag",
    acceptance_report_path: Path | str | None = None,
    remediation_report_path: Path | str | None = None,
    evidence_audit_path: Path | str | None = None,
    final_report_path: Path | str | None = None,
    manifest_path: Path | str | None = None,
    code_paths: Sequence[Path | str] = _P2_CODE_PATHS,
    support_paths: Sequence[Path | str] = _P2_SUPPORT_PATHS,
) -> dict[str, Any]:
    """Validate existing P2 evidence and freeze the P1 exit profile.

    This operation reads saved reports only. It neither imports model runtimes nor
    executes development or acceptance queries.
    """

    project_root = Path(project_root).resolve()
    output_root = Path(output_root)
    if not output_root.is_absolute():
        output_root = project_root / output_root
    output_root = output_root.resolve()
    build_root = output_root / _BUILD_ID
    reports_root = build_root / "reports"
    acceptance_path = Path(acceptance_report_path or reports_root / "p2-hybrid.json").resolve()
    remediation_path = Path(
        remediation_report_path or reports_root / "p2-hybrid-remediation.json"
    ).resolve()
    evidence_path = Path(
        evidence_audit_path or reports_root / "p2-evidence-audit-v2.json"
    ).resolve()
    final_path = Path(
        final_report_path or reports_root / "p2-final-audited-v3.json"
    ).resolve()
    frozen_manifest_path = Path(
        manifest_path or build_root / "p2-manifest-audited-v3.json"
    ).resolve()

    plan_path = project_root / "evals" / "p2" / "experiment-plan.yaml"
    hybrid_config_path = project_root / "config" / "rag" / "hybrid.toml"
    reranker_config_path = project_root / "config" / "rag" / "reranker.toml"
    build_manifest_path = build_root / "build-manifest.json"
    vector_manifest_path = build_root / "vector-manifest.json"

    plan = _load_json(plan_path)
    report = _load_json(acceptance_path)
    remediation = _load_json(remediation_path)
    evidence_audit = _load_json(evidence_path)
    corrected_acceptance = _require_mapping(
        evidence_audit.get("quality_reassessment"), "audited P2 acceptance evidence"
    )
    hybrid_config = _load_toml(hybrid_config_path)
    reranker_config = _load_toml(reranker_config_path)
    build_manifest = _load_json(build_manifest_path)
    vector_manifest = _load_json(vector_manifest_path)
    _validate_exit_decision(
        report, remediation, evidence_audit, hybrid_config, reranker_config
    )

    if plan.get("status") != "pre_registered" or plan.get("plan_id") != "p2-hybrid-v1":
        raise P2FreezeError("unexpected P2 experiment plan")
    baseline = _require_mapping(plan.get("baseline"), "P2 baseline binding")
    if baseline.get("build_id") != _BUILD_ID or build_manifest.get("build_id") != _BUILD_ID:
        raise P2FreezeError("P2 build ID does not match the frozen P1 build")
    _assert_hash(build_manifest_path, baseline.get("build_manifest_sha256"), "build manifest")
    if vector_manifest.get("build_id") != _BUILD_ID:
        raise P2FreezeError("vector manifest build ID does not match P2")
    _assert_hash(plan_path, vector_manifest.get("plan_sha256"), "experiment plan")

    report_plan = _require_mapping(report.get("plan"), "P2 report plan")
    _assert_hash(plan_path, report_plan.get("sha256"), "acceptance report plan")
    audit_inputs = _require_mapping(evidence_audit.get("inputs"), "P2 evidence-audit inputs")
    audit_acceptance = _require_mapping(
        audit_inputs.get("acceptance_report"), "P2 evidence-audit acceptance report"
    )
    _assert_hash(
        acceptance_path,
        audit_acceptance.get("sha256"),
        "evidence-audit acceptance report",
    )
    audit_build = _require_mapping(
        audit_inputs.get("build_manifest"), "P2 evidence-audit build manifest"
    )
    _assert_hash(build_manifest_path, audit_build.get("sha256"), "evidence-audit build manifest")
    selection = _require_mapping(report.get("selection"), "P2 selected Hybrid configuration")
    selected_dev_path = project_root / str(selection.get("dev_report_path", ""))
    _assert_hash(selected_dev_path, selection.get("dev_report_sha256"), "selected dev report")

    datasets = _require_mapping(plan.get("datasets"), "P2 datasets")
    dataset_artifacts: dict[str, dict[str, Any]] = {}
    for name, raw_entry in sorted(datasets.items()):
        entry = _require_mapping(raw_entry, f"P2 dataset {name}")
        path = project_root / str(entry.get("path", ""))
        _assert_hash(path, entry.get("sha256"), f"P2 dataset {name}")
        dataset_artifacts[str(name)] = _artifact(path, project_root=project_root)

    diagnostics = _ranking_diagnostics(report)
    baseline_metrics = _require_mapping(
        _require_mapping(report.get("baseline_p1_on_p2_acceptance"), "P2 baseline result").get("metrics"),
        "P2 baseline metrics",
    )
    hybrid_result = _require_mapping(report.get("hybrid_on_p2_acceptance"), "P2 Hybrid result")
    hybrid_metrics = _require_mapping(hybrid_result.get("metrics"), "P2 Hybrid metrics")
    hybrid_timing = _require_mapping(hybrid_result.get("timing_ms"), "P2 Hybrid timing")
    hybrid_total = _require_mapping(hybrid_timing.get("hybrid_total"), "P2 Hybrid timing total")
    gate = _require_mapping(report.get("gate"), "P2-T4 gate")
    quality_gain = _require_mapping(gate.get("quality_gain"), "P2 quality gain")

    final_report: dict[str, Any] = {
        "schema_version": 1,
        "report_version": "p2-final-audited-v3",
        "task": "P2-T5",
        "status": "completed",
        "build_id": _BUILD_ID,
        "acceptance_policy": {
            "acceptance_rerun": False,
            "source_per_query_rows_reused": True,
            "parameters_changed_after_acceptance": False,
            "reranker_acceptance_run": False,
            "future_overwrite_guard_enabled": True,
            "historical_pre_run_receipt_available": False,
        },
        "reranker_gate": {
            "evaluated": True,
            "triggered": False,
            "candidate_comparison_count": 0,
            "model_downloaded": False,
            "preconditions": {
                "formal_hybrid_admitted": False,
                **diagnostics,
            },
            "adoption_thresholds": {
                "macro_mrr_gain_over_hybrid": 0.02,
                "warm_p95_increment_ms": 500.0,
                "total_warm_p95_ms": 2000.0,
            },
            "reason": (
                "The formal Hybrid gate failed on latency and retained P1. "
                "A Reranker cannot repair the Qdrant filtering bottleneck or the Top20 miss, "
                "so its formal-entry precondition is not met."
            ),
        },
        "p2_metrics": {
            "baseline_p1_macro_mrr": baseline_metrics.get("mrr"),
            "hybrid_macro_mrr": hybrid_metrics.get("mrr"),
            "hybrid_macro_mrr_gain": quality_gain.get("macro_mrr"),
            "baseline_p1_recall_at_20": baseline_metrics.get("recall_at_20"),
            "hybrid_recall_at_20": hybrid_metrics.get("recall_at_20"),
            "hybrid_recall_at_20_gain": quality_gain.get("recall_at_20"),
            "hybrid_warm_p95_ms": hybrid_total.get("p95_ms"),
            "hybrid_quality_gate_passed": corrected_acceptance.get("quality_gate_passed"),
            "hybrid_ranking_gain_passed": corrected_acceptance.get("ranking_gain_passed"),
            "hybrid_evidence_contract_passed": corrected_acceptance.get(
                "evidence_contract_passed"
            ),
            "hybrid_status_errors": corrected_acceptance.get("hybrid_status_errors"),
            "hybrid_forbidden_hits": corrected_acceptance.get("hybrid_forbidden_hits"),
            "hybrid_boundary_errors": corrected_acceptance.get("hybrid_boundary_errors"),
            "hybrid_latency_gate_passed": corrected_acceptance.get("latency_gate_passed"),
            "hybrid_overall_gate_passed": corrected_acceptance.get("overall_gate_passed"),
        },
        "final_decision": {
            "formal_profile": "p1",
            "hybrid_enabled": False,
            "reranker_enabled": False,
            "p1_fallback_verified": True,
            "p2_phase_complete": True,
        },
        "known_limitations": [
            "Qdrant Local payload and nested filtering exceeds the registered Hybrid latency gate.",
            "One P2 relationship paraphrase lacks the required formal relationship evidence.",
            "One P2 positive query misses the required entity in Top20.",
            "P2 negative-semantic status handling remains incomplete.",
            "Saved Hybrid rows do not satisfy every declared P2 evidence contract.",
            "Historical P2 acceptance peak_rss_bytes is unavailable and was not reconstructed.",
            "The historical acceptance predates the exclusive run receipt; future reruns are now blocked by the existing report and receipt guard.",
        ],
        "source_evidence": {
            "hybrid_acceptance": _artifact(acceptance_path, project_root=project_root),
            "hybrid_remediation": _artifact(remediation_path, project_root=project_root),
            "offline_evidence_audit": _artifact(evidence_path, project_root=project_root),
            "selected_dev_report": _artifact(selected_dev_path, project_root=project_root),
        },
    }
    _write_json_immutable(final_path, final_report)

    code_artifacts: dict[str, dict[str, Any]] = {}
    for raw_path in code_paths:
        path = Path(raw_path)
        if not path.is_absolute():
            path = project_root / path
        code_artifacts[_display(path, project_root=project_root)] = _artifact(
            path, project_root=project_root
        )

    support_artifacts: dict[str, dict[str, Any]] = {}
    for raw_path in support_paths:
        path = Path(raw_path)
        if not path.is_absolute():
            path = project_root / path
        support_artifacts[_display(path, project_root=project_root)] = _artifact(
            path, project_root=project_root
        )

    frozen_manifest: dict[str, Any] = {
        "schema_version": 1,
        "manifest_version": "p2-final-audited-v3",
        "task": "P2-T5",
        "status": "frozen",
        "build_id": _BUILD_ID,
        "plan": _artifact(plan_path, project_root=project_root),
        "final_retrieval_profile": {
            "profile": "p1",
            "hybrid_enabled": False,
            "reranker_enabled": False,
        },
        "configs": {
            "hybrid": _artifact(hybrid_config_path, project_root=project_root),
            "reranker": _artifact(reranker_config_path, project_root=project_root),
        },
        "code": code_artifacts,
        "supporting_inputs_and_tests": support_artifacts,
        "datasets": dataset_artifacts,
        "reports": {
            "p2_final": _artifact(final_path, project_root=project_root),
            "p2_hybrid_acceptance": _artifact(acceptance_path, project_root=project_root),
            "p2_hybrid_remediation": _artifact(remediation_path, project_root=project_root),
            "p2_offline_evidence_audit": _artifact(evidence_path, project_root=project_root),
            "p2_hybrid_dev": _artifact(selected_dev_path, project_root=project_root),
        },
        "indexes": {
            "build_manifest": _artifact(build_manifest_path, project_root=project_root),
            "vector_manifest": _artifact(vector_manifest_path, project_root=project_root),
        },
        "experimental_vector_model": vector_manifest.get("candidate"),
        "acceptance_policy": final_report["acceptance_policy"],
        "reranker_gate": {
            "triggered": False,
            "candidate_comparison_count": 0,
            "model_downloaded": False,
        },
    }
    _write_json_immutable(frozen_manifest_path, frozen_manifest)
    return {
        "report": final_report,
        "manifest": frozen_manifest,
        "report_path": final_path,
        "manifest_path": frozen_manifest_path,
    }


__all__ = ["P2FreezeError", "freeze_p2"]
