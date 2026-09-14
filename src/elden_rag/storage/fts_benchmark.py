"""Development-only benchmark for the three bounded P1 FTS candidates."""

from __future__ import annotations

from collections.abc import Iterable, Sequence
import hashlib
import json
import math
import platform
from pathlib import Path
import sqlite3
import tempfile
import time
from typing import Any

from elden_rag.evaluation.metrics import evaluate_query, macro_average
from elden_rag.storage.fts_builder import build_fts_index, load_lexical_config
from elden_rag.storage.repository import ReadOnlyRepository
from elden_rag.retrieval.tokenization import lexicon_from_aliases


_PROJECT_ROOT = Path(__file__).resolve().parents[3]


def _canonical(value: Any) -> str:
    return json.dumps(value, ensure_ascii=False, sort_keys=True, separators=(",", ":"))


def _sha256(path: Path) -> str:
    digest = hashlib.sha256()
    with path.open("rb") as handle:
        for block in iter(lambda: handle.read(1024 * 1024), b""):
            digest.update(block)
    return digest.hexdigest()


def _display_path(path: Path) -> str:
    try:
        return path.resolve().relative_to(_PROJECT_ROOT).as_posix()
    except ValueError:
        return path.resolve().as_posix()


def _percentile(values: Sequence[float], percentile: float) -> float:
    if not values:
        return 0.0
    ordered = sorted(values)
    index = min(len(ordered) - 1, max(0, math.ceil(percentile * len(ordered)) - 1))
    return round(ordered[index], 4)


def _load_dev(path: Path) -> tuple[dict[str, Any], ...]:
    records: list[dict[str, Any]] = []
    with path.open("r", encoding="utf-8") as handle:
        for line_number, line in enumerate(handle, 1):
            if not line.strip():
                continue
            try:
                value = json.loads(line)
            except json.JSONDecodeError as exc:
                raise ValueError(f"invalid dev record {path}:{line_number}: {exc}") from exc
            if value.get("split") != "dev":
                raise ValueError(f"benchmark accepts dev split only: {path}:{line_number}")
            records.append(value)
    return tuple(records)


def _ranked_entities(
    connection: sqlite3.Connection,
    query: str,
    *,
    row_entities: dict[int, tuple[str, ...]],
    k: int,
) -> tuple[str, ...]:
    if not query:
        return ()
    rows = connection.execute(
        """
        SELECT rowid
        FROM chunks_fts
        WHERE chunks_fts MATCH ?
        ORDER BY bm25(chunks_fts), rowid
        LIMIT ?
        """,
        (query, max(k * 20, 100)),
    ).fetchall()
    ranked: list[str] = []
    seen: set[str] = set()
    for (rowid,) in rows:
        for entity_id in row_entities.get(int(rowid), ()):
            if entity_id not in seen:
                seen.add(entity_id)
                ranked.append(entity_id)
                if len(ranked) >= k:
                    return tuple(ranked)
    return tuple(ranked)


def _evaluate_candidate(
    connection: sqlite3.Connection,
    candidate: Any,
    records: Sequence[dict[str, Any]],
    *,
    row_entities: dict[int, tuple[str, ...]],
    lexicon: tuple[str, ...],
    k: int,
) -> tuple[dict[str, Any], tuple[str, ...]]:
    query_rows = []
    for record in records:
        query = candidate.match_query(record["query"], lexicon=lexicon)
        ranked = _ranked_entities(connection, query, row_entities=row_entities, k=k)
        query_rows.append(
            evaluate_query(
                query_id=record["query_id"],
                ranked_entity_ids=ranked,
                required_entity_ids=record.get("required_entity_ids", ()),
                acceptable_entity_ids=record.get("acceptable_entity_ids", ()),
                forbidden_entity_ids=record.get("forbidden_entity_ids", ()),
                k=k,
            )
        )
    summary = macro_average(query_rows)
    return (
        {
            "queries": len(records),
            "recall_at_20": summary.recall_at_k,
            "precision_at_20": summary.precision_at_k,
            "mrr": summary.mean_reciprocal_rank,
            "forbidden_hits": summary.forbidden_hits,
            "retrieval_query_count": summary.retrieval_query_count,
        },
        tuple(row.query_id for row in query_rows if row.forbidden_hits),
    )


def _timed_queries(
    database_path: Path,
    candidate: Any,
    records: Sequence[dict[str, Any]],
    *,
    lexicon: tuple[str, ...],
    repetitions: int,
    cold: bool,
) -> dict[str, float]:
    timings: list[float] = []
    queries = tuple(candidate.match_query(record["query"], lexicon=lexicon) for record in records)
    if cold:
        for query in queries:
            for _ in range(repetitions):
                started = time.perf_counter()
                connection = sqlite3.connect(database_path)
                try:
                    connection.execute("PRAGMA query_only = ON")
                    _ = connection.execute(
                        "SELECT rowid FROM chunks_fts WHERE chunks_fts MATCH ? ORDER BY bm25(chunks_fts), rowid LIMIT 20",
                        (query,),
                    ).fetchall()
                finally:
                    connection.close()
                timings.append((time.perf_counter() - started) * 1000)
    else:
        connection = sqlite3.connect(database_path)
        try:
            connection.execute("PRAGMA query_only = ON")
            for query in queries:
                _ = connection.execute(
                    "SELECT rowid FROM chunks_fts WHERE chunks_fts MATCH ? ORDER BY bm25(chunks_fts), rowid LIMIT 20",
                    (query,),
                ).fetchall()
            for _ in range(repetitions):
                for query in queries:
                    started = time.perf_counter()
                    _ = connection.execute(
                        "SELECT rowid FROM chunks_fts WHERE chunks_fts MATCH ? ORDER BY bm25(chunks_fts), rowid LIMIT 20",
                        (query,),
                    ).fetchall()
                    timings.append((time.perf_counter() - started) * 1000)
        finally:
            connection.close()
    return {"p50_ms": _percentile(timings, 0.50), "p95_ms": _percentile(timings, 0.95)}


def _exact_path_report(
    repository: ReadOnlyRepository, records: Iterable[dict[str, Any]], *, k: int
) -> dict[str, Any]:
    exact = [record for record in records if record.get("primary_stratum") == "exact_name_alias"]
    rows = []
    for record in exact:
        found = repository.find_entities_by_name(record["query"], limit=k)
        if not found:
            found = repository.find_entities_by_alias(record["query"], limit=k)
        rows.append(
            evaluate_query(
                query_id=record["query_id"],
                ranked_entity_ids=tuple(item["entity_id"] for item in found),
                required_entity_ids=record.get("required_entity_ids", ()),
                acceptable_entity_ids=record.get("acceptable_entity_ids", ()),
                forbidden_entity_ids=record.get("forbidden_entity_ids", ()),
                k=k,
            )
        )
    summary = macro_average(rows)
    return {
        "queries": len(exact),
        "recall_at_5": summary.recall_at_k,
        "mrr": summary.mean_reciprocal_rank,
        "forbidden_hits": summary.forbidden_hits,
        "short_queries_checked": [record["query"] for record in exact if len(record["query"]) <= 2],
    }


def run_fts_benchmark(
    *,
    output_root: Path | str = Path("artifacts/rag"),
    dev_path: Path | str = Path("evals/p1/dev.jsonl"),
    lexical_config_path: Path | str = Path("config/rag/lexical.toml"),
    report_path: Path | str | None = None,
) -> dict[str, Any]:
    """Build all candidates in scratch databases and write one dev-only report."""

    output_root = Path(output_root).resolve()
    dev_path = Path(dev_path).resolve()
    lexical_config = load_lexical_config(lexical_config_path)
    records = _load_dev(dev_path)
    if not records:
        raise ValueError("dev evaluation set is empty")
    with ReadOnlyRepository.open_current(output_root) as repository:
        chunks = tuple(repository.iter_chunks())
        fts_records = tuple(
            record
            for record in records
            if record.get("primary_stratum") != "exact_name_alias"
            and (record.get("required_entity_ids") or record.get("acceptable_entity_ids"))
        )
        lexicon = lexicon_from_aliases(repository.iter_aliases())
        source_rows = tuple(
            (index, chunk["chunk_id"], chunk["title"], chunk["text"], tuple(chunk["entity_ids"] or ()))
            for index, chunk in enumerate(chunks, 1)
        )
        row_entities = {row[0]: row[4] for row in source_rows}
        candidates: list[dict[str, Any]] = []
        with tempfile.TemporaryDirectory(prefix="elden-rag-fts-benchmark-") as temp_dir:
            for candidate in lexical_config.candidates:
                scratch_path = Path(temp_dir) / f"{candidate.candidate_id}.sqlite3"
                started = time.perf_counter()
                connection = sqlite3.connect(scratch_path)
                try:
                    connection.execute("PRAGMA journal_mode = DELETE")
                    connection.execute(
                        "CREATE TABLE chunks(rowid INTEGER PRIMARY KEY, chunk_id TEXT, title TEXT, text TEXT)"
                    )
                    connection.executemany(
                        "INSERT INTO chunks(rowid, chunk_id, title, text) VALUES (?, ?, ?, ?)",
                        [(row[0], row[1], row[2], row[3]) for row in source_rows],
                    )
                    build_fts_index(
                        connection,
                        candidate,
                        lexicon=lexicon,
                        index_title=lexical_config.index_title,
                    )
                    connection.commit()
                    build_time_ms = (time.perf_counter() - started) * 1000
                    metrics, forbidden_queries = _evaluate_candidate(
                        connection,
                        candidate,
                        fts_records,
                        row_entities=row_entities,
                        lexicon=lexicon,
                        k=lexical_config.benchmark_k,
                    )
                finally:
                    connection.close()
                size_bytes = scratch_path.stat().st_size
                metrics["forbidden_query_ids"] = list(forbidden_queries)
                candidates.append(
                    {
                        "candidate_id": candidate.candidate_id,
                        "label": candidate.label,
                        "strategy": candidate.strategy,
                        "index_size_bytes": size_bytes,
                        "build_time_ms": round(build_time_ms, 4),
                        "metrics": metrics,
                        "timings_ms": {
                            "cold": _timed_queries(
                                scratch_path,
                                candidate,
                                fts_records,
                                lexicon=lexicon,
                                repetitions=lexical_config.cold_repetitions,
                                cold=True,
                            ),
                            "warm": _timed_queries(
                                scratch_path,
                                candidate,
                                fts_records,
                                lexicon=lexicon,
                                repetitions=lexical_config.warm_repetitions,
                                cold=False,
                            ),
                        },
                    }
                )
        selected = min(
            candidates,
            key=lambda row: (
                -(row["metrics"]["recall_at_20"] or 0.0),
                -(row["metrics"]["mrr"] or 0.0),
                row["index_size_bytes"],
                row["timings_ms"]["warm"]["p95_ms"],
                row["candidate_id"],
            ),
        )
        if selected["candidate_id"] != lexical_config.selected_candidate.candidate_id:
            raise ValueError(
                "lexical.toml selected_candidate does not match the development selection: "
                f"{lexical_config.selected_candidate.candidate_id} != {selected['candidate_id']}"
            )
        manifest = repository.manifest
        database_path = repository.database_path
        report = {
            "schema_version": 1,
            "report_version": "p1-fts-benchmark-v1",
            "split": "dev",
            "evaluation": {
                "path": _display_path(dev_path),
                "sha256": _sha256(dev_path),
                "queries": len(records),
                "fts_queries": len(fts_records),
                "k": lexical_config.benchmark_k,
                "retrieval_excludes_exact_name_alias": True,
                "selection_rule": "max recall@20, then max MRR, then min index bytes, warm p95, candidate ID",
            },
            "build": {
                "build_id": repository.build_id,
                "database_sha256": manifest.get("database_sha256"),
                "database_path": _display_path(database_path),
                "chunk_count": len(chunks),
            },
            "lexical_config": {
                "path": _display_path(lexical_config.path),
                "sha256": lexical_config.sha256,
                "config_version": lexical_config.config_version,
                "selected_candidate": lexical_config.selected_candidate.candidate_id,
                "tokenizer": lexical_config.tokenizer,
                "lexicon_terms": len(lexicon),
            },
            "machine": {
                "platform": platform.platform(),
                "python": platform.python_version(),
                "sqlite": sqlite3.sqlite_version,
                "processor": platform.processor(),
            },
            "exact_name_alias_path": _exact_path_report(repository, records, k=5),
            "candidates": candidates,
            "selected_by_dev": selected["candidate_id"],
        }
    if report_path is None:
        report_path = output_root / repository.build_id / "reports" / "fts-benchmark.json"
    report_path = Path(report_path).resolve()
    report_path.parent.mkdir(parents=True, exist_ok=True)
    report_path.write_text(_canonical(report) + "\n", encoding="utf-8", newline="\n")
    return report
