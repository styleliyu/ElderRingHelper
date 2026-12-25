"""Synthetic intent labels only. No service, model, private prompts or benchmark inputs."""

from __future__ import annotations

import json
from pathlib import Path
import runpy
import sys

import pytest

from elden_rag.evaluation.intent_metrics import LABELS, score_search_intent


pytestmark = pytest.mark.synthetic_contract
SCRIPT = Path(__file__).resolve().parents[3] / "scripts/score_search_intent.py"


def _write(path, rows):
    path.write_text("".join(json.dumps(row) + "\n" for row in rows), encoding="utf8")
    return path


@pytest.fixture
def samples(tmp_path):
    gold = [
        dict(id="private-a", dataset="base", lang="zh", labels=["lookup"], text="private sentence"),
        dict(id="private-b", dataset="guide", lang="zh", labels=["lookup", "detail"]),
        dict(id="private-c", dataset="base", lang="en", labels=["acquisition", "relation"]),
        dict(id="private-d", dataset="guide", lang="mixed", labels=["clarify"]),
    ]
    predicted = [
        dict(id="private-d", goals=["description", "unsupported"], ms=18),
        dict(id="private-b", goals=["filter", "detail"], ms=2),
        dict(id="private-c", goals=["relation", "acquisition"], ms=11),
        dict(id="private-a", goals=["lookup"], ms=1),
    ]
    return _write(tmp_path / "private-gold.jsonl", gold), _write(tmp_path / "private-predictions.jsonl", predicted)


def test_matches_ids_not_positions_and_scores_all_eight_labels(samples):
    result = score_search_intent(*samples)
    total = result["overall"]
    assert (total["exact_count"], total["n"]) == (2, 4)
    assert len(LABELS) == 8 and set(total["labels"]) == set(LABELS)
    assert total["labels"]["lookup"] == dict(tp=1, fp=0, fn=1, f1=2 / 3)
    assert total["labels"]["filter"] == dict(tp=0, fp=1, fn=0, f1=0)
    assert total["labels"]["clarify"] == dict(tp=0, fp=0, fn=1, f1=0)
    assert total["micro_f1"] == 8 / 13
    assert total["macro_f1"] == pytest.approx(11 / 24)
    assert total["latency_ms"] == dict(p50=6.5, p95=16.95)
    zh = result["by_lang"]["zh"]
    assert zh["n"] == 2 and zh["latency_ms"] == dict(p50=1.5, p95=1.95)
    assert result["by_lang"]["en"]["latency_ms"] == dict(p50=11, p95=11)
    assert result["by_lang"]["mixed"]["micro_f1"] == 0
    assert result["by_dataset"]["base"]["exact_count"] == 2
    assert result["by_dataset"]["guide"]["exact_count"] == 0
    assert result["by_cardinality"]["single"]["micro_f1"] == 2 / 5
    assert result["by_cardinality"]["multi"]["micro_f1"] == 3 / 4


def test_absent_labels_count_as_zero_and_partial_timings_are_never_extrapolated(samples):
    gold, predictions = samples
    data = [json.loads(line) for line in predictions.read_text().splitlines()]
    del data[0]["ms"]
    result = score_search_intent(gold, _write(predictions, data))
    assert "latency_ms" not in json.dumps(result)
    english = result["by_lang"]["en"]
    assert english["micro_f1"] == 1 and english["macro_f1"] == 2 / 8
    assert english["labels"]["description"] == dict(tp=0, fp=0, fn=0, f1=0)
    assert english["exact_count"] == english["n"] == 1


def test_untimed_and_zero_time_predictions_remain_distinct(tmp_path):
    gold = _write(tmp_path / "gold", [dict(id="x", dataset="base", lang="zh", labels=["lookup"])])
    row = dict(id="x", goals=["lookup"])
    predicted = _write(tmp_path / "predictions", [row])
    untimed = score_search_intent(gold, predicted)["overall"]
    assert untimed["macro_f1"] == 1 / 8 and "latency_ms" not in untimed
    measured = score_search_intent(gold, _write(predicted, [dict(row, ms=0)]))["overall"]
    assert measured == {**untimed, "latency_ms": {"p50": 0, "p95": 0}}


@pytest.mark.parametrize("index,change", [
    (0, {"id": 1}), (0, {"id": ""}), (1, {"id": " "}), (1, {"id": "unpaired"}),
    (0, {"labels": []}), (0, {"labels": ["lookup", "lookup"]}), (0, {"labels": "detail"}),
    (0, {"labels": ["unknown"]}), (0, {"labels": [None]}), (0, {"lang": "other"}),
    (0, {"dataset": False}), (0, {"dataset": ""}), (0, {"dataset": "C:\\private\\path"}),
    (1, {"goals": []}), (1, {"goals": ["detail", "detail"]}), (1, {"goals": ["LOOKUP"]}),
    (1, {"goals": None}), (1, {"goals": [[1]]}), (1, {"goals": "lookup"}), (1, {"extra": 1}),
    (1, {"ms": None}), (1, {"ms": False}), (1, {"ms": -0.5}), (1, {"ms": "1"}),
    (1, {"ms": float("nan")}), (1, {"ms": float("inf")}), (1, {"ms": 2**53 + 1}),
])
def test_rejects_ambiguous_unknown_or_lossy_fields(samples, index, change):
    path = samples[index]
    data = [json.loads(line) for line in path.read_text().splitlines()]
    data[0].update(change)
    _write(path, data)
    with pytest.raises(ValueError):
        score_search_intent(*samples)


@pytest.mark.parametrize("index", [0, 1])
@pytest.mark.parametrize("mutation", ["empty", "duplicate", "missing", "duplicate_key", "blank", "malformed"])
def test_rejects_unpaired_incomplete_and_duplicate_inputs(samples, index, mutation):
    path = samples[index]
    lines = path.read_text().splitlines(keepends=True)
    text = {
        "empty": "", "duplicate": "".join(lines + lines[:1]), "missing": "".join(lines[1:]),
        "duplicate_key": '{"id":"ignored",' + "".join(lines)[1:], "blank": "\n" + "".join(lines),
        "malformed": "[{bad json}]",
    }[mutation]
    path.write_text(text, encoding="utf8")
    with pytest.raises(ValueError):
        score_search_intent(*samples)


@pytest.mark.parametrize("number", ["1e999", "-1e-999", "1e-999", "1.00000000000000001"])
def test_does_not_silently_coerce_invalid_latency(samples, number):
    predictions = samples[1]
    predictions.write_text(predictions.read_text().replace('"ms": 18', '"ms": ' + number))
    with pytest.raises(ValueError, match="ms"):
        score_search_intent(*samples)


@pytest.mark.parametrize("case", ["success", "missing", "unknown_label", "bad_argument", "duplicate_argument"])
def test_cli_only_prints_safe_aggregate_json(samples, case, monkeypatch, capsys):
    gold, predictions = samples
    argv = [str(SCRIPT), "--gold", str(gold), "--predictions", str(predictions)]
    if case == "missing":
        argv[-1] += ".missing"
    elif case == "unknown_label":
        predictions.write_text(predictions.read_text().replace("detail", "private-label"))
    elif case == "bad_argument":
        argv.append(str(gold))
    elif case == "duplicate_argument":
        argv.extend(["--gold", str(gold)])
    monkeypatch.setattr(sys, "argv", argv)
    with pytest.raises(SystemExit) as exit_code:
        runpy.run_path(str(SCRIPT), run_name="__main__")
    captured = capsys.readouterr()
    assert "private" not in captured.out + captured.err
    assert str(gold.parent) not in captured.out + captured.err
    if case == "success":
        assert exit_code.value.code == 0 and not captured.err
        assert json.loads(captured.out) == score_search_intent(*samples)
    else:
        assert exit_code.value.code == 2 and not captured.out and captured.err
