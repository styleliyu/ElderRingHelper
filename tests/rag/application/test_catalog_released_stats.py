"""A standalone release may only filter by the measurements it can still prove."""
from __future__ import annotations

from concurrent.futures import ThreadPoolExecutor
from contextlib import closing
from copy import deepcopy
from dataclasses import replace
import json

import pytest

from elden_rag.application import SearchService
from elden_rag.application.catalog import CatalogQuery, CatalogService
from elden_rag.domain.equipment import NumericPredicate
from elden_rag.domain.p0 import SourceRef
from elden_rag.retrieval import SearchRequest, StructuredFilters
from elden_rag.retrieval.pagination import CursorMismatch, filter_hash
from elden_rag.storage import ReadOnlyRepository
from elden_rag.storage.sqlite_builder import _SourceCatalog
from tests.fixtures import build_synthetic_release as fixture

WEAPON = "demo:weapon:ember-blade"
SHIELD = "demo:shield:tide-shield"
LIGHT = {"field": "weight", "operator": "lt", "value": 10}
STRONG = {"field": "requirements.strength", "operator": "gt", "value": 15}
QUERY = CatalogQuery(types=["weapon"], numeric_conditions=[LIGHT])


@pytest.fixture
def released(tmp_path, monkeypatch):
    data = json.loads(fixture.CATALOG_PATH.read_bytes())
    version = data["source"]["game_version"]
    ref = SourceRef(
        source_id="fixture:public-measurements", kind="fact", game_version=version, revision="measurements-v1",
        path="fixture/measurements", captured_at="2026-12-28", license="CC0-1.0", usage_restrictions="public",
    )
    data["stat_refs"] = [ref.model_dump(mode="json")]
    data["stats"] = [
        ["light", WEAPON, "shared", 5.25, 8, None, None],
        ["heavy", WEAPON, "pve", 12, 22, 0, "standard"],
        ["private-mode", WEAPON, "pvp", 1, 30, None, None],
        ["unlisted", SHIELD, "shared", 1, 20, None, None],
    ]
    original = fixture._rows

    def rows(catalog, build_id):
        result = original(catalog, build_id)
        sources = _SourceCatalog(build_id)
        sources.add_ref(ref)
        result["sources"].extend(sources.rows.values())
        refs = json.dumps(catalog["stat_refs"])
        result["entities"] = [
            (*row[:-1], refs) if row[0] == WEAPON else row for row in result["entities"]
        ]
        for stat, owner, context, weight, strength, level, affinity in catalog["stats"]:
            result["stats"].append((
                stat, build_id, owner, version, context, None, json.dumps({"strength": strength}),
                None, weight, None, None, None, level, affinity, refs,
            ))
        return result

    monkeypatch.setattr(fixture, "_rows", rows)
    monkeypatch.setattr(fixture, "PUBLIC_DATA", tmp_path)
    monkeypatch.setattr(fixture, "CATALOG_PATH", tmp_path / "catalog.json")
    monkeypatch.setattr(fixture, "DATABASE_PATH", tmp_path / "public-demo.sqlite3")
    monkeypatch.setattr(fixture, "RELEASE_MANIFEST_PATH", tmp_path / "release-manifest.json")
    fixture.CATALOG_PATH.write_text(json.dumps(data, ensure_ascii=False), encoding="utf8")
    fixture.build_public_data()
    with ReadOnlyRepository.open_manifest(fixture.RELEASE_MANIFEST_PATH, public_only=True) as repo:
        assert repo.verified_public_release
        yield repo


def projected(catalog, query=QUERY):
    page = catalog.browse(query)
    ids = {v["id"] for v in page["items"]}
    assert page["total"] == len(ids)
    assert not page["numeric_fields"]
    assert catalog.eligible_entity_ids(query) == ids
    assert catalog.facets_for_query(query, base_entity_ids=frozenset((WEAPON, SHIELD))) == page["facets"]
    return ids


@pytest.mark.parametrize("prepared", [True, False])
def test_public_catalog_evaluates_one_visible_row_without_private_projection(released, prepared):
    if prepared:
        with closing(CatalogService(released, use_prepared=False)) as catalog:
            catalog.write_projection()
    with closing(CatalogService(released)) as catalog:
        assert catalog.prepared == prepared
        assert projected(catalog) == {WEAPON}
        assert projected(catalog, CatalogQuery(numeric_conditions=[LIGHT])) == {WEAPON}
        assert not projected(catalog, CatalogQuery(numeric_conditions=[LIGHT, STRONG]))
        assert projected(catalog, CatalogQuery(numeric_conditions=[STRONG])) == {WEAPON}
        assert not projected(catalog, CatalogQuery(numeric_conditions=[dict(LIGHT, value=5.25)]))
        assert not projected(catalog, CatalogQuery(scope="dlc", numeric_conditions=[LIGHT]))
        assert not catalog.db.execute("SELECT 1 FROM numeric_row").fetchone()
        assert projected(catalog, CatalogQuery(query="焰星 短刃", require_all_terms=True,
                                               numeric_conditions=[LIGHT])) == {WEAPON}


@pytest.mark.parametrize("change", [
    "no_source", "local", "withdrawn", "wrong_owner", "wrong_build", "wrong_version", "unregistered",
    "wrong_context", "non_numeric", "upgraded", "wrong_affinity", "unknown", "revoked", "replaced",
])
def test_released_numeric_filters_recheck_permissions_and_cached_counts(released, change, monkeypatch):
    with closing(CatalogService(released)) as catalog:
        assert projected(catalog) == {WEAPON}
        original = released.stats_for_entities

        def altered(ids):
            values = deepcopy(original(ids))
            for row in values.get(WEAPON, ()):
                if row["stat_id"] != "light":
                    continue
                if change == "no_source":
                    row["source_refs"] = []
                elif change == "local":
                    row["source_refs"][0]["usage_restrictions"] = "local-full"
                elif change == "unregistered":
                    row["source_refs"][0]["revision"] = "other"
                else:
                    row.update({
                        "wrong_owner": {"entity_id": SHIELD}, "withdrawn": {"withdrawn": True},
                        "wrong_version": {"game_version": "2"}, "wrong_build": {"build_id": "other"},
                        "wrong_context": {"context": "pvp"}, "non_numeric": {"weight": False},
                        "upgraded": {"upgrade_level": 1}, "wrong_affinity": {"affinity": "cold"},
                        "unknown": {"weight": None},
                    }[change])
            return values

        with monkeypatch.context() as patch:
            if change == "revoked":
                patch.setattr(released, "verified_database_identity", None)
            elif change == "replaced":
                with ReadOnlyRepository.open_manifest(fixture.RELEASE_MANIFEST_PATH, public_only=True) as other:
                    patch.setattr(catalog, "repository", other)
                    assert not projected(catalog)
            else:
                patch.setattr(released, "stats_for_entities", altered)
            assert not projected(catalog)
        assert projected(catalog) == {WEAPON}


def test_release_revoked_during_read_and_recovery_are_visible_across_threads(released, monkeypatch):
    from threading import Event

    started, proceed = Event(), Event()
    original = released.stats_for_entities

    def blocked(ids):
        result = original(ids)
        started.set()
        assert proceed.wait(5)
        return result

    with closing(CatalogService(released)) as catalog, ThreadPoolExecutor(max_workers=2) as pool:
        with monkeypatch.context() as patch:
            patch.setattr(released, "stats_for_entities", blocked)
            future = pool.submit(catalog.eligible_entity_ids, QUERY)
            try:
                assert started.wait(2)
                patch.setattr(released, "verified_database_identity", None)
                assert not pool.submit(catalog.eligible_entity_ids, QUERY).result(3)
            finally:
                proceed.set()
            assert not future.result(3)
        assert pool.submit(catalog.eligible_entity_ids, QUERY).result(3) == {WEAPON}


def test_public_configuration_search_checks_stat_and_owner_after_projection(released, monkeypatch):
    request = SearchRequest("焰星短刃", numeric_conditions=(NumericPredicate(**LIGHT),), allow_local_descriptions=False)
    with SearchService(released) as search:
        assert search.search(request).ordered_result_ids == [WEAPON]
        with monkeypatch.context() as patch:
            patch.setattr(released, "entities_citing_any", lambda _: frozenset())
            assert not search.search(request).total
        assert search.search(request).ordered_result_ids == [WEAPON]


def _retained_request(service):
    from .test_search_retention import _payload

    request = SearchRequest("焰星短刃", numeric_conditions=(NumericPredicate(**LIGHT),),
                            limit_per_group=1, allow_local_descriptions=False, retain_results=True)
    first = service.search(request)
    result = first.groups[0].results[0]
    assert result.entity_id == WEAPON and result.matching_configurations[0]["values"]["weight"] == 5.25
    payload = _payload(2, 0)
    initial, second = payload["main"]
    row = replace(second.representative, entity_id=WEAPON, diagnostics={}, evidence_ids=())
    second = replace(second, display_name="焰星短刃", representative=row,
                     variants=(replace(second.variants[0], entity_id=WEAPON, candidate=row),))
    payload.update(main=(initial, second), template=first, version=service._results_version(),
                   configurations={WEAPON: tuple(result.matching_configurations)}, fingerprint=filter_hash(request))
    return replace(request, cursor=service.search_results.retain(**payload))


def test_public_retention_rechecks_selected_stat_and_owner_without_permanent_cache_poisoning(released, monkeypatch):
    with SearchService(released) as search:
        request = _retained_request(search)
        read = released.stats_for_entities

        def changed(ids):
            rows = deepcopy(read(ids))
            for row in rows[WEAPON]:
                if row["stat_id"] == "light":
                    row["weight"] = 12.0
            return rows

        for method, replacement in (("entities_citing_any", lambda _: frozenset()),
                                    ("stats_for_entities", changed), ("registered_fact_sources", lambda _: ())):
            with monkeypatch.context() as patch:
                patch.setattr(released, method, replacement)
                with pytest.raises(CursorMismatch):
                    search.search(request)
            assert search.search(request).ordered_result_ids == [WEAPON]


def test_permission_revoked_during_resumed_read_stops_before_return(released, monkeypatch):
    with SearchService(released) as search:
        request = _retained_request(search)
        read = released.get_entities_many
        with monkeypatch.context() as patch:
            def changed(ids):
                rows = read(ids)
                patch.setattr(released, "verified_database_identity", None)
                return rows

            patch.setattr(released, "get_entities_many", changed)
            with pytest.raises(CursorMismatch):
                search.search(request)
        assert search.search(request).ordered_result_ids == [WEAPON]


def test_public_measurements_verify_distinct_sources_in_batches_and_reject_duplicate_keys(released, monkeypatch):
    from elden_rag.application.search_public_stats import released_measurements

    light = next(row for row in released.stats_for_entities([WEAPON])[WEAPON] if row["stat_id"] == "light")
    rows = {}
    for n in range(16):
        owner = "fixture:owner-" + str(n)
        ref = dict(light["source_refs"][0], source_id="fixture:src-" + str(n))
        rows[owner] = [dict(light, entity_id=owner, stat_id="stat-" + str(n), source_refs=[ref])]
    calls = []

    def check(batch):
        calls.append(len(batch))
        return frozenset(owner for owner, refs in batch.items() if refs[0]["source_id"].endswith(owner.split("-")[-1]))

    monkeypatch.setattr(released, "stats_for_entities", lambda ids: rows)
    monkeypatch.setattr(released, "registered_fact_sources", lambda refs: refs)
    monkeypatch.setattr(released, "entities_citing_any", check)
    assert len(released_measurements(released, released.build_id, frozenset(rows))) == 16
    assert calls == [16]
    owner = next(iter(rows))
    rows[owner].append(dict(rows[owner][0], weight=18.0))
    assert owner not in released_measurements(released, released.build_id, frozenset(rows))


def _upper_limit(mode: str) -> SearchRequest:
    if mode == "legacy":
        return SearchRequest("焰星短刃", filters=StructuredFilters(stat_field="weight", stat_max=10),
                             allow_local_descriptions=False)
    return SearchRequest("焰星短刃", numeric_conditions=(NumericPredicate(**LIGHT),), allow_local_descriptions=False)


@pytest.mark.parametrize("mode", ["legacy", "conditions"])
def test_old_and_new_numeric_inputs_need_the_same_live_public_authority(released, monkeypatch, mode):
    request = _upper_limit(mode)
    with SearchService(released) as search:
        assert search.search(request).ordered_result_ids == [WEAPON]
        for key, value in (("entities_citing_any", lambda _: frozenset()), ("verified_database_identity", None)):
            with monkeypatch.context() as patch:
                patch.setattr(released, key, value)
                result = search.search(request)
                assert not result.total and not result.weak_total and not result.next_cursor
            assert search.search(request).ordered_result_ids == [WEAPON]


@pytest.mark.parametrize("mode", ["legacy", "conditions"])
def test_manual_bounds_cannot_turn_a_shared_local_reader_into_an_independent_release(released, mode):
    request = _upper_limit(mode)
    with ReadOnlyRepository.open_manifest(fixture.RELEASE_MANIFEST_PATH) as repository, SearchService(repository) as search:
        assert repository.public_only is False
        local = replace(request, allow_local_descriptions=True)
        assert search.search(local).ordered_result_ids == [WEAPON]
        public = search.search(request)
        assert not public.total and not public.weak_total and not public.next_cursor
        assert search.search(local).ordered_result_ids == [WEAPON]


@pytest.mark.parametrize("mode", ["legacy", "conditions"])
def test_category_numeric_search_requires_visible_rows_even_without_a_named_subject(released, monkeypatch, mode):
    request = replace(_upper_limit(mode), query="武器", entity_types=("weapon",))
    with SearchService(released) as search:
        assert search.search(request).ordered_result_ids == [WEAPON]
        with monkeypatch.context() as patch:
            patch.setattr(released, "registered_fact_sources", lambda _: ())
            assert not search.search(request).total
        assert search.search(request).ordered_result_ids == [WEAPON]


@pytest.mark.parametrize("mode", ["legacy", "conditions"])
def test_valid_member_does_not_carry_a_withdrawn_sibling_stat_into_public_evidence(released, monkeypatch, mode):
    request = _upper_limit(mode)
    if mode == "legacy":
        request = replace(request, filters=replace(request.filters, stat_max=13))
    else:
        request = replace(request, numeric_conditions=(NumericPredicate("weight", "lt", 13),))
    read = released.stats_for_entities

    def revoked(ids):
        rows = deepcopy(read(ids))
        for record in rows.get(WEAPON, ()):
            if record["stat_id"] != "light":
                record["withdrawn"] = True
        return rows

    with SearchService(released) as search:
        with monkeypatch.context() as patch:
            patch.setattr(released, "stats_for_entities", revoked)
            result = search.search(request)
            assert result.ordered_result_ids == [WEAPON]
            hit = result.groups[0].results[0]
            assert {row["stat_id"] for row in hit.matching_configurations} == {"light"}
            assert {item.evidence_id for item in hit.evidence if item.evidence_type == "stat"} <= {"light"}
            assert not any({"private-mode", "heavy"}.intersection(row.get("evidence_ids", ())) for row in hit.variants)
        restored = search.search(request).groups[0].results[0]
        assert "heavy" in {row["stat_id"] for row in restored.matching_configurations}
