from types import SimpleNamespace

import pytest

from elden_rag.application.related_candidates import formal_relation_candidates, quest_projection_candidates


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
