from __future__ import annotations

from pathlib import Path

import pytest

from elden_rag.retrieval import (
    Candidate,
    HybridConfig,
    HybridEngine,
    HybridFusionResult,
    SearchRequest,
    fuse_ranked_candidates,
    vector_route_allowed,
)


ROOT = Path(__file__).resolve().parents[3]


def _candidate(
    entity_id: str,
    channel: str,
    score: float,
    *,
    build_id: str = "build-a",
    exact: bool = False,
) -> Candidate:
    diagnostics = {
        "entity_type": "weapon",
        "matched_terms": ("黑刀",),
    }
    if exact:
        diagnostics["matched_values"] = ("黑刀",)
    return Candidate(
        entity_id=entity_id,
        channel=channel,  # type: ignore[arg-type]
        matched_fields=(channel,),
        raw_score=score,
        evidence_ids=(f"evidence:{entity_id}",),
        build_id=build_id,
        diagnostics=diagnostics,
    )


@pytest.fixture
def config() -> HybridConfig:
    return HybridConfig.from_toml(ROOT / "config" / "rag" / "hybrid.toml")


def test_hybrid_config_is_disabled_and_binds_registered_route(config: HybridConfig) -> None:
    assert config.enabled is False
    assert config.mode == "rrf"
    assert config.rrf_k == 20
    assert config.fetch_k == 20
    assert config.vector_search_k == 200
    assert config.output_k == 20
    assert config.channels == ("bm25", "vector")
    assert "multi_keyword" in config.vector_intents


def test_rrf_is_deterministic_and_deduplicates_within_a_channel(config: HybridConfig) -> None:
    lexical = (
        _candidate("entity-a", "bm25", 10.0),
        _candidate("entity-a", "bm25", 9.0),
        _candidate("entity-b", "bm25", 8.0),
    )
    vector = (
        _candidate("entity-b", "vector", 0.9),
        _candidate("entity-c", "vector", 0.8),
        _candidate("entity-a", "vector", 0.7),
    )
    first = fuse_ranked_candidates(
        {"vector": vector, "bm25": lexical},
        config=config,
        query="黑刀",
        query_terms=("黑刀",),
        build_id="build-a",
    )
    second = fuse_ranked_candidates(
        {"bm25": lexical, "vector": vector},
        config=config,
        query="黑刀",
        query_terms=("黑刀",),
        build_id="build-a",
    )

    assert isinstance(first, HybridFusionResult)
    assert [item.entity_id for item in first.candidates] == [
        "entity-a",
        "entity-b",
        "entity-c",
    ]
    assert first.as_dict() == second.as_dict()
    assert first.candidates[0].diagnostics["channel_ranks"] == {"bm25": 1, "vector": 3}
    assert first.candidates[0].diagnostics["hybrid_score"] == pytest.approx(
        1 / 21 + 1 / 23
    )


def test_weighted_rrf_changes_only_declared_channel_contribution(config: HybridConfig) -> None:
    weighted = HybridConfig(
        schema_version=config.schema_version,
        config_version="test-weighted",
        enabled=True,
        mode="weighted_rrf",
        rrf_k=20,
        fetch_k=20,
        vector_search_k=200,
        output_k=20,
        channel_weights=(("bm25", 2.0), ("vector", 1.0)),
        vector_intents=config.vector_intents,
        skip_empty=True,
        skip_ambiguous=True,
        path=config.path,
        sha256=config.sha256,
    )
    result = fuse_ranked_candidates(
        {
            "bm25": (_candidate("entity-a", "bm25", 1.0),),
            "vector": (_candidate("entity-b", "vector", 1.0),),
        },
        config=weighted,
        build_id="build-a",
    )
    assert result.candidates[0].entity_id == "entity-a"
    assert result.candidates[0].diagnostics["channel_contributions"] == {
        "bm25": pytest.approx(2 / 21)
    }


def test_disabled_engine_returns_p1_fallback_and_never_fuses_vector(config: HybridConfig) -> None:
    engine = HybridEngine(config, enabled=False)
    result = engine.fuse(
        {
            "bm25": (_candidate("entity-b", "bm25", 1.0),),
            "vector": (_candidate("entity-a", "vector", 100.0),),
        },
        build_id="build-a",
    )
    assert result.enabled is False
    assert result.mode == "p1_fallback"
    assert [item.entity_id for item in result.candidates] == ["entity-b"]


def test_vector_route_guard_skips_empty_ambiguous_and_non_registered_intents(
    config: HybridConfig,
) -> None:
    class Plan:
        is_empty = False
        is_ambiguous = False

        def __init__(self, intent: str) -> None:
            self.intent = intent

    assert vector_route_allowed(Plan("multi_keyword"), config)
    assert not vector_route_allowed(Plan("generic"), config)
    empty = Plan("multi_keyword")
    empty.is_empty = True
    assert not vector_route_allowed(empty, config)
    ambiguous = Plan("multi_keyword")
    ambiguous.is_ambiguous = True
    assert not vector_route_allowed(ambiguous, config)


def test_hybrid_rejects_mixed_builds_and_mismatched_channel_keys(config: HybridConfig) -> None:
    with pytest.raises(ValueError, match="different builds"):
        fuse_ranked_candidates(
            {
                "bm25": (_candidate("entity-a", "bm25", 1.0),),
                "vector": (_candidate("entity-b", "vector", 1.0, build_id="build-b"),),
            },
            config=config,
        )
    with pytest.raises(ValueError, match="does not match"):
        fuse_ranked_candidates(
            {"bm25": (_candidate("entity-a", "vector", 1.0),)},
            config=config,
        )


def test_search_request_remains_the_common_input_shape() -> None:
    request = SearchRequest("黑刀")
    assert request.normalized_query == "黑刀"
