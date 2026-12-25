"""Repeatable P8-P3 quality and latency gate for bounded fuzzy retrieval."""

from __future__ import annotations

import hashlib
import json
from pathlib import Path
import platform
import sqlite3
from statistics import median
from time import perf_counter
from typing import Any, Mapping
import tomllib

from elden_rag.retrieval.base import SearchRequest
from elden_rag.retrieval.exact import ExactRetriever
from elden_rag.retrieval.fuzzy import FuzzySearchConfig
from elden_rag.storage.repository import ReadOnlyRepository


_ROOT = Path(__file__).resolve().parents[3]


class FuzzyBenchmarkError(ValueError):
    """Raised when a development gate input is malformed or unsafe."""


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


def load_fuzzy_dev(path: Path | str) -> tuple[dict[str, Any], ...]:
    source = Path(path).resolve()
    rows: list[dict[str, Any]] = []
    with source.open("r", encoding="utf-8") as handle:
        for line_number, line in enumerate(handle, 1):
            if not line.strip():
                continue
            try:
                row = json.loads(line)
            except json.JSONDecodeError as exc:
                raise FuzzyBenchmarkError(
                    f"invalid fuzzy dev record {source}:{line_number}: {exc}"
                ) from exc
            if not isinstance(row, dict) or row.get("schema_version") != 1:
                raise FuzzyBenchmarkError("fuzzy dev records must use schema_version 1")
            if row.get("split") != "dev":
                raise FuzzyBenchmarkError("fuzzy benchmark accepts the dev split only")
            if row.get("case") not in {"exact", "typo", "negative"}:
                raise FuzzyBenchmarkError("fuzzy dev case must be exact, typo, or negative")
            if not str(row.get("query_id") or "").startswith("p8-p3-"):
                raise FuzzyBenchmarkError("fuzzy query IDs must use the p8-p3 prefix")
            if not str(row.get("query") or "").strip():
                raise FuzzyBenchmarkError("fuzzy dev query must be non-empty")
            expected = row.get("expected_entity_id")
            if row["case"] == "negative" and expected is not None:
                raise FuzzyBenchmarkError("negative fuzzy rows cannot declare an entity")
            if row["case"] != "negative" and not str(expected or ""):
                raise FuzzyBenchmarkError("positive fuzzy rows require an entity")
            rows.append(row)
    if not rows or {row["case"] for row in rows} != {"exact", "typo", "negative"}:
        raise FuzzyBenchmarkError("fuzzy dev set must contain exact, typo, and negative rows")
    return tuple(rows)


def load_fuzzy_gates(path: Path | str) -> dict[str, Any]:
    source = Path(path).resolve()
    try:
        raw = tomllib.loads(source.read_text(encoding="utf-8"))
    except (OSError, UnicodeError, tomllib.TOMLDecodeError) as exc:
        raise FuzzyBenchmarkError(f"invalid fuzzy gate config {source}: {exc}") from exc
    if raw.get("schema_version") != 1 or not str(raw.get("config_version") or ""):
        raise FuzzyBenchmarkError("fuzzy gate config requires schema and version")
    repetitions = raw.get("repetitions")
    if isinstance(repetitions, bool) or not isinstance(repetitions, int) or not 1 <= repetitions <= 50:
        raise FuzzyBenchmarkError("fuzzy gate repetitions must be 1..50")
    thresholds = raw.get("thresholds")
    required = {
        "exact_hit_rate_at_1_min",
        "typo_hit_rate_at_1_min",
        "false_positive_rate_max",
        "candidate_truncation_rate_max",
        "duplicate_result_count_max",
        "exact_regression_recall_at_20_min",
        "warm_p95_ms_max",
        "cold_first_fuzzy_ms_max",
    }
    if not isinstance(thresholds, dict) or set(thresholds) != required:
        raise FuzzyBenchmarkError("fuzzy gate thresholds are incomplete")
    for name, value in thresholds.items():
        if isinstance(value, bool) or not isinstance(value, (int, float)) or float(value) < 0:
            raise FuzzyBenchmarkError(f"invalid fuzzy gate threshold: {name}")
    return {
        "config_version": str(raw["config_version"]),
        "repetitions": repetitions,
        "thresholds": {name: float(value) for name, value in thresholds.items()},
        "path": source,
        "sha256": _sha256(source),
    }


def evaluate_fuzzy_gates(
    metrics: Mapping[str, Any], thresholds: Mapping[str, float]
) -> dict[str, Any]:
    checks = {
        "exact_hit_rate_at_1": float(metrics["exact_hit_rate_at_1"])
        >= thresholds["exact_hit_rate_at_1_min"],
        "typo_hit_rate_at_1": float(metrics["typo_hit_rate_at_1"])
        >= thresholds["typo_hit_rate_at_1_min"],
        "false_positive_rate": float(metrics["false_positive_rate"])
        <= thresholds["false_positive_rate_max"],
        "candidate_truncation_rate": float(metrics["candidate_truncation_rate"])
        <= thresholds["candidate_truncation_rate_max"],
        "duplicate_result_count": int(metrics["duplicate_result_count"])
        <= thresholds["duplicate_result_count_max"],
        "exact_regression_recall_at_20": float(metrics["exact_regression_recall_at_20"])
        >= thresholds["exact_regression_recall_at_20_min"],
        "warm_p95_ms": float(metrics["warm_p95_ms"]) <= thresholds["warm_p95_ms_max"],
        "cold_first_fuzzy_ms": float(metrics["cold_first_fuzzy_ms"])
        <= thresholds["cold_first_fuzzy_ms_max"],
    }
    return {"passed": all(checks.values()), "checks": checks, "thresholds": dict(thresholds)}


def _percentile(values: list[float], quantile: float) -> float:
    ordered = sorted(values)
    if not ordered:
        return 0.0
    return ordered[int(quantile * (len(ordered) - 1))]


def _load_p1_exact_rows(path: Path) -> tuple[dict[str, Any], ...]:
    rows: list[dict[str, Any]] = []
    with path.open("r", encoding="utf-8") as handle:
        for line in handle:
            if line.strip():
                row = json.loads(line)
                if row.get("split") == "dev" and row.get("primary_stratum") == "exact_name_alias":
                    rows.append(row)
    return tuple(rows)


def run_fuzzy_benchmark(
    *,
    output_root: Path | str = Path("artifacts/rag"),
    dev_path: Path | str = Path("evals/p8/p3-fuzzy-dev.jsonl"),
    p1_dev_path: Path | str = Path("evals/p1/dev.jsonl"),
    fuzzy_config_path: Path | str = Path("config/rag/fuzzy.toml"),
    gate_config_path: Path | str = Path("evals/p8/p3-fuzzy-gates.toml"),
    report_path: Path | str | None = None,
) -> dict[str, Any]:
    dev = Path(dev_path).resolve()
    p1_dev = Path(p1_dev_path).resolve()
    fuzzy_config = FuzzySearchConfig.from_toml(fuzzy_config_path)
    gate_config = load_fuzzy_gates(gate_config_path)
    rows = load_fuzzy_dev(dev)
    exact_regression_rows = _load_p1_exact_rows(p1_dev)
    if not exact_regression_rows:
        raise FuzzyBenchmarkError("P1 exact-name regression set is empty")

    with ReadOnlyRepository.open_current(output_root) as repository:
        retriever = ExactRetriever(
            repository,
            fuzzy_config=fuzzy_config,
            evidence_limit=0,
        )
        first_typo = next(row for row in rows if row["case"] == "typo")
        cold_started = perf_counter()
        retriever.retrieve(
            SearchRequest(
                str(first_typo["query"]),
                entity_types=tuple(first_typo.get("entity_type_filters") or ()),
                limit=20,
            )
        )
        cold_first_fuzzy_ms = (perf_counter() - cold_started) * 1000.0

        per_query: list[dict[str, Any]] = []
        warm_latencies: list[float] = []
        duplicate_result_count = 0
        truncated_queries = 0
        exact_hits = typo_hits = false_positives = 0
        counts = {"exact": 0, "typo": 0, "negative": 0}
        for row in rows:
            request = SearchRequest(
                str(row["query"]),
                entity_types=tuple(row.get("entity_type_filters") or ()),
                limit=20,
            )
            candidates = ()
            samples: list[float] = []
            diagnostics: dict[str, Any] = {}
            for _ in range(gate_config["repetitions"]):
                started = perf_counter()
                candidates = retriever.retrieve(request)
                samples.append((perf_counter() - started) * 1000.0)
                diagnostics = retriever.fuzzy_diagnostics
            warm_latencies.extend(samples)
            ranked = [candidate.entity_id for candidate in candidates]
            duplicate_result_count += len(ranked) - len(set(ranked))
            truncated_queries += int(bool(diagnostics.get("candidate_truncated")))
            case = str(row["case"])
            counts[case] += 1
            expected = row.get("expected_entity_id")
            hit = bool(expected and ranked and ranked[0] == expected)
            if case == "exact":
                exact_hits += int(hit and candidates[0].diagnostics.get("hit_channel") == "exact")
            elif case == "typo":
                typo_hits += int(hit and candidates[0].diagnostics.get("hit_channel") == "fuzzy")
            else:
                false_positives += int(bool(ranked))
            per_query.append(
                {
                    "query_id": row["query_id"],
                    "case": case,
                    "ranked_entity_ids": ranked,
                    "expected_entity_id": expected,
                    "hit_at_1": hit,
                    "hit_channel": (
                        candidates[0].diagnostics.get("hit_channel") if candidates else None
                    ),
                    "candidate_count": diagnostics.get("candidate_count", 0),
                    "candidate_truncated": bool(diagnostics.get("candidate_truncated")),
                    "latency_ms": {
                        "median": median(samples),
                        "max": max(samples),
                    },
                }
            )

        exact_regression_hits = 0
        for row in exact_regression_rows:
            scope = row.get("data_scope") or {}
            candidates = retriever.retrieve(
                SearchRequest(
                    str(row["query"]),
                    entity_types=tuple(row.get("entity_type_filters") or ()),
                    content_scope=str(scope.get("content_scope", "all")),
                    stat_context=str(scope.get("stat_context", "any")),
                    limit=20,
                )
            )
            required = set(str(value) for value in row.get("required_entity_ids", ()))
            ranked = {candidate.entity_id for candidate in candidates[:20]}
            exact_regression_hits += int(bool(required & ranked))

        metrics = {
            "exact_queries": counts["exact"],
            "typo_queries": counts["typo"],
            "negative_queries": counts["negative"],
            "exact_hit_rate_at_1": exact_hits / counts["exact"],
            "typo_hit_rate_at_1": typo_hits / counts["typo"],
            "false_positive_rate": false_positives / counts["negative"],
            "candidate_truncation_rate": truncated_queries / len(rows),
            "duplicate_result_count": duplicate_result_count,
            "exact_regression_recall_at_20": exact_regression_hits / len(exact_regression_rows),
            "cold_first_fuzzy_ms": cold_first_fuzzy_ms,
            "warm_median_ms": median(warm_latencies),
            "warm_p95_ms": _percentile(warm_latencies, 0.95),
            "warm_max_ms": max(warm_latencies),
        }
        gates = evaluate_fuzzy_gates(metrics, gate_config["thresholds"])
        report = {
            "schema_version": 1,
            "report_version": "p8-p3-fuzzy-benchmark-v1",
            "split": "dev",
            "build": {
                "build_id": repository.build_id,
                "database_sha256": repository.manifest.get("database_sha256"),
                "database_path": _display(repository.database_path),
            },
            "datasets": {
                "fuzzy_dev": {"path": _display(dev), "sha256": _sha256(dev), "records": len(rows)},
                "p1_exact_regression": {
                    "path": _display(p1_dev),
                    "sha256": _sha256(p1_dev),
                    "records": len(exact_regression_rows),
                },
            },
            "configs": {
                "fuzzy": {
                    "path": _display(fuzzy_config.path),
                    "version": fuzzy_config.config_version,
                    "sha256": fuzzy_config.sha256,
                },
                "gates": {
                    "path": _display(gate_config["path"]),
                    "version": gate_config["config_version"],
                    "sha256": gate_config["sha256"],
                    "repetitions": gate_config["repetitions"],
                },
            },
            "machine": {
                "platform": platform.platform(),
                "python": platform.python_version(),
                "sqlite": sqlite3.sqlite_version,
                "processor": platform.processor(),
            },
            "metrics": metrics,
            "gates": gates,
            "per_query": per_query,
        }
    target = (
        Path(report_path).resolve()
        if report_path is not None
        else Path(output_root).resolve()
        / str(report["build"]["build_id"])
        / "reports"
        / "p8-p3-fuzzy-benchmark.json"
    )
    target.parent.mkdir(parents=True, exist_ok=True)
    target.write_text(_canonical(report) + "\n", encoding="utf-8", newline="\n")
    return report


__all__ = [
    "FuzzyBenchmarkError",
    "evaluate_fuzzy_gates",
    "load_fuzzy_dev",
    "load_fuzzy_gates",
    "run_fuzzy_benchmark",
]
