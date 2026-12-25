import hashlib
import json

import pytest

from elden_rag.retrieval.intent_classifier import (
    DIMENSIONS, LABELS, load_intent_classifier, masked_query, terms,
)


def _payload(**changes):
    payload = {
        "format": "search-intent-v1", "features": "text", "labels": LABELS,
        "vocabulary": {"word:iron": 2}, "weights": [[0, 0, 3, 0, 0, 1, 0, 0]],
        "bias": [0] * 8, "training_sha256": "a" * 64, "training_count": 20,
    }
    return json.dumps(payload | changes).encode()


def _load(tmp_path, data):
    path = tmp_path / "local.json"
    path.write_bytes(data)
    return load_intent_classifier(path, hashlib.sha256(data).hexdigest())


@pytest.mark.parametrize(("query", "names", "expected"), [
    ("Ｍｏｏｎ   Bow lvl ２０", ("moon bow",), "@ lvl #"),
    ("寒铁大剑 和 寒铁 1.5", ("寒铁", "寒铁大剑"), "@ 和 @ #"),
    ("A   B", (), "a b"),
])
def test_masking_is_shared_with_offline_training(query, names, expected):
    assert masked_query(query, names) == expected
    assert {"word:moon", "pair:@ moon", "n:moo", "n:^@ ", "n:n$"} <= terms("@ moon")


def test_sparse_prediction_only_uses_present_features(tmp_path):
    model = _load(tmp_path, _payload())
    assert model.predict("missing", ()) is None
    assert model.predict("iron", ("iron",)) is None
    predicted = model.predict("iron iron", ())
    assert predicted.goal == "description" and predicted.margin == pytest.approx(2.0)
    with pytest.raises(TypeError):
        model.sparse["unknown"] = (1, (1,))


def test_combined_scores_use_normalized_plain_embeddings(tmp_path):
    weights = [[0, 0, 2, 0, 0, 0, 0, 0], [0, 0, 0, 0, 0, 6, 0, 0]] + [[0] * 8] * (DIMENSIONS - 1)
    model = _load(tmp_path, _payload(features="text-bge", weights=weights))
    vector = [1] + [0] * (DIMENSIONS - 1)
    assert model.predict("iron", (), vector).margin == pytest.approx(4 / 2**0.5)
    assert model.predict("other", (), vector).margin == pytest.approx(6.0)
    for invalid in (None, [], [2.0] * DIMENSIONS, [float("nan")] * DIMENSIONS):
        assert model.predict("iron", (), invalid) is None


@pytest.mark.parametrize("changes", [
    {"bias": [0]}, {"bias": [float("nan")] * 8}, {"weights": [[True] * 8]},
    {"weights": []}, {"vocabulary": {"x": -1}}, {"vocabulary": {"x": 0}},
    {"vocabulary": {"z": 1, "a": 1}, "weights": [[0] * 8] * 2},
    {"extra": "unsupported"}, {"training_count": True}, {"training_sha256": "invalid"},
    {"format": "future"}, {"features": "text-bge"}, {"features": "cloud"}, {"labels": LABELS[::-1]},
])
def test_malformed_or_unbound_classifiers_are_rejected(tmp_path, changes):
    with pytest.raises(ValueError):
        _load(tmp_path, _payload(**changes))


def test_integrity_and_duplicate_keys(tmp_path):
    model = _load(tmp_path, _payload())
    with pytest.raises(ValueError, match="digest"):
        load_intent_classifier(tmp_path / "local.json", model.sha256[::-1])
    with pytest.raises(ValueError, match="duplicate"):
        _load(tmp_path, b'{"training_count":1,' + _payload()[1:])
