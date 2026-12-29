from dataclasses import replace
from pathlib import Path
from types import SimpleNamespace

import pytest

from elden_rag.application import SearchService
from elden_rag.application.search_ranking import _with_budget
from elden_rag.retrieval.base import Candidate, SearchRequest
from elden_rag.retrieval.hybrid import HybridConfig, HybridEngine
from elden_rag.storage import ReadOnlyRepository


ROOT = Path(__file__).resolve().parents[3]


@pytest.mark.parametrize("query", ["能回血的物品", "同时回血和回蓝的道具"])
def test_mixed_reader_skips_private_vector_and_effect_lookups_per_request(query, monkeypatch):
    config = HybridConfig.from_toml(ROOT / "config/rag/hybrid-serving.toml")
    vector_queries = []

    def retrieve(request, **kwargs):
        vector_queries.append(request.query)
        return ()

    with ReadOnlyRepository.open_manifest(ROOT / "tests/fixtures/synthetic_release/release-manifest.json") as repo:
        service = SearchService(repo, hybrid_engine=HybridEngine(config),
                                vector_retriever=SimpleNamespace(retrieve=retrieve))
        local = SearchRequest(query)
        service.search(local)
        assert len(vector_queries) == 1
        with monkeypatch.context() as patch:
            def unexpected(*args, **kwargs):
                pytest.fail("a public query used local descriptions to validate an effect")

            patch.setattr(service.evidence_hydrator, "hydrate", unexpected)
            public = service.search(replace(local, allow_local_descriptions=False))
            assert public.total == public.weak_total == 0 and public.degraded_reason is None
            assert public.query_conditions["notices"] and public.query_conditions["notices_en"]
            assert len(vector_queries) == 1
        service.search(local)
        assert len(vector_queries) == 2


@pytest.mark.parametrize("enabled", [True, False])
def test_larger_description_window_keeps_explicit_engine_switch(enabled):
    config = HybridConfig.from_toml(ROOT / "config/rag/hybrid.toml")
    engine = HybridEngine(replace(config, enabled=not enabled), enabled=enabled)
    assert _with_budget(engine, retained_limit=15, fusion_limit=config.output_k) is engine
    widened = _with_budget(engine, retained_limit=80, fusion_limit=97)
    assert widened.config.fetch_k == 80 and widened.config.output_k == 97
    assert engine.config.fetch_k == 20 and engine.config.output_k == 20
    vector = Candidate("example", "vector", ("semantic",), 0.9, ("doc",), "fixture")
    result = widened.fuse({"vector": [vector]}, build_id="fixture")
    assert result.enabled is enabled
    if not enabled:
        assert not result.candidates and not result.weak_candidates
