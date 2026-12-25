"""Freeze the P2.2 development outcome without opening external acceptance."""

from __future__ import annotations

from collections.abc import Mapping
import hashlib
import json
import os
from pathlib import Path
from typing import Any

from elden_rag.evaluation.search_sources import SEARCH_CODE_PATHS
from elden_rag.evaluation.p22_benchmark import (
    _BUILD_ID,
    _CANONICAL_OUTPUT_ROOT,
    _ROOT,
    _sha256,
    load_p22_manifest,
    load_p22_plan,
)
from elden_rag.retrieval import HybridConfig


class P22FreezeError(ValueError):
    """Raised when the P2.2 no-candidate outcome cannot be frozen safely."""


def _display(path: Path, *, project_root: Path) -> str:
    try:
        return path.resolve().relative_to(project_root.resolve()).as_posix()
    except ValueError:
        return path.resolve().as_posix()


def _artifact(path: Path, *, project_root: Path) -> dict[str, Any]:
    if not path.is_file():
        raise P22FreezeError(f"missing P2.2 artifact: {path}")
    try:
        size = path.stat().st_size
    except OSError as exc:
        raise P22FreezeError(f"cannot stat P2.2 artifact: {path}") from exc
    return {"path": _display(path, project_root=project_root), "sha256": _sha256(path), "size_bytes": size}


def _load_json(path: Path) -> dict[str, Any]:
    try:
        value = json.loads(path.read_text(encoding="utf-8"))
    except (OSError, UnicodeError, json.JSONDecodeError) as exc:
        raise P22FreezeError(f"invalid P2.2 JSON artifact {path}") from exc
    if not isinstance(value, dict):
        raise P22FreezeError(f"P2.2 artifact must be an object: {path}")
    return value


def _write_immutable(path: Path, value: Mapping[str, Any]) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    payload = json.dumps(value, ensure_ascii=False, indent=2, sort_keys=True) + "\n"
    if path.exists():
        try:
            if path.read_text(encoding="utf-8") == payload:
                return
        except (OSError, UnicodeError) as exc:
            raise P22FreezeError(f"cannot inspect existing P2.2 freeze artifact: {path}") from exc
        raise P22FreezeError(f"refusing to overwrite immutable P2.2 artifact: {path}")
    temporary = path.with_suffix(path.suffix + ".tmp")
    try:
        temporary.write_text(payload, encoding="utf-8", newline="\n")
        os.replace(temporary, path)
    except OSError as exc:
        try:
            temporary.unlink(missing_ok=True)
        except OSError:
            pass
        raise P22FreezeError(f"cannot write immutable P2.2 artifact: {path}") from exc


def _project_path(project_root: Path, relative: str) -> Path:
    path = (project_root / relative).resolve()
    if not path.is_relative_to(project_root.resolve()):
        raise P22FreezeError(f"P2.2 artifact path escapes project root: {relative}")
    return path


def _validate_dev_report(report_path: Path, plan: Mapping[str, Any], plan_path: Path, project_root: Path) -> dict[str, Any]:
    report = _load_json(report_path)
    if report.get("task") != "P2.2-T3" or report.get("status") != "completed" or report.get("split") != "dev":
        raise P22FreezeError("P2.2 freeze requires a completed dev report")
    plan_info = report.get("plan") or {}
    if plan_info.get("plan_id") != plan["plan_id"] or plan_info.get("sha256") != _sha256(plan_path):
        raise P22FreezeError("P2.2 dev report is not bound to the current plan")
    evaluation = report.get("evaluation") or {}
    if evaluation.get("acceptance_used") is not False or int(evaluation.get("queries", -1)) != 32:
        raise P22FreezeError("P2.2 dev report does not prove dev-only evaluation")
    completion = report.get("completion") or {}
    if completion.get("p2_2_acceptance_used") is not False or completion.get("formal_config_enabled") is not False:
        raise P22FreezeError("P2.2 dev report does not prove the P1 fallback state")
    selection = report.get("selection") or {}
    if selection.get("selected") is not None or int(selection.get("eligible_count", -1)) != 0:
        raise P22FreezeError("P2.2 freeze requires no eligible dev candidate")
    performance = report.get("performance")
    if not isinstance(performance, Mapping) or not all(
        key in performance
        for key in (
            "process_start_to_first_result_ms",
            "startup_to_ready_ms",
            "first_query_after_ready_ms",
            "stage_timings_ms",
            "cold_samples",
            "warm",
        )
    ):
        raise P22FreezeError("P2.2 dev report is missing the cold/warm performance contract")
    report_eval_path = evaluation.get("path")
    if report_eval_path:
        # P2.2 reports deliberately omit a path for external acceptance; the
        # dev source must remain the declared public reference.
        resolved = _project_path(project_root, str(report_eval_path))
        if not resolved.is_file():
            raise P22FreezeError("P2.2 dev report evaluation source is missing")
        if evaluation.get("sha256") is not None and evaluation.get("sha256") != _sha256(resolved):
            raise P22FreezeError("P2.2 dev evaluation hash is inconsistent")
    return report


def _validate_frozen_p1(project_root: Path, plan: Mapping[str, Any]) -> dict[str, Any]:
    baseline = plan["datasets"]["p1_baseline"]
    build_manifest = project_root / "artifacts" / "rag" / _BUILD_ID / "build-manifest.json"
    chunks = project_root / "artifacts" / "rag" / _BUILD_ID / "chunks.jsonl"
    if _sha256(build_manifest) != baseline["build_manifest_sha256"]:
        raise P22FreezeError("P2.2 frozen P1 build manifest changed")
    if _sha256(chunks) != baseline["chunks_sha256"]:
        raise P22FreezeError("P2.2 frozen P1 chunks changed")
    manifest = _load_json(build_manifest)
    if manifest.get("build_id") != _BUILD_ID or manifest.get("database_sha256") != baseline["database_sha256"]:
        raise P22FreezeError("P2.2 frozen P1 database binding changed")
    return {
        "build_manifest": _artifact(build_manifest, project_root=project_root),
        "chunks": _artifact(chunks, project_root=project_root),
        "database_sha256": str(manifest.get("database_sha256") or ""),
    }


_CODE_PATHS = (
    *SEARCH_CODE_PATHS,
    "src/elden_rag/evaluation/p22_benchmark.py",
    "src/elden_rag/evaluation/p22_freeze.py",
    "src/elden_rag/retrieval/embedding.py",
    "src/elden_rag/retrieval/evidence_hydrator.py",
    "src/elden_rag/retrieval/exact.py",
    "src/elden_rag/retrieval/folding.py",
    "src/elden_rag/retrieval/hybrid.py",
    "src/elden_rag/retrieval/mention.py",
    "src/elden_rag/retrieval/planner.py",
    "src/elden_rag/retrieval/structured.py",
    "src/elden_rag/storage/repository.py",
    "src/elden_rag/storage/vector_store.py",
    "src/elden_rag/interfaces/cli.py",
)


def freeze_p22(
    *,
    project_root: Path | str = _ROOT,
    output_root: Path | str = "artifacts/rag",
    dev_report_path: Path | str | None = None,
    final_report_path: Path | str | None = None,
    manifest_path: Path | str | None = None,
) -> dict[str, Any]:
    """Freeze the protocol-valid P1-retained result when dev has no candidate."""

    project_root = Path(project_root).resolve()
    if project_root != _ROOT.resolve():
        raise P22FreezeError(f"P2.2 freeze must run against the repository root: {_ROOT}")
    resolved_output = Path(output_root)
    if not resolved_output.is_absolute():
        resolved_output = project_root / resolved_output
    if resolved_output.resolve() != _CANONICAL_OUTPUT_ROOT:
        raise P22FreezeError(f"P2.2 freeze output root is fixed: {_CANONICAL_OUTPUT_ROOT}")
    plan_path = project_root / "evals" / "p2_2" / "experiment-plan.yaml"
    plan = load_p22_plan(plan_path)
    load_p22_manifest(plan=plan)
    default_dev = resolved_output / _BUILD_ID / "reports" / "p2_2-dev.json"
    dev_path = Path(dev_report_path or default_dev).resolve()
    report = _validate_dev_report(dev_path, plan, plan_path, project_root)
    frozen_p1 = _validate_frozen_p1(project_root, plan)
    formal_config_path = project_root / "config" / "rag" / "hybrid.toml"
    formal_config = HybridConfig.from_toml(formal_config_path)
    if formal_config.enabled:
        raise P22FreezeError("formal P1 configuration unexpectedly enables Hybrid")

    final_report_path = Path(final_report_path or resolved_output / _BUILD_ID / "reports" / "p2_2-final.json").resolve()
    final_manifest_path = Path(manifest_path or resolved_output / _BUILD_ID / "p2_2" / "p2_2-final-manifest.json").resolve()
    build_root = (resolved_output / _BUILD_ID).resolve()
    if not final_report_path.is_relative_to(build_root) or not final_manifest_path.is_relative_to(build_root):
        raise P22FreezeError(f"P2.2 final artifacts must stay under {build_root}")

    plan_artifact = _artifact(plan_path, project_root=project_root)
    dev_artifact = _artifact(dev_path, project_root=project_root)
    schema_artifact = _artifact(project_root / "schemas" / "rag" / "p2_2-golden-set.schema.json", project_root=project_root)
    report_schema_artifact = _artifact(project_root / "schemas" / "rag" / "p2_2-report.schema.json", project_root=project_root)
    dev_decl = plan["datasets"]["dev"]
    formal_before = _artifact(formal_config_path, project_root=project_root)
    final_report = {
        "schema_version": 1,
        "report_version": "p2_2-final-v1",
        "task": "P2.2-T5",
        "status": "completed",
        "split": "dev",
        "evaluation": {
            "source": "p2_1-dev-read-only",
            "queries": int((report.get("evaluation") or {}).get("queries", 32)),
            "acceptance_used": False,
        },
        "plan": {
            "path": _display(plan_path, project_root=project_root),
            "sha256": _sha256(plan_path),
            "plan_id": plan["plan_id"],
            "design_sha256": plan["design_contract"]["design_sha256"],
        },
        "build": {
            "build_id": _BUILD_ID,
            "build_manifest_sha256": str(plan["datasets"]["p1_baseline"]["build_manifest_sha256"]),
            "database_sha256": str(plan["datasets"]["p1_baseline"]["database_sha256"]),
        },
        "performance": dict(report.get("performance") or {}),
        "selection": dict(report.get("selection") or {}),
        "build_id": _BUILD_ID,
        "final_decision": {
            "formal_profile": "p1",
            "hybrid_enabled": False,
            "reranker_enabled": False,
            "p2_2_implementation_complete": True,
            "p2_2_candidate_locked": False,
            "p2_2_acceptance_executed": False,
            "p1_fallback_verified": True,
        },
        "acceptance_policy": {
            "storage": "external_sealed",
            "metadata_only_in_workspace": True,
            "acceptance_executed": False,
            "receipt_created": False,
            "reason": "No P2.2 dev candidate passed the complete quality, evidence, boundary, warm/cold and resource gate; P1 is retained.",
        },
        "dev_gate": {
            "report": dev_artifact,
            "selection": dict(report.get("selection") or {}),
            "performance": dict(report.get("performance") or {}),
            "parameter_sensitivity": dict(report.get("parameter_sensitivity") or {}),
        },
        "rollback": {
            "formal_config": formal_before,
            "action": "keep config/rag/hybrid.toml disabled; any P2.2 derived index remains opt-in and rebuildable",
            "p1_profile": "p1",
        },
        "known_limitations": [
            "P2.2 external acceptance was not supplied and was not opened.",
            "No candidate can be promoted without all registered cold, resource and quality fields.",
            "Reranker, remote inference and Qdrant formal admission remain off.",
        ],
        "source_evidence": {
            "plan": plan_artifact,
            "manifest": _artifact(project_root / "evals" / "p2_2" / "manifest.json", project_root=project_root),
            "golden_schema": schema_artifact,
            "report_schema": report_schema_artifact,
            "dev": dev_artifact,
            "p1_build": frozen_p1,
            "p1_baseline": dict(plan["datasets"]["p1_baseline"]),
            "dev_source": {
                "path": str(dev_decl["path"]),
                "records": int(dev_decl["records"]),
                "sha256": str(dev_decl["sha256"]),
            },
        },
    }
    _write_immutable(final_report_path, final_report)

    code_artifacts = {
        relative: _artifact(project_root / relative, project_root=project_root)
        for relative in _CODE_PATHS
    }
    support_artifacts = {
        relative: _artifact(project_root / relative, project_root=project_root)
        for relative in (
            "pyproject.toml",
            "uv.lock",
            "config/rag/hybrid.toml",
            "config/rag/hybrid-p2_1.toml",
            "config/rag/hybrid-p2_2.toml",
            "evals/p2_2/experiment-plan.yaml",
            "evals/p2_2/manifest.json",
            "schemas/rag/p2_2-golden-set.schema.json",
            "schemas/rag/p2_2-report.schema.json",
            "tests/rag/evaluation/test_p22_protocol.py",
            "tests/rag/retrieval/test_p22_admission.py",
        )
        if (project_root / relative).is_file()
    }
    final_manifest = {
        "schema_version": 1,
        "manifest_version": "p2_2-final-v1",
        "task": "P2.2-T5",
        "status": "frozen",
        "build_id": _BUILD_ID,
        "plan": plan_artifact,
        "protocol_manifest": _artifact(project_root / "evals" / "p2_2" / "manifest.json", project_root=project_root),
        "final_report": _artifact(final_report_path, project_root=project_root),
        "final_retrieval_profile": {"profile": "p1", "hybrid_enabled": False, "reranker_enabled": False},
        "configs": {
            "formal_p1": formal_before,
            "experimental_p2_2": _artifact(project_root / "config" / "rag" / "hybrid-p2_2.toml", project_root=project_root),
        },
        "code": code_artifacts,
        "supporting_inputs_and_tests": support_artifacts,
        "datasets": {
            "p2_2_schema": schema_artifact,
            "p2_2_dev_reference": {
                "path": str(dev_decl["path"]),
                "records": int(dev_decl["records"]),
                "sha256": str(dev_decl["sha256"]),
                "loaded": True,
            },
            "p2_2_acceptance_external_sealed": {
                "records": int(plan["datasets"]["acceptance"]["records"]),
                "schema_sha256": str(plan["datasets"]["acceptance"]["schema_sha256"]),
                "sha256": None,
                "path": None,
                "loaded": False,
            },
            "p1_assets_read_only": dict(plan["datasets"]["p1_baseline"]),
        },
        "acceptance_policy": final_report["acceptance_policy"],
        "rollback": final_report["rollback"],
        "reranker_gate": {"triggered": False, "model_downloaded": False},
    }
    _write_immutable(final_manifest_path, final_manifest)
    return {
        "report": final_report,
        "manifest": final_manifest,
        "report_path": final_report_path,
        "manifest_path": final_manifest_path,
    }


__all__ = ["P22FreezeError", "freeze_p22"]
