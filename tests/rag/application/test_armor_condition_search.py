"""Armor facets share the catalogue's slot facts and narrow existing entity scopes."""
from __future__ import annotations

from concurrent.futures import ThreadPoolExecutor
from contextlib import closing
from dataclasses import replace
import json
import sqlite3
import threading
from types import SimpleNamespace
from unittest.mock import Mock

import pytest

from elden_rag.application.search_planning import prepare_query
from elden_rag.application.search_timing import SearchTiming
from elden_rag.interfaces.search_routes import SearchBody
from elden_rag.retrieval import QueryPlanner, SearchRequest
from elden_rag.retrieval.pagination import filter_hash
from elden_rag.retrieval.structured import StructuredRetriever
from elden_rag.storage.detail_repository import DetailReadOnlyRepository
from elden_rag.storage.repository import RepositoryVersionError


def _prepare(request, detail):
    structured = object.__new__(StructuredRetriever)
    weights = {"helm": 3, "gloves": 2, "heavy": 9, "hidden": 1, "unknown": 1, "boot": 3}
    structured._entities = {key: {"entity_type": "armor"} for key in weights}
    structured._stats = tuple({"entity_id": key, "stat_id": "stat-" + key, "weight": weight, "context": "shared"}
                              for key, weight in weights.items())
    structured._row_indexes = {"stats": structured._build_row_index(structured._stats)}
    return prepare_query(request, planner=QueryPlanner(), detail=detail, retrievers={"structured": structured},
                         player_results_enabled=False, timing=SearchTiming(False))


def test_automatic_slots_intersect_manual_union_before_weight_and_existing_catalog_scope():
    request = SearchBody.model_validate({"query": "头盔或手套，重量低于5",
                                         "catalog_filters": {"armor_slots": ["head", "legs"]}}).to_domain()
    assert request.manual_armor_slots == ("head", "legs")
    request = replace(request, allowed_entity_ids=frozenset({"helm", "heavy", "boot", "unknown"}))
    lookup = Mock(return_value=frozenset({"helm", "hidden", "heavy"}))
    prepared = _prepare(request, SimpleNamespace(eligible_armor_slots=lookup))
    lookup.assert_called_once_with(["head"])
    assert not prepared.stopped and prepared.condition_only
    assert prepared.conditions["armor_slots"] == ["head", "arms"]
    assert prepared.plan.request.manual_armor_slots == request.manual_armor_slots
    assert prepared.plan.request.allowed_entity_ids == {"helm"}
    assert prepared.configurations.rows["helm"][0]["stat_id"] == "stat-helm"
    assert filter_hash(request) != filter_hash(replace(request, manual_armor_slots=("arms",)))
    assert filter_hash(request) == filter_hash(replace(request, manual_armor_slots=("legs", "head")))


def test_disjoint_manual_slots_stop_before_lookup_and_cancellation_keeps_manual_scope():
    request = SearchRequest("Helmets weighing under 5", manual_armor_slots=("legs",),
                            allowed_entity_ids=frozenset({"boot"}))
    lookup = Mock()
    detail = SimpleNamespace(eligible_armor_slots=lookup)
    blocked = _prepare(request, detail)
    assert blocked.stopped == "conditions" and blocked.plan.is_ambiguous
    assert "冲突" in "".join(blocked.conditions["issues"])
    revoked = _prepare(replace(request, ignored_conditions=("type",)), detail)
    assert not revoked.stopped and not revoked.conditions["armor_slots"]
    assert revoked.plan.request.allowed_entity_ids == {"boot"}
    lookup.assert_not_called()


@pytest.mark.parametrize("detail", [None, SimpleNamespace(eligible_armor_slots=lambda _: None)])
def test_missing_slot_data_cannot_fall_back_to_all_armor(detail):
    result = _prepare(SearchRequest("重量低于5的护腿"), detail)
    assert result.stopped == "conditions" and result.plan.is_ambiguous
    assert "部位" in "".join(result.conditions["issues"])


def test_unfiltered_or_disabled_search_does_not_read_slot_index():
    lookup = Mock()
    detail = SimpleNamespace(eligible_armor_slots=lookup)
    for request in (SearchRequest("头盔"), SearchRequest("重量低于5的头盔", automatic_conditions=False)):
        prepared = _prepare(request, detail)
        assert not prepared.stopped and not prepared.plan.request.allowed_entity_ids
    lookup.assert_not_called()


def test_slot_index_uses_only_true_flags_and_reads_each_mount_once():
    for build, expected in (("one", {"helm", "both"}), ("two", {"other"}), ("empty", None)):
        with closing(sqlite3.connect(":memory:", check_same_thread=False)) as db:
            db.execute("CREATE TABLE detail_records(build_id,entity_id,detail_kind,base_json)")
            for version, key, kind, slots in (
                ("one", "helm", "armor", {"head": True, "body": False}),
                ("one", "both", "armor", {"head": True, "arms": True}),
                ("one", "both", "armor", {"arms": True}),
                ("one", "weapon", "weapon", {"head": True}),
                ("one", "numeric", "armor", {"head": 1}),
                ("one", "string", "armor", {"arms": "true"}),
                ("one", "unknown", "armor", {"tail": True}),
                ("two", "other", "armor", {"arms": True}),
                ("empty", "bad", "armor", {"body": False}),
            ):
                db.execute("INSERT INTO detail_records VALUES(?,?,?,?)",
                           (version, key, kind, json.dumps({"slots": slots})))
            detail = object.__new__(DetailReadOnlyRepository)
            detail._connection = db
            detail._current_manifest = {"active_build_id": build}
            detail._conn_lock = threading.Lock()
            detail._conn_tls = threading.local()
            detail._serving_reads = None
            detail._closed = False
            detail._extra_connections = []
            queries: list[str] = []
            db.set_trace_callback(queries.append)
            detail.public_only = True
            assert detail.eligible_armor_slots(["head"]) is None
            assert not queries
            detail.public_only = False
            with ThreadPoolExecutor(max_workers=2) as pool:
                assert all(ids == expected for ids in pool.map(detail.eligible_armor_slots, [["head", "arms"]] * 4))
            if build == "one":
                assert detail.eligible_armor_slots(["arms"]) == {"both"}
                assert detail.eligible_armor_slots(["legs"]) == frozenset()
            assert len(queries) == 1
            detail.close()
            with pytest.raises(RepositoryVersionError):
                detail.eligible_armor_slots(["head"])
