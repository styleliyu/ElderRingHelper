from __future__ import annotations

import hashlib
import json
import os
from pathlib import Path
import subprocess

import jsonschema
import pytest

from elden_rag.evaluation import p22_benchmark
from elden_rag.evaluation.p22_benchmark import (
    P22BenchmarkError,
    _parameter_sensitivity,
    _read_external_acceptance_once,
    _reserve_acceptance,
    load_p22_manifest,
    load_p22_plan,
    load_p22_suite,
    run_p22_dev,
)


ROOT = Path(__file__).resolve().parents[3]


def _sha256(path: Path) -> str:
    return hashlib.sha256(path.read_bytes()).hexdigest()


def test_p22_manifest_plan_and_public_dev_reference_are_bound() -> None:
    plan = load_p22_plan()
    manifest = load_p22_manifest(plan=plan)
    records = load_p22_suite(ROOT / "evals" / "p2_1" / "dev.jsonl", split="dev", plan=plan)

    assert manifest["plan_sha256"] == _sha256(ROOT / "evals" / "p2_2" / "experiment-plan.yaml")
    assert len(records) == 32
    assert plan["datasets"]["acceptance"]["path"] is None
    assert plan["datasets"]["acceptance"]["sha256"] is None


def test_p22_golden_schema_accepts_synthetic_fixture_without_real_input() -> None:
    schema_path = ROOT / "schemas" / "rag" / "p2_2-golden-set.schema.json"
    schema = json.loads(schema_path.read_text(encoding="utf-8"))
    jsonschema.Draft202012Validator.check_schema(schema)
    validator = jsonschema.Draft202012Validator(schema)
    records = tuple(
        json.loads(line)
        for line in (ROOT / "tests" / "fixtures" / "p2_2_synthetic_acceptance.jsonl").read_text(encoding="utf-8").splitlines()
        if line.strip()
    )

    assert all(not list(validator.iter_errors(record)) for record in records)
    assert all(record["query_id"].startswith("p2_2-acceptance-") for record in records)


def test_p22_reservation_is_exclusive_and_does_not_overwrite(tmp_path: Path) -> None:
    report = tmp_path / "p2_2-report.json"
    receipt = tmp_path / "p2_2-receipt.json"
    _reserve_acceptance(report, receipt, {"acceptance_sha256": "a" * 64})

    with pytest.raises(P22BenchmarkError, match="receipt|report"):
        _reserve_acceptance(report, receipt, {"acceptance_sha256": "b" * 64})


def _runner(record, config, backend):
    required = list(record.get("required_entity_ids") or ())
    ranked = required if config.enabled else (["er:test:noise", *required] if required else [])
    if not required and record.get("expected_status") == "empty":
        ranked = []
    return {
        "ranked_entity_ids": ranked,
        "actual_status": record.get("expected_status", "results"),
        "evidence_ids": {entity_id: [f"evidence:{entity_id}"] for entity_id in ranked},
        "contract_passed": True,
        "latency_ms": 1.0,
        "backend": backend,
    }


def _cold_probe(config, backend):
    sample = {
        "process_start_to_first_result_ms": 100.0,
        "startup_to_ready_ms": 50.0,
        "first_query_after_ready_ms": 10.0,
        "stage_timings_ms": {name: 1.0 for name in ("repository", "model", "vector_backend", "search_service", "first_request")},
        "peak_rss_bytes": 1024 * 1024,
        "working_disk_bytes": 1024 * 1024,
    }
    return {"status": "completed", "samples": [sample for _ in range(5)]}


def test_p22_dev_runner_uses_only_public_dev_and_locks_one_candidate(tmp_path: Path) -> None:
    report = run_p22_dev(
        output_root=tmp_path,
        query_runner=_runner,
        cold_probe=_cold_probe,
        report_path=tmp_path / "p2_2-dev.json",
    )

    assert report["task"] == "P2.2-T3"
    assert report["evaluation"]["acceptance_used"] is False
    assert report["selection"]["eligible_count"] == 1
    assert report["selection"]["selected"] is not None
    assert report["selection"]["selected"]["backend"] == "numpy_mmap_sidecar"
    assert report["completion"]["p2_2_acceptance_used"] is False
    assert report["performance"]["process_start_to_first_result_ms"] is not None


def test_p22_cold_timeout_is_recorded_instead_of_aborting(monkeypatch, tmp_path: Path) -> None:
    def timeout(*args, **kwargs):
        raise subprocess.TimeoutExpired(cmd="p22-cold-worker", timeout=120)

    monkeypatch.setattr(p22_benchmark.subprocess, "run", timeout)
    result = p22_benchmark._cold_processes(
        tmp_path / "config.toml",
        tmp_path / "vector-manifest.json",
        tmp_path / "models",
        {"cold_protocol": {"independent_processes": 1}},
    )

    assert result["status"] == "completed"
    assert result["samples"][0]["status"] == "failed"
    assert result["samples"][0]["error_code"] == "TimeoutExpired"


@pytest.mark.skipif(os.name != "nt", reason="Windows peak RSS probe")
def test_p22_windows_peak_rss_probe_returns_a_positive_value() -> None:
    assert (p22_benchmark._process_peak_rss_bytes() or 0) > 0


def test_p22_parameter_sensitivity_controls_other_dimensions() -> None:
    runs = [
        {"parameters": {"rrf_k": 30, "fetch_k": 20}, "signature": "a"},
        {"parameters": {"rrf_k": 30, "fetch_k": 50}, "signature": "a"},
        {"parameters": {"rrf_k": 60, "fetch_k": 20}, "signature": "b"},
        {"parameters": {"rrf_k": 60, "fetch_k": 50}, "signature": "b"},
    ]
    result = _parameter_sensitivity(runs, [value["parameters"] for value in runs])

    assert result["retained_dimensions"] == ["rrf_k"]
    assert result["removed_noop_dimensions"] == [
        {"dimension": "fetch_k", "reason": "no ranking/status signature change"}
    ]


def test_p22_external_suite_enforces_frozen_distributions(tmp_path: Path) -> None:
    plan = load_p22_plan()
    dev = load_p22_suite(ROOT / "evals" / "p2_1" / "dev.jsonl", split="dev", plan=plan)

    def remaining(field: str, distribution: dict[str, int]) -> list[str]:
        observed: dict[str, int] = {}
        for row in dev:
            key = str(row[field])
            observed[key] = observed.get(key, 0) + 1
        return [
            name
            for name, total in distribution.items()
            for _ in range(total - observed.get(name, 0))
        ]

    strata = remaining("primary_stratum", plan["scope"]["stratum_distribution"])
    challenges = remaining("challenge_type", plan["scope"]["challenge_distribution"])
    records = []
    for index, (stratum, challenge) in enumerate(zip(strata, challenges), 1):
        records.append(
            {
                "schema_version": 1,
                "query_id": f"p2_2-acceptance-protocol-{index:02d}",
                "split": "acceptance",
                "equivalence_group": f"p2_2-eq-protocol-{index:02d}",
                "query": f"协议外部测试查询 {index}",
                "intent": "empty",
                "primary_stratum": stratum,
                "challenge_type": challenge,
                "data_scope": {"content_scope": "all", "stat_context": "any"},
                "required_entity_ids": [],
                "acceptable_entity_ids": [],
                "forbidden_entity_ids": [],
                "evidence_requirements": {
                    "minimum_evidence_count": 0,
                    "source_required": False,
                    "evidence_types": [],
                    "relationship_mode": "none",
                    "required_relationship_ids": [],
                },
                "expected_status": "empty",
                "notes": "protocol-only generated fixture",
            }
        )
    suite = tmp_path / "acceptance.jsonl"
    suite.write_text(
        "".join(json.dumps(row, ensure_ascii=False, sort_keys=True) + "\n" for row in records),
        encoding="utf-8",
        newline="\n",
    )
    loaded = _read_external_acceptance_once(
        suite,
        plan=plan,
        expected_sha256=_sha256(suite),
        expected_schema_sha256=plan["datasets"]["schema"]["sha256"],
        expected_records=16,
    )
    assert len(loaded) == 16

    records[-1]["primary_stratum"] = records[0]["primary_stratum"]
    suite.write_text(
        "".join(json.dumps(row, ensure_ascii=False, sort_keys=True) + "\n" for row in records),
        encoding="utf-8",
        newline="\n",
    )
    with pytest.raises(P22BenchmarkError, match="stratum distribution"):
        _read_external_acceptance_once(
            suite,
            plan=plan,
            expected_sha256=_sha256(suite),
            expected_schema_sha256=plan["datasets"]["schema"]["sha256"],
            expected_records=16,
        )
