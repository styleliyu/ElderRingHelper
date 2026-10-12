"""Run a frozen content retrieval set without changing ranking or test cases."""
from __future__ import annotations

import argparse
from collections import defaultdict
from contextlib import ExitStack
import hashlib
import json
from pathlib import Path
import statistics
import time

from elden_rag.application import SearchService
from elden_rag.application.search_service import SearchRequest
from elden_rag.retrieval.embedding import EmbeddingCandidate, EmbeddingProtocol, OnnxEmbeddingAdapter
from elden_rag.retrieval.hybrid import HybridConfig, HybridEngine
from elden_rag.retrieval.vector import VectorRetriever
from elden_rag.storage import ReadOnlyRepository, DetailReadOnlyRepository

ROOT = Path(__file__).resolve().parents[1]


def evaluate(args):
    if args.output.exists(): raise FileExistsError('evaluation report already exists')
    raw = args.cases.read_bytes()
    cases = [json.loads(line) for line in raw.decode('utf-8').splitlines() if line.strip()]
    if len({case['id'] for case in cases}) != len(cases): raise ValueError('duplicate case ID')
    with ExitStack() as stack:
        repo = stack.enter_context(ReadOnlyRepository.open_current(args.root / 'rag'))
        detail = stack.enter_context(DetailReadOnlyRepository.open_current(args.root / 'detail'))
        manifest = repo.database_path.parent / 'hybrid/vector-manifest.json'
        metadata = json.loads(manifest.read_text(encoding='utf-8'))
        adapter = OnnxEmbeddingAdapter(EmbeddingCandidate.from_mapping(metadata['candidate']),
            EmbeddingProtocol.from_mapping(metadata['protocol']), runtime_manifest_path=args.runtime)
        vector = VectorRetriever.open(repo, manifest_path=str(manifest), adapter=adapter)
        stack.callback(vector.store.close)
        service = SearchService(repo, hybrid_engine=HybridEngine(HybridConfig.from_toml(ROOT / 'config/rag/hybrid-serving.toml')),
                                vector_retriever=vector, quest_projection_repository=detail,
                                quest_enabled=True, quest_search_enabled=True)
        entities = {e['entity_id']: e for e in repo.iter_entities()}
        rows, groups = [], defaultdict(list)
        for case in cases:
            expected = set(case['expected_entity_ids'])
            if expected - entities.keys(): raise ValueError('frozen expected entity is absent: ' + case['id'])
            identities = {entities[eid].get('identity_id') for eid in expected} - {None, ''}
            expected.update(eid for eid, entity in entities.items() if entity.get('identity_id') in identities)
            start = time.perf_counter()
            result = service.search(SearchRequest(query=case['query'], content_scope=case.get('content_scope', 'all'), limit=20, limit_per_group=20))
            elapsed = (time.perf_counter() - start) * 1000
            returned = [item for group in result.groups for item in group.results]
            matching = [(rank + 1, item) for rank, item in enumerate(returned[:20]) if item.entity_id in expected]
            passed = bool(matching) if expected else not returned
            source_match, boundary_errors = False, []
            for rank, item in matching:
                for evidence in item.evidence:
                    row = repo.get_evidence(evidence.evidence_id)
                    if row and row.get('rule_version') == 'entry-content-projection-v1':
                        if case['kind'] == 'biography' and row['content_type'] == 'character_profile': source_match = True
                        if case['kind'] == 'dialogue' and row['content_type'] == 'dialogue': source_match = True
            for item in returned:
                scope = case.get('content_scope', 'all')
                variants = [variant['entity_id'] for variant in item.variants] or [item.entity_id]
                flags = [bool(entities[eid]['is_dlc']) for eid in variants if eid in entities]
                if scope == 'base' and flags and all(flags): boundary_errors.append(item.entity_id)
                if scope == 'dlc' and flags and not any(flags): boundary_errors.append(item.entity_id)
            record = {'id': case['id'], 'kind': case['kind'], 'passed': passed,
                      'first_relevant_rank': matching[0][0] if matching else None,
                      'new_content_evidence': source_match, 'boundary_errors': boundary_errors,
                      'retrieval_profile': result.retrieval_profile, 'degraded_reason': result.degraded_reason,
                      'returned_ids': [item.entity_id for item in returned[:20]], 'latency_ms': round(elapsed, 3)}
            rows.append(record); groups[case['kind']].append(record)
        latencies = sorted(r['latency_ms'] for r in rows)
        report = {'status': 'completed', 'case_count': len(cases), 'cases_sha256': hashlib.sha256(raw).hexdigest(),
            'retrieval_build': repo.build_id, 'detail_build': detail.build_id, 'ranking_config_sha256': hashlib.sha256((ROOT / 'config/rag/hybrid-serving.toml').read_bytes()).hexdigest(),
            'ranking_tuned_with_set': False, 'external_human_review': False,
            'set_kind': 'new_agent_authored_frozen_holdout_not_previous_dev',
            'overall_pass_rate': sum(r['passed'] for r in rows) / len(rows),
            'boundary_error_count': sum(len(r['boundary_errors']) for r in rows),
            'degraded_case_count': sum(bool(r['degraded_reason']) for r in rows),
            'latency_p50_ms': statistics.median(latencies), 'latency_p95_ms': latencies[int(.95 * (len(latencies) - 1))],
            'by_kind': {kind: {'count': len(values), 'pass_rate': sum(v['passed'] for v in values) / len(values),
                'new_content_evidence_count': sum(v['new_content_evidence'] for v in values)} for kind, values in groups.items()},
            'cases': rows}
        args.output.parent.mkdir(parents=True, exist_ok=True)
        args.output.write_text(json.dumps(report, ensure_ascii=False, indent=2), encoding='utf-8')
        return {key: value for key, value in report.items() if key != 'cases'}


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    for name in ('root', 'cases', 'runtime', 'output'):
        parser.add_argument('--' + name, type=Path, required=True)
    print(json.dumps(evaluate(parser.parse_args())))


if __name__ == '__main__': main()
