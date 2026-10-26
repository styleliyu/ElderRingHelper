from __future__ import annotations

from dataclasses import replace
from pathlib import Path
import pytest

from elden_rag.application import SearchService
from elden_rag.retrieval import (
    Candidate,
    HybridConfig,
    HybridEngine,
    SearchRequest,
    fuse_hard_anchor_candidates,
    fuse_protected_candidates,
)
from elden_rag.storage import ReadOnlyRepository


ROOT = Path(__file__).resolve().parents[3]
BUILD_ROOT = ROOT / "artifacts" / "rag" / "p1-4529453fc01e697b"


def _candidate(
    entity_id: str,
    channel: str,
    score: float,
    *,
    evidence_id: str | None = None,
    admission: str | None = None,
    post_filter: bool = False,
    matched_terms: tuple[str, ...] = ("目标",),
    build_id: str = "p2_5-fixture-build",
) -> Candidate:
    diagnostics = {
        "entity_type": "location" if entity_id.startswith("er:place:") else "npc",
        "matched_terms": matched_terms,
    }
    if admission is not None:
        diagnostics["admission_class"] = admission
    if post_filter:
        diagnostics["vector_entity_type_filter"] = "post_filter"
    return Candidate(
        entity_id=entity_id,
        channel=channel,  # type: ignore[arg-type]
        matched_fields=(channel,),
        raw_score=score,
        evidence_ids=(evidence_id or f"evidence:{entity_id}",),
        build_id=build_id,
        diagnostics=diagnostics,
    )


def test_p25_config_is_new_opt_in_profile_with_repair_switches() -> None:
    config = HybridConfig.from_toml(ROOT / "config" / "rag" / "hybrid-p2_5.toml")

    assert config.config_version == "p2_5-hybrid-repair-v1"
    assert config.enabled is False
    assert config.admission_mode == "hard_anchor_competitive"
    assert (config.rrf_k, config.fetch_k, config.vector_search_k, config.output_k) == (
        60,
        20,
        200,
        20,
    )
    assert config.location_entity_type_post_filter is True
    assert config.relation_endpoint_supplement is True


def test_p25_hard_anchors_protect_p1_and_vector_fills_remaining_slots() -> None:
    config = HybridConfig.from_toml(ROOT / "config" / "rag" / "hybrid-p2_5.toml")
    result = fuse_hard_anchor_candidates(
        {
            "structured": (
                _candidate("er:weapon:p1-anchor", "structured", 1.0, admission="hard_anchor"),
            ),
            "bm25": tuple(
                _candidate(f"er:npc:bm25-{index:02d}", "bm25", 1.0)
                for index in range(20)
            ),
            "vector": (_candidate("er:place:640016", "vector", 100.0),),
        },
        config=config,
        query="目标",
        query_terms=("目标",),
        build_id="p2_5-fixture-build",
    )

    ids = [candidate.entity_id for candidate in result.candidates]
    assert len(ids) == config.output_k
    assert ids[0] == "er:weapon:p1-anchor"
    assert "er:place:640016" in ids
    assert result.candidates[0].diagnostics["admission_class"] == "hard_anchor"
    assert result.candidates[ids.index("er:place:640016")].diagnostics["admission_class"] == "competitive"


def test_p25_location_semantic_guard_replaces_only_competitive_tail() -> None:
    config = HybridConfig.from_toml(ROOT / "config" / "rag" / "hybrid-p2_5.toml")
    result = fuse_hard_anchor_candidates(
        {
            "structured": (
                _candidate("er:weapon:p1-anchor", "structured", 1.0, admission="hard_anchor"),
            ),
            "bm25": tuple(
                _candidate(f"er:place:lexical-{index:02d}", "bm25", 1.0)
                for index in range(20)
            ),
            "vector": tuple(
                _candidate(
                    f"er:place:semantic-{index:02d}",
                    "vector",
                    1.0,
                    post_filter=True,
                )
                for index in range(18)
            )
            + (
                _candidate(
                    "er:place:640016",
                    "vector",
                    1.0,
                    post_filter=True,
                ),
            ),
        },
        config=config,
        query="地点",
        query_terms=("地点",),
        build_id="p2_5-fixture-build",
    )

    ids = [candidate.entity_id for candidate in result.candidates]
    assert len(ids) == config.output_k
    assert ids[0] == "er:weapon:p1-anchor"
    assert "er:place:640016" in ids
    assert result.candidates[ids.index("er:place:640016")].diagnostics["location_semantic_guard"] is True
    assert all(candidate.entity_id != "er:weapon:p1-anchor" for candidate in result.candidates[1:])


def test_protected_incremental_mode_obeys_output_k() -> None:
    config = HybridConfig.from_toml(ROOT / "config" / "rag" / "hybrid-p2_5.toml")
    config = replace(config, admission_mode="protected_incremental")
    result = fuse_protected_candidates(
        {
            "bm25": tuple(
                _candidate(f"er:npc:p1-{index:02d}", "bm25", 1.0)
                for index in range(20)
            ),
            "vector": tuple(
                _candidate(f"er:place:vector-{index:02d}", "vector", 1.0)
                for index in range(20)
            ),
        },
        config=config,
        build_id="p2_5-fixture-build",
    )

    assert len(result.candidates) == config.output_k
    assert [candidate.entity_id for candidate in result.candidates] == [
        f"er:npc:p1-{index:02d}" for index in range(20)
    ]


def test_p25_admission_marks_structured_and_reliable_multi_keyword_hits_hard() -> None:
    repository = ReadOnlyRepository.open_manifest(BUILD_ROOT / "build-manifest.json")
    config = HybridConfig.from_toml(ROOT / "config" / "rag" / "hybrid-p2_5.toml")
    service = SearchService(repository, hybrid_engine=HybridEngine(config, enabled=True))
    try:
        theme_plan = service.planner.plan(
            # Exercise an explicit type filter. A known item's classification is
            # now a content question, not an implicit subtype constraint.
            SearchRequest("尖牙小恶魔的骨灰", entity_types=("spirit_ash",), filters={"subtype": "spirit_ash"})
        )
        theme_candidates = service.retrievers["structured"].retrieve(theme_plan.request)
        theme_annotated = service._annotate_admission(
            theme_candidates,
            theme_plan,
            channel="structured",
        )

        multi_plan = service.planner.plan(
            SearchRequest("传奇武器 夜之魔法 火焰攻击", entity_types=("weapon",))
        )
        multi_candidate = _candidate(
            "er:weapon:2140000",
            "bm25",
            1.0,
            matched_terms=("传奇武器", "火焰攻击"),
        )
        multi_annotated = service._annotate_admission(
            (multi_candidate,),
            multi_plan,
            channel="bm25",
        )
    finally:
        repository.close()

    theme_target = next(
        candidate for candidate in theme_annotated if candidate.entity_id == "er:goods:203000"
    )
    assert theme_target.diagnostics["admission_class"] == "hard_anchor"
    assert multi_annotated[0].diagnostics["admission_class"] == "hard_anchor"
    assert multi_annotated[0].diagnostics["admission_reason"] == (
        "protected P1 multi-keyword lexical anchor"
    )


class _VectorStub:
    def __init__(self, candidates: tuple[Candidate, ...]) -> None:
        self.candidates = candidates
        self.calls: list[dict[str, object]] = []
        self.limits: list[int] = []

    def retrieve(self, request: SearchRequest, **kwargs: object) -> tuple[Candidate, ...]:
        self.limits.append(request.limit)
        self.calls.append(dict(kwargs))
        return self.candidates


@pytest.mark.parametrize("explicit", [False, True])
def test_p25_location_respects_explicit_scope_and_preserves_inferred_recall(explicit) -> None:
    repository = ReadOnlyRepository.open_manifest(BUILD_ROOT / "build-manifest.json")
    config = HybridConfig.from_toml(ROOT / "config" / "rag" / "hybrid-p2_5.toml")
    evidence_id = str(repository.chunks_for_entity("er:place:640016", limit=1)[0]["evidence_id"])
    vector = _VectorStub(
        (
            _candidate(
                "er:place:640016",
                "vector",
                1.0,
                evidence_id=evidence_id,
                build_id=repository.build_id,
            ),
        )
    )
    service = SearchService(
        repository,
        hybrid_engine=HybridEngine(config, enabled=True),
        vector_retriever=vector,  # type: ignore[arg-type]
    )
    try:
        response = service.search(
            SearchRequest(
                "盖利德腐败湖沼南侧的水边地点记录是哪处",
                entity_types=("location",) if explicit else (),
                limit=20,
                limit_per_group=20,
            )
        )
    finally:
        repository.close()

    ids = [item.entity_id for group in response.groups for item in group.results]
    assert "er:place:640016" in ids[:20]
    assert vector.limits == [200]
    assert vector.calls == ([{}] if explicit else [{"post_filter_entity_types": True}])
    assert response.query_plan["diagnostics"]["vector_entity_type_filter"] == ("pre_filter" if explicit else "post_filter")


def test_p25_multi_keyword_association_route_uses_metadata_index() -> None:
    repository = ReadOnlyRepository.open_manifest(BUILD_ROOT / "build-manifest.json")
    config = HybridConfig.from_toml(ROOT / "config" / "rag" / "hybrid-p2_5.toml")
    service = SearchService(repository, hybrid_engine=HybridEngine(config, enabled=True))
    try:
        candidates = service.retrievers["structured"].retrieve(
            SearchRequest("盖利德 火焰 教堂", limit=200),
            association_only=True,
        )
    finally:
        repository.close()

    target = next(
        candidate for candidate in candidates if candidate.entity_id == "er:accessory:2030"
    )
    assert {"acquisition.region", "acquisition.location"} <= set(target.matched_fields)


def test_p25_relation_endpoint_supplement_adds_confirmed_evidence_to_both_endpoints() -> None:
    repository = ReadOnlyRepository.open_manifest(BUILD_ROOT / "build-manifest.json")
    config = HybridConfig.from_toml(ROOT / "config" / "rag" / "hybrid-p2_5.toml")
    service = SearchService(repository, hybrid_engine=HybridEngine(config, enabled=True))
    try:
        response = service.search(
            SearchRequest(
                "半狼骑士为哪位女巫效命并听从其安排",
                entity_types=("character",),
                limit=20,
                limit_per_group=20,
            )
        )
    finally:
        repository.close()

    results = {item.entity_id: item for group in response.groups for item in group.results}
    assert {"er:npc:121600", "er:npc:110600"} <= set(results)
    assert all(
        any(
            evidence.evidence_id == "rel:blaidd:serves:ranni"
            for evidence in results[entity_id].evidence
        )
        for entity_id in ("er:npc:121600", "er:npc:110600")
    )


def test_p25_relation_supplement_survives_structured_channel_budget(monkeypatch) -> None:
    repository = ReadOnlyRepository.open_manifest(BUILD_ROOT / "build-manifest.json")
    config = HybridConfig.from_toml(ROOT / "config" / "rag" / "hybrid-p2_5.toml")
    service = SearchService(repository, hybrid_engine=HybridEngine(config, enabled=True))
    endpoint_ids = ("er:npc:121600", "er:npc:110600")
    relation_candidates = tuple(
        service._formal_relation_candidates(
            ("半狼骑士", "女巫"),
            query="半狼骑士 女巫 关系",
            entity_types=("character",),
            endpoint_ids=endpoint_ids,
        )
    )

    class _ChannelStub:
        def __init__(self, candidates: tuple[Candidate, ...]) -> None:
            self.candidates = candidates

        def retrieve(self, request: SearchRequest, **kwargs: object) -> tuple[Candidate, ...]:
            return self.candidates

    noise_ids = list(endpoint_ids)
    noise_ids.extend(
        row["entity_id"]
        for row in repository.iter_retrieval_entities()
        if row["entity_id"] not in endpoint_ids and row.get("entity_type") == "character"
    )
    noise = tuple(
        Candidate(
            entity_id=entity_id,
            channel="structured",
            matched_fields=("theme",),
            raw_score=1.0,
            evidence_ids=(),
            build_id=repository.build_id,
        )
        for entity_id in noise_ids[:20]
    )
    service.retrievers = {
        "exact": _ChannelStub(()),
        "structured": _ChannelStub(noise),
        "bm25": _ChannelStub(()),
    }
    calls: list[tuple[str, ...]] = []

    def relation_stub(
        plan: object,
        *,
        timing: object,
        anchor_ids: tuple[str, ...] = (),
        endpoint_ids: tuple[str, ...] = (),
    ) -> list[Candidate]:
        del plan, timing, anchor_ids
        calls.append(endpoint_ids)
        return list(relation_candidates) if endpoint_ids else []

    monkeypatch.setattr(service, "_timed_formal_relation_candidates", relation_stub)
    try:
        response = service.search(
            SearchRequest(
                "半狼骑士 女巫 关系",
                entity_types=("character",),
                limit=20,
                limit_per_group=20,
            )
        )
    finally:
        repository.close()

    result_ids = {
        item.entity_id for group in response.groups for item in group.results
    }
    assert endpoint_ids[0] in result_ids
    assert endpoint_ids[1] in result_ids
    assert any(set(endpoint_ids) <= set(call) for call in calls)
