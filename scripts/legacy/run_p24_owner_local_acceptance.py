"""Run an owner-authorized, explicitly non-independent P2.4 control gate.

This is not the independently custodied sealed F5 from the frozen P2.4 plan.
It exists only to provide a one-shot local generalisation check when the project
owner elects to reuse the previously frozen P2.1 acceptance split.
"""

from __future__ import annotations

import argparse
import hashlib
import json
import os
import time
from pathlib import Path
from typing import Any, Mapping, Sequence

from elden_rag.application.search_service import SearchService
from elden_rag.evaluation.p22_benchmark import _evaluate_rows, _run_service
from elden_rag.evaluation.p24_warm_path import _default_service_factory
from elden_rag.storage.repository import ReadOnlyRepository


ROOT = Path(__file__).resolve().parents[1]
BUILD_ID = "p1-4529453fc01e697b"


def _sha256(path: Path) -> str:
    digest = hashlib.sha256()
    with path.open("rb") as stream:
        for block in iter(lambda: stream.read(1024 * 1024), b""):
            digest.update(block)
    return digest.hexdigest()


def _write_json_exclusive(path: Path, value: Mapping[str, Any]) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    flags = os.O_WRONLY | os.O_CREAT | os.O_EXCL
    descriptor = os.open(path, flags, 0o600)
    with os.fdopen(descriptor, "w", encoding="utf-8", newline="\n") as stream:
        json.dump(value, stream, ensure_ascii=False, indent=2, sort_keys=True)
        stream.write("\n")


def _load_records(path: Path, expected_sha256: str) -> tuple[dict[str, Any], ...]:
    if not path.is_absolute() or path.resolve().is_relative_to(ROOT):
        raise RuntimeError("acceptance input must be an absolute path outside the workspace")
    if _sha256(path) != expected_sha256:
        raise RuntimeError("acceptance SHA-256 differs from the reserved receipt")
    records = tuple(
        json.loads(line)
        for line in path.read_text(encoding="utf-8-sig").splitlines()
        if line.strip()
    )
    if len(records) != 16 or len({row.get("query_id") for row in records}) != 16:
        raise RuntimeError("owner-local acceptance must contain 16 unique records")
    if any(row.get("split") != "acceptance" for row in records):
        raise RuntimeError("owner-local acceptance contains a non-acceptance record")
    return records


def _metrics(result: Mapping[str, Any]) -> Mapping[str, Any]:
    value = result.get("metrics")
    if not isinstance(value, Mapping):
        raise RuntimeError("evaluation result is missing metrics")
    return value


def _gate_checks(
    baseline: Mapping[str, Any], hybrid: Mapping[str, Any]
) -> tuple[dict[str, bool], dict[str, float]]:
    base = _metrics(baseline)
    candidate = _metrics(hybrid)
    gains = {
        "macro_mrr": float(candidate.get("mrr") or 0.0) - float(base.get("mrr") or 0.0),
        "recall_at_20": float(candidate.get("recall_at_20") or 0.0)
        - float(base.get("recall_at_20") or 0.0),
    }
    checks = {
        "quality_gain_path": gains["macro_mrr"] >= 0.03
        or gains["recall_at_20"] >= 0.03,
        "evidence_contracts": int(candidate.get("evidence_contract_failures", 0)) == 0,
        "status_accuracy": float(candidate.get("status_accuracy") or 0.0) == 1.0,
        "forbidden_hits": int(candidate.get("forbidden_hits", 0)) == 0,
        "boundary_errors": int(candidate.get("boundary_errors", 0)) == 0,
    }
    return checks, gains


def _p1_non_regression(
    baseline: Mapping[str, Any], hybrid: Mapping[str, Any]
) -> dict[str, bool]:
    base = _metrics(baseline)
    candidate = _metrics(hybrid)
    return {
        "p1_mrr_no_drop": float(candidate.get("mrr") or 0.0)
        >= float(base.get("mrr") or 0.0),
        "p1_recall_at_20_no_drop": float(candidate.get("recall_at_20") or 0.0)
        >= float(base.get("recall_at_20") or 0.0),
        "p1_citation_coverage_no_drop": float(candidate.get("citation_coverage") or 0.0)
        >= float(base.get("citation_coverage") or 0.0),
        "p1_boundary_errors": int(candidate.get("boundary_errors", 0)) == 0,
    }


def _evaluate(
    records: Sequence[Mapping[str, Any]],
    *,
    service: SearchService,
    repository: ReadOnlyRepository,
) -> dict[str, Any]:
    rows = _run_service(records, service=service)
    return _evaluate_rows(records, rows, repository=repository, output_k=20)


def main() -> int:
    parser = argparse.ArgumentParser()
    parser.add_argument("--acceptance", type=Path, required=True)
    parser.add_argument("--acceptance-sha256", required=True)
    parser.add_argument("--schema", type=Path, required=True)
    parser.add_argument("--schema-sha256", required=True)
    parser.add_argument("--runtime-manifest", type=Path, required=True)
    parser.add_argument("--model-cache-dir", type=Path, required=True)
    parser.add_argument("--vector-manifest", type=Path, required=True)
    parser.add_argument("--config", type=Path, required=True)
    parser.add_argument("--receipt", type=Path, required=True)
    parser.add_argument("--report", type=Path, required=True)
    args = parser.parse_args()

    acceptance = args.acceptance.resolve()
    schema = args.schema.resolve()
    receipt = args.receipt.resolve()
    report = args.report.resolve()
    if receipt.exists() or report.exists():
        raise RuntimeError("owner-local acceptance has already been reserved or written")
    expected_acceptance_sha = args.acceptance_sha256.casefold()
    expected_schema_sha = args.schema_sha256.casefold()
    if len(expected_acceptance_sha) != 64 or len(expected_schema_sha) != 64:
        raise RuntimeError("invalid sealed hash metadata")
    if _sha256(schema) != expected_schema_sha:
        raise RuntimeError("schema SHA-256 differs from supplied metadata")

    receipt_value = {
        "schema_version": 1,
        "task": "P2.4-owner-local-acceptance-attempt",
        "classification": "non_independent_owner_authorized_control",
        "independent_sealed_f5": False,
        "single_gate_run": True,
        "reserved_at_utc": time.strftime("%Y-%m-%dT%H:%M:%SZ", time.gmtime()),
        "acceptance_sha256": expected_acceptance_sha,
        "acceptance_schema_sha256": expected_schema_sha,
        "acceptance_records": 16,
        "candidate_config_sha256": _sha256(args.config.resolve()),
        "vector_manifest_sha256": _sha256(args.vector_manifest.resolve()),
        "runtime_manifest_sha256": _sha256(args.runtime_manifest.resolve()),
        "formal_profile_activation_authorized": False,
    }
    _write_json_exclusive(receipt, receipt_value)

    records = _load_records(acceptance, expected_acceptance_sha)
    p1_records = tuple(
        json.loads(line)
        for line in (ROOT / "evals/p1/acceptance.jsonl").read_text(encoding="utf-8").splitlines()
        if line.strip()
    )
    build_manifest = ROOT / "artifacts/rag" / BUILD_ID / "build-manifest.json"

    baseline_repository = ReadOnlyRepository.open_manifest(build_manifest)
    try:
        baseline_service = SearchService(baseline_repository)
        acceptance_p1 = _evaluate(records, service=baseline_service, repository=baseline_repository)
        p1_baseline = _evaluate(p1_records, service=baseline_service, repository=baseline_repository)
    finally:
        baseline_repository.close()

    factory = _default_service_factory(
        config_path=args.config.resolve(),
        vector_manifest_path=args.vector_manifest.resolve(),
        runtime_manifest_path=args.runtime_manifest.resolve(),
        model_cache_dir=args.model_cache_dir.resolve(),
    )
    hybrid_service = factory(reuse_hydrated_evidence=True, detailed_timing=True)
    try:
        hybrid_repository = hybrid_service.repository
        acceptance_hybrid = _evaluate(
            records, service=hybrid_service, repository=hybrid_repository
        )
        p1_hybrid = _evaluate(
            p1_records, service=hybrid_service, repository=hybrid_repository
        )
    finally:
        hybrid_service.close()

    acceptance_checks, gains = _gate_checks(acceptance_p1, acceptance_hybrid)
    regression_checks = _p1_non_regression(p1_baseline, p1_hybrid)
    all_checks = {**acceptance_checks, **regression_checks}
    passed = all(all_checks.values())
    report_value = {
        "schema_version": 1,
        "report_version": "p2_4-owner-local-acceptance-v1",
        "classification": "non_independent_owner_authorized_control",
        "independent_sealed_f5": False,
        "status": "passed" if passed else "failed",
        "formal_profile": "p1",
        "formal_profile_changed": False,
        "receipt_sha256": _sha256(receipt),
        "bindings": receipt_value,
        "gate": {"passed": passed, "checks": all_checks, "quality_gain": gains},
        "owner_local_acceptance": acceptance_hybrid,
        "owner_local_p1_baseline": acceptance_p1,
        "p1_non_regression_hybrid": p1_hybrid,
        "p1_non_regression_baseline": p1_baseline,
        "decision": {
            "independent_f5_passed": False,
            "formal_hybrid_activation_authorized": False,
            "reason": "local control evidence only; independent custodian requirement remains unmet",
        },
    }
    _write_json_exclusive(report, report_value)
    print(json.dumps({"status": report_value["status"], "gate": report_value["gate"]}, ensure_ascii=False))
    return 0 if passed else 2


if __name__ == "__main__":
    raise SystemExit(main())
