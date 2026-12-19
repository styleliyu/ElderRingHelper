from pathlib import Path

import pytest

from elden_rag.evaluation.baseline import performance


def test_nearest_rank_and_empty_samples() -> None:
    assert performance.distribution([]) == {"n": 0}
    assert performance.distribution(list(range(20))) == {"n": 20, "p50": 9.5, "p95": 18}


def test_input_drift_fails_before_sampling(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setattr(performance, "bindings", lambda name: {"rag": "wrong"})
    with pytest.raises(ValueError, match="unmatched"):
        performance.verify_inputs()


def test_report_cannot_be_overwritten(tmp_path: Path) -> None:
    path = tmp_path / "result.json"
    performance.write(path, {"first": True})
    with pytest.raises(FileExistsError):
        performance.write(path, {})

def test_required_recall_and_acceptable_rank_are_distinct() -> None:
    from elden_rag.evaluation.baseline.scoring import score

    case = dict(required=["x", "y"], acceptable=["a"], forbidden=["b"], expected="ambiguous")
    row = score(case, ["a", "b", "x", "x", "c", "y"], "ok")
    assert row["recall5"] == .5 and row["recall20"] == 1
    assert row["hit1"] == row["rr20"] == row["complete_choices"] == 1
    assert row["forbidden"] == ["b"] and not row["status_match"]


def test_failures_do_not_count_as_rejections_or_disappear() -> None:
    from elden_rag.evaluation.baseline.scoring import score, summarize

    case = dict(required=[], acceptable=[], forbidden=[], expected="empty")
    summary = summarize([dict(ms=1, **score(case, [], status)) for status in ("error", "no_results")])
    assert summary["failed"] == 1 and summary["rejected"] == .5
    assert summary["false_return"] == 0 and summary["latency_ms"]["n"] == 1
