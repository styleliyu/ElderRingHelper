"""Freeze the P2.1 dev-gate outcome without opening the acceptance set."""

from __future__ import annotations

from collections.abc import Mapping
import hashlib
import json
import os
from pathlib import Path
from typing import Any

from elden_rag.evaluation.search_sources import SEARCH_CODE_PATHS
from elden_rag.evaluation.p21_benchmark import (
    _BUILD_ID,
    _validate_manifest,
    load_p21_plan,
)
from elden_rag.retrieval import HybridConfig
from elden_rag.storage import ReadOnlyRepository


_ROOT = Path(__file__).resolve().parents[3]


class P21FreezeError(ValueError):
    """Raised when the P2.1 dev outcome cannot be frozen safely."""


def _sha256(path: Path) -> str:
    digest = hashlib.sha256()
    try:
        with path.open("rb") as handle:
            for block in iter(lambda: handle.read(1024 * 1024), b""):
                digest.update(block)
    except OSError as exc:
        raise P21FreezeError(f"cannot fingerprint P2.1 artifact {path}: {exc}") from exc
    return digest.hexdigest()


def _load_json(path: Path) -> dict[str, Any]:
    try:
        value = json.loads(path.read_text(encoding="utf-8"))
    except (OSError, UnicodeError, json.JSONDecodeError) as exc:
        raise P21FreezeError(f"invalid P2.1 JSON artifact {path}: {exc}") from exc
    if not isinstance(value, dict):
        raise P21FreezeError(f"P2.1 JSON artifact must be an object: {path}")
    return value


def _display(path: Path, *, project_root: Path) -> str:
    try:
        return path.resolve().relative_to(project_root.resolve()).as_posix()
    except ValueError:
        return path.resolve().as_posix()


def _artifact(path: Path, *, project_root: Path) -> dict[str, Any]:
    if not path.is_file():
        raise P21FreezeError(f"missing P2.1 artifact: {path}")
    return {
        "path": _display(path, project_root=project_root),
        "sha256": _sha256(path),
        "size_bytes": path.stat().st_size,
    }


def _write_immutable(path: Path, value: Mapping[str, Any]) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    payload = json.dumps(value, ensure_ascii=False, indent=2, sort_keys=True) + "\n"
    if path.exists():
        try:
            if path.read_text(encoding="utf-8") == payload:
                return
        except (OSError, UnicodeError) as exc:
            raise P21FreezeError(f"cannot inspect existing P2.1 freeze artifact: {path}") from exc
        raise P21FreezeError(f"refusing to overwrite immutable P2.1 artifact: {path}")
    temporary = path.with_suffix(path.suffix + ".tmp")
    try:
        temporary.write_text(payload, encoding="utf-8", newline="\n")
        os.replace(temporary, path)
    except OSError as exc:
        try:
            temporary.unlink(missing_ok=True)
        except OSError:
            pass
        raise P21FreezeError(f"cannot write P2.1 freeze artifact: {path}") from exc


def _project_path(project_root: Path, relative: str) -> Path:
    path = (project_root / relative).resolve()
    if not path.is_relative_to(project_root.resolve()):
        raise P21FreezeError(f"P2.1 artifact path escapes project root: {relative}")
    return path


def _validate_dev_report(
    report_path: Path,
    plan: Mapping[str, Any],
    plan_path: Path,
    project_root: Path,
) -> dict[str, Any]:
    report = _load_json(report_path)
    if report.get("task") != "P2.1-T3" or report.get("split") != "dev":
        raise P21FreezeError("P2.1 freeze requires a completed dev report")
    if report.get("status") != "completed":
        raise P21FreezeError("P2.1 dev report is not completed")
    plan_info = report.get("plan") or {}
    if (
        plan_info.get("plan_id") != plan.get("plan_id")
        or plan_info.get("sha256") != _sha256(plan_path)
    ):
        raise P21FreezeError("P2.1 dev report is not bound to the current plan")
    completion = report.get("completion") or {}
    if completion.get("p2_1_acceptance_used") is not False:
        raise P21FreezeError("P2.1 dev report does not prove acceptance isolation")
    selection = report.get("selection") or {}
    if selection.get("selected") is not None or int(selection.get("eligible_count", -1)) != 0:
        raise P21FreezeError("P2.1 freeze requires a dev report with no eligible candidate")
    evaluation = report.get("evaluation") or {}
    evaluation_path = _project_path(project_root, str(evaluation.get("path", "")))
    if evaluation.get("sha256") != _sha256(evaluation_path):
        raise P21FreezeError("P2.1 dev evaluation path/hash is inconsistent")
    return report


def _validate_build(project_root: Path, plan: Mapping[str, Any]) -> dict[str, Any]:
    baseline = plan.get("baseline")
    if not isinstance(baseline, Mapping):
        raise P21FreezeError("P2.1 plan has no baseline binding")
    manifest_path = _project_path(project_root, str(baseline["build_manifest_path"]))
    if _sha256(manifest_path) != str(baseline["build_manifest_sha256"]):
        raise P21FreezeError("P2.1 frozen build manifest changed")
    with ReadOnlyRepository.open_manifest(manifest_path) as repository:
        if repository.build_id != _BUILD_ID:
            raise P21FreezeError("P2.1 build ID differs from the frozen P1 build")
        if str(repository.manifest.get("database_sha256") or "") != str(baseline["database_sha256"]):
            raise P21FreezeError("P2.1 database hash differs from the frozen P1 build")
    return _artifact(manifest_path, project_root=project_root)


def _validate_backend_reports(
    project_root: Path,
    plan: Mapping[str, Any],
    plan_path: Path,
    report: Mapping[str, Any],
) -> dict[str, dict[str, Any]]:
    comparison = report.get("backend_comparison")
    if not isinstance(comparison, Mapping):
        raise P21FreezeError("P2.1 dev report has no backend comparison")
    result: dict[str, dict[str, Any]] = {}
    for backend in ("numpy_mmap_sidecar", "qdrant_flat_payload"):
        entry = comparison.get(backend)
        if not isinstance(entry, Mapping) or not isinstance(entry.get("manifest"), Mapping):
            raise P21FreezeError(f"P2.1 dev report has no {backend} manifest")
        info = entry["manifest"]
        manifest_path = _project_path(project_root, str(info["path"]))
        if _sha256(manifest_path) != str(info.get("sha256") or ""):
            raise P21FreezeError(f"P2.1 {backend} manifest changed after dev")
        validated = _validate_manifest(manifest_path, plan, plan_path, backend=backend)
        result[backend] = {
            "manifest": {
                key: validated[key]
                for key in (
                    "path",
                    "sha256",
                    "backend",
                    "collection_name",
                    "point_count",
                    "dimension",
                    "candidate",
                    "protocol",
                )
            },
            "runtime": dict(entry.get("runtime") or {}),
        }
    return result


def _dev_summary(report: Mapping[str, Any]) -> dict[str, Any]:
    candidates = report.get("candidates")
    if not isinstance(candidates, list) or not candidates:
        raise P21FreezeError("P2.1 dev report has no candidates")
    summary: dict[str, Any] = {}
    for backend in ("numpy_mmap_sidecar", "qdrant_flat_payload"):
        values = [item for item in candidates if item.get("backend") == backend]
        p95 = [
            float(item["timing_ms"]["p95_ms"])
            for item in values
            if item.get("timing_ms", {}).get("p95_ms") is not None
        ]
        summary[backend] = {
            "candidate_count": len(values),
            "eligible_count": sum(bool(item.get("dev_eligible")) for item in values),
            "warm_p95_ms": {"min": min(p95) if p95 else None, "max": max(p95) if p95 else None},
            "metrics": {
                "mrr": sorted({float(item["metrics"]["mrr"]) for item in values}),
                "recall_at_20": sorted({float(item["metrics"]["recall_at_20"]) for item in values}),
                "evidence_contract_compliance": sorted(
                    {float(item["metrics"]["evidence_contract_compliance"]) for item in values}
                ),
                "boundary_errors": sorted({int(item["metrics"]["boundary_errors"]) for item in values}),
            },
        }
    return summary


_CODE_PATHS: tuple[str, ...] = (
    *SEARCH_CODE_PATHS,
    "src/elden_rag/evaluation/p21_benchmark.py",
    "src/elden_rag/evaluation/p21_freeze.py",
    "src/elden_rag/retrieval/embedding.py",
    "src/elden_rag/retrieval/evidence_hydrator.py",
    "src/elden_rag/retrieval/hybrid.py",
    "src/elden_rag/retrieval/intent.py",
    "src/elden_rag/retrieval/planner.py",
    "src/elden_rag/retrieval/query.py",
    "src/elden_rag/retrieval/vector.py",
    "src/elden_rag/storage/repository.py",
    "src/elden_rag/storage/vector_store.py",
    "src/elden_rag/interfaces/cli.py",
)

_SUPPORT_PATHS: tuple[str, ...] = (
    "pyproject.toml",
    "uv.lock",
    "config/rag/hybrid.toml",
    "config/rag/hybrid-p2_1.toml",
    "config/rag/query-rules.toml",
    "schemas/rag/p2_1-golden-set.schema.json",
    "evals/p2_1/manifest.json",
    "evals/p2_1/experiment-plan.yaml",
    "tests/rag/evaluation/test_p2_1_protocol.py",
    "tests/rag/evaluation/test_p21_benchmark.py",
    "tests/rag/retrieval/test_p21_admission.py",
)


def freeze_p21(
    *,
    project_root: Path | str = _ROOT,
    output_root: Path | str = "artifacts/rag",
    dev_report_path: Path | str | None = None,
    final_report_path: Path | str | None = None,
    manifest_path: Path | str | None = None,
) -> dict[str, Any]:
    """Freeze a failed P2.1 dev gate as an explicit P1-retained outcome."""

    project_root = Path(project_root).resolve()
    output_root = Path(output_root)
    if not output_root.is_absolute():
        output_root = project_root / output_root
    output_root = output_root.resolve()
    canonical_output = (project_root / "artifacts" / "rag").resolve()
    if output_root != canonical_output:
        raise P21FreezeError(f"P2.1 freeze output root is fixed: {canonical_output}")

    plan_path = project_root / "evals" / "p2_1" / "experiment-plan.yaml"
    plan = load_p21_plan(plan_path)
    default_report = output_root / _BUILD_ID / "reports" / "p2_1-dev.json"
    report_path = Path(dev_report_path or default_report).resolve()
    report = _validate_dev_report(report_path, plan, plan_path, project_root)
    build_artifact = _validate_build(project_root, plan)
    backend_artifacts = _validate_backend_reports(project_root, plan, plan_path, report)

    formal_config_path = project_root / "config" / "rag" / "hybrid.toml"
    formal_config = HybridConfig.from_toml(formal_config_path)
    if formal_config.enabled:
        raise P21FreezeError("formal P1 configuration unexpectedly enables Hybrid")

    plan_artifact = _artifact(plan_path, project_root=project_root)
    dev_artifact = _artifact(report_path, project_root=project_root)
    summary = _dev_summary(report)
    final_report = {
        "schema_version": 1,
        "report_version": "p2_1-final-v1",
        "task": "P2.1-T5",
        "status": "completed",
        "build_id": _BUILD_ID,
        "final_decision": {
            "formal_profile": "p1",
            "hybrid_enabled": False,
            "reranker_enabled": False,
            "p2_1_implementation_complete": True,
            "p2_1_acceptance_executed": False,
            "p1_fallback_verified": bool(report.get("completion", {}).get("p1_fallback_verified")),
        },
        "acceptance_policy": {
            "acceptance_frozen": True,
            "acceptance_executed": False,
            "receipt_created": False,
            "reason": "No P2.1 dev candidate passed the registered joint gate; acceptance remains unopened.",
        },
        "dev_gate": {
            "report": dev_artifact,
            "selection": dict(report.get("selection") or {}),
            "summary": summary,
        },
        "reranker_gate": {
            "triggered": False,
            "model_downloaded": False,
            "reason": "Hybrid was not admitted, so the Reranker precondition is false.",
        },
        "known_limitations": [
            "No candidate met the registered 138.42 ms warm p95 gate on the CPU dev run.",
            "One location positive did not place its required entity in Top20.",
            "Two forbidden-result hits remain in the dev comparison.",
            "P2.1 acceptance was intentionally not read, executed, or reserved.",
        ],
        "source_evidence": {
            "plan": plan_artifact,
            "frozen_build": build_artifact,
            "dev_report": dev_artifact,
            "backends": {
                backend: details["manifest"] for backend, details in backend_artifacts.items()
            },
        },
    }

    final_report_path = Path(
        final_report_path or output_root / _BUILD_ID / "reports" / "p2_1-final.json"
    ).resolve()
    final_manifest_path = Path(
        manifest_path or output_root / _BUILD_ID / "p2_1" / "p2_1-final-manifest.json"
    ).resolve()
    build_root = (output_root / _BUILD_ID).resolve()
    if not final_report_path.is_relative_to(build_root):
        raise P21FreezeError(f"P2.1 final report must stay under {build_root}")
    if not final_manifest_path.is_relative_to(build_root):
        raise P21FreezeError(f"P2.1 final manifest must stay under {build_root}")
    _write_immutable(final_report_path, final_report)

    dataset_paths = {
        "schema": _artifact(
            project_root / "schemas" / "rag" / "p2_1-golden-set.schema.json",
            project_root=project_root,
        ),
        "dev": _artifact(project_root / "evals" / "p2_1" / "dev.jsonl", project_root=project_root),
    }
    acceptance_declared = plan["datasets"]["acceptance"]
    acceptance_input = {
        "path": str(acceptance_declared["path"]),
        "records": int(acceptance_declared["records"]),
        "sha256": str(acceptance_declared["sha256"]),
        "frozen": bool(acceptance_declared["frozen"]),
        "loaded": False,
    }
    code_artifacts = {
        relative: _artifact(project_root / relative, project_root=project_root)
        for relative in _CODE_PATHS
    }
    support_artifacts = {
        relative: _artifact(project_root / relative, project_root=project_root)
        for relative in _SUPPORT_PATHS
    }
    final_manifest = {
        "schema_version": 1,
        "manifest_version": "p2_1-final-v1",
        "task": "P2.1-T5",
        "status": "frozen",
        "build_id": _BUILD_ID,
        "plan": plan_artifact,
        "final_report": _artifact(final_report_path, project_root=project_root),
        "final_retrieval_profile": {
            "profile": "p1",
            "hybrid_enabled": False,
            "reranker_enabled": False,
        },
        "configs": {
            "formal_hybrid": _artifact(formal_config_path, project_root=project_root),
            "experimental_hybrid": _artifact(
                project_root / "config" / "rag" / "hybrid-p2_1.toml",
                project_root=project_root,
            ),
        },
        "code": code_artifacts,
        "supporting_inputs_and_tests": support_artifacts,
        "datasets": {
            **dataset_paths,
            "acceptance_declared_but_not_loaded": acceptance_input,
            "p1_acceptance_declared": dict(plan["datasets"]["p1_acceptance"]),
            "p2_acceptance_declared_read_only": dict(plan["datasets"]["p2_acceptance"]),
        },
        "indexes": {
            backend: details["manifest"] for backend, details in backend_artifacts.items()
        },
        "frozen_build": build_artifact,
        "model_candidates": list(plan.get("model_candidates") or ()),
        "acceptance_policy": final_report["acceptance_policy"],
        "reranker_gate": final_report["reranker_gate"],
    }
    _write_immutable(final_manifest_path, final_manifest)
    return {
        "report": final_report,
        "manifest": final_manifest,
        "report_path": final_report_path,
        "manifest_path": final_manifest_path,
    }


__all__ = ["P21FreezeError", "freeze_p21"]
