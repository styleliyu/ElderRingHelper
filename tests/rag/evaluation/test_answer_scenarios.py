"""Regression scenarios are generated fixtures, separate from frozen acceptance."""
from __future__ import annotations

import json
from pathlib import Path

import pytest

from elden_rag.evaluation.answer_scenarios import main, run_scenarios


SUITE = Path(__file__).parents[3] / "evals/v0.6.0/answer-scenarios.jsonl"


def test_synthetic_scenarios_separate_answer_claims_blocks_and_no_call_fallbacks() -> None:
    result = run_scenarios(SUITE)
    assert result["failed"] == 0
    assert result["total"] >= 20
    assert result["model_requests"] == 0
    assert result["semantic_accuracy"] is None
    for language in ("zh", "en"):
        rows = [row for row in result["cases"] if row["language"] == language]
        assert {row["status"] for row in rows} == {
            "ok", "provider_error", "retrieval_error", "insufficient_evidence", "no_evidence",
        }
        for row in rows:
            if row["status"] == "ok":
                assert row["verified_links"] > 0
                assert row["citation_coverage"] == 1.0
            if row["status"] == "provider_error":
                assert row["error_category"] in {"citation_unsupported", "forged_citation"}
            if row["status"] == "retrieval_error":
                assert row["error_category"] == "retrieval_invalid"
            if row["status"] in {"retrieval_error", "insufficient_evidence", "no_evidence"}:
                assert row["provider_calls"] == 0
            assert row["elapsed_ms"] >= 0
    encoded = json.dumps(result, ensure_ascii=False)
    assert "query" not in result["cases"][0]
    assert "structured_fact" not in encoded


@pytest.mark.parametrize("content", ["", "{}", "not-json", "duplicate"])
def test_invalid_fixture_files_fail_before_use(tmp_path: Path, content: str) -> None:
    path = tmp_path / "input.jsonl"
    if content == "duplicate":
        row = SUITE.read_text(encoding="utf8").splitlines()[0]
        content = f"{row}\n{row}"
    path.write_text(content, encoding="utf8")
    with pytest.raises(ValueError):
        run_scenarios(path)


def test_failed_expectation_returns_nonzero_and_preserves_existing_report(tmp_path: Path) -> None:
    row = json.loads(SUITE.read_text(encoding="utf8").splitlines()[0])
    row["expected_citations"] = ["wrong"]
    source = tmp_path / "wrong.jsonl"
    source.write_text(json.dumps(row), encoding="utf8")
    output = tmp_path / "report.json"
    args = ["--suite", str(source), "--output", str(output)]
    assert main(args) == 1
    report = json.loads(output.read_text(encoding="utf8"))
    assert report["failed"] == 1
    with pytest.raises(FileExistsError):
        main(args)


def test_report_distinguishes_recorded_observations_from_search_answers() -> None:
    result = run_scenarios(SUITE)
    assert result["stage_counts"] == {"recorded_stat_audit": 6, "search": 26}
    checked = [row for row in result["cases"] if row["stage"] == "recorded_stat_audit"]
    assert all(row["search_check"]["verified"] for row in checked)
    assert result["search_expected_status_matches"] == result["total"] - 3
    for row in checked:
        if row["language"] == "zh":
            assert row["search_check"] == {
                "status": "no_evidence", "provider_calls": 0, "evidence_count": 0, "verified": True,
            }
        else:
            assert row["search_check"]["status"] == row["expected_status"]
    assert sum(result["search_status_counts"].values()) == result["total"]
