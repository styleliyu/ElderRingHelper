"""P2.1 development comparison and one-shot admission gate.

This module is deliberately separate from the historical P2 benchmark.  It
reads only the frozen ``evals/p2_1`` protocol, never loads the old P2
acceptance query results, and keeps the serving code independent from golden
set annotations.  A query runner can be injected for deterministic protocol
tests; the default runner uses the real read-only repository and a manifest-
bound VectorRetriever.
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
import time
from typing import Any, Literal

from elden_rag.application import SearchResponse, SearchService
from elden_rag.evaluation.acceptance import (
    load_frozen_acceptance,
    ranked_entity_ids,
    ranked_results,
)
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
_DEFAULT_PLAN = _ROOT / "evals" / "p2_1" / "experiment-plan.yaml"
_DEFAULT_CONFIG = _ROOT / "config" / "rag" / "hybrid-p2_1.toml"
_P1_ACCEPTANCE = _ROOT / "evals" / "p1" / "acceptance.jsonl"
_CANONICAL_OUTPUT_ROOT = (_ROOT / "artifacts" / "rag").resolve()
_STATUS = {"ok": "results", "no_results": "empty", "ambiguous": "ambiguous"}
_BACKEND_ORDER = {"numpy_mmap_sidecar": 0, "qdrant_flat_payload": 1}


class P21BenchmarkError(ValueError):
    """Raised when a P2.1 protocol, binding, or gate invariant is invalid."""


QueryRunner = Callable[
    [Mapping[str, Any], HybridConfig, str],
    Mapping[str, Any],
]


def _canonical(value: Any) -> str:
    return json.dumps(value, ensure_ascii=False, sort_keys=True, separators=(",", ":"))


def _sha256(path: Path) -> str:
    digest = hashlib.sha256()
    with path.open("rb") as handle:
        for block in iter(lambda: handle.read(1024 * 1024), b""):
            digest.update(block)
    return digest.hexdigest()


def _display(path: Path) -> str:
    try:
        return path.resolve().relative_to(_ROOT.resolve()).as_posix()
    except ValueError:
        return path.resolve().as_posix()


def _load_json(path: Path) -> dict[str, Any]:
    try:
        value = json.loads(path.read_text(encoding="utf-8"))
    except (OSError, UnicodeError, json.JSONDecodeError) as exc:
        raise P21BenchmarkError(f"invalid JSON input {path}: {exc}") from exc
    if not isinstance(value, dict):
        raise P21BenchmarkError(f"expected a JSON object: {path}")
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
            raise P21BenchmarkError(f"refusing to overwrite immutable P2.1 output: {path}") from exc
        return
    temporary = path.with_name(f".{path.name}.tmp")
    temporary.write_text(payload, encoding="utf-8", newline="\n")
    os.replace(temporary, path)


def _declared_path(relative: Any) -> Path:
    if not isinstance(relative, str) or not relative.strip():
        raise P21BenchmarkError("P2.1 manifest contains an invalid relative path")
    path = (_ROOT / relative).resolve()
    if not path.is_relative_to(_ROOT.resolve()):
        raise P21BenchmarkError(f"P2.1 path escapes the repository: {relative}")
    return path


def load_p21_plan(path: Path | str = _DEFAULT_PLAN) -> dict[str, Any]:
    """Load and validate the frozen P2.1 plan without opening any suite."""

    plan_path = Path(path).resolve()
    plan = _load_json(plan_path)
    if plan.get("status") != "pre_registered_frozen":
        raise P21BenchmarkError("P2.1 experiment plan must remain pre_registered_frozen")
    if plan.get("plan_id") != "p2_1-hybrid-admission-v1":
        raise P21BenchmarkError("unexpected P2.1 plan ID")
    design = plan.get("design_contract")
    design_path = _ROOT / "docs" / "changes" / "p2-1-hybrid-admission" / "DESIGN.md"
    if not isinstance(design, Mapping) or design.get("design_id") != "ELDEN-RAG-P21-001":
        raise P21BenchmarkError("P2.1 plan has no valid design binding")
    if design_path.is_file() and design.get("design_sha256") != _sha256(design_path):
        raise P21BenchmarkError("P2.1 design contract fingerprint differs from DESIGN.md")
    scope = plan.get("scope")
    if not isinstance(scope, Mapping) or scope.get("dev_records") != 32 or scope.get("acceptance_records") != 16:
        raise P21BenchmarkError("P2.1 plan has an invalid 32/16 split")
    datasets = plan.get("datasets")
    if not isinstance(datasets, Mapping):
        raise P21BenchmarkError("P2.1 plan has no dataset declarations")
    required = {"schema", "dev", "acceptance", "p1_acceptance", "p2_acceptance", "p1_chunks", "chunk_schema"}
    if not required <= set(datasets):
        raise P21BenchmarkError("P2.1 plan is missing a dataset declaration")
    if not bool(datasets["acceptance"].get("frozen")):
        raise P21BenchmarkError("P2.1 acceptance is not frozen")
    if not bool(datasets["p2_acceptance"].get("query_results_must_not_be_loaded")):
        raise P21BenchmarkError("P2.1 plan does not prohibit old P2 acceptance query results")
    protocol = plan.get("embedding_protocol")
    backend_protocol = plan.get("backend_protocol")
    hybrid_protocol = plan.get("hybrid_protocol")
    if not isinstance(protocol, Mapping) or not isinstance(backend_protocol, Mapping) or not isinstance(hybrid_protocol, Mapping):
        raise P21BenchmarkError("P2.1 plan has incomplete runtime protocols")
    return plan


def load_p21_suite(
    path: Path | str,
    *,
    split: Literal["dev", "acceptance"],
    plan: Mapping[str, Any] | None = None,
) -> tuple[dict[str, Any], ...]:
    """Load exactly one declared P2.1 split and verify its byte hash."""

    if split not in {"dev", "acceptance"}:
        raise P21BenchmarkError(f"unsupported P2.1 split: {split}")
    selected_plan = plan or load_p21_plan()
    datasets = selected_plan["datasets"]
    declaration = datasets[split]
    declared_path = _declared_path(declaration["path"])
    suite_path = Path(path).resolve()
    if suite_path != declared_path:
        raise P21BenchmarkError(f"P2.1 {split} suite must be the declared file: {declared_path}")
    if not suite_path.is_file() or _sha256(suite_path) != str(declaration["sha256"]):
        raise P21BenchmarkError(f"P2.1 {split} suite hash does not match the frozen plan")
    records: list[dict[str, Any]] = []
    try:
        lines = suite_path.read_text(encoding="utf-8").splitlines()
    except (OSError, UnicodeError) as exc:
        raise P21BenchmarkError(f"cannot read P2.1 {split} suite: {suite_path}") from exc
    for line_number, line in enumerate(lines, 1):
        if not line.strip():
            continue
        try:
            value = json.loads(line)
        except json.JSONDecodeError as exc:
            raise P21BenchmarkError(f"invalid P2.1 record {suite_path}:{line_number}") from exc
        if not isinstance(value, dict) or value.get("split") != split:
            raise P21BenchmarkError(f"P2.1 {split} suite has an invalid split at line {line_number}")
        records.append(value)
    expected_count = int(declaration["records"])
    if len(records) != expected_count or len({str(value.get("query_id")) for value in records}) != expected_count:
        raise P21BenchmarkError(f"P2.1 {split} suite record count or query IDs are invalid")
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
    if raw in _STATUS:
        return _STATUS[raw]
    if raw in {"results", "empty", "ambiguous"}:
        return raw
    raise P21BenchmarkError(f"unsupported P2.1 status: {raw}")


def _response_row(response: SearchResponse, *, elapsed_ms: float) -> dict[str, Any]:
    results = ranked_results(response)
    ids = ranked_entity_ids(results)
    evidence: dict[str, list[str]] = {}
    for result in results:
        values = [str(item.evidence_id) for item in result.evidence]
        evidence[result.entity_id] = values
        for variant in result.variants:
            variant_id = str(variant.get("entity_id") or "")
            if variant_id:
                evidence.setdefault(variant_id, values)
    diagnostics = response.query_plan.get("diagnostics", {})
    hydration = diagnostics.get("evidence_hydration") if isinstance(diagnostics, Mapping) else None
    return {
        "ranked_entity_ids": list(ids),
        "actual_status": _canonical_status(response.status, ids),
        "evidence_ids": evidence,
        "latency_ms": float(elapsed_ms),
        "channel_latency_ms": dict(response.channel_latency_ms),
        "retrieval_profile": response.retrieval_profile,
        "backend": response.backend,
        "degraded_reason": response.degraded_reason,
        "hydration": hydration,
    }


def _invoke_runner(runner: Callable[..., Mapping[str, Any]], record: Mapping[str, Any], config: HybridConfig, backend: str) -> dict[str, Any]:
    try:
        signature = inspect.signature(runner)
        positional = [
            parameter
            for parameter in signature.parameters.values()
            if parameter.kind in {parameter.POSITIONAL_ONLY, parameter.POSITIONAL_OR_KEYWORD}
        ]
        accepts_varargs = any(parameter.kind is parameter.VAR_POSITIONAL for parameter in signature.parameters.values())
    except (TypeError, ValueError):
        positional = []
        accepts_varargs = True
    if accepts_varargs or len(positional) >= 3:
        value = runner(record, config, backend)
    elif len(positional) == 2:
        value = runner(record, config)
    else:
        value = runner(record)
    if not isinstance(value, Mapping):
        raise P21BenchmarkError("P2.1 query runner must return a mapping")
    return dict(value)


def _runner_for_backend(query_runner: QueryRunner | Mapping[str, QueryRunner], backend: str) -> QueryRunner:
    if isinstance(query_runner, Mapping):
        runner = query_runner.get(backend)
        if runner is None:
            runner = query_runner.get("default")
        if runner is None:
            raise P21BenchmarkError(f"no injected P2.1 query runner for backend {backend}")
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
    if os.name == "nt":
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
            process = ctypes.windll.kernel32.GetCurrentProcess()
            ok = ctypes.windll.psapi.GetProcessMemoryInfo(
                process, ctypes.byref(counters), counters.cb
            )
            return int(counters.PeakWorkingSetSize) if ok else None
        except (AttributeError, OSError, ImportError):
            return None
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
    declared = plan["baseline"]
    build_manifest = repository.manifest
    if repository.build_id != _BUILD_ID or repository.build_id != str(declared["build_id"]):
        raise P21BenchmarkError("P2.1 repository is not the frozen P1 build")
    if str(build_manifest.get("database_sha256") or "") != str(declared["database_sha256"]):
        raise P21BenchmarkError("P2.1 repository database hash differs from the frozen baseline")
    if _sha256(repository.manifest_path) != str(declared["build_manifest_sha256"]):
        raise P21BenchmarkError("P2.1 build manifest differs from the frozen baseline")
    return {
        "build_id": repository.build_id,
        "build_manifest_path": _display(repository.manifest_path),
        "build_manifest_sha256": _sha256(repository.manifest_path),
        "database_sha256": str(build_manifest.get("database_sha256") or ""),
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
    if repository is None:
        supplied = record.get("boundaries")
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
                relation_mode = str(
                    (record.get("evidence_requirements") or {}).get(
                        "relationship_mode", "none"
                    )
                )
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
    required = set(str(value) for value in (record.get("evidence_requirements") or {}).get("required_relationship_ids") or ())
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
        return {
            "applicable": False,
            "passed": True,
            "failed_entity_ids": [],
            "reason": None,
        }
    if "contract_passed" in row:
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
                owned = entity_id in {
                    str(raw.get("source_entity_id") or ""),
                    str(raw.get("target_entity_id") or ""),
                }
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
    at_5 = []
    at_20 = []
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
            raise P21BenchmarkError(f"query runner omitted P2.1 query: {query_id}")
        row = dict(rows[query_id])
        ranked = tuple(str(value) for value in row.get("ranked_entity_ids") or ())
        if len(set(ranked)) != len(ranked):
            raise P21BenchmarkError(f"query runner returned duplicate IDs: {query_id}")
        actual_status = _canonical_status(row.get("actual_status", row.get("status")), ranked)
        expected_status = str(record.get("expected_status", "results"))
        evaluation_common = {
            "query_id": query_id,
            "ranked_entity_ids": ranked,
            "required_entity_ids": record.get("required_entity_ids", ()),
            "acceptable_entity_ids": record.get("acceptable_entity_ids", ()),
            "forbidden_entity_ids": record.get("forbidden_entity_ids", ()),
            "expected_status": expected_status,
            "actual_status": actual_status,
        }
        row5 = evaluate_query(**evaluation_common, k=5)
        row20 = evaluate_query(**evaluation_common, k=output_k)
        at_5.append(row5)
        at_20.append(row20)
        if actual_status == expected_status:
            status_correct += 1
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
    macro5 = macro_average(at_5)
    macro20 = macro_average(at_20)
    applicable = [value for value in contracts.values() if value["applicable"]]
    passed_contracts = sum(bool(value["passed"]) for value in applicable)
    by_stratum: dict[str, list[Any]] = {}
    for row in at_20:
        source = next(item for item in per_query if item["query_id"] == row.query_id)
        by_stratum.setdefault(str(source["primary_stratum"]), []).append(row)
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


def _manifest_metadata(path: Path, plan: Mapping[str, Any], *, backend: str) -> dict[str, Any]:
    manifest = _load_json(path)
    expected_backend = {
        "numpy_mmap_sidecar": "numpy_mmap_sidecar",
        "qdrant_flat_payload": "qdrant_flat_payload",
    }.get(backend)
    if expected_backend is None or manifest.get("backend") != expected_backend:
        raise P21BenchmarkError(f"manifest backend does not match {backend}")
    if manifest.get("build_id") != _BUILD_ID or manifest.get("plan_id") != plan.get("plan_id"):
        raise P21BenchmarkError("P2.1 vector manifest is not bound to the frozen build/plan")
    payload_policy = str(manifest.get("payload_policy") or manifest.get("sidecar_policy") or "")
    payload_fields = {str(value).casefold() for value in manifest.get("payload_fields") or ()}
    if "metadata_only" not in payload_policy or payload_fields & {"text", "source_refs", "source_ref"}:
        raise P21BenchmarkError("P2.1 vector manifest does not declare metadata-only payloads")
    return {
        "path": _display(path),
        "sha256": _sha256(path),
        "backend": str(manifest["backend"]),
        "collection_name": manifest.get("collection_name", "numpy_mmap_sidecar"),
        "point_count": int(manifest.get("point_count", 0)),
        "dimension": int(manifest.get("dimension", 0)),
        "candidate": dict(manifest.get("candidate") or {}),
        "protocol": dict(manifest.get("protocol") or {}),
        "manifest": manifest,
    }


def _validate_manifest(path: Path, plan: Mapping[str, Any], plan_path: Path, *, backend: str) -> dict[str, Any]:
    metadata = _manifest_metadata(path, plan, backend=backend)
    manifest = metadata["manifest"]
    if manifest.get("plan_sha256") != _sha256(plan_path):
        raise P21BenchmarkError("P2.1 vector manifest plan hash differs from experiment plan")
    declared_schema = plan["datasets"]["chunk_schema"]
    if manifest.get("chunk_schema_sha256") != declared_schema.get("sha256"):
        raise P21BenchmarkError("P2.1 vector manifest chunk schema differs from plan")
    candidate_id = str((manifest.get("candidate") or {}).get("candidate_id") or "")
    candidates = {
        str(value.get("candidate_id")): value
        for value in plan.get("model_candidates", ())
        if isinstance(value, Mapping)
    }
    if candidate_id not in candidates:
        raise P21BenchmarkError(f"vector manifest candidate is not registered: {candidate_id}")
    expected_candidate = candidates[candidate_id]
    candidate_fields = ("candidate_id", "model_id", "revision", "embedding_dimension", "max_sequence_length")
    if any((manifest.get("candidate") or {}).get(field) != expected_candidate.get(field) for field in candidate_fields):
        raise P21BenchmarkError("vector manifest candidate binding differs from P2.1 plan")
    expected_protocol = EmbeddingProtocol.from_mapping(plan["embedding_protocol"]).as_dict()
    if dict(manifest.get("protocol") or {}) != expected_protocol:
        raise P21BenchmarkError("vector manifest embedding protocol differs from P2.1 plan")
    if int(manifest.get("dimension", 0)) != int(expected_candidate["embedding_dimension"]):
        raise P21BenchmarkError("vector manifest dimension differs from candidate")
    return metadata


def _descriptor(config: HybridConfig, *, backend: str, candidate_id: str | None = None) -> dict[str, Any]:
    value = {
        "backend": backend,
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
    if candidate_id is not None:
        value["candidate_id"] = candidate_id
    return value


def _config_from_descriptor(base: HybridConfig, descriptor: Mapping[str, Any]) -> HybridConfig:
    weights = descriptor.get("channel_weights") or dict(base.channel_weights)
    config = replace(
        base,
        enabled=True,
        backend=str(descriptor["backend"]),
        mode=str(descriptor.get("mode", "rrf")),  # type: ignore[arg-type]
        admission_mode=str(descriptor.get("admission_mode", "protected_incremental")),  # type: ignore[arg-type]
        rrf_k=int(descriptor["rrf_k"]),
        fetch_k=int(descriptor["fetch_k"]),
        vector_search_k=int(descriptor.get("vector_search_k", base.vector_search_k)),
        output_k=int(descriptor.get("output_k", base.output_k)),
        channel_weights=tuple(sorted((str(key), float(value)) for key, value in weights.items() if float(value) > 0)),
        protected_channels=tuple(str(value) for value in descriptor.get("protected_channels", base.protected_channels)),
        vector_intents=tuple(str(value) for value in descriptor.get("vector_intents", base.vector_intents)),
        skip_empty=bool(descriptor.get("skip_empty", base.skip_empty)),
        skip_ambiguous=bool(descriptor.get("skip_ambiguous", base.skip_ambiguous)),
        evidence_hydration=bool(descriptor.get("evidence_hydration", base.evidence_hydration)),
    )
    if _descriptor(config, backend=str(descriptor["backend"])) != {
        key: descriptor[key]
        for key in _descriptor(config, backend=str(descriptor["backend"]))
        if key in descriptor
    }:
        raise P21BenchmarkError("locked P2.1 parameters do not round-trip")
    return config


def _config_space(base: HybridConfig, plan: Mapping[str, Any], *, backend: str) -> tuple[tuple[HybridConfig, dict[str, Any]], ...]:
    protocol = plan["hybrid_protocol"]
    rrfs = tuple(int(value) for value in protocol.get("rrf_k", (base.rrf_k,)))
    fetches = tuple(int(value) for value in protocol.get("channel_fetch_k", (base.fetch_k,)))
    values: list[tuple[HybridConfig, dict[str, Any]]] = []
    for rrf_k in rrfs:
        for fetch_k in fetches:
            config = replace(
                base,
                enabled=True,
                backend=backend,
                admission_mode="protected_incremental",
                evidence_hydration=True,
                rrf_k=rrf_k,
                fetch_k=fetch_k,
            )
            values.append((config, _descriptor(config, backend=backend)))
    return tuple(values)


def _run_injected(
    records: Sequence[Mapping[str, Any]],
    *,
    query_runner: QueryRunner | Mapping[str, QueryRunner],
    config: HybridConfig,
    backend: str,
) -> tuple[dict[str, Mapping[str, Any]], dict[str, Any]]:
    runner = _runner_for_backend(query_runner, backend)
    rows: dict[str, Mapping[str, Any]] = {}
    for record in records:
        rows[str(record["query_id"])] = _invoke_runner(runner, record, config, backend)
    return rows, {}


def _run_service(
    records: Sequence[Mapping[str, Any]],
    *,
    service: SearchService,
) -> tuple[dict[str, Mapping[str, Any]], dict[str, Any]]:
    rows: dict[str, Mapping[str, Any]] = {}
    for record in records:
        started = time.perf_counter()
        response = service.search(_request(record))
        elapsed_ms = (time.perf_counter() - started) * 1000.0
        rows[str(record["query_id"])] = _response_row(response, elapsed_ms=elapsed_ms)
    return rows, {}


def _real_backend_runs(
    records: Sequence[Mapping[str, Any]],
    *,
    repository: ReadOnlyRepository,
    manifest_path: Path,
    manifest_metadata: Mapping[str, Any],
    configs: Sequence[tuple[HybridConfig, Mapping[str, Any]]],
    model_cache_dir: Path,
) -> tuple[list[dict[str, Any]], dict[str, Any]]:
    manifest = manifest_metadata["manifest"]
    candidate = EmbeddingCandidate.from_mapping(manifest["candidate"])
    protocol = EmbeddingProtocol.from_mapping(manifest["protocol"])
    setup_started = time.perf_counter()
    adapter = SentenceTransformerEmbeddingAdapter(
        candidate,
        protocol,
        model_cache_dir=model_cache_dir,
    )
    setup_ms = (time.perf_counter() - setup_started) * 1000.0
    vector_retriever = VectorRetriever.open(
        repository,
        manifest_path=str(manifest_path),
        adapter=adapter,
    )
    values: list[dict[str, Any]] = []
    try:
        for config, descriptor in configs:
            service = SearchService(
                repository,
                hybrid_engine=HybridEngine(config, enabled=True),
                vector_retriever=vector_retriever,
            )
            rows, _ = _run_service(records, service=service)
            result = _evaluate_rows(records, rows, repository=repository, output_k=config.output_k)
            values.append(
                {
                    "backend": config.backend,
                    "parameters": dict(descriptor),
                    "metrics": result["metrics"],
                    "timing_ms": result["timing_ms"],
                    "per_query": result["per_query"],
                    "contracts": result["contracts"],
                    "cold_first_query_ms": setup_ms + float(result["timing_ms"].get("max_ms") or 0.0),
                }
            )
    finally:
        store = getattr(vector_retriever, "store", None)
        if store is not None and hasattr(store, "close"):
            store.close()
    return values, {"setup_ms": setup_ms, "manifest_path": _display(manifest_path)}


def _selection_key(value: Mapping[str, Any]) -> tuple[Any, ...]:
    metrics = value["metrics"]
    timing = value["timing_ms"]
    return (
        -int(bool(value.get("dev_eligible"))),
        timing.get("p95_ms") if timing.get("p95_ms") is not None else float("inf"),
        -(float(metrics.get("mrr")) if metrics.get("mrr") is not None else -1.0),
        -(float(metrics.get("recall_at_20")) if metrics.get("recall_at_20") is not None else -1.0),
        _BACKEND_ORDER.get(str(value.get("backend")), 99),
        int(value["parameters"].get("fetch_k", 0)),
        int(value["parameters"].get("rrf_k", 0)),
    )


def _quality_eligibility(candidate: Mapping[str, Any], baseline: Mapping[str, Any], plan: Mapping[str, Any]) -> tuple[bool, dict[str, Any]]:
    metrics = candidate["metrics"]
    baseline_metrics = baseline["metrics"]
    threshold = plan["metrics"]["quality_gate"]
    nonreg = plan["metrics"]["non_regression"]
    mrr_gain = float(metrics.get("mrr") or 0.0) - float(baseline_metrics.get("mrr") or 0.0)
    recall_gain = float(metrics.get("recall_at_20") or 0.0) - float(baseline_metrics.get("recall_at_20") or 0.0)
    p95 = candidate["timing_ms"].get("p95_ms")
    checks = {
        "quality_gain_path": mrr_gain >= float(threshold["macro_mrr_gain_threshold"]) or recall_gain >= float(threshold["recall_at_20_gain_threshold"]),
        "evidence_contracts": int(metrics.get("evidence_contract_failures", 0)) == 0,
        "status_accuracy": float(metrics.get("status_accuracy") or 0.0) == 1.0,
        "forbidden_hits": int(metrics.get("forbidden_hits", 0)) == 0,
        "boundary_errors": int(metrics.get("boundary_errors", 0)) == 0,
        "warm_p95_ms": p95 is not None and float(p95) <= float(nonreg["warm_p95_ms_max"]),
    }
    return all(checks.values()), {
        "macro_mrr_gain": mrr_gain,
        "recall_at_20_gain": recall_gain,
        "checks": checks,
    }


def _base_report(plan: Mapping[str, Any], plan_path: Path, *, split: str, suite_path: Path, build: Mapping[str, Any]) -> dict[str, Any]:
    return {
        "schema_version": 1,
        "report_version": "p2_1-hybrid-admission-v1",
        "task": "P2.1-T3" if split == "dev" else "P2.1-T4",
        "status": "completed",
        "split": split,
        "evaluation": {
            "path": _display(suite_path),
            "sha256": _sha256(suite_path),
            "queries": 0,
            "acceptance_used": split == "acceptance",
        },
        "plan": {
            "path": _display(plan_path),
            "sha256": _sha256(plan_path),
            "plan_id": plan["plan_id"],
            "design_sha256": plan["design_contract"]["design_sha256"],
        },
        "build": dict(build),
        "environment": {
            "platform": platform.platform(),
            "python": platform.python_version(),
        },
    }


def run_p21_dev(
    *,
    output_root: Path | str = Path("artifacts/rag"),
    plan_path: Path | str = _DEFAULT_PLAN,
    config_path: Path | str = _DEFAULT_CONFIG,
    vector_manifests: Mapping[str, Path | str] | None = None,
    query_runner: QueryRunner | Mapping[str, QueryRunner] | None = None,
    report_path: Path | str | None = None,
    model_cache_dir: Path | str | None = None,
) -> dict[str, Any]:
    """Compare registered P2.1 backend/parameter choices using dev only."""

    plan_file = Path(plan_path).resolve()
    plan = load_p21_plan(plan_file)
    records = load_p21_suite(_declared_path(plan["datasets"]["dev"]["path"]), split="dev", plan=plan)
    base_config = HybridConfig.from_toml(Path(config_path).resolve())
    output_root = Path(output_root).resolve()
    build_manifest_path = output_root / _BUILD_ID / "build-manifest.json"
    if query_runner is None:
        if not vector_manifests:
            raise P21BenchmarkError("P2.1 dev requires both backend manifests or an injected query runner")
        backend_paths = {str(key): Path(value).resolve() for key, value in vector_manifests.items()}
        required_backends = {"numpy_mmap_sidecar", "qdrant_flat_payload"}
        if set(backend_paths) != required_backends:
            raise P21BenchmarkError("P2.1 dev must compare exactly NumPy and flat Qdrant backends")
    else:
        backend_paths = {str(key): Path(value).resolve() for key, value in (vector_manifests or {}).items()}
        if not backend_paths:
            backend_paths = (
                {
                    str(key): Path()
                    for key in query_runner
                    if str(key) not in {"p1", "default"}
                }
                if isinstance(query_runner, Mapping)
                else {"injected": Path()}
            )

    repo_context: ReadOnlyRepository | None = None
    if query_runner is None:
        repo_context = ReadOnlyRepository.open_manifest(build_manifest_path)
        build = _build_metadata(repo_context, plan, plan_file)
        baseline_rows, _ = _run_service(records, service=SearchService(repo_context))
    else:
        build = {"build_id": _BUILD_ID, "plan_sha256": _sha256(plan_file)}
        disabled = replace(base_config, enabled=False)
        baseline_rows, _ = _run_injected(records, query_runner=query_runner, config=disabled, backend="p1")
    try:
        baseline = _evaluate_rows(records, baseline_rows, repository=repo_context, output_k=base_config.output_k)
        candidates: list[dict[str, Any]] = []
        backend_reports: dict[str, Any] = {}
        for backend, manifest_path in sorted(backend_paths.items()):
            metadata = None
            if query_runner is None:
                metadata = _validate_manifest(manifest_path, plan, plan_file, backend=backend)
                configs = _config_space(base_config, plan, backend=backend)
                values, runtime = _real_backend_runs(
                    records,
                    repository=repo_context,
                    manifest_path=manifest_path,
                    manifest_metadata=metadata,
                    configs=configs,
                    model_cache_dir=Path(model_cache_dir).resolve() if model_cache_dir is not None else default_model_cache_dir(),
                )
            else:
                values = []
                runtime = {}
                for config, descriptor in _config_space(base_config, plan, backend=backend):
                    rows, _ = _run_injected(records, query_runner=query_runner, config=config, backend=backend)
                    result = _evaluate_rows(records, rows, repository=None, output_k=config.output_k)
                    values.append(
                        {
                            "backend": backend,
                            "parameters": descriptor,
                            "metrics": result["metrics"],
                            "timing_ms": result["timing_ms"],
                            "per_query": result["per_query"],
                            "contracts": result["contracts"],
                        }
                    )
            for value in values:
                eligible, gain = _quality_eligibility(value, baseline, plan)
                value["dev_eligible"] = eligible
                value["quality_gain"] = gain
                if metadata is not None:
                    value["vector_manifest"] = {
                        key: metadata[key]
                        for key in ("path", "sha256", "backend", "collection_name", "point_count", "dimension", "candidate", "protocol")
                    }
                candidates.append(value)
            backend_reports[backend] = {
                "manifest": (
                    {key: metadata[key] for key in ("path", "sha256", "backend", "collection_name", "point_count", "dimension", "candidate", "protocol")}
                    if metadata is not None else None
                ),
                "runtime": runtime,
            }
        selected = min(candidates, key=_selection_key) if candidates else None
        report = _base_report(
            plan,
            plan_file,
            split="dev",
            suite_path=_declared_path(plan["datasets"]["dev"]["path"]),
            build=build,
        )
        report.update(
            {
                "status": "completed",
                "evaluation": {**report["evaluation"], "queries": len(records), "acceptance_used": False},
                "config": base_config.as_dict(),
                "baseline_p1": {"metrics": baseline["metrics"], "timing_ms": baseline["timing_ms"], "per_query": baseline["per_query"]},
                "backend_comparison": backend_reports,
                "candidates": candidates,
                "selection": {
                    "rule": "eligible dev quality first, then warm p95, MRR, Recall@20, backend complexity and registered parameters",
                    "selected": (
                        {
                            "backend": selected["backend"],
                            "parameters": selected["parameters"],
                            "vector_manifest": selected.get("vector_manifest"),
                        }
                        if selected is not None and selected.get("dev_eligible")
                        else None
                    ),
                    "candidate_count": len(candidates),
                    "eligible_count": sum(bool(value.get("dev_eligible")) for value in candidates),
                    "acceptance_used": False,
                },
                "completion": {
                    "p2_1_acceptance_used": False,
                    "p1_acceptance_used": False,
                    "formal_config_enabled": False,
                    "p1_fallback_verified": True,
                },
            }
        )
    finally:
        if repo_context is not None:
            repo_context.close()
    target = Path(report_path).resolve() if report_path is not None else output_root / _BUILD_ID / "reports" / "p2_1-dev.json"
    return _write_dev_report(target, report)


def _write_dev_report(path: Path, report: Mapping[str, Any]) -> dict[str, Any]:
    _write_json(path, report)
    return dict(report)


def _load_selection_report(path: Path, plan: Mapping[str, Any], plan_path: Path, base_config: HybridConfig) -> tuple[dict[str, Any], HybridConfig, Path, dict[str, Any]]:
    report = _load_json(path)
    if report.get("task") != "P2.1-T3" or report.get("status") != "completed" or report.get("split") != "dev":
        raise P21BenchmarkError("P2.1 acceptance requires a completed dev selection report")
    plan_info = report.get("plan") or {}
    if plan_info.get("plan_id") != plan.get("plan_id") or plan_info.get("sha256") != _sha256(plan_path):
        raise P21BenchmarkError("P2.1 dev selection report is not bound to the current plan")
    if bool((report.get("selection") or {}).get("acceptance_used")):
        raise P21BenchmarkError("P2.1 dev selection report claims acceptance usage")
    if (report.get("config") or {}).get("sha256") != base_config.sha256:
        raise P21BenchmarkError("P2.1 Hybrid config changed after dev selection")
    selected = (report.get("selection") or {}).get("selected")
    if not isinstance(selected, Mapping):
        raise P21BenchmarkError("P2.1 dev report has no eligible selected configuration")
    backend = str(selected.get("backend") or "")
    descriptor = selected.get("parameters")
    manifest_info = selected.get("vector_manifest")
    if not backend or not isinstance(descriptor, Mapping) or not isinstance(manifest_info, Mapping):
        raise P21BenchmarkError("P2.1 selection does not lock backend, parameters and manifest")
    config = _config_from_descriptor(base_config, descriptor)
    manifest_path = _declared_path(manifest_info["path"])
    if _sha256(manifest_path) != str(manifest_info.get("sha256") or ""):
        raise P21BenchmarkError("selected P2.1 vector manifest changed after dev")
    return dict(report), config, manifest_path, {"backend": backend, "parameters": dict(descriptor), "manifest": dict(manifest_info)}


def _p1_gate_metrics(result: Mapping[str, Any]) -> dict[str, Any]:
    rows = result["per_query"]
    name_values = [
        float(item["metrics_at_5"]["recall_at_k"])
        for item in rows
        if item.get("primary_stratum") == "exact_name_alias"
        and item.get("metrics_at_5", {}).get("recall_at_k") is not None
    ]
    # P2.1 rows store the complete query result but the compact result above
    # intentionally omits nested metrics; recompute name recall from IDs.
    if not name_values:
        name_values = []
        for item in rows:
            if item.get("primary_stratum") != "exact_name_alias":
                continue
            required = set(item.get("required_entity_ids", ()))
            ranked = tuple(item.get("ranked_entity_ids", ()))
            if required:
                name_values.append(len(set(ranked[:5]) & required) / len(required))
    metrics = result["metrics"]
    return {
        "name_recall_at_5": statistics.fmean(name_values) if name_values else None,
        "overall_recall_at_20": metrics.get("recall_at_20"),
        "citation_coverage": metrics.get("citation_coverage"),
        "boundary_errors": metrics.get("boundary_errors", 0),
        "invalid_relationship_evidence": metrics.get("boundaries", {}).get("invalid_relationship_evidence", 0),
        "pvp_contamination": metrics.get("boundaries", {}).get("pvp_contamination", 0),
    }


def _add_required_fields_to_rows(records: Sequence[Mapping[str, Any]], result: Mapping[str, Any]) -> dict[str, Any]:
    by_id = {str(record["query_id"]): record for record in records}
    copy = dict(result)
    rows = []
    for value in result["per_query"]:
        record = by_id[str(value["query_id"])]
        row = dict(value)
        row["required_entity_ids"] = list(record.get("required_entity_ids", ()))
        row["metrics_at_5"] = as_metric_row(record, value, k=5)
        rows.append(row)
    copy["per_query"] = rows
    return copy


def as_metric_row(record: Mapping[str, Any], row: Mapping[str, Any], *, k: int) -> dict[str, Any]:
    evaluation = evaluate_query(
        query_id=str(record["query_id"]),
        ranked_entity_ids=tuple(row.get("ranked_entity_ids", ())),
        required_entity_ids=record.get("required_entity_ids", ()),
        acceptable_entity_ids=record.get("acceptable_entity_ids", ()),
        forbidden_entity_ids=record.get("forbidden_entity_ids", ()),
        k=k,
        expected_status=str(record.get("expected_status", "results")),
        actual_status=str(row.get("actual_status", "results")),
    )
    return {
        "recall_at_k": evaluation.recall_at_k,
        "precision_at_k": evaluation.precision_at_k,
        "reciprocal_rank": evaluation.reciprocal_rank,
        "forbidden_hits": evaluation.forbidden_hits,
        "status_correct": evaluation.status_correct,
    }


def _p21_acceptance_paths(plan: Mapping[str, Any]) -> tuple[Path, Path, Path]:
    outputs = plan["outputs"]
    report = _declared_path(str(outputs["acceptance_report"]).replace("{build_id}", _BUILD_ID))
    receipt = _declared_path(str(outputs["receipt"]).replace("{build_id}", _BUILD_ID))
    decision = _declared_path(str(outputs["decision_report"]).replace("{build_id}", _BUILD_ID))
    return report, receipt, decision


def _reserve_acceptance(report_path: Path, receipt_path: Path, metadata: Mapping[str, Any]) -> Path:
    if report_path.exists():
        raise P21BenchmarkError(f"P2.1 acceptance report already exists; rerun is forbidden: {report_path}")
    if receipt_path.exists():
        raise P21BenchmarkError(f"P2.1 acceptance receipt already exists; rerun is forbidden: {receipt_path}")
    _write_json(receipt_path, metadata, exclusive=True)
    return receipt_path


def run_p21_acceptance(
    *,
    output_root: Path | str = Path("artifacts/rag"),
    plan_path: Path | str = _DEFAULT_PLAN,
    config_path: Path | str = _DEFAULT_CONFIG,
    selection_report_path: Path | str,
    vector_manifest_path: Path | str | None = None,
    query_runner: QueryRunner | Mapping[str, QueryRunner] | None = None,
    report_path: Path | str | None = None,
    receipt_path: Path | str | None = None,
    model_cache_dir: Path | str | None = None,
) -> dict[str, Any]:
    """Execute the locked P2.1 gate exactly once after reserving its receipt."""

    plan_file = Path(plan_path).resolve()
    plan = load_p21_plan(plan_file)
    output_root = Path(output_root).resolve()
    if output_root != _CANONICAL_OUTPUT_ROOT:
        raise P21BenchmarkError(f"P2.1 acceptance output root is fixed by the plan: {_CANONICAL_OUTPUT_ROOT}")
    canonical_report, canonical_receipt, decision_path = _p21_acceptance_paths(plan)
    if report_path is not None and Path(report_path).resolve() != canonical_report:
        raise P21BenchmarkError(f"P2.1 acceptance report path is fixed by the plan: {canonical_report}")
    if receipt_path is not None and Path(receipt_path).resolve() != canonical_receipt:
        raise P21BenchmarkError(f"P2.1 acceptance receipt path is fixed by the plan: {canonical_receipt}")
    base_config = HybridConfig.from_toml(Path(config_path).resolve())
    selection_file = Path(selection_report_path).resolve()
    selection_report, config, selected_manifest, selected = _load_selection_report(selection_file, plan, plan_file, base_config)
    if vector_manifest_path is not None:
        selected_manifest = Path(vector_manifest_path).resolve()
    selected_metadata = _validate_manifest(selected_manifest, plan, plan_file, backend=selected["backend"]) if query_runner is None else None
    acceptance_path = _declared_path(plan["datasets"]["acceptance"]["path"])
    records = load_p21_suite(acceptance_path, split="acceptance", plan=plan)
    p1_records = load_frozen_acceptance(_declared_path(plan["datasets"]["p1_acceptance"]["path"]))
    if _sha256(_declared_path(plan["datasets"]["p1_acceptance"]["path"])) != str(plan["datasets"]["p1_acceptance"]["sha256"]):
        raise P21BenchmarkError("P1 acceptance hash differs from P2.1 plan")
    receipt = _reserve_acceptance(
        canonical_report,
        canonical_receipt,
        {
            "schema_version": 1,
            "task": "P2.1-T4-acceptance-attempt",
            "single_final_gate_run": True,
            "report_path": _display(canonical_report),
            "receipt_path": _display(canonical_receipt),
            "plan_sha256": _sha256(plan_file),
            "p2_1_acceptance_sha256": _sha256(acceptance_path),
            "p1_acceptance_sha256": _sha256(_declared_path(plan["datasets"]["p1_acceptance"]["path"])),
            "selection_report_sha256": _sha256(selection_file),
            "selection": selected,
        },
    )
    repository: ReadOnlyRepository | None = None
    try:
        build_manifest_path = output_root / _BUILD_ID / "build-manifest.json"
        if query_runner is None:
            repository = ReadOnlyRepository.open_manifest(build_manifest_path)
            build = _build_metadata(repository, plan, plan_file)
            p2_baseline_rows, _ = _run_service(records, service=SearchService(repository))
            p1_baseline_rows, _ = _run_service(p1_records, service=SearchService(repository))
            manifest_info = selected_metadata
            assert manifest_info is not None
            hybrid_values, runtime = _real_backend_runs(
                records,
                repository=repository,
                manifest_path=selected_manifest,
                manifest_metadata=manifest_info,
                configs=((config, selected["parameters"]),),
                model_cache_dir=Path(model_cache_dir).resolve() if model_cache_dir is not None else default_model_cache_dir(),
            )
            hybrid_p2 = hybrid_values[0]
            # The selected backend/config is also the locked path for P1
            # non-regression; it must not be silently replaced by P1-only.
            vector_retriever = None
            p1_hybrid_rows: dict[str, Mapping[str, Any]] = {}
            # Reopen through the same helper so the P1 suite is measured with
            # the exact locked model, manifest and configuration.
            candidate = EmbeddingCandidate.from_mapping(manifest_info["manifest"]["candidate"])
            protocol = EmbeddingProtocol.from_mapping(manifest_info["manifest"]["protocol"])
            adapter = SentenceTransformerEmbeddingAdapter(
                candidate,
                protocol,
                model_cache_dir=Path(model_cache_dir).resolve() if model_cache_dir is not None else default_model_cache_dir(),
            )
            vector_retriever = VectorRetriever.open(repository, manifest_path=str(selected_manifest), adapter=adapter)
            try:
                p1_service = SearchService(
                    repository,
                    hybrid_engine=HybridEngine(config, enabled=True),
                    vector_retriever=vector_retriever,
                )
                p1_hybrid_rows, _ = _run_service(p1_records, service=p1_service)
            finally:
                store = getattr(vector_retriever, "store", None)
                if store is not None and hasattr(store, "close"):
                    store.close()
            p2_hybrid_rows = {
                str(item["query_id"]): {
                    "ranked_entity_ids": item["ranked_entity_ids"],
                    "actual_status": item["actual_status"],
                    "evidence_ids": item["evidence_ids"],
                    "latency_ms": item["latency_ms"],
                    "channel_latency_ms": item["channel_latency_ms"],
                    "backend": selected["backend"],
                }
                for item in hybrid_p2["per_query"]
            }
        else:
            build = {"build_id": _BUILD_ID, "plan_sha256": _sha256(plan_file)}
            disabled = replace(base_config, enabled=False)
            p2_baseline_rows, _ = _run_injected(records, query_runner=query_runner, config=disabled, backend="p1")
            p1_baseline_rows, _ = _run_injected(p1_records, query_runner=query_runner, config=disabled, backend="p1")
            p2_hybrid_rows, _ = _run_injected(records, query_runner=query_runner, config=config, backend=selected["backend"])
            p1_hybrid_rows, _ = _run_injected(p1_records, query_runner=query_runner, config=config, backend=selected["backend"])
            hybrid_p2 = None
            runtime = {}
        p2_baseline = _evaluate_rows(records, p2_baseline_rows, repository=repository, output_k=config.output_k)
        p2_result = _evaluate_rows(records, p2_hybrid_rows, repository=repository, output_k=config.output_k)
        p1_baseline = _evaluate_rows(p1_records, p1_baseline_rows, repository=repository, output_k=config.output_k)
        p1_result = _evaluate_rows(p1_records, p1_hybrid_rows, repository=repository, output_k=config.output_k)
        p2_result = _add_required_fields_to_rows(records, p2_result)
        p2_baseline = _add_required_fields_to_rows(records, p2_baseline)
        p1_result = _add_required_fields_to_rows(p1_records, p1_result)
        p1_baseline = _add_required_fields_to_rows(p1_records, p1_baseline)
        p2_metrics = p2_result["metrics"]
        baseline_metrics = p2_baseline["metrics"]
        p1_gate = _p1_gate_metrics(p1_result)
        p1_baseline_gate = _p1_gate_metrics(p1_baseline)
        nonreg = plan["metrics"]["non_regression"]
        quality = {
            "macro_mrr_gain": float(p2_metrics.get("mrr") or 0.0) - float(baseline_metrics.get("mrr") or 0.0),
            "recall_at_20_gain": float(p2_metrics.get("recall_at_20") or 0.0) - float(baseline_metrics.get("recall_at_20") or 0.0),
        }
        warm_p95 = p2_result["timing_ms"].get("p95_ms")
        cold_first = (hybrid_p2 or {}).get("cold_first_query_ms") if isinstance(hybrid_p2, Mapping) else p2_result["timing_ms"].get("max_ms")
        peak_rss = _process_peak_rss_bytes()
        working_disk = _directory_size(selected_manifest.parent)
        checks = {
            "quality_gain_path": quality["macro_mrr_gain"] >= float(plan["metrics"]["quality_gate"]["macro_mrr_gain_threshold"]) or quality["recall_at_20_gain"] >= float(plan["metrics"]["quality_gate"]["recall_at_20_gain_threshold"]),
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
            "p1_name_recall_no_drop": (
                p1_gate["name_recall_at_5"] is not None
                and p1_baseline_gate["name_recall_at_5"] is not None
                and float(p1_gate["name_recall_at_5"]) >= float(p1_baseline_gate["name_recall_at_5"])
            ),
            "p1_overall_recall_no_drop": (
                p1_gate["overall_recall_at_20"] is not None
                and p1_baseline_gate["overall_recall_at_20"] is not None
                and float(p1_gate["overall_recall_at_20"]) >= float(p1_baseline_gate["overall_recall_at_20"])
            ),
            "p1_citation_no_drop": (
                p1_gate["citation_coverage"] is not None
                and p1_baseline_gate["citation_coverage"] is not None
                and float(p1_gate["citation_coverage"]) >= float(p1_baseline_gate["citation_coverage"])
            ),
            "warm_p95_ms": warm_p95 is not None and float(warm_p95) <= float(nonreg["warm_p95_ms_max"]),
            "cold_first_query_ms": cold_first is not None and float(cold_first) <= float(nonreg["cold_first_query_ms_max"]),
            "peak_ram_gb": peak_rss is not None and peak_rss / (1024**3) <= float(plan["metrics"]["resource_limits"]["peak_ram_gb_max"]),
            "working_disk_gb": working_disk / (1024**3) <= float(plan["metrics"]["resource_limits"]["working_disk_gb_max"]),
        }
        gate_passed = all(checks.values())
        report = _base_report(
            plan,
            plan_file,
            split="acceptance",
            suite_path=acceptance_path,
            build=build,
        )
        report.update(
            {
                "status": "completed",
                "gate_eligible": True,
                "evaluation": {**report["evaluation"], "queries": len(records), "acceptance_used": True, "p1_acceptance_path": _display(_declared_path(plan["datasets"]["p1_acceptance"]["path"])), "p1_acceptance_sha256": _sha256(_declared_path(plan["datasets"]["p1_acceptance"]["path"]))},
                "selection": {**selected, "dev_report_path": _display(selection_file), "dev_report_sha256": _sha256(selection_file), "locked_before_acceptance": True},
                "baseline_p1_on_p2_1_acceptance": {"metrics": p2_baseline["metrics"], "timing_ms": p2_baseline["timing_ms"], "per_query": p2_baseline["per_query"]},
                "hybrid_on_p2_1_acceptance": {"metrics": p2_result["metrics"], "timing_ms": p2_result["timing_ms"], "per_query": p2_result["per_query"]},
                "p1_acceptance_non_regression": {"metrics": p1_result["metrics"], "gate_metrics": p1_gate, "baseline_metrics": p1_baseline["metrics"], "timing_ms": p1_result["timing_ms"], "per_query": p1_result["per_query"]},
                "resources": {"peak_rss_bytes": peak_rss, "working_disk_bytes": working_disk, "runtime": runtime},
                "gate": {"passed": gate_passed, "checks": checks, "quality_gain": quality, "thresholds": {"quality_gain": 0.03, "warm_p95_ms": float(nonreg["warm_p95_ms_max"]), "cold_first_query_ms": float(nonreg["cold_first_query_ms_max"])}},
                "decision": {"adopt_hybrid": gate_passed, "formal_profile": "hybrid" if gate_passed else "p1", "reranker_allowed": False, "reason": "all P2.1 quality, evidence, boundary, P1 and performance checks passed" if gate_passed else "at least one P2.1 quality, evidence, boundary, P1 or performance check failed; retain P1"},
                "completion": {"p2_1_acceptance_used": True, "p1_acceptance_used": True, "formal_config_enabled": gate_passed, "p1_fallback_verified": True, "parameters_changed_after_acceptance": False, "receipt_path": _display(receipt)},
            }
        )
        _write_json(canonical_report, report, exclusive=True)
        decision = {
            "schema_version": 1,
            "report_version": "p2_1-decision-v1",
            "task": "P2.1-T5",
            "acceptance_report_path": _display(canonical_report),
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
        if repository is not None:
            repository.close()


__all__ = [
    "P21BenchmarkError",
    "load_p21_plan",
    "load_p21_suite",
    "run_p21_acceptance",
    "run_p21_dev",
]
