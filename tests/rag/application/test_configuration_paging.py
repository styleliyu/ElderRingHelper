"""A retained structured search can page past the text ranking budget."""
from dataclasses import replace
from pathlib import Path
from types import SimpleNamespace

import pytest

from elden_rag.application import SearchService
from elden_rag.application.search_planning import prepare_query
from elden_rag.application.search_timing import SearchTiming
from elden_rag.retrieval import SearchRequest
from elden_rag.retrieval.conditions import parse_conditions
from elden_rag.retrieval.hybrid import HybridConfig, HybridEngine
from elden_rag.retrieval.pagination import CursorMismatch
from elden_rag.storage import ReadOnlyRepository


ROOT = Path(__file__).resolve().parents[3]
FIXTURE = ROOT / "tests/fixtures/synthetic_release/release-manifest.json"
QUERIES = ("灵巧补正C 锋利质变 +3", "weapons with C dexterity scaling +3 keen affinity")
SELECTION = {"scaling.dexterity": "C", "affinity": "keen", "upgrade_level": 3}


def _service(repository, monkeypatch, size, *, rejected=()):
    members = {}
    for i in range(size):
        eid = f"demo:weapon:{i:04}"
        members[eid] = dict(entity_type="weapon", entity_id=eid, name_zh=f"测试刀{i}", name_en=f"Blade {i}")
    reads = []

    def equipment(*, entity_ids, selected, **kwargs):
        reads.append(dict(selected))
        row = {
            "context": "shared", "upgrade_level": 3, "affinity": "keen",
            "branches": [], "values": {"weight": 4.0},
            "scaling_source_id": "er:mechanic:vanilla-weapon-scaling", "scaling_revision": "sha256:" + "a" * 64,
            "scaling_grades": {"dexterity": "C"}, "scaling_coefficients": {"dexterity": 0.72},
            "scaling_thresholds": {"dexterity": {"record_id": "103", "minimum": 60, "exclusive_upper": 90}},
        }
        return {eid: (dict(row, scaling_thresholds=None) if eid in rejected else dict(row),)
                for eid in entity_ids}, entity_ids

    config = HybridConfig.from_toml(ROOT / "config/rag/hybrid-serving.toml")
    detail = SimpleNamespace(build_id="demo", matching_equipment_configurations=equipment, get_entities_many=lambda _: {})
    service = SearchService(
        repository, quest_projection_repository=detail, hybrid_engine=HybridEngine(config),
        vector_retriever=SimpleNamespace(retrieve=lambda *_: pytest.fail("unexpected semantic search")),
    )
    index = service.retrievers["structured"]
    monkeypatch.setattr(index, "_entities", members)
    monkeypatch.setattr(repository, "get_entities_many", lambda ids: {eid: members[eid] for eid in ids})
    return service, reads


def _request(query):
    return SearchRequest(query, entity_types=("weapon",), limit=80, limit_per_group=10, retain_results=True)


def test_bilingual_grade_filters_retain_the_last_match_and_honor_evidence_rejection(monkeypatch):
    with ReadOnlyRepository.open_manifest(FIXTURE) as repo:
        rejected = "demo:weapon:0012"
        service, reads = _service(repo, monkeypatch, 82, rejected=(rejected,))
        orders = []
        for query in QUERIES:
            request = _request(query)
            page = service.search(request)
            assert page.next_cursor and page.total == 81 and not page.weak_total
            assert rejected not in page._strong_entity_ids and len(page._strong_entity_ids) == 81
            with pytest.raises(CursorMismatch):
                service.search(replace(request, cursor=page.next_cursor, ignored_conditions=("equipment:level",)))
            ids = []
            while True:
                assert page.query_conditions["equipment"] == SELECTION
                assert page.group_totals == {"weapon": 81} and not page.query_conditions.get("notices")
                ids.extend(page.ordered_result_ids)
                for hit in page.groups[0].results:
                    row, = hit.matching_configurations
                    assert row["entity_id"] == hit.entity_id and row["scaling_grades"] == {"dexterity": "C"}
                    assert (row["affinity"], row["upgrade_level"]) == ("keen", 3)
                if not page.next_cursor:
                    break
                page = service.search(replace(request, cursor=page.next_cursor))
            assert len(page.ordered_result_ids) == 1
            assert len(ids) == len(set(ids)) == 81 and rejected not in ids
            orders.append(ids)
        assert orders[0] == orders[1] and reads == [SELECTION, SELECTION]
        assert (service.hybrid_engine.config.fetch_k, service.hybrid_engine.config.output_k) == (20, 20)


def test_structured_window_is_bounded_and_notices_are_bilingual_even_on_cache_failure(monkeypatch):
    with ReadOnlyRepository.open_manifest(FIXTURE) as repo:
        service, _ = _service(repo, monkeypatch, 530)
        request = _request(QUERIES[1])
        for retained, expected in ((True, 512), (False, 80)):
            result = service.search(replace(request, retain_results=retained))
            conditions = result.query_conditions
            assert conditions["matched_identity_count"] == 530
            assert conditions["retained_limit"] == result.total == expected
            assert len(conditions["notices"]) == len(conditions["notices_en"]) == 1
            assert all(str(value) in conditions["notices_en"][0] for value in (530, expected))
        service.search_results.max_bytes = 1
        result = service.search(request)
        conditions = result.query_conditions
        assert result.query_plan["diagnostics"]["query_conditions"] == conditions
        assert conditions["retention_unavailable"]
        assert len(conditions["notices"]) == len(conditions["notices_en"]) == 2
        assert "storage" in conditions["notices_en"][1]


def test_empty_equipment_results_keep_the_applied_rule_and_its_bilingual_notice(monkeypatch):
    with ReadOnlyRepository.open_manifest(FIXTURE) as repo:
        service, _ = _service(repo, monkeypatch, 0)
        for query in ("自带出血的武器", "weapons with innate bleed"):
            page = service.search(_request(query))
            assert page.status == "no_results"
            conditions = page.query_conditions
            assert conditions["equipment"]["upgrade_level"] == 0
            assert len(conditions["notices"]) == len(conditions["notices_en"]) == 2
            assert "Innate" in conditions["notices_en"][0] and "No entries" in conditions["notices_en"][1]


def test_descriptions_preferences_and_effects_keep_their_own_ranking_budget(monkeypatch):
    with ReadOnlyRepository.open_manifest(FIXTURE) as repo:
        service, _ = _service(repo, monkeypatch, 120)
        prepared = prepare_query(
            _request(QUERIES[0]), planner=service.planner, detail=service.quest_projection_repository,
            retrievers=service.retrievers, player_results_enabled=True, timing=SearchTiming(False),
        )
        assert prepared.for_configuration_pages(service.search_results.max_bytes).retained_limit == 120
        for detail in ({"description": "带蓝色纹路的武器"}, {"preferences": ["weight_asc"]},
                       {"clauses": [[{"kind": "effect"}]]}):
            other = replace(prepared, conditions={**prepared.conditions, **detail})
            assert other.for_configuration_pages(service.search_results.max_bytes) is other


@pytest.mark.parametrize(("zh", "en", "count"), [
    ("自带出血的武器", "weapons with innate bleed", 1),
    ("出血流武器，不要带冻伤", "weapons for a bleed build without frostbite", 1),
    ("出血流武器，排除已知带冻伤", "weapons for a bleed build excluding frostbite", 2),
])
def test_notices_stay_paired_when_a_second_rule_adds_a_warning(zh, en, count):
    left, right = map(parse_conditions, (zh, en))
    assert left.equipment == right.equipment and left.branches == right.branches
    assert left.notices == right.notices and left.notices_en == right.notices_en
    assert len(left.notices_en) == len(left.notices) == count
    assert all(line and line.isascii() for line in left.notices_en)
