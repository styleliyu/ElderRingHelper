"""A shared catalogue must behave as if unreleased text-derived tags were absent."""
from __future__ import annotations

from contextlib import contextmanager, closing
from dataclasses import replace
from types import SimpleNamespace

import pytest
from fastapi import FastAPI, Request, Response

from elden_rag.application import KnowledgeFacade, SearchService
from elden_rag.application.catalog import CatalogService
from elden_rag.domain.scope import compute_scope_capability
from elden_rag.interfaces.player_search import PlayerSearchResponse
from elden_rag.interfaces.search_routes import SearchBody, install_search_route
from elden_rag.retrieval import QueryPlanner, SearchRequest, StructuredFilters, StructuredRetriever
from elden_rag.retrieval.exact import ExactRetriever
from elden_rag.retrieval.mention import MentionResolver
from elden_rag.retrieval.pagination import CursorMismatch


BOOST = {"theme": "fire", "relation": "fire_boosting_equipment"}
DAMAGE = {"theme": "fire", "relation": "actual_fire_damage"}
PRIVATE = "紫杉脉冲"
RING = "er:accessory:900001"
BLADE = "er:weapon:900002"
LAMP = "er:weapon:900003"


class Rows:
    build_id = "theme-fixture"
    manifest = {"active_build_id": build_id, "dataset_id": "eldenring"}
    public_only = verified_public_release = False

    def __init__(self, hidden=True):
        self.entities = {
            eid: dict(entity_id=eid, build_id=self.build_id, name_zh=name, name_en=en,
                      entity_type=kind, is_dlc=0, description=None)
            for eid, name, en, kind in (
                (RING, "雾港护符", "Mist Harbour Charm", "talisman"),
                (BLADE, "夜巡刃", "Night Blade", "weapon"),
                (LAMP, "灯塔烛台", "Magma Lamp", "weapon"),
            )
        }
        self.stats = [dict(entity_id=eid, stat_id="stat:" + eid, weight=1.5 + i, context="shared",
                           damage_types={"fire": 30} if i else {}) for i, eid in enumerate(self.entities)]
        self.facts = [
            dict(fact_id="power:" + eid, entity_id=eid, basis="structured_mechanism", **DAMAGE, subtype=sub,
                 evidence="attackBaseFire=30", fact_type="theme_tag", include_in_build=1)
            for eid, sub in ((BLADE, "fire"), (LAMP, "magma"))
        ]
        if hidden:
            self.facts.extend(
                dict(fact_id="hidden:" + eid, entity_id=eid, basis="game_text", **BOOST, subtype="fire",
                     evidence=PRIVATE, fact_type="theme_tag", include_in_build=1)
                for eid in (RING, BLADE)
            )

    def iter_entities(self):
        return self.entities.values()

    def iter_facts(self):
        return self.facts

    def iter_stats(self):
        return self.stats

    def iter_acquisitions(self):
        return ()

    def iter_alias_records(self):
        return ()

    def get_entity(self, eid):
        return self.entities.get(eid)

    def get_entities_many(self, ids):
        return {eid: self.entities[eid] for eid in ids if eid in self.entities}

    def find_alias_matches(self, query, **kwargs):
        return tuple(dict(entity_id=eid, entity=row, alias_type=k, alias=row[k])
                     for eid, row in self.entities.items() for k in ("name_zh", "name_en")
                     if row[k] and query == row[k].lower())

    def chunks_for_entity(self, *args, **kwargs):
        return ()

    def find_entities_by_alias(self, query, **kwargs):
        return tuple(row["entity"] for row in self.find_alias_matches(query, **kwargs))

    def relations_for_entity(self, *args, **kwargs):
        return ()

    def get_evidence_many(self, ids):
        return {r[key]: dict(r, evidence_type=kind, evidence_id=r[key], build_id=self.build_id)
                for rows, key, kind in ((self.facts, "fact_id", "fact"), (self.stats, "stat_id", "stat"))
                for r in rows if r[key] in ids}

    def get_evidence(self, evidence_id):
        return self.get_evidence_many([evidence_id]).get(evidence_id)


@contextmanager
def mounted(repo, dataset="eldenring"):
    with (SearchService(repo, defer_retrieval=True) as service,
          closing(CatalogService(repo, use_prepared=False)) as catalog):
        service.serving_dataset_id = dataset
        service.planner = QueryPlanner(mention_resolver=MentionResolver(entities=repo.entities))
        exact = ExactRetriever(repo)
        exact.fuzzy_config = replace(exact.fuzzy_config, enabled=False)
        service.retrievers = {"exact": exact, "structured": StructuredRetriever(repo, use_prepared=False),
                              "bm25": SimpleNamespace(retrieve=lambda *a, **kw: ())}
        app = FastAPI()
        state = app.state
        state.dataset_id = dataset
        state.scope_capability = compute_scope_capability(total=len(repo.entities), base_count=len(repo.entities), dlc_count=0)
        state.search_service = service
        state.knowledge_facade = KnowledgeFacade(service)
        state.catalog_service = catalog
        state.detail_enabled = False
        state.detail_projection_service = None
        state.entry_images = None
        state.ui_config = SimpleNamespace(quest_player_enabled=False)
        install_search_route(app, lambda: state.knowledge_facade, {})
        endpoint = next(route.endpoint for route in app.routes if route.path == "/v1/search")

        def search(query, public=True, **options):
            headers = [(b"host", b"127.0.0.1")]
            if public:
                headers.append((b"x-forwarded-for", b"192.0.2.7"))
            req = Request(dict(type="http", app=app, path="/v1/search", method="POST", query_string=b"",
                               scheme="http", client=("127.0.0.1", 1), server=("127.0.0.1", 80), headers=headers))
            out = Response()
            result = endpoint(req, SearchBody(query=query, **options), out, view="full" if public else "player")
            assert isinstance(result, PlayerSearchResponse)
            if public:
                assert PRIVATE not in result.model_dump_json(exclude={"query_conditions"})
                assert "hidden:" not in result.model_dump_json()
            return result

        yield search, service


def ids(answer):
    return [r.entity_id for group in answer.groups for r in group.results] + [r.entity_id for r in answer.weak_results]


def test_no_hidden_postings_or_score_bonus_even_when_another_record_survives():
    repo = Rows()
    index = StructuredRetriever(repo, use_prepared=False)
    clean = StructuredRetriever(Rows(False), use_prepared=False)
    for query in ("火焰", "提升火属性攻击力", PRIVATE, "雾港护符", "夜巡刃"):
        req = SearchRequest(query, allow_local_descriptions=False)
        assert index._candidate_rows(req) == clean._candidate_rows(req)
        assert index.retrieve(req) == clean.retrieve(req)
        assert index.retrieve(replace(req, limit=1)) == clean.retrieve(replace(req, limit=1))
    request = SearchRequest(PRIVATE, filters=StructuredFilters(**BOOST))
    assert index.matching_theme_facts(request, RING)
    assert not index.matching_theme_facts(replace(request, allow_local_descriptions=False), RING)
    assert index.matching_theme_facts(request, RING)
    repo.public_only = True
    assert not index.matching_theme_facts(request, RING)
    repo.verified_public_release = True
    assert index.matching_theme_facts(replace(request, allow_local_descriptions=False), RING)


def test_a_visible_title_is_independent_of_a_tag_and_is_not_a_relation_filter():
    repo = Rows()
    title = "提升火属性攻击力的旧卷"
    repo.entities[RING]["name_zh"] = title
    repo.facts[-2]["evidence"] = "提升火属性攻击力"
    with mounted(repo) as (ask, _):
        assert RING in ids(ask(title))
        assert RING in ids(ask(title, require_all_terms=True))
        assert RING not in ids(ask(title, filters=BOOST))
        assert RING not in ids(ask(title, filters=BOOST, require_all_terms=True))


def test_public_named_automatic_numeric_and_relaxed_facets_match_an_index_without_text():
    numeric = {"numeric_conditions": [{"field": "weight", "operator": "lt", "value": 2}]}
    with mounted(Rows()) as (ask, _), mounted(Rows(False)) as (clean, _):
        for query, kwargs in [
            ("雾港护符", {"filters": BOOST}),
            ("Mist Harbour Charm", {"filters": BOOST, "automatic_conditions": False}),
            ("雾港护符", {"filters": BOOST, "catalog_filters": numeric}),
            ("雾港护符", {"filters": {**BOOST, "stat_field": "weight", "stat_max": 2}}),
            ("雾港护符", {"filters": {"relation": "fire_boosting_equipment"}}),
            ("雾港护符的共享重量小于2", {"filters": BOOST}),
            ("提升火属性攻击力", {}),
            ("提升火属性攻击力", {"catalog_filters": numeric}),
            ("火焰能力", {}),
            ("提升火属性攻击力", {"entity_types": ["talisman"]}),
            (PRIVATE, {}),
            ("火焰", {"filters": {"theme": "fire", "relation": "fire_buff"}}),
        ]:
            actual = ask(query, **kwargs, include_facets=True)
            assert not ids(actual)
            assert actual.facet_scope == "strong_matches"
            assert actual.model_dump() == clean(query, **kwargs, include_facets=True).model_dump()
        assert RING in ids(ask("雾港护符", catalog_filters=numeric))
        assert RING in ids(ask("Mist Harbour Charm"))
        assert RING in ids(ask("雾港护符", require_all_terms=True))
        assert BLADE in ids(ask("夜巡刃", filters={"subtype": "weapon"}))
        assert BLADE in ids(ask("夜巡刃", filters={**DAMAGE, "subtype": "weapon"}))
        assert set(ids(ask("造成火焰伤害"))) == {BLADE, LAMP}
        assert RING in ids(ask("雾港护符", filters=BOOST, public=False))
        assert not ids(ask("雾港护符", filters=BOOST))


@pytest.mark.parametrize("retain", [False, True])
def test_order_counts_and_both_cursor_modes_are_scoped(retain):
    repo = Rows()
    with mounted(repo) as (ask, service), mounted(Rows(False)) as (clean, _):
        opts = dict(filters={"theme": "fire"}, limit_per_group=1, retain_results=retain, include_facets=True)
        left = ask("火焰", **opts)
        right = clean("火焰", **opts)
        assert left.next_cursor and right.next_cursor
        assert left.model_dump(exclude={"next_cursor"}) == right.model_dump(exclude={"next_cursor"})
        following = ask("火焰", **opts, cursor=left.next_cursor)
        assert following.model_dump() == clean("火焰", **opts, cursor=right.next_cursor).model_dump()
        assert set(ids(left) + ids(following)) == {BLADE, LAMP}
        repo.public_only = True
        repo.verified_public_release = True
        request = SearchRequest("火焰", filters=StructuredFilters(theme="fire"), allow_local_descriptions=False,
                                retain_results=retain, limit_per_group=1)
        released = service.search(request)
        assert RING in released._strong_entity_ids and released.next_cursor
        repo.verified_public_release = False
        with pytest.raises(CursorMismatch):
            service.search(replace(request, cursor=released.next_cursor))
        assert RING not in service.search(request)._strong_entity_ids


def test_parameter_damage_survives_but_a_description_only_subtype_does_not():
    rows = Rows()
    rows.facts[0]["subtype"] = "magma"
    index = StructuredRetriever(rows, use_prepared=False)
    damage = StructuredFilters(**DAMAGE)
    subtype = replace(damage, subtype="magma")
    local = SearchRequest("熔岩", filters=subtype)
    public = replace(local, allow_local_descriptions=False)
    assert index.eligible_theme_entities(local, subtype) == {BLADE, LAMP}
    assert index.eligible_theme_entities(public, damage) == {BLADE, LAMP}
    assert index.eligible_theme_entities(public, subtype) == {LAMP}
    assert not index.matching_theme_facts(public, BLADE)
    assert index.matching_theme_facts(public, LAMP)
