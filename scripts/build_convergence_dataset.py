"""Build an isolated canonical Convergence candidate; never activate production."""
from __future__ import annotations

import argparse
import hashlib
import json
from pathlib import Path
from concurrent.futures import ThreadPoolExecutor
import threading

from elden_rag.domain.p0 import Entity, TextDocument
from elden_rag.ingest.convergence import ConvergenceDetailBuilder, normalize, save_json
from elden_rag.ingest.chunking import ChunkBuilder, ChunkingConfig, write_build
from elden_rag.ingest.entity_linking import EntityLinker, write_link_build
from elden_rag.ingest.relation_candidates import build_relation_candidates, write_relation_candidates
from elden_rag.storage.sqlite_builder import SQLiteBuilder

if __name__ == '__main__' and not __package__:
    from prepare_serving_catalog import prepare, prepare_search
else:
    from scripts.prepare_serving_catalog import prepare, prepare_search


def build(raw: Path, output: Path, project: Path, *, resume: bool = False) -> None:
    if not resume:
        print(json.dumps({"phase": "normalize", **normalize(raw, output)}), flush=True)
    documents_path = output / "data/normalized/documents.jsonl"
    documents = [TextDocument.model_validate_json(line) for line in documents_path.read_text(encoding="utf-8").splitlines()]
    entities = [Entity.model_validate_json(line) for line in (output / "data/p0/entities.jsonl").read_text(encoding="utf-8").splitlines()]
    chunks = ChunkBuilder(config=ChunkingConfig.from_toml(project / "config/rag/chunking.toml"),
        data_version="sha256:" + hashlib.sha256(documents_path.read_bytes()).hexdigest()).build(documents)
    chunk_root = write_build(chunks, output / "chunk-builds")
    print(json.dumps({"phase": "link", "chunks": len(chunks.chunks)}), flush=True)
    linked = EntityLinker(entities).build(chunks.chunks, build_id=chunks.report.build_id)
    write_link_build(linked, chunk_root)
    write_relation_candidates(build_relation_candidates(linked.chunks, entities, [], linked.report), chunk_root)
    common = dict(p0_root=output / "data/p0", documents_path=documents_path,
        schema_path=project / "schemas/p0.schema.json", rag_build_dir=chunk_root)
    rag = SQLiteBuilder(**common, output_root=output / "rag").build()
    print(json.dumps({"phase": "detail", "rag_build_id": rag.build_id}), flush=True)
    builder = ConvergenceDetailBuilder(**common, output_root=output / "detail",
        rag_manifest_path=rag.build_manifest_path,
        param_root=raw / "decoded/regulation-bin", source_manifest_path=output / "source-manifest.json",
        enrichment_path=output / "data/normalized/enrichments.json")
    detail = builder.build()
    prepare(output / 'detail', detail=True)
    prepare_search(output / 'rag')
    save_json(output / "mechanical-gaps.json", builder.detail_importer.gaps)
    save_json(output / "dataset.json", {"dataset_id": "convergence", "version": "canonical-20261025",
        "package_version_marker": "3.0.2.0", "rag_build_id": rag.build_id, "detail_build_id": detail.build_id,
        "entities": len(entities), "documents": len(documents), "chunks": len(linked.chunks),
        "rag_counts": rag.manifest.counts, "detail_counts": detail.manifest.counts,
        "vector_status": "pending", "serving_activated": False, "deduplication": "deferred", "vanilla_comparison": "deferred"})
    print(json.dumps({"phase": "canonical_built", "rag": rag.build_id, "detail": detail.build_id}), flush=True)


def reuse_exact_inputs(chunks, old_chunks, old_ids, old_vectors, matrix, protocol):
    positions = {key: index for index, key in enumerate(old_ids)}
    exact_inputs = {protocol.document_text(row): positions[row["chunk_id"]] for row in old_chunks}
    missing = []
    for index, chunk in enumerate(chunks):
        text = protocol.document_text(chunk)
        if text in exact_inputs:
            matrix[index] = old_vectors[exact_inputs[text]]
        else:
            missing.append(index)
    return missing


def vectors(output: Path, settings_path: Path, reuse_root: Path | None = None) -> None:
    import numpy as np
    from elden_rag.retrieval.embedding import EmbeddingCandidate, EmbeddingProtocol, OnnxEmbeddingAdapter
    from elden_rag.storage import ReadOnlyRepository
    from elden_rag.storage.vector_store import P22NumpyVectorIndexBuilder, NumpyVectorStore
    settings = json.loads(settings_path.read_text(encoding="utf-8"))
    candidate, protocol = EmbeddingCandidate.from_mapping(settings["candidate"]), EmbeddingProtocol.from_mapping(settings["protocol"])
    runtime = (settings_path.parent / settings["runtime_manifest_path"]).resolve()
    with ReadOnlyRepository.open_current(output / "rag") as repository:
        target = repository.database_path.parent / "hybrid/vector-manifest.json"
        if target.exists():
            raise FileExistsError("canonical vectors already exist")
        chunks = sorted(repository.iter_chunks(), key=lambda row: row["chunk_id"])
        for chunk in chunks:
            protocol.document_text(chunk)
        entities = {row["entity_id"]: row for row in repository.iter_entities()}
        matrix = np.empty((len(chunks), candidate.embedding_dimension), dtype=np.float32)
        local = threading.local()
        def encode(indices):
            if not hasattr(local, "adapter"):
                local.adapter = OnnxEmbeddingAdapter(candidate, protocol, runtime_manifest_path=runtime)
            return indices, local.adapter.encode([protocol.document_text(chunks[index]) for index in indices], batch_size=16)
        missing = list(range(len(chunks)))
        if reuse_root is not None:
            previous = json.loads((reuse_root / "dataset.json").read_text(encoding="utf-8"))
            if previous.get("dataset_id") != "convergence":
                raise ValueError("only the same Convergence dataset can reuse unchanged embedding inputs")
            with ReadOnlyRepository.open_current(reuse_root / "rag") as old_repository, NumpyVectorStore.open(reuse_root / previous["vector_manifest"]) as old_store:
                if (old_store.build_id != old_repository.build_id or old_store.manifest["candidate"] != settings["candidate"]
                    or old_store.manifest["protocol"] != settings["protocol"]
                    or old_store.manifest["database_sha256"] != old_repository.manifest["database_sha256"]):
                    raise ValueError("previous vector binding or embedding protocol differs")
                missing = reuse_exact_inputs(chunks, old_repository.iter_chunks(), old_store.chunk_ids, old_store.vectors, matrix, protocol)
            print(json.dumps({"phase": "exact_embedding_input_reuse", "count": len(chunks) - len(missing), "pending_encode": len(missing), "previous_build": previous["rag_build_id"]}), flush=True)
        if missing:
            with ThreadPoolExecutor(max_workers=4) as pool:
                completed = 0
                for indices, values in pool.map(encode, [missing[start:start + 128] for start in range(0, len(missing), 128)]):
                    matrix[indices] = values
                    completed += len(indices)
                    if completed % 2048 == 0 or completed == len(missing):
                        print(json.dumps({"phase": "embedding", "encoded": completed, "total": len(missing)}), flush=True)
        result = P22NumpyVectorIndexBuilder(vectors_path=target.parent / "vectors.npy", sidecar_path=target.parent / "sidecar.json",
            manifest_path=target, plan_id="convergence-canonical-20261025", build_id=repository.build_id,
            chunk_schema_sha256=settings["chunk_schema_sha256"], candidate=candidate, protocol=protocol,
            query_instruction_mode="plain", vector_top_k=200, database_sha256=repository.manifest["database_sha256"],
            selection={"dataset_id": "convergence", "encoded": len(missing), "reused_exact_inputs": len(chunks) - len(missing), "vanilla_vectors_reused": False}).build(chunks, matrix, entities=entities)
        settings["runtime_manifest_path"] = str(runtime)
        save_json(output / "embedding-config.json", settings)
        metadata = json.loads((output / "dataset.json").read_text(encoding="utf-8"))
        metadata.update(vector_status="built", vector_manifest=result.manifest_path.relative_to(output).as_posix(),
                        vector_count=len(chunks), vector_dimension=candidate.embedding_dimension,
                        exact_input_vectors_reused=len(chunks) - len(missing))
        save_json(output / "dataset.json", metadata)


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--raw-root", type=Path)
    parser.add_argument("--output", type=Path, required=True)
    parser.add_argument("--embedding-config", type=Path)
    parser.add_argument("--resume", action="store_true", help="reuse validated normalized inputs after an interrupted candidate build")
    parser.add_argument("--reuse-vector-root", type=Path, help="rebind unchanged embedding inputs from an earlier Convergence candidate")
    args = parser.parse_args()
    if args.embedding_config:
        vectors(args.output.resolve(), args.embedding_config.resolve(), args.reuse_vector_root.resolve() if args.reuse_vector_root else None)
    elif args.raw_root:
        build(args.raw_root.resolve(), args.output.resolve(), Path(__file__).resolve().parents[1], resume=args.resume)
    else:
        parser.error("provide --raw-root or --embedding-config")
