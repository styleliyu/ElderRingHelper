from dataclasses import replace
from pathlib import Path
from unittest.mock import Mock

import pytest

from elden_rag.application import SearchService
from elden_rag.retrieval import SearchRequest, QueryPlanner
from elden_rag.retrieval.conditions import NumericPredicate, conditions_conflict, parse_conditions
from elden_rag.retrieval.mention import MentionResolver
from elden_rag.retrieval.pagination import CursorMismatch
from elden_rag.storage import ReadOnlyRepository


ROOT = Path(__file__).resolve().parents[3]
WEAPON = 'demo:weapon:ember-blade'


def test_conjunction_disjunction_boundaries_and_unknown_values():
    parsed = parse_conditions('重量小于5并且力量需求介于10和20之间的武器')
    assert not parsed.issues and parsed.entity_types == ('weapon',)
    assert len(parsed.branches) == 1
    predicates = parsed.branches[0]
    assert all(p.matches({'weight': 4.9, 'requirements': {'strength': 10}}) for p in predicates)
    assert not all(p.matches({'weight': 5, 'requirements': {'strength': 10}}) for p in predicates)
    assert not all(p.matches({'weight': 4, 'requirements': {}}) for p in predicates)
    alternative = parse_conditions('重量小于5或者力量需求大于20的武器')
    assert not alternative.issues and len(alternative.branches) == 2
    assert any(all(p.matches({'weight': 9, 'requirements': {'strength': 21}}) for p in b) for b in alternative.branches)
    assert conditions_conflict((NumericPredicate('weight', 'gt', 5),), ((NumericPredicate('weight', 'lt', 5),),))
    assert not conditions_conflict((NumericPredicate('weight', 'gt', 5),), alternative.branches)


@pytest.mark.parametrize('query', [
    '攻击力大于100的武器', '不要做支线才能拿到的武器',
])
def test_unsupported_explicit_requirements_are_visible(query):
    assert parse_conditions(query).issues


@pytest.mark.parametrize(('query', 'at_five', 'below_five', 'above_five'), [
    ('重量至少5的武器', True, False, True),
    ('重量5以下的武器', True, True, False),
    ('重量小于五的武器', False, True, False),
])
def test_spoken_numeric_bounds(query, at_five, below_five, above_five):
    parsed = parse_conditions(query)
    assert not parsed.issues and parsed.entity_types == ('weapon',)
    predicate, = parsed.branches[0]
    assert [predicate.matches({'weight': value}) for value in (5, 4, 6)] == [at_five, below_five, above_five]


def test_mixed_conditions_expose_both_groupings():
    parsed = parse_conditions('重量小于5或者力量需求小于15并且灵巧需求大于8的武器')
    assert not parsed.issues and parsed.disjunction
    assert {choice['id'] for choice in parsed.choices} == {'group:and_first', 'group:or_first'}
    assert [[predicate.field for predicate in branch] for branch in parsed.branches] == [
        ['weight'], ['requirements.strength', 'requirements.dexterity'],
    ]


def test_effect_only_branch_does_not_require_the_other_branch_numeric_value():
    parsed = parse_conditions('重量小于5或者恢复血量的武器')
    assert not parsed.issues and parsed.disjunction
    assert parsed.branches == ((NumericPredicate('weight', 'lt', 5),), ())
    assert parsed.clauses[1][0]['effect'] == 'hp'


def test_classification_questions_do_not_trigger_the_colloquial_exclusion_rule():
    assert not parse_conditions("Marsh Guardian 在资料中属于什么类别").issues
    assert parse_conditions("护符别带腐败效果").issues
    assert parse_conditions("别给我推荐火焰祷告").issues


def test_names_corrections_and_revocation_preserve_query_meaning():
    planner = QueryPlanner(mention_resolver=MentionResolver(entities={
        'a': {'entity_id': 'a', 'name_zh': '无出血短剑', 'entity_type': 'weapon'},
        'b': {'entity_id': 'b', 'name_zh': '旧日记忆', 'entity_type': 'item'},
    }))
    full = planner.plan('无出血短剑')
    assert not full.diagnostics['query_conditions']['branches']
    correction = planner.plan('不是旧日记忆，而是回蓝的道具')
    assert correction.entity_anchor_ids == () and '旧日记忆' not in correction.request.query
    first = planner.plan('重量小于5、与死亡有关的武器')
    key = first.diagnostics['query_conditions']['applied'][0]['id']
    revoked = planner.plan(SearchRequest(first.original_query, ignored_conditions=(key, 'type')))
    assert revoked.diagnostics['query_conditions']['branches'] == []
    assert revoked.filters.stat_min is None and revoked.filters.stat_max is None
    assert revoked.entity_types == () and '死亡有关' in revoked.request.query
    conflict = planner.plan(SearchRequest('给武器附火的祷告', entity_types=('weapon',)))
    assert conflict.diagnostics['query_conditions']['issues']


def test_manual_and_text_conditions_must_hold_on_the_same_row(monkeypatch):
    with ReadOnlyRepository.open_manifest(ROOT/'tests/fixtures/synthetic_release/release-manifest.json') as repo:
        stats = [
            {'stat_id':'a', 'entity_id':WEAPON, 'context':'shared', 'weight':4, 'requirements':{'strength':20}, 'status_buildup':{'bleed':0}},
            {'stat_id':'b', 'entity_id':WEAPON, 'context':'pve', 'weight':8, 'requirements':{'strength':10}, 'status_buildup':None},
        ]
        monkeypatch.setattr(repo, 'iter_retrieval_stats', lambda: iter(stats))
        service = SearchService(repo)
        response = service.search(SearchRequest('重量小于5并且力量需求小于15的武器'))
        assert response.total == response.weak_total == 0
        request = SearchRequest('重量小于5的武器', numeric_conditions=(NumericPredicate('requirements.strength','lt',15),))
        assert service.search(request).total == 0
        assert service.search(SearchRequest('重量大于7并且不带出血的武器')).total == 0
        for phrase in ('不要带出血', '排除出血'):
            strict = service.search(SearchRequest(f'重量大于7并且{phrase}的武器'))
            assert strict.total == strict.weak_total == 0
            assert not strict.query_conditions['issues']
            assert '包含数值未知的配置。' not in strict.query_conditions['notices']
        loose = service.search(SearchRequest('重量大于7并且排除已知带出血的武器'))
        assert loose.ordered_result_ids == [WEAPON]
        assert '包含数值未知的配置。' in loose.query_conditions['notices']
        assert loose.groups[0].results[0].matching_configurations[0]['stat_id'] == 'b'
        response = service.search(SearchRequest('重量小于5并且不带出血的武器'))
        assert response.ordered_result_ids == [WEAPON]
        configuration = response.groups[0].results[0].matching_configurations[0]
        assert configuration['context'] == 'shared' and configuration['values']['status_buildup']['bleed'] == 0


def test_more_results_reuses_one_plan_and_ranking_and_rejects_expired_or_changed_request(monkeypatch):
    with ReadOnlyRepository.open_manifest(ROOT/'tests/fixtures/synthetic_release/release-manifest.json') as repo:
        monkeypatch.setattr(repo, 'iter_retrieval_stats', lambda: iter([
            {'stat_id': 'numeric:' + eid, 'entity_id': eid, 'context': 'shared', 'weight': 1}
            for eid in (WEAPON, 'demo:shield:tide-shield')
        ]))
        service = SearchService(repo)
        request = SearchRequest('重量小于5', limit_per_group=1, retain_results=True)
        planner = Mock(wraps=service.planner)
        monkeypatch.setattr(service, 'planner', planner)
        first = service.search(request)
        assert first.next_cursor
        seen = list(first.ordered_result_ids)
        cursor = first.next_cursor
        while cursor:
            response = service.search(replace(request, cursor=cursor))
            seen.extend(response.ordered_result_ids)
            cursor = response.next_cursor
        assert planner.plan.call_count == 1
        assert len(seen) == len(set(seen)) == first.total
        with pytest.raises(CursorMismatch):
            service.search(replace(request, cursor=first.next_cursor, ignored_conditions=('type',)))
        service.search_results.clear()
        with pytest.raises(CursorMismatch, match='过期'):
            service.search(replace(request, cursor=first.next_cursor))
        service.search_results.max_bytes = 1
        oversized = service.search(request)
        assert oversized.next_cursor is None and oversized.query_conditions['retention_unavailable']
