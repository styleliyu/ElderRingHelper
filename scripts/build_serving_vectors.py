"""Build current immutable Hybrid sidecars; reuse vectors only for identical text."""
from __future__ import annotations
import argparse
from collections import defaultdict
import hashlib
import json
from pathlib import Path

from elden_rag.storage import ReadOnlyRepository, DetailReadOnlyRepository
from elden_rag.storage.vector_store import NumpyVectorStore, P22NumpyVectorIndexBuilder
from elden_rag.retrieval.embedding import EmbeddingCandidate, EmbeddingProtocol, OnnxEmbeddingAdapter


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--root', type=Path, required=True)
    parser.add_argument('--detail', action='store_true')
    parser.add_argument('--source-manifest', type=Path, required=True)
    parser.add_argument('--source-build-manifest', type=Path, required=True)
    parser.add_argument('--runtime-manifest', type=Path, required=True)
    args = parser.parse_args()
    repository_type = DetailReadOnlyRepository if args.detail else ReadOnlyRepository
    with repository_type.open_current(args.root) as repo, ReadOnlyRepository.open_manifest(args.source_build_manifest) as old, NumpyVectorStore.open(args.source_manifest) as source:
        target = repo.database_path.parent / 'hybrid/vector-manifest.json'
        if target.exists():
            raise FileExistsError('Use a new immutable build; vector manifest already exists')
        if old.build_id != source.build_id:
            raise ValueError('Source vectors and source repository differ')
        candidate = EmbeddingCandidate.from_mapping(source.manifest['candidate'])
        protocol = EmbeddingProtocol.from_mapping(source.manifest['protocol'])
        old_chunks = {c['chunk_id']: c for c in old.iter_chunks()}
        reusable = {protocol.document_text(old_chunks[cid]): source.vectors[i] for i,cid in enumerate(source.chunk_ids) if cid in old_chunks}
        chunks = list(repo.iter_chunks())
        missing = [c for c in chunks if protocol.document_text(c) not in reusable]
        if missing:
            adapter = OnnxEmbeddingAdapter(candidate, protocol, runtime_manifest_path=args.runtime_manifest)
            encoded = adapter.encode([protocol.document_text(c) for c in missing], batch_size=16)
            reusable.update((protocol.document_text(c), v) for c,v in zip(missing, encoded))
        import numpy as np
        values = np.stack([reusable[protocol.document_text(c)] for c in chunks])
        stats = defaultdict(set)
        for row in repo.iter_stats():
            stats[row['entity_id']].add(row.get('context') or '')
        result = P22NumpyVectorIndexBuilder(
            vectors_path=target.parent/'vectors.npy', sidecar_path=target.parent/'sidecar.json', manifest_path=target,
            plan_id='p2_5-serving-v1', build_id=repo.build_id,
            chunk_schema_sha256=source.manifest['chunk_schema_sha256'], candidate=candidate, protocol=protocol,
            query_instruction_mode=source.manifest['query_instruction_mode'], vector_top_k=200,
            database_sha256=hashlib.sha256(repo.database_path.read_bytes()).hexdigest(),
            selection={'source':'identical_document_text_reuse','reused':len(chunks)-len(missing),'encoded':len(missing),
                       'runtime_manifest_path':str(args.runtime_manifest.resolve())},
        ).build(chunks, values, entities={e['entity_id']:e for e in repo.iter_entities()}, stats_by_entity=stats)
        print(json.dumps({'build_id':repo.build_id,'chunks':len(chunks),'reused':len(chunks)-len(missing),'encoded':len(missing),'manifest':str(result.manifest_path)}))


if __name__ == '__main__':
    main()
