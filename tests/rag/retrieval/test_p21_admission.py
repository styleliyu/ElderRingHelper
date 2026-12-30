from __future__ import annotations

from dataclasses import dataclass
import hashlib
import json
from pathlib import Path

import numpy as np
import pytest

from elden_rag.application import SearchService
from elden_rag.config import Profile
from elden_rag.retrieval import (
    Candidate,
    EvidenceHydrator,
    FusedCandidate,
    HybridConfig,
    HybridEngine,
    QueryPlanner,
    SearchRequest,
    evidence_contract_for_plan,
    fuse_protected_candidates,
    vector_route_allowed,
)
from elden_rag.retrieval.embedding import EmbeddingCandidate, EmbeddingProtocol
from elden_rag.storage import (
    FlatQdrantIndexBuilder,
    FlatQdrantVectorStore,
    NumpyVectorIndexBuilder,
    NumpyVectorStore,
    ReadOnlyRepository,
)


ROOT = Path(__file__).resolve().parents[3]
BUILD_ROOT = ROOT / "artifacts" / "rag" / "p1-4529453fc01e697b"


@pytest.mark.parametrize("values", [[], [{"z": "中文", "a": [None, False, 1.25]}],
                                    [{"nested": {"b": 2, "a": 1}}] * 2050])
def test_incremental_payload_digest_preserves_existing_manifest_bytes(values):
    from elden_rag.storage.vector_store import _sha256_json_sequence

    previous_bytes = json.dumps(values, ensure_ascii=False, sort_keys=True, separators=(",", ":")).encode("utf-8")
    assert _sha256_json_sequence(values) == hashlib.sha256(previous_bytes).hexdigest()


def _candidate(entity_id: str, channel: str, score: float, *, exact: bool = False) -> Candidate:
    diagnostics = {"entity_type": "weapon", "matched_terms": ("目标",)}
    if exact:
        diagnostics["matched_values"] = ("目标",)
    return Candidate(
        entity_id=entity_id,
        channel=channel,  # type: ignore[arg-type]
        matched_fields=(channel,),
        raw_score=score,
        evidence_ids=(f"evidence:{entity_id}",),
        build_id="p21-fixture-build",
        diagnostics=diagnostics,
    )


def _candidate_plan(entity_id: str = "entity:one") -> FusedCandidate:
    return FusedCandidate(
        entity_id=entity_id,
        build_id="p21-fixture-build",
        score=1.0,
        channels=("bm25",),
        matched_fields=("text",),
        evidence_ids=("evidence:foreign",),
        diagnostics={"entity_type": "weapon"},
    )


def _protocol() -> EmbeddingProtocol:
    return EmbeddingProtocol(
        protocol_version="p2_1-embedding-v1",
        device="cpu",
        dtype="float32",
        max_input_tokens=512,
        primary_batch_size=2,
        fallback_batch_sizes=(1,),
        query_instruction_modes=("plain",),
        official_zh_retrieval_instruction="为这个句子生成表示以用于检索相关文章：",
    )


def _model() -> EmbeddingCandidate:
    return EmbeddingCandidate(
        candidate_id="p21-fixture",
        model_id="fixture/p21",
        revision="a" * 40,
        embedding_dimension=4,
        max_sequence_length=512,
    )


def _vector_inputs() -> tuple[tuple[dict[str, object], ...], np.ndarray, dict[str, dict[str, object]], dict[str, set[str]]]:
    chunks = (
        {
            "chunk_id": "chunk:00000000000000000000000000000001",
            "evidence_id": "evidence:00000000000000000000000000000001",
            "entity_ids": ("entity:base",),
            "publicly_releasable": True,
        },
        {
            "chunk_id": "chunk:00000000000000000000000000000002",
            "evidence_id": "evidence:00000000000000000000000000000002",
            "entity_ids": ("entity:dlc",),
            "publicly_releasable": True,
        },
        {
            "chunk_id": "chunk:00000000000000000000000000000003",
            "evidence_id": "evidence:00000000000000000000000000000003",
            "entity_ids": ("entity:dlc", "entity:pvp"),
            "publicly_releasable": True,
        },
    )
    vectors = np.asarray(
        ((1.0, 0.0, 0.0, 0.0), (0.0, 1.0, 0.0, 0.0), (0.8, 0.6, 0.0, 0.0)),
        dtype=np.float32,
    )
    entities = {
        "entity:base": {"entity_type": "weapon", "is_dlc": False},
        "entity:dlc": {"entity_type": "weapon", "is_dlc": True},
        "entity:pvp": {"entity_type": "incantation", "is_dlc": False},
    }
    stats = {
        "entity:base": {"shared", "pve"},
        "entity:dlc": {"shared", "pve"},
        "entity:pvp": {"pvp"},
    }
    return chunks, vectors, entities, stats


def test_p21_config_is_versioned_and_disabled_by_default() -> None:
    config = HybridConfig.from_toml(ROOT / "config" / "rag" / "hybrid-p2_1.toml")

    assert config.schema_version == 2
    assert config.enabled is False
    assert config.admission_mode == "protected_incremental"
    assert config.protected_channels == ("exact", "structured", "bm25")
    assert config.backend == "numpy_mmap_sidecar"
    assert config.evidence_hydration is True
    assert "entity_detail" in config.vector_intents


def test_protected_admission_keeps_all_p1_entities_ahead_of_vector_only_entities() -> None:
    config = HybridConfig.from_toml(ROOT / "config" / "rag" / "hybrid-p2_1.toml")
    result = fuse_protected_candidates(
        {
            "exact": (_candidate("entity:exact", "exact", 1.0, exact=True),),
            "bm25": (_candidate("entity:p1", "bm25", 1.0),),
            "vector": (
                _candidate("entity:vector", "vector", 100.0),
                _candidate("entity:exact", "vector", 99.0),
            ),
        },
        config=config,
        query="目标",
        query_terms=("目标",),
        build_id="p21-fixture-build",
    )

    assert [candidate.entity_id for candidate in result.candidates] == [
        "entity:exact",
        "entity:p1",
        "entity:vector",
    ]
    assert result.candidates[0].channels == ("exact", "vector")
    assert result.candidates[0].diagnostics["vector_admitted"] is True
    assert result.mode == "protected_incremental"


def test_p21_route_skips_explicit_pvp_even_when_intent_is_registered() -> None:
    config = HybridConfig.from_toml(ROOT / "config" / "rag" / "hybrid-p2_1.toml")

    class Plan:
        intent = "structured_filter"
        is_empty = False
        is_ambiguous = False
        stat_context = "pvp"

    assert not vector_route_allowed(Plan(), config)


def test_entity_detail_contract_keeps_description_when_theme_is_only_an_inferred_filter() -> None:
    plan = QueryPlanner().plan(
        SearchRequest(
            "能同时施展夜之魔法与火焰攻击的传说宝剑是哪一把",
            entity_types=("weapon",),
        )
    )

    contract = evidence_contract_for_plan(plan)

    assert plan.intent.value == "entity_detail"
    assert contract.evidence_types == ("description", "entity_name", "alias", "npc_dialogue", "world_text", "location")


@pytest.mark.parametrize("query,entity_types,filters,accepted", [
    ("资料", (), {}, True),
    ("古塔", (), {}, False),
    ("火焰", ("location",), {}, True),
    ("火焰", ("location",), {"stat_field": "fp_cost"}, False),
])
def test_linked_dialogue_supports_content_and_scoped_text_but_not_a_location_claim(query, entity_types, filters, accepted) -> None:
    class Repository:
        public_only = False

        def get_entity(self, entity_id):
            return {"entity_id": entity_id, "entity_type": "location", "is_dlc": False}

        def get_evidence(self, evidence_id):
            return {
                "evidence_type": "chunk", "content_type": "dialogue",
                "entity_ids": ["entity:one"], "sources": [{"source_id": "source:one"}],
            }

        def chunks_for_entity(self, entity_id, *, limit=10000):
            return ()

    plan = QueryPlanner().plan(SearchRequest(query, entity_types=entity_types, filters=filters))
    result = EvidenceHydrator(Repository()).hydrate(plan, (_candidate_plan(),))
    assert bool(result.candidates) is accepted
    assert bool(result.rejected) is not accepted


def test_relation_paraphrase_returns_confirmed_relation_evidence() -> None:
    repository = ReadOnlyRepository.open_manifest(BUILD_ROOT / "build-manifest.json")
    service = SearchService(repository)
    try:
        response = service.search(
            SearchRequest(
                "半狼布莱泽侍奉的主人是哪位女巫",
                entity_types=("character",),
                limit=20,
                limit_per_group=20,
            )
        )
    finally:
        repository.close()

    rows = [
        item
        for group in response.groups
        for item in group.results
    ]
    assert {item.entity_id for item in rows[:2]} == {
        "er:npc:121600",
        "er:npc:110600",
    }
    assert all(
        any(evidence.evidence_id == "rel:blaidd:serves:ranni" for evidence in item.evidence)
        for item in rows[:2]
    )


def test_numpy_and_flat_qdrant_backends_have_equivalent_filtered_chunks(qdrant_dir: Path) -> None:
    chunks, vectors, entities, stats = _vector_inputs()
    model = _model()
    protocol = _protocol()
    common = {
        "plan_id": "p2_1-fixture-plan",
        "build_id": "p21-fixture-build",
        "chunk_schema_sha256": "b" * 64,
        "candidate": model,
        "protocol": protocol,
        "query_instruction_mode": "plain",
        "vector_top_k": 20,
        "database_sha256": "c" * 64,
        "plan_sha256": "d" * 64,
    }
    numpy_result = NumpyVectorIndexBuilder(
        vectors_path=qdrant_dir / "numpy" / "vectors.npy",
        sidecar_path=qdrant_dir / "numpy" / "sidecar.json",
        manifest_path=qdrant_dir / "numpy" / "vector-manifest.json",
        **common,
    ).build(chunks, vectors, entities=entities, stats_by_entity=stats)
    flat_result = FlatQdrantIndexBuilder(
        qdrant_path=qdrant_dir / "flat" / "qdrant",
        manifest_path=qdrant_dir / "flat" / "vector-manifest.json",
        **common,
    ).build(chunks, vectors, entities=entities, stats_by_entity=stats)

    with NumpyVectorStore.open(numpy_result.manifest_path) as numpy_store:
        numpy_hits = numpy_store.search(
            np.asarray([1.0, 0.0, 0.0, 0.0], dtype=np.float32),
            limit=20,
            entity_types=("weapon",),
            content_scope="base",
            stat_context="default_pve",
        )
        scoped_numpy = numpy_store.search(vectors[0], limit=1, allowed_entity_ids=frozenset({"entity:dlc"}))
        empty_numpy = numpy_store.search(vectors[0], limit=1, allowed_entity_ids=frozenset())
        mixed_numpy = numpy_store.search(vectors[0], limit=1, entity_types=("weapon",),
                                        allowed_entity_ids=frozenset({"entity:pvp"}))
    with FlatQdrantVectorStore.open(flat_result.manifest_path) as flat_store:
        flat_hits = flat_store.search(
            np.asarray([1.0, 0.0, 0.0, 0.0], dtype=np.float32),
            limit=20,
            entity_types=("weapon",),
            content_scope="base",
            stat_context="default_pve",
        )
        scoped_flat = flat_store.search(vectors[0], limit=1, allowed_entity_ids=frozenset({"entity:dlc"}))
        empty_flat = flat_store.search(vectors[0], limit=1, allowed_entity_ids=frozenset())
        mixed_flat = flat_store.search(vectors[0], limit=1, entity_types=("weapon",),
                                      allowed_entity_ids=frozenset({"entity:pvp"}))

    assert [hit.chunk_id for hit in numpy_hits] == ["chunk:00000000000000000000000000000001"]
    assert [hit.chunk_id for hit in flat_hits] == ["chunk:00000000000000000000000000000001"]
    assert all("text" not in hit.payload and "source_refs" not in hit.payload for hit in flat_hits)
    assert [hit.chunk_id for hit in scoped_numpy] == [hit.chunk_id for hit in scoped_flat] == [
        "chunk:00000000000000000000000000000003"]
    assert empty_numpy == empty_flat == mixed_numpy == mixed_flat == ()


@pytest.mark.parametrize("corrupt", ["nan", "vector", "payload"])
def test_numpy_startup_still_rejects_corruption_after_first_block(tmp_path, corrupt):
    from elden_rag.storage.vector_store import VectorStoreIntegrityError

    chunks, vectors, entities, stats = _vector_inputs()
    many_chunks = tuple({**chunks[0], "chunk_id": f"chunk:{index:032x}"} for index in range(2050))
    result = NumpyVectorIndexBuilder(
        vectors_path=tmp_path / "vectors.npy", sidecar_path=tmp_path / "sidecar.json",
        manifest_path=tmp_path / "vector-manifest.json", plan_id="fixture", build_id="fixture",
        chunk_schema_sha256="b" * 64, candidate=_model(), protocol=_protocol(),
        query_instruction_mode="plain", vector_top_k=20, database_sha256="c" * 64, plan_sha256="d" * 64,
    ).build(many_chunks, np.tile(vectors[0], (2050, 1)), entities=entities, stats_by_entity=stats)
    if corrupt == "payload":
        path = tmp_path / "sidecar.json"
        sidecar = json.loads(path.read_text(encoding="utf-8"))
        sidecar["payloads"][1024]["publicly_releasable"] = False
        path.write_text(json.dumps(sidecar), encoding="utf-8")
        expected = "payload sidecar differs"
    else:
        matrix = np.load(tmp_path / "vectors.npy", mmap_mode="r+")
        matrix[1024, 0] = np.nan if corrupt == "nan" else 0.25
        matrix.flush()
        del matrix
        expected = "non-finite" if corrupt == "nan" else "vectors differ"
    with pytest.raises(VectorStoreIntegrityError, match=expected):
        NumpyVectorStore.open(result.manifest_path)


def test_evidence_hydrator_rejects_foreign_or_missing_evidence() -> None:
    @dataclass
    class Repository:
        public_only: bool = False

        def get_entity(self, entity_id: str) -> dict[str, object] | None:
            return {"entity_id": entity_id, "entity_type": "weapon", "is_dlc": False}

        def get_evidence(self, evidence_id: str) -> dict[str, object] | None:
            if evidence_id == "evidence:foreign":
                return {
                    "evidence_type": "chunk",
                    "content_type": "item_description",
                    "entity_ids": ["entity:other"],
                    "sources": [{"source_id": "source:1"}],
                }
            return None

        def chunks_for_entity(self, entity_id: str, *, limit: int = 10000) -> tuple[dict[str, object], ...]:
            return ()

        def iter_facts(self):
            return iter(())

        def iter_stats(self):
            return iter(())

        def iter_acquisitions(self):
            return iter(())

        def relations_for_entity(self, entity_id: str, *, limit: int = 10000):
            return ()

    plan = QueryPlanner().plan(SearchRequest("资料"))
    result = EvidenceHydrator(Repository()).hydrate(plan, (_candidate_plan(),))

    assert result.candidates == ()
    assert result.rejected == {"entity:one": "missing_or_invalid_evidence"}


@pytest.mark.parametrize("public_only", [False, True])
def test_prefetched_chunks_avoid_rereads_with_identical_ownership_and_privacy_checks(public_only) -> None:
    class Repository:
        def __init__(self, complete):
            self.complete = complete
            self.public_only = public_only
            self.calls = []
            self.rows = {
                evidence_id: {
                    "chunk_id": "chunk:" + evidence_id,
                    "evidence_id": evidence_id, "content_type": "item_description",
                    "entity_ids": [owner], "sources": [{"source_id": "local"}],
                    "text": "source text", "title": "目标", "publicly_releasable": visible,
                }
                for evidence_id, owner, visible in (
                    ("evidence:foreign", "entity:other", 1),
                    ("evidence:owned", "entity:one", 0),
                )
            }

        def get_entity(self, entity_id):
            return {"entity_id": entity_id, "entity_type": "weapon", "name_zh": "目标", "is_dlc": False}

        def chunks_for_entities(self, entity_ids, *, limit):
            rows = tuple(self.rows.values()) if self.complete else tuple(
                {"evidence_id": eid} for eid in self.rows
            )
            return {eid: rows for eid in entity_ids}

        def get_evidence_many(self, evidence_ids):
            self.calls.append(tuple(evidence_ids))
            return {eid: {"evidence_type": "chunk", **self.rows[eid]} for eid in evidence_ids if eid in self.rows}

    plan = QueryPlanner().plan("资料")
    complete, identifiers = Repository(True), Repository(False)
    reused = EvidenceHydrator(complete).hydrate(plan, (_candidate_plan(),))
    reread = EvidenceHydrator(identifiers).hydrate(plan, (_candidate_plan(),))
    assert reused.evidence_by_entity == reread.evidence_by_entity
    assert reused.rejected == reread.rejected
    assert bool(reused.candidates) is not public_only
    assert complete.calls == []
    assert len(identifiers.calls) == 1
    if not public_only:
        assert reused.candidates[0].evidence_ids == ("evidence:owned",)


def test_descriptive_search_keeps_typo_index_lazy() -> None:
    with ReadOnlyRepository.open_manifest(BUILD_ROOT / "build-manifest.json") as repository:
        service = SearchService(repository)
        response = service.search(SearchRequest("能同时施展夜之魔法与火焰攻击的传说宝剑是哪一把"))
        assert response.query_plan["intent"] == "entity_detail"
        assert service.retrievers["exact"]._fuzzy_index is None


def test_misspelled_names_are_suggestions_and_do_not_become_answer_evidence():
    from elden_rag.answering import AnswerService, FakeProvider

    with ReadOnlyRepository.open_manifest(BUILD_ROOT / "build-manifest.json") as repository:
        service = SearchService(repository)
        exact = service.search(SearchRequest("夜与火之剑"))
        assert exact.total > 0
        typo = service.search(SearchRequest("夜与火剑"))
        assert typo.total == 0 and typo.status == "no_results"
        assert any(row.entity_id == "er:weapon:2140000" for row in typo.weak_results)
        assert all("fuzzy" in row.hit_channels for row in typo.weak_results)
        bundle = AnswerService(FakeProvider(), search_service=service)._bundle_from_search_response(typo)
        assert not bundle.evidence
        assert bundle.diagnostics["filters"]["include_weak"] is False
        unrelated = service.search(SearchRequest("卫星爆米花护符"))
        assert unrelated.total == unrelated.weak_total == 0


def test_numpy_topk_preserves_all_boundary_ties_and_filtered_order(tmp_path) -> None:
    payloads = [{"publicly_releasable": True, "entity_records": [{
        "entity_id": f"entity:{i}", "entity_type": "weapon", "is_dlc": False,
        "stat_contexts": ["shared"],
    }]} for i in range(4)]
    with NumpyVectorStore(vectors_path=tmp_path / "vectors.npy", sidecar_path=tmp_path / "sidecar.json",
                          manifest_path=tmp_path / "manifest.json", manifest={"dimension": 2},
                          vectors=np.asarray([[1, 0]] * 4, dtype=np.float32),
                          chunk_ids=("z", "a", "m", "b"), point_ids=("z", "a", "m", "b"), payloads=payloads) as store:
        assert [hit.point_id for hit in store.search([1, 0], limit=2)] == ["a", "b"]
        scoped = store.search([1, 0], limit=1, allowed_entity_ids=frozenset({"entity:0", "entity:2"}))
        assert [hit.point_id for hit in scoped] == ["m"]


@pytest.mark.parametrize("public_only", [False, True])
def test_cached_alias_metadata_and_point_evidence_reads_keep_ownership(public_only) -> None:
    with ReadOnlyRepository.open_manifest(BUILD_ROOT / "build-manifest.json", public_only=public_only) as repository:
        first = repository.find_alias_mentions("Ranni的资料")
        assert first
        original_name = first[0]["entity"]["name_zh"]
        first[0]["entity"]["name_zh"] = "caller mutation"
        assert repository.find_alias_mentions("Ranni的资料")[0]["entity"]["name_zh"] == original_name
        with ReadOnlyRepository.open_manifest(BUILD_ROOT / "build-manifest.json") as private:
            row = private.chunks_for_entity("er:weapon:2140000", limit=1)[0]
        by_id = repository.get_evidence(row["evidence_id"])
        by_chunk = repository.get_evidence(row["chunk_id"])
        batch = repository.get_evidence_many((row["evidence_id"], row["chunk_id"]))
        if public_only and not row["publicly_releasable"]:
            assert by_id is by_chunk is None
            assert batch == {}
            return
        assert by_id == by_chunk == batch[row["evidence_id"]] == batch[row["chunk_id"]]
        assert by_id["entity_ids"] == row["entity_ids"]


def test_enabled_hybrid_does_not_call_vector_for_exact_identity() -> None:
    repository = ReadOnlyRepository.open_manifest(BUILD_ROOT / "build-manifest.json")

    class DisabledByGuardVector:
        calls = 0

        def retrieve(self, request: SearchRequest):
            self.calls += 1
            return ()

    vector = DisabledByGuardVector()
    config = HybridConfig.from_toml(ROOT / "config" / "rag" / "hybrid-p2_1.toml")
    service = SearchService(
        repository,
        profile=Profile.LOCAL_FULL,
        hybrid_engine=HybridEngine(config, enabled=True),
        vector_retriever=vector,  # type: ignore[arg-type]
    )
    try:
        response = service.search(SearchRequest("Ranni"))
    finally:
        repository.close()

    assert vector.calls == 0
    assert response.retrieval_profile == "p1"
    assert response.backend == "p1"


def test_disabled_hybrid_does_not_open_a_supplied_vector_manifest() -> None:
    service = SearchService.open(
        output_root=ROOT / "artifacts" / "rag",
        hybrid_config_path=ROOT / "config" / "rag" / "hybrid-p2_1.toml",
        vector_manifest_path=ROOT / "artifacts" / "missing-p2_1-vector-manifest.json",
        hybrid_enabled=False,
    )
    try:
        assert service.hybrid_engine is not None
        assert service.hybrid_engine.enabled is False
        assert service.vector_retriever is None
    finally:
        service.close()
