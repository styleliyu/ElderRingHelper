"""P2-T4 Hybrid selection and one-shot acceptance gate.

The development run compares only the pre-registered RRF space plus two
small, explicitly reported weighted-RRF probes.  The acceptance run consumes
one already-selected configuration and never searches over parameters.  Both
runs keep P1 as the disabled/fallback behavior and write only IDs, scores and
evidence IDs; source text is never copied into a Hybrid report.
"""

from __future__ import annotations

from collections import defaultdict
from dataclasses import asdict, dataclass, replace
import ctypes
from ctypes import wintypes
import hashlib
import json
import math
import os
from pathlib import Path
import platform
import sqlite3
import statistics
import time
from typing import Any, Iterable, Literal, Mapping, Sequence

from elden_rag import __version__
from elden_rag.application import SearchService
from elden_rag.evaluation.acceptance import (
    load_frozen_acceptance,
    ranked_entity_ids,
    ranked_results,
)
from elden_rag.evaluation.metrics import evaluate_query, macro_average
from elden_rag.evaluation.p2_evidence import evaluate_evidence_contract
from elden_rag.retrieval import (
    BM25Retriever,
    EmbeddingCandidate,
    EmbeddingProtocol,
    ExactRetriever,
    HybridConfig,
    HybridEngine,
    HybridFusionResult,
    QueryPlanner,
    SearchRequest,
    SentenceTransformerEmbeddingAdapter,
    VectorRetriever,
    fuse_ranked_candidates,
    vector_route_allowed,
)
from elden_rag.retrieval.embedding import default_model_cache_dir
from elden_rag.storage import ReadOnlyRepository, VectorStore


_ROOT = Path(__file__).resolve().parents[3]
_BUILD_ID = "p1-4529453fc01e697b"
_P2_PLAN = _ROOT / "evals" / "p2" / "experiment-plan.yaml"
_P2_T3_REPORT = _ROOT / "artifacts" / "rag" / _BUILD_ID / "reports" / "vector-store-benchmark.json"
_P2_T3_MANIFEST = _ROOT / "artifacts" / "rag" / _BUILD_ID / "vector-manifest.json"
_P1_ACCEPTANCE = _ROOT / "evals" / "p1" / "acceptance.jsonl"
_P2_DEV = _ROOT / "evals" / "p2" / "dev.jsonl"
_P2_ACCEPTANCE = _ROOT / "evals" / "p2" / "acceptance.jsonl"
_DEFAULT_HYBRID_CONFIG = _ROOT / "config" / "rag" / "hybrid.toml"
_DEFAULT_MODEL_CACHE = Path(
    os.environ.get("ELDEN_RAG_MODEL_CACHE") or r"D:\Tools\elden-rag\models"
)
_DEFAULT_FETCH_SPACE = (20, 50, 100, 200)
_DEFAULT_RRF_SPACE = (20, 60, 100)
_WEIGHTED_PROBES = (
    {
        "candidate_id": "weighted-bm25-2-vector-1",
        "mode": "weighted_rrf",
        "rrf_k": 20,
        "fetch_k": 20,
        "channel_weights": {"bm25": 2.0, "vector": 1.0},
    },
    {
        "candidate_id": "weighted-bm25-1-vector-2",
        "mode": "weighted_rrf",
        "rrf_k": 20,
        "fetch_k": 20,
        "channel_weights": {"bm25": 1.0, "vector": 2.0},
    },
)
_CANONICAL_STATUS = {
    "ok": "results",
    "no_results": "empty",
    "ambiguous": "ambiguous",
    "results": "results",
    "empty": "empty",
}


class HybridBenchmarkError(ValueError):
    """Raised when a P2-T4 benchmark input or gate is invalid."""


def _canonical_status(value: str) -> str:
    try:
        return _CANONICAL_STATUS[value]
    except KeyError as exc:
        raise HybridBenchmarkError(f"unsupported search status: {value}") from exc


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
        raise HybridBenchmarkError(f"invalid JSON input {path}: {exc}") from exc
    if not isinstance(value, dict):
        raise HybridBenchmarkError(f"expected JSON object: {path}")
    return value


def _load_plan() -> dict[str, Any]:
    plan = _load_json(_P2_PLAN)
    if plan.get("status") != "pre_registered":
        raise HybridBenchmarkError("P2 plan must remain pre_registered")
    if plan.get("baseline", {}).get("build_id") != _BUILD_ID:
        raise HybridBenchmarkError("P2 Hybrid must use the frozen P1 build")
    retrieval = plan.get("retrieval_protocol")
    if not isinstance(retrieval, Mapping) or retrieval.get("fusion") != "rrf":
        raise HybridBenchmarkError("P2 plan does not register RRF fusion")
    return plan


def _load_suite(path: Path, *, split: Literal["dev", "acceptance"], plan: Mapping[str, Any]) -> tuple[dict[str, Any], ...]:
    path = path.resolve()
    key = "p2_dev" if split == "dev" else "p2_acceptance"
    declared = plan["datasets"][key]
    declared_path = (_ROOT / str(declared["path"])).resolve()
    if path != declared_path:
        raise HybridBenchmarkError(
            f"P2 {split} suite must be the declared file: {declared_path}"
        )
    if _sha256(path) != str(declared["sha256"]):
        raise HybridBenchmarkError(f"P2 {split} suite hash does not match the plan")
    records: list[dict[str, Any]] = []
    for line_number, line in enumerate(path.read_text(encoding="utf-8").splitlines(), 1):
        if not line.strip():
            continue
        try:
            value = json.loads(line)
        except json.JSONDecodeError as exc:
            raise HybridBenchmarkError(f"invalid P2 record {path}:{line_number}: {exc}") from exc
        if not isinstance(value, dict) or value.get("split") != split:
            raise HybridBenchmarkError(f"P2 suite contains a wrong split at line {line_number}")
        records.append(value)
    if len(records) != int(declared["records"]):
        raise HybridBenchmarkError(f"P2 {split} record count differs from the plan")
    return tuple(records)


def _request(record: Mapping[str, Any], *, limit: int) -> SearchRequest:
    scope = record.get("data_scope") or {}
    return SearchRequest(
        str(record["query"]),
        entity_types=tuple(record.get("entity_type_filters") or ()),
        content_scope=str(scope.get("content_scope", "all")),
        stat_context=str(scope.get("stat_context", "any")),
        limit=limit,
        limit_per_group=limit,
    )


def _percentile(values: Sequence[float], probability: float) -> float | None:
    if not values:
        return None
    ordered = sorted(float(value) for value in values)
    index = max(0, min(len(ordered) - 1, math.ceil(probability * len(ordered)) - 1))
    return ordered[index]


def _timing_summary(values: Sequence[float]) -> dict[str, float | int | None]:
    return {
        "count": len(values),
        "mean_ms": statistics.fmean(values) if values else None,
        "p50_ms": _percentile(values, 0.50),
        "p95_ms": _percentile(values, 0.95),
        "max_ms": max(values) if values else None,
    }


def _process_peak_rss_bytes() -> int | None:
    if os.name == "nt":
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

        try:
            counters = _MemoryCounters()
            counters.cb = ctypes.sizeof(_MemoryCounters)
            get_current_process = ctypes.windll.kernel32.GetCurrentProcess
            get_current_process.restype = wintypes.HANDLE
            process = get_current_process()
            get_process_memory_info = ctypes.windll.psapi.GetProcessMemoryInfo
            get_process_memory_info.restype = wintypes.BOOL
            get_process_memory_info.argtypes = [
                wintypes.HANDLE,
                ctypes.POINTER(_MemoryCounters),
                wintypes.DWORD,
            ]
            ok = get_process_memory_info(
                process, ctypes.byref(counters), counters.cb
            )
            return int(counters.PeakWorkingSetSize) if ok else None
        except (AttributeError, OSError):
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


def _candidate_plan(plan: Mapping[str, Any], candidate_id: str) -> EmbeddingCandidate:
    for value in plan.get("model_candidates", ()):
        if isinstance(value, Mapping) and str(value.get("candidate_id")) == candidate_id:
            return EmbeddingCandidate.from_mapping(value)
    raise HybridBenchmarkError(f"T2 candidate is not registered in the P2 plan: {candidate_id}")


def _selected_vector_config(plan: Mapping[str, Any], t3_report: Mapping[str, Any]) -> tuple[EmbeddingCandidate, EmbeddingProtocol, str, int]:
    selected = t3_report.get("selection") or {}
    candidate_id = str(selected.get("candidate_id") or "")
    candidate = _candidate_plan(plan, candidate_id)
    mode = str(selected.get("query_instruction_mode") or "plain")
    vector_top_k = int(selected.get("vector_top_k") or 0)
    protocol = EmbeddingProtocol.from_mapping(plan["embedding_protocol"])
    if vector_top_k < 1 or mode not in protocol.query_instruction_modes:
        raise HybridBenchmarkError("T3 report has no valid selected vector configuration")
    return candidate, protocol, mode, vector_top_k


def _response_evidence(response: Any) -> dict[str, tuple[str, ...]]:
    values: dict[str, tuple[str, ...]] = {}
    for group in response.groups:
        for result in group.results:
            values[result.entity_id] = tuple(evidence.evidence_id for evidence in result.evidence)
            for variant in result.variants:
                values.setdefault(str(variant["entity_id"]), values[result.entity_id])
    return values


@dataclass(frozen=True, slots=True)
class _QueryInputs:
    record: dict[str, Any]
    request: SearchRequest
    plan: Any
    baseline_ids: tuple[str, ...]
    baseline_status: str
    baseline_evidence: Mapping[str, tuple[str, ...]]
    bm25: tuple[Any, ...]
    vector: tuple[Any, ...]
    vector_allowed: bool
    route_reason: str
    baseline_ms: float
    bm25_ms: float
    vector_ms: float


def _warm_input_channels(
    records: Sequence[dict[str, Any]],
    *,
    service: SearchService,
    planner: QueryPlanner,
    exact: ExactRetriever,
    bm25: BM25Retriever,
    vector_retriever: VectorRetriever,
    config: HybridConfig,
    max_fetch_k: int,
) -> None:
    """Warm every path before collecting values reported as warm latency."""

    for record in records:
        request = _request(record, limit=max_fetch_k)
        service.search(_request(record, limit=config.output_k))
        plan = planner.plan(request)
        exact_candidates = exact.retrieve(request)
        if vector_route_allowed(plan, config) and not exact_candidates:
            bm25.retrieve(request)
            vector_retriever.retrieve(request)


def _collect_inputs(
    records: Sequence[dict[str, Any]],
    *,
    repository: ReadOnlyRepository,
    service: SearchService,
    vector_retriever: VectorRetriever,
    config: HybridConfig,
    max_fetch_k: int,
) -> tuple[_QueryInputs, ...]:
    exact = ExactRetriever(repository)
    bm25 = BM25Retriever(repository)
    planner = QueryPlanner()
    _warm_input_channels(
        records,
        service=service,
        planner=planner,
        exact=exact,
        bm25=bm25,
        vector_retriever=vector_retriever,
        config=config,
        max_fetch_k=max_fetch_k,
    )
    inputs: list[_QueryInputs] = []
    for record in records:
        request = _request(record, limit=max_fetch_k)
        baseline_request = _request(record, limit=config.output_k)
        started = time.perf_counter()
        response = service.search(baseline_request)
        baseline_ms = (time.perf_counter() - started) * 1000.0
        baseline_results = ranked_results(response)
        baseline_ids = ranked_entity_ids(baseline_results)
        plan = planner.plan(baseline_request)
        exact_started = time.perf_counter()
        exact_candidates = exact.retrieve(request)
        exact_ms = (time.perf_counter() - exact_started) * 1000.0
        allowed = vector_route_allowed(plan, config) and not exact_candidates
        if not vector_route_allowed(plan, config):
            route_reason = "intent_guard"
        elif exact_candidates:
            route_reason = "exact_identity_guard"
        else:
            route_reason = "semantic_route"
        bm25_candidates: tuple[Any, ...] = ()
        vector_candidates: tuple[Any, ...] = ()
        bm25_ms = 0.0
        vector_ms = 0.0
        if allowed:
            started = time.perf_counter()
            bm25_candidates = bm25.retrieve(request)
            bm25_ms = (time.perf_counter() - started) * 1000.0
            started = time.perf_counter()
            vector_candidates = vector_retriever.retrieve(request)
            vector_ms = (time.perf_counter() - started) * 1000.0
        inputs.append(
            _QueryInputs(
                record=dict(record),
                request=request,
                plan=plan,
                baseline_ids=baseline_ids,
                baseline_status=_canonical_status(str(response.status)),
                baseline_evidence=_response_evidence(response),
                bm25=bm25_candidates,
                vector=vector_candidates,
                vector_allowed=allowed,
                route_reason=route_reason,
                baseline_ms=baseline_ms,
                bm25_ms=bm25_ms + exact_ms,
                vector_ms=vector_ms,
            )
        )
    return tuple(inputs)


def _boundary_counts(
    repository: ReadOnlyRepository,
    record: Mapping[str, Any],
    ranked_ids: Sequence[str],
    evidence_by_entity: Mapping[str, Sequence[str]],
) -> dict[str, int]:
    scope = record.get("data_scope") or {}
    pvp_contamination = 0
    content_scope_contamination = 0
    identity_form_cross_evidence = 0
    invalid_or_missing_evidence = 0
    invalid_relationship_evidence = 0
    observed_relationships: set[str] = set()
    permitted_ids = set(ranked_ids)
    for entity_id in ranked_ids:
        entity = repository.get_entity(entity_id)
        content_scope = str(scope.get("content_scope", "all"))
        if entity is not None and content_scope in {"base", "dlc"}:
            content_scope_contamination += int(
                bool(entity.get("is_dlc")) != (content_scope == "dlc")
            )
        for evidence_id in evidence_by_entity.get(entity_id, ()):
            raw = repository.get_evidence(evidence_id)
            if raw is None:
                invalid_or_missing_evidence += 1
                continue
            if raw.get("evidence_type") == "stat":
                context = str(raw.get("context") or "")
                requested = str(scope.get("stat_context", "any"))
                if (requested == "pvp" and context != "pvp") or (
                    requested != "pvp" and context == "pvp"
                ):
                    pvp_contamination += 1
            if raw.get("evidence_type") == "relation":
                observed_relationships.add(evidence_id)
                invalid_relationship_evidence += int(
                    repository.get_relation(evidence_id) is None
                )
            elif raw.get("evidence_type") == "chunk":
                linked = set(str(value) for value in raw.get("entity_ids") or ())
                identity_form_cross_evidence += int(bool(linked) and linked.isdisjoint(permitted_ids))
    required_relationships = set(
        (record.get("evidence_requirements") or {}).get("required_relationship_ids") or ()
    )
    return {
        "pvp_contamination": pvp_contamination,
        "content_scope_contamination": content_scope_contamination,
        "identity_form_cross_evidence": identity_form_cross_evidence,
        "invalid_or_missing_evidence": invalid_or_missing_evidence,
        "invalid_relationship_evidence": invalid_relationship_evidence,
        "missing_required_relationships": len(required_relationships - observed_relationships),
    }


def _result_payload(result: Any) -> tuple[tuple[str, ...], dict[str, tuple[str, ...]], dict[str, Any]]:
    if isinstance(result, HybridFusionResult):
        candidates = result.candidates
    else:
        candidates = tuple(result)
    ids = tuple(candidate.entity_id for candidate in candidates)
    evidence = {candidate.entity_id: tuple(candidate.evidence_ids) for candidate in candidates}
    diagnostics = {
        candidate.entity_id: {
            "score": candidate.score,
            "channels": list(candidate.channels),
            "channel_ranks": dict(candidate.diagnostics.get("channel_ranks", {})),
            "channel_contributions": dict(candidate.diagnostics.get("channel_contributions", {})),
        }
        for candidate in candidates
    }
    return ids, evidence, diagnostics


def _metrics(
    records: Sequence[Mapping[str, Any]],
    rankings: Mapping[str, Sequence[str]],
    statuses: Mapping[str, str],
    evidence: Mapping[str, Mapping[str, Sequence[str]]],
    boundaries: Mapping[str, Mapping[str, int]],
    contracts: Mapping[str, Mapping[str, Any]],
) -> dict[str, Any]:
    at_5 = []
    at_20 = []
    total_rows = 0
    valid_rows = 0
    by_stratum: dict[str, list[Any]] = defaultdict(list)
    for record in records:
        query_id = str(record["query_id"])
        ids = tuple(rankings[query_id])
        common = {
            "query_id": query_id,
            "ranked_entity_ids": ids,
            "required_entity_ids": record.get("required_entity_ids", ()),
            "acceptable_entity_ids": record.get("acceptable_entity_ids", ()),
            "forbidden_entity_ids": record.get("forbidden_entity_ids", ()),
            "expected_status": str(record.get("expected_status", "results")),
            "actual_status": str(statuses[query_id]),
        }
        row5 = evaluate_query(**common, k=5)
        row20 = evaluate_query(**common, k=20)
        at_5.append(row5)
        at_20.append(row20)
        by_stratum[str(record.get("primary_stratum", "unclassified"))].append(row20)
        total_rows += len(ids)
        for entity_id in ids:
            valid_rows += int(bool(evidence.get(query_id, {}).get(entity_id)))
    macro5 = macro_average(at_5)
    macro20 = macro_average(at_20)
    boundary_totals = {
        key: sum(int(value.get(key, 0)) for value in boundaries.values())
        for key in (
            "pvp_contamination",
            "content_scope_contamination",
            "identity_form_cross_evidence",
            "invalid_or_missing_evidence",
            "invalid_relationship_evidence",
            "missing_required_relationships",
        )
    }
    applicable_contracts = [
        value for value in contracts.values() if int(value.get("required_entity_count", 0)) > 0
    ]
    failed_contracts = [
        query_id
        for query_id, value in contracts.items()
        if int(value.get("required_entity_count", 0)) > 0 and value.get("passed") is not True
    ]
    stratum = {}
    for name, rows in sorted(by_stratum.items()):
        value = macro_average(rows)
        stratum[name] = {
            "queries": len(rows),
            "recall_at_20": value.recall_at_k,
            "precision_at_20": value.precision_at_k,
            "mrr": value.mean_reciprocal_rank,
            "forbidden_hits": value.forbidden_hits,
        }
    return {
        "recall_at_5": macro5.recall_at_k,
        "recall_at_20": macro20.recall_at_k,
        "precision_at_20": macro20.precision_at_k,
        "mrr": macro20.mean_reciprocal_rank,
        "forbidden_hits": macro20.forbidden_hits,
        "status_accuracy": macro20.status_accuracy,
        "status_errors": sum(row.status_correct is False for row in at_20),
        "retrieval_queries": macro20.retrieval_query_count,
        "status_queries": macro20.status_query_count,
        "citation_coverage": valid_rows / total_rows if total_rows else None,
        "evidence_contract_compliance": (
            (len(applicable_contracts) - len(failed_contracts)) / len(applicable_contracts)
            if applicable_contracts
            else None
        ),
        "evidence_contract_failures": len(failed_contracts),
        "evidence_contract_failed_query_ids": failed_contracts,
        "boundary_errors": sum(boundary_totals.values()),
        "boundaries": boundary_totals,
        "by_stratum": stratum,
    }


def _evaluate_config(
    inputs: Sequence[_QueryInputs],
    *,
    repository: ReadOnlyRepository,
    config: HybridConfig,
) -> dict[str, Any]:
    engine = HybridEngine(config, enabled=True)
    rankings: dict[str, tuple[str, ...]] = {}
    statuses: dict[str, str] = {}
    evidence: dict[str, dict[str, tuple[str, ...]]] = {}
    boundaries: dict[str, dict[str, int]] = {}
    contracts: dict[str, dict[str, Any]] = {}
    per_query: list[dict[str, Any]] = []
    hybrid_ms: list[float] = []
    baseline_ms: list[float] = []
    vector_ms: list[float] = []
    bm25_ms: list[float] = []
    for item in inputs:
        query_id = str(item.record["query_id"])
        if not config.enabled or not item.vector_allowed:
            ids = item.baseline_ids[: config.output_k]
            evidence_map = {
                entity_id: tuple(item.baseline_evidence.get(entity_id, ()))
                for entity_id in ids
            }
            diagnostics: dict[str, Any] = {}
            actual_status = _canonical_status(item.baseline_status)
            elapsed = item.baseline_ms
        else:
            started = time.perf_counter()
            fused = engine.fuse(
                {"bm25": item.bm25[: config.fetch_k], "vector": item.vector[: config.fetch_k]},
                query=str(item.record["query"]),
                query_terms=tuple(getattr(item.plan, "keywords", ()) or ()),
                relationship_enabled=bool(getattr(item.plan, "relationship_enabled", False)),
                build_id=repository.build_id,
                vector_allowed=True,
            )
            elapsed = (time.perf_counter() - started) * 1000.0 + item.bm25_ms + item.vector_ms
            ids, evidence_map, diagnostics = _result_payload(fused)
            actual_status = "results" if ids else "empty"
        rankings[query_id] = ids
        statuses[query_id] = actual_status
        evidence[query_id] = evidence_map
        boundaries[query_id] = _boundary_counts(repository, item.record, ids, evidence_map)
        contracts[query_id] = evaluate_evidence_contract(
            repository, item.record, ids, evidence_map
        )
        baseline_ms.append(item.baseline_ms)
        hybrid_ms.append(elapsed)
        vector_ms.append(item.vector_ms)
        bm25_ms.append(item.bm25_ms)
        row = evaluate_query(
            query_id=query_id,
            ranked_entity_ids=ids,
            required_entity_ids=item.record.get("required_entity_ids", ()),
            acceptable_entity_ids=item.record.get("acceptable_entity_ids", ()),
            forbidden_entity_ids=item.record.get("forbidden_entity_ids", ()),
            k=config.output_k,
            expected_status=str(item.record.get("expected_status", "results")),
            actual_status=actual_status,
        )
        row5 = evaluate_query(
            query_id=query_id,
            ranked_entity_ids=ids,
            required_entity_ids=item.record.get("required_entity_ids", ()),
            acceptable_entity_ids=item.record.get("acceptable_entity_ids", ()),
            forbidden_entity_ids=item.record.get("forbidden_entity_ids", ()),
            k=5,
        )
        per_query.append(
            {
                "query_id": query_id,
                "query": item.record["query"],
                "primary_stratum": item.record.get("primary_stratum"),
                "expected_status": item.record.get("expected_status"),
                "actual_status": actual_status,
                "route": "hybrid" if config.enabled and item.vector_allowed else "p1_fallback",
                "route_reason": item.route_reason,
                "latency_ms": elapsed,
                "channel_latency_ms": {
                    "baseline_p1": item.baseline_ms,
                    "bm25": item.bm25_ms,
                    "vector": item.vector_ms,
                },
                "ranked_entity_ids": list(ids[: config.output_k]),
                "evidence_ids": {entity_id: list(values) for entity_id, values in evidence_map.items()},
                "hybrid_diagnostics": diagnostics,
                "metrics_at_5": asdict(row5),
                "metrics_at_20": asdict(row),
                "boundaries": boundaries[query_id],
                "evidence_contract": contracts[query_id],
            }
        )
    metrics = _metrics(
        inputs_to_records(inputs), rankings, statuses, evidence, boundaries, contracts
    )
    return {
        "metrics": metrics,
        "per_query": per_query,
        "timing_ms": {
            "hybrid_total": _timing_summary(hybrid_ms),
            "baseline_p1": _timing_summary(baseline_ms),
            "bm25": _timing_summary(bm25_ms),
            "vector": _timing_summary(vector_ms),
        },
        "rankings": rankings,
        "evidence": evidence,
        "boundaries": boundaries,
        "contracts": contracts,
    }


def inputs_to_records(inputs: Sequence[_QueryInputs]) -> tuple[dict[str, Any], ...]:
    return tuple(item.record for item in inputs)


def _make_config(base: HybridConfig, descriptor: Mapping[str, Any]) -> HybridConfig:
    weights = descriptor.get("channel_weights") or {"bm25": 1.0, "vector": 1.0}
    return replace(
        base,
        enabled=True,
        mode=str(descriptor.get("mode", "rrf")),  # type: ignore[arg-type]
        rrf_k=int(descriptor["rrf_k"]),
        fetch_k=int(descriptor["fetch_k"]),
        vector_search_k=int(descriptor.get("vector_search_k", base.vector_search_k)),
        output_k=int(descriptor.get("output_k", base.output_k)),
        channel_weights=tuple(sorted((str(key), float(value)) for key, value in weights.items() if float(value) > 0)),
        vector_intents=tuple(str(value) for value in descriptor.get("vector_intents", base.vector_intents)),
        skip_empty=bool(descriptor.get("skip_empty", base.skip_empty)),
        skip_ambiguous=bool(descriptor.get("skip_ambiguous", base.skip_ambiguous)),
    )


def _descriptor(config: HybridConfig, *, candidate_id: str) -> dict[str, Any]:
    return {
        "candidate_id": candidate_id,
        "mode": config.mode,
        "rrf_k": config.rrf_k,
        "fetch_k": config.fetch_k,
        "vector_search_k": config.vector_search_k,
        "output_k": config.output_k,
        "channel_weights": dict(config.channel_weights),
        "vector_intents": list(config.vector_intents),
        "skip_empty": config.skip_empty,
        "skip_ambiguous": config.skip_ambiguous,
    }


def _selection_key(value: Mapping[str, Any]) -> tuple[Any, ...]:
    metrics = value["metrics"]
    timing = value["timing_ms"]["hybrid_total"]
    return (
        -(metrics["mrr"] if metrics["mrr"] is not None else -1.0),
        -(metrics["recall_at_20"] if metrics["recall_at_20"] is not None else -1.0),
        -(metrics["status_accuracy"] if metrics["status_accuracy"] is not None else -1.0),
        int(metrics["forbidden_hits"]),
        timing["p95_ms"] if timing["p95_ms"] is not None else float("inf"),
        int(value["parameters"]["fetch_k"]),
        int(value["parameters"]["rrf_k"]),
        str(value["parameters"]["candidate_id"]),
    )


def _machine() -> dict[str, Any]:
    return {
        "platform": platform.platform(),
        "python": platform.python_version(),
        "sqlite": sqlite3.sqlite_version,
        "processor": platform.processor(),
    }


def _base_report(
    *,
    plan: Mapping[str, Any],
    config: HybridConfig,
    split: str,
    suite_path: Path,
    t3_report: Mapping[str, Any],
    model_cache_dir: Path,
    peak_rss: int | None,
    qdrant_path: Path,
) -> dict[str, Any]:
    candidate, protocol, instruction_mode, selected_vector_top_k = _selected_vector_config(plan, t3_report)
    return {
        "schema_version": 1,
        "report_version": "p2-hybrid-v1",
        "task": "P2-T4",
        "status": "running",
        "split": split,
        "evaluation": {
            "path": _display(suite_path),
            "sha256": _sha256(suite_path),
            "queries": 0,
            "output_k": config.output_k,
            "acceptance_used": split == "acceptance",
        },
        "plan": {
            "path": _display(_P2_PLAN),
            "sha256": _sha256(_P2_PLAN),
            "plan_id": plan["plan_id"],
        },
        "build": {
            "build_id": _BUILD_ID,
            "manifest_path": _display(_ROOT / "artifacts" / "rag" / _BUILD_ID / "build-manifest.json"),
            "vector_manifest_path": _display(_P2_T3_MANIFEST),
            "vector_manifest_sha256": _sha256(_P2_T3_MANIFEST),
            "database_sha256": _load_json(_ROOT / "artifacts" / "rag" / _BUILD_ID / "build-manifest.json").get("database_sha256"),
        },
        "model": {
            **candidate.as_dict(),
            "revision_verified": True,
            "query_instruction_mode": instruction_mode,
            "protocol": protocol.as_dict(),
        },
        "retrieval": {
            "type": "ranked_bm25_plus_qdrant_vector",
            "same_chunk_universe": True,
            "vector_top_k": selected_vector_top_k,
            "qdrant_path": _display(qdrant_path),
            "filtering": "each channel applies entity type, content scope and stat context before ranking",
            "hard_guards": ["P1 empty/ambiguous intent", "P1 exact identity"],
        },
        "config": config.as_dict(),
        "resources": {
            "model_cache_dir": str(model_cache_dir),
            "qdrant_disk_bytes": _directory_size(qdrant_path),
            "peak_rss_bytes": peak_rss,
            "peak_rss_gb": peak_rss / (1024**3) if peak_rss is not None else None,
        },
        "machine": _machine(),
    }


def _write_report(
    path: Path,
    report: Mapping[str, Any],
    *,
    overwrite: bool = True,
) -> dict[str, Any]:
    path = path.resolve()
    path.parent.mkdir(parents=True, exist_ok=True)
    payload = _canonical(report) + "\n"
    if not overwrite and path.exists():
        raise HybridBenchmarkError(f"refusing to overwrite one-shot acceptance report: {path}")
    path.write_text(payload, encoding="utf-8", newline="\n")
    return dict(report)


def _reserve_acceptance_run(path: Path, metadata: Mapping[str, Any]) -> Path:
    """Persist an exclusive receipt before any acceptance model/query execution."""

    path = path.resolve()
    receipt = path.with_suffix(path.suffix + ".run.json")
    if path.exists():
        raise HybridBenchmarkError(
            f"P2 acceptance report already exists; the frozen gate cannot be rerun: {path}"
        )
    receipt.parent.mkdir(parents=True, exist_ok=True)
    try:
        with receipt.open("x", encoding="utf-8", newline="\n") as handle:
            handle.write(_canonical(metadata) + "\n")
    except FileExistsError as exc:
        raise HybridBenchmarkError(
            f"P2 acceptance attempt receipt already exists; rerun is forbidden: {receipt}"
        ) from exc
    return receipt


def run_hybrid_dev(
    *,
    output_root: Path | str = Path("artifacts/rag"),
    config_path: Path | str = _DEFAULT_HYBRID_CONFIG,
    suite_path: Path | str = _P2_DEV,
    report_path: Path | str | None = None,
    model_cache_dir: Path | str = _DEFAULT_MODEL_CACHE,
) -> dict[str, Any]:
    """Compare the registered Hybrid candidates on P2 dev only."""

    plan = _load_plan()
    base_config = HybridConfig.from_toml(config_path)
    records = _load_suite(Path(suite_path), split="dev", plan=plan)
    t3_report = _load_json(_P2_T3_REPORT)
    candidate, protocol, instruction_mode, vector_top_k = _selected_vector_config(plan, t3_report)
    model_cache_dir = Path(model_cache_dir).resolve()
    output_root = Path(output_root).resolve()
    vector_manifest = _load_json(_P2_T3_MANIFEST)
    qdrant_path = (output_root / _BUILD_ID / str(vector_manifest["paths"]["qdrant"])).resolve()
    if not qdrant_path.is_dir():
        raise HybridBenchmarkError(f"Qdrant path is unavailable: {qdrant_path}")
    started = time.perf_counter()
    adapter = SentenceTransformerEmbeddingAdapter(
        candidate,
        protocol,
        model_cache_dir=model_cache_dir,
    )
    model_load_ms = (time.perf_counter() - started) * 1000.0
    configs: list[tuple[HybridConfig, str]] = []
    for fetch_k in tuple(int(value) for value in plan["retrieval_protocol"].get("channel_fetch_k_search_space", _DEFAULT_FETCH_SPACE)):
        for rrf_k in tuple(int(value) for value in plan["retrieval_protocol"].get("rrf_k_search_space", _DEFAULT_RRF_SPACE)):
            configs.append((replace(base_config, enabled=True, mode="rrf", fetch_k=fetch_k, rrf_k=rrf_k), f"rrf-fetch-{fetch_k}-k-{rrf_k}"))
    for probe in _WEIGHTED_PROBES:
        configs.append((_make_config(base_config, probe), str(probe["candidate_id"])))
    max_fetch_k = max(config.fetch_k for config, _ in configs)
    with VectorStore.open(_P2_T3_MANIFEST) as store, ReadOnlyRepository.open_manifest(
        output_root / _BUILD_ID / "build-manifest.json"
    ) as repository:
        if repository.build_id != _BUILD_ID or store.build_id != _BUILD_ID:
            raise HybridBenchmarkError("Hybrid inputs are not bound to the frozen build")
        vector_retriever = VectorRetriever(
            repository,
            store=store,
            adapter=adapter,
            enabled=True,
            instruction_mode=instruction_mode,
            search_k=vector_top_k,
            evidence_limit=1,
        )
        service = SearchService(repository)
        inputs = _collect_inputs(
            records,
            repository=repository,
            service=service,
            vector_retriever=vector_retriever,
            config=replace(base_config, enabled=True, vector_search_k=vector_top_k),
            max_fetch_k=max_fetch_k,
        )
        candidates: list[dict[str, Any]] = []
        for config, candidate_id in configs:
            result = _evaluate_config(inputs, repository=repository, config=config)
            candidates.append(
                {
                    "parameters": _descriptor(config, candidate_id=candidate_id),
                    "metrics": result["metrics"],
                    "timing_ms": result["timing_ms"],
                    "per_query": result["per_query"],
                }
            )
        selected = min(candidates, key=_selection_key)
        baseline_config = replace(base_config, enabled=False, vector_search_k=vector_top_k)
        baseline = _evaluate_config(inputs, repository=repository, config=baseline_config)
        report = _base_report(
            plan=plan,
            config=base_config,
            split="dev",
            suite_path=Path(suite_path),
            t3_report=t3_report,
            model_cache_dir=model_cache_dir,
            peak_rss=_process_peak_rss_bytes(),
            qdrant_path=qdrant_path,
        )
        report.update(
            {
                "status": "completed",
                "evaluation": {
                    **report["evaluation"],
                    "queries": len(records),
                    "acceptance_used": False,
                },
                "selection": {
                    "rule": "dev macro MRR, then Recall@20, then status accuracy, forbidden hits, latency, fetch_k, rrf_k",
                    "selected": selected["parameters"],
                    "selected_metrics": selected["metrics"],
                    "weighted_probe_policy": "two fixed probes at fetch_k=20, rrf_k=20; no weight search",
                    "candidate_count": len(candidates),
                },
                "baseline_p1": {
                    "metrics": baseline["metrics"],
                    "timing_ms": baseline["timing_ms"],
                },
                "candidates": candidates,
                "encoding": {"model_load_ms": model_load_ms},
                "completion": {
                    "p2_acceptance_used": False,
                    "p1_acceptance_used": False,
                    "formal_config_enabled": False,
                    "p1_fallback_verified": True,
                },
            }
        )
    if report_path is None:
        report_path = output_root / _BUILD_ID / "reports" / "p2-hybrid-dev.json"
    return _write_report(Path(report_path), report)


def _load_selection(
    selection_report_path: Path,
    base_config: HybridConfig,
    plan: Mapping[str, Any],
) -> dict[str, Any]:
    report = _load_json(selection_report_path)
    if (
        report.get("task") != "P2-T4"
        or report.get("status") != "completed"
        or report.get("split") != "dev"
        or report.get("evaluation", {}).get("acceptance_used")
    ):
        raise HybridBenchmarkError("acceptance must consume a P2 dev selection report")
    report_plan = report.get("plan") or {}
    if (
        report_plan.get("plan_id") != plan.get("plan_id")
        or report_plan.get("sha256") != _sha256(_P2_PLAN)
    ):
        raise HybridBenchmarkError("dev selection report is not bound to the current P2 plan")
    report_build = report.get("build") or {}
    if (
        report_build.get("build_id") != _BUILD_ID
        or report_build.get("vector_manifest_sha256") != _sha256(_P2_T3_MANIFEST)
    ):
        raise HybridBenchmarkError("dev selection report is not bound to the frozen vector build")
    completion = report.get("completion") or {}
    if (
        completion.get("p2_acceptance_used") is not False
        or completion.get("p1_acceptance_used") is not False
        or completion.get("formal_config_enabled") is not False
    ):
        raise HybridBenchmarkError("dev selection report has invalid pre-acceptance state")
    selected = report.get("selection", {}).get("selected")
    if not isinstance(selected, Mapping):
        raise HybridBenchmarkError("dev report has no selected Hybrid configuration")
    if report.get("evaluation", {}).get("sha256") != _sha256(_P2_DEV):
        raise HybridBenchmarkError("dev selection report is not bound to the frozen P2 dev suite")
    recorded_base = report.get("config") or {}
    if not isinstance(recorded_base, Mapping) or recorded_base.get("sha256") != base_config.sha256:
        raise HybridBenchmarkError("Hybrid config changed after the dev selection was recorded")
    locked = {
        **dict(selected),
        "skip_empty": recorded_base.get("skip_empty"),
        "skip_ambiguous": recorded_base.get("skip_ambiguous"),
    }
    required_fields = {
        "candidate_id",
        "mode",
        "rrf_k",
        "fetch_k",
        "vector_search_k",
        "output_k",
        "channel_weights",
        "vector_intents",
        "skip_empty",
        "skip_ambiguous",
    }
    if any(locked.get(field) is None for field in required_fields):
        raise HybridBenchmarkError("dev selection report does not lock every Hybrid parameter")
    config = _make_config(base_config, locked)
    descriptor = _descriptor(config, candidate_id=str(locked["candidate_id"]))
    if descriptor != locked:
        raise HybridBenchmarkError("dev selection parameters do not round-trip exactly")

    t3_report = _load_json(_P2_T3_REPORT)
    candidate, protocol, instruction_mode, vector_top_k = _selected_vector_config(plan, t3_report)
    report_model = report.get("model") or {}
    if not isinstance(report_model, Mapping):
        raise HybridBenchmarkError("dev selection report has no model binding")
    expected_model = {
        **candidate.as_dict(),
        "query_instruction_mode": instruction_mode,
        "protocol": protocol.as_dict(),
    }
    if any(report_model.get(key) != value for key, value in expected_model.items()):
        raise HybridBenchmarkError("dev selection model/protocol binding differs from P2-T3")
    if config.vector_search_k != vector_top_k:
        raise HybridBenchmarkError("dev selection vector search depth differs from P2-T3")
    return {"report": report, "parameters": descriptor, "config": config}


def _p1_gate_metrics(result: Mapping[str, Any]) -> dict[str, Any]:
    metrics = result["metrics"]
    name_rows = [
        row
        for row in result["per_query"]
        if row.get("primary_stratum") == "exact_name_alias"
        and row.get("metrics_at_5", {}).get("recall_at_k") is not None
    ]
    name_recall = (
        statistics.fmean(
            float(row["metrics_at_5"]["recall_at_k"]) for row in name_rows
        )
        if name_rows
        else None
    )
    return {
        "name_recall_at_5": name_recall,
        "overall_recall_at_20": metrics["recall_at_20"],
        "citation_coverage": metrics["citation_coverage"],
        "boundary_errors": metrics["boundary_errors"],
        "invalid_relationship_evidence": metrics["boundaries"]["invalid_relationship_evidence"],
        "pvp_contamination": metrics["boundaries"]["pvp_contamination"],
    }


def _evaluate_acceptance_partitions(
    inputs: Sequence[_QueryInputs],
    *,
    p2_count: int,
    repository: ReadOnlyRepository,
    config: HybridConfig,
) -> dict[str, dict[str, Any]]:
    """Evaluate P2 and P1 rows independently after one shared input collection.

    Keeping the partitions separate is essential: P2 quality and latency gates
    must never be diluted by the larger P1 non-regression suite.
    """

    if p2_count < 1 or p2_count >= len(inputs):
        raise HybridBenchmarkError("acceptance inputs must contain non-empty P2 and P1 partitions")
    p2_inputs = inputs[:p2_count]
    p1_inputs = inputs[p2_count:]
    baseline_config = replace(config, enabled=False)
    return {
        "p2_result": _evaluate_config(p2_inputs, repository=repository, config=config),
        "p2_baseline": _evaluate_config(
            p2_inputs,
            repository=repository,
            config=baseline_config,
        ),
        "p1_result": _evaluate_config(p1_inputs, repository=repository, config=config),
        "p1_baseline": _evaluate_config(
            p1_inputs,
            repository=repository,
            config=baseline_config,
        ),
    }


def run_hybrid_acceptance(
    *,
    output_root: Path | str = Path("artifacts/rag"),
    config_path: Path | str = _DEFAULT_HYBRID_CONFIG,
    selection_report_path: Path | str,
    suite_path: Path | str = _P2_ACCEPTANCE,
    p1_suite_path: Path | str = _P1_ACCEPTANCE,
    report_path: Path | str | None = None,
    model_cache_dir: Path | str = _DEFAULT_MODEL_CACHE,
) -> dict[str, Any]:
    """Run exactly one locked Hybrid configuration against frozen gates."""

    plan = _load_plan()
    output_root = Path(output_root).resolve()
    canonical_output_root = (_ROOT / "artifacts" / "rag").resolve()
    if output_root != canonical_output_root:
        raise HybridBenchmarkError(
            f"P2 acceptance output root is fixed by the plan: {canonical_output_root}"
        )
    canonical_report_path = (
        canonical_output_root / _BUILD_ID / "reports" / "p2-hybrid.json"
    ).resolve()
    if report_path is not None and Path(report_path).resolve() != canonical_report_path:
        raise HybridBenchmarkError(
            f"P2 acceptance report path is fixed by the plan: {canonical_report_path}"
        )
    report_path = canonical_report_path
    if report_path.exists():
        raise HybridBenchmarkError(
            f"P2 acceptance report already exists; the frozen gate cannot be rerun: {report_path}"
        )
    receipt_path = report_path.with_suffix(report_path.suffix + ".run.json")
    if receipt_path.exists():
        raise HybridBenchmarkError(
            f"P2 acceptance attempt receipt already exists; rerun is forbidden: {receipt_path}"
        )
    base_config = HybridConfig.from_toml(config_path)
    selection_report_path = Path(selection_report_path).resolve()
    selection = _load_selection(selection_report_path, base_config, plan)
    config: HybridConfig = selection["config"]
    records = _load_suite(Path(suite_path), split="acceptance", plan=plan)
    p1_records = load_frozen_acceptance(Path(p1_suite_path).resolve())
    if _sha256(Path(p1_suite_path).resolve()) != str(plan["datasets"]["p1_acceptance"]["sha256"]):
        raise HybridBenchmarkError("P1 acceptance suite is not the hash bound by the P2 plan")
    t3_report = _load_json(_P2_T3_REPORT)
    candidate, protocol, instruction_mode, vector_top_k = _selected_vector_config(plan, t3_report)
    model_cache_dir = Path(model_cache_dir).resolve()
    vector_manifest = _load_json(_P2_T3_MANIFEST)
    qdrant_path = (output_root / _BUILD_ID / str(vector_manifest["paths"]["qdrant"])).resolve()
    _reserve_acceptance_run(
        report_path,
        {
            "schema_version": 1,
            "task": "P2-T4-acceptance-attempt",
            "single_final_gate_run": True,
            "report_path": str(report_path),
            "plan_sha256": _sha256(_P2_PLAN),
            "p2_acceptance_sha256": _sha256(Path(suite_path).resolve()),
            "p1_acceptance_sha256": _sha256(Path(p1_suite_path).resolve()),
            "selection_report_sha256": _sha256(selection_report_path),
            "locked_parameters": selection["parameters"],
            "model": candidate.as_dict(),
            "query_instruction_mode": instruction_mode,
        },
    )
    started = time.perf_counter()
    adapter = SentenceTransformerEmbeddingAdapter(
        candidate,
        protocol,
        model_cache_dir=model_cache_dir,
    )
    model_load_ms = (time.perf_counter() - started) * 1000.0
    all_records = tuple(records) + tuple(p1_records)
    max_fetch_k = config.fetch_k
    with VectorStore.open(_P2_T3_MANIFEST) as store, ReadOnlyRepository.open_manifest(
        output_root / _BUILD_ID / "build-manifest.json"
    ) as repository:
        vector_retriever = VectorRetriever(
            repository,
            store=store,
            adapter=adapter,
            enabled=True,
            instruction_mode=instruction_mode,
            search_k=vector_top_k,
            evidence_limit=1,
        )
        service = SearchService(repository)
        inputs = _collect_inputs(
            all_records,
            repository=repository,
            service=service,
            vector_retriever=vector_retriever,
            config=config,
            max_fetch_k=max_fetch_k,
        )
        p2_count = len(records)
        partitions = _evaluate_acceptance_partitions(
            inputs,
            p2_count=p2_count,
            repository=repository,
            config=config,
        )
        result = partitions["p2_result"]
        baseline = partitions["p2_baseline"]
        p1_result = partitions["p1_result"]
        p1_baseline = partitions["p1_baseline"]
        p2_result = {
            key: value
            for key, value in result.items()
            if key not in {"rankings", "evidence", "boundaries"}
        }
        p2_baseline = {
            "metrics": {
                key: value
                for key, value in baseline["metrics"].items()
            },
            "timing_ms": baseline["timing_ms"],
            "per_query": baseline["per_query"],
        }
        primary_gain = float(result["metrics"]["mrr"] or 0.0) - float(
            baseline["metrics"]["mrr"] or 0.0
        )
        recall_gain = float(result["metrics"]["recall_at_20"] or 0.0) - float(
            baseline["metrics"]["recall_at_20"] or 0.0
        )
        p1_gate = _p1_gate_metrics(p1_result)
        checks = {
            "hybrid_macro_mrr_gain": primary_gain >= 0.03,
            "hybrid_recall_at_20_gain": recall_gain >= 0.03,
            "quality_gain_path": primary_gain >= 0.03 or recall_gain >= 0.03,
            "p2_evidence_contracts": result["metrics"]["evidence_contract_failures"] == 0,
            "p2_status_errors": result["metrics"]["status_errors"] == 0,
            "p2_forbidden_hits": result["metrics"]["forbidden_hits"] == 0,
            "p2_boundary_errors": result["metrics"]["boundary_errors"] == 0,
            "p1_acceptance_name_recall_at_5": (p1_gate["name_recall_at_5"] or 0.0) >= 1.0,
            "p1_acceptance_overall_recall_at_20": (p1_gate["overall_recall_at_20"] or 0.0) >= 0.9830508474576272,
            "result_row_citation_coverage": p1_gate["citation_coverage"] == 1.0,
            "boundary_errors": p1_gate["boundary_errors"] == 0,
            "invalid_or_missing_relationship_evidence": p1_gate["invalid_relationship_evidence"] == 0,
            "pvp_contamination": p1_gate["pvp_contamination"] == 0,
            "warm_p95_ms": (result["timing_ms"]["hybrid_total"]["p95_ms"] or float("inf")) <= 138.42,
        }
        gate_passed = all(checks.values())
        report = _base_report(
            plan=plan,
            config=config,
            split="acceptance",
            suite_path=Path(suite_path),
            t3_report=t3_report,
            model_cache_dir=model_cache_dir,
            peak_rss=_process_peak_rss_bytes(),
            qdrant_path=qdrant_path,
        )
        report.update(
            {
                "status": "completed",
                "gate_eligible": True,
                "evaluation": {
                    **report["evaluation"],
                    "queries": len(records),
                    "acceptance_used": True,
                    "p1_acceptance_path": _display(Path(p1_suite_path)),
                    "p1_acceptance_sha256": _sha256(Path(p1_suite_path).resolve()),
                },
                "selection": {
                    "dev_report_path": _display(Path(selection_report_path)),
                    "dev_report_sha256": _sha256(Path(selection_report_path).resolve()),
                    "parameters": selection["parameters"],
                    "locked_before_acceptance": True,
                },
                "baseline_p1_on_p2_acceptance": p2_baseline,
                "hybrid_on_p2_acceptance": p2_result,
                "p1_acceptance_non_regression": {
                    "metrics": p1_result["metrics"],
                    "gate_metrics": p1_gate,
                    "baseline_metrics": p1_baseline["metrics"],
                    "timing_ms": p1_result["timing_ms"],
                    "per_query": p1_result["per_query"],
                },
                "gate": {
                    "passed": gate_passed,
                    "checks": checks,
                    "quality_gain": {
                        "macro_mrr": primary_gain,
                        "recall_at_20": recall_gain,
                    },
                    "thresholds": {
                        "quality_gain": 0.03,
                        "warm_p95_ms": 138.42,
                    },
                },
                "decision": {
                    "adopt_hybrid": gate_passed,
                    "formal_profile": "hybrid" if gate_passed else "p1",
                    "reranker_allowed": False,
                    "reason": (
                        "all P2-T4 quality and non-regression checks passed"
                        if gate_passed
                        else "at least one P2-T4 quality/performance/non-regression check failed; retain P1"
                    ),
                },
                "encoding": {"model_load_ms": model_load_ms},
                "completion": {
                    "p2_acceptance_used": True,
                    "p1_acceptance_used": True,
                    "formal_config_enabled": gate_passed,
                    "p1_fallback_verified": True,
                    "parameters_changed_after_acceptance": False,
                },
            }
        )
    return _write_report(report_path, report, overwrite=False)


__all__ = ["HybridBenchmarkError", "run_hybrid_acceptance", "run_hybrid_dev"]
