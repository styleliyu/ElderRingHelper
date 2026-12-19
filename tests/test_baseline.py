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
