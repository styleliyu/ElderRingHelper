"""P2.2 Hybrid recovery protocol and one-shot admission gate.

P2.2 is intentionally a new protocol rather than a wrapper around the old
P2/P2.1 benchmark.  The public development input is the already frozen
P2.1-dev split.  The formal acceptance file is an external sealed input and
is never discovered by this module; it can enter only through the explicit
one-shot function after a unique development candidate has been locked.
"""

from __future__ import annotations

from collections.abc import Callable, Iterable, Mapping, Sequence
from dataclasses import replace
import hashlib
import inspect
import json
import math
import os
from pathlib import Path
import platform
import statistics
import subprocess
import sys
import time
from typing import Any, Literal

from elden_rag.application import SearchResponse, SearchService
from elden_rag.evaluation.metrics import evaluate_query, macro_average
from elden_rag.retrieval import (
    EmbeddingCandidate,
    EmbeddingProtocol,
    HybridConfig,
    HybridEngine,
    SearchRequest,
    VectorRetriever,
)
from elden_rag.retrieval.embedding import (
    SentenceTransformerEmbeddingAdapter,
    default_model_cache_dir,
)
from elden_rag.retrieval.evidence_hydrator import evidence_contract_type
from elden_rag.storage import ReadOnlyRepository


_ROOT = Path(__file__).resolve().parents[3]
_BUILD_ID = "p1-4529453fc01e697b"
_DEFAULT_PLAN = _ROOT / "evals" / "p2_2" / "experiment-plan.yaml"
_DEFAULT_CONFIG = _ROOT / "config" / "rag" / "hybrid-p2_2.toml"
_P22_SCHEMA = _ROOT / "schemas" / "rag" / "p2_2-golden-set.schema.json"
_P22_REPORT_SCHEMA = _ROOT / "schemas" / "rag" / "p2_2-report.schema.json"
_P1_ACCEPTANCE = _ROOT / "evals" / "p1" / "acceptance.jsonl"
_CANONICAL_OUTPUT_ROOT = (_ROOT / "artifacts" / "rag").resolve()
_STATUS = {"ok": "results", "no_results": "empty", "ambiguous": "ambiguous"}
_BACKEND = "numpy_mmap_sidecar"
_REQUIRED_COLD_STAGES = (
    "repository",
    "model",
    "vector_backend",
    "search_service",
    "first_request",
)


class P22BenchmarkError(ValueError):
    """Raised when a P2.2 protocol or admission invariant is invalid."""


QueryRunner = Callable[[Mapping[str, Any], HybridConfig, str], Mapping[str, Any]]
ColdProbe = Callable[[HybridConfig, str], Mapping[str, Any]]


def _canonical(value: Any) -> str:
    return json.dumps(value, ensure_ascii=False, sort_keys=True, separators=(",", ":"))


def _sha256(path: Path) -> str:
    digest = hashlib.sha256()
    try:
        with path.open("rb") as handle:
            for block in iter(lambda: handle.read(1024 * 1024), b""):
                digest.update(block)
    except OSError as exc:
        raise P22BenchmarkError(f"cannot fingerprint P2.2 artifact {path}") from exc
    return digest.hexdigest()


def _sha256_bytes(value: bytes) -> str:
    return hashlib.sha256(value).hexdigest()


def _display(path: Path) -> str:
    try:
        return path.resolve().relative_to(_ROOT.resolve()).as_posix()
    except ValueError:
        return path.resolve().as_posix()


def _load_json(path: Path) -> dict[str, Any]:
    try:
        value = json.loads(path.read_text(encoding="utf-8"))
    except (OSError, UnicodeError, json.JSONDecodeError) as exc:
        raise P22BenchmarkError(f"invalid P2.2 JSON artifact {path}: {exc}") from exc
    if not isinstance(value, dict):
        raise P22BenchmarkError(f"expected a JSON object: {path}")
    return value


def _write_json(path: Path, value: Mapping[str, Any], *, exclusive: bool = False) -> None:
    path = path.resolve()
    path.parent.mkdir(parents=True, exist_ok=True)
    payload = _canonical(value) + "\n"
    if exclusive:
        try:
            with path.open("x", encoding="utf-8", newline="\n") as handle:
                handle.write(payload)
        except FileExistsError as exc:
            raise P22BenchmarkError(
                f"refusing to overwrite immutable P2.2 output: {path}"
            ) from exc
        return
    temporary = path.with_name(f".{path.name}.tmp")
    try:
        temporary.write_text(payload, encoding="utf-8", newline="\n")
        os.replace(temporary, path)
    except OSError as exc:
        try:
            temporary.unlink(missing_ok=True)
        except OSError:
            pass
        raise P22BenchmarkError(f"cannot write P2.2 report {path}") from exc


def _declared_path(value: Any) -> Path:
    if not isinstance(value, str) or not value.strip():
        raise P22BenchmarkError("P2.2 plan contains an invalid repository-relative path")
    path = (_ROOT / value).resolve()
    if not path.is_relative_to(_ROOT.resolve()):
        raise P22BenchmarkError(f"P2.2 path escapes the repository: {value}")
    return path


def _sha_field(value: Any, *, name: str, allow_none: bool = False) -> str | None:
    if value is None and allow_none:
        return None
    text = str(value or "").lower()
    if len(text) != 64 or any(character not in "0123456789abcdef" for character in text):
        raise P22BenchmarkError(f"{name} must be a SHA-256 hex digest")
    return text


def _validate_dataset_declaration(
    declaration: Mapping[str, Any],
    *,
    path: Path,
    expected_records: int,
    name: str,
) -> None:
    if int(declaration.get("records", -1)) != expected_records:
        raise P22BenchmarkError(f"P2.2 {name} record count is not pre-registered")
    declared_hash = _sha_field(declaration.get("sha256"), name=f"{name}.sha256")
    if declared_hash != _sha256(path):
        raise P22BenchmarkError(f"P2.2 {name} hash differs from the frozen plan")


def load_p22_plan(path: Path | str = _DEFAULT_PLAN) -> dict[str, Any]:
    """Load the frozen P2.2 plan without opening any acceptance file."""

    plan_path = Path(path).resolve()
    plan = _load_json(plan_path)
    if plan.get("status") != "pre_registered_frozen":
        raise P22BenchmarkError("P2.2 experiment plan must remain pre_registered_frozen")
    if plan.get("plan_id") != "p2_2-hybrid-recovery-v1":
        raise P22BenchmarkError("unexpected P2.2 plan ID")
    design = plan.get("design_contract")
    design_path = _ROOT / "docs" / "changes" / "p2-2-hybrid-recovery" / "DESIGN.md"
    if not isinstance(design, Mapping) or design.get("design_id") != "ELDEN-RAG-P22-001":
        raise P22BenchmarkError("P2.2 plan has no valid design binding")
    design_hash = _sha_field(design.get("design_sha256"), name="design_sha256")
    if design_hash != _sha256(design_path):
        raise P22BenchmarkError("P2.2 design contract fingerprint differs from DESIGN.md")

    scope = plan.get("scope")
    if not isinstance(scope, Mapping):
        raise P22BenchmarkError("P2.2 plan has no scope")
    if (
        int(scope.get("dev_records", -1)) != 32
        or int(scope.get("acceptance_records", -1)) != 16
        or int(scope.get("strata", -1)) != 8
        or int(scope.get("dev_per_stratum", -1)) != 4
        or int(scope.get("acceptance_per_stratum", -1)) != 2
    ):
        raise P22BenchmarkError("P2.2 plan has an invalid 32/16 stratified split")

    datasets = plan.get("datasets")
    if not isinstance(datasets, Mapping):
        raise P22BenchmarkError("P2.2 plan has no dataset declarations")
    required = {"schema", "dev", "acceptance", "p1_baseline", "chunk_schema"}
    if not required <= set(datasets):
        raise P22BenchmarkError("P2.2 plan is missing a dataset declaration")
    schema_decl = datasets["schema"]
    if not isinstance(schema_decl, Mapping):
        raise P22BenchmarkError("P2.2 schema declaration is invalid")
    schema_path = _declared_path(schema_decl.get("path"))
    _validate_dataset_declaration(schema_decl, path=schema_path, expected_records=1, name="schema")
    report_schema = plan.get("report_schema")
    if not isinstance(report_schema, Mapping):
        raise P22BenchmarkError("P2.2 plan has no report schema binding")
    report_schema_path = _declared_path(report_schema.get("path"))
    report_schema_hash = _sha_field(report_schema.get("sha256"), name="report_schema.sha256")
    if report_schema_hash != _sha256(report_schema_path):
        raise P22BenchmarkError("P2.2 report schema hash differs from the frozen plan")

    dev_decl = datasets["dev"]
    if not isinstance(dev_decl, Mapping):
        raise P22BenchmarkError("P2.2 dev declaration is invalid")
    dev_path = _declared_path(dev_decl.get("path"))
    if dev_path != (_ROOT / "evals" / "p2_1" / "dev.jsonl").resolve():
        raise P22BenchmarkError("P2.2 dev must use the registered P2.1-dev reference")
    _validate_dataset_declaration(dev_decl, path=dev_path, expected_records=32, name="dev")
    if dev_decl.get("expected_split") != "dev":
        raise P22BenchmarkError("P2.2 dev declaration has an invalid split")

    acceptance = datasets["acceptance"]
    if not isinstance(acceptance, Mapping):
        raise P22BenchmarkError("P2.2 acceptance declaration is invalid")
    if (
        acceptance.get("storage") != "external_sealed"
        or acceptance.get("path") is not None
        or acceptance.get("sha256") is not None
        or not bool(acceptance.get("metadata_only_in_workspace"))
        or not bool(acceptance.get("provided_at_runtime"))
        or not bool(acceptance.get("query_results_must_not_be_loaded_before_candidate"))
    ):
        raise P22BenchmarkError("P2.2 acceptance must be external and metadata-only in the workspace")
    if int(acceptance.get("records", -1)) != 16:
        raise P22BenchmarkError("P2.2 acceptance record count is not pre-registered")
    if _sha_field(acceptance.get("schema_sha256"), name="acceptance.schema_sha256") != schema_decl.get("sha256"):
        raise P22BenchmarkError("P2.2 acceptance is bound to a different golden-set schema")

    p1 = datasets["p1_baseline"]
    if not isinstance(p1, Mapping) or p1.get("build_id") != _BUILD_ID:
        raise P22BenchmarkError("P2.2 plan has no frozen P1 build binding")
    for key in ("build_manifest_sha256", "database_sha256", "chunks_sha256", "p1_acceptance_sha256"):
        _sha_field(p1.get(key), name=f"p1_baseline.{key}")

    embedding = plan.get("embedding_protocol")
    backend = plan.get("backend_protocol")
    hybrid = plan.get("hybrid_protocol")
    cold = plan.get("cold_protocol")
    metrics = plan.get("metrics")
    if not all(isinstance(value, Mapping) for value in (embedding, backend, hybrid, cold, metrics)):
        raise P22BenchmarkError("P2.2 plan has incomplete runtime protocols")
    if embedding.get("local_files_only") is not True or embedding.get("device") != "cpu" or embedding.get("dtype") != "float32":
        raise P22BenchmarkError("P2.2 embedding protocol is not local CPU float32")
    if backend.get("formal_backend") != _BACKEND or backend.get("qdrant_formal_candidate") is not False:
        raise P22BenchmarkError("P2.2 plan does not bind the NumPy-only formal backend")
    if int(cold.get("independent_processes", 0)) < 5 or cold.get("measure") != "process_start_to_first_result":
        raise P22BenchmarkError("P2.2 cold protocol must use at least five independent processes")
    quality = metrics.get("quality_gate")
    nonreg = metrics.get("non_regression")
    resources = metrics.get("resource_limits")
    if not all(isinstance(value, Mapping) for value in (quality, nonreg, resources)):
        raise P22BenchmarkError("P2.2 plan has incomplete gate thresholds")
    if float(quality.get("macro_mrr_gain_threshold", -1)) != 0.03 or float(quality.get("recall_at_20_gain_threshold", -1)) != 0.03:
        raise P22BenchmarkError("P2.2 quality thresholds are not frozen at 0.03")
    if float(nonreg.get("warm_p95_ms_max", -1)) != 138.42 or float(nonreg.get("cold_first_query_ms_max", -1)) != 2000.0:
        raise P22BenchmarkError("P2.2 performance thresholds differ from the registered P1 gate")
    if float(resources.get("peak_ram_gb_max", -1)) != 8.0 or float(resources.get("working_disk_gb_max", -1)) != 6.0:
        raise P22BenchmarkError("P2.2 resource thresholds differ from the registered gate")
    policy = plan.get("acceptance_policy")
    if not isinstance(policy, Mapping) or policy.get("single_final_gate_run") is not True or policy.get("receipt_before_execution") is not True:
        raise P22BenchmarkError("P2.2 acceptance policy is not one-shot")
    outputs = plan.get("outputs")
    if not isinstance(outputs, Mapping) or not all(outputs.get(key) for key in ("dev_report", "acceptance_report", "receipt", "decision_report", "final_report", "final_manifest")):
        raise P22BenchmarkError("P2.2 output paths are incomplete")
    return plan


def load_p22_manifest(path: Path | str | None = None, *, plan: Mapping[str, Any] | None = None) -> dict[str, Any]:
    """Validate the committed P2.2 protocol manifest and its public inputs."""

    manifest_path = Path(path).resolve() if path is not None else _ROOT / "evals" / "p2_2" / "manifest.json"
    selected_plan = dict(plan or load_p22_plan())
    plan_path = _ROOT / "evals" / "p2_2" / "experiment-plan.yaml"
    manifest = _load_json(manifest_path)
    if manifest.get("status") != "pre_registered_frozen" or manifest.get("manifest_version") != "p2_2-hybrid-recovery-v1":
        raise P22BenchmarkError("P2.2 manifest is not the frozen protocol manifest")
    if manifest.get("plan_path") != "evals/p2_2/experiment-plan.yaml" or manifest.get("plan_sha256") != _sha256(plan_path):
        raise P22BenchmarkError("P2.2 manifest plan binding is invalid")
    if manifest.get("schema_path") != "schemas/rag/p2_2-golden-set.schema.json" or manifest.get("schema_sha256") != _sha256(_P22_SCHEMA):
        raise P22BenchmarkError("P2.2 manifest golden-set schema binding is invalid")
    if manifest.get("report_schema_path") != "schemas/rag/p2_2-report.schema.json" or manifest.get("report_schema_sha256") != _sha256(_P22_REPORT_SCHEMA):
        raise P22BenchmarkError("P2.2 manifest report schema binding is invalid")
    split = manifest.get("split_policy") or {}
    dev_decl = selected_plan["datasets"]["dev"]
    if (
        split.get("dev_records") != 32
        or split.get("acceptance_records") != 16
        or split.get("dev_source") != dev_decl["path"]
        or split.get("dev_sha256") != dev_decl["sha256"]
        or split.get("external_acceptance_metadata_only") is not True
    ):
        raise P22BenchmarkError("P2.2 manifest split policy is invalid")
    source = manifest.get("source_snapshot") or {}
    p1 = selected_plan["datasets"]["p1_baseline"]
    if any(source.get(key) != p1.get(source_key) for key, source_key in (
        ("p1_build_manifest_sha256", "build_manifest_sha256"),
        ("p1_database_sha256", "database_sha256"),
        ("p1_chunks_sha256", "chunks_sha256"),
        ("p1_acceptance_sha256", "p1_acceptance_sha256"),
    )):
        raise P22BenchmarkError("P2.2 manifest P1 snapshot is invalid")
    thresholds = manifest.get("thresholds") or {}
    expected = {
        "macro_mrr_gain_min": 0.03,
        "recall_at_20_gain_min": 0.03,
        "warm_p95_ms_max": 138.42,
        "cold_process_to_first_ms_max": 2000.0,
        "peak_ram_gb_max": 8,
        "working_disk_gb_max": 6,
        "evidence_contract_failures_max": 0,
        "status_errors_max": 0,
        "forbidden_hits_max": 0,
        "boundary_errors_max": 0,
    }
    if any(float(thresholds.get(key, float("nan"))) != float(value) for key, value in expected.items()):
        raise P22BenchmarkError("P2.2 manifest thresholds are not bound to the plan")
    return manifest


def _validate_record_shape(record: Mapping[str, Any], *, split: str, prefix: str) -> None:
    required = {
        "schema_version",
        "query_id",
        "split",
        "equivalence_group",
        "query",
        "intent",
        "primary_stratum",
        "challenge_type",
        "data_scope",
        "required_entity_ids",
        "acceptable_entity_ids",
        "forbidden_entity_ids",
        "evidence_requirements",
        "expected_status",
        "notes",
    }
    if not required <= set(record) or record.get("schema_version") != 1 or record.get("split") != split:
        raise P22BenchmarkError(f"P2.2 {split} record is missing required protocol fields")
    if not str(record.get("query_id", "")).startswith(prefix):
        raise P22BenchmarkError(f"P2.2 {split} record has an invalid query ID")
    if not isinstance(record.get("equivalence_group"), str) or not record["equivalence_group"].startswith("p2_2-eq-"):
        raise P22BenchmarkError(f"P2.2 {split} record has an invalid equivalence group")


def _validate_schema_records(records: Sequence[Mapping[str, Any]], schema_path: Path) -> None:
    try:
        import jsonschema
    except ImportError:
        return
    schema = _load_json(schema_path)
    try:
        validator = jsonschema.Draft202012Validator(schema)
    except Exception as exc:
        raise P22BenchmarkError("P2.2 golden-set schema is invalid") from exc
    for record in records:
        errors = sorted(validator.iter_errors(record), key=lambda error: list(error.path))
        if errors:
            raise P22BenchmarkError(f"P2.2 record violates golden-set schema: {errors[0].message}")


def load_p22_suite(
    path: Path | str,
    *,
    split: Literal["dev"],
    plan: Mapping[str, Any] | None = None,
) -> tuple[dict[str, Any], ...]:
    """Load the public P2.2 development reference only."""

    if split != "dev":
        raise P22BenchmarkError("P2.2 acceptance is external and cannot be loaded by load_p22_suite")
    selected_plan = plan or load_p22_plan()
    declaration = selected_plan["datasets"]["dev"]
    declared_path = _declared_path(declaration["path"])
    suite_path = Path(path).resolve()
    if suite_path != declared_path:
        raise P22BenchmarkError(f"P2.2 dev suite must be the declared P2.1-dev file: {declared_path}")
    _validate_dataset_declaration(declaration, path=suite_path, expected_records=32, name="dev")
    try:
        lines = suite_path.read_text(encoding="utf-8").splitlines()
    except (OSError, UnicodeError) as exc:
        raise P22BenchmarkError(f"cannot read P2.2 public dev suite: {suite_path}") from exc
    records: list[dict[str, Any]] = []
    for line_number, line in enumerate(lines, 1):
        if not line.strip():
            continue
        try:
            value = json.loads(line)
        except json.JSONDecodeError as exc:
            raise P22BenchmarkError(f"invalid P2.2 dev record at line {line_number}") from exc
        if not isinstance(value, dict):
            raise P22BenchmarkError(f"P2.2 dev record is not an object at line {line_number}")
        if value.get("split") != "dev" or not str(value.get("query_id", "")).startswith("p2_1-dev-"):
            raise P22BenchmarkError("P2.2 dev reference is not the frozen P2.1-dev split")
        records.append(value)
    if len(records) != 32 or len({str(value.get("query_id")) for value in records}) != 32:
        raise P22BenchmarkError("P2.2 dev record count or query IDs are invalid")
    if len({str(value.get("equivalence_group")) for value in records}) != 32:
        raise P22BenchmarkError("P2.2 dev equivalence groups are not unique")
    return tuple(records)


def _request(record: Mapping[str, Any], *, limit: int = 20) -> SearchRequest:
    scope = record.get("data_scope") or {}
    return SearchRequest(
        str(record["query"]),
        entity_types=tuple(str(value) for value in record.get("entity_type_filters") or ()),
        content_scope=str(scope.get("content_scope", "all")),
        stat_context=str(scope.get("stat_context", "any")),
        limit=limit,
        limit_per_group=limit,
    )


def _canonical_status(value: Any, ranked: Sequence[str] = ()) -> str:
    if value is None:
        return "results" if ranked else "empty"
    raw = str(value)
    result = _STATUS.get(raw, raw) if raw in _STATUS else raw
    if result not in {"results", "empty", "ambiguous"}:
        raise P22BenchmarkError(f"unsupported P2.2 status: {result}")
    return result


def _response_row(response: SearchResponse, *, elapsed_ms: float) -> dict[str, Any]:
    result_views = tuple(
        sorted(
            (result for group in response.groups for result in group.results),
            key=lambda result: (-result.score, result.entity_id),
        )
    )
    ranked: list[str] = []
    evidence: dict[str, list[str]] = {}
    scores: list[float] = []
    for result in result_views:
        scores.append(float(result.score))
        for entity_id in (result.entity_id, *(str(item["entity_id"]) for item in result.variants)):
            if entity_id not in ranked:
                ranked.append(entity_id)
        values = [str(item.evidence_id) for item in result.evidence]
        evidence[result.entity_id] = values
        for variant in result.variants:
            variant_id = str(variant.get("entity_id") or "")
            if variant_id:
                evidence.setdefault(variant_id, values)
    diagnostics = response.query_plan.get("diagnostics", {})
    hydration = diagnostics.get("evidence_hydration") if isinstance(diagnostics, Mapping) else None
    return {
        "ranked_entity_ids": ranked,
        "ranked_scores": scores,
        "actual_status": _canonical_status(response.status, ranked),
        "evidence_ids": evidence,
        "latency_ms": float(elapsed_ms),
        "channel_latency_ms": dict(response.channel_latency_ms),
        "retrieval_profile": response.retrieval_profile,
        "backend": response.backend,
        "degraded_reason": response.degraded_reason,
        "hydration": hydration,
    }


def _invoke_runner(
    runner: Callable[..., Mapping[str, Any]],
    record: Mapping[str, Any],
    config: HybridConfig,
    backend: str,
) -> dict[str, Any]:
    try:
        signature = inspect.signature(runner)
        positional = [
            parameter
            for parameter in signature.parameters.values()
            if parameter.kind in {parameter.POSITIONAL_ONLY, parameter.POSITIONAL_OR_KEYWORD}
        ]
        varargs = any(parameter.kind is parameter.VAR_POSITIONAL for parameter in signature.parameters.values())
    except (TypeError, ValueError):
        positional = []
        varargs = True
    if varargs or len(positional) >= 3:
        value = runner(record, config, backend)
    elif len(positional) == 2:
        value = runner(record, config)
    else:
        value = runner(record)
    if not isinstance(value, Mapping):
        raise P22BenchmarkError("P2.2 query runner must return a mapping")
    return dict(value)


def _runner_for_backend(
    query_runner: QueryRunner | Mapping[str, QueryRunner],
    backend: str,
) -> QueryRunner:
    if isinstance(query_runner, Mapping):
        runner = query_runner.get(backend) or query_runner.get("default")
        if runner is None:
            raise P22BenchmarkError(f"no injected P2.2 query runner for backend {backend}")
        return runner
    return query_runner


def _timing(values: Iterable[float]) -> dict[str, float | int | None]:
    ordered = sorted(float(value) for value in values)
    if not ordered:
        return {"count": 0, "mean_ms": None, "p50_ms": None, "p95_ms": None, "max_ms": None}
    return {
        "count": len(ordered),
        "mean_ms": statistics.fmean(ordered),
        "p50_ms": ordered[max(0, math.ceil(0.50 * len(ordered)) - 1)],
        "p95_ms": ordered[max(0, math.ceil(0.95 * len(ordered)) - 1)],
        "max_ms": max(ordered),
    }


def _process_peak_rss_bytes() -> int | None:
    if os.name != "nt":
        return None
    try:
        import ctypes
        from ctypes import wintypes

        class _MemoryCounters(ctypes.Structure):
            _fields_ = [
                ("cb", wintypes.DWORD),
                ("PageFaultCount", wintypes.DWORD),
                ("PeakWorkingSetSize", ctypes.c_size_t),
                ("WorkingSetSize", ctypes.c_size_t),
                ("QuotaPeakPagedPoolUsage", ctypes.c_size_t),
                ("QuotaPagedPoolUsage", ctypes.c_size_t),
                ("QuotaPeakNonPagedPoolUsage", ctypes.c_size_t),
                ("QuotaNonPagedPoolUsage", ctypes.c_size_t),
                ("PagefileUsage", ctypes.c_size_t),
                ("PeakPagefileUsage", ctypes.c_size_t),
            ]

        counters = _MemoryCounters()
        counters.cb = ctypes.sizeof(_MemoryCounters)
        kernel32 = ctypes.WinDLL("kernel32", use_last_error=True)
        psapi = ctypes.WinDLL("psapi", use_last_error=True)
        kernel32.GetCurrentProcess.restype = wintypes.HANDLE
        psapi.GetProcessMemoryInfo.argtypes = [
            wintypes.HANDLE,
            ctypes.POINTER(_MemoryCounters),
            wintypes.DWORD,
        ]
        psapi.GetProcessMemoryInfo.restype = wintypes.BOOL
        process = kernel32.GetCurrentProcess()
        ok = psapi.GetProcessMemoryInfo(process, ctypes.byref(counters), counters.cb)
        return int(counters.PeakWorkingSetSize) if ok else None
    except (AttributeError, ImportError, OSError):
        return None


def _directory_size(path: Path) -> int:
    if not path.is_dir():
        return 0
    total = 0
    for child in path.rglob("*"):
        if child.is_file():
            try:
                total += child.stat().st_size
            except OSError:
                continue
    return total


def _build_metadata(repository: ReadOnlyRepository, plan: Mapping[str, Any], plan_path: Path) -> dict[str, Any]:
    baseline = plan["datasets"]["p1_baseline"]
    if repository.build_id != _BUILD_ID or repository.build_id != baseline["build_id"]:
        raise P22BenchmarkError("P2.2 repository is not the frozen P1 build")
    if str(repository.manifest.get("database_sha256") or "") != str(baseline["database_sha256"]):
        raise P22BenchmarkError("P2.2 repository database hash differs from the frozen baseline")
    if _sha256(repository.manifest_path) != str(baseline["build_manifest_sha256"]):
        raise P22BenchmarkError("P2.2 build manifest differs from the frozen baseline")
    return {
        "build_id": repository.build_id,
        "build_manifest_sha256": _sha256(repository.manifest_path),
        "database_sha256": str(repository.manifest.get("database_sha256") or ""),
        "plan_sha256": _sha256(plan_path),
    }


def _record_boundaries(
    repository: ReadOnlyRepository | None,
    record: Mapping[str, Any],
    ranked: Sequence[str],
    evidence_by_entity: Mapping[str, Sequence[str]],
) -> dict[str, int]:
    keys = (
        "pvp_contamination",
        "content_scope_contamination",
        "identity_form_cross_evidence",
        "invalid_or_missing_evidence",
        "invalid_relationship_evidence",
        "missing_required_relationships",
    )
    result = {key: 0 for key in keys}
    supplied = record.get("boundaries")
    if repository is None:
        if isinstance(supplied, Mapping):
            for key in keys:
                result[key] = int(supplied.get(key, 0) or 0)
        return result
    scope = record.get("data_scope") or {}
    requested_scope = str(scope.get("content_scope", "all"))
    requested_stat = str(scope.get("stat_context", "any"))
    permitted = set(str(value) for value in ranked)
    observed_relations: set[str] = set()
    for entity_id in ranked:
        entity = repository.get_entity(str(entity_id))
        if entity is None:
            result["invalid_or_missing_evidence"] += 1
        elif requested_scope in {"base", "dlc"}:
            result["content_scope_contamination"] += int(
                bool(entity.get("is_dlc")) != (requested_scope == "dlc")
            )
        for evidence_id in evidence_by_entity.get(str(entity_id), ()):
            raw = repository.get_evidence(str(evidence_id))
            if raw is None:
                result["invalid_or_missing_evidence"] += 1
                continue
            raw_type = str(raw.get("evidence_type") or "")
            if raw_type == "stat":
                context = str(raw.get("context") or "")
                if requested_stat == "pvp" and context != "pvp":
                    result["pvp_contamination"] += 1
                elif requested_stat != "pvp" and context == "pvp":
                    result["pvp_contamination"] += 1
            if raw_type == "relation":
                observed_relations.add(str(evidence_id))
                relation_mode = str((record.get("evidence_requirements") or {}).get("relationship_mode", "none"))
                if repository.get_relation(str(evidence_id)) is None or (
                    relation_mode == "confirmed_only"
                    and str(raw.get("certainty") or "").casefold() != "confirmed"
                ):
                    result["invalid_relationship_evidence"] += 1
            elif raw_type == "chunk":
                linked = {str(value) for value in raw.get("entity_ids") or ()}
                result["identity_form_cross_evidence"] += int(bool(linked) and linked.isdisjoint(permitted))
            elif raw.get("entity_id") and str(raw.get("entity_id")) not in permitted:
                result["identity_form_cross_evidence"] += 1
    required = {
        str(value)
        for value in (record.get("evidence_requirements") or {}).get("required_relationship_ids") or ()
    }
    result["missing_required_relationships"] = len(required - observed_relations)
    return result


def _row_contract(
    repository: ReadOnlyRepository | None,
    record: Mapping[str, Any],
    row: Mapping[str, Any],
) -> dict[str, Any]:
    requirements = record.get("evidence_requirements") or {}
    required_ids = tuple(str(value) for value in record.get("required_entity_ids") or ())
    minimum = int(requirements.get("minimum_evidence_count", 0) or 0)
    allowed = {str(value) for value in requirements.get("evidence_types") or ()}
    if not required_ids or not allowed or minimum == 0:
        return {"applicable": False, "passed": True, "failed_entity_ids": [], "reason": None}
    if "contract_passed" in row and row.get("contract_passed") is not None:
        passed = bool(row.get("contract_passed"))
        return {
            "applicable": True,
            "passed": passed,
            "failed_entity_ids": [] if passed else list(required_ids),
            "reason": row.get("contract_reason") if not passed else None,
        }
    if repository is None:
        return {
            "applicable": True,
            "passed": False,
            "failed_entity_ids": list(required_ids),
            "reason": "no repository or contract result supplied",
        }
    evidence_map = row.get("evidence_ids") or {}
    if not isinstance(evidence_map, Mapping):
        evidence_map = {}
    scope = record.get("data_scope") or {}
    content_scope = str(scope.get("content_scope", "all"))
    stat_context = str(scope.get("stat_context", "any"))
    relation_mode = str(requirements.get("relationship_mode", "none"))
    failed: list[str] = []
    for entity_id in required_ids:
        qualifying = 0
        for evidence_id in evidence_map.get(entity_id, ()) or ():
            raw = repository.get_evidence(str(evidence_id))
            if raw is None or evidence_contract_type(raw) not in allowed:
                continue
            raw_type = str(raw.get("evidence_type") or "")
            if raw_type == "chunk":
                owned = entity_id in {str(value) for value in raw.get("entity_ids") or ()}
            elif raw_type == "relation":
                owned = entity_id in {str(raw.get("source_entity_id") or ""), str(raw.get("target_entity_id") or "")}
            else:
                owned = str(raw.get("entity_id") or "") == entity_id
            if not owned or not (raw.get("sources") or raw.get("source_refs") or raw.get("source_ref")):
                continue
            if raw_type == "stat" and stat_context != "any":
                expected = {"pvp"} if stat_context == "pvp" else {"shared", "pve"}
                if str(raw.get("context") or "") not in expected:
                    continue
            if raw_type == "relation" and relation_mode == "confirmed_only" and str(raw.get("certainty") or "").casefold() != "confirmed":
                continue
            if raw_type != "chunk" and content_scope != "all" and raw.get("is_dlc") is not None:
                if bool(raw.get("is_dlc")) != (content_scope == "dlc"):
                    continue
            qualifying += 1
        if qualifying < minimum:
            failed.append(entity_id)
    return {
        "applicable": True,
        "passed": not failed,
        "failed_entity_ids": failed,
        "reason": None if not failed else "missing_or_invalid_evidence",
    }


def _evaluate_rows(
    records: Sequence[Mapping[str, Any]],
    rows: Mapping[str, Mapping[str, Any]],
    *,
    repository: ReadOnlyRepository | None,
    output_k: int = 20,
) -> dict[str, Any]:
    at5 = []
    at20 = []
    per_query: list[dict[str, Any]] = []
    timings: list[float] = []
    total_result_rows = 0
    cited_result_rows = 0
    status_correct = 0
    boundary_totals = {
        "pvp_contamination": 0,
        "content_scope_contamination": 0,
        "identity_form_cross_evidence": 0,
        "invalid_or_missing_evidence": 0,
        "invalid_relationship_evidence": 0,
        "missing_required_relationships": 0,
    }
    contracts: dict[str, dict[str, Any]] = {}
    for record in records:
        query_id = str(record["query_id"])
        if query_id not in rows:
            raise P22BenchmarkError(f"query runner omitted P2.2 query: {query_id}")
        row = dict(rows[query_id])
        ranked = tuple(str(value) for value in row.get("ranked_entity_ids") or ())
        if len(set(ranked)) != len(ranked):
            raise P22BenchmarkError(f"query runner returned duplicate IDs: {query_id}")
        actual_status = _canonical_status(row.get("actual_status", row.get("status")), ranked)
        expected_status = str(record.get("expected_status", "results"))
        common = {
            "query_id": query_id,
            "ranked_entity_ids": ranked,
            "required_entity_ids": record.get("required_entity_ids", ()),
            "acceptable_entity_ids": record.get("acceptable_entity_ids", ()),
            "forbidden_entity_ids": record.get("forbidden_entity_ids", ()),
            "expected_status": expected_status,
            "actual_status": actual_status,
        }
        row5 = evaluate_query(**common, k=5)
        row20 = evaluate_query(**common, k=output_k)
        at5.append(row5)
        at20.append(row20)
        status_correct += int(actual_status == expected_status)
        evidence_map = row.get("evidence_ids") or {}
        if not isinstance(evidence_map, Mapping):
            evidence_map = {}
        total_result_rows += len(ranked)
        cited_result_rows += sum(bool(evidence_map.get(entity_id)) for entity_id in ranked)
        boundaries = _record_boundaries(repository, record, ranked, evidence_map)
        for key in boundary_totals:
            boundary_totals[key] += int(boundaries.get(key, 0))
        contract = _row_contract(repository, record, row)
        contracts[query_id] = contract
        latency = row.get("latency_ms")
        if latency is not None:
            timings.append(float(latency))
        per_query.append(
            {
                "query_id": query_id,
                "primary_stratum": record.get("primary_stratum"),
                "challenge_type": record.get("challenge_type"),
                "expected_status": expected_status,
                "actual_status": actual_status,
                "required_entity_ids": [str(value) for value in record.get("required_entity_ids", ())],
                "acceptable_entity_ids": [str(value) for value in record.get("acceptable_entity_ids", ())],
                "forbidden_entity_ids": [str(value) for value in record.get("forbidden_entity_ids", ())],
                "ranked_entity_ids": list(ranked[:output_k]),
                "ranked_scores": [float(value) for value in (row.get("ranked_scores") or ())[:output_k]],
                "evidence_ids": {
                    str(key): [str(value) for value in values]
                    for key, values in sorted(evidence_map.items())
                    if isinstance(values, (list, tuple))
                },
                "contract": contract,
                "boundaries": boundaries,
                "metrics_at_5": {
                    "recall_at_k": row5.recall_at_k,
                    "precision_at_k": row5.precision_at_k,
                    "reciprocal_rank": row5.reciprocal_rank,
                    "forbidden_hits": row5.forbidden_hits,
                    "status_correct": row5.status_correct,
                },
                "metrics_at_20": {
                    "recall_at_k": row20.recall_at_k,
                    "precision_at_k": row20.precision_at_k,
                    "reciprocal_rank": row20.reciprocal_rank,
                    "forbidden_hits": row20.forbidden_hits,
                    "status_correct": row20.status_correct,
                },
                "latency_ms": float(latency) if latency is not None else None,
                "channel_latency_ms": dict(row.get("channel_latency_ms") or {}),
                "retrieval_profile": row.get("retrieval_profile"),
                "backend": row.get("backend"),
                "degraded_reason": row.get("degraded_reason"),
            }
        )
    macro5 = macro_average(at5)
    macro20 = macro_average(at20)
    applicable = [value for value in contracts.values() if value["applicable"]]
    passed_contracts = sum(bool(value["passed"]) for value in applicable)
    by_stratum: dict[str, list[Any]] = {}
    for metric in at20:
        source = next(item for item in per_query if item["query_id"] == metric.query_id)
        by_stratum.setdefault(str(source["primary_stratum"]), []).append(metric)
    stratum_metrics = {
        name: {
            "queries": len(values),
            "recall_at_20": macro_average(values).recall_at_k,
            "precision_at_20": macro_average(values).precision_at_k,
            "mrr": macro_average(values).mean_reciprocal_rank,
            "forbidden_hits": macro_average(values).forbidden_hits,
        }
        for name, values in sorted(by_stratum.items())
    }
    return {
        "metrics": {
            "recall_at_5": macro5.recall_at_k,
            "recall_at_20": macro20.recall_at_k,
            "precision_at_20": macro20.precision_at_k,
            "mrr": macro20.mean_reciprocal_rank,
            "forbidden_hits": macro20.forbidden_hits,
            "status_accuracy": status_correct / len(records) if records else None,
            "status_errors": len(records) - status_correct,
            "retrieval_queries": macro20.retrieval_query_count,
            "status_queries": len(records),
            "citation_coverage": cited_result_rows / total_result_rows if total_result_rows else None,
            "evidence_contract_compliance": passed_contracts / len(applicable) if applicable else None,
            "evidence_contract_failures": len(applicable) - passed_contracts,
            "boundary_errors": sum(boundary_totals.values()) + macro20.forbidden_hits,
            "boundaries": boundary_totals,
            "by_stratum": stratum_metrics,
        },
        "per_query": per_query,
        "timing_ms": _timing(timings),
        "contracts": contracts,
    }


def _descriptor(config: HybridConfig) -> dict[str, Any]:
    return {
        "backend": config.backend,
        "mode": config.mode,
        "admission_mode": config.admission_mode,
        "rrf_k": config.rrf_k,
        "fetch_k": config.fetch_k,
        "vector_search_k": config.vector_search_k,
        "output_k": config.output_k,
        "channel_weights": dict(config.channel_weights),
        "protected_channels": list(config.protected_channels),
        "vector_intents": list(config.vector_intents),
        "skip_empty": config.skip_empty,
        "skip_ambiguous": config.skip_ambiguous,
        "evidence_hydration": config.evidence_hydration,
    }


def _config_space(base: HybridConfig, plan: Mapping[str, Any]) -> tuple[tuple[HybridConfig, dict[str, Any]], ...]:
    protocol = plan["hybrid_protocol"]
    rrfs = tuple(dict.fromkeys(int(value) for value in protocol.get("rrf_k", (base.rrf_k,))))
    fetches = tuple(dict.fromkeys(int(value) for value in protocol.get("channel_fetch_k", (base.fetch_k,))))
    if any(value < 1 for value in (*rrfs, *fetches)):
        raise P22BenchmarkError("P2.2 sweep contains a non-positive parameter")
    values: list[tuple[HybridConfig, dict[str, Any]]] = []
    for rrf_k in rrfs:
        for fetch_k in fetches:
            config = replace(
                base,
                enabled=True,
                backend=_BACKEND,
                admission_mode="hard_anchor_competitive",
                evidence_hydration=True,
                rrf_k=rrf_k,
                fetch_k=fetch_k,
            )
            values.append((config, _descriptor(config)))
    return tuple(values)


def _run_injected(
    records: Sequence[Mapping[str, Any]],
    *,
    query_runner: QueryRunner | Mapping[str, QueryRunner],
    config: HybridConfig,
    backend: str,
) -> dict[str, Mapping[str, Any]]:
    runner = _runner_for_backend(query_runner, backend)
    return {
        str(record["query_id"]): _invoke_runner(runner, record, config, backend)
        for record in records
    }


def _run_service(records: Sequence[Mapping[str, Any]], *, service: SearchService) -> dict[str, Mapping[str, Any]]:
    rows: dict[str, Mapping[str, Any]] = {}
    for record in records:
        started = time.perf_counter()
        response = service.search(_request(record))
        rows[str(record["query_id"])] = _response_row(
            response,
            elapsed_ms=(time.perf_counter() - started) * 1000.0,
        )
    return rows


def _validate_vector_manifest(path: Path, plan: Mapping[str, Any], plan_path: Path) -> dict[str, Any]:
    manifest = _load_json(path)
    if manifest.get("backend") != _BACKEND or manifest.get("manifest_version") != "p2_2-numpy-mmap-index-v1":
        raise P22BenchmarkError("P2.2 formal vector manifest must be the versioned NumPy index")
    if manifest.get("build_id") != _BUILD_ID or manifest.get("plan_sha256") != _sha256(plan_path):
        raise P22BenchmarkError("P2.2 vector manifest is not bound to the frozen build and plan")
    candidate = manifest.get("candidate")
    candidates = plan.get("model_candidates") or ()
    if not isinstance(candidate, Mapping) or not any(
        all(candidate.get(key) == registered.get(key) for key in ("candidate_id", "model_id", "revision", "embedding_dimension", "max_sequence_length"))
        for registered in candidates
        if isinstance(registered, Mapping)
    ):
        raise P22BenchmarkError("P2.2 vector manifest candidate is not registered")
    protocol = manifest.get("protocol")
    if not isinstance(protocol, Mapping) or protocol.get("protocol_version") != plan["embedding_protocol"]["protocol_version"]:
        raise P22BenchmarkError("P2.2 vector manifest embedding protocol differs from plan")
    registered_search_k = tuple(int(value) for value in plan["hybrid_protocol"]["vector_search_k"])
    if int(manifest.get("vector_top_k", 0)) not in registered_search_k:
        raise P22BenchmarkError("P2.2 vector manifest search depth differs from plan")
    filter_index = manifest.get("filter_index")
    if not isinstance(filter_index, Mapping) or filter_index.get("version") != "p2_2-filter-index-v1":
        raise P22BenchmarkError("P2.2 vector manifest has no bound filter index")
    return {
        "path": _display(path),
        "sha256": _sha256(path),
        "backend": _BACKEND,
        "collection_name": manifest.get("collection_name", "numpy_mmap_sidecar"),
        "point_count": int(manifest.get("point_count", 0)),
        "dimension": int(manifest.get("dimension", 0)),
        "candidate": dict(candidate),
        "protocol": dict(protocol),
        "manifest": manifest,
    }


def _normalise_performance(value: Mapping[str, Any] | None, *, warm: Mapping[str, Any]) -> dict[str, Any]:
    if not isinstance(value, Mapping):
        return {
            "process_start_to_first_result_ms": None,
            "startup_to_ready_ms": None,
            "first_query_after_ready_ms": None,
            "stage_timings_ms": {},
            "cold_samples": [],
            "peak_rss_bytes": None,
            "working_disk_bytes": None,
            "warm": dict(warm),
            "status": "not_run",
        }
    raw_samples = value.get("cold_samples", value.get("samples", ()))
    samples = [dict(sample) for sample in raw_samples if isinstance(sample, Mapping)] if isinstance(raw_samples, Sequence) and not isinstance(raw_samples, (str, bytes)) else []
    def maximum(name: str) -> float | None:
        values = [float(sample[name]) for sample in samples if sample.get(name) is not None]
        return max(values) if values else None
    stage_values: dict[str, list[float]] = {}
    for sample in samples:
        timings = sample.get("stage_timings_ms")
        if isinstance(timings, Mapping):
            for name, timing in timings.items():
                if timing is not None:
                    stage_values.setdefault(str(name), []).append(float(timing))
    peak_values = [int(sample["peak_rss_bytes"]) for sample in samples if sample.get("peak_rss_bytes") is not None]
    disk_values = [int(sample["working_disk_bytes"]) for sample in samples if sample.get("working_disk_bytes") is not None]
    return {
        "process_start_to_first_result_ms": maximum("process_start_to_first_result_ms"),
        "startup_to_ready_ms": maximum("startup_to_ready_ms"),
        "first_query_after_ready_ms": maximum("first_query_after_ready_ms"),
        "stage_timings_ms": {name: max(values) for name, values in sorted(stage_values.items())},
        "cold_samples": samples,
        "peak_rss_bytes": max(peak_values) if peak_values else value.get("peak_rss_bytes"),
        "working_disk_bytes": max(disk_values) if disk_values else value.get("working_disk_bytes"),
        "warm": dict(warm),
        "status": str(value.get("status") or ("completed" if samples else "not_run")),
    }


def _invoke_cold_probe(cold_probe: ColdProbe | Mapping[str, Mapping[str, Any]] | None, config: HybridConfig, backend: str) -> Mapping[str, Any] | None:
    if cold_probe is None:
        return None
    if isinstance(cold_probe, Mapping):
        value = cold_probe.get(backend) or cold_probe.get("default")
        return value if isinstance(value, Mapping) else None
    try:
        signature = inspect.signature(cold_probe)
        positional = [parameter for parameter in signature.parameters.values() if parameter.kind in {parameter.POSITIONAL_ONLY, parameter.POSITIONAL_OR_KEYWORD}]
    except (TypeError, ValueError):
        positional = [None, None]
    value = cold_probe(config, backend) if len(positional) >= 2 else cold_probe(config)  # type: ignore[misc]
    if not isinstance(value, Mapping):
        raise P22BenchmarkError("P2.2 cold probe must return a mapping")
    return value


def _cold_gate(performance: Mapping[str, Any], plan: Mapping[str, Any]) -> tuple[bool, dict[str, Any]]:
    nonreg = plan["metrics"]["non_regression"]
    resources = plan["metrics"]["resource_limits"]
    samples = performance.get("cold_samples")
    samples = samples if isinstance(samples, list) else []
    required_count = int(plan["cold_protocol"]["independent_processes"])
    process_values = [sample.get("process_start_to_first_result_ms") for sample in samples if isinstance(sample, Mapping)]
    stages_ok = all(
        isinstance(sample, Mapping)
        and set(_REQUIRED_COLD_STAGES) <= set((sample.get("stage_timings_ms") or {}).keys())
        for sample in samples
    )
    cold_ok = (
        len(samples) >= required_count
        and len(process_values) == len(samples)
        and all(value is not None and float(value) <= float(nonreg["cold_first_query_ms_max"]) for value in process_values)
        and stages_ok
    )
    peak = performance.get("peak_rss_bytes")
    disk = performance.get("working_disk_bytes")
    resource_ok = (
        peak is not None
        and disk is not None
        and float(peak) / (1024**3) <= float(resources["peak_ram_gb_max"])
        and float(disk) / (1024**3) <= float(resources["working_disk_gb_max"])
    )
    return cold_ok and resource_ok, {
        "independent_processes": len(samples),
        "required_processes": required_count,
        "required_stages": list(_REQUIRED_COLD_STAGES),
        "cold_process_to_first_ms": max((float(value) for value in process_values if value is not None), default=None),
        "peak_ram_gb": float(peak) / (1024**3) if peak is not None else None,
        "working_disk_gb": float(disk) / (1024**3) if disk is not None else None,
        "checks": {
            "sample_count": len(samples) >= required_count,
            "process_start_to_first_result_ms": cold_ok,
            "stage_coverage": stages_ok,
            "peak_ram_gb": peak is not None and float(peak) / (1024**3) <= float(resources["peak_ram_gb_max"]),
            "working_disk_gb": disk is not None and float(disk) / (1024**3) <= float(resources["working_disk_gb_max"]),
        },
    }


def _quality_eligibility(candidate: Mapping[str, Any], baseline: Mapping[str, Any], plan: Mapping[str, Any]) -> tuple[bool, dict[str, Any]]:
    metrics = candidate["metrics"]
    baseline_metrics = baseline["metrics"]
    quality = plan["metrics"]["quality_gate"]
    nonreg = plan["metrics"]["non_regression"]
    mrr_gain = float(metrics.get("mrr") or 0.0) - float(baseline_metrics.get("mrr") or 0.0)
    recall_gain = float(metrics.get("recall_at_20") or 0.0) - float(baseline_metrics.get("recall_at_20") or 0.0)
    performance = candidate.get("performance") or {}
    warm = performance.get("warm") or candidate.get("timing_ms") or {}
    cold_passed, cold_detail = _cold_gate(performance, plan)
    checks = {
        "quality_gain_path": mrr_gain >= float(quality["macro_mrr_gain_threshold"]) or recall_gain >= float(quality["recall_at_20_gain_threshold"]),
        "evidence_contracts": int(metrics.get("evidence_contract_failures", 0)) == 0,
        "status_accuracy": float(metrics.get("status_accuracy") or 0.0) == 1.0,
        "forbidden_hits": int(metrics.get("forbidden_hits", 0)) == 0,
        "boundary_errors": int(metrics.get("boundary_errors", 0)) == 0,
        "p1_dev_recall_no_drop": (
            metrics.get("recall_at_20") is not None
            and baseline_metrics.get("recall_at_20") is not None
            and float(metrics["recall_at_20"]) >= float(baseline_metrics["recall_at_20"])
        ),
        "warm_p95_ms": warm.get("p95_ms") is not None and float(warm["p95_ms"]) <= float(nonreg["warm_p95_ms_max"]),
        "cold_and_resources": cold_passed,
    }
    return all(checks.values()), {
        "macro_mrr_gain": mrr_gain,
        "recall_at_20_gain": recall_gain,
        "checks": checks,
        "cold": cold_detail,
    }


def _rank_signature(rows: Mapping[str, Mapping[str, Any]], records: Sequence[Mapping[str, Any]]) -> str:
    return _canonical(
        [
            {
                "query_id": str(record["query_id"]),
                "ids": list(rows[str(record["query_id"])].get("ranked_entity_ids") or ()),
                "scores": [float(value) for value in (rows[str(record["query_id"])].get("ranked_scores") or ())],
                "status": _canonical_status(rows[str(record["query_id"])].get("actual_status"), rows[str(record["query_id"])].get("ranked_entity_ids") or ()),
            }
            for record in records
        ]
    )


def _parameter_sensitivity(
    runs: Sequence[Mapping[str, Any]],
    descriptors: Sequence[Mapping[str, Any]],
) -> dict[str, Any]:
    grouped: dict[str, list[Mapping[str, Any]]] = {}
    for run in runs:
        grouped.setdefault(str(run["signature"]), []).append(run["parameters"])
    equivalent_groups = [values for values in grouped.values() if len(values) > 1]
    registered_values = {name: sorted({descriptor[name] for descriptor in descriptors}) for name in ("rrf_k", "fetch_k")}
    retained_dimensions: list[str] = []
    removed_dimensions: list[dict[str, Any]] = []
    dimensions = ("rrf_k", "fetch_k")
    for name in dimensions:
        controlled: dict[str, list[Mapping[str, Any]]] = {}
        for run in runs:
            parameters = run["parameters"]
            control = _canonical(
                {other: parameters.get(other) for other in dimensions if other != name}
            )
            controlled.setdefault(control, []).append(run)
        changes_signature = any(
            len({value["parameters"].get(name) for value in group}) > 1
            and len({str(value["signature"]) for value in group}) > 1
            for group in controlled.values()
        )
        if changes_signature:
            retained_dimensions.append(name)
        else:
            removed_dimensions.append({"dimension": name, "reason": "no ranking/status signature change"})
    return {
        "signature": "ranked_entity_ids+ranked_scores+status",
        "registered_configurations": len(descriptors),
        "retained_configurations": len(grouped),
        "registered_values": registered_values,
        "retained_dimensions": retained_dimensions,
        "removed_noop_dimensions": removed_dimensions,
        "equivalent_groups": equivalent_groups,
    }


def _code_digest() -> tuple[str, list[dict[str, str]]]:
    paths: list[Path] = []
    source_root = _ROOT / "src" / "elden_rag"
    paths.extend(path for path in source_root.rglob("*.py") if path.is_file())
    paths.extend(
        path
        for path in (
            _ROOT / "config" / "rag" / "hybrid-p2_2.toml",
            _ROOT / "schemas" / "rag" / "p2_2-golden-set.schema.json",
            _ROOT / "schemas" / "rag" / "p2_2-report.schema.json",
            _ROOT / "pyproject.toml",
            _ROOT / "uv.lock",
        )
        if path.is_file()
    )
    items = [{"path": _display(path), "sha256": _sha256(path)} for path in sorted(set(paths), key=_display)]
    digest = hashlib.sha256()
    for item in items:
        digest.update(item["path"].encode("utf-8"))
        digest.update(b"\0")
        digest.update(item["sha256"].encode("ascii"))
        digest.update(b"\n")
    return digest.hexdigest(), items


def _base_report(plan: Mapping[str, Any], plan_path: Path, *, split: str, build: Mapping[str, Any], queries: int) -> dict[str, Any]:
    return {
        "schema_version": 1,
        "report_version": "p2_2-hybrid-recovery-v1",
        "task": "P2.2-T3" if split == "dev" else "P2.2-T4",
        "status": "completed",
        "split": split,
        "evaluation": {
            "source": "p2_1-dev-read-only" if split == "dev" else "external-sealed-metadata",
            "queries": queries,
            "acceptance_used": split == "acceptance",
        },
        "plan": {
            "path": _display(plan_path),
            "sha256": _sha256(plan_path),
            "plan_id": plan["plan_id"],
            "design_sha256": plan["design_contract"]["design_sha256"],
        },
        "build": dict(build),
        "environment": {"platform": platform.platform(), "python": platform.python_version()},
    }


def _public_config_dict(config: HybridConfig) -> dict[str, Any]:
    """Serialize config metadata without leaking the local checkout path."""

    value = config.as_dict()
    value["path"] = _display(config.path)
    return value


def _candidate_binding(
    plan: Mapping[str, Any],
    plan_path: Path,
    config: HybridConfig,
    *,
    vector_manifest: Mapping[str, Any] | None,
) -> dict[str, Any]:
    code_sha, _ = _code_digest()
    model = dict((plan.get("model_candidates") or [{}])[0])
    return {
        "code_sha256": code_sha,
        "config_path": _display(config.path),
        "config_sha256": config.sha256,
        "plan_sha256": _sha256(plan_path),
        "dev_sha256": plan["datasets"]["dev"]["sha256"],
        "model": {
            key: model[key]
            for key in ("candidate_id", "model_id", "revision", "embedding_dimension", "max_sequence_length")
            if key in model
        },
        "vector_manifest": (
            {key: vector_manifest.get(key) for key in ("path", "sha256", "backend", "point_count", "dimension", "candidate", "protocol")}
            if vector_manifest is not None
            else {"backend": _BACKEND, "injected": True, "path": None, "sha256": None}
        ),
    }


def _cold_worker(config_path: Path, manifest_path: Path, model_cache_dir: Path) -> None:
    """Run one cold probe in a fresh process and emit only safe metadata."""

    started = time.perf_counter()
    stages: dict[str, float] = {}
    repository: ReadOnlyRepository | None = None
    vector: VectorRetriever | None = None
    try:
        plan = load_p22_plan()
        records = load_p22_suite(_ROOT / plan["datasets"]["dev"]["path"], split="dev", plan=plan)
        config = HybridConfig.from_toml(config_path)
        build_manifest = _ROOT / "artifacts" / "rag" / _BUILD_ID / "build-manifest.json"
        stage = time.perf_counter()
        repository = ReadOnlyRepository.open_manifest(build_manifest)
        stages["repository"] = (time.perf_counter() - stage) * 1000.0
        manifest = _load_json(manifest_path)
        candidate = EmbeddingCandidate.from_mapping(manifest["candidate"])
        protocol = EmbeddingProtocol.from_mapping(manifest["protocol"])
        stage = time.perf_counter()
        adapter = SentenceTransformerEmbeddingAdapter(candidate, protocol, model_cache_dir=model_cache_dir, local_files_only=True)
        stages["model"] = (time.perf_counter() - stage) * 1000.0
        stage = time.perf_counter()
        vector = VectorRetriever.open(repository, manifest_path=str(manifest_path), adapter=adapter)
        stages["vector_backend"] = (time.perf_counter() - stage) * 1000.0
        stage = time.perf_counter()
        service = SearchService(repository, hybrid_engine=HybridEngine(config, enabled=True), vector_retriever=vector)
        stages["search_service"] = (time.perf_counter() - stage) * 1000.0
        ready_ms = (time.perf_counter() - started) * 1000.0
        stage = time.perf_counter()
        service.search(_request(records[0]))
        stages["first_request"] = (time.perf_counter() - stage) * 1000.0
        print(
            json.dumps(
                {
                    "status": "completed",
                    "process_start_to_first_result_ms": (time.perf_counter() - started) * 1000.0,
                    "startup_to_ready_ms": ready_ms,
                    "first_query_after_ready_ms": stages["first_request"],
                    "stage_timings_ms": stages,
                    "peak_rss_bytes": _process_peak_rss_bytes(),
                    "working_disk_bytes": _directory_size(manifest_path.parent),
                },
                sort_keys=True,
            )
        )
    except Exception as exc:  # pragma: no cover - exercised by local runtime failures
        print(json.dumps({"status": "failed", "error_code": type(exc).__name__}, sort_keys=True))
    finally:
        if vector is not None and getattr(vector, "store", None) is not None:
            vector.store.close()  # type: ignore[union-attr]
        if repository is not None:
            repository.close()


def _cold_processes(config_path: Path, manifest_path: Path, model_cache_dir: Path, plan: Mapping[str, Any]) -> dict[str, Any]:
    samples: list[dict[str, Any]] = []
    process_count = int(plan["cold_protocol"]["independent_processes"])
    worker = "from pathlib import Path; import sys; from elden_rag.evaluation.p22_benchmark import _cold_worker; _cold_worker(Path(sys.argv[1]), Path(sys.argv[2]), Path(sys.argv[3]))"
    for _ in range(process_count):
        started = time.perf_counter()
        try:
            completed = subprocess.run(
                [sys.executable, "-c", worker, str(config_path), str(manifest_path), str(model_cache_dir)],
                cwd=_ROOT,
                env={
                    **os.environ,
                    "PYTHONPATH": str(_ROOT / "src") + os.pathsep + os.environ.get("PYTHONPATH", ""),
                    "HF_HUB_OFFLINE": "1",
                    "TRANSFORMERS_OFFLINE": "1",
                    "HF_DATASETS_OFFLINE": "1",
                },
                capture_output=True,
                text=True,
                timeout=120,
                check=False,
            )
        except subprocess.TimeoutExpired:
            samples.append(
                {
                    "status": "failed",
                    "error_code": "TimeoutExpired",
                    "process_start_to_first_result_ms": (time.perf_counter() - started) * 1000.0,
                    "stage_timings_ms": {},
                }
            )
            continue
        parent_elapsed = (time.perf_counter() - started) * 1000.0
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
            samples.append({"status": "failed", "process_start_to_first_result_ms": None, "stage_timings_ms": {}})
            continue
        parsed["process_start_to_first_result_ms"] = max(float(parsed.get("process_start_to_first_result_ms") or 0.0), parent_elapsed)
        samples.append(parsed)
    return {"status": "completed", "samples": samples}


def run_p22_dev(
    *,
    output_root: Path | str = Path("artifacts/rag"),
    plan_path: Path | str = _DEFAULT_PLAN,
    config_path: Path | str = _DEFAULT_CONFIG,
    vector_manifest_path: Path | str | None = None,
    query_runner: QueryRunner | Mapping[str, QueryRunner] | None = None,
    cold_probe: ColdProbe | Mapping[str, Mapping[str, Any]] | None = None,
    report_path: Path | str | None = None,
    model_cache_dir: Path | str | None = None,
) -> dict[str, Any]:
    """Run P2.2 development comparison and lock at most one eligible candidate."""

    plan_file = Path(plan_path).resolve()
    plan = load_p22_plan(plan_file)
    records = load_p22_suite(_declared_path(plan["datasets"]["dev"]["path"]), split="dev", plan=plan)
    base_config = HybridConfig.from_toml(Path(config_path).resolve())
    output_root = Path(output_root).resolve()
    build_manifest_path = output_root / _BUILD_ID / "build-manifest.json"
    repository: ReadOnlyRepository | None = None
    vector_metadata: dict[str, Any] | None = None
    build: dict[str, Any]
    try:
        if query_runner is None:
            repository = ReadOnlyRepository.open_manifest(build_manifest_path)
            build = _build_metadata(repository, plan, plan_file)
            baseline_rows = _run_service(records, service=SearchService(repository))
        else:
            build = {"build_id": _BUILD_ID, "plan_sha256": _sha256(plan_file), "injected_runner": True}
            baseline_rows = _run_injected(
                records,
                query_runner=query_runner,
                config=replace(base_config, enabled=False),
                backend="p1",
            )
        baseline = _evaluate_rows(records, baseline_rows, repository=repository, output_k=base_config.output_k)
        configs = _config_space(base_config, plan)
        registered_descriptors = [descriptor for _, descriptor in configs]
        config_by_descriptor = {
            _canonical(descriptor): config for config, descriptor in configs
        }
        runs: list[dict[str, Any]] = []
        if vector_manifest_path is not None:
            vector_path = Path(vector_manifest_path).resolve()
            vector_metadata = _validate_vector_manifest(vector_path, plan, plan_file)
        if query_runner is None and vector_metadata is None:
            runtime_block = {
                "status": "blocked",
                "reason_code": "p2_2_vector_manifest_not_provided",
                "cold": "not_run",
            }
        else:
            runtime_block = None
            if query_runner is None:
                assert repository is not None and vector_metadata is not None
                # _display() is intentionally used in reports; resolve it back
                # to the repository only for this local execution.
                manifest_path = _declared_path(vector_path.relative_to(_ROOT).as_posix()) if vector_path.is_relative_to(_ROOT) else vector_path
                candidate = EmbeddingCandidate.from_mapping(vector_metadata["manifest"]["candidate"])
                protocol = EmbeddingProtocol.from_mapping(vector_metadata["manifest"]["protocol"])
                adapter = SentenceTransformerEmbeddingAdapter(
                    candidate,
                    protocol,
                    model_cache_dir=Path(model_cache_dir).resolve() if model_cache_dir is not None else default_model_cache_dir(),
                    local_files_only=True,
                )
                vector = VectorRetriever.open(repository, manifest_path=str(manifest_path), adapter=adapter)
                try:
                    for config, descriptor in configs:
                        rows = _run_service(
                            records,
                            service=SearchService(
                                repository,
                                hybrid_engine=HybridEngine(config, enabled=True),
                                vector_retriever=vector,
                            ),
                        )
                        result = _evaluate_rows(records, rows, repository=repository, output_k=config.output_k)
                        runs.append({
                            "backend": _BACKEND,
                            "parameters": descriptor,
                            "metrics": result["metrics"],
                            "timing_ms": result["timing_ms"],
                            "per_query": result["per_query"],
                            "contracts": result["contracts"],
                            "vector_manifest": vector_metadata,
                            "signature": _rank_signature(rows, records),
                        })
                finally:
                    vector.store.close()  # type: ignore[union-attr]
            else:
                for config, descriptor in configs:
                    rows = _run_injected(records, query_runner=query_runner, config=config, backend=_BACKEND)
                    result = _evaluate_rows(records, rows, repository=None, output_k=config.output_k)
                    runs.append({
                        "backend": _BACKEND,
                        "parameters": descriptor,
                        "metrics": result["metrics"],
                        "timing_ms": result["timing_ms"],
                        "per_query": result["per_query"],
                        "contracts": result["contracts"],
                        "signature": _rank_signature(rows, records),
                    })
        sensitivity = _parameter_sensitivity(runs, registered_descriptors) if runs else {
            "signature": "ranked_entity_ids+ranked_scores+status",
            "registered_configurations": len(registered_descriptors),
            "retained_configurations": 0,
            "registered_values": {
                "rrf_k": sorted({descriptor["rrf_k"] for descriptor in registered_descriptors}),
                "fetch_k": sorted({descriptor["fetch_k"] for descriptor in registered_descriptors}),
            },
            "retained_dimensions": [],
            "removed_noop_dimensions": [],
            "equivalent_groups": [],
        }
        # Equivalent rank/status signatures are represented once.  Pick the
        # smallest registered parameters deterministically before eligibility.
        unique_runs: list[dict[str, Any]] = []
        for signature in sorted({str(run["signature"]) for run in runs}):
            choices = [run for run in runs if str(run["signature"]) == signature]
            unique_runs.append(min(choices, key=lambda run: (int(run["parameters"]["fetch_k"]), int(run["parameters"]["rrf_k"]))))
        for run in unique_runs:
            run_config = config_by_descriptor[_canonical(run["parameters"])]
            if query_runner is None:
                cold = _cold_processes(
                    run_config.path,
                    manifest_path,
                    Path(model_cache_dir).resolve()
                    if model_cache_dir is not None
                    else default_model_cache_dir(),
                    plan,
                )
            else:
                cold = _invoke_cold_probe(cold_probe, run_config, _BACKEND)
            run["performance"] = _normalise_performance(
                cold,
                warm=run["timing_ms"],
            )
            eligible, quality = _quality_eligibility(run, baseline, plan)
            run["dev_eligible"] = eligible
            run["quality_gain"] = quality
            run["binding"] = _candidate_binding(
                plan,
                plan_file,
                base_config,
                vector_manifest=vector_metadata,
            )
            run.pop("signature", None)
        eligible_runs = [run for run in unique_runs if run.get("dev_eligible")]
        selected = min(
            eligible_runs,
            key=lambda run: (
                float(run["performance"]["warm"].get("p95_ms") or float("inf")),
                -float(run["metrics"].get("mrr") or -1.0),
                -float(run["metrics"].get("recall_at_20") or -1.0),
                int(run["parameters"].get("fetch_k", 0)),
                int(run["parameters"].get("rrf_k", 0)),
            ),
        ) if len(eligible_runs) == 1 else None
        report = _base_report(plan, plan_file, split="dev", build=build, queries=len(records))
        report.update(
            {
                "config": _public_config_dict(base_config),
                "baseline_p1": {"metrics": baseline["metrics"], "timing_ms": baseline["timing_ms"], "per_query": baseline["per_query"]},
                "candidates": unique_runs,
                "parameter_sensitivity": sensitivity,
                "performance": {
                    "process_start_to_first_result_ms": selected["performance"]["process_start_to_first_result_ms"] if selected else None,
                    "startup_to_ready_ms": selected["performance"]["startup_to_ready_ms"] if selected else None,
                    "first_query_after_ready_ms": selected["performance"]["first_query_after_ready_ms"] if selected else None,
                    "stage_timings_ms": selected["performance"]["stage_timings_ms"] if selected else {},
                    "cold_samples": selected["performance"]["cold_samples"] if selected else [],
                    "peak_rss_bytes": selected["performance"]["peak_rss_bytes"] if selected else None,
                    "working_disk_bytes": selected["performance"]["working_disk_bytes"] if selected else None,
                    "warm": selected["performance"]["warm"] if selected else baseline["timing_ms"],
                    "status": "completed" if selected else (runtime_block or {}).get("status", "completed"),
                },
                "selection": {
                    "rule": "one eligible P2.2 candidate after quality, evidence, boundary, warm/cold and resource gates; equivalent signatures folded first",
                    "selected": (
                        {
                            "backend": selected["backend"],
                            "parameters": selected["parameters"],
                            "binding": selected["binding"],
                            "vector_manifest": selected.get("vector_manifest"),
                        }
                        if selected is not None else None
                    ),
                    "candidate_count": len(unique_runs),
                    "eligible_count": len(eligible_runs),
                    "unique_candidate_required": True,
                    "acceptance_used": False,
                },
                "completion": {
                    "p2_2_acceptance_used": False,
                    "formal_config_enabled": False,
                    "p1_fallback_verified": True,
                    "runtime_block": runtime_block,
                },
            }
        )
    finally:
        if repository is not None:
            repository.close()
    target = Path(report_path).resolve() if report_path is not None else output_root / _BUILD_ID / "reports" / "p2_2-dev.json"
    _write_json(target, report)
    report["report_path"] = _display(target)
    report["report_sha256"] = _sha256(target)
    return report


def _p22_paths(plan: Mapping[str, Any]) -> tuple[Path, Path, Path]:
    outputs = plan["outputs"]
    report = _declared_path(str(outputs["acceptance_report"]).replace("{build_id}", _BUILD_ID))
    receipt = _declared_path(str(outputs["receipt"]).replace("{build_id}", _BUILD_ID))
    decision = _declared_path(str(outputs["decision_report"]).replace("{build_id}", _BUILD_ID))
    return report, receipt, decision


def _reserve_p22_acceptance(
    report_path: Path,
    receipt_path: Path,
    metadata: Mapping[str, Any],
    *,
    decision_path: Path | None = None,
) -> Path:
    if report_path.exists():
        raise P22BenchmarkError(f"P2.2 acceptance report already exists; rerun is forbidden: {report_path}")
    if receipt_path.exists():
        raise P22BenchmarkError(f"P2.2 acceptance receipt already exists; rerun is forbidden: {receipt_path}")
    if decision_path is not None and decision_path.exists():
        raise P22BenchmarkError(f"P2.2 acceptance decision already exists; rerun is forbidden: {decision_path}")
    _write_json(receipt_path, metadata, exclusive=True)
    return receipt_path


# Kept as a small protocol-level alias for tests and orchestration code that
# use the same reservation vocabulary as the previous gate.
_reserve_acceptance = _reserve_p22_acceptance


def _load_selection_report(path: Path, plan: Mapping[str, Any], plan_path: Path, base_config: HybridConfig) -> tuple[dict[str, Any], dict[str, Any], HybridConfig]:
    report = _load_json(path)
    if report.get("task") != "P2.2-T3" or report.get("status") != "completed" or report.get("split") != "dev":
        raise P22BenchmarkError("P2.2 acceptance requires a completed dev selection report")
    plan_info = report.get("plan") or {}
    if plan_info.get("plan_id") != plan["plan_id"] or plan_info.get("sha256") != _sha256(plan_path):
        raise P22BenchmarkError("P2.2 dev selection report is not bound to the current plan")
    if (report.get("evaluation") or {}).get("acceptance_used") is not False or (report.get("selection") or {}).get("acceptance_used") is not False:
        raise P22BenchmarkError("P2.2 dev selection report claims acceptance usage")
    selected = (report.get("selection") or {}).get("selected")
    if not isinstance(selected, Mapping) or int((report.get("selection") or {}).get("eligible_count", 0)) != 1:
        raise P22BenchmarkError("P2.2 dev report does not lock exactly one eligible candidate")
    config_info = report.get("config") or {}
    if config_info.get("sha256") != base_config.sha256:
        raise P22BenchmarkError("P2.2 Hybrid config changed after dev selection")
    parameters = selected.get("parameters")
    if not isinstance(parameters, Mapping) or selected.get("backend") != _BACKEND:
        raise P22BenchmarkError("P2.2 selection does not lock the formal backend and parameters")
    config = replace(
        base_config,
        enabled=True,
        backend=_BACKEND,
        mode=str(parameters.get("mode", "rrf")),  # type: ignore[arg-type]
        admission_mode="hard_anchor_competitive",
        rrf_k=int(parameters["rrf_k"]),
        fetch_k=int(parameters["fetch_k"]),
        vector_search_k=int(parameters.get("vector_search_k", base_config.vector_search_k)),
        output_k=int(parameters.get("output_k", base_config.output_k)),
        evidence_hydration=True,
    )
    descriptor = _descriptor(config)
    for key, value in descriptor.items():
        if key in parameters and parameters[key] != value:
            raise P22BenchmarkError("P2.2 selected parameters do not round-trip")
    binding = selected.get("binding")
    if not isinstance(binding, Mapping) or binding.get("config_sha256") != base_config.sha256 or binding.get("dev_sha256") != plan["datasets"]["dev"]["sha256"]:
        raise P22BenchmarkError("P2.2 selected candidate binding is incomplete")
    if binding.get("plan_sha256") != _sha256(plan_path):
        raise P22BenchmarkError("P2.2 selected candidate plan binding is stale")
    code_sha, _ = _code_digest()
    if binding.get("code_sha256") != code_sha:
        raise P22BenchmarkError("P2.2 selected candidate code binding is stale")
    vector_binding = binding.get("vector_manifest")
    if not isinstance(vector_binding, Mapping) or vector_binding.get("backend") != _BACKEND:
        raise P22BenchmarkError("P2.2 selected candidate vector binding is incomplete")
    return dict(report), dict(selected), config


def _read_external_acceptance_once(
    path: Path,
    *,
    plan: Mapping[str, Any],
    expected_sha256: str,
    expected_schema_sha256: str,
    expected_records: int,
) -> tuple[dict[str, Any], ...]:
    """Read, hash and validate the sealed suite once, without logging content."""

    if not path.is_absolute() or path.resolve().is_relative_to(_ROOT.resolve()):
        raise P22BenchmarkError("P2.2 acceptance path must be an explicit path outside the repository")
    try:
        payload = path.read_bytes()
    except OSError as exc:
        raise P22BenchmarkError("cannot open the external P2.2 acceptance input") from exc
    if _sha256_bytes(payload) != expected_sha256:
        raise P22BenchmarkError("external P2.2 acceptance hash does not match sealed metadata")
    schema_hash = _sha_field(plan["datasets"]["schema"]["sha256"], name="plan schema sha256")
    if expected_schema_sha256 != schema_hash:
        raise P22BenchmarkError("external P2.2 acceptance schema hash does not match the plan")
    try:
        lines = payload.decode("utf-8").splitlines()
    except UnicodeDecodeError as exc:
        raise P22BenchmarkError("external P2.2 acceptance is not UTF-8") from exc
    records: list[dict[str, Any]] = []
    for line in lines:
        if not line.strip():
            continue
        try:
            value = json.loads(line)
        except json.JSONDecodeError as exc:
            raise P22BenchmarkError("external P2.2 acceptance contains invalid JSON") from exc
        if not isinstance(value, dict):
            raise P22BenchmarkError("external P2.2 acceptance record is not an object")
        _validate_record_shape(value, split="acceptance", prefix="p2_2-acceptance-")
        records.append(value)
    if len(records) != expected_records or len({str(value["query_id"]) for value in records}) != expected_records:
        raise P22BenchmarkError("external P2.2 acceptance record count or IDs differ from sealed metadata")
    if len({str(value["equivalence_group"]) for value in records}) != expected_records:
        raise P22BenchmarkError("external P2.2 acceptance equivalence groups are not unique")
    _validate_schema_records(records, _declared_path(plan["datasets"]["schema"]["path"]))
    dev_records = load_p22_suite(
        _declared_path(plan["datasets"]["dev"]["path"]),
        split="dev",
        plan=plan,
    )
    dev_queries = {" ".join(str(value["query"]).casefold().split()) for value in dev_records}
    dev_groups = {str(value["equivalence_group"]) for value in dev_records}
    acceptance_queries = {" ".join(str(value["query"]).casefold().split()) for value in records}
    acceptance_groups = {str(value["equivalence_group"]) for value in records}
    if dev_queries & acceptance_queries or dev_groups & acceptance_groups:
        raise P22BenchmarkError("external P2.2 acceptance overlaps the public dev split")

    def counts(values: Sequence[Mapping[str, Any]], field: str) -> dict[str, int]:
        result: dict[str, int] = {}
        for value in values:
            key = str(value[field])
            result[key] = result.get(key, 0) + 1
        return result

    scope = plan["scope"]
    expected_strata = {
        name: int(total) - counts(dev_records, "primary_stratum").get(name, 0)
        for name, total in scope["stratum_distribution"].items()
    }
    expected_challenges = {
        name: int(total) - counts(dev_records, "challenge_type").get(name, 0)
        for name, total in scope["challenge_distribution"].items()
    }
    if counts(records, "primary_stratum") != expected_strata:
        raise P22BenchmarkError("external P2.2 acceptance stratum distribution differs from plan")
    if counts(records, "challenge_type") != expected_challenges:
        raise P22BenchmarkError("external P2.2 acceptance challenge distribution differs from plan")
    return tuple(records)


def _load_p1_acceptance_once() -> tuple[dict[str, Any], ...]:
    path = _P1_ACCEPTANCE
    try:
        manifest = _load_json(_ROOT / "evals" / "p1" / "manifest.json")
        declaration = manifest["files"]["acceptance"]
        if not declaration.get("frozen") or declaration.get("sha256") != _sha256(path):
            raise P22BenchmarkError("frozen P1 baseline acceptance hash is invalid")
        rows = tuple(json.loads(line) for line in path.read_text(encoding="utf-8").splitlines() if line.strip())
    except (KeyError, OSError, UnicodeError, json.JSONDecodeError) as exc:
        raise P22BenchmarkError("cannot load the frozen P1 non-regression baseline") from exc
    if len(rows) != int(declaration["records"]) or any(row.get("split") != "acceptance" for row in rows):
        raise P22BenchmarkError("frozen P1 baseline acceptance count or split is invalid")
    return rows


def _p1_gate_metrics(result: Mapping[str, Any]) -> dict[str, Any]:
    rows = result["per_query"]
    name_values = [
        float(item["metrics_at_5"]["recall_at_k"])
        for item in rows
        if item.get("primary_stratum") == "exact_name_alias"
        and item.get("metrics_at_5", {}).get("recall_at_k") is not None
    ]
    metrics = result["metrics"]
    return {
        "name_recall_at_5": statistics.fmean(name_values) if name_values else None,
        "overall_recall_at_20": metrics.get("recall_at_20"),
        "citation_coverage": metrics.get("citation_coverage"),
        "boundary_errors": metrics.get("boundary_errors", 0),
        "invalid_relationship_evidence": metrics.get("boundaries", {}).get("invalid_relationship_evidence", 0),
        "pvp_contamination": metrics.get("boundaries", {}).get("pvp_contamination", 0),
    }


def _activate_formal_profile() -> dict[str, Any]:
    """Atomically switch the optional formal file after a passing gate."""

    target = _ROOT / "config" / "rag" / "hybrid.toml"
    source = _DEFAULT_CONFIG
    old_hash = _sha256(target)
    raw = source.read_text(encoding="utf-8")
    if "enabled = true" not in raw:
        raw = raw.replace("enabled = false", "enabled = true", 1)
    temporary = target.with_name(f".{target.name}.p2_2.tmp")
    try:
        temporary.write_text(raw, encoding="utf-8", newline="\n")
        os.replace(temporary, target)
    except OSError as exc:
        try:
            temporary.unlink(missing_ok=True)
        except OSError:
            pass
        raise P22BenchmarkError("cannot atomically enable the P2.2 formal profile") from exc
    return {"path": _display(target), "before_sha256": old_hash, "after_sha256": _sha256(target)}


def run_p22_acceptance(
    *,
    output_root: Path | str = Path("artifacts/rag"),
    plan_path: Path | str = _DEFAULT_PLAN,
    config_path: Path | str = _DEFAULT_CONFIG,
    selection_report_path: Path | str,
    acceptance_path: Path | str,
    acceptance_sha256: str | None = None,
    acceptance_schema_sha256: str | None = None,
    acceptance_records: int | None = None,
    sealed_metadata: Mapping[str, Any] | None = None,
    vector_manifest_path: Path | str | None = None,
    query_runner: QueryRunner | Mapping[str, QueryRunner] | None = None,
    cold_probe: ColdProbe | Mapping[str, Mapping[str, Any]] | None = None,
    report_path: Path | str | None = None,
    receipt_path: Path | str | None = None,
    model_cache_dir: Path | str | None = None,
) -> dict[str, Any]:
    """Run the locked external P2.2 gate once, with an immutable receipt."""

    plan_file = Path(plan_path).resolve()
    plan = load_p22_plan(plan_file)
    output_root = Path(output_root).resolve()
    if output_root != _CANONICAL_OUTPUT_ROOT:
        raise P22BenchmarkError(f"P2.2 acceptance output root is fixed: {_CANONICAL_OUTPUT_ROOT}")
    canonical_report, canonical_receipt, decision_path = _p22_paths(plan)
    if report_path is not None and Path(report_path).resolve() != canonical_report:
        raise P22BenchmarkError(f"P2.2 acceptance report path is fixed: {canonical_report}")
    if receipt_path is not None and Path(receipt_path).resolve() != canonical_receipt:
        raise P22BenchmarkError(f"P2.2 acceptance receipt path is fixed: {canonical_receipt}")
    if any(path.exists() for path in (canonical_report, canonical_receipt, decision_path)):
        raise P22BenchmarkError("P2.2 acceptance has already been reserved or written; rerun is forbidden")
    base_config = HybridConfig.from_toml(Path(config_path).resolve())
    selection_file = Path(selection_report_path).resolve()
    selection_report, selected, config = _load_selection_report(selection_file, plan, plan_file, base_config)
    vector_metadata: dict[str, Any] | None = None
    if query_runner is None:
        if vector_manifest_path is None:
            raise P22BenchmarkError("P2.2 acceptance requires the locked NumPy vector manifest")
        vector_manifest = Path(vector_manifest_path).resolve()
        vector_metadata = _validate_vector_manifest(vector_manifest, plan, plan_file)
        locked_vector = (selected.get("binding") or {}).get("vector_manifest")
        if not isinstance(locked_vector, Mapping) or locked_vector.get("sha256") != vector_metadata["sha256"]:
            raise P22BenchmarkError("P2.2 vector manifest differs from the locked dev candidate")
    metadata = dict(sealed_metadata or {})
    expected_sha = str(acceptance_sha256 or metadata.get("sha256") or "").lower()
    expected_schema_sha = str(acceptance_schema_sha256 or metadata.get("schema_sha256") or "").lower()
    expected_records = int(acceptance_records if acceptance_records is not None else metadata.get("records", 0))
    _sha_field(expected_sha, name="external acceptance sha256")
    _sha_field(expected_schema_sha, name="external acceptance schema_sha256")
    if expected_records != int(plan["datasets"]["acceptance"]["records"]):
        raise P22BenchmarkError("external acceptance record count differs from the frozen plan")
    supplied_external_path = Path(acceptance_path)
    if not supplied_external_path.is_absolute():
        raise P22BenchmarkError("P2.2 acceptance path must be explicitly absolute")
    external_path = supplied_external_path.resolve()
    if external_path.is_relative_to(_ROOT.resolve()):
        raise P22BenchmarkError("P2.2 acceptance path must stay outside the repository")
    receipt = _reserve_p22_acceptance(
        canonical_report,
        canonical_receipt,
        {
            "schema_version": 1,
            "task": "P2.2-T4-acceptance-attempt",
            "single_final_gate_run": True,
            "reserved_at_utc": time.strftime("%Y-%m-%dT%H:%M:%SZ", time.gmtime()),
            "plan_sha256": _sha256(plan_file),
            "acceptance_sha256": expected_sha,
            "acceptance_schema_sha256": expected_schema_sha,
            "acceptance_records": expected_records,
            "selection_report_sha256": _sha256(selection_file),
            "candidate_backend": selected["backend"],
            "candidate_parameters": selected["parameters"],
        },
        decision_path=decision_path,
    )
    # The immutable receipt is created before the only read of the external
    # suite.  A malformed or mismatched sealed input consumes the attempt.
    records = _read_external_acceptance_once(
        external_path,
        plan=plan,
        expected_sha256=expected_sha,
        expected_schema_sha256=expected_schema_sha,
        expected_records=expected_records,
    )
    repository: ReadOnlyRepository | None = None
    vector: VectorRetriever | None = None
    try:
        p1_records = _load_p1_acceptance_once()
        build_manifest = output_root / _BUILD_ID / "build-manifest.json"
        if query_runner is None:
            repository = ReadOnlyRepository.open_manifest(build_manifest)
            build = _build_metadata(repository, plan, plan_file)
            p2_baseline_rows = _run_service(records, service=SearchService(repository))
            p1_baseline_rows = _run_service(p1_records, service=SearchService(repository))
            assert vector_metadata is not None
            manifest_path = Path(vector_metadata["path"]).resolve()
            candidate = EmbeddingCandidate.from_mapping(vector_metadata["manifest"]["candidate"])
            protocol = EmbeddingProtocol.from_mapping(vector_metadata["manifest"]["protocol"])
            adapter = SentenceTransformerEmbeddingAdapter(
                candidate,
                protocol,
                model_cache_dir=Path(model_cache_dir).resolve() if model_cache_dir is not None else default_model_cache_dir(),
                local_files_only=True,
            )
            vector = VectorRetriever.open(repository, manifest_path=str(manifest_path), adapter=adapter)
            hybrid_service = SearchService(repository, hybrid_engine=HybridEngine(config, enabled=True), vector_retriever=vector)
            p2_hybrid_rows = _run_service(records, service=hybrid_service)
            p1_hybrid_rows = _run_service(p1_records, service=hybrid_service)
            runtime = {"vector_manifest": vector_metadata}
        else:
            build = {"build_id": _BUILD_ID, "plan_sha256": _sha256(plan_file), "injected_runner": True}
            p2_baseline_rows = _run_injected(records, query_runner=query_runner, config=replace(base_config, enabled=False), backend="p1")
            p1_baseline_rows = _run_injected(p1_records, query_runner=query_runner, config=replace(base_config, enabled=False), backend="p1")
            p2_hybrid_rows = _run_injected(records, query_runner=query_runner, config=config, backend=_BACKEND)
            p1_hybrid_rows = _run_injected(p1_records, query_runner=query_runner, config=config, backend=_BACKEND)
            runtime = {"injected": True}
        p2_baseline = _evaluate_rows(records, p2_baseline_rows, repository=repository, output_k=config.output_k)
        p2_result = _evaluate_rows(records, p2_hybrid_rows, repository=repository, output_k=config.output_k)
        p1_baseline = _evaluate_rows(p1_records, p1_baseline_rows, repository=repository, output_k=config.output_k)
        p1_result = _evaluate_rows(p1_records, p1_hybrid_rows, repository=repository, output_k=config.output_k)
        p1_gate = _p1_gate_metrics(p1_result)
        p1_baseline_gate = _p1_gate_metrics(p1_baseline)
        nonreg = plan["metrics"]["non_regression"]
        performance_source = (selection_report.get("candidates") or ())
        selected_candidate = next(
            (candidate for candidate in performance_source if candidate.get("parameters") == selected.get("parameters")),
            None,
        )
        performance = _normalise_performance(
            (selected_candidate or {}).get("performance") if isinstance(selected_candidate, Mapping) else None,
            warm=p2_result["timing_ms"],
        )
        cold_passed, cold_detail = _cold_gate(performance, plan)
        p2_metrics = p2_result["metrics"]
        baseline_metrics = p2_baseline["metrics"]
        quality = {
            "macro_mrr_gain": float(p2_metrics.get("mrr") or 0.0) - float(baseline_metrics.get("mrr") or 0.0),
            "recall_at_20_gain": float(p2_metrics.get("recall_at_20") or 0.0) - float(baseline_metrics.get("recall_at_20") or 0.0),
        }
        checks = {
            "quality_gain_path": quality["macro_mrr_gain"] >= 0.03 or quality["recall_at_20_gain"] >= 0.03,
            "p2_evidence_contracts": int(p2_metrics.get("evidence_contract_failures", 0)) == 0,
            "p2_status_accuracy": float(p2_metrics.get("status_accuracy") or 0.0) == 1.0,
            "p2_forbidden_hits": int(p2_metrics.get("forbidden_hits", 0)) == 0,
            "p2_boundary_errors": int(p2_metrics.get("boundary_errors", 0)) == 0,
            "p1_name_recall_at_5": p1_gate["name_recall_at_5"] is not None and float(p1_gate["name_recall_at_5"]) >= float(nonreg["p1_acceptance_name_recall_at_5_min"]),
            "p1_overall_recall_at_20": p1_gate["overall_recall_at_20"] is not None and float(p1_gate["overall_recall_at_20"]) >= float(nonreg["p1_acceptance_overall_recall_at_20_min"]),
            "p1_citation_coverage": p1_gate["citation_coverage"] is not None and float(p1_gate["citation_coverage"]) >= float(nonreg["citation_coverage_min"]),
            "p1_boundary_errors": int(p1_gate["boundary_errors"]) <= int(nonreg["boundary_errors_max"]),
            "p1_relationship_evidence": int(p1_gate["invalid_relationship_evidence"]) <= int(nonreg["invalid_or_missing_relationship_evidence_max"]),
            "p1_pvp_contamination": int(p1_gate["pvp_contamination"]) <= int(nonreg["pvp_contamination_max"]),
            "p1_name_recall_no_drop": p1_gate["name_recall_at_5"] is not None and p1_baseline_gate["name_recall_at_5"] is not None and float(p1_gate["name_recall_at_5"]) >= float(p1_baseline_gate["name_recall_at_5"]),
            "p1_overall_recall_no_drop": p1_gate["overall_recall_at_20"] is not None and p1_baseline_gate["overall_recall_at_20"] is not None and float(p1_gate["overall_recall_at_20"]) >= float(p1_baseline_gate["overall_recall_at_20"]),
            "p1_citation_no_drop": p1_gate["citation_coverage"] is not None and p1_baseline_gate["citation_coverage"] is not None and float(p1_gate["citation_coverage"]) >= float(p1_baseline_gate["citation_coverage"]),
            "warm_p95_ms": p2_result["timing_ms"].get("p95_ms") is not None and float(p2_result["timing_ms"]["p95_ms"]) <= float(nonreg["warm_p95_ms_max"]),
            "cold_and_resources": cold_passed,
        }
        gate_passed = all(checks.values())
        report = _base_report(plan, plan_file, split="acceptance", build=build, queries=len(records))
        report.update(
            {
                "evaluation": {
                    **report["evaluation"],
                    "sealed_metadata": {"sha256": expected_sha, "schema_sha256": expected_schema_sha, "records": expected_records},
                },
                "selection": {
                    **selected,
                    "dev_report_sha256": _sha256(selection_file),
                    "locked_before_acceptance": True,
                },
                "baseline_p1_on_p2_2_acceptance": {"metrics": p2_baseline["metrics"], "timing_ms": p2_baseline["timing_ms"], "per_query": p2_baseline["per_query"]},
                "hybrid_on_p2_2_acceptance": {"metrics": p2_result["metrics"], "timing_ms": p2_result["timing_ms"], "per_query": p2_result["per_query"]},
                "p1_acceptance_non_regression": {"metrics": p1_result["metrics"], "gate_metrics": p1_gate, "baseline_metrics": p1_baseline["metrics"], "timing_ms": p1_result["timing_ms"], "per_query": p1_result["per_query"]},
                "performance": {**performance, "warm": p2_result["timing_ms"], "cold_gate": cold_detail},
                "resources": {"peak_rss_bytes": performance.get("peak_rss_bytes"), "working_disk_bytes": performance.get("working_disk_bytes"), "runtime": runtime},
                "gate": {"passed": gate_passed, "checks": checks, "quality_gain": quality, "thresholds": {"macro_gain": 0.03, "warm_p95_ms": float(nonreg["warm_p95_ms_max"]), "cold_first_query_ms": float(nonreg["cold_first_query_ms_max"])}},
                "decision": {"adopt_hybrid": gate_passed, "formal_profile": "hybrid" if gate_passed else "p1", "reranker_allowed": False, "reason": "all P2.2 quality, evidence, boundary, P1 and performance checks passed" if gate_passed else "at least one P2.2 quality, evidence, boundary, P1 or performance check failed; retain P1"},
                "completion": {"p2_2_acceptance_used": True, "formal_config_enabled": False, "p1_fallback_verified": True, "parameters_changed_after_acceptance": False, "receipt_path": _display(receipt)},
            }
        )
        if gate_passed:
            profile_update = _activate_formal_profile()
            report["completion"]["formal_config_enabled"] = True
            report["completion"]["formal_config_update"] = profile_update
        _write_json(canonical_report, report, exclusive=True)
        decision = {
            "schema_version": 1,
            "report_version": "p2_2-decision-v1",
            "task": "P2.2-T4",
            "acceptance_report_sha256": _sha256(canonical_report),
            "gate_passed": gate_passed,
            "adopt_hybrid": gate_passed,
            "formal_profile": "hybrid" if gate_passed else "p1",
            "reranker": "off",
            "reason": report["decision"]["reason"],
        }
        _write_json(decision_path, decision, exclusive=True)
        return report
    finally:
        if vector is not None and getattr(vector, "store", None) is not None:
            vector.store.close()
        if repository is not None:
            repository.close()


__all__ = [
    "P22BenchmarkError",
    "load_p22_plan",
    "load_p22_manifest",
    "load_p22_suite",
    "run_p22_dev",
    "run_p22_acceptance",
    "_quality_eligibility",
    "_reserve_acceptance",
    "_reserve_p22_acceptance",
]
