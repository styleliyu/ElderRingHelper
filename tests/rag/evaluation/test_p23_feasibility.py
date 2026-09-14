from __future__ import annotations

from pathlib import Path

from elden_rag.evaluation.p23_feasibility import (
    _dev_gate,
    _smoke_gate,
    load_p23_plan,
)
from elden_rag.retrieval import HybridConfig


ROOT = Path(__file__).resolve().parents[3]


def test_p23_plan_binds_frozen_inputs_and_fixed_candidate() -> None:
    plan = load_p23_plan(ROOT / "evals" / "p2_3" / "experiment-plan.yaml")
    config = HybridConfig.from_toml(ROOT / "config" / "rag" / "hybrid-p2_3.toml")

    assert plan["frozen_inputs"]["formal_profile"] == "p1"
    assert plan["frozen_inputs"]["p2_2_assets_read_only"] is True
    assert plan["stages"][0]["query_ids"] == [
        "p2_1-dev-theme-01",
        "p2_1-dev-relation-03",
        "p2_1-dev-boundary-01",
        "p2_1-dev-boundary-04",
    ]
    assert config.enabled is False
    assert config.rrf_k == 60
    assert config.fetch_k == 20


def test_p23_smoke_gate_fails_closed_on_one_contract_failure() -> None:
    plan = load_p23_plan(ROOT / "evals" / "p2_3" / "experiment-plan.yaml")
    result = {
        "metrics": {
            "recall_at_20": 1.0,
            "evidence_contract_compliance": 0.75,
            "forbidden_hits": 0,
            "boundary_errors": 0,
            "status_accuracy": 1.0,
        }
    }

    passed, checks = _smoke_gate(result, plan)

    assert passed is False
    assert checks["evidence_contract_pass_rate"] is False


def test_p23_full_dev_gate_requires_every_cold_sample() -> None:
    plan = load_p23_plan(ROOT / "evals" / "p2_3" / "experiment-plan.yaml")
    baseline = {"metrics": {"mrr": 0.7, "recall_at_20": 0.8}}
    candidate = {
        "metrics": {
            "mrr": 0.9,
            "recall_at_20": 0.95,
            "evidence_contract_compliance": 1.0,
            "forbidden_hits": 0,
            "boundary_errors": 0,
            "status_accuracy": 1.0,
        },
        "timing_ms": {"p95_ms": 100.0},
    }
    sample = {
        "process_start_to_first_result_ms": 1500.0,
        "peak_rss_bytes": 512 * 1024 * 1024,
        "working_disk_bytes": 128 * 1024 * 1024,
        "stage_timings_ms": {
            "repository": 1.0,
            "model": 1.0,
            "vector_backend": 1.0,
            "search_service": 1.0,
            "first_request": 1.0,
        },
    }

    passed, details = _dev_gate(candidate, baseline, [sample] * 4, plan)

    assert passed is False
    assert details["checks"]["cold_sample_count"] is False
