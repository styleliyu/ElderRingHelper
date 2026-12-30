"""A page is a continuation of the same ranked members and request."""
import base64
from dataclasses import replace
import json

import pytest

from elden_rag.application.search_results import SearchResults
from elden_rag.retrieval import SearchRequest
from elden_rag.retrieval.pagination import (
    CursorError, CursorMismatch, decode_cursor, encode_cursor, filter_hash, paginate_groups,
)

from .test_search_retention import _payload


def test_distinct_mapping_keys_and_semantic_expansions_bind_even_two_character_values():
    assert filter_hash({"subject": "青霜"}) != filter_hash({"target": "青霜"})
    assert filter_hash({"values": {"price": [1, 2]}}) != filter_hash({"values": {"weight": [1, 2]}})
    request = SearchRequest("青霜", semantic_queries=("寒气",))
    assert filter_hash(request) != filter_hash(replace(request, semantic_queries=("炎热",)))
    assert filter_hash(request) == filter_hash(replace(request, include_configuration_sources=False, cursor="abc"))
    weight = replace(request.filters, stat_field="weight", stat_max=4)
    assert filter_hash(replace(request, filters=weight)) != filter_hash(
        replace(request, filters=replace(weight, _named_shared_weight=True))
    )


@pytest.mark.parametrize("field", ["allow_local_descriptions", "include_configuration_sources", "retain_results"])
@pytest.mark.parametrize("value", ["false", 1, None])
def test_projection_and_reader_switches_cannot_be_enabled_by_coercion(field, value):
    with pytest.raises(TypeError):
        SearchRequest("词条", **{field: value})


@pytest.mark.parametrize(("key", "bad"), [
    ("position", True), ("position", 1.75), ("position", "2"), ("build_id", None), ("filter_hash", 1),
    ("group", []), ("last_key", "xy"), ("positions", []), ("positions", {"weak": False}),
    ("positions", {"main": -1}), ("positions", {"main": 1.1}), ("positions", {"main": "1"}),
])
def test_invalid_cursor_values_cannot_be_coerced_into_a_page(key, bad):
    data = decode_cursor(encode_cursor(build_id="live", filter_hash="scope")).as_dict()
    data[key] = bad
    token = base64.urlsafe_b64encode(json.dumps(data).encode()).decode()
    with pytest.raises(CursorError):
        decode_cursor(token)


@pytest.mark.parametrize("change", ["remove", "replace", "reorder", "move", "variant", "depth", "group", "offset"])
def test_group_cursor_detects_changes_even_when_the_previous_boundary_is_still_present(change):
    groups = {"main": [{"entity_id": c, "sort_key": [i], "variant_entity_ids": [c]} for i, c in enumerate("abcd")],
              "weak": [{"entity_id": "w", "sort_key": [0]}]}
    args = dict(build_id="r", filter_hash="query", limit_per_group=2)
    token = paginate_groups(groups, **args).next_cursor
    same = paginate_groups({k: list(reversed(v)) for k, v in groups.items()}, cursor=token, **args)
    assert [row["entity_id"] for row in same.groups["main"].items] == ["c", "d"]
    assert not same.groups["weak"].items
    if change == "remove":
        groups["main"].pop(0)
    elif change == "replace":
        groups["main"][0]["entity_id"] = "other"
    elif change == "reorder":
        groups["main"][-1]["sort_key"] = [-1]
    elif change == "move":
        groups["weak"].append(groups["main"].pop(-1))
    elif change == "variant":
        groups["main"][2]["variant_entity_ids"].append("outside")
    elif change == "depth":
        args["limit_per_group"] = 1
    elif change == "group":
        groups["third"] = []
    else:
        token = encode_cursor(replace(decode_cursor(token), positions=(("main", 1), ("weak", 1))))
    with pytest.raises(CursorMismatch):
        paginate_groups(groups, cursor=token, **args)


@pytest.mark.parametrize("positions", [
    (("main", 1),), (("unknown", 1), ("weak", 1)), (("main", 0), ("weak", 1)),
    (("main", 1), ("weak", 0)), (("main", 0), ("weak", 0)), (("main", 3), ("weak", 2)),
])
def test_retained_offsets_must_describe_one_nonterminal_page(positions):
    store = SearchResults()
    payload = _payload(3, 2)
    cursor = decode_cursor(store.retain(**payload))
    token = encode_cursor(replace(cursor, positions=positions))
    with pytest.raises(CursorMismatch):
        store.page(token, version=payload["version"], fingerprint=payload["fingerprint"], limit=1)


def test_retained_references_do_not_follow_mutations_to_external_payloads():
    store = SearchResults()
    payload = _payload(3, 2)
    token = store.retain(**payload)
    payload["configurations"]["weak-0-0"][0]["values"].clear()
    payload["main"][1].representative.diagnostics["channel_diagnostics"]["exact"][0]["quest_source_refs"].clear()
    entry, main, weak, next_cursor = store.page(
        token, version=payload["version"], fingerprint=payload["fingerprint"], limit=1,
    )
    assert entry.configurations["weak-0-0"][0]["values"] == [2.5, 1]
    assert main[0].representative.diagnostics["channel_diagnostics"]["exact"][0]["quest_source_refs"]
    assert weak[0].entity_id == "weak-1-0"
    _, main, weak, done = store.page(next_cursor, version=payload["version"], fingerprint=payload["fingerprint"], limit=1)
    assert main[0].entity_id == "main-2-0" and not weak and done is None
