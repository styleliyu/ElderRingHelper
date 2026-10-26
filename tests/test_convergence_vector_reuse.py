import importlib.util
from pathlib import Path
from types import SimpleNamespace

import numpy as np


spec = importlib.util.spec_from_file_location("convergence_builder", Path(__file__).resolve().parents[1] / "scripts/build_convergence_dataset.py")
builder = importlib.util.module_from_spec(spec)
spec.loader.exec_module(builder)


def test_only_identical_embedding_inputs_are_reused_and_changed_inputs_are_encoded():
    old = [{"chunk_id": "old-b", "title": "名字", "text": "原文"},
           {"chunk_id": "old-a", "title": "其他", "text": "资料"}]
    new = [{"chunk_id": "new-a", "title": "名字", "text": "原文"},
           {"chunk_id": "new-b", "title": "名字", "text": "更改后的原文"},
           {"chunk_id": "new-c", "title": "更改后的名字", "text": "原文"}]
    protocol = SimpleNamespace(document_text=lambda row: row["title"] + "\n" + row["text"])
    matrix = np.full((3, 2), np.nan, dtype=np.float32)
    missing = builder.reuse_exact_inputs(new, old, ["old-a", "old-b"], np.array([[0., 1.], [1., 0.]], dtype=np.float32), matrix, protocol)
    assert missing == [1, 2]
    assert np.array_equal(matrix[0], [1., 0.])
    assert np.isnan(matrix[1:]).all()
