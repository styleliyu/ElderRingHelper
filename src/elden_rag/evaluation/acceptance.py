"""Frozen P1 end-to-end acceptance, performance, and rebuild gate."""

from __future__ import annotations

from dataclasses import asdict
import hashlib
import json
import math
from pathlib import Path
import platform
import sqlite3
import tempfile
import time
from typing import Any, Iterable

from elden_rag import __version__
from elden_rag.application import SearchService
from elden_rag.application.search_service import ResultView, SearchResponse
from elden_rag.evaluation.metrics import evaluate_query, evidence_coverage, macro_average
from elden_rag.retrieval import SearchRequest
from elden_rag.storage import ReadOnlyRepository, build_sqlite


_ROOT = Path(__file__).resolve().parents[3]
_STATUS = {"ok": "results", "no_results": "empty", "ambiguous": "ambiguous"}
_CODE_INPUTS = (
    Path("src/elden_rag"),
    Path("config/rag"),
    Path("pyproject.toml"),
    Path("uv.lock"),
)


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


def _code_digest() -> tuple[str, list[dict[str, str]]]:
    files: list[Path] = []
    for entry in _CODE_INPUTS:
        path = _ROOT / entry
        if path.is_dir():
            suffixes = {".py"} if entry.name == "elden_rag" else {".toml"}
            files.extend(item for item in path.rglob("*") if item.is_file() and item.suffix in suffixes)
        elif path.is_file():
            files.append(path)
    records = [
        {"path": _display(path), "sha256": _sha256(path)}
        for path in sorted(files, key=lambda item: _display(item))
    ]
    digest = hashlib.sha256()
    for record in records:
        digest.update(record["path"].encode("utf-8"))
        digest.update(b"\0")
        digest.update(record["sha256"].encode("ascii"))
        digest.update(b"\n")
    return digest.hexdigest(), records


def load_frozen_acceptance(path: Path | str) -> tuple[dict[str, Any], ...]:
    """Load only the byte-frozen P1 acceptance split declared by its manifest."""

    suite = Path(path).resolve()
    manifest_path = _ROOT / "evals" / "p1" / "manifest.json"
    manifest = json.loads(manifest_path.read_text(encoding="utf-8"))
    declared = manifest["files"]["acceptance"]
    declared_path = (_ROOT / declared["path"]).resolve()
    if suite != declared_path or not declared.get("frozen"):
        raise ValueError("P1 acceptance requires the frozen suite declared in evals/p1/manifest.json")
    if _sha256(suite) != declared["sha256"]:
        raise ValueError("frozen P1 acceptance suite hash does not match its manifest")
    rows = tuple(json.loads(line) for line in suite.read_text(encoding="utf-8").splitlines() if line)
    if len(rows) != declared["records"] or any(row.get("split") != "acceptance" for row in rows):
        raise ValueError("frozen P1 acceptance suite record count or split is invalid")
    return rows


def request_from_record(record: dict[str, Any]) -> SearchRequest:
    scope = record.get("data_scope") or {}
    return SearchRequest(
        str(record["query"]),
        entity_types=tuple(record.get("entity_type_filters") or ()),
        content_scope=str(scope.get("content_scope", "all")),
        stat_context=str(scope.get("stat_context", "any")),
        limit=20,
        limit_per_group=20,
    )


def ranked_results(response: SearchResponse) -> tuple[ResultView, ...]:
    """Restore the global fused order hidden by display grouping."""

    return tuple(
        sorted(
            (result for group in response.groups for result in group.results),
            key=lambda result: (-result.score, result.entity_id),
        )
    )


def ranked_entity_ids(results: Iterable[ResultView]) -> tuple[str, ...]:
    """Unfold display variants at their representative's rank for entity recall."""

    values: list[str] = []
    for result in results:
        for entity_id in (result.entity_id, *(str(item["entity_id"]) for item in result.variants)):
            if entity_id not in values:
                values.append(entity_id)
    return tuple(values)


def _percentile(values: list[float], probability: float) -> float:
    if not values:
        raise ValueError("percentile requires values")
    ordered = sorted(values)
    return ordered[max(0, math.ceil(probability * len(ordered)) - 1)]


def _boundary_counts(
    repository: ReadOnlyRepository,
    record: dict[str, Any],
    results: tuple[ResultView, ...],
) -> dict[str, int]:
    pvp_contamination = 0
    content_scope_contamination = 0
    identity_form_cross_evidence = 0
    invalid_relationship_evidence = 0
    scope = record["data_scope"]
    observed_relationships: set[str] = set()
    for result in results:
        permitted_ids = {result.entity_id, *(str(item["entity_id"]) for item in result.variants)}
        if scope["content_scope"] in {"base", "dlc"}:
            for entity_id in permitted_ids:
                entity = repository.get_entity(entity_id)
                if entity is not None:
                    content_scope_contamination += int(
                        bool(entity.get("is_dlc")) != (scope["content_scope"] == "dlc")
                    )
        for evidence in result.evidence:
            raw = repository.get_evidence(evidence.evidence_id)
            if raw is None:
                continue
            if raw.get("evidence_type") == "stat":
                context = str(raw.get("context") or "")
                requested = scope["stat_context"]
                if (requested == "pvp" and context != "pvp") or (
                    requested != "pvp" and context == "pvp"
                ):
                    pvp_contamination += 1
            if raw.get("evidence_type") == "relation":
                observed_relationships.add(evidence.evidence_id)
                invalid_relationship_evidence += int(
                    repository.get_relation(evidence.evidence_id) is None
                )
            elif raw.get("evidence_type") == "chunk":
                linked = set(raw.get("entity_ids") or ())
                identity_form_cross_evidence += int(bool(linked) and linked.isdisjoint(permitted_ids))
            elif raw.get("entity_id"):
                identity_form_cross_evidence += int(str(raw["entity_id"]) not in permitted_ids)
    required_relationships = set(
        record["evidence_requirements"].get("required_relationship_ids") or ()
    )
    return {
        "pvp_contamination": pvp_contamination,
        "content_scope_contamination": content_scope_contamination,
        "identity_form_cross_evidence": identity_form_cross_evidence,
        "invalid_relationship_evidence": invalid_relationship_evidence,
        "missing_required_relationships": len(required_relationships - observed_relationships),
    }


def _verify_rebuilds(build_manifest: dict[str, Any], rag_build_dir: Path) -> dict[str, Any]:
    builds: list[dict[str, Any]] = []
    with tempfile.TemporaryDirectory(prefix="elden-rag-p1-rebuild-") as temporary:
        root = Path(temporary)
        for index in (1, 2):
            result = build_sqlite(
                p0_root=_ROOT / "data" / "p0",
                documents_path=_ROOT / "data" / "normalized" / "documents.jsonl",
                schema_path=_ROOT / "schemas" / "p0.schema.json",
                rag_build_dir=rag_build_dir,
                output_root=root / f"build-{index}",
                include_pvp=bool(build_manifest["options"].get("include_pvp")),
                lexical_config_path=_ROOT / "config" / "rag" / "lexical.toml",
            )
            builds.append(
                {
                    "build_id": result.build_id,
                    "manifest_sha256": result.manifest.manifest_sha256,
                    "database_sha256": result.manifest.database_sha256,
                    "counts": result.manifest.counts,
                }
            )
    logical_equal = all(
        value["build_id"] == build_manifest["build_id"]
        and value["manifest_sha256"] == build_manifest["manifest_sha256"]
        and value["counts"] == build_manifest["counts"]
        for value in builds
    ) and builds[0]["database_sha256"] == builds[1]["database_sha256"]
    return {"performed": True, "logical_equal": logical_equal, "builds": builds}


def run_p1_acceptance(
    *,
    output_root: Path | str = Path("artifacts/rag"),
    suite_path: Path | str = Path("evals/p1/acceptance.jsonl"),
    build_id: str,
    report_path: Path | str | None = None,
    verify_rebuild: bool = True,
) -> dict[str, Any]:
    """Run the gate against one explicit immutable build and write bound reports."""

    output_root = Path(output_root).resolve()
    suite_path = Path(suite_path).resolve()
    records = load_frozen_acceptance(suite_path)
    manifest_path = output_root / build_id / "build-manifest.json"
    build_manifest = json.loads(manifest_path.read_text(encoding="utf-8"))
    if build_manifest.get("build_id") != build_id:
        raise ValueError("selected evaluation build does not match --build")

    cold_start = time.perf_counter()
    with ReadOnlyRepository.open_manifest(manifest_path) as cold_repository:
        cold_service = SearchService(cold_repository)
        cold_service.search(request_from_record(records[0]))
    cold_ms = (time.perf_counter() - cold_start) * 1000

    evaluations_20 = []
    name_evaluations_5 = []
    per_query: list[dict[str, Any]] = []
    warm_ms: list[float] = []
    valid_evidence_rows = 0
    total_result_rows = 0
    boundaries = {
        "forbidden_hits": 0,
        "pvp_contamination": 0,
        "content_scope_contamination": 0,
        "identity_form_cross_evidence": 0,
        "invalid_relationship_evidence": 0,
        "missing_required_relationships": 0,
    }
    with ReadOnlyRepository.open_manifest(manifest_path) as repository:
        service = SearchService(repository)
        for record in records:
            service.search(request_from_record(record))
        for record in records:
            started = time.perf_counter()
            response = service.search(request_from_record(record))
            latency_ms = (time.perf_counter() - started) * 1000
            warm_ms.append(latency_ms)
            results = ranked_results(response)
            ids = ranked_entity_ids(results)
            evaluation_20 = evaluate_query(
                query_id=record["query_id"],
                ranked_entity_ids=ids,
                required_entity_ids=record["required_entity_ids"],
                acceptable_entity_ids=record["acceptable_entity_ids"],
                forbidden_entity_ids=record["forbidden_entity_ids"],
                k=20,
                expected_status=record["expected_status"],
                actual_status=_STATUS[response.status],
            )
            evaluations_20.append(evaluation_20)
            boundaries["forbidden_hits"] += evaluation_20.forbidden_hits
            query_boundaries = _boundary_counts(repository, record, results)
            for name, count in query_boundaries.items():
                boundaries[name] += count
            if record["primary_stratum"] == "exact_name_alias":
                name_evaluations_5.append(
                    evaluate_query(
                        query_id=record["query_id"],
                        ranked_entity_ids=ids,
                        required_entity_ids=record["required_entity_ids"],
                        acceptable_entity_ids=record["acceptable_entity_ids"],
                        forbidden_entity_ids=record["forbidden_entity_ids"],
                        k=5,
                    )
                )
            total_result_rows += len(results)
            valid_evidence_rows += sum(bool(result.evidence) for result in results)
            per_query.append(
                {
                    "query_id": record["query_id"],
                    "query": record["query"],
                    "primary_stratum": record["primary_stratum"],
                    "expected_status": record["expected_status"],
                    "actual_status": _STATUS[response.status],
                    "latency_ms": latency_ms,
                    "ranked_entity_ids": list(ids[:20]),
                    "evidence_ids": [
                        [evidence.evidence_id for evidence in result.evidence]
                        for result in results
                    ],
                    "metrics_at_20": asdict(evaluation_20),
                    "boundaries": query_boundaries,
                }
            )

    summary_20 = macro_average(evaluations_20)
    name_summary_5 = macro_average(name_evaluations_5)
    coverage = evidence_coverage(valid_evidence_rows, total_result_rows)
    performance = {
        "cold_first_query_ms": cold_ms,
        "warm_query_count": len(warm_ms),
        "warm_p50_ms": _percentile(warm_ms, 0.50),
        "warm_p95_ms": _percentile(warm_ms, 0.95),
        "warm_max_ms": max(warm_ms),
        "thresholds_ms": {"cold_first_query": 2000.0, "warm_p95": 500.0},
    }
    rebuild = (
        _verify_rebuilds(build_manifest, output_root / build_id)
        if verify_rebuild
        else {"performed": False, "logical_equal": None, "builds": []}
    )
    code_sha256, code_inputs = _code_digest()
    checks = {
        "name_recall_at_5": (name_summary_5.recall_at_k or 0.0) >= 0.95,
        "overall_recall_at_20": (summary_20.recall_at_k or 0.0) >= 0.90,
        "result_row_evidence_coverage": coverage == 1.0,
        "status_accuracy": summary_20.status_accuracy == 1.0,
        "boundaries": all(value == 0 for value in boundaries.values()),
        "warm_p95": performance["warm_p95_ms"] <= 500.0,
        "cold_first_query": cold_ms <= 2000.0,
        "rebuild_logically_equal": rebuild["logical_equal"] is True,
    }
    machine = {
        "platform": platform.platform(),
        "python": platform.python_version(),
        "sqlite": sqlite3.sqlite_version,
        "processor": platform.processor(),
    }
    report = {
        "schema_version": 1,
        "report_version": "p1-acceptance-v1",
        "gate_eligible": True,
        "gate": {"passed": all(checks.values()), "checks": checks},
        "evaluation": {
            "path": _display(suite_path),
            "sha256": _sha256(suite_path),
            "queries": len(records),
            "split": "acceptance",
        },
        "build": {
            "build_id": build_id,
            "manifest_path": _display(manifest_path),
            "manifest_sha256": build_manifest["manifest_sha256"],
            "database_sha256": build_manifest["database_sha256"],
        },
        "application": {
            "version": __version__,
            "code_sha256": code_sha256,
            "code_inputs": code_inputs,
        },
        "machine": machine,
        "metrics": {
            "name_at_5": asdict(name_summary_5),
            "overall_at_20": asdict(summary_20),
            "result_row_evidence_coverage": coverage,
            "valid_evidence_rows": valid_evidence_rows,
            "total_result_rows": total_result_rows,
        },
        "boundaries": boundaries,
        "performance": performance,
        "rebuild": rebuild,
        "per_query": per_query,
        "limitations": [
            "P1 is deterministic lexical/structured retrieval; it does not provide semantic vector recall.",
            "Display variants are folded for users and unfolded at the representative rank for entity-level metrics.",
            "Low-confidence textual co-occurrence remains separated from confirmed relation evidence.",
        ],
    }
    if report_path is None:
        report_path = output_root / build_id / "reports" / "p1-evaluation.json"
    report_path = Path(report_path).resolve()
    report_path.parent.mkdir(parents=True, exist_ok=True)
    report_path.write_text(_canonical(report) + "\n", encoding="utf-8", newline="\n")

    performance_path = report_path.with_name("p1-performance.json")
    performance_path.write_text(
        _canonical(
            {
                "schema_version": 1,
                "build_id": build_id,
                "machine": machine,
                **performance,
            }
        )
        + "\n",
        encoding="utf-8",
        newline="\n",
    )
    baseline = {
        "schema_version": 1,
        "baseline_version": "p1-frozen-v1",
        "build_id": build_id,
        "build_manifest_sha256": build_manifest["manifest_sha256"],
        "database_sha256": build_manifest["database_sha256"],
        "acceptance_sha256": _sha256(suite_path),
        "code_sha256": code_sha256,
        "evaluation_report": _display(report_path),
        "evaluation_report_sha256": _sha256(report_path),
        "gate_passed": report["gate"]["passed"],
    }
    report_path.with_name("p1-baseline.json").write_text(
        _canonical(baseline) + "\n", encoding="utf-8", newline="\n"
    )
    return report


__all__ = [
    "load_frozen_acceptance",
    "ranked_entity_ids",
    "ranked_results",
    "request_from_record",
    "run_p1_acceptance",
]
