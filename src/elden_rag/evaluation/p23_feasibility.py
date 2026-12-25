"""Fail-closed P2.3 correctness and runtime feasibility probe."""

from __future__ import annotations

from collections.abc import Mapping, Sequence
import hashlib
import json
import os
from pathlib import Path
import subprocess
import sys
import time
from typing import Any

from elden_rag.evaluation.search_sources import SEARCH_CODE_PATHS
from elden_rag.application import SearchService
from elden_rag.evaluation.p22_benchmark import (
    _directory_size,
    _evaluate_rows,
    _process_peak_rss_bytes,
    _request,
    _response_row,
)
from elden_rag.retrieval.embedding import (
    EmbeddingCandidate,
    EmbeddingProtocol,
    OnnxEmbeddingAdapter,
    SentenceTransformerEmbeddingAdapter,
)
from elden_rag.retrieval.hybrid import HybridConfig, HybridEngine
from elden_rag.retrieval.vector import VectorRetriever
from elden_rag.storage import ReadOnlyRepository


_ROOT = Path(__file__).resolve().parents[3]
_BUILD_ID = "p1-4529453fc01e697b"
_DEFAULT_PLAN = _ROOT / "evals" / "p2_3" / "experiment-plan.yaml"
_DEFAULT_CONFIG = _ROOT / "config" / "rag" / "hybrid-p2_3.toml"
_DEFAULT_VECTOR = (
    _ROOT
    / "artifacts"
    / "rag"
    / _BUILD_ID
    / "p2_2"
    / "numpy_mmap_sidecar"
    / "vector-manifest.json"
)


class P23FeasibilityError(RuntimeError):
    """Raised before a P2.3 probe can claim a valid result."""


def _sha256(path: Path) -> str:
    digest = hashlib.sha256()
    with path.open("rb") as handle:
        for block in iter(lambda: handle.read(1024 * 1024), b""):
            digest.update(block)
    return digest.hexdigest()


def _load_json(path: Path) -> dict[str, Any]:
    try:
        value = json.loads(path.read_text(encoding="utf-8"))
    except (OSError, json.JSONDecodeError) as exc:
        raise P23FeasibilityError(f"invalid P2.3 JSON document: {path.name}") from exc
    if not isinstance(value, dict):
        raise P23FeasibilityError(f"P2.3 document must be an object: {path.name}")
    return value


def load_p23_plan(path: Path | str = _DEFAULT_PLAN) -> dict[str, Any]:
    plan_path = Path(path).resolve()
    plan = _load_json(plan_path)
    if plan.get("plan_id") != "p2_3-hybrid-feasibility-v1":
        raise P23FeasibilityError("unsupported P2.3 plan")
    design = plan.get("design_contract")
    if not isinstance(design, Mapping):
        raise P23FeasibilityError("P2.3 plan has no design contract")
    design_path = (_ROOT / str(design.get("design_path") or "")).resolve()
    if not design_path.is_relative_to(_ROOT) or _sha256(design_path) != design.get("design_sha256"):
        raise P23FeasibilityError("P2.3 design hash mismatch")
    frozen = plan.get("frozen_inputs")
    if not isinstance(frozen, Mapping) or frozen.get("formal_profile") != "p1":
        raise P23FeasibilityError("P2.3 frozen input contract is invalid")
    for path_key, hash_key in (
        ("dev_path", "dev_sha256"),
        ("p2_2_dev_report", "p2_2_dev_report_sha256"),
        ("source_vector_manifest", "source_vector_manifest_sha256"),
    ):
        source = (_ROOT / str(frozen.get(path_key) or "")).resolve()
        if not source.is_relative_to(_ROOT) or _sha256(source) != frozen.get(hash_key):
            raise P23FeasibilityError(f"P2.3 frozen input hash mismatch: {path_key}")
    return plan


def _stage(plan: Mapping[str, Any], stage_id: str) -> Mapping[str, Any]:
    for value in plan.get("stages") or ():
        if isinstance(value, Mapping) and value.get("stage_id") == stage_id:
            return value
    raise P23FeasibilityError(f"P2.3 plan has no {stage_id} stage")


def _smoke_records(plan: Mapping[str, Any]) -> tuple[dict[str, Any], ...]:
    frozen = plan["frozen_inputs"]
    dev_path = (_ROOT / str(frozen["dev_path"])).resolve()
    records = [
        json.loads(line)
        for line in dev_path.read_text(encoding="utf-8").splitlines()
        if line.strip()
    ]
    by_id = {str(value["query_id"]): value for value in records}
    query_ids = tuple(str(value) for value in _stage(plan, "F1")["query_ids"])
    if len(by_id) != int(frozen["dev_records"]) or any(value not in by_id for value in query_ids):
        raise P23FeasibilityError("P2.3 smoke queries differ from the frozen dev set")
    return tuple(by_id[value] for value in query_ids)


def _open_runtime(
    repository: ReadOnlyRepository,
    *,
    config_path: Path,
    vector_manifest_path: Path,
    runtime_manifest_path: Path,
) -> tuple[SearchService, VectorRetriever, OnnxEmbeddingAdapter]:
    vector_manifest = _load_json(vector_manifest_path)
    candidate = EmbeddingCandidate.from_mapping(vector_manifest["candidate"])
    protocol = EmbeddingProtocol.from_mapping(vector_manifest["protocol"])
    adapter = OnnxEmbeddingAdapter(
        candidate,
        protocol,
        runtime_manifest_path=runtime_manifest_path,
    )
    vector = VectorRetriever.open(
        repository,
        manifest_path=str(vector_manifest_path),
        adapter=adapter,
    )
    service = SearchService(
        repository,
        hybrid_engine=HybridEngine(
            HybridConfig.from_toml(config_path),
            enabled=True,
        ),
        vector_retriever=vector,
    )
    return service, vector, adapter


def _run_smoke(
    records: Sequence[Mapping[str, Any]],
    *,
    service: SearchService,
    repository: ReadOnlyRepository,
) -> dict[str, Any]:
    rows: dict[str, Mapping[str, Any]] = {}
    for record in records:
        started = time.perf_counter()
        response = service.search(_request(record))
        rows[str(record["query_id"])] = _response_row(
            response,
            elapsed_ms=(time.perf_counter() - started) * 1000.0,
        )
    return _evaluate_rows(records, rows, repository=repository, output_k=20)


def _smoke_gate(result: Mapping[str, Any], plan: Mapping[str, Any]) -> tuple[bool, dict[str, bool]]:
    metrics = result["metrics"]
    gate = _stage(plan, "F1")["gate"]
    checks = {
        "required_recall_at_20": float(metrics.get("recall_at_20") or 0.0)
        >= float(gate["required_recall_at_20"]),
        "evidence_contract_pass_rate": float(
            metrics.get("evidence_contract_compliance") or 0.0
        )
        >= float(gate["evidence_contract_pass_rate"]),
        "forbidden_hits": int(metrics.get("forbidden_hits") or 0)
        <= int(gate["forbidden_hits_max"]),
        "boundary_errors": int(metrics.get("boundary_errors") or 0)
        <= int(gate["boundary_errors_max"]),
        "status_accuracy": float(metrics.get("status_accuracy") or 0.0)
        >= float(gate["status_accuracy"]),
    }
    return all(checks.values()), checks


def _equivalence(
    records: Sequence[Mapping[str, Any]],
    *,
    vector_manifest_path: Path,
    runtime_manifest_path: Path,
    model_cache_dir: Path,
) -> dict[str, Any]:
    import numpy as np

    manifest = _load_json(vector_manifest_path)
    candidate = EmbeddingCandidate.from_mapping(manifest["candidate"])
    protocol = EmbeddingProtocol.from_mapping(manifest["protocol"])
    instruction_mode = str(manifest["query_instruction_mode"])
    texts = tuple(str(value["query"]) for value in records)
    reference = SentenceTransformerEmbeddingAdapter(
        candidate,
        protocol,
        model_cache_dir=model_cache_dir,
        local_files_only=True,
    ).encode(
        texts,
        is_query=True,
        instruction_mode=instruction_mode,
        batch_size=len(texts),
    )
    candidate_vectors = OnnxEmbeddingAdapter(
        candidate,
        protocol,
        runtime_manifest_path=runtime_manifest_path,
    ).encode(
        texts,
        is_query=True,
        instruction_mode=instruction_mode,
        batch_size=len(texts),
    )
    cosine = np.sum(reference * candidate_vectors, axis=1)
    return {
        "queries": len(texts),
        "minimum_cosine": float(np.min(cosine)),
        "maximum_absolute_error": float(
            np.max(np.abs(reference - candidate_vectors))
        ),
    }


def _cold_worker(
    config_path: Path,
    vector_manifest_path: Path,
    runtime_manifest_path: Path,
    record: Mapping[str, Any],
) -> None:
    started = time.perf_counter()
    stages: dict[str, float] = {}
    repository: ReadOnlyRepository | None = None
    vector: VectorRetriever | None = None
    try:
        stage = time.perf_counter()
        repository = ReadOnlyRepository.open_manifest(
            _ROOT / "artifacts" / "rag" / _BUILD_ID / "build-manifest.json"
        )
        stages["repository"] = (time.perf_counter() - stage) * 1000.0
        manifest = _load_json(vector_manifest_path)
        candidate = EmbeddingCandidate.from_mapping(manifest["candidate"])
        protocol = EmbeddingProtocol.from_mapping(manifest["protocol"])
        stage = time.perf_counter()
        adapter = OnnxEmbeddingAdapter(
            candidate,
            protocol,
            runtime_manifest_path=runtime_manifest_path,
        )
        stages["model"] = (time.perf_counter() - stage) * 1000.0
        stage = time.perf_counter()
        vector = VectorRetriever.open(
            repository,
            manifest_path=str(vector_manifest_path),
            adapter=adapter,
        )
        stages["vector_backend"] = (time.perf_counter() - stage) * 1000.0
        stage = time.perf_counter()
        service = SearchService(
            repository,
            hybrid_engine=HybridEngine(
                HybridConfig.from_toml(config_path),
                enabled=True,
            ),
            vector_retriever=vector,
        )
        stages["search_service"] = (time.perf_counter() - stage) * 1000.0
        ready = (time.perf_counter() - started) * 1000.0
        stage = time.perf_counter()
        service.search(_request(record))
        stages["first_request"] = (time.perf_counter() - stage) * 1000.0
        print(
            json.dumps(
                {
                    "status": "completed",
                    "inside_process_ms": (time.perf_counter() - started) * 1000.0,
                    "startup_to_ready_ms": ready,
                    "first_query_after_ready_ms": stages["first_request"],
                    "stage_timings_ms": stages,
                    "peak_rss_bytes": _process_peak_rss_bytes(),
                    "working_disk_bytes": _directory_size(vector_manifest_path.parent)
                    + _directory_size(runtime_manifest_path.parent),
                    "runtime_binding": adapter.runtime_binding,
                },
                sort_keys=True,
            )
        )
    except Exception as exc:  # pragma: no cover - subprocess failure reporting
        print(json.dumps({"status": "failed", "error_code": type(exc).__name__}))
    finally:
        if vector is not None and getattr(vector, "store", None) is not None:
            vector.store.close()  # type: ignore[union-attr]
        if repository is not None:
            repository.close()


def _cold_probe(
    *,
    config_path: Path,
    vector_manifest_path: Path,
    runtime_manifest_path: Path,
    record: Mapping[str, Any],
) -> dict[str, Any]:
    worker = (
        "import json,sys; from pathlib import Path; "
        "from elden_rag.evaluation.p23_feasibility import _cold_worker; "
        "_cold_worker(Path(sys.argv[1]),Path(sys.argv[2]),Path(sys.argv[3]),json.loads(sys.argv[4]))"
    )
    started = time.perf_counter()
    completed = subprocess.run(
        [
            sys.executable,
            "-c",
            worker,
            str(config_path),
            str(vector_manifest_path),
            str(runtime_manifest_path),
            json.dumps(dict(record), ensure_ascii=False, separators=(",", ":")),
        ],
        cwd=_ROOT,
        env={
            **os.environ,
            "PYTHONPATH": str(_ROOT / "src")
            + os.pathsep
            + os.environ.get("PYTHONPATH", ""),
            "HF_HUB_OFFLINE": "1",
            "TRANSFORMERS_OFFLINE": "1",
        },
        capture_output=True,
        text=True,
        timeout=30,
        check=False,
    )
    parent_ms = (time.perf_counter() - started) * 1000.0
    parsed: dict[str, Any] | None = None
    for line in reversed(completed.stdout.splitlines()):
        try:
            value = json.loads(line)
        except json.JSONDecodeError:
            continue
        if isinstance(value, dict):
            parsed = value
            break
    if parsed is None or parsed.get("status") != "completed":
        raise P23FeasibilityError("P2.3 cold subprocess failed")
    parsed["process_start_to_first_result_ms"] = max(
        parent_ms,
        float(parsed.get("inside_process_ms") or 0.0),
    )
    return parsed


def run_p23_feasibility(
    *,
    plan_path: Path | str = _DEFAULT_PLAN,
    config_path: Path | str = _DEFAULT_CONFIG,
    vector_manifest_path: Path | str = _DEFAULT_VECTOR,
    runtime_manifest_path: Path | str,
    model_cache_dir: Path | str,
    output_root: Path | str = _ROOT / "artifacts" / "rag",
    report_path: Path | str | None = None,
) -> dict[str, Any]:
    """Run only the registered F1/F2 gates; never execute full dev/acceptance."""

    plan_file = Path(plan_path).resolve()
    config_file = Path(config_path).resolve()
    vector_file = Path(vector_manifest_path).resolve()
    runtime_file = Path(runtime_manifest_path).resolve()
    model_cache = Path(model_cache_dir).resolve()
    plan = load_p23_plan(plan_file)
    records = _smoke_records(plan)
    frozen = plan["frozen_inputs"]
    if _sha256(vector_file) != frozen["source_vector_manifest_sha256"]:
        raise P23FeasibilityError("P2.3 probe vector manifest hash mismatch")
    config = HybridConfig.from_toml(config_file)
    registered = _stage(plan, "F3")["parameters"]
    if any(
        actual != int(registered[name])
        for name, actual in (
            ("rrf_k", config.rrf_k),
            ("fetch_k", config.fetch_k),
            ("vector_search_k", config.vector_search_k),
            ("output_k", config.output_k),
        )
    ):
        raise P23FeasibilityError("P2.3 config differs from registered fixed parameters")
    output_root = Path(output_root).resolve()
    report_file = (
        Path(report_path).resolve()
        if report_path is not None
        else output_root / _BUILD_ID / "reports" / "p2_3-feasibility.json"
    )
    if report_file.exists():
        raise P23FeasibilityError("refusing to overwrite a P2.3 feasibility report")

    repository = ReadOnlyRepository.open_manifest(
        output_root / _BUILD_ID / "build-manifest.json"
    )
    vector: VectorRetriever | None = None
    try:
        service, vector, adapter = _open_runtime(
            repository,
            config_path=config_file,
            vector_manifest_path=vector_file,
            runtime_manifest_path=runtime_file,
        )
        smoke = _run_smoke(records, service=service, repository=repository)
        f1_passed, f1_checks = _smoke_gate(smoke, plan)
    finally:
        if vector is not None and getattr(vector, "store", None) is not None:
            vector.store.close()  # type: ignore[union-attr]
        repository.close()
    if not f1_passed:
        equivalence = {"status": "not_run", "reason": "F1_failed"}
        cold = {"status": "not_run", "reason": "F1_failed"}
        f2_passed = False
    else:
        equivalence = _equivalence(
            records,
            vector_manifest_path=vector_file,
            runtime_manifest_path=runtime_file,
            model_cache_dir=model_cache,
        )
        f2 = _stage(plan, "F2")
        eq_gate = f2["equivalence_gate"]
        eq_passed = (
            float(equivalence["minimum_cosine"]) >= float(eq_gate["minimum_cosine"])
            and float(equivalence["maximum_absolute_error"])
            <= float(eq_gate["maximum_absolute_error"])
        )
        cold = _cold_probe(
            config_path=config_file,
            vector_manifest_path=vector_file,
            runtime_manifest_path=runtime_file,
            record=records[0],
        )
        cold_passed = float(cold["process_start_to_first_result_ms"]) <= float(
            f2["cold_probe"]["maximum_ms"]
        )
        f2_passed = eq_passed and cold_passed
        equivalence["passed"] = eq_passed
        cold["passed"] = cold_passed

    report = {
        "schema_version": 1,
        "report_version": "p2_3-feasibility-v1",
        "status": "passed" if f1_passed and f2_passed else "failed",
        "full_dev_authorized": bool(f1_passed and f2_passed),
        "acceptance_authorized": False,
        "formal_profile": "p1",
        "bindings": {
            "plan_sha256": _sha256(plan_file),
            "design_sha256": plan["design_contract"]["design_sha256"],
            "config_sha256": _sha256(config_file),
            "vector_manifest_sha256": _sha256(vector_file),
            "runtime_manifest_sha256": _sha256(runtime_file),
            "runtime": adapter.runtime_binding,
        },
        "F1": {
            "passed": f1_passed,
            "checks": f1_checks,
            "metrics": smoke["metrics"],
            "timing_ms": smoke["timing_ms"],
            "contracts": smoke["contracts"],
            "per_query": smoke["per_query"],
        },
        "F2": {
            "passed": f2_passed,
            "equivalence": equivalence,
            "cold_probe": cold,
        },
        "next_stage": "F3_single_full_dev" if f1_passed and f2_passed else "stop",
    }
    report_file.parent.mkdir(parents=True, exist_ok=True)
    with report_file.open("x", encoding="utf-8", newline="\n") as handle:
        json.dump(report, handle, ensure_ascii=False, indent=2, sort_keys=True)
        handle.write("\n")
    report["report_path"] = str(report_file)
    return report


def _code_binding() -> dict[str, Any]:
    relative_paths = (
        *SEARCH_CODE_PATHS,
        "src/elden_rag/evaluation/p23_feasibility.py",
        "src/elden_rag/retrieval/bm25.py",
        "src/elden_rag/retrieval/embedding.py",
        "src/elden_rag/retrieval/hybrid.py",
        "src/elden_rag/retrieval/mention.py",
        "src/elden_rag/retrieval/structured.py",
        "src/elden_rag/retrieval/vector.py",
        "src/elden_rag/storage/repository.py",
    )
    files = {path: _sha256(_ROOT / path) for path in relative_paths}
    digest = hashlib.sha256(
        json.dumps(files, sort_keys=True, separators=(",", ":")).encode("utf-8")
    ).hexdigest()
    return {"sha256": digest, "files": files}


def _dev_gate(
    candidate: Mapping[str, Any],
    baseline: Mapping[str, Any],
    cold_samples: Sequence[Mapping[str, Any]],
    plan: Mapping[str, Any],
) -> tuple[bool, dict[str, Any]]:
    gate = _stage(plan, "F3")["gate"]
    metrics = candidate["metrics"]
    baseline_metrics = baseline["metrics"]
    mrr_gain = float(metrics.get("mrr") or 0.0) - float(
        baseline_metrics.get("mrr") or 0.0
    )
    recall_gain = float(metrics.get("recall_at_20") or 0.0) - float(
        baseline_metrics.get("recall_at_20") or 0.0
    )
    required_stages = set(_stage(plan, "F2")["cold_probe"]["required_stages"])
    cold_count = int(gate["cold_independent_processes"])
    cold_values = [
        float(value["process_start_to_first_result_ms"])
        for value in cold_samples
        if value.get("process_start_to_first_result_ms") is not None
    ]
    peak_values = [
        int(value["peak_rss_bytes"])
        for value in cold_samples
        if value.get("peak_rss_bytes") is not None
    ]
    disk_values = [
        int(value["working_disk_bytes"])
        for value in cold_samples
        if value.get("working_disk_bytes") is not None
    ]
    checks = {
        "macro_mrr_gain": mrr_gain >= float(gate["macro_mrr_gain_min"]),
        "recall_at_20_gain": recall_gain >= float(gate["recall_at_20_gain_min"]),
        "evidence_contract_pass_rate": float(
            metrics.get("evidence_contract_compliance") or 0.0
        )
        >= float(gate["evidence_contract_pass_rate"]),
        "forbidden_hits": int(metrics.get("forbidden_hits") or 0)
        <= int(gate["forbidden_hits_max"]),
        "boundary_errors": int(metrics.get("boundary_errors") or 0)
        <= int(gate["boundary_errors_max"]),
        "status_accuracy": float(metrics.get("status_accuracy") or 0.0) >= 1.0,
        "warm_p95_ms": float(candidate["timing_ms"].get("p95_ms") or float("inf"))
        <= float(gate["warm_p95_ms_max"]),
        "cold_sample_count": len(cold_samples) == cold_count,
        "cold_first_query_ms": len(cold_values) == cold_count
        and all(value <= float(gate["cold_first_query_ms_max"]) for value in cold_values),
        "cold_stage_coverage": len(cold_samples) == cold_count
        and all(
            required_stages <= set(value.get("stage_timings_ms") or {})
            for value in cold_samples
        ),
        "peak_ram_gb": bool(peak_values)
        and max(peak_values) / (1024**3) <= float(gate["peak_ram_gb_max"]),
        "working_disk_gb": bool(disk_values)
        and max(disk_values) / (1024**3) <= float(gate["working_disk_gb_max"]),
    }
    return all(checks.values()), {
        "checks": checks,
        "mrr_gain": mrr_gain,
        "recall_at_20_gain": recall_gain,
        "warm_p95_ms": candidate["timing_ms"].get("p95_ms"),
        "cold_worst_ms": max(cold_values) if cold_values else None,
        "peak_ram_gb": max(peak_values) / (1024**3) if peak_values else None,
        "working_disk_gb": max(disk_values) / (1024**3) if disk_values else None,
    }


def run_p23_dev(
    *,
    feasibility_report_path: Path | str,
    plan_path: Path | str = _DEFAULT_PLAN,
    config_path: Path | str = _DEFAULT_CONFIG,
    vector_manifest_path: Path | str = _DEFAULT_VECTOR,
    runtime_manifest_path: Path | str,
    output_root: Path | str = _ROOT / "artifacts" / "rag",
    report_path: Path | str | None = None,
) -> dict[str, Any]:
    """Run the one fixed P2.3 F3 dev candidate after F1/F2 pass."""

    plan_file = Path(plan_path).resolve()
    config_file = Path(config_path).resolve()
    vector_file = Path(vector_manifest_path).resolve()
    runtime_file = Path(runtime_manifest_path).resolve()
    feasibility_file = Path(feasibility_report_path).resolve()
    output_root = Path(output_root).resolve()
    plan = load_p23_plan(plan_file)
    feasibility = _load_json(feasibility_file)
    if (
        feasibility.get("report_version") != "p2_3-feasibility-v1"
        or feasibility.get("status") != "passed"
        or feasibility.get("full_dev_authorized") is not True
    ):
        raise P23FeasibilityError("P2.3 F1/F2 report does not authorize full dev")
    bindings = feasibility.get("bindings")
    if not isinstance(bindings, Mapping) or any(
        bindings.get(key) != value
        for key, value in (
            ("plan_sha256", _sha256(plan_file)),
            ("config_sha256", _sha256(config_file)),
            ("vector_manifest_sha256", _sha256(vector_file)),
            ("runtime_manifest_sha256", _sha256(runtime_file)),
        )
    ):
        raise P23FeasibilityError("P2.3 F1/F2 bindings differ from the F3 inputs")
    frozen = plan["frozen_inputs"]
    dev_path = (_ROOT / str(frozen["dev_path"])).resolve()
    records = tuple(
        json.loads(line)
        for line in dev_path.read_text(encoding="utf-8").splitlines()
        if line.strip()
    )
    if len(records) != int(frozen["dev_records"]):
        raise P23FeasibilityError("P2.3 full dev record count mismatch")
    report_file = (
        Path(report_path).resolve()
        if report_path is not None
        else output_root / _BUILD_ID / "reports" / "p2_3-dev.json"
    )
    if report_file.exists():
        raise P23FeasibilityError("refusing to overwrite the one-shot P2.3 dev report")

    repository = ReadOnlyRepository.open_manifest(
        output_root / _BUILD_ID / "build-manifest.json"
    )
    vector: VectorRetriever | None = None
    try:
        baseline = _run_smoke(
            records,
            service=SearchService(repository),
            repository=repository,
        )
        service, vector, adapter = _open_runtime(
            repository,
            config_path=config_file,
            vector_manifest_path=vector_file,
            runtime_manifest_path=runtime_file,
        )
        candidate = _run_smoke(records, service=service, repository=repository)
    finally:
        if vector is not None and getattr(vector, "store", None) is not None:
            vector.store.close()  # type: ignore[union-attr]
        repository.close()

    cold_samples = [
        _cold_probe(
            config_path=config_file,
            vector_manifest_path=vector_file,
            runtime_manifest_path=runtime_file,
            record=records[0],
        )
        for _ in range(int(_stage(plan, "F3")["gate"]["cold_independent_processes"]))
    ]
    eligible, gate_result = _dev_gate(candidate, baseline, cold_samples, plan)
    report = {
        "schema_version": 1,
        "report_version": "p2_3-dev-v1",
        "status": "selected" if eligible else "no_candidate",
        "formal_profile": "p1",
        "acceptance_executed": False,
        "acceptance_authorized": eligible,
        "bindings": {
            "plan_sha256": _sha256(plan_file),
            "design_sha256": plan["design_contract"]["design_sha256"],
            "config_sha256": _sha256(config_file),
            "vector_manifest_sha256": _sha256(vector_file),
            "runtime_manifest_sha256": _sha256(runtime_file),
            "feasibility_report_sha256": _sha256(feasibility_file),
            "runtime": adapter.runtime_binding,
            "code": _code_binding(),
        },
        "parameters": dict(_stage(plan, "F3")["parameters"]),
        "baseline_p1": baseline,
        "candidate": {
            **candidate,
            "cold_samples": cold_samples,
            "gate": gate_result,
            "eligible": eligible,
        },
        "selection": {
            "candidate_count": 1,
            "eligible_count": 1 if eligible else 0,
            "selected": eligible,
            "rule": "one fixed candidate; no parameter sweep",
        },
        "next_stage": (
            "prepare_external_p2_3_sealed_acceptance"
            if eligible
            else "freeze_p2_3_without_candidate"
        ),
    }
    report_file.parent.mkdir(parents=True, exist_ok=True)
    with report_file.open("x", encoding="utf-8", newline="\n") as handle:
        json.dump(report, handle, ensure_ascii=False, indent=2, sort_keys=True)
        handle.write("\n")
    report["report_path"] = str(report_file)
    return report


__all__ = [
    "P23FeasibilityError",
    "load_p23_plan",
    "run_p23_dev",
    "run_p23_feasibility",
]
