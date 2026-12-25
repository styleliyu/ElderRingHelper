from pathlib import Path
import json
from unittest.mock import Mock

import pytest

from elden_rag.retrieval import SearchRequest, structured
from elden_rag.retrieval.conditions import NumericPredicate
from elden_rag.retrieval.structured import StructuredRetriever, _field_matches
from elden_rag.storage import ReadOnlyRepository


ROOT = Path(__file__).resolve().parents[3]


def test_acquisition_prefilter_keeps_exact_rows_and_request_scope():
    with ReadOnlyRepository.open_manifest(ROOT / 'tests/fixtures/synthetic_release/release-manifest.json') as repo:
        retriever = StructuredRetriever(repo, use_prepared=False)
        eid = 'demo:weapon:ember-blade'
        retriever._acquisitions = (
            {'entity_id': eid, 'acquisition_id': 'local', 'region': 'Limgrave', 'acquisition_type': 'merchant'},
            {'entity_id': eid, 'acquisition_id': 'far', 'region': 'Caelid', 'acquisition_type': 'merchant'},
            {'entity_id': eid, 'acquisition_id': 'other', 'region': 'Limgrave', 'acquisition_type': 'chest'},
        )

        def local_merchant(row):
            return row['region'] == 'Limgrave' and row['acquisition_type'] == 'merchant'

        query = SearchRequest('weapon', allowed_entity_ids=frozenset({eid}))
        assert retriever.matching_acquisition_ids(query, local_merchant) == {eid: {'local'}}
        for denied in (SearchRequest('x', entity_types=('shield',)),
                       SearchRequest('x', allowed_entity_ids=frozenset())):
            assert not retriever.matching_acquisition_ids(denied, local_merchant)


def test_missing_acquisition_field_never_matches_a_translated_region():
    assert not _field_matches('宁姆格福', None, frozenset({'Limgrave'}))
    assert not _field_matches('宁姆格福', '', frozenset({'Limgrave'}))
    assert not _field_matches('', 'Limgrave', frozenset({'Limgrave'}))


def test_prepared_structured_rows_preserve_candidates_and_unknown_values(tmp_path, monkeypatch):
    with ReadOnlyRepository.open_manifest(ROOT / 'tests/fixtures/synthetic_release/release-manifest.json') as repository:
        repository.database_path = tmp_path / 'knowledge.sqlite3'
        eid = 'demo:weapon:ember-blade'
        monkeypatch.setattr(repository, 'iter_retrieval_stats', lambda: iter([
            {'stat_id': 'missing', 'entity_id': eid, 'context': 'shared', 'weight': 2, 'status_buildup': None},
            {'stat_id': 'zero', 'entity_id': eid, 'context': 'pve', 'weight': 4, 'status_buildup': {'bleed': 0}},
        ]))
        first = StructuredRetriever(repository)
        queries = [SearchRequest('Ember'), SearchRequest('fire'), SearchRequest('重量', filters={'stat_field': 'weight'})]
        candidates = [first.retrieve(query) for query in queries]
        condition = SearchRequest('weight', numeric_conditions=(NumericPredicate('weight', 'lt', 3),))
        branches = ((NumericPredicate('status_buildup.bleed', 'eq', 0),),)
        assert first.matching_configurations(condition, branches) == {}
        first.write_projection()
        monkeypatch.setattr(repository, 'iter_retrieval_entities', Mock(side_effect=AssertionError('must not rebuild')))
        loaded = StructuredRetriever(repository)
        assert loaded.prepared
        assert [loaded.retrieve(query) for query in queries] == candidates
        assert loaded.index_stats == first.index_stats
        assert loaded.matching_configurations(condition, branches) == {}
        assert loaded.matching_configurations(SearchRequest('weight'), branches)[eid][0]['stat_id'] == 'zero'


def test_structured_projection_rejects_changed_source_or_rules(tmp_path):
    with ReadOnlyRepository.open_manifest(ROOT / 'tests/fixtures/synthetic_release/release-manifest.json') as repository:
        repository.database_path = tmp_path / 'knowledge.sqlite3'
        first = StructuredRetriever(repository)
        path = first.write_projection()
        for key, value in [('database_sha256', 'another-source'), ('rules', 'another-rule-version')]:
            payload = json.loads(path.read_text(encoding='utf-8'))
            original = payload['binding'][key]
            payload['binding'][key] = value
            path.write_text(json.dumps(payload), encoding='utf-8')
            assert not StructuredRetriever(repository).prepared
            payload['binding'][key] = original
            path.write_text(json.dumps(payload), encoding='utf-8')


@pytest.mark.parametrize("rules", [
    "49394e83963b98d01a065151bb2b47fff1090f283464503241fc0f30fe1ca034",
    "7387a2526026b568952367b7b6d9e87e0866c3a7f330a259a31ee6f6f9f66d4e",
    "ad1980c4404ee10df549253c76f235527335f30699f17512e57867d29d979294",
])
def test_previous_projection_remains_bound_to_its_source(tmp_path, rules):
    with ReadOnlyRepository.open_manifest(ROOT / 'tests/fixtures/synthetic_release/release-manifest.json') as repository:
        repository.database_path = tmp_path / 'knowledge.sqlite3'
        path = StructuredRetriever(repository).write_projection()
        payload = json.loads(path.read_text(encoding="utf-8"))
        payload["binding"]["rules"] = rules
        path.write_text(json.dumps(payload), encoding="utf-8")
        assert StructuredRetriever(repository).prepared
        payload["binding"]["build_id"] = "another-build"
        path.write_text(json.dumps(payload), encoding="utf-8")
        assert not StructuredRetriever(repository).prepared


def test_sibling_overlay_moves_as_a_unit_and_rejects_a_changed_base(tmp_path):
    tree = tmp_path / "first"
    for name in ("base", "mod"):
        (tree / name).mkdir(parents=True)
    with ReadOnlyRepository.open_manifest(ROOT / "tests/fixtures/synthetic_release/release-manifest.json") as repo:
        repo.database_path = tree / "base" / "knowledge.sqlite3"
        base = StructuredRetriever(repo).write_projection()
        repo.database_path = tree / "mod" / "knowledge.sqlite3"
        retriever = StructuredRetriever(repo)
        overlay = retriever.write_overlay_projection(base_projection_path=base)
        payload = json.loads(overlay.read_bytes())
        assert payload["base_binding"]["path"] == f"../base/{base.name}"
        query = SearchRequest("Ember")
        expected = retriever.retrieve(query)

        moved = tree.rename(tmp_path / "second")
        repo.database_path = moved / "mod" / "knowledge.sqlite3"
        loaded = StructuredRetriever(repo)
        assert loaded.prepared
        assert loaded.retrieve(query) == expected

        relocated_base = moved / "base" / base.name
        relocated_base.write_bytes(relocated_base.read_bytes() + b" ")
        fallback = StructuredRetriever(repo)
        assert not fallback.prepared
        assert fallback.retrieve(query) == expected


def test_lean_index_keeps_matches_from_own_fact_evidence(monkeypatch):
    with ReadOnlyRepository.open_manifest(ROOT / 'tests/fixtures/synthetic_release/release-manifest.json') as repository:
        monkeypatch.setattr(repository, 'iter_retrieval_facts', lambda: iter([{
            'fact_id': 'own-fact', 'entity_id': 'demo:weapon:ember-blade', 'fact_type': 'theme_tag',
            'theme': 'mist', 'subtype': '', 'relation': '', 'include_in_build': True,
            'evidence': '这件武器带有灼热之息',
        }]))
        results = StructuredRetriever(repository, use_prepared=False).retrieve(SearchRequest('灼热之息'))
        assert any(c.entity_id == 'demo:weapon:ember-blade' and 'theme.evidence' in c.matched_fields for c in results)


def test_structured_projection_identity_depends_on_generation_and_normalization_only(monkeypatch):
    fingerprint = structured._projection_rules()
    assert fingerprint == structured._PROJECTION_RULES
    monkeypatch.setattr(StructuredRetriever, "retrieve", lambda *_: ())
    monkeypatch.setattr(structured, "SearchRequest", object)
    assert structured._projection_rules() == fingerprint
    with monkeypatch.context() as change:
        change.setattr(structured, "normalize_query", lambda query: query)
        assert structured._projection_rules() != fingerprint
    monkeypatch.setattr(StructuredRetriever, "_build_entity_anchor_index", lambda *_: {})
    changed = structured._projection_rules()
    assert changed != fingerprint
    assert not structured._matches_binding(
        {"rules": structured._COMPATIBLE_STRUCTURED_V1_RULES[0]}, {"rules": changed},
    )


@pytest.mark.parametrize(("key", "value"), [
    ("database_sha256", "other"), ("public_only", 0), ("version", True), ("extra", 42),
])
def test_verified_writer_does_not_weaken_other_projection_bindings(key, value):
    expected = {"database_sha256": "source", "public_only": False, "version": 1, "rules": structured._PROJECTION_RULES}
    actual = {**expected, "rules": structured._COMPATIBLE_STRUCTURED_V1_RULES[0]}
    assert structured._matches_binding(actual, expected)
    assert not structured._matches_binding({**actual, key: value}, expected)
