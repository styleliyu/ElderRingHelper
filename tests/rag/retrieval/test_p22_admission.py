from __future__ import annotations

from pathlib import Path

from elden_rag.application import SearchService
from elden_rag.retrieval import (
    Candidate,
    HybridConfig,
    HybridEngine,
    MentionResolver,
    SearchRequest,
    fuse_hard_anchor_candidates,
)
from elden_rag.storage import ReadOnlyRepository


ROOT = Path(__file__).resolve().parents[3]
BUILD_ROOT = ROOT / "artifacts" / "rag" / "p1-4529453fc01e697b"


def _candidate(entity_id: str, channel: str, score: float, *, admission: str | None = None) -> Candidate:
    diagnostics = {"entity_type": "npc", "matched_terms": ("目标",)}
    if admission is not None:
        diagnostics["admission_class"] = admission
    return Candidate(
        entity_id=entity_id,
        channel=channel,  # type: ignore[arg-type]
        matched_fields=(channel,),
        raw_score=score,
        evidence_ids=(f"evidence:{entity_id}",),
        build_id="p22-fixture-build",
        diagnostics=diagnostics,
    )


def test_p22_mention_resolution_distinguishes_identity_and_form() -> None:
    resolver = MentionResolver(
        aliases=(
            {"entity_id": "er:npc:110600", "alias": "菈妮", "alias_type": "identity"},
            {"entity_id": "er:npc:110610", "alias": "蕾娜", "alias_type": "form_alias"},
        ),
        entities=(
            {"entity_id": "er:npc:110600", "name_zh": "菈妮", "identity_id": "er:identity:ranni", "identity_primary": True},
            {"entity_id": "er:npc:110610", "name_zh": "魔女蕾娜", "identity_id": "er:identity:ranni", "form_id": "ranni-form-rena", "identity_primary": False},
        ),
    )

    identity = resolver.resolve("菈妮")
    form = resolver.resolve("请只查本体里的蕾娜形态人物记录")

    assert identity.identity_anchor_ids == ("er:identity:ranni",)
    assert identity.form_anchor_ids == ()
    assert form.form_anchor_ids == ("er:npc:110610",)
    assert form.entity_anchor_ids == ()
    assert form.mentions[0].kind == "form"


def test_p22_competitive_vector_can_fill_after_hard_anchor() -> None:
    config = HybridConfig.from_toml(ROOT / "config" / "rag" / "hybrid-p2_2.toml")
    result = fuse_hard_anchor_candidates(
        {
            "exact": (_candidate("er:npc:hard", "exact", 1.0, admission="hard_anchor"),),
            "bm25": tuple(_candidate(f"er:npc:bm25-{index:02d}", "bm25", 1.0) for index in range(25)),
            "vector": (_candidate("er:place:640016", "vector", 100.0),),
        },
        config=config,
        query="目标",
        query_terms=("目标",),
        build_id="p22-fixture-build",
    )

    ids = [candidate.entity_id for candidate in result.candidates]
    assert ids[0] == "er:npc:hard"
    assert "er:place:640016" in ids
    assert result.candidates[0].diagnostics["admission_class"] == "hard_anchor"
    assert result.candidates[ids.index("er:place:640016")].diagnostics["admission_class"] == "competitive"
    assert result.mode == "hard_anchor_competitive"


def test_p22_config_is_disabled_and_uses_new_admission_schema() -> None:
    config = HybridConfig.from_toml(ROOT / "config" / "rag" / "hybrid-p2_2.toml")

    assert config.schema_version == 3
    assert config.enabled is False
    assert config.admission_mode == "hard_anchor_competitive"
    assert config.backend == "numpy_mmap_sidecar"
    assert config.evidence_hydration is True


def test_relationship_form_anchor_keeps_confirmed_other_endpoint() -> None:
    repository = ReadOnlyRepository.open_manifest(BUILD_ROOT / "build-manifest.json")
    config = HybridConfig.from_toml(ROOT / "config" / "rag" / "hybrid-p2_2.toml")
    service = SearchService(
        repository,
        hybrid_engine=HybridEngine(config, enabled=True),
    )
    try:
        response = service.search(
            SearchRequest(
                "拉妮和碎星拉塔恩在家族关系上是什么联系",
                entity_types=("character", "boss"),
                limit=20,
                limit_per_group=20,
            )
        )
    finally:
        repository.close()

    results = [item for group in response.groups for item in group.results]
    by_id = {item.entity_id: item for item in results}

    assert {"er:npc:110600", "er:npc:904730000"} <= set(by_id)
    assert all(
        any(
            evidence.evidence_id == "rel:ranni:sibling_of:radahn"
            for evidence in by_id[entity_id].evidence
        )
        for entity_id in ("er:npc:110600", "er:npc:904730000")
    )


def test_natural_language_theme_filter_is_a_hard_structured_anchor() -> None:
    repository = ReadOnlyRepository.open_manifest(BUILD_ROOT / "build-manifest.json")
    config = HybridConfig.from_toml(ROOT / "config" / "rag" / "hybrid-p2_2.toml")
    service = SearchService(
        repository,
        hybrid_engine=HybridEngine(config, enabled=True),
    )
    try:
        plan = service.planner.plan(
            SearchRequest(
                "哪件传奇剑的攻击确实带有火焰属性",
                entity_types=("weapon",),
            )
        )
        candidates = service.retrievers["structured"].retrieve(plan.request)
        annotated = service._annotate_admission(
            candidates,
            plan,
            channel="structured",
        )
    finally:
        repository.close()

    target = next(
        candidate
        for candidate in annotated
        if candidate.entity_id == "er:weapon:2140000"
    )
    assert target.diagnostics["admission_class"] == "hard_anchor"
    assert target.evidence_ids == ("tag:f3300644bbda2264d854",)


def test_theme_filter_survives_a_coverage_pass_without_repeated_cue() -> None:
    repository = ReadOnlyRepository.open_manifest(BUILD_ROOT / "build-manifest.json")
    config = HybridConfig.from_toml(ROOT / "config" / "rag" / "hybrid-p2_2.toml")
    service = SearchService(
        repository,
        hybrid_engine=HybridEngine(config, enabled=True),
    )
    try:
        plan = service.planner.plan(
            SearchRequest(
                "哪件传奇剑的攻击确实带有火焰属性",
                entity_types=("weapon",),
            )
        )
        step = plan.coverage_passes[0]
        pass_request = SearchRequest(
            step.query,
            entity_types=plan.request.entity_types,
            content_scope=plan.request.content_scope,
            stat_context=plan.request.stat_context,
            limit=plan.request.limit,
            require_all_terms=step.require_all_terms,
            filters=plan.request.filters,
            limit_per_group=plan.request.limit_per_group,
        )
        candidates = service.retrievers["structured"].retrieve(pass_request)
    finally:
        repository.close()

    target = next(
        candidate
        for candidate in candidates
        if candidate.entity_id == "er:weapon:2140000"
    )
    assert target.evidence_ids == ("tag:f3300644bbda2264d854",)
