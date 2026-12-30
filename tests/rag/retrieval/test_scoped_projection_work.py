"""Small owner sets must not expand to the complete numeric or route projection."""
from types import SimpleNamespace

import pytest

from elden_rag.retrieval import SearchRequest
from elden_rag.retrieval.bm25 import BM25Retriever
from elden_rag.retrieval.conditions import parse_conditions
from elden_rag.retrieval.exact import ExactRetriever
from elden_rag.retrieval.fuzzy import FuzzyAliasIndex
from elden_rag.retrieval.structured import StructuredRetriever


class _Rows:
    def __init__(self, rows):
        self.rows = rows
        self.reads = 0

    def __len__(self):
        return len(self.rows)

    def __getitem__(self, index):
        row = self.rows[index]
        self.reads += 1
        return row


@pytest.fixture
def projection():
    owners = [dict(entity_id=f"t{i}", entity_type="weapon", name_zh=f"纸鸢{i}", is_dlc=i % 2)
              for i in range(96)]
    stats = [
        dict(entity_id=f"t{i}", stat_id=f"s{i}-{j}", context="shared" if j < 3 else "pvp",
             weight=(8, 3, 3, 2)[j], requirements={"strength": (8, 20, 14, 10)[j]},
             status_buildup={"bleed": (0, 4, 0, 0)[j]}, affinity="standard", upgrade_level=j)
        for j in range(4) for i in reversed(range(96))
    ]
    routes = [dict(entity_id=f"t{i}", acquisition_id=f"r{i}", acquisition_type="pickup")
              for i in reversed(range(96))]
    repo = SimpleNamespace(build_id="projection", public_only=False, iter_entities=lambda: owners,
                           iter_facts=lambda: (), iter_alias_records=lambda: (),
                           iter_acquisitions=lambda: routes, iter_stats=lambda: stats)
    channel = StructuredRetriever(repo, use_prepared=False)
    channel._stats = _Rows(channel._stats)
    channel._acquisitions = _Rows(channel._acquisitions)
    return channel


@pytest.mark.parametrize("members, scope", [
    ((), "all"), ((5,), "all"), ((2, 5, 87), "all"), ((2, 5, 87), "dlc"),
    ((2, 5, 87), "base"), ((999,), "all"), (tuple(range(96)), "all"), (None, "all"),
])
def test_only_requested_postings_in_original_source_order(projection, members, scope):
    query = "重量不超过4且力量需求不超过16的武器"
    allowed = None if members is None else frozenset(f"t{i}" for i in members)
    request = SearchRequest(query, allowed_entity_ids=allowed, content_scope=scope)
    expected = [i for i in reversed(range(96)) if (members is None or i in members)
                and (scope == "all" or bool(i % 2) == (scope == "dlc"))]
    assert projection.eligible_entity_ids(request) == {f"t{i}" for i in expected}
    matches = projection.matching_configurations(request, parse_conditions(query).branches)
    assert [(key, row["stat_id"], row["branches"]) for key, rows in matches.items() for row in rows] == [
        (f"t{i}", f"s{i}-2", [0]) for i in expected
    ]
    routes = projection.matching_acquisition_ids(request, lambda row: row["acquisition_type"] == "pickup")
    assert list(routes.items()) == [(f"t{i}", {f"r{i}"}) for i in expected]
    found = sum(members is None or i in members for i in range(96))
    assert projection._stats.reads <= found * 4
    assert projection._acquisitions.reads <= found


def test_scoped_repair_moves_owner_then_hides_and_recovers(projection):
    def routes(owner):
        request = SearchRequest("港口", allowed_entity_ids=frozenset({owner}))
        return projection.matching_acquisition_ids(request, lambda row: True)

    repairs = SimpleNamespace(replacements={"r1": "moved"}, merchant_updates={}, method_updates={},
                              withheld_merchant_places={}, withheld_pickups={},
                              project=lambda row: dict(row, acquisition_id="moved", entity_id="t2"))
    repo = projection.repository
    repo.acquisition_visibility = repairs, {"r1"}
    assert routes("t1") == {}
    assert routes("t2") == {"t2": {"r2", "moved"}}
    repo.acquisition_visibility = repairs, {"r1", "moved"}
    assert routes("t2") == {"t2": {"r2"}}
    repo.acquisition_visibility = None, set()
    assert routes("t1") == {"t1": {"r1"}}
    assert routes("t2") == {"t2": {"r2"}}


def test_negation_does_not_borrow_a_zero_from_another_form_or_owner(projection):
    request = SearchRequest("重量小于5且不带出血的直剑", allowed_entity_ids=frozenset({"t3", "t6"}))
    branches = parse_conditions(request.query).branches
    for row in projection._stats.rows:
        if row["entity_id"] == "t3" and row["upgrade_level"] == 2:
            row["status_buildup"] = {"bleed": False}
    matches = projection.matching_configurations(request, branches)
    assert list(matches) == ["t6"]
    assert [row["stat_id"] for row in matches["t6"]] == ["s6-2"]


def test_explicit_empty_scope_never_looks_up_aliases_or_hydrates_members():
    reads = []
    repo = SimpleNamespace(iter_alias_records=lambda: (),
                           find_alias_matches=lambda *a, **kw: reads.append("alias") or (),
                           search_chunks_fts=lambda *a, **kw: reads.append("fts") or (),
                           get_entities_many=lambda keys: reads.append(tuple(keys)) or {})
    exact = ExactRetriever(repo)
    fuzzy = FuzzyAliasIndex(repo, exact.fuzzy_config)
    request = SearchRequest("不存在的标题", allowed_entity_ids=frozenset())
    exact._fuzzy_diagnostics["candidate_count"] = fuzzy.last_diagnostics["candidate_count"] = 7
    assert exact.retrieve(request) == fuzzy.find(request) == ()
    assert exact.fuzzy_diagnostics["candidate_count"] == fuzzy.last_diagnostics["candidate_count"] == 0
    assert fuzzy.find(SearchRequest("另一个标题")) == ()
    assert BM25Retriever(repo).retrieve(request) == ()
    assert reads == []


def test_empty_structured_scope_does_not_inspect_any_projection(projection, monkeypatch):
    def fail(*args, **kwargs):
        pytest.fail("no rows belong to an empty owner set")

    monkeypatch.setattr(projection, "_candidate_rows", fail)
    request = SearchRequest("港口", allowed_entity_ids=frozenset())
    assert projection.retrieve(request) == ()
