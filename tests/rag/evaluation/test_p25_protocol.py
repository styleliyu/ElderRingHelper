from __future__ import annotations

import hashlib
import json
from pathlib import Path

from elden_rag.evaluation.p25_repair import (
    _cold_gate,
    _timing_gate,
    _warm_gate,
    load_p25_manifest,
    load_p25_plan,
    load_p25_suite,
    run_p25_dev,
    run_p25_performance,
)


ROOT = Path(__file__).resolve().parents[3]


def _sha256(path: Path) -> str:
    return hashlib.sha256(path.read_bytes()).hexdigest()


def _query_stage_timings() -> dict[str, float]:
    return {
        "planning": 0.0,
        "p1_retrieval": 0.0,
        "vector": 0.0,
        "fusion": 0.0,
        "evidence_hydration": 0.0,
        "folding_and_pagination": 0.0,
        "response_projection": 0.0,
        "total": 1.0,
        "unattributed_ms": 0.0,
    }


def _p25_selected_dev_report(path: Path) -> None:
    plan = ROOT / "evals" / "p2_5" / "experiment-plan.yaml"
    config = ROOT / "config" / "rag" / "hybrid-p2_5.toml"
    dev = ROOT / "evals" / "p2_5" / "dev.jsonl"
    path.write_text(
        json.dumps(
            {
                "schema_version": 1,
                "report_version": "p2_5-dev-v1",
                "status": "selected",
                "formal_profile": "p1",
                "acceptance_executed": False,
                "acceptance_authorized": False,
                "bindings": {
                    "plan_sha256": _sha256(plan),
                    "config_sha256": _sha256(config),
                    "dev_sha256": _sha256(dev),
                },
                "selection": {
                    "candidate_count": 1,
                    "eligible_count": 1,
                    "selected": True,
                },
            }
        ),
        encoding="utf-8",
    )


def test_p25_plan_manifest_and_public_dev_are_frozen_without_acceptance() -> None:
    plan = load_p25_plan()
    manifest = load_p25_manifest(plan=plan)
    records = load_p25_suite(plan=plan)

    assert plan["plan_id"] == "p2_5-hybrid-repair-v1"
    assert manifest["formal_profile"] == "p1"
    assert len(records) == 16
    assert {record["sample_class"] for record in records} == {
        "exposed_regression",
        "new_dev",
    }
    assert plan["datasets"]["acceptance"]["path"] is None
    assert plan["external_runtime"] == {
        "storage": "external_local_runtime",
        "runtime_manifest_path": None,
        "runtime_manifest_sha256": "de6d6b08afdbef2ffa592a59e48efd385d3fd16450539f00532df568bd427a59",
        "runtime_version": "p2_3-onnx-fp32-v1",
        "model_sha256": "50a8f62a9b5d18e1ec17ae63e88d622b1e2028332e842fc17c80b458ac6f28e0",
        "tokenizer_sha256": "48cea5d44424912a6fd1ea647bf4fe50b55ab8b1e5879c3275f80e339e8fae26",
        "metadata_only_in_workspace": True,
    }
    assert manifest["external_runtime"] == {
        "storage": "external_local_runtime",
        "runtime_manifest_path": None,
        "runtime_manifest_sha256": "de6d6b08afdbef2ffa592a59e48efd385d3fd16450539f00532df568bd427a59",
        "runtime_version": "p2_3-onnx-fp32-v1",
        "model_sha256": "50a8f62a9b5d18e1ec17ae63e88d622b1e2028332e842fc17c80b458ac6f28e0",
        "tokenizer_sha256": "48cea5d44424912a6fd1ea647bf4fe50b55ab8b1e5879c3275f80e339e8fae26",
        "metadata_only_in_workspace": True,
    }
    assert plan["frozen_inputs"]["p2_4_control"]["rerun_forbidden"] is True
    assert manifest["p2_4_control"] == {
        "records": 16,
        "loaded": False,
        "rerun": False,
        "reusable": False,
        "purpose": "exposed_failures_reclassified_as_p2_5_dev_only",
    }


def test_p25_timing_gate_requires_all_stage_fields_and_integrity() -> None:
    stages = _query_stage_timings()
    row = {"query_id": "q-1", "stage_timings_ms": stages}

    passed, details = _timing_gate({"per_query": [row]}, required_query_ids=("q-1",))

    assert passed is True
    assert details["checks"]["timing_integrity"] is True

    broken = dict(stages)
    broken["unattributed_ms"] = 0.2
    passed, details = _timing_gate(
        {"per_query": [{"query_id": "q-1", "stage_timings_ms": broken}]},
        required_query_ids=("q-1",),
    )
    assert passed is False
    assert details["invalid_query_ids"] == ["q-1"]


def test_p25_performance_gates_require_exact_independent_sample_counts() -> None:
    plan = load_p25_plan()
    stages = _query_stage_timings()
    warm_per_query = [
        {
            "query_id": f"p2_5-dev-{index:02d}",
            "stage_timings_ms": dict(stages),
        }
        for index in range(16)
    ]
    warm_sample = {
        "status": "completed",
        "query_count": 16,
        "p95_ms": 100.0,
        "stage_coverage": True,
        "stage_timings_ms": dict(stages),
        "per_query": warm_per_query,
    }
    cold_sample = {
        "status": "completed",
        "process_start_to_first_result_ms": 500.0,
        "stage_timings_ms": {
            "repository": 1.0,
            "model": 1.0,
            "vector_backend": 1.0,
            "search_service": 1.0,
            "first_request": 1.0,
        },
        "peak_rss_bytes": 1024**3,
        "working_disk_bytes": 1024**3,
    }

    warm_passed, _ = _warm_gate([warm_sample] * 3, plan)
    cold_passed, _ = _cold_gate([cold_sample] * 5, plan)
    assert warm_passed is True
    assert cold_passed is True
    assert _warm_gate([warm_sample] * 2, plan)[0] is False
    assert _cold_gate([cold_sample] * 4, plan)[0] is False


def test_p25_dev_can_be_protocol_checked_with_an_injected_fixed_runner(tmp_path: Path) -> None:
    def runner(record: dict[str, object], config: object, backend: str) -> dict[str, object]:
        required = [str(value) for value in record.get("required_entity_ids", [])]
        return {
            "ranked_entity_ids": required,
            "actual_status": record["expected_status"],
            "evidence_ids": {
                entity_id: [f"evidence:{entity_id}"] for entity_id in required
            },
            "contract_passed": True,
            "latency_ms": 1.0,
            "backend": backend,
        }

    report_path = tmp_path / "p2_5-dev.json"
    report = run_p25_dev(query_runner=runner, report_path=report_path)

    assert report["status"] == "selected"
    assert report["acceptance_authorized"] is False
    assert report["selection"]["selected"] is True
    assert report["gate"]["dev"]["checks"]["regression_recall_at_20"] is True
    assert report["gate"]["p1_non_regression"]["checks"]["protected_target_top20"] is True
    assert report["p2_4_control"] == {
        "loaded": False,
        "rerun": False,
        "reusable": False,
    }


def test_p25_performance_without_samples_fails_closed(tmp_path: Path) -> None:
    dev_report = tmp_path / "selected-dev.json"
    _p25_selected_dev_report(dev_report)
    report = run_p25_performance(
        dev_report_path=dev_report,
        report_path=tmp_path / "p2_5-performance.json",
        warm_samples=[],
        cold_samples=[],
    )

    assert report["status"] == "no_candidate"
    assert report["joint_gate_passed"] is False
    assert report["acceptance_authorized"] is False
    assert report["next_stage"] == "stop_keep_p1"
