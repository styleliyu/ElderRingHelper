"""The retained cursor budget and result order are independent of JSON batching."""
from concurrent.futures import ThreadPoolExecutor
from dataclasses import asdict, dataclass, replace
import json
from types import SimpleNamespace

import pytest

from elden_rag.application import search_results, search_service
from elden_rag.application.search_results import SearchResults
from elden_rag.domain.search import ResultGroup, ResultView, SearchResponse
from elden_rag.retrieval.base import SearchRequest
from elden_rag.retrieval.folding import fold_candidates
from elden_rag.retrieval.fusion import FusedCandidate
from elden_rag.retrieval.pagination import CursorMismatch, filter_hash


@dataclass(frozen=True)
class Source:
    table: str
    record_ids: tuple[str, ...]


def _groups(kind, count):
    rows = []
    names = {}
    for i in range(count):
        for variant in range(2 if i % 5 == 0 else 1):
            key = f"{kind}-{i}-{variant}"
            names[key] = {
                "identity_id": f"identity-{kind}-{i}", "entity_type": "weapon",
                "name_zh": f"测试 · {kind} 🗡 {i}", "name_en": f'Name "{kind}"\n\\{i}',
                "form_id": f"form-{variant}", "is_dlc": bool(i % 2),
            }
            rows.append(FusedCandidate(
                entity_id=key, build_id="local", score=1000 - i - (variant / 2),
                channels=("structured", "exact"), matched_fields=("name_zh", "alias"), evidence_ids=(f"e-{key}",),
                reasons=("匹配",), diagnostics={
                    "debug": "discard me", "channel_diagnostics": {
                        "structured": {"hit_channel": "exact", "private": "discard"},
                        "exact": [{"quest_projection": True, "quest_source_refs": [Source("任务", (key,))]}],
                    },
                },
            ))
    return fold_candidates(rows, names).groups


def _template(main, weak):
    result = ResultView(group_id="hero", entity_id="hero", entity_type="weapon", display_name="第一页",
                        score=1, channels=[], matched_fields=[], reasons=[], variants=[{"heading": "first"}], evidence=[])
    response = SearchResponse(
        build_id="local", status="ok", request={"query": "测试 / 🗡"}, query_plan={"diagnostics": {"note": "🪶"}},
        total=len(main), weak_total=len(weak), group_totals={"weapon": len(main)},
        groups=[ResultGroup(name="weapon", total=len(main), results=[result])] if main else [],
        ordered_result_ids=[main[0].entity_id] if main else [],
        weak_results=[result] if weak else [], next_cursor="discarded", query_conditions={"tags": ["safe"]},
    )
    response._strong_entity_ids = frozenset(v.entity_id for group in main for v in group.variants)
    return response


def _payload(strong=35, weak=8):
    main, other = _groups("main", strong), _groups("weak", weak)
    return dict(
        main=main, weak=other, template=_template(main, other),
        configurations={"main-0-1": [Source("装备", ("q",))], "weak-0-0": [{"values": [2.5, 1]}],
                        "out-of-scope": [{"body": "not included"}]},
        version="build|detail|dataset", fingerprint="query", limit=1,
    )


def _old_size(entry):
    return len(json.dumps(
        [*[asdict(group) for group in (*entry.main, *entry.weak)], entry.configurations, entry.template.model_dump()],
        ensure_ascii=False, default=str,
    ).encode("utf-8"))


@pytest.mark.parametrize("main, weak", [(0, 2), (2, 0), (31, 32), (32, 33), (65, 63), (0, 67)])
def test_old_byte_budget_is_exact_across_batches_and_each_result_tier(main, weak):
    payload = _payload(main, weak)
    cache = SearchResults()
    assert cache.retain(**payload)
    entry, = cache.entries.values()
    size = _old_size(entry)
    assert entry.size == size
    assert "out-of-scope" not in entry.configurations
    assert ("main-0-1" in entry.configurations) == bool(main)
    assert ("weak-0-0" in entry.configurations) == bool(weak)
    assert SearchResults(max_bytes=size).retain(**payload)
    smaller = SearchResults(max_bytes=size - 1)
    assert smaller.retain(**payload) is None
    assert not smaller.entries


def test_template_is_detached_but_does_not_copy_discarded_page_results():
    class PageOnly:
        def __deepcopy__(self, memo):
            pytest.fail("first page detail was copied into the cursor cache")

    payload = _payload()
    first = payload["template"]
    first.groups[0].results[0].variants[0]["extra"] = PageOnly()
    cache = SearchResults()
    cache.retain(**payload)
    entry, = cache.entries.values()
    first.query_plan["diagnostics"]["note"] = "modified"
    first.query_conditions["tags"].append("modified")
    assert entry.template.query_plan["diagnostics"]["note"] == "🪶"
    assert entry.template.query_conditions["tags"] == ["safe"]
    assert entry.template._strong_entity_ids == first._strong_entity_ids
    assert not entry.template.groups and not entry.template.weak_results and not entry.template.ordered_result_ids
    assert not entry.template.next_cursor and first.next_cursor
    candidate = entry.main[0].representative
    assert candidate is entry.main[0].variants[0].candidate
    assert candidate is not entry.main[0].variants[1].candidate
    assert candidate.diagnostics == {"channel_diagnostics": {
        "structured": [{"hit_channel": "exact"}],
        "exact": [{"quest_projection": True, "quest_source_refs": [Source("任务", (candidate.entity_id,))]}],
    }}


def test_same_entity_id_does_not_merge_distinct_representative_metadata():
    payload = _payload(2, 0)
    first, second = payload["main"]
    original = first.representative
    independent = replace(original, diagnostics={"channel_diagnostics": {"exact": {"hit_channel": "distinct"}}})
    payload["main"] = (replace(first, representative=independent), second)
    cache = SearchResults()
    cache.retain(**payload)
    first = next(iter(cache.entries.values())).main[0]
    assert first.representative.diagnostics != first.variants[0].candidate.diagnostics
    assert first.representative.entity_id == first.variants[0].candidate.entity_id


def test_overflow_stops_before_materializing_the_remaining_results(monkeypatch):
    payload = _payload(96, 48)
    seen = []
    original = search_results._reference

    def count(row):
        seen.append(row.entity_id)
        return original(row)

    monkeypatch.setattr(search_results, "_reference", count)
    cache = SearchResults(max_bytes=4096)
    assert not cache.retain(**payload)
    assert 0 < len(seen) < len(payload["main"]) and not cache.entries


def test_concurrent_paging_keeps_main_and_weak_order_and_rejects_wrong_owner_and_scope():
    cache = SearchResults()

    def exercise(index):
        payload = _payload(38, 67)
        version, fingerprint = "owner-" + str(index), "scope-" + str(index)
        limit = index + 2
        payload.update(version=version, fingerprint=fingerprint, limit=limit)
        token = cache.retain(**payload)
        with pytest.raises(CursorMismatch):
            cache.page(token, version="other", fingerprint=fingerprint, limit=limit)
        with pytest.raises(CursorMismatch):
            cache.page(token, version=version, fingerprint="other", limit=limit)
        strong, weak = [], []
        while token:
            entry, main, other, token = cache.page(token, version=version, fingerprint=fingerprint, limit=limit)
            assert entry.version == version and entry.fingerprint == fingerprint
            strong.extend(row.entity_id for row in main)
            weak.extend(row.entity_id for row in other)
        assert strong == [row.entity_id for row in payload["main"][limit:]]
        assert weak == [row.entity_id for row in payload["weak"][limit:]]

    with ThreadPoolExecutor(max_workers=2) as pool:
        list(pool.map(exercise, (0, 1)))
    assert len(cache.entries) == 2
    cache.clear()
    assert not cache.entries


def test_retained_guide_request_normalizes_before_cursor_check_and_skips_repeated_fact_lookup(monkeypatch):
    repository = SimpleNamespace(build_id="build", is_mod_guide=True)
    service = search_service.SearchService(repository, defer_retrieval=True)
    service.planner = SimpleNamespace(rules=SimpleNamespace(table=lambda name: {}))
    service.mod_fact_lookup = SimpleNamespace(resolve=lambda _: pytest.fail("repeated fact resolution"))
    monkeypatch.setattr(search_service, "guide_search_request",
                        lambda query, **_: replace(query, automatic_conditions=False))
    request = SearchRequest("测试", limit_per_group=1, retain_results=True, include_configuration_sources=False)
    payload = _payload(2, 0)
    payload.update(version=service._results_version(), fingerprint=filter_hash(replace(request, automatic_conditions=False)))
    cursor = service.search_results.retain(**payload)
    with pytest.raises(CursorMismatch, match="filter hash"):
        service.search(replace(request, query="范围变化", cursor=cursor))
    service.close()
    with pytest.raises(CursorMismatch, match="过期"):
        service.search(replace(request, cursor=cursor))
