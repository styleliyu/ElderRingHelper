"""Small synthetic training sets only. No BGE runtime, service, or external inputs."""

from __future__ import annotations

from collections import Counter
import hashlib
import json
import math
from pathlib import Path
import runpy
import sys

import pytest

from elden_rag.evaluation import intent_training as training
from elden_rag.retrieval.intent_classifier import DIMENSIONS, LABELS, load_intent_classifier, masked_query, terms


pytestmark = pytest.mark.synthetic_contract
SCRIPT = Path(__file__).resolve().parents[3] / "scripts/train_search_intent.py"


def _rows(vectors=False):
    rows = []
    for i, word in enumerate(("alba", "brim", "cedar", "dune", "ember", "fern", "gorse", "harbor")):
        for j in range(2):
            row = {
                "id": f"private-row-{i}-{j}",
                "q": f"Nebula Edge {word} 星 {j + 10}" + (" singleton" if i == j == 0 else ""),
                "resolved_names": ["nebula", "nebula edge", "nebula"],
                "labels": [LABELS[i]] + ([LABELS[1]] if i == j == 0 else []),
            }
            if vectors:
                vector = [0.0] * DIMENSIONS
                vector[i], vector[16 + j] = 0.6, 0.8
                row["vector"] = vector
            rows.append(row)
    return rows


def _write(path, rows):
    path.write_bytes(b"".join(json.dumps(row, ensure_ascii=False).encode() + b"\r\n" for row in rows))
    return path


def _reference(rows, vocabulary, dense):
    """Solve in example space to cross-check the exported feature-space optimization."""
    np = pytest.importorskip("numpy")
    documents = [terms(masked_query(r["q"], r["resolved_names"])) for r in rows]
    counts = Counter(token for document in documents for token in document)
    expected = {t: 1 + math.log((len(rows) + 1) / (n + 1)) for t, n in counts.items() if n >= 2}
    assert vocabulary == expected and list(vocabulary) == sorted(expected)
    x = np.asarray([[idf if term in doc else 0 for term, idf in vocabulary.items()]
                    for doc in documents], dtype=np.float32)
    x /= np.linalg.norm(x, axis=1, keepdims=True)
    if dense:
        x = np.concatenate((x, np.asarray([r["vector"] for r in rows], dtype=np.float32)), axis=1)
        x /= np.linalg.norm(x, axis=1, keepdims=True)
    design = np.column_stack((x, np.full(len(rows), 0.3)))
    kernel = design @ design.T
    direction = np.ones(len(rows)) / math.sqrt(len(rows))
    for _ in range(12):
        direction = kernel @ direction
        direction /= np.linalg.norm(direction)
    step = 1 / (np.linalg.norm(kernel @ direction) / 4 + 1 / 16)
    labels = np.asarray([[label in row["labels"] for label in LABELS] for row in rows], dtype=np.float64)
    dual = accelerated = np.zeros_like(labels)
    for iteration in range(200):
        probabilities = 1 / (1 + np.exp(-kernel @ accelerated))
        updated = accelerated + step * (labels - probabilities - accelerated / 16)
        accelerated = updated + (iteration - 1) / (iteration + 2) * (updated - dual)
        dual = updated
    return design.T @ dual, kernel @ dual


@pytest.mark.parametrize("features", ["text", "text-bge"])
def test_training_matches_independent_dual_solver_and_runtime(tmp_path, features):
    np = pytest.importorskip("numpy")
    dense = features == "text-bge"
    rows = _rows(vectors=dense)
    path = _write(tmp_path / "private-source", rows)
    output = tmp_path / "model.json"
    summary = training.train_search_intent(path, output, features)
    model = json.loads(output.read_bytes())
    assert summary == {
        "training_count": len(rows),
        "label_counts": dict(Counter(label for row in rows for label in row["labels"])),
        "output_sha256": hashlib.sha256(output.read_bytes()).hexdigest(),
    }
    assert model["features"] == features and model["format"] == "search-intent-v1"
    assert model["labels"] == sorted(LABELS) and model["training_count"] == len(rows)
    assert model["training_sha256"] == hashlib.sha256(path.read_bytes()).hexdigest()
    vocabulary = model["vocabulary"]
    assert not {"word:nebula", "word:edge", "word:singleton"} & vocabulary.keys()
    assert {"n:@", "n:#", "word:星"} <= vocabulary.keys()
    assert len(model["weights"]) == len(vocabulary) + (DIMENSIONS if dense else 0)
    expected, scores = _reference(rows, vocabulary, dense)
    np.testing.assert_allclose(model["weights"], expected[:-1], atol=2e-7, rtol=1e-6)
    np.testing.assert_allclose(model["bias"], expected[-1] * 0.3, atol=2e-7, rtol=1e-6)
    classifier = load_intent_classifier(output, summary["output_sha256"])
    for row, logits in zip(rows, scores, strict=True):
        prediction = classifier.predict(row["q"], row["resolved_names"], row.get("vector"))
        first, second = np.argsort(-logits)[:2]
        assert prediction.goal == LABELS[first]
        assert prediction.margin == pytest.approx(logits[first] - logits[second], abs=1e-5)
    other = tmp_path / "second.json"
    assert training.train_search_intent(path, other, features) == summary
    assert other.read_bytes() == output.read_bytes()


@pytest.mark.parametrize("change", [
    {"id": ""}, {"id": 3}, {"id": "private-row-0-1"},
    {"q": ""}, {"q": None}, {"q": "x" * 513}, {"q": " NEBULA    Edge ALBA 星 １１ "},
    {"labels": []}, {"labels": "detail"}, {"labels": ["detail", "detail"]},
    {"labels": ["bad"]}, {"labels": [[]]}, {"labels": [False]},
    {"resolved_names": "nebula"}, {"resolved_names": [""]}, {"resolved_names": [None]},
    {"resolved_names": ["Nebula"]}, {"resolved_names": ["unresolved"]},
    {"mentions": ["nebula"]}, {"dataset": "ignored"}, {"vector": None},
])
def test_bad_rows_do_not_create_an_output(tmp_path, change):
    rows = _rows()
    rows[0].update(change)
    output = tmp_path / "model"
    with pytest.raises(training.IntentTrainingError):
        training.train_search_intent(_write(tmp_path / "train", rows), output, "text")
    assert not output.exists()


@pytest.mark.parametrize("invalid", [
    b"", b"\xff\n", b"\n", b"[]\n", b'{"id":"private","id":"other"}', b"{", b"x" * 32769,
    b'{"id":"secret","q":"abc","labels":["lookup"]}', b"[" * 2000 + b"]" * 2000,
], ids=("empty", "encoding", "blank", "array", "duplicate", "broken", "oversize", "missing", "deep"))
def test_malformed_duplicate_or_oversize_json_is_rejected(tmp_path, invalid):
    path = tmp_path / "train"
    path.write_bytes(invalid)
    with pytest.raises(training.IntentTrainingError):
        training.train_search_intent(path, tmp_path / "model", "text")


@pytest.mark.parametrize("replacement", [
    b'{"q":"other private sentence",', b'{"vector":[1e999,' + b"0," * 510 + b"0],",
], ids=("duplicate", "overflow"))
def test_duplicate_key_and_overflow_are_rejected_in_otherwise_complete_input(tmp_path, replacement):
    path = _write(tmp_path / "private-source", _rows())
    path.write_bytes(path.read_bytes().replace(b"{", replacement, 1))
    with pytest.raises(training.IntentTrainingError, match="line 1"):
        training.train_search_intent(path, tmp_path / "model", "text")


@pytest.mark.parametrize("failure", ["short", "large", "not_unit", "zero", "nan", "inf", "bool", "str", "null"])
def test_invalid_vectors_are_rejected_even_when_optional(tmp_path, failure):
    vector = [1.0] + [0.0] * (DIMENSIONS - 1)
    if failure == "short":
        vector.pop()
    elif failure == "large":
        vector.append(0.0)
    else:
        vector[0] = {"not_unit": 0.91, "zero": 0, "nan": math.nan, "inf": math.inf,
                     "bool": True, "str": "1", "null": None}[failure]
    rows = _rows()
    rows[0]["vector"] = vector
    with pytest.raises(training.IntentTrainingError):
        training.train_search_intent(_write(tmp_path / "train", rows), tmp_path / "model", "text")


def test_feature_mode_row_limit_and_label_coverage_are_explicit(tmp_path):
    path, output = tmp_path / "train", tmp_path / "model"
    with pytest.raises(training.IntentTrainingError, match="features"):
        training.train_search_intent(path, output, "other")
    with pytest.raises(training.IntentTrainingError, match="vector"):
        training.train_search_intent(_write(path, _rows()), output, "text-bge")
    with pytest.raises(training.IntentTrainingError, match="eight"):
        training.train_search_intent(_write(path, _rows()[:-2]), output, "text")
    with pytest.raises(training.IntentTrainingError, match="empty"):
        row = dict(id="only", q="one", labels=list(LABELS), resolved_names=[])
        training.train_search_intent(_write(path, [row]), output, "text")
    many = [dict(id=str(i), q=f"q{i}", labels=[LABELS[i % 8]], resolved_names=[]) for i in range(2001)]
    with pytest.raises(training.IntentTrainingError, match="limit"):
        training.train_search_intent(_write(path, many), output, "text")
    assert not output.exists()


def test_bounded_features_and_serialization_before_creating_the_output(tmp_path, monkeypatch):
    path, output = _write(tmp_path / "train", _rows()), tmp_path / "model"
    with monkeypatch.context() as partial:
        partial.setattr(training, "_MAX_VOCABULARY", 1)
        with pytest.raises(training.IntentTrainingError, match="vocabulary"):
            training.train_search_intent(path, output, "text")
    pytest.importorskip("numpy")
    monkeypatch.setattr(training, "_MAX_MODEL_BYTES", 1)
    with pytest.raises(training.IntentTrainingError, match="size"):
        training.train_search_intent(path, output, "text")
    assert not output.exists()


def test_exclusive_creation_also_protects_outputs_created_while_training(tmp_path, monkeypatch):
    pytest.importorskip("numpy")
    path, output = _write(tmp_path / "train", _rows()), tmp_path / "model"
    fit = training._fit_linear

    def race(*args):
        output.write_bytes(b"other writer")
        return fit(*args)

    monkeypatch.setattr(training, "_fit_linear", race)
    with pytest.raises(FileExistsError):
        training.train_search_intent(path, output, "text")
    assert output.read_bytes() == b"other writer"


def test_cli_reports_only_aggregates_and_refuses_to_overwrite(tmp_path, capsys):
    pytest.importorskip("numpy")
    main = runpy.run_path(str(SCRIPT))["main"]
    path, output = _write(tmp_path / "private-source", _rows(vectors=True)), tmp_path / "private-output"
    args = ["--train", str(path), "--output", str(output), "--features", "text"]
    assert main(args) == 0
    captured = capsys.readouterr()
    assert not captured.err and "private-" not in captured.out and "Nebula" not in captured.out
    original = output.read_bytes()
    assert json.loads(captured.out)["output_sha256"] == hashlib.sha256(original).hexdigest()
    assert main(args) == 2 and output.read_bytes() == original
    assert main(["--train", "private-missing", "--output", str(tmp_path / "none"), "--features", "text"]) == 2
    assert "private-" not in capsys.readouterr().err


@pytest.mark.parametrize("extra", [
    ["--train", "private-duplicate"], ["--features", "text"], ["--output", "private-other"],
    ["--bad", "private-arg"], ["--features", "private-mode"],
])
def test_cli_rejects_duplicate_and_unknown_options_without_echoing_them(extra, capsys):
    main = runpy.run_path(str(SCRIPT))["main"]
    with pytest.raises(SystemExit) as caught:
        main(["--train", "private-input", "--output", "private-file", "--features", "text", *extra])
    assert caught.value.code == 2 and "private-" not in capsys.readouterr().err


def test_numpy_is_optional_until_a_training_request(tmp_path, monkeypatch, capsys):
    monkeypatch.setitem(sys.modules, "numpy", None)
    main = runpy.run_path(str(SCRIPT))["main"]
    with pytest.raises(SystemExit) as caught:
        main(["--help"])
    assert caught.value.code == 0
    capsys.readouterr()
    path = _write(tmp_path / "private-source", _rows())
    output = tmp_path / "model"
    assert main(["--train", str(path), "--output", str(output), "--features", "text"]) == 2
    err = capsys.readouterr().err
    assert "NumPy" in err and "private-" not in err and not output.exists()
