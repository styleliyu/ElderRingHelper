"""Fail-closed P2.4 warm-path diagnostics and development gates.

P2.4 has one implementation candidate: request-scoped evidence-row reuse.
This module deliberately stops before sealed acceptance.  It binds the public
development set and the frozen P2.3 reports, records stage timings without
query text, and exposes small pure gate helpers so protocol tests do not need
the optional model runtime.
"""

from __future__ import annotations

from collections.abc import Callable, Mapping, Sequence
import hashlib
import inspect
import json
import math
import os
from pathlib import Path
import statistics
import subprocess
import sys
import time
from typing import Any

from elden_rag.evaluation.search_sources import SEARCH_CODE_PATHS
from elden_rag.application import SearchResponse, SearchService
from elden_rag.evaluation.p22_benchmark import (
    _directory_size,
    _evaluate_rows,
    _process_peak_rss_bytes,
    _request,
    _response_row as _base_response_row,
)
from elden_rag.retrieval.hybrid import HybridConfig, HybridEngine
from elden_rag.retrieval import SearchRequest
from elden_rag.storage import ReadOnlyRepository


_ROOT = Path(__file__).resolve().parents[3]
_BUILD_ID = "p1-4529453fc01e697b"
_DEFAULT_PLAN = _ROOT / "evals" / "p2_4" / "experiment-plan.yaml"
_DEFAULT_MANIFEST = _ROOT / "evals" / "p2_4" / "manifest.json"
_DEFAULT_CONFIG = _ROOT / "config" / "rag" / "hybrid-p2_4.toml"
_DEFAULT_VECTOR = (
    _ROOT
    / "artifacts"
    / "rag"
    / _BUILD_ID
    / "p2_2"
    / "numpy_mmap_sidecar"
    / "vector-manifest.json"
)
_DEFAULT_P23_PLAN = _ROOT / "evals" / "p2_3" / "experiment-plan.yaml"
_DEFAULT_P23_FEASIBILITY = (
    _ROOT / "artifacts" / "rag" / _BUILD_ID / "reports" / "p2_3-feasibility-r2.json"
)
_DEFAULT_P23_DEV = _ROOT / "artifacts" / "rag" / _BUILD_ID / "reports" / "p2_3-dev.json"
_DEFAULT_DEV = _ROOT / "evals" / "p2_1" / "dev.jsonl"
_DEFAULT_DESIGN = _ROOT / "docs" / "changes" / "p2-4-hybrid-warm-path" / "DESIGN.md"
_DEFAULT_REPORT_SCHEMA = _ROOT / "schemas" / "rag" / "p2_4-report.schema.json"
_REQUIRED_QUERY_STAGES = (
    "planning",
    "p1_retrieval",
    "vector",
    "fusion",
    "evidence_hydration",
    "folding_and_pagination",
    "response_projection",
    "total",
    "unattributed_ms",
)
_REQUIRED_COLD_STAGES = (
    "repository",
    "model",
    "vector_backend",
    "search_service",
    "first_request",
)
_WARMUP_QUERY = "p2_4_fixed_warmup_sentinel"


class P24WarmPathError(ValueError):
    """Raised when a P2.4 protocol or gate is not safe to execute."""


def _sha256(path: Path) -> str:
    digest = hashlib.sha256()
    with path.open("rb") as handle:
        for block in iter(lambda: handle.read(1024 * 1024), b""):
            digest.update(block)
    return digest.hexdigest()


def _load_json(path: Path) -> dict[str, Any]:
    try:
        value = json.loads(path.read_text(encoding="utf-8"))
    except (OSError, UnicodeError, json.JSONDecodeError) as exc:
        raise P24WarmPathError(f"invalid P2.4 JSON document: {path}") from exc
    if not isinstance(value, dict):
        raise P24WarmPathError(f"P2.4 document must be an object: {path}")
    return value


def _declared_path(value: Any) -> Path:
    if not isinstance(value, str) or not value.strip():
        raise P24WarmPathError("P2.4 path declaration must be a non-empty string")
    path = (_ROOT / value).resolve()
    if not path.is_relative_to(_ROOT):
        raise P24WarmPathError(f"P2.4 path escapes repository: {value}")
    return path


def _validate_hash(path: Path, expected: Any, *, name: str) -> None:
    if not isinstance(expected, str) or not expected or _sha256(path) != expected:
        raise P24WarmPathError(f"P2.4 {name} hash mismatch")


def _stage(plan: Mapping[str, Any], stage_id: str) -> Mapping[str, Any]:
    for value in plan.get("stages") or ():
        if isinstance(value, Mapping) and value.get("stage_id") == stage_id:
            return value
    raise P24WarmPathError(f"P2.4 plan has no {stage_id} stage")


def load_p24_plan(path: Path | str = _DEFAULT_PLAN) -> dict[str, Any]:
    """Validate the immutable P2.4 plan and all local frozen inputs."""

    plan_path = Path(path).resolve()
    plan = _load_json(plan_path)
    if plan.get("plan_id") != "p2_4-hybrid-warm-path-v1":
        raise P24WarmPathError("unsupported P2.4 plan")
    if plan.get("status") not in {"pre_registered_active", "pre_registered_frozen"}:
        raise P24WarmPathError("P2.4 plan is not pre-registered")
    design = plan.get("design_contract")
    if not isinstance(design, Mapping) or design.get("design_id") != "ELDEN-RAG-P24-001":
        raise P24WarmPathError("P2.4 plan has no valid design contract")
    design_path = _declared_path(design.get("design_path"))
    if design_path != _DEFAULT_DESIGN.resolve():
        raise P24WarmPathError("P2.4 plan points at a different design document")
    _validate_hash(design_path, design.get("design_sha256"), name="design")

    frozen = plan.get("frozen_inputs")
    if not isinstance(frozen, Mapping) or frozen.get("formal_profile") != "p1":
        raise P24WarmPathError("P2.4 frozen input contract is invalid")
    declarations = (
        ("dev", 32),
        ("p2_3_plan", 1),
        ("p2_3_feasibility_report", 1),
        ("p2_3_dev_report", 1),
        ("p2_2_vector_manifest", 1),
    )
    for name, records in declarations:
        key = f"{name}_path"
        path_value = frozen.get(key)
        if not isinstance(path_value, str):
            raise P24WarmPathError(f"P2.4 frozen input is missing {key}")
        source = _declared_path(path_value)
        _validate_hash(source, frozen.get(f"{name}_sha256"), name=name)
        if name == "dev":
            if int(frozen.get("dev_records", -1)) != records:
                raise P24WarmPathError("P2.4 dev record count is invalid")

    p23_report = _load_json(_declared_path(frozen["p2_3_dev_report_path"]))
    if p23_report.get("report_version") != "p2_3-dev-v1" or p23_report.get("status") != "no_candidate":
        raise P24WarmPathError("P2.4 must bind the frozen P2.3 no-candidate report")
    if frozen.get("p2_3_candidate_warm_p95_ms") != 146.68150001671165:
        raise P24WarmPathError("P2.4 P2.3 warm diagnostic is not frozen")

    f1 = _stage(plan, "F1")
    query_ids = tuple(str(value) for value in f1.get("query_ids") or ())
    if query_ids != (
        "p2_1-dev-exact-01",
        "p2_1-dev-exact-02",
        "p2_1-dev-theme-01",
        "p2_1-dev-relation-03",
        "p2_1-dev-boundary-01",
    ):
        raise P24WarmPathError("P2.4 F1 query set is not the registered diagnostic set")
    slow_query_ids = tuple(str(value) for value in f1.get("slow_query_ids") or ())
    if slow_query_ids != ("p2_1-dev-exact-01", "p2_1-dev-exact-02") or not set(slow_query_ids) <= set(query_ids):
        raise P24WarmPathError("P2.4 F1 slow-query set is not registered")
    f4 = _stage(plan, "F4")
    gate = f4.get("gate")
    if not isinstance(gate, Mapping) or float(gate.get("warm_p95_ms_max", -1)) != 138.42:
        raise P24WarmPathError("P2.4 warm gate is not fixed at 138.42 ms")
    if int(f4.get("warm_independent_processes", -1)) != 3 or int(
        f4.get("cold_independent_processes", -1)
    ) != 5:
        raise P24WarmPathError("P2.4 independent process counts are invalid")
    if tuple(f4.get("execution_order") or ()) != (
        "warm_1",
        "warm_2",
        "warm_3",
        "cold_1",
        "cold_2",
        "cold_3",
        "cold_4",
        "cold_5",
    ):
        raise P24WarmPathError("P2.4 independent process execution order is invalid")

    acceptance = plan.get("acceptance")
    if not isinstance(acceptance, Mapping) or acceptance.get("storage") != "external_sealed":
        raise P24WarmPathError("P2.4 acceptance is not external sealed metadata")
    if acceptance.get("path") is not None or acceptance.get("sha256") is not None:
        raise P24WarmPathError("P2.4 acceptance path/hash must not exist in the workspace")
    return plan


def load_p24_manifest(
    path: Path | str = _DEFAULT_MANIFEST,
    *,
    plan: Mapping[str, Any] | None = None,
) -> dict[str, Any]:
    """Validate the committed P2.4 protocol manifest without loading acceptance."""

    manifest_path = Path(path).resolve()
    selected_plan = dict(plan or load_p24_plan())
    plan_path = _DEFAULT_PLAN
    manifest = _load_json(manifest_path)
    if (
        manifest.get("manifest_version") != "p2_4-hybrid-warm-path-v1"
        or manifest.get("status") != "pre_registered_frozen"
        or manifest.get("formal_profile") != "p1"
    ):
        raise P24WarmPathError("unsupported P2.4 manifest")
    if manifest.get("plan_path") != "evals/p2_4/experiment-plan.yaml":
        raise P24WarmPathError("P2.4 manifest plan path is invalid")
    _validate_hash(plan_path.resolve(), manifest.get("plan_sha256"), name="plan")
    if manifest.get("report_schema_path") != "schemas/rag/p2_4-report.schema.json":
        raise P24WarmPathError("P2.4 report schema path is invalid")
    _validate_hash(_DEFAULT_REPORT_SCHEMA, manifest.get("report_schema_sha256"), name="report schema")
    acceptance = manifest.get("acceptance")
    if (
        not isinstance(acceptance, Mapping)
        or acceptance.get("storage") != "external_sealed"
        or acceptance.get("path") is not None
        or acceptance.get("sha256") is not None
        or acceptance.get("schema_sha256") is not None
        or acceptance.get("metadata_only_in_workspace") is not True
        or acceptance.get("provided_at_runtime") is not True
        or acceptance.get("query_results_must_not_be_loaded_before_candidate") is not True
    ):
        raise P24WarmPathError("P2.4 acceptance metadata policy is invalid")
    thresholds = manifest.get("thresholds")
    expected = {
        "warm_p95_ms_max": 138.42,
        "cold_process_to_first_ms_max": 2000.0,
        "peak_ram_gb_max": 8.0,
        "working_disk_gb_max": 6.0,
        "evidence_contract_failures_max": 0,
        "status_errors_max": 0,
        "forbidden_hits_max": 0,
        "boundary_errors_max": 0,
    }
    if not isinstance(thresholds, Mapping) or any(
        float(thresholds.get(key, math.nan)) != value for key, value in expected.items()
    ):
        raise P24WarmPathError("P2.4 manifest thresholds are not frozen")
    frozen = selected_plan["frozen_inputs"]
    dev = manifest.get("dev")
    if (
        not isinstance(dev, Mapping)
        or dev.get("path") != frozen.get("dev_path")
        or dev.get("records") != frozen.get("dev_records")
        or dev.get("split") != "dev"
        or dev.get("sha256") != frozen.get("dev_sha256")
    ):
        raise P24WarmPathError("P2.4 manifest dev binding is invalid")
    p23_bindings = manifest.get("p2_3_bindings")
    expected_p23_bindings = {
        "plan_sha256": frozen.get("p2_3_plan_sha256"),
        "feasibility_report_sha256": frozen.get("p2_3_feasibility_report_sha256"),
        "dev_report_sha256": frozen.get("p2_3_dev_report_sha256"),
        "vector_manifest_sha256": frozen.get("p2_2_vector_manifest_sha256"),
    }
    if not isinstance(p23_bindings, Mapping) or any(
        p23_bindings.get(key) != value for key, value in expected_p23_bindings.items()
    ):
        raise P24WarmPathError("P2.4 manifest P2.3 bindings are invalid")
    runtime = manifest.get("external_runtime")
    expected_runtime = selected_plan.get("external_runtime")
    if (
        not isinstance(runtime, Mapping)
        or not isinstance(expected_runtime, Mapping)
        or runtime.get("storage") != expected_runtime.get("storage")
        or runtime.get("runtime_manifest_sha256") != expected_runtime.get("runtime_manifest_sha256")
        or runtime.get("metadata_only_in_workspace") is not True
    ):
        raise P24WarmPathError("P2.4 manifest external runtime binding is invalid")
    return manifest


def load_p24_suite(
    path: Path | str | None = None,
    *,
    plan: Mapping[str, Any] | None = None,
) -> tuple[dict[str, Any], ...]:
    """Load only the public P2.4 development reference."""

    selected_plan = plan or load_p24_plan()
    frozen = selected_plan["frozen_inputs"]
    declared = _declared_path(frozen["dev_path"])
    suite_path = declared if path is None else Path(path).resolve()
    if suite_path != declared:
        raise P24WarmPathError("P2.4 dev suite must use the frozen public reference")
    _validate_hash(suite_path, frozen["dev_sha256"], name="dev")
    records: list[dict[str, Any]] = []
    try:
        lines = suite_path.read_text(encoding="utf-8").splitlines()
    except (OSError, UnicodeError) as exc:
        raise P24WarmPathError("cannot read P2.4 public dev suite") from exc
    for line_number, line in enumerate(lines, 1):
        if not line.strip():
            continue
        try:
            value = json.loads(line)
        except json.JSONDecodeError as exc:
            raise P24WarmPathError(f"invalid P2.4 dev record at line {line_number}") from exc
        if not isinstance(value, dict) or value.get("split") != "dev":
            raise P24WarmPathError("P2.4 dev contains a non-dev record")
        if not str(value.get("query_id", "")).startswith("p2_1-dev-"):
            raise P24WarmPathError("P2.4 dev is not the frozen P2.1 reference")
        records.append(value)
    if len(records) != 32 or len({str(value.get("query_id")) for value in records}) != 32:
        raise P24WarmPathError("P2.4 dev record count or IDs are invalid")
    return tuple(records)


def _timing_parts(response: SearchResponse) -> dict[str, Any]:
    diagnostics = response.query_plan.get("diagnostics", {})
    if not isinstance(diagnostics, Mapping):
        return {}
    values: dict[str, Any] = {}
    for key in (
        "stage_timing_version",
        "stage_timing_enabled",
        "stage_timings_ms",
        "substage_timings_ms",
        "timing_integrity",
        "evidence_projection",
    ):
        if key in diagnostics:
            values[key] = diagnostics[key]
    return values


def _response_row(response: SearchResponse, *, elapsed_ms: float) -> dict[str, Any]:
    value = _base_response_row(response, elapsed_ms=elapsed_ms)
    value.update(_timing_parts(response))
    return value


def _evaluated_rows_with_timings(
    evaluated: Mapping[str, Any],
    raw_rows: Mapping[str, Mapping[str, Any]],
) -> dict[str, Mapping[str, Any]]:
    """Index evaluated rows while retaining request timing diagnostics."""

    per_query = evaluated.get("per_query")
    values = per_query if isinstance(per_query, Sequence) else ()
    by_id = {
        str(value["query_id"]): dict(value)
        for value in values
        if isinstance(value, Mapping) and value.get("query_id")
    }
    for query_id, row in raw_rows.items():
        if query_id in by_id:
            for key in (
                "stage_timing_version",
                "stage_timing_enabled",
                "stage_timings_ms",
                "substage_timings_ms",
                "timing_integrity",
                "evidence_projection",
            ):
                if key in row:
                    by_id[query_id][key] = row[key]
    return by_id


def _run_service(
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
    evaluated = _evaluate_rows(records, rows, repository=repository, output_k=20)
    by_id = _evaluated_rows_with_timings(evaluated, rows)
    per_query = evaluated.get("per_query")
    evaluated_order = per_query if isinstance(per_query, Sequence) else ()
    merged_per_query = [
        by_id[str(value["query_id"])]
        for value in evaluated_order
        if isinstance(value, Mapping) and str(value.get("query_id") or "") in by_id
    ]
    return {**evaluated, "per_query": merged_per_query, "rows": by_id}


def _timing_gate(
    result: Mapping[str, Any],
    *,
    required_query_ids: Sequence[str] | None = None,
) -> tuple[bool, dict[str, Any]]:
    required = set(required_query_ids or ())
    per_query = result.get("per_query")
    rows = per_query if isinstance(per_query, Sequence) else ()
    observed = {str(row.get("query_id")): row for row in rows if isinstance(row, Mapping)}
    if required and not required <= set(observed):
        return False, {"reason": "missing_query_timing", "missing": sorted(required - set(observed))}
    invalid: list[str] = []
    integrity: dict[str, float] = {}
    for query_id, row in observed.items():
        stages = row.get("stage_timings_ms")
        if not isinstance(stages, Mapping) or not set(_REQUIRED_QUERY_STAGES) <= set(stages):
            invalid.append(query_id)
            continue
        if any(
            not isinstance(stages[name], (int, float))
            or not math.isfinite(float(stages[name]))
            or float(stages[name]) < 0.0
            for name in _REQUIRED_QUERY_STAGES
        ):
            invalid.append(query_id)
            continue
        total = float(stages["total"])
        ratio = abs(float(stages["unattributed_ms"])) / total if total else 0.0
        integrity[query_id] = ratio
        if ratio > 0.05:
            invalid.append(query_id)
    checks = {
        "query_stage_coverage": not invalid and len(observed) == len(rows),
        "timing_integrity": not invalid,
    }
    return all(checks.values()), {
        "checks": checks,
        "invalid_query_ids": sorted(set(invalid)),
        "unattributed_ratio_by_query": integrity,
    }


def _h1_gate(
    baseline: Mapping[str, Any],
    candidate: Mapping[str, Any],
    query_ids: Sequence[str],
) -> tuple[bool, dict[str, Any]]:
    baseline_rows = baseline.get("rows")
    candidate_rows = candidate.get("rows")
    if not isinstance(baseline_rows, Mapping) or not isinstance(candidate_rows, Mapping):
        return False, {"reason": "missing_diagnostic_rows"}
    savings: dict[str, float] = {}
    for query_id in query_ids:
        old = baseline_rows.get(query_id)
        new = candidate_rows.get(query_id)
        if not isinstance(old, Mapping) or not isinstance(new, Mapping):
            return False, {"reason": "missing_slowest_query", "query_id": query_id}
        old_stages = old.get("substage_timings_ms")
        new_stages = new.get("substage_timings_ms")
        old_projection = old_stages.get("response_projection", {}) if isinstance(old_stages, Mapping) else {}
        new_projection = new_stages.get("response_projection", {}) if isinstance(new_stages, Mapping) else {}
        if not isinstance(old_projection, Mapping) or not isinstance(new_projection, Mapping):
            return False, {"reason": "missing_projection_timing", "query_id": query_id}
        if "evidence_repository_read" not in old_projection or "evidence_repository_read" not in new_projection:
            return False, {"reason": "missing_repeated_read_timing", "query_id": query_id}
        try:
            old_ms = float(old_projection["evidence_repository_read"])
            new_ms = float(new_projection["evidence_repository_read"])
        except (TypeError, ValueError) as exc:
            return False, {"reason": "invalid_repeated_read_timing", "query_id": query_id}
        if (
            not math.isfinite(old_ms)
            or not math.isfinite(new_ms)
            or old_ms < 0.0
            or new_ms < 0.0
        ):
            return False, {"reason": "invalid_repeated_read_timing", "query_id": query_id}
        savings[query_id] = old_ms - new_ms
    mean_saved = statistics.fmean(savings.values()) if savings else 0.0
    checks = {
        "slow_query_coverage": len(savings) == len(query_ids),
        "mean_repeated_read_savings_ms": mean_saved >= 10.0,
    }
    return all(checks.values()), {
        "checks": checks,
        "baseline_repeated_read_ms": {
            query_id: float(
                (baseline_rows[query_id].get("substage_timings_ms") or {})
                .get("response_projection", {})
                .get("evidence_repository_read", 0.0)
                or 0.0
            )
            for query_id in savings
        },
        "candidate_repeated_read_ms": {
            query_id: float(
                (candidate_rows[query_id].get("substage_timings_ms") or {})
                .get("response_projection", {})
                .get("evidence_repository_read", 0.0)
                or 0.0
            )
            for query_id in savings
        },
        "savings_ms": savings,
        "mean_saved_ms": mean_saved,
    }


def _call_factory(factory: Callable[..., Any], *, reuse: bool, timing: bool) -> Any:
    try:
        parameters = inspect.signature(factory).parameters
    except (TypeError, ValueError):
        parameters = {}
    kwargs: dict[str, Any] = {}
    accepts_kwargs = any(
        parameter.kind is inspect.Parameter.VAR_KEYWORD
        for parameter in parameters.values()
    )
    if "reuse_hydrated_evidence" in parameters or accepts_kwargs:
        kwargs["reuse_hydrated_evidence"] = reuse
    if "detailed_timing" in parameters or accepts_kwargs:
        kwargs["detailed_timing"] = timing
    if kwargs:
        return factory(**kwargs)
    positional = [
        parameter
        for parameter in parameters.values()
        if parameter.kind in {parameter.POSITIONAL_ONLY, parameter.POSITIONAL_OR_KEYWORD}
    ]
    if len(positional) >= 2:
        return factory(reuse, timing)
    if len(positional) == 1:
        return factory(reuse)
    return factory()


def _close_service(service: Any) -> None:
    close = getattr(service, "close", None)
    if callable(close):
        close()


def _default_service_factory(
    *,
    config_path: Path,
    vector_manifest_path: Path,
    runtime_manifest_path: Path,
    model_cache_dir: Path,
) -> Callable[..., SearchService]:
    def factory(
        *,
        reuse_hydrated_evidence: bool,
        detailed_timing: bool,
    ) -> SearchService:
        # Optional runtime imports stay inside the explicitly requested P2.4
        # diagnostic path; the ordinary P1 process never imports them.
        from elden_rag.retrieval.embedding import (
            EmbeddingCandidate,
            EmbeddingProtocol,
            OnnxEmbeddingAdapter,
        )
        from elden_rag.retrieval.vector import VectorRetriever

        if not model_cache_dir.is_dir():
            raise P24WarmPathError("P2.4 model cache directory is unavailable")

        repository = ReadOnlyRepository.open_manifest(
            _ROOT / "artifacts" / "rag" / _BUILD_ID / "build-manifest.json"
        )
        try:
            manifest = _load_json(vector_manifest_path)
            adapter = OnnxEmbeddingAdapter(
                EmbeddingCandidate.from_mapping(manifest["candidate"]),
                EmbeddingProtocol.from_mapping(manifest["protocol"]),
                runtime_manifest_path=runtime_manifest_path,
            )
            vector = VectorRetriever.open(
                repository,
                manifest_path=str(vector_manifest_path),
                adapter=adapter,
            )
            service = SearchService(
                repository,
                owns_repository=True,
                hybrid_engine=HybridEngine(
                    HybridConfig.from_toml(config_path),
                    enabled=True,
                ),
                vector_retriever=vector,
                detailed_timing=detailed_timing,
                reuse_hydrated_evidence=reuse_hydrated_evidence,
            )
            service._owns_vector_retriever = True
            return service
        except Exception:
            repository.close()
            raise

    return factory


def _runtime_binding(
    runtime_manifest_path: Path,
    *,
    plan: Mapping[str, Any] | None = None,
) -> dict[str, Any]:
    """Validate and return non-path runtime binding metadata."""

    runtime_file = runtime_manifest_path.resolve()
    manifest = _load_json(runtime_file)
    binding: dict[str, Any] = {
        "runtime_manifest_sha256": _sha256(runtime_file),
    }
    for key in ("runtime_version", "model_sha256", "tokenizer_sha256"):
        if key in manifest:
            binding[key] = manifest[key]
    expected = plan.get("external_runtime") if isinstance(plan, Mapping) else None
    if isinstance(expected, Mapping):
        for key in ("runtime_manifest_sha256", "runtime_version", "model_sha256", "tokenizer_sha256"):
            expected_value = expected.get(key)
            if expected_value is not None:
                if key not in binding or binding[key] != expected_value:
                    raise P24WarmPathError(f"P2.4 runtime binding differs for {key}")
    return binding


def _p95(values: Sequence[float]) -> float | None:
    ordered = sorted(float(value) for value in values)
    if not ordered:
        return None
    index = max(0, math.ceil(0.95 * len(ordered)) - 1)
    return ordered[index]


def _timing_sample(response: SearchResponse, *, query_id: str, elapsed_ms: float) -> dict[str, Any]:
    parts = _timing_parts(response)
    return {
        "query_id": query_id,
        "latency_ms": float(elapsed_ms),
        **{
            key: parts[key]
            for key in (
                "stage_timings_ms",
                "substage_timings_ms",
                "timing_integrity",
            )
            if key in parts
        },
    }


def _warm_worker(
    config_path: Path,
    vector_manifest_path: Path,
    runtime_manifest_path: Path,
    model_cache_dir: Path,
    plan_path: Path,
) -> None:
    """Run one fresh-process warm sample without emitting query text."""

    service: SearchService | None = None
    started = time.perf_counter()
    try:
        records = load_p24_suite(plan=load_p24_plan(plan_path))
        factory = _default_service_factory(
            config_path=config_path,
            vector_manifest_path=vector_manifest_path,
            runtime_manifest_path=runtime_manifest_path,
            model_cache_dir=model_cache_dir,
        )
        service = factory(reuse_hydrated_evidence=True, detailed_timing=True)
        # The sentinel warms the complete request path while remaining outside
        # the registered dev set and therefore cannot change the reported rows.
        service.search(SearchRequest(_WARMUP_QUERY))
        samples: list[dict[str, Any]] = []
        for record in records:
            query_started = time.perf_counter()
            response = service.search(_request(record))
            samples.append(
                _timing_sample(
                    response,
                    query_id=str(record["query_id"]),
                    elapsed_ms=(time.perf_counter() - query_started) * 1000.0,
                )
            )
        latencies = [float(sample["latency_ms"]) for sample in samples]
        stage_names = _REQUIRED_QUERY_STAGES
        stage_summary = {
            name: max(
                (
                    float((sample.get("stage_timings_ms") or {}).get(name, 0.0))
                    for sample in samples
                ),
                default=0.0,
            )
            for name in stage_names
        }
        print(
            json.dumps(
                {
                    "status": "completed",
                    "p95_ms": _p95(latencies),
                    "max_ms": max(latencies, default=None),
                    "query_count": len(samples),
                    "stage_coverage": all(
                        _valid_stage_map(
                            sample,
                            _REQUIRED_QUERY_STAGES,
                            allow_negative=("unattributed_ms",),
                        )
                        for sample in samples
                    ),
                    "stage_timings_ms": stage_summary,
                    "per_query": samples,
                    "inside_process_ms": (time.perf_counter() - started) * 1000.0,
                },
                sort_keys=True,
            )
        )
    except Exception as exc:  # pragma: no cover - exercised in external runtime
        print(json.dumps({"status": "failed", "error_code": type(exc).__name__}))
    finally:
        if service is not None:
            _close_service(service)


def _run_subprocess_json(
    argv: Sequence[str],
    *,
    timeout: float,
    error_type: type[Exception],
) -> dict[str, Any]:
    started = time.perf_counter()
    try:
        completed = subprocess.run(
            list(argv),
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
            timeout=timeout,
            check=False,
        )
    except (OSError, subprocess.TimeoutExpired) as exc:
        raise error_type("P2.4 independent subprocess failed") from exc
    parsed: dict[str, Any] | None = None
    for line in reversed(completed.stdout.splitlines()):
        try:
            value = json.loads(line)
        except json.JSONDecodeError:
            continue
        if isinstance(value, dict):
            parsed = value
            break
    if parsed is None:
        raise error_type("P2.4 independent subprocess emitted no JSON result")
    parsed.setdefault("parent_process_ms", (time.perf_counter() - started) * 1000.0)
    if parsed.get("status") != "completed":
        return parsed
    if completed.returncode != 0:
        parsed["status"] = "failed"
    return parsed


def _warm_probe(
    *,
    config_path: Path,
    vector_manifest_path: Path,
    runtime_manifest_path: Path,
    model_cache_dir: Path,
    plan_path: Path,
) -> dict[str, Any]:
    worker = (
        "import sys; from pathlib import Path; "
        "from elden_rag.evaluation.p24_warm_path import _warm_worker; "
        "_warm_worker(Path(sys.argv[1]),Path(sys.argv[2]),Path(sys.argv[3]),"
        "Path(sys.argv[4]),Path(sys.argv[5]))"
    )
    return _run_subprocess_json(
        [
            sys.executable,
            "-c",
            worker,
            str(config_path),
            str(vector_manifest_path),
            str(runtime_manifest_path),
            str(model_cache_dir),
            str(plan_path),
        ],
        timeout=120.0,
        error_type=P24WarmPathError,
    )


def _cold_worker(
    config_path: Path,
    vector_manifest_path: Path,
    runtime_manifest_path: Path,
    model_cache_dir: Path,
    record: Mapping[str, Any],
) -> None:
    """Run one fresh-process cold sample with explicit startup boundaries."""

    started = time.perf_counter()
    stages: dict[str, float] = {}
    repository: ReadOnlyRepository | None = None
    vector: Any | None = None
    service: SearchService | None = None
    try:
        if not model_cache_dir.is_dir():
            raise P24WarmPathError("P2.4 model cache directory is unavailable")
        from elden_rag.retrieval.embedding import (
            EmbeddingCandidate,
            EmbeddingProtocol,
            OnnxEmbeddingAdapter,
        )
        from elden_rag.retrieval.vector import VectorRetriever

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
            owns_repository=True,
            hybrid_engine=HybridEngine(
                HybridConfig.from_toml(config_path),
                enabled=True,
            ),
            vector_retriever=vector,
            detailed_timing=True,
            reuse_hydrated_evidence=True,
        )
        service._owns_vector_retriever = True
        stages["search_service"] = (time.perf_counter() - stage) * 1000.0
        stage = time.perf_counter()
        response = service.search(_request(record))
        stages["first_request"] = (time.perf_counter() - stage) * 1000.0
        print(
            json.dumps(
                {
                    "status": "completed",
                    "inside_process_ms": (time.perf_counter() - started) * 1000.0,
                    "process_start_to_first_result_ms": (time.perf_counter() - started) * 1000.0,
                    "first_query_after_ready_ms": stages["first_request"],
                    "stage_timings_ms": stages,
                    "query_timing": _timing_parts(response),
                    "peak_rss_bytes": _process_peak_rss_bytes(),
                    "working_disk_bytes": _directory_size(vector_manifest_path.parent)
                    + _directory_size(runtime_manifest_path.parent)
                    + _directory_size(model_cache_dir),
                    "runtime_binding": getattr(adapter, "runtime_binding", {}),
                },
                sort_keys=True,
            )
        )
    except Exception as exc:  # pragma: no cover - exercised in external runtime
        print(json.dumps({"status": "failed", "error_code": type(exc).__name__}))
    finally:
        if service is not None:
            _close_service(service)
        elif vector is not None and getattr(vector, "store", None) is not None:
            vector.store.close()
        if repository is not None and service is None:
            repository.close()


def _cold_probe(
    *,
    config_path: Path,
    vector_manifest_path: Path,
    runtime_manifest_path: Path,
    model_cache_dir: Path,
    record: Mapping[str, Any],
) -> dict[str, Any]:
    worker = (
        "import json,sys; from pathlib import Path; "
        "from elden_rag.evaluation.p24_warm_path import _cold_worker; "
        "_cold_worker(Path(sys.argv[1]),Path(sys.argv[2]),Path(sys.argv[3]),"
        "Path(sys.argv[4]),json.loads(sys.argv[5]))"
    )
    result = _run_subprocess_json(
        [
            sys.executable,
            "-c",
            worker,
            str(config_path),
            str(vector_manifest_path),
            str(runtime_manifest_path),
            str(model_cache_dir),
            json.dumps(dict(record), ensure_ascii=False, separators=(",", ":")),
        ],
        timeout=120.0,
        error_type=P24WarmPathError,
    )
    if result.get("status") == "completed":
        result["process_start_to_first_result_ms"] = max(
            float(result.get("process_start_to_first_result_ms") or 0.0),
            float(result.get("parent_process_ms") or 0.0),
        )
    return result


def _code_binding() -> dict[str, Any]:
    relative_paths = (
        *SEARCH_CODE_PATHS,
        "src/elden_rag/evaluation/p24_warm_path.py",
        "src/elden_rag/retrieval/evidence_hydrator.py",
        "src/elden_rag/retrieval/hybrid.py",
        "src/elden_rag/retrieval/vector.py",
        "src/elden_rag/storage/repository.py",
    )
    files = {path: _sha256(_ROOT / path) for path in relative_paths}
    digest = hashlib.sha256(
        json.dumps(files, sort_keys=True, separators=(",", ":")).encode("utf-8")
    ).hexdigest()
    return {"sha256": digest, "files": files}


def run_p24_diagnostics(
    *,
    plan_path: Path | str = _DEFAULT_PLAN,
    config_path: Path | str = _DEFAULT_CONFIG,
    vector_manifest_path: Path | str = _DEFAULT_VECTOR,
    runtime_manifest_path: Path | str | None = None,
    model_cache_dir: Path | str | None = None,
    output_root: Path | str = _ROOT / "artifacts" / "rag",
    report_path: Path | str | None = None,
    service_factory: Callable[..., SearchService] | None = None,
) -> dict[str, Any]:
    """Run P2.4 F1 only; no full dev or acceptance is read by this function."""

    plan_file = Path(plan_path).resolve()
    config_file = Path(config_path).resolve()
    vector_file = Path(vector_manifest_path).resolve()
    plan = load_p24_plan(plan_file)
    load_p24_manifest(plan=plan)
    config = HybridConfig.from_toml(config_file)
    fixed = _stage(plan, "F3")["parameters"]
    if any(
        actual != int(fixed[name])
        for name, actual in (
            ("rrf_k", config.rrf_k),
            ("fetch_k", config.fetch_k),
            ("vector_search_k", config.vector_search_k),
            ("output_k", config.output_k),
        )
    ) or config.enabled is not False or config.stage_timing is not True:
        raise P24WarmPathError("P2.4 config differs from the fixed P2.3 parameters")
    if _sha256(vector_file) != plan["frozen_inputs"]["p2_2_vector_manifest_sha256"]:
        raise P24WarmPathError("P2.4 vector manifest binding differs")
    report_file = (
        Path(report_path).resolve()
        if report_path is not None
        else Path(output_root).resolve() / _BUILD_ID / "reports" / "p2_4-f1.json"
    )
    if report_file.exists():
        raise P24WarmPathError("refusing to overwrite a P2.4 F1 report")
    records = load_p24_suite(plan=plan)
    by_id = {str(value["query_id"]): value for value in records}
    smoke_records = tuple(by_id[str(value)] for value in _stage(plan, "F1")["query_ids"])

    runtime_binding = None
    if runtime_manifest_path is not None:
        runtime_binding = _runtime_binding(Path(runtime_manifest_path).resolve(), plan=plan)
    if service_factory is None:
        if runtime_manifest_path is None or model_cache_dir is None:
            raise P24WarmPathError("P2.4 F1 requires an external local runtime manifest and model cache")
        service_factory = _default_service_factory(
            config_path=config_file,
            vector_manifest_path=vector_file,
            runtime_manifest_path=Path(runtime_manifest_path).resolve(),
            model_cache_dir=Path(model_cache_dir).resolve(),
        )

    candidate = _call_factory(service_factory, reuse=True, timing=True)
    control = _call_factory(service_factory, reuse=False, timing=True)
    repository = getattr(candidate, "repository", None)
    if repository is None:
        _close_service(candidate)
        _close_service(control)
        raise P24WarmPathError("P2.4 service factory did not expose its repository")
    try:
        candidate_result = _run_service(smoke_records, service=candidate, repository=repository)
        control_result = _run_service(smoke_records, service=control, repository=repository)
    finally:
        _close_service(candidate)
        _close_service(control)

    f1_gate = _stage(plan, "F1")["gate"]
    metrics = candidate_result["metrics"]
    timing_passed, timing_details = _timing_gate(
        candidate_result,
        required_query_ids=tuple(str(value["query_id"]) for value in smoke_records),
    )
    checks = {
        "required_recall_at_20": float(metrics.get("recall_at_20") or 0.0)
        >= float(f1_gate["required_recall_at_20"]),
        "evidence_contract_pass_rate": float(metrics.get("evidence_contract_compliance") or 0.0)
        >= float(f1_gate["evidence_contract_pass_rate"]),
        "forbidden_hits": int(metrics.get("forbidden_hits") or 0)
        <= int(f1_gate["forbidden_hits_max"]),
        "boundary_errors": int(metrics.get("boundary_errors") or 0)
        <= int(f1_gate["boundary_errors_max"]),
        "status_accuracy": float(metrics.get("status_accuracy") or 0.0)
        >= float(f1_gate["status_accuracy"]),
        "timing_integrity": timing_passed,
    }
    h1_passed, h1_details = _h1_gate(
        control_result,
        candidate_result,
        tuple(str(value) for value in _stage(plan, "F1")["slow_query_ids"]),
    )
    checks["h1_repeated_evidence_budget"] = h1_passed
    passed = all(checks.values())
    report = {
        "schema_version": 1,
        "report_version": "p2_4-f1-v1",
        "status": "passed" if passed else "failed",
        "full_dev_authorized": passed,
        "acceptance_authorized": False,
        "formal_profile": "p1",
        "bindings": {
            "plan_sha256": _sha256(plan_file),
            "design_sha256": plan["design_contract"]["design_sha256"],
            "config_sha256": _sha256(config_file),
            "vector_manifest_sha256": _sha256(vector_file),
            "runtime": runtime_binding or {"injected_service_factory": True},
            "code": _code_binding(),
        },
        "F1": {
            "passed": passed,
            "checks": checks,
            "timing_gate": timing_details,
            "h1": h1_details,
            "candidate": candidate_result,
            "control_without_reuse": control_result,
        },
        "next_stage": "F2_equivalence_and_full_dev" if passed else "stop",
    }
    report_file.parent.mkdir(parents=True, exist_ok=True)
    with report_file.open("x", encoding="utf-8", newline="\n") as handle:
        json.dump(report, handle, ensure_ascii=False, indent=2, sort_keys=True)
        handle.write("\n")
    report["report_path"] = str(report_file)
    return report


def _float_sequences_equal(left: Sequence[Any], right: Sequence[Any]) -> bool:
    if len(left) != len(right):
        return False
    try:
        return all(
            math.isclose(float(a), float(b), rel_tol=1e-10, abs_tol=1e-8)
            for a, b in zip(left, right)
        )
    except (TypeError, ValueError):
        return False


def compare_p24_equivalence(
    frozen_rows: Mapping[str, Mapping[str, Any]],
    candidate_rows: Mapping[str, Mapping[str, Any]],
) -> dict[str, Any]:
    """Compare behavior fields while ignoring harmless float serialization noise."""

    differences: list[dict[str, Any]] = []
    for query_id in sorted(set(frozen_rows) | set(candidate_rows)):
        before = frozen_rows.get(query_id)
        after = candidate_rows.get(query_id)
        if not isinstance(before, Mapping) or not isinstance(after, Mapping):
            differences.append({"query_id": query_id, "field": "row", "reason": "missing"})
            continue
        for field in (
            "actual_status",
            "ranked_entity_ids",
            "evidence_ids",
            "boundaries",
            "degraded_reason",
            "retrieval_profile",
            "backend",
        ):
            if before.get(field) != after.get(field):
                differences.append(
                    {
                        "query_id": query_id,
                        "field": field,
                        "before": before.get(field),
                        "after": after.get(field),
                    }
                )
        if not _float_sequences_equal(
            tuple(before.get("ranked_scores") or ()),
            tuple(after.get("ranked_scores") or ()),
        ):
            differences.append({"query_id": query_id, "field": "ranked_scores"})
    return {"passed": not differences, "difference_count": len(differences), "differences": differences}


def _frozen_p23_rows(plan: Mapping[str, Any]) -> dict[str, Mapping[str, Any]]:
    report = _load_json(_declared_path(plan["frozen_inputs"]["p2_3_dev_report_path"]))
    candidate = report.get("candidate")
    rows = candidate.get("per_query") if isinstance(candidate, Mapping) else None
    if not isinstance(rows, Sequence):
        raise P24WarmPathError("P2.3 frozen report has no candidate per-query rows")
    return {
        str(row["query_id"]): row
        for row in rows
        if isinstance(row, Mapping) and row.get("query_id")
    }


def _frozen_p23_baseline_metrics(plan: Mapping[str, Any]) -> Mapping[str, Any]:
    report = _load_json(_declared_path(plan["frozen_inputs"]["p2_3_dev_report_path"]))
    baseline = report.get("baseline_p1")
    metrics = baseline.get("metrics") if isinstance(baseline, Mapping) else None
    if not isinstance(metrics, Mapping):
        raise P24WarmPathError("P2.3 frozen report has no P1 baseline metrics")
    return metrics


def run_p24_dev(
    *,
    f1_report_path: Path | str,
    plan_path: Path | str = _DEFAULT_PLAN,
    config_path: Path | str = _DEFAULT_CONFIG,
    vector_manifest_path: Path | str = _DEFAULT_VECTOR,
    runtime_manifest_path: Path | str | None = None,
    model_cache_dir: Path | str | None = None,
    output_root: Path | str = _ROOT / "artifacts" / "rag",
    report_path: Path | str | None = None,
    service_factory: Callable[..., SearchService] | None = None,
) -> dict[str, Any]:
    """Run the single P2.4 F3 candidate over the frozen 32-query dev set."""

    plan_file = Path(plan_path).resolve()
    config_file = Path(config_path).resolve()
    vector_file = Path(vector_manifest_path).resolve()
    plan = load_p24_plan(plan_file)
    f1_file = Path(f1_report_path).resolve()
    f1 = _load_json(f1_file)
    if (
        f1.get("report_version") != "p2_4-f1-v1"
        or f1.get("status") != "passed"
        or f1.get("full_dev_authorized") is not True
    ):
        raise P24WarmPathError("P2.4 F1 report does not authorize F3")
    if f1.get("bindings", {}).get("plan_sha256") != _sha256(plan_file):
        raise P24WarmPathError("P2.4 F1 plan binding differs")
    config = HybridConfig.from_toml(config_file)
    fixed = _stage(plan, "F3")["parameters"]
    if any(
        actual != int(fixed[name])
        for name, actual in (
            ("rrf_k", config.rrf_k),
            ("fetch_k", config.fetch_k),
            ("vector_search_k", config.vector_search_k),
            ("output_k", config.output_k),
        )
    ) or config.enabled is not False or config.stage_timing is not True:
        raise P24WarmPathError("P2.4 config differs from the fixed candidate contract")
    if _sha256(vector_file) != plan["frozen_inputs"]["p2_2_vector_manifest_sha256"]:
        raise P24WarmPathError("P2.4 vector manifest binding differs")
    report_file = (
        Path(report_path).resolve()
        if report_path is not None
        else Path(output_root).resolve() / _BUILD_ID / "reports" / "p2_4-dev.json"
    )
    if report_file.exists():
        raise P24WarmPathError("refusing to overwrite the one-shot P2.4 dev report")
    records = load_p24_suite(plan=plan)
    runtime_binding = None
    if runtime_manifest_path is not None:
        runtime_binding = _runtime_binding(Path(runtime_manifest_path).resolve(), plan=plan)
    if service_factory is None:
        if runtime_manifest_path is None or model_cache_dir is None:
            raise P24WarmPathError("P2.4 F3 requires an external local runtime manifest and model cache")
        service_factory = _default_service_factory(
            config_path=config_file,
            vector_manifest_path=vector_file,
            runtime_manifest_path=Path(runtime_manifest_path).resolve(),
            model_cache_dir=Path(model_cache_dir).resolve(),
        )
    candidate = _call_factory(service_factory, reuse=True, timing=True)
    baseline = _call_factory(service_factory, reuse=False, timing=False)
    repository = getattr(candidate, "repository", None)
    if repository is None:
        _close_service(candidate)
        _close_service(baseline)
        raise P24WarmPathError("P2.4 service factory did not expose its repository")
    try:
        candidate_result = _run_service(records, service=candidate, repository=repository)
        baseline_result = _run_service(records, service=baseline, repository=repository)
    finally:
        _close_service(candidate)
        _close_service(baseline)
    metrics = candidate_result["metrics"]
    # Evidence-row reuse is intentionally behavior-preserving.  Therefore the
    # P2.4 quality gain is compared with the frozen P2.3 P1 baseline, while
    # the no-reuse service above remains the F2 control for call/equivalence
    # diagnostics rather than becoming a misleading zero-gain baseline.
    base_metrics = _frozen_p23_baseline_metrics(plan)
    gate = _stage(plan, "F3")["gate"]
    equivalence = compare_p24_equivalence(_frozen_p23_rows(plan), candidate_result["rows"])
    timing_passed, timing_details = _timing_gate(candidate_result)
    mrr_gain = float(metrics.get("mrr") or 0.0) - float(base_metrics.get("mrr") or 0.0)
    recall_gain = float(metrics.get("recall_at_20") or 0.0) - float(
        base_metrics.get("recall_at_20") or 0.0
    )
    checks = {
        "equivalence": equivalence["passed"],
        "macro_mrr_gain": mrr_gain >= float(gate["macro_mrr_gain_min"]),
        "recall_at_20_gain": recall_gain >= float(gate["recall_at_20_gain_min"]),
        "evidence_contract_pass_rate": float(metrics.get("evidence_contract_compliance") or 0.0)
        >= float(gate["evidence_contract_pass_rate"]),
        "forbidden_hits": int(metrics.get("forbidden_hits") or 0) <= int(gate["forbidden_hits_max"]),
        "boundary_errors": int(metrics.get("boundary_errors") or 0) <= int(gate["boundary_errors_max"]),
        "status_accuracy": float(metrics.get("status_accuracy") or 0.0) >= float(gate["status_accuracy"]),
        "timing_integrity": timing_passed,
    }
    eligible = all(checks.values())
    report = {
        "schema_version": 1,
        "report_version": "p2_4-dev-v1",
        "status": "selected" if eligible else "no_candidate",
        "formal_profile": "p1",
        "acceptance_executed": False,
        "acceptance_authorized": False,
        "bindings": {
            "plan_sha256": _sha256(plan_file),
            "design_sha256": plan["design_contract"]["design_sha256"],
            "config_sha256": _sha256(config_file),
            "vector_manifest_sha256": _sha256(vector_file),
            "runtime": runtime_binding or {"injected_service_factory": True},
            "f1_report_sha256": _sha256(f1_file),
            "code": _code_binding(),
        },
        "parameters": dict(_stage(plan, "F3")["parameters"]),
        "baseline_p1": {
            "source": plan["frozen_inputs"]["p2_3_dev_report_path"],
            "metrics": dict(base_metrics),
            "control_without_reuse": baseline_result,
        },
        "candidate": {
            **candidate_result,
            "gate": {
                "checks": checks,
                "mrr_gain": mrr_gain,
                "recall_at_20_gain": recall_gain,
                "timing": timing_details,
            },
            "equivalence": equivalence,
            "eligible": eligible,
        },
        "selection": {
            "candidate_count": 1,
            "eligible_count": 1 if eligible else 0,
            "selected": eligible,
            "rule": "one fixed evidence-reuse candidate; no parameter sweep",
        },
        "next_stage": "F4_stable_performance" if eligible else "stop",
    }
    report_file.parent.mkdir(parents=True, exist_ok=True)
    with report_file.open("x", encoding="utf-8", newline="\n") as handle:
        json.dump(report, handle, ensure_ascii=False, indent=2, sort_keys=True)
        handle.write("\n")
    report["report_path"] = str(report_file)
    return report


def _valid_stage_map(
    sample: Mapping[str, Any],
    names: Sequence[str],
    *,
    allow_negative: Sequence[str] = (),
) -> bool:
    values = sample.get("stage_timings_ms")
    if not isinstance(values, Mapping) or not set(names) <= set(values):
        return False
    negative_allowed = set(allow_negative)
    for name in names:
        value = values[name]
        if not isinstance(value, (int, float)) or not math.isfinite(float(value)):
            return False
        if name not in negative_allowed and float(value) < 0.0:
            return False
    return True


def _warm_gate(
    warm_samples: Sequence[Mapping[str, Any]],
    plan: Mapping[str, Any],
) -> tuple[bool, dict[str, Any]]:
    gate = _stage(plan, "F4")["gate"]
    required = int(_stage(plan, "F4")["warm_independent_processes"])
    p95_values = [sample.get("p95_ms") for sample in warm_samples]
    present_p95 = [value for value in p95_values if value is not None]
    valid_p95 = [
        value
        for value in present_p95
        if isinstance(value, (int, float))
        and math.isfinite(float(value))
        and float(value) >= 0.0
    ]
    checks = {
        "sample_count": len(warm_samples) == required,
        "sample_status": all(sample.get("status", "completed") == "completed" for sample in warm_samples),
        "query_count": all(sample.get("query_count") == 32 for sample in warm_samples),
        "p95_present": len(p95_values) == required and all(value is not None for value in p95_values),
        "p95_gate": len(p95_values) == required
        and len(valid_p95) == required
        and all(float(value) <= float(gate["warm_p95_ms_max"]) for value in valid_p95),
        "stage_coverage": all(
            sample.get("stage_coverage") is True
            and _valid_stage_map(
                sample,
                _REQUIRED_QUERY_STAGES,
                allow_negative=("unattributed_ms",),
            )
            for sample in warm_samples
        ),
    }
    return all(checks.values()), {
        "checks": checks,
        "p95_ms": [float(value) for value in valid_p95],
        "worst_p95_ms": max((float(value) for value in valid_p95), default=None),
    }


def _cold_gate(
    cold_samples: Sequence[Mapping[str, Any]],
    plan: Mapping[str, Any],
) -> tuple[bool, dict[str, Any]]:
    gate = _stage(plan, "F4")["gate"]
    required = int(_stage(plan, "F4")["cold_independent_processes"])
    values = [sample.get("process_start_to_first_result_ms") for sample in cold_samples]
    peak = [sample.get("peak_rss_bytes") for sample in cold_samples]
    disk = [sample.get("working_disk_bytes") for sample in cold_samples]
    present_values = [value for value in values if value is not None]
    present_peak = [value for value in peak if value is not None]
    present_disk = [value for value in disk if value is not None]
    valid_values = [
        value
        for value in present_values
        if isinstance(value, (int, float))
        and math.isfinite(float(value))
        and float(value) >= 0.0
    ]
    valid_peak = [
        value
        for value in present_peak
        if isinstance(value, (int, float))
        and math.isfinite(float(value))
        and float(value) >= 0.0
    ]
    valid_disk = [
        value
        for value in present_disk
        if isinstance(value, (int, float))
        and math.isfinite(float(value))
        and float(value) >= 0.0
    ]
    checks = {
        "sample_count": len(cold_samples) == required,
        "sample_status": all(sample.get("status", "completed") == "completed" for sample in cold_samples),
        "latency_present": len(values) == required and all(value is not None for value in values),
        "latency_gate": len(values) == required
        and len(valid_values) == required
        and all(float(value) <= float(gate["cold_process_to_first_ms_max"]) for value in valid_values),
        "stage_coverage": all(_valid_stage_map(sample, _REQUIRED_COLD_STAGES) for sample in cold_samples),
        "resources_present": len(peak) == required and len(disk) == required,
        "peak_ram_gate": len(peak) == required
        and len(valid_peak) == required
        and all(float(value) / (1024**3) <= float(gate["peak_ram_gb_max"]) for value in valid_peak),
        "working_disk_gate": len(disk) == required
        and len(valid_disk) == required
        and all(float(value) / (1024**3) <= float(gate["working_disk_gb_max"]) for value in valid_disk),
    }
    return all(checks.values()), {
        "checks": checks,
        "worst_process_start_to_first_result_ms": max(
            (float(value) for value in valid_values), default=None
        ),
        "peak_ram_gb": max((float(value) for value in valid_peak), default=0.0) / (1024**3),
        "working_disk_gb": max((float(value) for value in valid_disk), default=0.0) / (1024**3),
    }


def run_p24_performance(
    *,
    dev_report_path: Path | str,
    plan_path: Path | str = _DEFAULT_PLAN,
    config_path: Path | str = _DEFAULT_CONFIG,
    vector_manifest_path: Path | str = _DEFAULT_VECTOR,
    runtime_manifest_path: Path | str | None = None,
    model_cache_dir: Path | str | None = None,
    output_root: Path | str = _ROOT / "artifacts" / "rag",
    report_path: Path | str | None = None,
    warm_samples: Sequence[Mapping[str, Any]] | None = None,
    cold_samples: Sequence[Mapping[str, Any]] | None = None,
) -> dict[str, Any]:
    """Run or evaluate exactly three warm and five cold F4 samples.

    Tests may inject captured samples.  A normal runtime invocation supplies
    the external ONNX manifest and model cache, causing this function to start
    the fixed independent processes itself.  Extra samples are never accepted.
    """

    plan_file = Path(plan_path).resolve()
    config_file = Path(config_path).resolve()
    vector_file = Path(vector_manifest_path).resolve()
    plan = load_p24_plan(plan_file)
    config = HybridConfig.from_toml(config_file)
    fixed = _stage(plan, "F3")["parameters"]
    if any(
        actual != int(fixed[name])
        for name, actual in (
            ("rrf_k", config.rrf_k),
            ("fetch_k", config.fetch_k),
            ("vector_search_k", config.vector_search_k),
            ("output_k", config.output_k),
        )
    ) or config.enabled is not False or config.stage_timing is not True:
        raise P24WarmPathError("P2.4 F4 config differs from the frozen candidate contract")
    frozen = plan["frozen_inputs"]
    if _sha256(vector_file) != frozen["p2_2_vector_manifest_sha256"]:
        raise P24WarmPathError("P2.4 F4 vector manifest binding differs")
    dev_file = Path(dev_report_path).resolve()
    dev = _load_json(dev_file)
    if dev.get("report_version") != "p2_4-dev-v1" or dev.get("status") != "selected":
        raise P24WarmPathError("P2.4 F4 requires one selected F3 candidate")
    dev_bindings = dev.get("bindings")
    if not isinstance(dev_bindings, Mapping) or dev_bindings.get("plan_sha256") != _sha256(plan_file):
        raise P24WarmPathError("P2.4 F3 report is not bound to the selected plan")
    report_file = (
        Path(report_path).resolve()
        if report_path is not None
        else Path(output_root).resolve() / _BUILD_ID / "reports" / "p2_4-performance.json"
    )
    if report_file.exists():
        raise P24WarmPathError("refusing to overwrite the one-shot P2.4 F4 report")
    if (warm_samples is None) != (cold_samples is None):
        raise P24WarmPathError("P2.4 F4 requires both warm and cold samples together")

    runtime_binding: dict[str, Any] | None = None
    if runtime_manifest_path is not None:
        runtime_binding = _runtime_binding(
            Path(runtime_manifest_path).resolve(),
            plan=plan,
        )
    if warm_samples is None and cold_samples is None:
        if runtime_manifest_path is not None or model_cache_dir is not None:
            if runtime_manifest_path is None or model_cache_dir is None:
                raise P24WarmPathError(
                    "P2.4 F4 process probes require both runtime manifest and model cache"
                )
            runtime_file = Path(runtime_manifest_path).resolve()
            model_cache = Path(model_cache_dir).resolve()
            fixed_record = load_p24_suite(plan=plan)[0]
            warm_values: list[Mapping[str, Any]] = []
            for _ in range(int(_stage(plan, "F4")["warm_independent_processes"])):
                try:
                    warm_values.append(
                        _warm_probe(
                            config_path=config_file,
                            vector_manifest_path=vector_file,
                            runtime_manifest_path=runtime_file,
                            model_cache_dir=model_cache,
                            plan_path=plan_file,
                        )
                    )
                except P24WarmPathError as exc:
                    warm_values.append({"status": "failed", "error_code": type(exc).__name__})
            cold_values: list[Mapping[str, Any]] = []
            for _ in range(int(_stage(plan, "F4")["cold_independent_processes"])):
                try:
                    cold_values.append(
                        _cold_probe(
                            config_path=config_file,
                            vector_manifest_path=vector_file,
                            runtime_manifest_path=runtime_file,
                            model_cache_dir=model_cache,
                            record=fixed_record,
                        )
                    )
                except P24WarmPathError as exc:
                    cold_values.append({"status": "failed", "error_code": type(exc).__name__})
            warm = [dict(value) for value in warm_values]
            cold = [dict(value) for value in cold_values]
        else:
            warm = []
            cold = []
    else:
        warm = [dict(value) for value in warm_samples if isinstance(value, Mapping)]
        cold = [dict(value) for value in cold_samples if isinstance(value, Mapping)]
    warm_passed, warm_gate = _warm_gate(warm, plan)
    cold_passed, cold_gate = _cold_gate(cold, plan)
    passed = warm_passed and cold_passed
    report = {
        "schema_version": 1,
        "report_version": "p2_4-performance-v1",
        "status": "passed" if passed else "no_candidate",
        "formal_profile": "p1",
        "acceptance_authorized": False,
        "bindings": {
            "plan_sha256": _sha256(plan_file),
            "dev_report_sha256": _sha256(dev_file),
            "design_sha256": plan["design_contract"]["design_sha256"],
            "config_sha256": _sha256(config_file),
            "vector_manifest_sha256": _sha256(vector_file),
            "code": _code_binding(),
            "runtime": runtime_binding or {"injected_samples": True},
        },
        "warm": {"samples": warm, "gate": warm_gate},
        "cold": {"samples": cold, "gate": cold_gate},
        "execution_order": [
            "warm_1",
            "warm_2",
            "warm_3",
            "cold_1",
            "cold_2",
            "cold_3",
            "cold_4",
            "cold_5",
        ],
        "joint_gate_passed": passed,
        "next_stage": "prepare_external_sealed_metadata" if passed else "stop_keep_p1",
    }
    report_file.parent.mkdir(parents=True, exist_ok=True)
    with report_file.open("x", encoding="utf-8", newline="\n") as handle:
        json.dump(report, handle, ensure_ascii=False, indent=2, sort_keys=True)
        handle.write("\n")
    report["report_path"] = str(report_file)
    return report


__all__ = [
    "P24WarmPathError",
    "compare_p24_equivalence",
    "load_p24_manifest",
    "load_p24_plan",
    "load_p24_suite",
    "run_p24_dev",
    "run_p24_diagnostics",
    "run_p24_performance",
]
