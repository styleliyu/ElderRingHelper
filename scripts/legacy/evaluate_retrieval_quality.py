"""Compare local retrieval cases using both display and historical group order.

Reports and case texts stay local. This runner never publishes a build or calls
a generation provider. Expected IDs are evaluation labels, never service input.
"""

from __future__ import annotations

import argparse
from collections import defaultdict
from contextlib import ExitStack
import json
from pathlib import Path
import statistics
import time

from elden_rag.application import SearchService
from elden_rag.retrieval import SearchRequest
from elden_rag.retrieval.base import content_scope_allows
from elden_rag.retrieval.embedding import EmbeddingCandidate, EmbeddingProtocol, OnnxEmbeddingAdapter
from elden_rag.retrieval.hybrid import HybridConfig, HybridEngine
from elden_rag.retrieval.vector import VectorRetriever
from elden_rag.storage import DetailReadOnlyRepository, ReadOnlyRepository


def summarize(rows: list[dict]) -> dict:
    positives = [r for r in rows if r['has_positive']]
    negatives = [r for r in rows if not r['has_positive']]
    latencies = sorted(r['latency_ms'] for r in rows)
    return {
        'count': len(rows),
        'positive_count': len(positives),
        'hit5': sum(r['hit5'] for r in positives),
        'hit20': sum(r['hit20'] for r in positives),
        'mrr20': statistics.mean(r['rr20'] for r in positives) if positives else None,
        'negative_count': len(negatives),
        'negative_false_returns': sum(bool(r['ids']) for r in negatives),
        'legacy_passes': sum(r['legacy_passed'] for r in rows),
        'scope_errors': sum(len(r['scope_errors']) for r in rows),
        'degraded_requests': sum(bool(r['degraded_reason']) for r in rows),
        'latency_p50_ms': statistics.median(latencies),
        'latency_p95_ms': latencies[int(.95 * (len(latencies) - 1))],
    }


def evaluate(args: argparse.Namespace) -> dict:
    if args.output.exists():
        raise FileExistsError(args.output)
    cases = [json.loads(line) for line in args.cases.read_text(encoding='utf-8').splitlines() if line.strip()]
    if not cases or len({c['id'] for c in cases}) != len(cases):
        raise ValueError('cases must be nonempty and have unique IDs')
    with ExitStack() as stack:
        repo = stack.enter_context(ReadOnlyRepository.open_current(args.root / 'rag'))
        detail = stack.enter_context(DetailReadOnlyRepository.open_current(args.root / 'detail'))
        if detail.manifest.get('rag_baseline', {}).get('build_id') != repo.build_id:
            raise ValueError('detail and retrieval builds are not paired')
        manifest = repo.database_path.parent / 'hybrid/vector-manifest.json'
        metadata = json.loads(manifest.read_text(encoding='utf-8'))
        vector = None
        if not args.without_vector:
            adapter = OnnxEmbeddingAdapter(
                EmbeddingCandidate.from_mapping(metadata['candidate']),
                EmbeddingProtocol.from_mapping(metadata['protocol']),
                runtime_manifest_path=args.runtime,
            )
            vector = VectorRetriever.open(repo, manifest_path=str(manifest), adapter=adapter)
            stack.callback(vector.store.close)
        service = SearchService(
            repo, hybrid_engine=HybridEngine(HybridConfig.from_toml(args.config)),
            vector_retriever=vector, quest_projection_repository=detail,
            quest_enabled=True, quest_search_enabled=True,
        )
        entities = {e['entity_id']: e for e in repo.iter_entities()}
        if args.warmup:
            service.search(SearchRequest(args.warmup))
        rows = []
        groups = defaultdict(list)
        for case in cases:
            expected = set(case['expected_entity_ids'])
            if expected - entities.keys():
                raise ValueError(f"unknown expected entity: {case['id']}")
            identities = {entities[eid].get('identity_id') for eid in expected} - {None, ''}
            # Preserve the historical equivalence rule, and report original
            # labels too so identity expansion cannot hide source mistakes.
            expected.update(eid for eid, e in entities.items() if e.get('identity_id') in identities)
            request = SearchRequest(
                case['query'], entity_types=tuple(case.get('entity_types', ())),
                content_scope=case.get('content_scope', 'all'),
                limit=20, limit_per_group=20,
            )
            started = time.perf_counter()
            response = service.search(request)
            elapsed = (time.perf_counter() - started) * 1000
            results = {r.entity_id: r for group in response.groups for r in group.results}
            legacy_ids = [r.entity_id for group in response.groups for r in group.results][:20]
            ids = list(response.ordered_result_ids or results)[:20]
            if response.ordered_result_ids is not None and set(response.ordered_result_ids) != set(results):
                raise ValueError('display order does not cover returned results')
            ranks = [rank for rank, eid in enumerate(ids, 1) if eid in expected]
            scope_errors = []
            for eid, result in results.items():
                member_ids = [v['entity_id'] for v in result.variants] or [eid]
                members = [entities[mid] for mid in member_ids if mid in entities]
                if members and not any(
                    (not request.entity_types or e['entity_type'] in request.entity_types)
                    and content_scope_allows(e['is_dlc'], request.content_scope)
                    for e in members
                ):
                    scope_errors.append(eid)
            row = {
                'id': case['id'], 'kind': case['kind'], 'has_positive': bool(expected),
                'expected_ids': sorted(expected), 'ids': ids, 'legacy_ids': legacy_ids,
                'hit5': any(rank <= 5 for rank in ranks), 'hit20': bool(ranks),
                'rr20': 1 / min(ranks) if ranks else 0,
                'legacy_passed': bool(set(legacy_ids) & expected) if expected else not results,
                'weak_ids': [r.entity_id for r in response.weak_results],
                'scope_errors': scope_errors, 'degraded_reason': response.degraded_reason,
                'latency_ms': elapsed, 'plan': response.query_plan,
                'top5': [results[eid].model_dump(mode='json') for eid in ids[:5]],
            }
            rows.append(row)
            groups[case['kind']].append(row)
        report = {
            'label': args.label, 'set_role': args.set_role,
            'external_human_review': False, 'rag': repo.build_id, 'detail': detail.build_id,
            'vector_enabled': not args.without_vector, 'config_path': str(args.config),
            'model': metadata['candidate'], 'display_order': 'ordered_result_ids',
            'precision5': None, 'precision_note': 'requires result relevance judgments; Hit is not Precision',
            'metrics': summarize(rows), 'by_kind': {k: summarize(v) for k, v in groups.items()},
            'cases': rows,
        }
        args.output.parent.mkdir(parents=True, exist_ok=True)
        with args.output.open('x', encoding='utf-8') as stream:
            json.dump(report, stream, ensure_ascii=False, indent=2)
        return {k: v for k, v in report.items() if k != 'cases'}


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__)
    for name in ('root', 'cases', 'runtime', 'output'):
        parser.add_argument('--' + name, type=Path, required=True)
    parser.add_argument('--config', type=Path, default=Path('config/rag/hybrid-serving.toml'))
    parser.add_argument('--label', required=True)
    parser.add_argument('--set-role', choices=('development', 'regression', 'internal-check'), required=True)
    parser.add_argument('--without-vector', action='store_true')
    parser.add_argument('--warmup', default='名刀月隐')
    print(json.dumps(evaluate(parser.parse_args()), ensure_ascii=False))


if __name__ == '__main__':
    main()
