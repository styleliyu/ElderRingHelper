from dataclasses import replace
from pathlib import Path

import pytest

from elden_rag.application.search_ranking import _with_budget
from elden_rag.retrieval.base import Candidate
from elden_rag.retrieval.hybrid import HybridConfig, HybridEngine


ROOT = Path(__file__).resolve().parents[3]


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
