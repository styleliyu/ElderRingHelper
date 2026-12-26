"""Read-only planning uses real guide and cache checks, with no model runtime."""
from __future__ import annotations

from hashlib import sha256
import json
from types import SimpleNamespace

import numpy as np
import pytest

from elden_rag.domain.embedding import EmbeddingProtocol
from elden_rag.evaluation.build import guide_vector_reuse as cache
from elden_rag.ingest.mod_guide import load_guide
from scripts import estimate_guide_vectors as plan

pytestmark = pytest.mark.synthetic_contract


class _Tokenizer:
    def encode_batch(self, texts):
        sizes = [min(len(text), 64) for text in texts]
        width = max(sizes)
        return [SimpleNamespace(ids=range(width), attention_mask=[1] * n + [0] * (width - n)) for n in sizes]


@pytest.fixture
def example(tmp_path, monkeypatch):
    source = tmp_path / "source"
    source.mkdir()
    rows = [dict(
        slug=f"shell-{i}", kind="item", zh=f"雾螺{i}", en=f"Shell {i}", aliases=[],
        summary_zh="水岸拾取。" + "雾" * i, summary_en="At the shoreline." + " Mist." * i,
        sources=[dict(url="https://guide.example/cove", revision="1", locator="Cove")],
    ) for i in range(34)]
    raw = b"".join(json.dumps(row).encode() + b"\n" for row in rows)
    (source / "entries.jsonl").write_bytes(raw)
    (source / "manifest.json").write_text(json.dumps(dict(
        format="mod-guide-v1", purpose="evaluation", dataset="cove-guide", edition="one",
        label="水湾", label_en="Cove", captured_at="2026-01-01", source_hosts=["guide.example"],
        uses=["local", "display"], license="local guide", reviewed=True, entries_sha256=sha256(raw).hexdigest(),
    )), encoding="utf-8")
    config = dict(
        candidate=dict(candidate_id="tiny", model_id="local/encoder", revision="a" * 40,
                       embedding_dimension=2, max_sequence_length=64),
        protocol=dict(device="cpu", dtype="float32", max_input_tokens=64, primary_batch_size=32,
                      fallback_batch_sizes=[16], query_instruction_modes=["plain"],
                      official_zh_retrieval_instruction=""),
        chunk_schema_sha256="3" * 64,
    )
    settings = tmp_path / "settings.json"
    settings.write_text(json.dumps(config), encoding="utf8")
    runtime = tmp_path / "runtime.json"
    runtime.write_bytes(b"synthetic")
    monkeypatch.setattr(plan, "_tokenizer", lambda runtime, length: _Tokenizer())
    monkeypatch.setattr(cache, "_encoder_binding", lambda *args: ("c" * 64, {runtime: cache._identity(runtime)}))
    protocol = EmbeddingProtocol.from_mapping(config["protocol"])
    chunks = plan._project(load_guide(source))
    batches = cache._batches(chunks, "cove-guide", protocol)
    return SimpleNamespace(source=source, runtime=runtime, settings=settings, chunks=chunks, batches=batches)


def test_plans_exact_reverse_execution_and_reports_padding_without_text(example, tmp_path):
    initial = plan.estimate(example.source, example.settings, example.runtime)
    assert initial["encode_order"] == [3, 2, 1]
    assert initial["encoded_rows"] == 68 and initial["reused_rows"] == 0
    assert [row["rows"] for row in initial["details"]] == [32, 32, 4]
    assert initial["details"][-1]["width"] == 64
    assert initial["padded_tokens_to_encode"] > initial["tokens_to_encode"] > 0
    assert "Shell" not in json.dumps(initial) and "guide.example" not in json.dumps(initial)
    for chunk in example.chunks:
        assert chunk["text"].startswith(chunk["title"] + "\n\n")
    folder = tmp_path / "partial"
    header = dict(format=cache._FORMAT, dataset="cove-guide", encoder_sha256="c" * 64,
                  dimension=2, batch_size=32, dtype="<f4")
    matrix = np.tile(np.asarray([[1, 0]], dtype=np.float32), (68, 1))
    cache._publish(folder, header, [example.batches[1]], matrix)
    actual = plan.estimate(example.source, example.settings, example.runtime, folder)
    assert actual["encode_order"] == [3, 1] and actual["reused_rows"] == 32
    assert actual["details"][1]["reuse"]
    assert actual["tokens_to_encode"] == initial["tokens_to_encode"] - initial["details"][1]["tokens"]
    progress = tmp_path / "progress"
    with pytest.raises(FileNotFoundError):
        plan.estimate(example.source, example.settings, example.runtime, folder, progress)
    assert not progress.exists()
    cache._resume(progress, header, example.batches, matrix, set())
    tail = example.batches[-1]
    cache._publish(progress / tail.key, header, [tail], matrix)
    resumed = plan.estimate(example.source, example.settings, example.runtime, folder, progress)
    assert resumed["resumed_rows"] == 4 and resumed["encode_order"] == [1]
    (folder / "vectors.f32").write_bytes(b"bad vectors")
    with pytest.raises(ValueError, match="vector digest"):
        plan.estimate(example.source, example.settings, example.runtime, folder)


def test_refuses_changed_sources_or_encoder_even_for_estimates(example, monkeypatch):
    def altered(*args):
        example.runtime.write_bytes(b"updated during planning")
        return _Tokenizer()

    monkeypatch.setattr(plan, "_tokenizer", altered)
    with pytest.raises(ValueError, match="changed during"):
        plan.estimate(example.source, example.settings, example.runtime)
    (example.source / "entries.jsonl").write_bytes(b"{}\n")
    with pytest.raises(ValueError, match="records digest"):
        plan.estimate(example.source, example.settings, example.runtime)
