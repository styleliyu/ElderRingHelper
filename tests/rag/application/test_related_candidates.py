from contextlib import closing
import sqlite3
from types import SimpleNamespace

import pytest

from elden_rag.application.related_candidates import formal_relation_candidates, quest_projection_candidates
from elden_rag.application.search_channels import _coverage_requests
from elden_rag.retrieval.base import SearchRequest
from elden_rag.retrieval.planner import QueryPlanner
from elden_rag.storage.detail_repository import DetailReadOnlyRepository


def relation(key, target, *, inferred=False, note=None):
    return {
        "relationship_id": key, "source_entity_id": "a", "target_entity_id": target,
        "certainty": "high" if inferred else "confirmed",
        "assertion_type": "plot_inference" if inferred else "direct_fact",
        "inference_note": note,
    }


class Repository:
    public_only = False

    def get_entity(self, eid):
        return {"entity_type": "location" if eid == "c" else "character"}

    def find_entities_by_alias(self, keyword, *, limit):
        return [{"entity_id": key} for key in keyword]

    def iter_alias_records(self):
        return iter([{"entity_id": "a", "normalized_alias": "first"}])

    def relations_for_entity(self, entity_id, *, limit):
        rows = (relation("ab", "b"), relation("ac", "c"),
                relation("noted", "b", inferred=True, note="review"),
                relation("unverified", "b", inferred=True))
        return [row for row in rows if entity_id in (row["source_entity_id"], row["target_entity_id"])]


@pytest.mark.parametrize(("kwargs", "expected"), [
    ({"anchor_ids": ("a",)}, ["ab", "ab", "ac", "ac", "noted", "noted"]),
    ({"endpoint_ids": ("a", "b")}, ["ab", "ab"]),
    ({"endpoint_ids": ("b", "c")}, []),
    ({"anchor_ids": ("a", "c"), "entity_types": ("location",)}, ["ac"]),
    ({"query": "First", "anchor_ids": ("b",)}, ["ab", "ab", "noted", "noted"]),
])
def test_relations_bind_both_endpoints_and_require_support_for_inferences(kwargs, expected):
    candidates = formal_relation_candidates(Repository(), "build", (), **kwargs)
    assert [c.evidence_ids[0] for c in candidates] == expected
    assert all(c.build_id == "build" and c.diagnostics["confirmed_relation"] == (c.evidence_ids != ("noted",))
               for c in candidates)


def test_overlapping_aliases_do_not_create_extra_relation_endpoints():
    candidates = formal_relation_candidates(Repository(), "build", ("ab", "b", "c"))
    assert [c.entity_id for c in candidates] == ["a", "c"]


def test_quest_projection_ignores_empty_and_unrelated_rows_and_orders_ties():
    repo = Repository()
    plan = SimpleNamespace(
        request=object(), keywords=("First", "SECOND"), entity_types=(), diagnostics={}, content_scope="all",
    )

    def search(terms, *, scope, limit):
        assert terms == ("first", "second")
        assert scope == "all" and limit == 4
        return [None, {}, {"entity_id": "x", "quest_id": "bad", "search_text": "third"},
                *[{"entity_id": key, "quest_id": "fixture", "search_text": text}
                  for key, text in (("c", "first"), ("b", "second First"), ("a", "First"))]]

    repo.search_quest_projection = search
    result = quest_projection_candidates(plan, repository=repo, build_id="build", limit=4)
    assert [item.entity_id for item in result] == ["b", "a", "c"]
    assert result[0].diagnostics["all_terms"] and not result[1].diagnostics["all_terms"]


@pytest.mark.parametrize("local", [False, True])
def test_coverage_passes_keep_request_visibility(local):
    plan = QueryPlanner().plan(SearchRequest("黑刀 刺客", allow_local_descriptions=local))
    assert plan.request.allow_local_descriptions is local
    passes = _coverage_requests(plan)
    assert len(passes) >= 2
    assert all(request.allow_local_descriptions is local for request in passes)


def test_restricted_quest_documents_cannot_consume_public_candidate_budget():
    with closing(sqlite3.connect(":memory:")) as db:
        db.row_factory = sqlite3.Row
        db.execute("""CREATE TABLE quest_search_documents (
            build_id, quest_id, stage_id, entity_id, scope, search_text, visibility,
            projection_fields_json, evidence_levels_json, source_labels_json
        )""")
        db.executemany(
            "INSERT INTO quest_search_documents VALUES ('detail', ?, NULL, ?, 'base_game', "
            "'圣人桥', ?, '[]', '[]', '[]')",
            (("a", "restricted", "local_only"), ("b", "allowed", "public_only")),
        )
        repo = object.__new__(DetailReadOnlyRepository)
        repo._connection = db
        repo._current_manifest = {"active_build_id": "detail"}
        repo.public_only = False
        planner = QueryPlanner()

        def first(*, local=True, public_index=False):
            plan = planner.plan(SearchRequest("圣人桥", allow_local_descriptions=local))
            hit, = quest_projection_candidates(
                plan, repository=repo, build_id="search", limit=1, public_only=public_index,
            )
            return hit.entity_id, hit.diagnostics["quest_visibility"]

        assert first() == ("restricted", "local_only")
        assert first(local=False) == ("allowed", "public_only")
        assert first(public_index=True) == ("allowed", "public_only")
        assert first() == ("restricted", "local_only")
        repo.public_only = True
        assert first() == ("allowed", "public_only")


@pytest.mark.parametrize("visibility", ["local_only", None, "unverified"])
def test_public_quest_projection_requires_explicit_public_rows(visibility):
    row = {"entity_id": "x", "quest_id": "q", "search_text": "桥", "visibility": visibility}
    repo = Repository()
    plan = QueryPlanner().plan(SearchRequest("桥", allow_local_descriptions=False))
    repo.search_quest_projection = lambda terms, **kwargs: [row]
    assert not quest_projection_candidates(plan, repository=repo, build_id="build", limit=1)
    repo.search_quest_projection = lambda terms, *, limit: [{**row, "visibility": "public_only"}]
    assert not quest_projection_candidates(plan, repository=repo, build_id="build", limit=1)
