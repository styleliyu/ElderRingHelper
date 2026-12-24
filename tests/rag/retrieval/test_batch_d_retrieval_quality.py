"""Regression and admission tests for Batch D retrieval quality improvements."""

from __future__ import annotations

from dataclasses import replace
from pathlib import Path
from types import SimpleNamespace

import pytest

from elden_rag.application.search_projection import description_has_subject_support
from elden_rag.application.search_service import SearchService
from elden_rag.retrieval import (
    Candidate,
    QueryIntent,
    QueryPlanner,
    SearchRequest,
)
from elden_rag.retrieval.hybrid import HybridConfig, HybridEngine
from elden_rag.retrieval.mention import MentionResolver


def _planner() -> QueryPlanner:
    return QueryPlanner(
        mention_resolver=MentionResolver(
            entities={
                "er:place:1": {
                    "entity_id": "er:place:1",
                    "name_zh": "孤立神授塔",
                    "name_en": "Isolated Divine Tower",
                    "entity_type": "location",
                },
                "er:weapon:1": {
                    "entity_id": "er:weapon:1",
                    "name_zh": "名刀月隐",
                    "name_en": "Moonveil",
                    "entity_type": "weapon",
                },
                "er:item:1": {
                    "entity_id": "er:item:1",
                    "name_zh": "逐光的纪念",
                    "entity_type": "item",
                },
            }
        )
    )


@pytest.mark.parametrize(
    "query",
    [
        "风铃雪原的蒸汽机票",
        "星砂河谷的发电机",
        "棕熊车站的列车时刻表",
        "云海公园的摩天轮",
        "雪鸮远征军的战盔",
        "苍穹矿井的铁镐",
    ],
)
def test_unanchored_fictional_possessive_nouns_stay_on_literal_name_route(query: str) -> None:
    plan = _planner().plan(query)
    assert plan.diagnostics["descriptive_context"] is False
    assert plan.intent is QueryIntent.EXACT_ENTITY


@pytest.mark.parametrize(
    "query, expected_types",
    [
        ("想提高熔岩伤害应该挂哪个护符", ("talisman",)),
        ("哪块石头能增强踢击和踏地招式", ()),
        ("让冻伤扣百分之十二血的秘宝", ("talisman",)),
        ("能让召唤的仆从分担两成伤害的秘宝", ("talisman",)),
        ("把燔祭延长到五秒的秘宝叫什么", ("talisman",)),
        ("在荒野教授魔法的旅人", ()),
        ("为旧日王朝寻找继承人的旅者", ()),
    ],
)
def test_colloquial_effect_and_classifier_questions_enter_descriptive_route(
    query: str,
    expected_types: tuple[str, ...],
) -> None:
    plan = _planner().plan(query)
    assert plan.diagnostics["descriptive_context"] is True
    assert plan.intent is QueryIntent.ENTITY_DETAIL
    assert plan.entity_types == expected_types


def test_description_numbers_normalize_chinese_percentages_and_liang() -> None:
    planner = _planner()
    pct = planner.plan("让冻伤扣百分之十二血的秘宝")
    assert pct.request is not None
    assert "12%" in pct.request.query

    share = planner.plan("能让召唤的仆从分担两成伤害的秘宝")
    assert share.request is not None
    assert "20%" in share.request.query

    duration = planner.plan("能持续两分钟的护符")
    assert duration.request is not None
    assert "120秒" in duration.request.query


def test_semantic_leader_rejects_low_cosine_vector_noise_without_subject_overlap() -> None:
    plan = _planner().plan("能发出银色光芒的古老护符")
    rows = {
        "own": {
            "evidence_type": "chunk",
            "entity_ids": ["item"],
            "content_type": "item_description",
            "text": "一件完全不相关的普通铁块。",
        }
    }
    low_noise = SimpleNamespace(
        entity_id="item",
        evidence_ids=("own",),
        diagnostics={"channel_diagnostics": {"vector": [{"vector_rank": 1, "vector_score": 0.46}]}},
    )
    high_paraphrase = SimpleNamespace(
        entity_id="item",
        evidence_ids=("own",),
        diagnostics={"channel_diagnostics": {"vector": [{"vector_rank": 1, "vector_score": 0.68}]}},
    )
    assert not description_has_subject_support(plan, low_noise, rows)
    assert description_has_subject_support(plan, high_paraphrase, rows)


class _FakeRepo:
    build_id = "test-build"
    public_only = False

    def __init__(self, entities: dict[str, dict], chunks: dict[str, dict]):
        self._entities = entities
        self._chunks = chunks

    def get_entity(self, entity_id: str):
        return self._entities.get(entity_id)

    def get_entities_many(self, entity_ids):
        return {eid: self._entities[eid] for eid in entity_ids if eid in self._entities}

    def get_evidence_many(self, evidence_ids):
        return {eid: self._chunks[eid] for eid in evidence_ids if eid in self._chunks}

    def find_alias_matches(self, query: str, limit: int = 100):
        return []

    def entity_weights(self, entity_ids, contexts):
        return {}


class _StubRetriever:
    def __init__(self, candidates=(), *, fuzzy_config=None):
        self._candidates = tuple(candidates)
        self.fuzzy_config = fuzzy_config

    def retrieve(self, request, *args, **kwargs):
        return self._candidates

    def entity_metadata(self, entity_id: str):
        return None


def test_fabricated_location_suffix_does_not_admit_vector_only_results_and_emits_stage_trace() -> None:
    entities = {
        "er:place:34150": {
            "entity_id": "er:place:34150",
            "entity_type": "location",
            "name_zh": "孤立神授塔",
            "name_en": "Isolated Divine Tower",
            "description": "一座遥远海域中的神授塔。",
            "is_dlc": False,
            "source_refs": [],
        }
    }
    chunks = {
        "chunk:tower": {
            "evidence_id": "chunk:tower",
            "evidence_type": "chunk",
            "entity_id": "er:place:34150",
            "entity_ids": ["er:place:34150"],
            "content_type": "location",
            "title": "孤立神授塔",
            "text": "一座遥远海域中的神授塔。",
            "publicly_releasable": True,
            "source_refs": [],
        }
    }
    repo = _FakeRepo(entities, chunks)
    vector_hit = Candidate(
        entity_id="er:place:34150",
        build_id="test-build",
        channel="vector",
        raw_score=0.58,
        matched_fields=("semantic",),
        reasons=("语义向量命中",),
        evidence_ids=("chunk:tower",),
        diagnostics={"vector_rank": 1, "vector_score": 0.58},
    )
    hybrid_cfg = replace(
        HybridConfig.from_toml(Path("config/rag/hybrid-serving.toml")),
        enabled=True,
        admission_mode="hard_anchor_competitive",
        vector_intents=("location", "entity_detail", "generic", "multi_keyword"),
        evidence_hydration=False,
    )
    partial_bm25_hit = Candidate(
        entity_id="er:place:34150",
        build_id="test-build",
        channel="bm25",
        raw_score=12.0,
        matched_fields=("title",),
        reasons=("BM25 partial",),
        evidence_ids=("chunk:tower",),
        diagnostics={"surface_term_coverage": 0.25},
    )
    svc = SearchService(
        repo,  # type: ignore[arg-type]
        vector_retriever=_StubRetriever((vector_hit,)),  # type: ignore[arg-type]
        hybrid_engine=HybridEngine(hybrid_cfg),
        player_results_enabled=True,
        defer_retrieval=True,
    )
    svc.__dict__["planner"] = QueryPlanner(mention_resolver=MentionResolver(entities=entities))
    svc.__dict__["retrievers"] = {
        "exact": _StubRetriever(()),
        "structured": _StubRetriever((vector_hit,)),
        "bm25": _StubRetriever((partial_bm25_hit,)),
    }
    trace_sink: list[dict] = []
    resp = svc.search(SearchRequest(query="琉璃群岛广播塔", limit=10), trace_sink=trace_sink)
    assert resp.status == "no_results"
    assert resp.total == 0
    assert resp.groups == []
    assert len(trace_sink) == 1
    assert trace_sink[0]["query_category"] == "location_lookup"
    assert trace_sink[0]["name_suggestions_only"] is True
    assert trace_sink[0]["channel_counts"]["structured"] == 0
    assert trace_sink[0]["main_count"] == 0

    # A misspelled real location still surfaces as a credible name suggestion in weak_results.
    fuzzy_cfg = SimpleNamespace(enabled=True, min_similarity=0.66, max_edit_distance=2)
    fuzzy_hit = Candidate(
        entity_id="er:place:34150",
        build_id="test-build",
        channel="exact",
        raw_score=0.82,
        matched_fields=("name_zh",),
        reasons=("模糊名称匹配",),
        evidence_ids=("chunk:tower",),
        diagnostics={
            "hit_channel": "fuzzy",
            "edit_distance": 1,
            "similarity": 0.82,
            "fuzzy_candidate_truncated": False,
        },
    )
    svc.__dict__["retrievers"]["exact"] = _StubRetriever((fuzzy_hit,), fuzzy_config=fuzzy_cfg)
    typo_resp = svc.search(SearchRequest(query="孤立神受塔", limit=10))
    assert typo_resp.total == 0
    assert typo_resp.weak_total == 1
    assert typo_resp.weak_results[0].entity_id == "er:place:34150"
