"""Plan exact guide cache reuse and CPU input shapes without creating an ONNX session.

Use the prepared source directory (manifest, entries and optional links), the
same vector config and runtime manifest as prepare_mod_collection, and an
optional guide cache. Output contains counts, never guide texts or file paths.
"""
from __future__ import annotations

import argparse
from hashlib import sha256
import json
from pathlib import Path
from typing import Any

from elden_rag.domain.embedding import EmbeddingCandidate, EmbeddingProtocol
from elden_rag.evaluation.build import guide_vector_reuse as cache
from elden_rag.ingest.mod_guide import Guide, load_guide
from elden_rag.ingest.mod_guide_store import _proof, _runtime_ref


def _project(guide: Guide) -> list[dict]:
    """Mirror the guide-only projection in snapshot_writer, without writing a database."""
    spec = guide.manifest
    fields = ("dataset", "file", "license", "record_ids", "repository_url", "revision", "table", "url")
    chunks = []
    for entry in guide.rows:
        eid = f"er:{entry.kind}:{spec.dataset}-{entry.slug}"
        refs = [_runtime_ref(spec, eid, _proof(spec, source)) for source in entry.sources]
        sources = [{field: ref[field] for field in fields} for ref in refs]
        for language, title, body in (("zh-CN", entry.zh, entry.summary_zh), ("en", entry.en, entry.summary_en)):
            doc = f"{spec.dataset}:entry:{eid}:{language}"
            text = f"{title}\n\n{body}"
            digest = sha256(f"{doc}|{text}".encode()).hexdigest()
            chunks.append(dict(
                chunk_id="chunk:" + digest[:32], evidence_id="evidence:" + digest[:32],
                content_hash="sha256:" + digest, document_ids=[doc], entity_ids=[eid],
                subcategory=entry.kind, language=language, title=title, text=text, sources=sources,
                rule_version=spec.format, content_type="item_description",
                evidence_kind="original_text", evidence_strength="direct",
            ))
    return sorted(chunks, key=lambda chunk: chunk["chunk_id"])


def _tokenizer(runtime: Path, max_tokens: int) -> Any:
    from tokenizers import Tokenizer

    manifest = cache._metadata(runtime.read_bytes())
    path = cache._local(runtime.parent / Path(manifest["tokenizer_file"]).expanduser())
    tokenizer = Tokenizer.from_file(str(path))
    tokenizer.enable_truncation(max_length=max_tokens)
    pad_id = tokenizer.token_to_id("[PAD]")
    if pad_id is None:
        raise ValueError("tokenizer has no [PAD] token")
    tokenizer.enable_padding(pad_id=pad_id, pad_token="[PAD]")
    return tokenizer


def _profile(chunks: list[dict], batches: list[cache._Batch], hits: set[str],
             protocol: EmbeddingProtocol, tokenizer: Any) -> dict:
    plan = []
    for number, batch in enumerate(batches, 1):
        texts = [protocol.document_text(chunks[i]) for i in batch.rows]
        encoded = tokenizer.encode_batch(texts)
        if len(encoded) != len(texts) or len({len(row.ids) for row in encoded}) != 1:
            raise ValueError("unexpected tokenizer batch layout")
        width = len(encoded[0].ids)
        lengths = [sum(row.attention_mask) for row in encoded]
        if not (0 < min(lengths) <= max(lengths) <= width <= protocol.max_input_tokens):
            raise ValueError("invalid padded sequence length")
        plan.append(dict(batch=number, rows=len(texts), reuse=batch.key in hits,
                         shortest=min(lengths), longest=max(lengths), width=width,
                         tokens=sum(lengths), padded_tokens=width * len(texts)))
    missing = [row for row in plan if not row["reuse"]]
    encoded = sum(row["rows"] for row in missing)
    return dict(
        rows=len(chunks), batches=len(plan), reused_rows=len(chunks) - encoded, encoded_rows=encoded,
        reused_batches=len(hits), encoded_batches=len(missing),
        # The encoder runs the stable length buckets in descending order.
        encode_order=[row["batch"] for row in reversed(missing)],
        tokens_to_encode=sum(row["tokens"] for row in missing),
        padded_tokens_to_encode=sum(row["padded_tokens"] for row in missing),
        attention_cells_per_head=sum(row["padded_tokens"] * row["width"] for row in missing),
        # Three int64 input tensors only. This is not a process memory estimate.
        peak_input_bytes=24 * max((row["padded_tokens"] for row in missing), default=0),
        details=plan,
    )


def estimate(source: Path, vector_config: Path, runtime: Path, vector_cache_in: Path | None = None,
             vector_cache_progress: Path | None = None) -> dict:
    import numpy as np

    guide = load_guide(cache._local(source))
    dataset = guide.manifest.dataset
    settings = cache._metadata(cache._local(vector_config).read_bytes())
    candidate = EmbeddingCandidate.from_mapping(settings["candidate"])
    protocol = EmbeddingProtocol.from_mapping(settings["protocol"])
    runtime = cache._local(runtime)
    encoder, files = cache._encoder_binding(candidate, protocol, runtime, settings["chunk_schema_sha256"])
    chunks = _project(guide)
    batches = cache._batches(chunks, dataset, protocol)
    hits: set[str] = set()
    resumed: set[str] = set()
    if vector_cache_in is not None or vector_cache_progress is not None:
        dimension = candidate.embedding_dimension
        header = dict(format=cache._FORMAT, dataset=dataset, encoder_sha256=encoder, dimension=dimension,
                      batch_size=cache._BATCH_SIZE, dtype="<f4")
        matrix = np.empty((len(chunks), dimension), dtype=np.float32)
        if vector_cache_in is not None:
            hits = cache._restore(cache._local(vector_cache_in), header, batches, matrix)
        if vector_cache_progress is not None:
            # Unlike an actual build, a dry run must never initialize a checkpoint directory.
            root = cache._local(vector_cache_progress)
            contract = cache._canonical(dict(format="guide-vector-progress-v1", cache=header)) + b"\n"
            if cache._local(root / "contract.json").read_bytes() != contract:
                raise ValueError("incompatible guide progress directory")
            for batch in batches:
                directory = root / batch.key
                if batch.key in hits or not (directory.exists() or directory.is_symlink()):
                    continue
                if cache._restore(cache._local(directory), header, [batch], matrix, single=True) != {batch.key}:
                    raise ValueError("mismatched guide progress batch")
                resumed.add(batch.key)
        del matrix
    tokenizer = _tokenizer(runtime, protocol.max_input_tokens)
    report = _profile(chunks, batches, hits | resumed, protocol, tokenizer)
    if vector_cache_progress is not None:
        report.update(resumed_batches=len(resumed),
                      resumed_rows=sum(len(batch.rows) for batch in batches if batch.key in resumed))
    cache._unchanged(files)
    return dict(dataset=dataset, edition=guide.manifest.edition, cards=len(guide.rows), **report)


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__)
    for name in ("source", "vector-config", "runtime", "vector-cache-in"):
        parser.add_argument("--" + name, type=Path, required=name != "vector-cache-in")
    parser.add_argument("--vector-cache-progress", type=Path, help="Inspect existing progress read-only")
    print(json.dumps(estimate(**vars(parser.parse_args())), ensure_ascii=False))


if __name__ == "__main__":
    main()
