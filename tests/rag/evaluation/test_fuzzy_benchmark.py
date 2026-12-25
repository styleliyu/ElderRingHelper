from __future__ import annotations

import json
from pathlib import Path

import pytest

from elden_rag.interfaces import cli
from elden_rag.evaluation.fuzzy_benchmark import (
    FuzzyBenchmarkError,
    evaluate_fuzzy_gates,
    load_fuzzy_dev,
)


def _metrics() -> dict[str, float | int]:
    return {
        "exact_hit_rate_at_1": 1.0,
        "typo_hit_rate_at_1": 0.9,
        "false_positive_rate": 0.0,
        "candidate_truncation_rate": 0.0,
        "duplicate_result_count": 0,
        "exact_regression_recall_at_20": 1.0,
        "warm_p95_ms": 10.0,
        "cold_first_fuzzy_ms": 500.0,
    }


def _thresholds() -> dict[str, float]:
    return {
        "exact_hit_rate_at_1_min": 1.0,
        "typo_hit_rate_at_1_min": 0.85,
        "false_positive_rate_max": 0.0,
        "candidate_truncation_rate_max": 0.0,
        "duplicate_result_count_max": 0.0,
        "exact_regression_recall_at_20_min": 1.0,
        "warm_p95_ms_max": 50.0,
        "cold_first_fuzzy_ms_max": 1500.0,
    }


def test_fuzzy_gate_passes_only_when_every_check_passes() -> None:
    passing = evaluate_fuzzy_gates(_metrics(), _thresholds())
    failing_metrics = _metrics()
    failing_metrics["typo_hit_rate_at_1"] = 0.8
    failing = evaluate_fuzzy_gates(failing_metrics, _thresholds())

    assert passing["passed"] is True
    assert all(passing["checks"].values())
    assert failing["passed"] is False
    assert failing["checks"]["typo_hit_rate_at_1"] is False


def test_fuzzy_dev_loader_rejects_non_dev_records(tmp_path: Path) -> None:
    record = {
        "schema_version": 1,
        "split": "acceptance",
        "query_id": "p8-p3-exact-01",
        "case": "exact",
        "query": "黑刀",
        "expected_entity_id": "er:weapon:1010000",
    }
    path = tmp_path / "acceptance.jsonl"
    path.write_text(json.dumps(record, ensure_ascii=False) + "\n", encoding="utf-8")

    with pytest.raises(FuzzyBenchmarkError, match="dev split only"):
        load_fuzzy_dev(path)


@pytest.mark.parametrize(("passed", "expected_code"), [(True, 0), (False, 1)])
def test_fuzzy_benchmark_cli_returns_gate_status(
    monkeypatch: pytest.MonkeyPatch,
    passed: bool,
    expected_code: int,
) -> None:
    report = {
        "metrics": {
            "exact_hit_rate_at_1": 1.0,
            "typo_hit_rate_at_1": 1.0,
            "false_positive_rate": 0.0,
            "warm_p95_ms": 1.0,
        },
        "gates": {"passed": passed},
    }
    monkeypatch.setattr("elden_rag.evaluation.fuzzy_benchmark.run_fuzzy_benchmark", lambda **_: report)

    assert cli.main(["benchmark-fuzzy"]) == expected_code
