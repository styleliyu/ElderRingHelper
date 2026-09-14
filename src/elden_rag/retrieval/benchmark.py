"""Development-only report for the independent P1 retrieval channels."""

from __future__ import annotations

import hashlib
import json
from pathlib import Path
import platform
import sqlite3
from typing import Any

from elden_rag.evaluation.metrics import evaluate_query, macro_average
from elden_rag.retrieval.base import SearchRequest
from elden_rag.retrieval.bm25 import BM25Retriever
from elden_rag.retrieval.exact import ExactRetriever
from elden_rag.retrieval.ranking import load_ranking_config
from elden_rag.retrieval.structured import StructuredRetriever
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


def _load_dev(path: Path) -> tuple[dict[str, Any], ...]:
    rows: list[dict[str, Any]] = []
    with path.open("r", encoding="utf-8") as handle:
        for line_number, line in enumerate(handle, 1):
            if not line.strip():
                continue
            try:
                record = json.loads(line)
            except json.JSONDecodeError as exc:
                raise ValueError(f"invalid dev record {path}:{line_number}: {exc}") from exc
            if record.get("split") != "dev":
                raise ValueError(f"retrieval benchmark accepts dev split only: {path}:{line_number}")
            rows.append(record)
    return tuple(rows)


def _request(record: dict[str, Any]) -> SearchRequest:
    scope = record.get("data_scope") or {}
    return SearchRequest(
        str(record["query"]),
        entity_types=tuple(record.get("entity_type_filters") or ()),
        content_scope=str(scope.get("content_scope", "all")),
        stat_context=str(scope.get("stat_context", "any")),
        limit=20,
    )


def _channel_report(
    retriever: Any,
    records: tuple[dict[str, Any], ...],
    *,
    k: int,
) -> dict[str, Any]:
    evaluations = []
    evidence_rows = 0
    total_rows = 0
    per_query: list[dict[str, Any]] = []
    by_stratum: dict[str, list[Any]] = {}
    for record in records:
        request = _request(record)
        candidates = retriever.retrieve(request)
        ranked = tuple(candidate.entity_id for candidate in candidates)
        row = evaluate_query(
            query_id=str(record["query_id"]),
            ranked_entity_ids=ranked,
            required_entity_ids=record.get("required_entity_ids", ()),
            acceptable_entity_ids=record.get("acceptable_entity_ids", ()),
            forbidden_entity_ids=record.get("forbidden_entity_ids", ()),
            k=k,
        )
        evaluations.append(row)
        by_stratum.setdefault(str(record.get("primary_stratum", "unclassified")), []).append(row)
        total_rows += len(candidates)
        evidence_rows += sum(bool(candidate.evidence_ids) for candidate in candidates)
        per_query.append(
            {
                "query_id": record["query_id"],
                "query": record["query"],
                "ranked_entity_ids": list(ranked),
                "required_entity_ids": list(record.get("required_entity_ids", ())),
                "forbidden_hits": row.forbidden_hits,
                "evidence_ids": [list(candidate.evidence_ids) for candidate in candidates],
            }
        )
    summary = macro_average(evaluations)
    positive = sum(row.reciprocal_rank is not None for row in evaluations)
    stratum_summary = {
        stratum: {
            "queries": len(rows),
            "recall_at_20": macro.recall_at_k,
            "precision_at_20": macro.precision_at_k,
            "mrr": macro.mean_reciprocal_rank,
            "forbidden_hits": macro.forbidden_hits,
        }
        for stratum, rows in sorted(by_stratum.items())
        for macro in (macro_average(rows),)
    }
    return {
        "queries": len(records),
        "positive_queries": positive,
        "recall_at_20": summary.recall_at_k,
        "precision_at_20": summary.precision_at_k,
        "mrr": summary.mean_reciprocal_rank,
        "forbidden_hits": summary.forbidden_hits,
        "evidence_coverage": (evidence_rows / total_rows) if total_rows else None,
        "by_stratum": stratum_summary,
        "per_query": per_query,
    }


def run_retriever_benchmark(
    *,
    output_root: Path | str = Path("artifacts/rag"),
    dev_path: Path | str = Path("evals/p1/dev.jsonl"),
    lexical_config_path: Path | str = Path("config/rag/lexical.toml"),
    ranking_config_path: Path | str = Path("config/rag/ranking.toml"),
    report_path: Path | str | None = None,
    build_id: str | None = None,
) -> dict[str, Any]:
    """Evaluate each route independently; no cross-channel merge is done."""

    output_root = Path(output_root).resolve()
    dev_path = Path(dev_path).resolve()
    records = _load_dev(dev_path)
    if not records:
        raise ValueError("dev evaluation set is empty")
    ranking = load_ranking_config(ranking_config_path)
    repository_context = (
        ReadOnlyRepository.open_manifest(
            output_root / build_id / "build-manifest.json"
        )
        if build_id is not None
        else ReadOnlyRepository.open_current(output_root)
    )
    with repository_context as repository:
        if build_id is not None and repository.build_id != build_id:
            raise ValueError("selected evaluation build does not match --build")
        retrievers = {
            "exact": ExactRetriever(repository, ranking_config=ranking),
            "structured": StructuredRetriever(repository, ranking_config=ranking),
            "bm25": BM25Retriever(repository, ranking_config=ranking, lexical_config_path=lexical_config_path),
        }
        channels = {
            name: _channel_report(retriever, records, k=20)
            for name, retriever in retrievers.items()
        }
        report = {
            "schema_version": 1,
            "report_version": "p1-retriever-benchmark-v1",
            "split": "dev",
            "evaluation": {
                "path": _display(dev_path),
                "sha256": _sha256(dev_path),
                "queries": len(records),
                "k": 20,
                "channel_independent": True,
            },
            "build": {
                "build_id": repository.build_id,
                "database_sha256": repository.manifest.get("database_sha256"),
                "database_path": _display(repository.database_path),
            },
            "configs": {
                "lexical_path": _display(Path(lexical_config_path)),
                "ranking_path": _display(ranking.path),
                "ranking_config_version": ranking.config_version,
                "ranking_config_sha256": ranking.sha256,
                "field_weights": ranking.as_dict(),
            },
            "machine": {
                "platform": platform.platform(),
                "python": platform.python_version(),
                "sqlite": sqlite3.sqlite_version,
                "processor": platform.processor(),
            },
            "channels": channels,
        }
    if report_path is None:
        report_path = output_root / report["build"]["build_id"] / "reports" / "retriever-benchmark.json"
    report_path = Path(report_path).resolve()
    report_path.parent.mkdir(parents=True, exist_ok=True)
    report_path.write_text(_canonical(report) + "\n", encoding="utf-8", newline="\n")
    return report


__all__ = ["run_retriever_benchmark"]
