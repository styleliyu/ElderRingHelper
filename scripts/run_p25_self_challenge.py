"""Run the public, self-authored P2.5 challenge suite without consuming acceptance."""

from __future__ import annotations

import argparse
import hashlib
import json
from pathlib import Path
from typing import Any, Mapping

from elden_rag.evaluation.p25_repair import (
    _code_binding,
    _fixed_config,
    _protected_rank_gate,
    _run_service,
    _runtime_services,
    _sha256,
    _validate_p25_record_shape,
    _validate_schema_records,
    load_p25_plan,
    load_p25_suite,
)


ROOT = Path(__file__).resolve().parents[1]
BUILD_ID = "p1-4529453fc01e697b"


def _load_challenge(path: Path) -> tuple[dict[str, Any], ...]:
    records: list[dict[str, Any]] = []
    for line_number, line in enumerate(path.read_text(encoding="utf-8").splitlines(), 1):
        if not line.strip():
            continue
        value = json.loads(line)
        if not isinstance(value, dict):
            raise ValueError(f"challenge row {line_number} is not an object")
        _validate_p25_record_shape(value, split="dev", sample_classes=("new_dev",))
        records.append(value)
    if len(records) != 16:
        raise ValueError(f"self-authored challenge must contain 16 rows, got {len(records)}")
    if len({str(row["query_id"]) for row in records}) != len(records):
        raise ValueError("self-authored challenge query IDs are not unique")
    if len({str(row["equivalence_group"]) for row in records}) != len(records):
        raise ValueError("self-authored challenge equivalence groups are not unique")
    schema = ROOT / "schemas" / "rag" / "p2_5-golden-set.schema.json"
    _validate_schema_records(records, schema)
    public_dev = load_p25_suite()
    dev_queries = {" ".join(str(row["query"]).casefold().split()) for row in public_dev}
    dev_groups = {str(row["equivalence_group"]) for row in public_dev}
    challenge_queries = {" ".join(str(row["query"]).casefold().split()) for row in records}
    challenge_groups = {str(row["equivalence_group"]) for row in records}
    if dev_queries & challenge_queries or dev_groups & challenge_groups:
        raise ValueError("self-authored challenge overlaps the registered public dev suite")
    return tuple(records)


def _gate(result: Mapping[str, Any], protected: Mapping[str, Any]) -> dict[str, Any]:
    metrics = result.get("metrics") or {}
    boundaries = metrics.get("boundaries") or {}
    checks = {
        "recall_at_20": float(metrics.get("recall_at_20") or 0.0) == 1.0,
        "evidence_contracts": int(metrics.get("evidence_contract_failures") or 0) == 0,
        "status_accuracy": float(metrics.get("status_accuracy") or 0.0) == 1.0,
        "forbidden_hits": int(metrics.get("forbidden_hits") or 0) == 0,
        "boundary_errors": int(metrics.get("boundary_errors") or 0) == 0,
        "missing_required_relationships": int(boundaries.get("missing_required_relationships") or 0) == 0,
        "invalid_relationship_evidence": int(boundaries.get("invalid_relationship_evidence") or 0) == 0,
        "protected_rank_no_drop": bool(protected.get("passed")),
    }
    return {"passed": all(checks.values()), "checks": checks}


def main() -> int:
    parser = argparse.ArgumentParser()
    parser.add_argument(
        "--suite",
        type=Path,
        default=ROOT / "evals" / "p2_5" / "self-authored-challenge.jsonl",
    )
    parser.add_argument("--runtime-manifest", type=Path, required=True)
    parser.add_argument(
        "--report",
        type=Path,
        default=ROOT / "artifacts" / "rag" / BUILD_ID / "reports" / "p2_5-self-challenge.json",
    )
    args = parser.parse_args()
    suite = args.suite.resolve()
    report_path = args.report.resolve()
    if report_path.exists():
        raise FileExistsError(f"refusing to overwrite challenge report: {report_path}")

    plan_path = ROOT / "evals" / "p2_5" / "experiment-plan.yaml"
    config_path = ROOT / "config" / "rag" / "hybrid-p2_5.toml"
    vector_path = (
        ROOT
        / "artifacts"
        / "rag"
        / BUILD_ID
        / "p2_2"
        / "numpy_mmap_sidecar"
        / "vector-manifest.json"
    )
    output_root = ROOT / "artifacts" / "rag"
    plan = load_p25_plan(plan_path)
    config = _fixed_config(config_path, plan)
    records = _load_challenge(suite)
    repository = baseline = candidate = None
    try:
        repository, baseline, candidate, vector_metadata = _runtime_services(
            config=config,
            config_path=config_path,
            vector_path=vector_path,
            model_cache_dir=None,
            runtime_manifest_path=args.runtime_manifest.resolve(),
            output_root=output_root,
            plan=plan,
        )
        baseline_result = _run_service(records, service=baseline, repository=repository)
        candidate_result = _run_service(
            records,
            service=candidate,
            repository=repository,
            use_record_evidence_contract=True,
        )
        protected = _protected_rank_gate(records, baseline_result, candidate_result)
        gate = _gate(candidate_result, protected)
        report = {
            "schema_version": 1,
            "report_version": "p2_5-self-authored-challenge-v1",
            "task": "P2.5 supplemental self-authored challenge",
            "status": "passed" if gate["passed"] else "failed",
            "split": "supplemental_public_challenge",
            "formal_profile": "p1",
            "acceptance_executed": False,
            "acceptance_authorized": False,
            "independent_sealed": False,
            "bindings": {
                "suite_sha256": _sha256(suite),
                "evaluator_sha256": _sha256(Path(__file__).resolve()),
                "plan_sha256": _sha256(plan_path),
                "config_sha256": _sha256(config_path),
                "runtime_manifest_sha256": _sha256(args.runtime_manifest.resolve()),
                "vector_manifest_sha256": vector_metadata["sha256"],
                "code": _code_binding(),
            },
            "evaluation": {
                "queries": len(records),
                "acceptance_used": False,
                "p2_4_control_loaded": False,
                "p2_4_control_rerun": False,
                "candidate": {
                    "metrics": candidate_result["metrics"],
                    "timing_ms": candidate_result["timing_ms"],
                    "per_query": candidate_result["per_query"],
                    "contracts": candidate_result["contracts"],
                },
                "baseline_p1": {
                    "metrics": baseline_result["metrics"],
                    "timing_ms": baseline_result["timing_ms"],
                    "per_query": baseline_result["per_query"],
                },
                "protected_targets": protected,
            },
            "gate": gate,
            "conclusion": "supplemental_only_not_independent_sealed_acceptance",
            "formal_profile_after_run": "p1",
        }
    finally:
        if candidate is not None:
            candidate.close()
        if repository is not None:
            repository.close()

    report_path.parent.mkdir(parents=True, exist_ok=True)
    payload = json.dumps(report, ensure_ascii=False, sort_keys=True, indent=2) + "\n"
    report_path.write_text(payload, encoding="utf-8", newline="\n")
    digest = hashlib.sha256(payload.encode("utf-8")).hexdigest()
    print(
        f"P2.5 self-authored challenge: status={report['status']}, "
        f"queries={len(records)}, report={report_path}, sha256={digest}"
    )
    return 0 if gate["passed"] else 1


if __name__ == "__main__":
    raise SystemExit(main())
