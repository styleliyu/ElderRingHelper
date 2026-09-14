from __future__ import annotations

from pathlib import Path

from elden_rag.evaluation.p21_benchmark import (
    P21BenchmarkError,
    _reserve_acceptance,
    load_p21_plan,
    load_p21_suite,
    run_p21_dev,
)


ROOT = Path(__file__).resolve().parents[3]


def _injected_runner(record, config, backend):
    required = list(record.get("required_entity_ids") or ())
    if config.enabled:
        ranked = required
    else:
        ranked = (["entity:baseline-noise", *required] if required else [])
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


def test_p21_plan_and_suite_loader_never_substitutes_old_p2_acceptance() -> None:
    plan = load_p21_plan()
    dev = load_p21_suite(ROOT / "evals/p2_1/dev.jsonl", split="dev", plan=plan)

    assert len(dev) == 32
    assert plan["datasets"]["p2_acceptance"]["query_results_must_not_be_loaded"] is True
    try:
        load_p21_suite(ROOT / "evals/p2/acceptance.jsonl", split="acceptance", plan=plan)
    except P21BenchmarkError as exc:
        assert "declared file" in str(exc)
    else:
        raise AssertionError("old P2 acceptance was accepted as a P2.1 suite")


def test_p21_dev_runner_is_injected_and_selects_only_from_dev(tmp_path: Path) -> None:
    report = run_p21_dev(
        output_root=tmp_path,
        query_runner=_injected_runner,
        report_path=tmp_path / "p2_1-dev.json",
    )

    assert report["task"] == "P2.1-T3"
    assert report["evaluation"]["acceptance_used"] is False
    assert report["selection"]["acceptance_used"] is False
    assert report["selection"]["selected"] is not None
    assert report["selection"]["selected"]["parameters"]["admission_mode"] == "protected_incremental"
    assert all(len(candidate["per_query"]) == 32 for candidate in report["candidates"])


def test_p21_acceptance_reservation_is_exclusive(tmp_path: Path) -> None:
    report = tmp_path / "acceptance.json"
    receipt = tmp_path / "acceptance-receipt.json"
    _reserve_acceptance(report, receipt, {"plan_sha256": "x"})

    try:
        _reserve_acceptance(report, receipt, {"plan_sha256": "x"})
    except P21BenchmarkError as exc:
        assert "receipt" in str(exc) or "report" in str(exc)
    else:
        raise AssertionError("a second acceptance reservation was allowed")
