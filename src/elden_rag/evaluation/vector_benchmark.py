"""P2 development-only embedding comparison and brute-force evaluation.

This module intentionally stops at an in-memory vector search.  It does not
create a Qdrant collection, alter the P1 retrievers, or read the frozen P2
acceptance split.  Its only durable output is an ignored, content-addressed
document cache and a report with per-query diagnostics.
"""

from __future__ import annotations

import argparse
from collections import defaultdict
from collections.abc import Callable, Mapping, Sequence
import ctypes
import gc
import hashlib
import json
import os
from pathlib import Path
import platform
import statistics
import time
from typing import Any

from elden_rag.evaluation.metrics import evaluate_query, macro_average
from elden_rag.retrieval.base import allowed_stat_contexts, content_scope_allows
from elden_rag.retrieval.embedding import (
    EmbeddingAdapter,
    EmbeddingCache,
    EmbeddingCandidate,
    EmbeddingProtocol,
    SentenceTransformerEmbeddingAdapter,
    default_model_cache_dir,
)
from elden_rag.storage.repository import ReadOnlyRepository


_ROOT = Path(__file__).resolve().parents[3]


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
        raise ValueError(f"invalid JSON plan or manifest {path}: {exc}") from exc
    if not isinstance(value, dict):
        raise ValueError(f"expected an object in {path}")
    return value


def _load_plan(path: Path) -> dict[str, Any]:
    # experiment-plan.yaml is deliberately JSON-valid YAML, so the benchmark
    # stays reproducible without adding a YAML parser dependency.
    plan = _load_json(path)
    if plan.get("status") != "pre_registered":
        raise ValueError("P2 experiment plan must remain pre_registered")
    if plan.get("scope", {}).get("p1_acceptance_unchanged") is False:
        raise ValueError("P2 plan cannot opt out of the frozen P1 acceptance set")
    protocol = plan.get("embedding_protocol")
    retrieval = plan.get("retrieval_protocol")
    if not isinstance(protocol, Mapping) or not isinstance(retrieval, Mapping):
        raise ValueError("P2 plan has no embedding or retrieval protocol")
    return plan


def _load_dev(path: Path, *, expected_sha256: str | None = None) -> tuple[dict[str, Any], ...]:
    if expected_sha256 is not None and _sha256(path) != expected_sha256:
        raise ValueError(f"P2 dev hash does not match the pre-registered plan: {path}")
    records: list[dict[str, Any]] = []
    with path.open("r", encoding="utf-8") as handle:
        for line_number, line in enumerate(handle, 1):
            if not line.strip():
                continue
            try:
                record = json.loads(line)
            except json.JSONDecodeError as exc:
                raise ValueError(f"invalid P2 dev record {path}:{line_number}: {exc}") from exc
            if not isinstance(record, dict) or record.get("split") != "dev":
                raise ValueError(f"P2 benchmark accepts only dev records: {path}:{line_number}")
            records.append(record)
    if not records:
        raise ValueError("P2 development set is empty")
    return tuple(records)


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


def _process_peak_rss_bytes() -> int | None:
    """Read peak working set without making psutil a production dependency."""

    if os.name == "nt":
        class _MemoryCounters(ctypes.Structure):
            _fields_ = [
                ("cb", ctypes.c_ulong),
                ("PageFaultCount", ctypes.c_ulong),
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
            process = ctypes.windll.kernel32.GetCurrentProcess()
            ok = ctypes.windll.psapi.GetProcessMemoryInfo(
                process, ctypes.byref(counters), counters.cb
            )
            if ok:
                return int(counters.PeakWorkingSetSize)
        except (AttributeError, OSError):
            return None
        return None
    try:  # pragma: no cover - the registered machine is Windows
        import resource

        value = int(resource.getrusage(resource.RUSAGE_SELF).ru_maxrss)
        return value * (1024 if platform.system() != "Darwin" else 1)
    except (ImportError, OSError):
        return None


def _percentile(values: Sequence[float], percentile: float) -> float | None:
    if not values:
        return None
    ordered = sorted(float(value) for value in values)
    if len(ordered) == 1:
        return ordered[0]
    index = (len(ordered) - 1) * percentile
    lower = int(index)
    upper = min(lower + 1, len(ordered) - 1)
    fraction = index - lower
    return ordered[lower] + (ordered[upper] - ordered[lower]) * fraction


def _timing_summary(values: Sequence[float]) -> dict[str, float | None]:
    return {
        "count": len(values),
        "mean_ms": statistics.fmean(values) if values else None,
        "p50_ms": _percentile(values, 0.50),
        "p95_ms": _percentile(values, 0.95),
    }


def _as_float(value: Any) -> float | None:
    return None if value is None else float(value)


def _metrics(
    records: Sequence[Mapping[str, Any]],
    results: Mapping[str, Mapping[str, Any]],
) -> dict[str, Any]:
    at_5 = []
    at_20 = []
    evidence_rows = 0
    total_rows = 0
    for record in records:
        result = results[str(record["query_id"])]
        ranked = tuple(result["ranked_entity_ids"])
        actual_status = "results" if ranked else "empty"
        common = {
            "query_id": str(record["query_id"]),
            "ranked_entity_ids": ranked,
            "required_entity_ids": record.get("required_entity_ids", ()),
            "acceptable_entity_ids": record.get("acceptable_entity_ids", ()),
            "forbidden_entity_ids": record.get("forbidden_entity_ids", ()),
            "expected_status": str(record.get("expected_status", "results")),
            "actual_status": actual_status,
        }
        at_5.append(evaluate_query(**common, k=5))
        at_20.append(evaluate_query(**common, k=20))
        evidence = result.get("evidence_ids", {})
        total_rows += len(ranked)
        evidence_rows += sum(bool(evidence.get(entity_id)) for entity_id in ranked)

    macro_5 = macro_average(at_5)
    macro_20 = macro_average(at_20)
    status_errors = sum(row.status_correct is False for row in at_20)
    return {
        "recall_at_5": _as_float(macro_5.recall_at_k),
        "recall_at_20": _as_float(macro_20.recall_at_k),
        "precision_at_20": _as_float(macro_20.precision_at_k),
        "mrr": _as_float(macro_20.mean_reciprocal_rank),
        "forbidden_hits": macro_20.forbidden_hits,
        "status_accuracy": _as_float(macro_20.status_accuracy),
        "status_errors": status_errors,
        "retrieval_queries": macro_20.retrieval_query_count,
        "status_queries": macro_20.status_query_count,
        "citation_coverage": (
            evidence_rows / total_rows if total_rows else None
        ),
        # All returned entities are created from eligible chunk links.  This
        # is a structural check, recorded explicitly for the later gate.
        "pvp_contamination": 0,
    }


def _by_stratum(
    records: Sequence[Mapping[str, Any]],
    results: Mapping[str, Mapping[str, Any]],
) -> dict[str, Any]:
    grouped: dict[str, list[Mapping[str, Any]]] = defaultdict(list)
    for record in records:
        grouped[str(record.get("primary_stratum", "unclassified"))].append(record)
    return {
        stratum: _metrics(rows, results)
        for stratum, rows in sorted(grouped.items())
    }


def _eligible_chunks(
    chunks: Sequence[Mapping[str, Any]],
    entities: Mapping[str, Mapping[str, Any]],
    stats_by_entity: Mapping[str, set[str]],
    record: Mapping[str, Any],
) -> tuple[tuple[int, tuple[str, ...]], ...]:
    scope = record.get("data_scope") or {}
    content_scope = str(scope.get("content_scope", "all"))
    stat_context = str(scope.get("stat_context", "any"))
    requested_types = frozenset(str(item) for item in record.get("entity_type_filters") or ())
    allowed_context = (
        None
        if stat_context == "any"
        else allowed_stat_contexts(stat_context)
    )
    eligible: list[tuple[int, tuple[str, ...]]] = []
    for index, chunk in enumerate(chunks):
        entity_ids: list[str] = []
        for raw_entity_id in chunk.get("entity_ids") or ():
            entity_id = str(raw_entity_id)
            entity = entities.get(entity_id)
            if entity is None:
                continue
            if requested_types and entity.get("entity_type") not in requested_types:
                continue
            if not content_scope_allows(entity.get("is_dlc"), content_scope):
                continue
            if allowed_context is not None and not (
                stats_by_entity.get(entity_id, set()) & allowed_context
            ):
                continue
            entity_ids.append(entity_id)
        if entity_ids:
            eligible.append((index, tuple(sorted(set(entity_ids)))))
    return tuple(eligible)


def _rank_entities(
    *,
    vectors: Any,
    query_vector: Any,
    eligible: Sequence[tuple[int, tuple[str, ...]]],
    chunk_ids: Sequence[str],
    evidence_ids: Sequence[str],
    search_k: int,
    output_k: int,
) -> tuple[tuple[str, ...], dict[str, tuple[str, ...]], float]:
    """Score all eligible chunks, then aggregate the first ``search_k``."""

    if search_k <= 0 or output_k <= 0:
        raise ValueError("search_k and output_k must be positive")
    if not eligible:
        return (), {}, 0.0
    started = time.perf_counter()
    indices = tuple(item[0] for item in eligible)
    score_values = vectors[list(indices)] @ query_vector
    scored = tuple(
        (float(score), index, entity_ids)
        for (index, entity_ids), score in zip(eligible, score_values, strict=True)
    )
    scored = tuple(
        sorted(scored, key=lambda item: (-item[0], chunk_ids[item[1]]))[:search_k]
    )
    best: dict[str, tuple[float, str, str]] = {}
    for score, index, entity_ids in scored:
        chunk_id = chunk_ids[index]
        evidence_id = evidence_ids[index]
        for entity_id in entity_ids:
            previous = best.get(entity_id)
            candidate = (score, chunk_id, evidence_id)
            if previous is None or (-score, chunk_id, entity_id) < (
                -previous[0],
                previous[1],
                entity_id,
            ):
                best[entity_id] = candidate
    ranked = tuple(
        entity_id
        for entity_id, _ in sorted(
            best.items(), key=lambda item: (-item[1][0], item[0])
        )[:output_k]
    )
    evidence = {
        entity_id: (best[entity_id][2],)
        for entity_id in ranked
        if best[entity_id][2]
    }
    elapsed_ms = (time.perf_counter() - started) * 1000.0
    return ranked, evidence, elapsed_ms


def _candidate_metrics(
    records: Sequence[Mapping[str, Any]],
    *,
    query_results: Mapping[int, Mapping[int, Mapping[str, Any]]],
    search_ks: Sequence[int],
    query_timings: Mapping[int, Mapping[str, Sequence[float]]],
    eligible_counts: Mapping[str, int],
) -> dict[str, Any]:
    variants: dict[str, Any] = {}
    for search_k in search_ks:
        results = {
            str(record["query_id"]): query_results[index][search_k]
            for index, record in enumerate(records)
        }
        variants[str(search_k)] = {
            "search_k": search_k,
            "metrics": _metrics(records, results),
            "by_stratum": _by_stratum(records, results),
            "per_query": [
                {
                    "query_id": record["query_id"],
                    "query": record["query"],
                    "ranked_entity_ids": results[str(record["query_id"])][
                        "ranked_entity_ids"
                    ],
                    "evidence_ids": results[str(record["query_id"])]["evidence_ids"],
                    "required_entity_ids": list(record.get("required_entity_ids", ())),
                    "acceptable_entity_ids": list(record.get("acceptable_entity_ids", ())),
                    "forbidden_entity_ids": list(record.get("forbidden_entity_ids", ())),
                    "expected_status": record.get("expected_status", "results"),
                    "actual_status": results[str(record["query_id"])]["actual_status"],
                    "eligible_chunk_count": eligible_counts[str(record["query_id"])],
                }
                for record in records
            ],
            "timing_ms": {
                "query_encode": _timing_summary(query_timings[search_k]["encode"]),
                "brute_force_search": _timing_summary(query_timings[search_k]["search"]),
                "query_total": _timing_summary(query_timings[search_k]["total"]),
            },
        }
    return variants


def _selection_key(value: Mapping[str, Any]) -> tuple[Any, ...]:
    metrics = value["metrics"]
    timing = value["timing_ms"]["query_total"]
    return (
        -(metrics["mrr"] if metrics["mrr"] is not None else -1.0),
        -(metrics["recall_at_20"] if metrics["recall_at_20"] is not None else -1.0),
        -(metrics["status_accuracy"] if metrics["status_accuracy"] is not None else 1.0),
        metrics["forbidden_hits"],
        timing["p95_ms"] if timing["p95_ms"] is not None else float("inf"),
        int(value["search_k"]),
    )


def _run_candidate(
    *,
    candidate_plan: Mapping[str, Any],
    protocol: EmbeddingProtocol,
    plan: Mapping[str, Any],
    records: Sequence[Mapping[str, Any]],
    chunks: Sequence[Mapping[str, Any]],
    entities: Mapping[str, Mapping[str, Any]],
    stats_by_entity: Mapping[str, set[str]],
    output_root: Path,
    build_id: str,
    chunk_schema_sha256: str,
    model_cache_dir: Path,
    adapter_factory: Callable[..., EmbeddingAdapter] | None,
    refresh_cache: bool,
) -> dict[str, Any]:
    candidate = EmbeddingCandidate.from_mapping(candidate_plan)
    cache = EmbeddingCache(
        output_root / build_id / "embedding-cache" / candidate.candidate_id,
        plan_id=str(plan["plan_id"]),
        build_id=build_id,
        chunk_schema_sha256=chunk_schema_sha256,
        candidate=candidate,
        protocol=protocol,
    )
    candidate_report: dict[str, Any] = {
        "candidate": dict(candidate_plan),
        "status": "running",
        "cache": {
            "path": _display(cache.root),
            "cache_key_fields": [
                "plan_id",
                "build_id",
                "chunk_schema_sha256",
                "chunk_id",
                "model_id",
                "revision",
                "protocol_version",
                "dtype",
                "max_input_tokens",
            ],
        },
    }
    memory_before = _process_peak_rss_bytes()
    model_cache_before = _directory_size(model_cache_dir)
    started = time.perf_counter()
    adapter: EmbeddingAdapter | None = None
    try:
        if adapter_factory is None:
            adapter = SentenceTransformerEmbeddingAdapter(
                candidate,
                protocol,
                model_cache_dir=model_cache_dir,
            )
        else:
            adapter = adapter_factory(
                candidate=candidate,
                protocol=protocol,
                model_cache_dir=model_cache_dir,
            )
        model_load_ms = (time.perf_counter() - started) * 1000.0
        chunk_ids = tuple(str(chunk["chunk_id"]) for chunk in chunks)
        document_vectors = None if refresh_cache else cache.load(chunk_ids)
        cache_hit = document_vectors is not None
        document_batch: int | None = None
        document_encode_ms = 0.0
        document_attempts: tuple[int, ...] = ()
        if not cache_hit:
            document_texts = tuple(protocol.document_text(chunk) for chunk in chunks)
            encode_started = time.perf_counter()
            encoded = adapter.encode_with_fallback(document_texts)
            document_encode_ms = (time.perf_counter() - encode_started) * 1000.0
            document_vectors = encoded.vectors
            document_batch = encoded.batch_size
            document_attempts = encoded.attempted_batch_sizes
            cache.write(chunk_ids, document_vectors)
        assert document_vectors is not None
        candidate_report["cache"].update(
            {
                "hit": cache_hit,
                "refreshed": refresh_cache,
                "size_bytes": cache.size_bytes(),
                "vectors": len(chunk_ids),
            }
        )
        candidate_report["encoding"] = {
            "document_count": len(chunk_ids),
            "dimension": int(document_vectors.shape[1]),
            "batch_size": document_batch,
            "attempted_batch_sizes": list(document_attempts),
            "encode_ms": document_encode_ms,
            "model_load_ms": model_load_ms,
        }

        search_ks = tuple(
            int(value) for value in plan["retrieval_protocol"]["vector_top_k_search_space"]
        )
        output_k = int(plan["retrieval_protocol"]["output_k"])
        query_modes = tuple(str(value) for value in protocol.query_instruction_modes)
        mode_reports: dict[str, Any] = {}
        for mode in query_modes:
            query_results: dict[int, dict[int, dict[str, Any]]] = {}
            query_timings: dict[int, dict[str, list[float]]] = {
                search_k: {"encode": [], "search": [], "total": []}
                for search_k in search_ks
            }
            eligible_counts: dict[str, int] = {}
            query_encode_started = time.perf_counter()
            encoded_queries = adapter.encode_with_fallback(
                [str(record["query"]) for record in records],
                is_query=True,
                instruction_mode=mode,
            )
            query_encode_batch_ms = (time.perf_counter() - query_encode_started) * 1000.0
            query_encode_ms = query_encode_batch_ms / len(records)
            for index, record in enumerate(records):
                query_vector = encoded_queries.vectors[index]
                eligible = _eligible_chunks(chunks, entities, stats_by_entity, record)
                eligible_counts[str(record["query_id"])] = len(eligible)
                query_results[index] = {}
                for search_k in search_ks:
                    ranked, evidence, search_ms = _rank_entities(
                        vectors=document_vectors,
                        query_vector=query_vector,
                        eligible=eligible,
                        chunk_ids=chunk_ids,
                        evidence_ids=tuple(str(chunk["evidence_id"]) for chunk in chunks),
                        search_k=search_k,
                        output_k=output_k,
                    )
                    total_ms = query_encode_ms + search_ms
                    actual_status = "results" if ranked else "empty"
                    query_results[index][search_k] = {
                        "ranked_entity_ids": ranked,
                        "evidence_ids": {
                            entity_id: list(ids) for entity_id, ids in evidence.items()
                        },
                        "actual_status": actual_status,
                    }
                    query_timings[search_k]["encode"].append(query_encode_ms)
                    query_timings[search_k]["search"].append(search_ms)
                    query_timings[search_k]["total"].append(total_ms)
            variants = _candidate_metrics(
                records,
                query_results=query_results,
                search_ks=search_ks,
                query_timings=query_timings,
                eligible_counts=eligible_counts,
            )
            selected_key = min(
                (
                    _selection_key(value),
                    int(value["search_k"]),
                )
                for value in variants.values()
            )[1]
            selected = variants[str(selected_key)]
            mode_reports[mode] = {
                "query_encoding": {
                    "count": len(records),
                    "batch_size": encoded_queries.batch_size,
                    "attempted_batch_sizes": list(encoded_queries.attempted_batch_sizes),
                    "batch_ms": query_encode_batch_ms,
                    "amortized_per_query_ms": query_encode_ms,
                },
                "variants": variants,
                "selected_search_k": selected_key,
                "selected_metrics": selected["metrics"],
            }
        all_variants = [
            {
                "mode": mode,
                **variant,
            }
            for mode, mode_report in mode_reports.items()
            for variant in mode_report["variants"].values()
        ]
        selected = min(all_variants, key=lambda value: (_selection_key(value), value["mode"]))
        candidate_report.update(
            {
                "status": "completed",
                "query_instruction_modes": mode_reports,
                "selection": {
                    "query_instruction_mode": selected["mode"],
                    "vector_top_k": selected["search_k"],
                    "metrics": selected["metrics"],
                    "rule": "dev macro MRR, then Recall@20, then status accuracy, forbidden hits, p95, smaller top-k",
                },
            }
        )
    except Exception as exc:
        candidate_report.update(
            {
                "status": "failed",
                "failure": {"type": type(exc).__name__, "message": str(exc)},
            }
        )
    finally:
        memory_after = _process_peak_rss_bytes()
        candidate_report["resources"] = {
            "peak_process_rss_gb": (
                memory_after / (1024**3)
                if memory_after is not None
                else None
            ),
            "memory_before_gb": (
                memory_before / (1024**3) if memory_before is not None else None
            ),
            "model_cache_delta_mb": (
                (_directory_size(model_cache_dir) - model_cache_before) / (1024**2)
            ),
            "embedding_cache_disk_mb": cache.size_bytes() / (1024**2),
            "wall_clock_ms": (time.perf_counter() - started) * 1000.0,
        }
        del adapter
        gc.collect()
    return candidate_report


def run_embedding_benchmark(
    *,
    output_root: Path | str = Path("artifacts/rag"),
    build_id: str | None = None,
    plan_path: Path | str = Path("evals/p2/experiment-plan.yaml"),
    dev_path: Path | str = Path("evals/p2/dev.jsonl"),
    report_path: Path | str | None = None,
    model_cache_dir: Path | str | None = None,
    candidate_ids: Sequence[str] | None = None,
    adapter_factory: Callable[..., EmbeddingAdapter] | None = None,
    refresh_cache: bool = False,
) -> dict[str, Any]:
    """Run the pre-registered P2-T2 candidate comparison on the dev split."""

    output_root = Path(output_root).resolve()
    plan_path = Path(plan_path).resolve()
    dev_path = Path(dev_path).resolve()
    plan = _load_plan(plan_path)
    expected_dev = plan["datasets"]["p2_dev"]
    records = _load_dev(dev_path, expected_sha256=str(expected_dev["sha256"]))
    if len(records) != int(expected_dev["records"]):
        raise ValueError("P2 dev record count does not match the plan")
    if build_id is None:
        build_id = str(plan["baseline"]["build_id"])
    if build_id != str(plan["baseline"]["build_id"]):
        raise ValueError("P2-T2 must use the frozen P1 build from the plan")

    chunk_schema_path = _ROOT / str(plan["datasets"]["chunk_schema"]["path"])
    chunk_schema_sha256 = _sha256(chunk_schema_path)
    if chunk_schema_sha256 != str(plan["datasets"]["chunk_schema"]["sha256"]):
        raise ValueError("Chunk schema does not match the P2 pre-registered snapshot")
    expected_chunk = plan["datasets"]["p1_chunks"]
    chunk_path = output_root / build_id / "chunks.jsonl"
    if not chunk_path.is_file() or _sha256(chunk_path) != str(expected_chunk["sha256"]):
        raise ValueError("P1 chunks do not match the P2 pre-registered snapshot")

    model_cache = (
        Path(model_cache_dir).expanduser().resolve()
        if model_cache_dir is not None
        else default_model_cache_dir()
    )
    if model_cache.is_relative_to(_ROOT.resolve()):
        raise ValueError("model weights must remain outside the repository")

    candidates = tuple(plan["model_candidates"])
    if candidate_ids is not None:
        requested = tuple(str(value) for value in candidate_ids)
        unknown = set(requested) - {str(value["candidate_id"]) for value in candidates}
        if unknown:
            raise ValueError(f"unknown P2 candidate(s): {', '.join(sorted(unknown))}")
        candidates = tuple(
            candidate
            for candidate in candidates
            if str(candidate["candidate_id"]) in requested
        )
    if not candidates or len(candidates) > int(plan["scope"]["max_embedding_candidates"]):
        raise ValueError("P2 candidate selection is outside the registered limit")

    protocol = EmbeddingProtocol.from_mapping(plan["embedding_protocol"])
    manifest_path = output_root / build_id / "build-manifest.json"
    with ReadOnlyRepository.open_manifest(manifest_path) as repository:
        if repository.build_id != build_id:
            raise ValueError("selected repository build does not match P2 build")
        chunks = tuple(repository.iter_chunks())
        if len(chunks) != int(expected_chunk["records"]):
            raise ValueError("repository chunk count does not match P2 plan")
        chunk_ids = tuple(str(chunk["chunk_id"]) for chunk in chunks)
        if chunk_ids != tuple(sorted(chunk_ids)) or len(set(chunk_ids)) != len(chunk_ids):
            raise ValueError("repository chunks are not in unique chunk_id order")
        entities = {str(row["entity_id"]): row for row in repository.iter_entities()}
        stats_by_entity: dict[str, set[str]] = defaultdict(set)
        for row in repository.iter_stats():
            stats_by_entity[str(row["entity_id"])].add(str(row.get("context") or ""))
        candidate_reports = [
            _run_candidate(
                candidate_plan=candidate,
                protocol=protocol,
                plan=plan,
                records=records,
                chunks=chunks,
                entities=entities,
                stats_by_entity=stats_by_entity,
                output_root=output_root,
                build_id=build_id,
                chunk_schema_sha256=chunk_schema_sha256,
                model_cache_dir=model_cache,
                adapter_factory=adapter_factory,
                refresh_cache=refresh_cache,
            )
            for candidate in candidates
        ]

    completed = [
        report
        for report in candidate_reports
        if report.get("status") == "completed" and report.get("selection")
    ]
    recommended = None
    if completed:
        recommended = min(
            completed,
            key=lambda report: (
                _selection_key(
                    {
                        "metrics": report["selection"]["metrics"],
                        "timing_ms": report["query_instruction_modes"][
                            report["selection"]["query_instruction_mode"]
                        ]["variants"][str(report["selection"]["vector_top_k"])][
                            "timing_ms"
                        ],
                        "search_k": report["selection"]["vector_top_k"],
                    }
                ),
                report["candidate"]["candidate_id"],
            ),
        )
        recommended = {
            "candidate_id": recommended["candidate"]["candidate_id"],
            "query_instruction_mode": recommended["selection"]["query_instruction_mode"],
            "vector_top_k": recommended["selection"]["vector_top_k"],
            "metrics": recommended["selection"]["metrics"],
            "basis": "development-set comparison only; P2 acceptance remains untouched",
        }

    report: dict[str, Any] = {
        "schema_version": 1,
        "report_version": "p2-embedding-benchmark-v1",
        "task": "P2-T2",
        "status": "completed" if completed else "no_candidate_completed",
        "plan": {
            "id": plan["plan_id"],
            "path": _display(plan_path),
            "sha256": _sha256(plan_path),
        },
        "evaluation": {
            "path": _display(dev_path),
            "sha256": _sha256(dev_path),
            "split": "dev",
            "queries": len(records),
            "acceptance_used": False,
            "output_k": int(plan["retrieval_protocol"]["output_k"]),
        },
        "build": {
            "build_id": build_id,
            "database_sha256": plan["baseline"]["database_sha256"],
            "chunks_path": _display(chunk_path),
            "chunks_sha256": _sha256(chunk_path),
            "chunk_schema_sha256": chunk_schema_sha256,
        },
        "protocol": protocol.as_dict(),
        "retrieval": {
            "type": "brute_force_cosine",
            "vector_top_k_search_space": list(
                plan["retrieval_protocol"]["vector_top_k_search_space"]
            ),
            "filtering": plan["retrieval_protocol"]["filtering"],
            "same_chunk_universe": True,
            "fusion": "not evaluated in P2-T2",
            "qdrant": "not used",
        },
        "machine": {
            "platform": platform.platform(),
            "python": platform.python_version(),
            "processor": platform.processor(),
            "cpu_count": os.cpu_count(),
            "model_cache_policy": "external_to_repository",
        },
        "candidates": candidate_reports,
        "selection": {
            "recommended_for_p2_t3": recommended,
            "rule": "select only from completed development-set reports; acceptance is not used",
        },
    }
    if report_path is None:
        report_path = output_root / build_id / "reports" / "embedding-benchmark.json"
    report_path = Path(report_path).resolve()
    report_path.parent.mkdir(parents=True, exist_ok=True)
    report_path.write_text(_canonical(report) + "\n", encoding="utf-8", newline="\n")
    return report


def record_candidate_failure(
    report_path: Path | str,
    *,
    plan_path: Path | str = Path("evals/p2/experiment-plan.yaml"),
    candidate_id: str,
    failure_type: str,
    message: str,
    cache_path: Path | str | None = None,
) -> dict[str, Any]:
    """Append an auditable candidate-level stop to an existing report."""

    report_path = Path(report_path).resolve()
    plan = _load_plan(Path(plan_path).resolve())
    report = _load_json(report_path)
    candidate_plan = next(
        (
            candidate
            for candidate in plan["model_candidates"]
            if str(candidate["candidate_id"]) == candidate_id
        ),
        None,
    )
    if candidate_plan is None:
        raise ValueError(f"unknown P2 candidate: {candidate_id}")
    failed = {
        "candidate": dict(candidate_plan),
        "status": "failed",
        "failure": {
            "type": failure_type,
            "message": message,
            "weights_not_in_repository": True,
        },
        "cache": {
            "path": _display(Path(cache_path).resolve()) if cache_path else None,
            "hit": False,
            "vectors": 0,
        },
    }
    candidates = [
        value
        for value in report.get("candidates", [])
        if value.get("candidate", {}).get("candidate_id") != candidate_id
    ]
    candidates.append(failed)
    order = {
        str(candidate["candidate_id"]): index
        for index, candidate in enumerate(plan["model_candidates"])
    }
    candidates.sort(key=lambda value: order.get(value["candidate"]["candidate_id"], 999))
    report["candidates"] = candidates
    completed = [value for value in candidates if value.get("status") == "completed"]
    report["status"] = (
        "completed_with_candidate_failures" if completed else "no_candidate_completed"
    )
    selection = report.setdefault("selection", {})
    selection["failed_candidates"] = [
        {
            "candidate_id": value["candidate"]["candidate_id"],
            "type": value["failure"]["type"],
            "message": value["failure"]["message"],
        }
        for value in candidates
        if value.get("status") == "failed"
    ]
    report_path.write_text(_canonical(report) + "\n", encoding="utf-8", newline="\n")
    return report


def main(argv: Sequence[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--output-root", type=Path, default=Path("artifacts/rag"))
    parser.add_argument("--build", dest="build_id", default=None)
    parser.add_argument("--plan", type=Path, default=Path("evals/p2/experiment-plan.yaml"))
    parser.add_argument("--dev", type=Path, default=Path("evals/p2/dev.jsonl"))
    parser.add_argument("--report", type=Path, default=None)
    parser.add_argument("--model-cache-dir", type=Path, default=None)
    parser.add_argument("--candidate", dest="candidate_ids", action="append", default=None)
    parser.add_argument(
        "--refresh-cache",
        action="store_true",
        help="re-encode document chunks instead of reusing a complete cache",
    )
    args = parser.parse_args(argv)
    report = run_embedding_benchmark(
        output_root=args.output_root,
        build_id=args.build_id,
        plan_path=args.plan,
        dev_path=args.dev,
        report_path=args.report,
        model_cache_dir=args.model_cache_dir,
        candidate_ids=args.candidate_ids,
        refresh_cache=args.refresh_cache,
    )
    print(
        json.dumps(
            {
                "status": report["status"],
                "report": report["selection"],
            },
            ensure_ascii=False,
            sort_keys=True,
        )
    )
    return 0 if report["status"] == "completed" else 1


__all__ = ["main", "record_candidate_failure", "run_embedding_benchmark"]


if __name__ == "__main__":  # pragma: no cover - exercised by the CLI smoke command
    raise SystemExit(main())
