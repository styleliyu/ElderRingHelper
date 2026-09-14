from __future__ import annotations

from pathlib import Path

import pytest

import elden_rag.evaluation.p24_warm_path as p24_warm_path
from elden_rag.application import SearchService
from elden_rag.evaluation.p24_warm_path import (
    _REQUIRED_QUERY_STAGES,
    _evaluated_rows_with_timings,
    _run_service,
    _sha256,
    _cold_gate,
    _timing_gate,
    _warm_gate,
    compare_p24_equivalence,
    load_p24_manifest,
    load_p24_plan,
    load_p24_suite,
    run_p24_performance,
)
from elden_rag.retrieval import (
    Candidate,
    EvidenceContract,
    HybridConfig,
    HybridEngine,
    HydrationResult,
    SearchRequest,
)
from elden_rag.storage import ReadOnlyRepository


ROOT = Path(__file__).resolve().parents[3]
BUILD_ROOT = ROOT / "artifacts" / "rag" / "p1-4529453fc01e697b"


def _query_stages() -> dict[str, float]:
    values = {name: 1.0 for name in _REQUIRED_QUERY_STAGES}
    values["total"] = 7.0
    values["unattributed_ms"] = 0.0
    return values


def test_p24_evaluated_rows_keep_boundaries_and_timing_diagnostics() -> None:
    evaluated = {
        "per_query": [
            {
                "query_id": "q1",
                "boundaries": {"boundary_errors": 0},
                "ranked_entity_ids": ["entity:one"],
            }
        ]
    }
    raw_rows = {
        "q1": {
            "query_id": "q1",
            "stage_timings_ms": _query_stages(),
            "timing_integrity": {"within_total_5_percent": True},
        }
    }

    rows = _evaluated_rows_with_timings(evaluated, raw_rows)

    assert rows["q1"]["boundaries"] == {"boundary_errors": 0}
    assert rows["q1"]["stage_timings_ms"] == _query_stages()


def test_p24_run_service_uses_merged_rows_for_gates_and_equivalence(monkeypatch) -> None:
    raw_row = {"query_id": "q1", "stage_timings_ms": _query_stages()}
    evaluated_row = {
        "query_id": "q1",
        "boundaries": {"boundary_errors": 0},
        "ranked_entity_ids": ["entity:one"],
    }

    monkeypatch.setattr(p24_warm_path, "_request", lambda record: object())
    monkeypatch.setattr(
        p24_warm_path,
        "_response_row",
        lambda response, *, elapsed_ms: dict(raw_row),
    )
    monkeypatch.setattr(
        p24_warm_path,
        "_evaluate_rows",
        lambda records, rows, *, repository, output_k: {
            "per_query": [dict(evaluated_row)],
            "metrics": {},
        },
    )

    class Service:
        def search(self, request):
            return object()

    result = _run_service(
        ({"query_id": "q1"},),
        service=Service(),  # type: ignore[arg-type]
        repository=object(),  # type: ignore[arg-type]
    )

    assert result["per_query"][0] == result["rows"]["q1"]
    assert result["rows"]["q1"]["boundaries"] == {"boundary_errors": 0}
    assert result["rows"]["q1"]["stage_timings_ms"] == _query_stages()


def test_p24_plan_manifest_and_fixed_config_are_bound() -> None:
    plan = load_p24_plan(ROOT / "evals" / "p2_4" / "experiment-plan.yaml")
    manifest = load_p24_manifest(plan=plan)
    config = HybridConfig.from_toml(ROOT / "config" / "rag" / "hybrid-p2_4.toml")

    assert len(load_p24_suite(plan=plan)) == 32
    assert plan["status"] == "pre_registered_frozen"
    assert plan["acceptance"]["path"] is None
    assert manifest["acceptance"]["metadata_only_in_workspace"] is True
    assert config.enabled is False
    assert config.stage_timing is True
    assert (config.rrf_k, config.fetch_k, config.vector_search_k, config.output_k) == (
        60,
        20,
        200,
        20,
    )


def test_hydration_rows_are_read_only_and_projection_reuses_them() -> None:
    result = HydrationResult(
        candidates=(),
        evidence_by_entity={},
        rejected={},
        contract=EvidenceContract("test", ("description",)),
        evidence_rows_by_id={
            "evidence:one": {
                "evidence_type": "chunk",
                "entity_ids": ["entity:one"],
            }
        },
    )

    with pytest.raises(TypeError):
        result.evidence_rows_by_id["evidence:two"] = {}  # type: ignore[index]
    with pytest.raises(TypeError):
        result.evidence_rows_by_id["evidence:one"]["text"] = "mutate"  # type: ignore[index]

    class Repository:
        def __init__(self) -> None:
            self.calls: list[tuple[str, ...]] = []

        def get_evidence_many(self, evidence_ids: tuple[str, ...]) -> dict[str, dict[str, str]]:
            self.calls.append(tuple(evidence_ids))
            return {
                evidence_id: {"evidence_type": "chunk", "entity_ids": ["entity:two"]}
                for evidence_id in evidence_ids
            }

    repository = Repository()
    service = object.__new__(SearchService)
    service.repository = repository
    service.reuse_hydrated_evidence = True

    evidence_map, diagnostics = service._projection_evidence_map(
        ("evidence:one", "evidence:two"),
        hydration=result,
    )

    assert repository.calls == [("evidence:two",)]
    assert set(evidence_map) == {"evidence:one", "evidence:two"}
    assert diagnostics["reused_count"] == 1
    assert diagnostics["repository_read_count"] == 1


def test_p24_stage_timing_is_opt_in_and_has_bounded_integrity() -> None:
    repository = ReadOnlyRepository.open_manifest(BUILD_ROOT / "build-manifest.json")
    config = HybridConfig.from_toml(ROOT / "config" / "rag" / "hybrid-p2_4.toml")
    detailed = SearchService(
        repository,
        hybrid_engine=HybridEngine(config, enabled=True),
        detailed_timing=True,
    )
    try:
        response = detailed.search(SearchRequest("菈妮", entity_types=("character",)))
    finally:
        repository.close()

    diagnostics = response.query_plan["diagnostics"]
    stages = diagnostics["stage_timings_ms"]
    assert set(_REQUIRED_QUERY_STAGES) <= set(stages)
    assert all(float(stages[name]) >= 0.0 for name in _REQUIRED_QUERY_STAGES if name != "unattributed_ms")
    assert diagnostics["timing_integrity"]["within_total_5_percent"] is True
    assert abs(float(stages["unattributed_ms"])) <= float(stages["total"]) * 0.05

    plain_repository = ReadOnlyRepository.open_manifest(BUILD_ROOT / "build-manifest.json")
    plain = SearchService(plain_repository)
    try:
        plain_response = plain.search(SearchRequest("菈妮", entity_types=("character",)))
    finally:
        plain_repository.close()
    assert "stage_timings_ms" not in plain_response.query_plan["diagnostics"]


def test_p24_hybrid_request_reads_each_hydrated_evidence_batch_once() -> None:
    repository = ReadOnlyRepository.open_manifest(BUILD_ROOT / "build-manifest.json")
    calls: list[tuple[str, ...]] = []
    original_get_many = repository.get_evidence_many

    def counted_get_many(evidence_ids):
        calls.append(tuple(evidence_ids))
        return original_get_many(evidence_ids)

    repository.get_evidence_many = counted_get_many  # type: ignore[method-assign]
    config = HybridConfig.from_toml(ROOT / "config" / "rag" / "hybrid-p2_4.toml")

    class VectorStub:
        def retrieve(self, request):
            return (
                Candidate(
                    entity_id="er:weapon:2140000",
                    channel="vector",
                    matched_fields=("semantic",),
                    raw_score=1.0,
                    evidence_ids=("tag:f3300644bbda2264d854",),
                    build_id=repository.build_id,
                    diagnostics={"entity_type": "weapon"},
                ),
            )

    service = SearchService(
        repository,
        hybrid_engine=HybridEngine(config, enabled=True),
        vector_retriever=VectorStub(),  # type: ignore[arg-type]
        detailed_timing=True,
    )
    try:
        response = service.search(
            SearchRequest(
                "哪件传奇剑的攻击确实带有火焰属性",
                entity_types=("weapon",),
            )
        )
    finally:
        repository.close()

    assert len(calls) == 1
    diagnostics = response.query_plan["diagnostics"]
    assert diagnostics["evidence_projection"]["reused_count"] >= 1
    assert diagnostics["evidence_projection"]["repository_read_count"] == 0


def test_p24_timing_and_process_gates_fail_closed() -> None:
    plan = load_p24_plan()
    valid_row = {
        "query_id": "q1",
        "stage_timings_ms": _query_stages(),
    }
    passed, details = _timing_gate({"per_query": [valid_row]}, required_query_ids=("q1",))
    assert passed is True
    assert details["checks"]["timing_integrity"] is True

    failed, _ = _timing_gate({"per_query": [{"query_id": "q1"}]}, required_query_ids=("q1",))
    assert failed is False

    warm_sample = {
        "p95_ms": 100.0,
        "query_count": 32,
        "stage_coverage": True,
        "stage_timings_ms": _query_stages(),
    }
    cold_sample = {
        "process_start_to_first_result_ms": 1000.0,
        "peak_rss_bytes": 512 * 1024 * 1024,
        "working_disk_bytes": 128 * 1024 * 1024,
        "stage_timings_ms": {
            "repository": 1.0,
            "model": 1.0,
            "vector_backend": 1.0,
            "search_service": 1.0,
            "first_request": 1.0,
        },
    }
    assert _warm_gate([warm_sample] * 3, plan)[0] is True
    assert _cold_gate([cold_sample] * 5, plan)[0] is True
    assert _warm_gate([warm_sample] * 2, plan)[0] is False
    assert _cold_gate([cold_sample] * 4, plan)[0] is False


def test_p24_equivalence_ignores_only_small_float_serialization_noise() -> None:
    before = {
        "q": {
            "actual_status": "results",
            "ranked_entity_ids": ["entity:one"],
            "ranked_scores": [0.123456789],
            "evidence_ids": {"entity:one": ["evidence:one"]},
            "boundaries": {"boundary_errors": 0},
            "degraded_reason": None,
            "retrieval_profile": "hybrid",
            "backend": "numpy_mmap_sidecar",
        }
    }
    after = {"q": {**before["q"], "ranked_scores": [0.123456790]}}
    assert compare_p24_equivalence(before, after)["passed"] is True


def test_p24_performance_report_is_fail_closed_without_real_samples(tmp_path: Path) -> None:
    dev_report = tmp_path / "p2_4-dev.json"
    dev_report.write_text(
        '{"report_version":"p2_4-dev-v1","status":"selected",'
        f'"bindings":{{"plan_sha256":"{_sha256(ROOT / "evals" / "p2_4" / "experiment-plan.yaml")}"}}}}\n',
        encoding="utf-8",
    )
    report = run_p24_performance(
        dev_report_path=dev_report,
        report_path=tmp_path / "p2_4-performance.json",
        warm_samples=[],
        cold_samples=[],
    )
    assert report["status"] == "no_candidate"
    assert report["acceptance_authorized"] is False
    assert report["joint_gate_passed"] is False
