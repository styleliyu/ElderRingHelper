"""Command-line entry point for the staged Elden RAG application."""

from __future__ import annotations

import argparse
import asyncio
import json
from pathlib import Path
import sys
from typing import TYPE_CHECKING, Sequence

from elden_rag import __version__
from elden_rag.answering.runtime import AnswerRuntime
from elden_rag.application import (
    FacadeErrorCode,
    KnowledgeFacade,
    KnowledgeFacadeError,
    SearchService,
)
from elden_rag.config import ConfigurationError, load_config, resolve_data_access
from elden_rag.domain.answer import AnswerRequest, EvidenceBundle, SearchRequestRef
from elden_rag.retrieval import SearchRequest, StructuredFilters
from elden_rag.retrieval.pagination import CursorError, CursorMismatch
from elden_rag.storage.repository import RepositoryVersionError

if TYPE_CHECKING:
    from fastapi import FastAPI


def _load_p24_samples(path: Path) -> list[dict[str, object]]:
    from elden_rag.evaluation.p24_warm_path import P24WarmPathError

    try:
        value = json.loads(path.read_text(encoding="utf-8"))
    except (OSError, UnicodeError, json.JSONDecodeError) as exc:
        raise P24WarmPathError(f"invalid P2.4 sample file: {path}") from exc
    if not isinstance(value, list) or any(not isinstance(item, dict) for item in value):
        raise P24WarmPathError("P2.4 sample file must contain a JSON array of objects")
    return [dict(item) for item in value]


def _load_p25_samples(path: Path) -> list[dict[str, object]]:
    from elden_rag.evaluation.p25_repair import P25RepairError

    try:
        value = json.loads(path.read_text(encoding="utf-8"))
    except (OSError, UnicodeError, json.JSONDecodeError) as exc:
        raise P25RepairError(f"invalid P2.5 sample file: {path}") from exc
    if not isinstance(value, list) or any(not isinstance(item, dict) for item in value):
        raise P25RepairError("P2.5 sample file must contain a JSON array of objects")
    return [dict(item) for item in value]


def _load_json_object(path: Path) -> dict[str, object]:
    try:
        value = json.loads(path.read_text(encoding="utf-8"))
    except (OSError, UnicodeError, json.JSONDecodeError) as exc:
        raise ValueError(f"invalid answer input file: {path}") from exc
    if not isinstance(value, dict):
        raise ValueError("answer input file must contain a JSON object")
    return dict(value)


def _bind_default_search_dataset(service: SearchService, args: argparse.Namespace) -> None:
    """Use the root API's dataset for cursors from the same default local index."""
    if getattr(service, "serving_dataset_id", None) is not None:
        return
    reader = getattr(service, "repository", None)
    if (reader is None or getattr(reader, "public_only", False)
            or getattr(reader, "_overlay_mode", False) or getattr(reader, "is_mod_guide", False)):
        return
    root = (args.project_root / "artifacts" / "rag").resolve()
    if (args.output_root.resolve() != root
            or getattr(reader, "manifest_path", None) != root / "current-manifest.json"):
        return
    manifest = reader.manifest
    if (manifest.get("dataset_id", "eldenring") == "eldenring"
            and manifest.get("active_build_id") == reader.build_id == manifest.get("build_id", reader.build_id)):
        service.serving_dataset_id = "eldenring"


def _answer_request_from_args(args: argparse.Namespace) -> AnswerRequest:
    input_path = getattr(args, "input_file", None)
    if input_path is not None:
        value = _load_json_object(input_path)
        if "bundle_id" in value and "evidence_bundle" not in value:
            value = {"evidence_bundle": value}
        return AnswerRequest.model_validate(value)

    bundle_path = getattr(args, "bundle", None)
    if bundle_path is not None:
        return AnswerRequest(
            evidence_bundle=EvidenceBundle.model_validate(_load_json_object(bundle_path))
        )

    query = getattr(args, "query", None)
    if query is None:
        raise ValueError("answer requires a query, --input, or --bundle")
    reference = SearchRequestRef(
        query=query,
        entity_types=tuple(getattr(args, "entity_type", ()) or ()),
        content_scope=args.content_scope,
        stat_context=args.stat_context,
        limit=args.limit,
        limit_per_group=args.limit_per_group,
        require_all_terms=args.require_all_terms,
        filters={
            key: value
            for key, value in {
                "theme": args.theme,
                "subtype": args.subtype,
                "relation": args.relation,
                "region": args.region,
                "location": args.location,
            }.items()
            if value is not None
        },
        cursor=args.cursor,
    )
    return AnswerRequest(
        search_request=reference,
        timeout_seconds=(
            args.timeout_seconds if args.timeout_seconds is not None else 30.0
        ),
        provider_id=args.provider_id,
    )


def build_parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(
        prog="elden-rag",
        description="Evidence-first local search for Elden Ring knowledge data.",
    )
    parser.add_argument("--version", action="version", version=f"%(prog)s {__version__}")

    subparsers = parser.add_subparsers(dest="command")
    from elden_rag.interfaces.answer_live_cli import add_answer_live_parsers
    add_answer_live_parsers(subparsers)
    from elden_rag.interfaces.feedback_cli import add_feedback_parser
    add_feedback_parser(subparsers)
    config_parser = subparsers.add_parser(
        "config", help="validate one explicit runtime configuration"
    )
    config_parser.add_argument("file", type=Path, help="TOML configuration file")
    config_parser.add_argument(
        "--resolve-data",
        action="store_true",
        help="also resolve the profile's declared data source",
    )
    config_parser.add_argument(
        "--project-root",
        type=Path,
        default=Path.cwd(),
        help="repository root used for public release manifests",
    )
    release_audit_parser = subparsers.add_parser(
        "audit-public-fixtures", help="offline audit of synthetic public test assets"
    )
    release_audit_parser.add_argument(
        "--project-root", type=Path, default=Path.cwd()
    )
    release_audit_parser.add_argument("--report", type=Path, default=None)
    final_audit_parser = subparsers.add_parser(
        "audit-final", help="run the frozen P3 acceptance and aggregate the final P1-P3 audit"
    )
    final_audit_parser.add_argument(
        "--project-root", type=Path, default=Path.cwd()
    )
    final_audit_parser.add_argument("--report", type=Path, default=None)
    final_audit_parser.add_argument("--p3-report", type=Path, default=None)
    build_parser = subparsers.add_parser(
        "build", help="build and atomically publish one offline SQLite projection"
    )
    build_parser.add_argument("--p0-root", type=Path, default=Path("data/p0"))
    build_parser.add_argument(
        "--documents", type=Path, default=Path("data/normalized/documents.jsonl")
    )
    build_parser.add_argument(
        "--schema", type=Path, default=Path("schemas/p0.schema.json")
    )
    build_parser.add_argument(
        "--rag-build-dir", type=Path, default=Path("artifacts/rag/p1-4529453fc01e697b")
    )
    build_parser.add_argument("--output-root", type=Path, default=Path("artifacts/rag"))
    build_parser.add_argument(
        "--include-pvp", action="store_true", help="opt in to P0 PvP numeric records"
    )
    build_parser.add_argument(
        "--lexical-config",
        type=Path,
        default=Path("config/rag/lexical.toml"),
        help="versioned FTS5 tokenizer configuration",
    )
    detail_build_parser = subparsers.add_parser(
        "build-detail-v2",
        help="build, gate and atomically publish the complete schema-v2 detail projection",
    )
    detail_build_parser.add_argument("--p0-root", type=Path, default=Path("data/p0"))
    detail_build_parser.add_argument(
        "--documents", type=Path, default=Path("data/normalized/documents.jsonl")
    )
    detail_build_parser.add_argument(
        "--schema", type=Path, default=Path("schemas/p0.schema.json")
    )
    detail_build_parser.add_argument(
        "--rag-build-dir",
        type=Path,
        default=Path("artifacts/rag/p1-4529453fc01e697b"),
    )
    detail_build_parser.add_argument(
        "--output-root", type=Path, default=Path("artifacts/detail-v2")
    )
    detail_build_parser.add_argument(
        "--param-root",
        type=Path,
        default=Path("data/sources/eldenring-local-params"),
    )
    detail_build_parser.add_argument(
        "--source-manifest",
        type=Path,
        default=Path("data/sources/detail-structured/source_manifest.json"),
    )
    detail_build_parser.add_argument(
        "--quest-root",
        type=Path,
        default=None,
        help="optional P3 quest projection directory (questlines/stages/transitions JSONL)",
    )
    detail_build_parser.add_argument("--include-pvp", action="store_true")
    detail_audit_parser = subparsers.add_parser(
        "audit-detail-v2", help="run the schema-v2 migration and public-release gate"
    )
    detail_audit_parser.add_argument(
        "--output-root", type=Path, default=Path("artifacts/detail-v2")
    )
    detail_audit_parser.add_argument("--build", dest="build_id", default=None)
    detail_audit_parser.add_argument("--project-root", type=Path, default=Path.cwd())
    detail_audit_parser.add_argument("--report", type=Path, default=None)
    detail_activate_parser = subparsers.add_parser(
        "activate-detail-v2", help="validate and atomically select an immutable schema-v2 build"
    )
    detail_activate_parser.add_argument("--build", dest="build_id", required=True)
    detail_activate_parser.add_argument(
        "--output-root", type=Path, default=Path("artifacts/detail-v2")
    )
    p22_vector_parser = subparsers.add_parser(
        "build-vector-p2-2",
        aliases=("build-vector-p22",),
        help="build and verify the plan-bound P2.2 NumPy vector sidecar",
    )
    p22_vector_parser.add_argument(
        "--build", dest="build_id", default="p1-4529453fc01e697b"
    )
    p22_vector_parser.add_argument(
        "--plan", type=Path, default=Path("evals/p2_2/experiment-plan.yaml")
    )
    p22_vector_parser.add_argument(
        "--source-manifest", type=Path, default=None,
        help="verified prior NumPy projection; defaults to the frozen P2.1 sidecar",
    )
    p22_vector_parser.add_argument(
        "--manifest", type=Path, default=None,
        help="P2.2 output manifest path under the selected build",
    )
    p22_vector_parser.add_argument(
        "--output-root", type=Path, default=Path("artifacts/rag")
    )
    player_parser = subparsers.add_parser(
        "benchmark-player", help="replay local P10 development cases without model calls"
    )
    player_parser.add_argument("--cases", type=Path, required=True)
    player_parser.add_argument("--run-id", required=True)
    player_parser.add_argument("--report-root", type=Path, default=Path("artifacts/rag/p10/baselines"))
    player_parser.add_argument("--config", type=Path, default=Path("config/rag/local-full.toml"))
    player_parser.add_argument("--output-root", type=Path, default=Path("artifacts/rag"))
    player_parser.add_argument("--project-root", type=Path, default=Path.cwd())
    benchmark_parser = subparsers.add_parser(
        "benchmark-fts", help="benchmark the three P1 FTS5 candidates on the dev set"
    )
    benchmark_parser.add_argument("--output-root", type=Path, default=Path("artifacts/rag"))
    benchmark_parser.add_argument("--dev", type=Path, default=Path("evals/p1/dev.jsonl"))
    benchmark_parser.add_argument(
        "--lexical-config", type=Path, default=Path("config/rag/lexical.toml")
    )
    benchmark_parser.add_argument("--report", type=Path, default=None)
    retrieval_benchmark_parser = subparsers.add_parser(
        "benchmark-retrieval", help="evaluate exact, structured and BM25 channels on the dev set"
    )
    retrieval_benchmark_parser.add_argument("--output-root", type=Path, default=Path("artifacts/rag"))
    retrieval_benchmark_parser.add_argument("--dev", type=Path, default=Path("evals/p1/dev.jsonl"))
    retrieval_benchmark_parser.add_argument(
        "--lexical-config", type=Path, default=Path("config/rag/lexical.toml")
    )
    retrieval_benchmark_parser.add_argument(
        "--ranking-config", type=Path, default=Path("config/rag/ranking.toml")
    )
    retrieval_benchmark_parser.add_argument("--report", type=Path, default=None)
    fuzzy_benchmark_parser = subparsers.add_parser(
        "benchmark-fuzzy",
        help="gate bounded fuzzy name retrieval on the P8-P3 dev set",
    )
    fuzzy_benchmark_parser.add_argument(
        "--output-root", type=Path, default=Path("artifacts/rag")
    )
    fuzzy_benchmark_parser.add_argument(
        "--dev", type=Path, default=Path("evals/p8/p3-fuzzy-dev.jsonl")
    )
    fuzzy_benchmark_parser.add_argument(
        "--p1-dev", type=Path, default=Path("evals/p1/dev.jsonl")
    )
    fuzzy_benchmark_parser.add_argument(
        "--fuzzy-config", type=Path, default=Path("config/rag/fuzzy.toml")
    )
    fuzzy_benchmark_parser.add_argument(
        "--gates", type=Path, default=Path("evals/p8/p3-fuzzy-gates.toml")
    )
    fuzzy_benchmark_parser.add_argument("--report", type=Path, default=None)

    hybrid_benchmark_parser = subparsers.add_parser(
        "benchmark-hybrid",
        help="compare or gate the optional P2 Hybrid rank fusion",
    )
    hybrid_benchmark_parser.add_argument(
        "--split", choices=("dev", "acceptance"), default="dev"
    )
    hybrid_benchmark_parser.add_argument(
        "--config", type=Path, default=Path("config/rag/hybrid.toml")
    )
    hybrid_benchmark_parser.add_argument(
        "--selection-report",
        type=Path,
        default=None,
        help="locked P2 dev report required by the acceptance gate",
    )
    hybrid_benchmark_parser.add_argument(
        "--model-cache-dir", type=Path, default=None
    )
    hybrid_benchmark_parser.add_argument(
        "--output-root", type=Path, default=Path("artifacts/rag")
    )
    hybrid_benchmark_parser.add_argument("--report", type=Path, default=None)

    p21_parser = subparsers.add_parser(
        "benchmark-hybrid-p2-1",
        aliases=("benchmark-p2-1",),
        help="compare or gate the P2.1 protected-admission Hybrid path",
    )
    p21_parser.add_argument("--split", choices=("dev", "acceptance"), default="dev")
    p21_parser.add_argument("--plan", type=Path, default=Path("evals/p2_1/experiment-plan.yaml"))
    p21_parser.add_argument("--config", type=Path, default=Path("config/rag/hybrid-p2_1.toml"))
    p21_parser.add_argument("--numpy-manifest", type=Path, default=None)
    p21_parser.add_argument("--qdrant-manifest", type=Path, default=None)
    p21_parser.add_argument("--vector-manifest", type=Path, default=None)
    p21_parser.add_argument("--selection-report", type=Path, default=None)
    p21_parser.add_argument("--model-cache-dir", type=Path, default=None)
    p21_parser.add_argument("--output-root", type=Path, default=Path("artifacts/rag"))
    p21_parser.add_argument("--report", type=Path, default=None)
    p21_parser.add_argument("--receipt", type=Path, default=None)

    p22_parser = subparsers.add_parser(
        "benchmark-hybrid-p2-2",
        aliases=("benchmark-p2-2", "benchmark-p22"),
        help="compare or gate the P2.2 hard-anchor competitive Hybrid recovery path",
    )
    p22_parser.add_argument("--split", choices=("dev", "acceptance"), default="dev")
    p22_parser.add_argument("--plan", type=Path, default=Path("evals/p2_2/experiment-plan.yaml"))
    p22_parser.add_argument("--config", type=Path, default=Path("config/rag/hybrid-p2_2.toml"))
    p22_parser.add_argument("--vector-manifest", type=Path, default=None)
    p22_parser.add_argument("--selection-report", type=Path, default=None)
    p22_parser.add_argument("--acceptance-path", type=Path, default=None)
    p22_parser.add_argument("--acceptance-sha256", default=None)
    p22_parser.add_argument("--acceptance-schema-sha256", default=None)
    p22_parser.add_argument("--acceptance-records", type=int, default=None)
    p22_parser.add_argument("--model-cache-dir", type=Path, default=None)
    p22_parser.add_argument("--output-root", type=Path, default=Path("artifacts/rag"))
    p22_parser.add_argument("--report", type=Path, default=None)
    p22_parser.add_argument("--receipt", type=Path, default=None)

    p23_probe_parser = subparsers.add_parser(
        "probe-hybrid-p2-3",
        aliases=("probe-p2-3", "probe-p23"),
        help="run only the P2.3 four-query correctness and ONNX cold feasibility gates",
    )
    p23_probe_parser.add_argument(
        "--plan", type=Path, default=Path("evals/p2_3/experiment-plan.yaml")
    )
    p23_probe_parser.add_argument(
        "--config", type=Path, default=Path("config/rag/hybrid-p2_3.toml")
    )
    p23_probe_parser.add_argument(
        "--vector-manifest",
        type=Path,
        default=Path(
            "artifacts/rag/p1-4529453fc01e697b/p2_2/"
            "numpy_mmap_sidecar/vector-manifest.json"
        ),
    )
    p23_probe_parser.add_argument("--runtime-manifest", type=Path, required=True)
    p23_probe_parser.add_argument("--model-cache-dir", type=Path, required=True)
    p23_probe_parser.add_argument(
        "--output-root", type=Path, default=Path("artifacts/rag")
    )
    p23_probe_parser.add_argument("--report", type=Path, default=None)

    p23_dev_parser = subparsers.add_parser(
        "benchmark-hybrid-p2-3",
        aliases=("benchmark-p2-3", "benchmark-p23"),
        help="run the one fixed P2.3 full dev gate after a passing feasibility report",
    )
    p23_dev_parser.add_argument(
        "--feasibility-report", type=Path, required=True
    )
    p23_dev_parser.add_argument(
        "--plan", type=Path, default=Path("evals/p2_3/experiment-plan.yaml")
    )
    p23_dev_parser.add_argument(
        "--config", type=Path, default=Path("config/rag/hybrid-p2_3.toml")
    )
    p23_dev_parser.add_argument(
        "--vector-manifest",
        type=Path,
        default=Path(
            "artifacts/rag/p1-4529453fc01e697b/p2_2/"
            "numpy_mmap_sidecar/vector-manifest.json"
        ),
    )
    p23_dev_parser.add_argument("--runtime-manifest", type=Path, required=True)
    p23_dev_parser.add_argument(
        "--output-root", type=Path, default=Path("artifacts/rag")
    )
    p23_dev_parser.add_argument("--report", type=Path, default=None)

    p24_probe_parser = subparsers.add_parser(
        "probe-hybrid-p2-4",
        aliases=("probe-p2-4", "probe-p24"),
        help="run the P2.4 stage-timing and repeated-evidence diagnostic only",
    )
    p24_probe_parser.add_argument(
        "--plan", type=Path, default=Path("evals/p2_4/experiment-plan.yaml")
    )
    p24_probe_parser.add_argument(
        "--config", type=Path, default=Path("config/rag/hybrid-p2_4.toml")
    )
    p24_probe_parser.add_argument(
        "--vector-manifest",
        type=Path,
        default=Path(
            "artifacts/rag/p1-4529453fc01e697b/p2_2/"
            "numpy_mmap_sidecar/vector-manifest.json"
        ),
    )
    p24_probe_parser.add_argument("--runtime-manifest", type=Path, required=True)
    p24_probe_parser.add_argument("--model-cache-dir", type=Path, required=True)
    p24_probe_parser.add_argument("--output-root", type=Path, default=Path("artifacts/rag"))
    p24_probe_parser.add_argument("--report", type=Path, default=None)

    p24_dev_parser = subparsers.add_parser(
        "benchmark-hybrid-p2-4",
        aliases=("benchmark-p2-4", "benchmark-p24"),
        help="run the one fixed P2.4 full dev gate after a passing F1 diagnostic",
    )
    p24_dev_parser.add_argument("--f1-report", type=Path, required=True)
    p24_dev_parser.add_argument(
        "--plan", type=Path, default=Path("evals/p2_4/experiment-plan.yaml")
    )
    p24_dev_parser.add_argument(
        "--config", type=Path, default=Path("config/rag/hybrid-p2_4.toml")
    )
    p24_dev_parser.add_argument(
        "--vector-manifest",
        type=Path,
        default=Path(
            "artifacts/rag/p1-4529453fc01e697b/p2_2/"
            "numpy_mmap_sidecar/vector-manifest.json"
        ),
    )
    p24_dev_parser.add_argument("--runtime-manifest", type=Path, required=True)
    p24_dev_parser.add_argument("--model-cache-dir", type=Path, required=True)
    p24_dev_parser.add_argument("--output-root", type=Path, default=Path("artifacts/rag"))
    p24_dev_parser.add_argument("--report", type=Path, default=None)

    p24_perf_parser = subparsers.add_parser(
        "benchmark-hybrid-p2-4-performance",
        aliases=("benchmark-p2-4-performance", "benchmark-p24-performance"),
        help="run the fixed three-warm/five-cold P2.4 performance gate",
    )
    p24_perf_parser.add_argument("--dev-report", type=Path, required=True)
    p24_perf_parser.add_argument(
        "--plan", type=Path, default=Path("evals/p2_4/experiment-plan.yaml")
    )
    p24_perf_parser.add_argument(
        "--config", type=Path, default=Path("config/rag/hybrid-p2_4.toml")
    )
    p24_perf_parser.add_argument(
        "--vector-manifest",
        type=Path,
        default=Path(
            "artifacts/rag/p1-4529453fc01e697b/p2_2/"
            "numpy_mmap_sidecar/vector-manifest.json"
        ),
    )
    p24_perf_parser.add_argument("--runtime-manifest", type=Path, required=True)
    p24_perf_parser.add_argument("--model-cache-dir", type=Path, required=True)
    p24_perf_parser.add_argument("--warm-samples", type=Path, default=None)
    p24_perf_parser.add_argument("--cold-samples", type=Path, default=None)
    p24_perf_parser.add_argument("--output-root", type=Path, default=Path("artifacts/rag"))
    p24_perf_parser.add_argument("--report", type=Path, default=None)

    p25_dev_parser = subparsers.add_parser(
        "benchmark-hybrid-p2-5",
        aliases=("benchmark-p2-5", "benchmark-p25"),
        help="run the fixed P2.5 hybrid repair dev and P1 non-regression gates",
    )
    p25_dev_parser.add_argument(
        "--plan", type=Path, default=Path("evals/p2_5/experiment-plan.yaml")
    )
    p25_dev_parser.add_argument(
        "--config", type=Path, default=Path("config/rag/hybrid-p2_5.toml")
    )
    p25_dev_parser.add_argument(
        "--vector-manifest",
        type=Path,
        default=Path(
            "artifacts/rag/p1-4529453fc01e697b/"
            "p2_2/numpy_mmap_sidecar/vector-manifest.json"
        ),
    )
    p25_dev_parser.add_argument("--runtime-manifest", type=Path, required=True)
    p25_dev_parser.add_argument("--model-cache-dir", type=Path, default=None)
    p25_dev_parser.add_argument("--output-root", type=Path, default=Path("artifacts/rag"))
    p25_dev_parser.add_argument("--report", type=Path, default=None)

    p25_perf_parser = subparsers.add_parser(
        "benchmark-hybrid-p2-5-performance",
        aliases=("benchmark-p2-5-performance", "benchmark-p25-performance"),
        help="run the fixed three-warm/five-cold P2.5 performance gate",
    )
    p25_perf_parser.add_argument("--dev-report", type=Path, required=True)
    p25_perf_parser.add_argument(
        "--plan", type=Path, default=Path("evals/p2_5/experiment-plan.yaml")
    )
    p25_perf_parser.add_argument(
        "--config", type=Path, default=Path("config/rag/hybrid-p2_5.toml")
    )
    p25_perf_parser.add_argument(
        "--vector-manifest",
        type=Path,
        default=Path(
            "artifacts/rag/p1-4529453fc01e697b/"
            "p2_2/numpy_mmap_sidecar/vector-manifest.json"
        ),
    )
    p25_perf_parser.add_argument("--runtime-manifest", type=Path, required=True)
    p25_perf_parser.add_argument("--model-cache-dir", type=Path, default=None)
    p25_perf_parser.add_argument("--warm-samples", type=Path, default=None)
    p25_perf_parser.add_argument("--cold-samples", type=Path, default=None)
    p25_perf_parser.add_argument("--output-root", type=Path, default=Path("artifacts/rag"))
    p25_perf_parser.add_argument("--report", type=Path, default=None)

    p25_acceptance_parser = subparsers.add_parser(
        "benchmark-hybrid-p2-5-acceptance",
        aliases=("benchmark-p2-5-acceptance", "benchmark-p25-acceptance"),
        help="execute one explicitly supplied independent external P2.5 sealed acceptance",
    )
    p25_acceptance_parser.add_argument("--dev-report", type=Path, required=True)
    p25_acceptance_parser.add_argument("--performance-report", type=Path, required=True)
    p25_acceptance_parser.add_argument("--acceptance-path", type=Path, required=True)
    p25_acceptance_parser.add_argument("--acceptance-sha256", required=True)
    p25_acceptance_parser.add_argument("--acceptance-schema-sha256", required=True)
    p25_acceptance_parser.add_argument("--acceptance-records", type=int, required=True)
    p25_acceptance_parser.add_argument(
        "--plan", type=Path, default=Path("evals/p2_5/experiment-plan.yaml")
    )
    p25_acceptance_parser.add_argument(
        "--config", type=Path, default=Path("config/rag/hybrid-p2_5.toml")
    )
    p25_acceptance_parser.add_argument(
        "--vector-manifest",
        type=Path,
        default=Path(
            "artifacts/rag/p1-4529453fc01e697b/"
            "p2_2/numpy_mmap_sidecar/vector-manifest.json"
        ),
    )
    p25_acceptance_parser.add_argument("--runtime-manifest", type=Path, required=True)
    p25_acceptance_parser.add_argument("--model-cache-dir", type=Path, default=None)
    p25_acceptance_parser.add_argument("--output-root", type=Path, default=Path("artifacts/rag"))
    p25_acceptance_parser.add_argument("--report", type=Path, default=None)
    p25_acceptance_parser.add_argument("--receipt", type=Path, default=None)


    freeze_p2_parser = subparsers.add_parser(
        "freeze-p2",
        help="freeze the evidence-backed P2 exit profile without rerunning acceptance",
    )
    freeze_p2_parser.add_argument(
        "--project-root", type=Path, default=Path.cwd()
    )
    freeze_p2_parser.add_argument(
        "--output-root", type=Path, default=Path("artifacts/rag")
    )
    freeze_p21_parser = subparsers.add_parser(
        "freeze-p2-1",
        aliases=("freeze-p21",),
        help="freeze the P2.1 dev-gate outcome without opening acceptance",
    )
    freeze_p21_parser.add_argument("--project-root", type=Path, default=Path.cwd())
    freeze_p21_parser.add_argument(
        "--output-root", type=Path, default=Path("artifacts/rag")
    )
    freeze_p21_parser.add_argument("--dev-report", type=Path, default=None)
    freeze_p21_parser.add_argument("--report", type=Path, default=None)
    freeze_p21_parser.add_argument("--manifest", type=Path, default=None)
    freeze_p22_parser = subparsers.add_parser(
        "freeze-p2-2",
        aliases=("freeze-p22",),
        help="freeze the P2.2 dev-gate outcome without opening external acceptance",
    )
    freeze_p22_parser.add_argument("--project-root", type=Path, default=Path.cwd())
    freeze_p22_parser.add_argument("--output-root", type=Path, default=Path("artifacts/rag"))
    freeze_p22_parser.add_argument("--dev-report", type=Path, default=None)
    freeze_p22_parser.add_argument("--report", type=Path, default=None)
    freeze_p22_parser.add_argument("--manifest", type=Path, default=None)
    audit_p2_parser = subparsers.add_parser(
        "audit-p2-evidence",
        help="audit saved P2 rows against evidence contracts without rerunning retrieval",
    )
    audit_p2_parser.add_argument("--project-root", type=Path, default=Path.cwd())
    audit_p2_parser.add_argument(
        "--output-root", type=Path, default=Path("artifacts/rag")
    )
    audit_p2_parser.add_argument("--report", type=Path, default=None)

    evaluate_parser = subparsers.add_parser(
        "evaluate", help="evaluate one explicitly selected immutable build"
    )
    evaluate_parser.add_argument("--output-root", type=Path, default=Path("artifacts/rag"))
    evaluate_parser.add_argument(
        "--suite",
        "--dev",
        dest="dev",
        type=Path,
        default=Path("evals/p1/dev.jsonl"),
    )
    evaluate_parser.add_argument(
        "--build", dest="build_id", required=True, help="explicit immutable build ID"
    )
    evaluate_parser.add_argument("--report", type=Path, default=None)
    evaluate_parser.add_argument(
        "--skip-rebuild-check",
        action="store_true",
        help=argparse.SUPPRESS,
    )

    search_parser = subparsers.add_parser(
        "search", help="search one validated build and emit the versioned JSON response"
    )
    search_parser.add_argument("query")
    search_parser.add_argument("--output-root", type=Path, default=Path("artifacts/rag"))
    search_parser.add_argument("--config", type=Path, default=None)
    search_parser.add_argument("--project-root", type=Path, default=Path.cwd())
    search_parser.add_argument("--entity-type", action="append", default=[])
    search_parser.add_argument("--content-scope", choices=("all", "base", "dlc"), default="all")
    search_parser.add_argument(
        "--stat-context",
        choices=("any", "default_pve", "shared", "pve", "pvp"),
        default="any",
    )
    search_parser.add_argument("--limit", type=int, default=20)
    search_parser.add_argument("--limit-per-group", type=int, default=10)
    search_parser.add_argument("--cursor", default=None)
    search_parser.add_argument("--theme", default=None)
    search_parser.add_argument("--subtype", default=None)
    search_parser.add_argument("--relation", default=None)
    search_parser.add_argument("--region", default=None)
    search_parser.add_argument("--location", default=None)
    search_parser.add_argument("--require-all-terms", action="store_true")

    entity_parser = subparsers.add_parser(
        "entity", help="show one entity from the validated build"
    )
    entity_parser.add_argument("entity_id")
    entity_parser.add_argument("--output-root", type=Path, default=Path("artifacts/rag"))
    entity_parser.add_argument("--config", type=Path, default=None)
    entity_parser.add_argument("--project-root", type=Path, default=Path.cwd())

    answer_parser = subparsers.add_parser(
        "answer", help="answer one query from the shared retrieval and answer runtime"
    )
    answer_parser.add_argument("query", nargs="?", help="natural-language query")
    answer_parser.add_argument(
        "--input",
        "--request",
        dest="input_file",
        type=Path,
        default=None,
        help="JSON AnswerRequest or EvidenceBundle file",
    )
    answer_parser.add_argument(
        "--bundle",
        type=Path,
        default=None,
        help="JSON EvidenceBundle file (alternative to a query)",
    )
    answer_parser.add_argument("--output-root", type=Path, default=Path("artifacts/rag"))
    answer_parser.add_argument("--config", type=Path, default=None)
    answer_parser.add_argument("--project-root", type=Path, default=Path.cwd())
    answer_parser.add_argument("--entity-type", action="append", default=[])
    answer_parser.add_argument("--content-scope", choices=("all", "base", "dlc"), default="all")
    answer_parser.add_argument(
        "--stat-context",
        choices=("any", "default_pve", "shared", "pve", "pvp"),
        default="any",
    )
    answer_parser.add_argument("--limit", type=int, default=20)
    answer_parser.add_argument("--limit-per-group", type=int, default=10)
    answer_parser.add_argument("--require-all-terms", action="store_true")
    answer_parser.add_argument("--cursor", default=None)
    answer_parser.add_argument("--theme", default=None)
    answer_parser.add_argument("--subtype", default=None)
    answer_parser.add_argument("--relation", default=None)
    answer_parser.add_argument("--region", default=None)
    answer_parser.add_argument("--location", default=None)
    answer_parser.add_argument("--provider-id", default=None)
    answer_parser.add_argument("--timeout-seconds", type=float, default=None)
    answer_parser.add_argument("--max-retries", type=int, default=None)
    answer_parser.add_argument("--retry-backoff-seconds", type=float, default=None)

    diagnostics_parser = subparsers.add_parser(
        "diagnostics",
        aliases=("diagnose",),
        help="inspect safe retrieval/answer runtime diagnostics",
    )
    diagnostics_parser.add_argument("--output-root", type=Path, default=Path("artifacts/rag"))
    diagnostics_parser.add_argument("--config", type=Path, default=None)
    diagnostics_parser.add_argument("--project-root", type=Path, default=Path.cwd())

    serve_parser = subparsers.add_parser(
        "serve", help="serve the shared SearchService through FastAPI"
    )
    serve_parser.add_argument("--output-root", type=Path, default=Path("artifacts/rag"))
    serve_parser.add_argument("--config", type=Path, default=None)
    serve_parser.add_argument("--project-root", type=Path, default=Path.cwd())
    serve_parser.add_argument("--host", default="127.0.0.1")
    serve_parser.add_argument("--port", type=int, default=8000)

    mcp_stdio_parser = subparsers.add_parser(
        "mcp-stdio",
        help="run the read-only MCP server over stdio",
    )
    mcp_stdio_parser.add_argument(
        "--output-root", type=Path, default=Path("artifacts/rag")
    )
    mcp_stdio_parser.add_argument("--config", type=Path, default=None)
    mcp_stdio_parser.add_argument("--project-root", type=Path, default=Path.cwd())
    return parser


async def _serve_stdio(app: FastAPI) -> int:
    # The HTTP transport is disabled, but the application still owns its
    # catalogue, child databases, comparison store and search readers.
    async with app.router.lifespan_context(app):
        if not app.state.mcp_stdio_enabled or app.state.mcp_server is None:
            print("mcp stdio error: stdio transport is disabled", file=sys.stderr)
            return 2
        if app.state.search_service is None:
            print("mcp stdio error: search index is not ready", file=sys.stderr)
            return 2
        await app.state.mcp_server.run_stdio_async()
    return 0


def main(argv: Sequence[str] | None = None) -> int:
    parser = build_parser()
    from elden_rag.interfaces.feedback_cli import normalize_feedback_argv
    args = parser.parse_args(normalize_feedback_argv(list(sys.argv[1:] if argv is None else argv)))

    if args.command is None:
        parser.print_help()
        return 0

    if args.command in {"benchmark-answer-live", "review-answer-run"}:
        from elden_rag.interfaces.answer_live_cli import run_answer_live_command
        return run_answer_live_command(args)

    if args.command == "feedback":
        from elden_rag.interfaces.feedback_cli import run_feedback_command
        return run_feedback_command(args)

    if args.command == "benchmark-player":
        from elden_rag.evaluation.player_benchmark import run_player_benchmark

        try:
            report = run_player_benchmark(
                cases_path=args.cases, report_root=args.report_root, run_id=args.run_id,
                config_path=args.config, output_root=args.output_root,
                project_root=args.project_root,
            )
        except (ValueError, OSError, RuntimeError):
            print("player benchmark rejected: check local inputs, versions and unused run ID", file=sys.stderr)
            return 2
        print(json.dumps(report["metrics"], ensure_ascii=False))
        return 0 if all(row["status"] in {"replayed", "feature_request_not_trial", "manual_journey_pending"} for row in report["results"]) else 1

    if args.command == "build-detail-v2":
        from elden_rag.storage import BuildIntegrityError, build_crafting_sqlite

        try:
            result = build_crafting_sqlite(
                p0_root=args.p0_root,
                documents_path=args.documents,
                schema_path=args.schema,
                rag_build_dir=args.rag_build_dir,
                output_root=args.output_root,
                param_root=args.param_root,
                source_manifest_path=args.source_manifest,
                quest_root=args.quest_root,
                include_pvp=args.include_pvp,
            )
        except (ValueError, BuildIntegrityError, FileNotFoundError, OSError) as exc:
            print(f"schema-v2 build error: {exc}", file=sys.stderr)
            return 2
        print(
            "schema-v2 build complete: "
            f"build_id={result.build_id}, quality_report={result.quality_report_path}"
        )
        return 0

    if args.command == "audit-detail-v2":
        from elden_rag.evaluation.detail_migration import audit_detail_migration

        report = audit_detail_migration(
            args.output_root,
            project_root=args.project_root,
            build_id=args.build_id,
        )
        payload = report.as_dict()
        if args.report is not None:
            args.report.parent.mkdir(parents=True, exist_ok=True)
            args.report.write_text(
                json.dumps(payload, ensure_ascii=False, indent=2) + "\n",
                encoding="utf-8",
            )
        print(json.dumps(payload, ensure_ascii=False, sort_keys=True))
        return 0 if report.ok else 2

    if args.command == "activate-detail-v2":
        from elden_rag.storage import BuildIntegrityError, activate_detail_build

        try:
            current = activate_detail_build(args.output_root, args.build_id)
        except (ValueError, BuildIntegrityError, FileNotFoundError, OSError) as exc:
            print(f"schema-v2 activation error: {exc}", file=sys.stderr)
            return 2
        print(f"schema-v2 build activated: build_id={args.build_id}, manifest={current}")
        return 0

    if args.command == "build":
        from elden_rag.storage import BuildIntegrityError, build_sqlite

        try:
            result = build_sqlite(
                p0_root=args.p0_root,
                documents_path=args.documents,
                schema_path=args.schema,
                rag_build_dir=args.rag_build_dir,
                output_root=args.output_root,
                include_pvp=args.include_pvp,
                lexical_config_path=args.lexical_config,
            )
        except (ValueError, BuildIntegrityError, FileNotFoundError, OSError) as exc:
            print(f"build error: {exc}", file=sys.stderr)
            return 2
        print(
            f"build complete: build_id={result.build_id}, "
            f"database={result.database_path}"
        )
        return 0

    if args.command in {"build-vector-p2-2", "build-vector-p22"}:
        from elden_rag.storage import VectorStoreIntegrityError, build_p22_vector_index_from_repository

        try:
            result = build_p22_vector_index_from_repository(
                output_root=args.output_root,
                build_id=args.build_id,
                plan_path=args.plan,
                source_manifest_path=args.source_manifest,
                manifest_path=args.manifest,
            )
        except (VectorStoreIntegrityError, ValueError, FileNotFoundError, OSError) as exc:
            print(f"P2.2 vector build error: {exc}", file=sys.stderr)
            return 2
        print(
            "P2.2 vector build complete: "
            f"build_id={result.build_id}, points={result.point_count}, "
            f"dimension={result.dimension}, manifest={result.manifest_path}"
        )
        return 0

    if args.command == "benchmark-fts":
        from elden_rag.evaluation.fts_benchmark import run_fts_benchmark

        try:
            report = run_fts_benchmark(
                output_root=args.output_root,
                dev_path=args.dev,
                lexical_config_path=args.lexical_config,
                report_path=args.report,
            )
        except (ValueError, FileNotFoundError, OSError) as exc:
            print(f"benchmark error: {exc}", file=sys.stderr)
            return 2
        selected = report["selected_by_dev"]
        print(f"FTS benchmark complete: selected_candidate={selected}")
        return 0

    if args.command == "benchmark-retrieval":
        from elden_rag.evaluation.retrieval_benchmark import run_retriever_benchmark

        try:
            report = run_retriever_benchmark(
                output_root=args.output_root,
                dev_path=args.dev,
                lexical_config_path=args.lexical_config,
                ranking_config_path=args.ranking_config,
                report_path=args.report,
            )
        except (ValueError, FileNotFoundError, OSError) as exc:
            print(f"retrieval benchmark error: {exc}", file=sys.stderr)
            return 2
        print(
            "retrieval benchmark complete: "
            + ", ".join(
                f"{name} recall@20={values['recall_at_20']}"
                for name, values in report["channels"].items()
            )
        )
        return 0

    if args.command == "benchmark-fuzzy":
        from elden_rag.evaluation.fuzzy_benchmark import FuzzyBenchmarkError, run_fuzzy_benchmark

        try:
            report = run_fuzzy_benchmark(
                output_root=args.output_root,
                dev_path=args.dev,
                p1_dev_path=args.p1_dev,
                fuzzy_config_path=args.fuzzy_config,
                gate_config_path=args.gates,
                report_path=args.report,
            )
        except (FuzzyBenchmarkError, ValueError, FileNotFoundError, OSError) as exc:
            print(f"fuzzy benchmark error: {exc}", file=sys.stderr)
            return 2
        metrics = report["metrics"]
        print(
            "fuzzy benchmark complete: "
            f"exact@1={metrics['exact_hit_rate_at_1']}, "
            f"typo@1={metrics['typo_hit_rate_at_1']}, "
            f"false-positive={metrics['false_positive_rate']}, "
            f"warm-p95-ms={metrics['warm_p95_ms']}, "
            f"passed={report['gates']['passed']}"
        )
        return 0 if report["gates"]["passed"] else 1

    if args.command == "benchmark-hybrid":
        from elden_rag.evaluation.hybrid_benchmark import (
            HybridBenchmarkError,
            run_hybrid_acceptance,
            run_hybrid_dev,
        )

        try:
            if args.split == "dev":
                report = run_hybrid_dev(
                    output_root=args.output_root,
                    config_path=args.config,
                    report_path=args.report,
                    **({"model_cache_dir": args.model_cache_dir} if args.model_cache_dir else {}),
                )
            else:
                if args.selection_report is None:
                    raise HybridBenchmarkError(
                        "--selection-report is required for the acceptance gate"
                    )
                report = run_hybrid_acceptance(
                    output_root=args.output_root,
                    config_path=args.config,
                    selection_report_path=args.selection_report,
                    report_path=args.report,
                    **({"model_cache_dir": args.model_cache_dir} if args.model_cache_dir else {}),
                )
        except (
            HybridBenchmarkError,
            ValueError,
            FileNotFoundError,
            OSError,
            RuntimeError,
        ) as exc:
            print(f"hybrid benchmark error: {exc}", file=sys.stderr)
            return 2
        print(
            "hybrid benchmark complete: "
            f"split={args.split}, status={report['status']}, "
            f"report={args.report or ('artifacts/rag/p1-4529453fc01e697b/reports/p2-hybrid-dev.json' if args.split == 'dev' else 'artifacts/rag/p1-4529453fc01e697b/reports/p2-hybrid.json')}"
        )
        return 0

    if args.command in {"benchmark-hybrid-p2-1", "benchmark-p2-1"}:
        from elden_rag.evaluation.p21_benchmark import (
            P21BenchmarkError,
            run_p21_acceptance,
            run_p21_dev,
        )

        try:
            if args.split == "dev":
                manifests = {}
                if args.numpy_manifest is not None:
                    manifests["numpy_mmap_sidecar"] = args.numpy_manifest
                if args.qdrant_manifest is not None:
                    manifests["qdrant_flat_payload"] = args.qdrant_manifest
                report = run_p21_dev(
                    output_root=args.output_root,
                    plan_path=args.plan,
                    config_path=args.config,
                    vector_manifests=manifests or None,
                    report_path=args.report,
                    **({"model_cache_dir": args.model_cache_dir} if args.model_cache_dir else {}),
                )
            else:
                if args.selection_report is None:
                    raise P21BenchmarkError(
                        "--selection-report is required for the P2.1 acceptance gate"
                    )
                report = run_p21_acceptance(
                    output_root=args.output_root,
                    plan_path=args.plan,
                    config_path=args.config,
                    selection_report_path=args.selection_report,
                    vector_manifest_path=args.vector_manifest,
                    report_path=args.report,
                    receipt_path=args.receipt,
                    **({"model_cache_dir": args.model_cache_dir} if args.model_cache_dir else {}),
                )
        except (
            P21BenchmarkError,
            ValueError,
            FileNotFoundError,
            OSError,
            RuntimeError,
        ) as exc:
            print(f"P2.1 benchmark error: {exc}", file=sys.stderr)
            return 2
        print(
            "P2.1 benchmark complete: "
            f"split={args.split}, status={report['status']}, "
            f"report={args.report or ('artifacts/rag/p1-4529453fc01e697b/reports/p2_1-dev.json' if args.split == 'dev' else 'artifacts/rag/p1-4529453fc01e697b/reports/p2_1-acceptance.json')}"
        )
        return 0

    if args.command in {"benchmark-hybrid-p2-2", "benchmark-p2-2", "benchmark-p22"}:
        from elden_rag.evaluation.p22_benchmark import (
            P22BenchmarkError,
            run_p22_acceptance,
            run_p22_dev,
        )

        try:
            if args.split == "dev":
                report = run_p22_dev(
                    output_root=args.output_root,
                    plan_path=args.plan,
                    config_path=args.config,
                    vector_manifest_path=args.vector_manifest,
                    report_path=args.report,
                    **({"model_cache_dir": args.model_cache_dir} if args.model_cache_dir else {}),
                )
            else:
                if args.selection_report is None:
                    raise P22BenchmarkError("--selection-report is required for the P2.2 acceptance gate")
                if args.acceptance_path is None:
                    raise P22BenchmarkError("--acceptance-path is required for external P2.2 acceptance")
                if args.acceptance_sha256 is None or args.acceptance_schema_sha256 is None or args.acceptance_records is None:
                    raise P22BenchmarkError("external P2.2 acceptance requires sealed hash, schema hash and record count")
                report = run_p22_acceptance(
                    output_root=args.output_root,
                    plan_path=args.plan,
                    config_path=args.config,
                    selection_report_path=args.selection_report,
                    acceptance_path=args.acceptance_path,
                    acceptance_sha256=args.acceptance_sha256,
                    acceptance_schema_sha256=args.acceptance_schema_sha256,
                    acceptance_records=args.acceptance_records,
                    vector_manifest_path=args.vector_manifest,
                    report_path=args.report,
                    receipt_path=args.receipt,
                    **({"model_cache_dir": args.model_cache_dir} if args.model_cache_dir else {}),
                )
        except (
            P22BenchmarkError,
            ValueError,
            FileNotFoundError,
            OSError,
            RuntimeError,
        ) as exc:
            print(f"P2.2 benchmark error: {exc}", file=sys.stderr)
            return 2
        print(
            "P2.2 benchmark complete: "
            f"split={args.split}, status={report['status']}, "
            f"report={args.report or ('artifacts/rag/p1-4529453fc01e697b/reports/p2_2-dev.json' if args.split == 'dev' else 'artifacts/rag/p1-4529453fc01e697b/reports/p2_2-acceptance.json')}"
        )
        return 0

    if args.command in {"probe-hybrid-p2-3", "probe-p2-3", "probe-p23"}:
        from elden_rag.evaluation.p23_feasibility import P23FeasibilityError, run_p23_feasibility

        try:
            report = run_p23_feasibility(
                plan_path=args.plan,
                config_path=args.config,
                vector_manifest_path=args.vector_manifest,
                runtime_manifest_path=args.runtime_manifest,
                model_cache_dir=args.model_cache_dir,
                output_root=args.output_root,
                report_path=args.report,
            )
        except (
            P23FeasibilityError,
            ValueError,
            FileNotFoundError,
            OSError,
            RuntimeError,
        ) as exc:
            print(f"P2.3 feasibility error: {exc}", file=sys.stderr)
            return 2
        print(
            "P2.3 feasibility complete: "
            f"status={report['status']}, "
            f"full_dev_authorized={str(report['full_dev_authorized']).lower()}, "
            f"report={report['report_path']}"
        )
        return 0

    if args.command in {"benchmark-hybrid-p2-3", "benchmark-p2-3", "benchmark-p23"}:
        from elden_rag.evaluation.p23_feasibility import P23FeasibilityError, run_p23_dev

        try:
            report = run_p23_dev(
                feasibility_report_path=args.feasibility_report,
                plan_path=args.plan,
                config_path=args.config,
                vector_manifest_path=args.vector_manifest,
                runtime_manifest_path=args.runtime_manifest,
                output_root=args.output_root,
                report_path=args.report,
            )
        except (
            P23FeasibilityError,
            ValueError,
            FileNotFoundError,
            OSError,
            RuntimeError,
        ) as exc:
            print(f"P2.3 dev benchmark error: {exc}", file=sys.stderr)
            return 2
        print(
            "P2.3 dev benchmark complete: "
            f"status={report['status']}, "
            f"selected={str(report['selection']['selected']).lower()}, "
            f"report={report['report_path']}"
        )
        return 0

    if args.command in {"probe-hybrid-p2-4", "probe-p2-4", "probe-p24"}:
        from elden_rag.evaluation.p24_warm_path import P24WarmPathError, run_p24_diagnostics

        try:
            report = run_p24_diagnostics(
                plan_path=args.plan,
                config_path=args.config,
                vector_manifest_path=args.vector_manifest,
                runtime_manifest_path=args.runtime_manifest,
                model_cache_dir=args.model_cache_dir,
                output_root=args.output_root,
                report_path=args.report,
            )
        except (
            P24WarmPathError,
            ValueError,
            FileNotFoundError,
            OSError,
            RuntimeError,
        ) as exc:
            print(f"P2.4 diagnostic error: {exc}", file=sys.stderr)
            return 2
        print(
            "P2.4 diagnostic complete: "
            f"status={report['status']}, "
            f"full_dev_authorized={str(report['full_dev_authorized']).lower()}, "
            f"report={report['report_path']}"
        )
        return 0

    if args.command in {"benchmark-hybrid-p2-4", "benchmark-p2-4", "benchmark-p24"}:
        from elden_rag.evaluation.p24_warm_path import P24WarmPathError, run_p24_dev

        try:
            report = run_p24_dev(
                f1_report_path=args.f1_report,
                plan_path=args.plan,
                config_path=args.config,
                vector_manifest_path=args.vector_manifest,
                runtime_manifest_path=args.runtime_manifest,
                model_cache_dir=args.model_cache_dir,
                output_root=args.output_root,
                report_path=args.report,
            )
        except (
            P24WarmPathError,
            ValueError,
            FileNotFoundError,
            OSError,
            RuntimeError,
        ) as exc:
            print(f"P2.4 dev benchmark error: {exc}", file=sys.stderr)
            return 2
        print(
            "P2.4 dev benchmark complete: "
            f"status={report['status']}, "
            f"selected={str(report['selection']['selected']).lower()}, "
            f"report={report['report_path']}"
        )
        return 0

    if args.command in {
        "benchmark-hybrid-p2-4-performance",
        "benchmark-p2-4-performance",
        "benchmark-p24-performance",
    }:
        from elden_rag.evaluation.p24_warm_path import P24WarmPathError, run_p24_performance

        try:
            warm_samples = (
                _load_p24_samples(args.warm_samples)
                if args.warm_samples is not None
                else None
            )
            cold_samples = (
                _load_p24_samples(args.cold_samples)
                if args.cold_samples is not None
                else None
            )
            report = run_p24_performance(
                dev_report_path=args.dev_report,
                plan_path=args.plan,
                config_path=args.config,
                vector_manifest_path=args.vector_manifest,
                runtime_manifest_path=args.runtime_manifest,
                model_cache_dir=args.model_cache_dir,
                output_root=args.output_root,
                report_path=args.report,
                warm_samples=warm_samples,
                cold_samples=cold_samples,
            )
        except (
            P24WarmPathError,
            ValueError,
            FileNotFoundError,
            OSError,
            RuntimeError,
        ) as exc:
            print(f"P2.4 performance error: {exc}", file=sys.stderr)
            return 2
        print(
            "P2.4 performance complete: "
            f"status={report['status']}, "
            f"report={report['report_path']}"
        )
        return 0

    if args.command in {"benchmark-hybrid-p2-5", "benchmark-p2-5", "benchmark-p25"}:
        from elden_rag.evaluation.p25_repair import P25RepairError, run_p25_dev

        try:
            report = run_p25_dev(
                output_root=args.output_root,
                plan_path=args.plan,
                config_path=args.config,
                vector_manifest_path=args.vector_manifest,
                model_cache_dir=args.model_cache_dir,
                runtime_manifest_path=args.runtime_manifest,
                report_path=args.report,
            )
        except (
            P25RepairError,
            ValueError,
            FileNotFoundError,
            OSError,
            RuntimeError,
        ) as exc:
            print(f"P2.5 dev benchmark error: {exc}", file=sys.stderr)
            return 2
        print(
            "P2.5 dev benchmark complete: "
            f"status={report['status']}, "
            f"selected={str(report['selection']['selected']).lower()}, "
            f"report={report['report_path']}"
        )
        return 0

    if args.command in {
        "benchmark-hybrid-p2-5-performance",
        "benchmark-p2-5-performance",
        "benchmark-p25-performance",
    }:
        from elden_rag.evaluation.p25_repair import P25RepairError, run_p25_performance

        try:
            warm_samples = (
                _load_p25_samples(args.warm_samples)
                if args.warm_samples is not None
                else None
            )
            cold_samples = (
                _load_p25_samples(args.cold_samples)
                if args.cold_samples is not None
                else None
            )
            report = run_p25_performance(
                dev_report_path=args.dev_report,
                plan_path=args.plan,
                config_path=args.config,
                vector_manifest_path=args.vector_manifest,
                model_cache_dir=args.model_cache_dir,
                runtime_manifest_path=args.runtime_manifest,
                output_root=args.output_root,
                report_path=args.report,
                warm_samples=warm_samples,
                cold_samples=cold_samples,
            )
        except (
            P25RepairError,
            ValueError,
            FileNotFoundError,
            OSError,
            RuntimeError,
        ) as exc:
            print(f"P2.5 performance error: {exc}", file=sys.stderr)
            return 2
        print(
            "P2.5 performance complete: "
            f"status={report['status']}, "
            f"joint_gate_passed={str(report['joint_gate_passed']).lower()}, "
            f"report={report['report_path']}"
        )
        return 0

    if args.command in {
        "benchmark-hybrid-p2-5-acceptance",
        "benchmark-p2-5-acceptance",
        "benchmark-p25-acceptance",
    }:
        from elden_rag.evaluation.p25_repair import P25RepairError, run_p25_acceptance

        try:
            report = run_p25_acceptance(
                dev_report_path=args.dev_report,
                performance_report_path=args.performance_report,
                acceptance_path=args.acceptance_path,
                acceptance_sha256=args.acceptance_sha256,
                acceptance_schema_sha256=args.acceptance_schema_sha256,
                acceptance_records=args.acceptance_records,
                plan_path=args.plan,
                config_path=args.config,
                vector_manifest_path=args.vector_manifest,
                model_cache_dir=args.model_cache_dir,
                runtime_manifest_path=args.runtime_manifest,
                output_root=args.output_root,
                report_path=args.report,
                receipt_path=args.receipt,
            )
        except (
            P25RepairError,
            ValueError,
            FileNotFoundError,
            OSError,
            RuntimeError,
        ) as exc:
            print(f"P2.5 acceptance error: {exc}", file=sys.stderr)
            return 2
        print(
            "P2.5 sealed acceptance complete: "
            f"status={report['status']}, "
            f"formal_profile={report['formal_profile_after_attempt']}, "
            f"report={report['report_path']}"
        )
        return 0

    if args.command == "freeze-p2":
        from elden_rag.evaluation.p2_freeze import P2FreezeError, freeze_p2

        try:
            frozen = freeze_p2(
                project_root=args.project_root,
                output_root=args.output_root,
            )
        except (P2FreezeError, FileNotFoundError, OSError) as exc:
            print(f"P2 freeze error: {exc}", file=sys.stderr)
            return 2
        print(
            "P2 freeze complete: formal_profile=p1, hybrid=false, reranker=false, "
            f"manifest={frozen['manifest_path']}"
        )
        return 0

    if args.command in {"freeze-p2-1", "freeze-p21"}:
        from elden_rag.evaluation.p21_freeze import P21FreezeError, freeze_p21

        try:
            frozen = freeze_p21(
                project_root=args.project_root,
                output_root=args.output_root,
                dev_report_path=args.dev_report,
                final_report_path=args.report,
                manifest_path=args.manifest,
            )
        except (P21FreezeError, FileNotFoundError, OSError) as exc:
            print(f"P2.1 freeze error: {exc}", file=sys.stderr)
            return 2
        print(
            "P2.1 freeze complete: formal_profile=p1, hybrid=false, reranker=false, "
            f"manifest={frozen['manifest_path']}"
        )
        return 0

    if args.command in {"freeze-p2-2", "freeze-p22"}:
        from elden_rag.evaluation.p22_freeze import P22FreezeError, freeze_p22

        try:
            frozen = freeze_p22(
                project_root=args.project_root,
                output_root=args.output_root,
                dev_report_path=args.dev_report,
                final_report_path=args.report,
                manifest_path=args.manifest,
            )
        except (P22FreezeError, FileNotFoundError, OSError) as exc:
            print(f"P2.2 freeze error: {exc}", file=sys.stderr)
            return 2
        print(
            "P2.2 freeze complete: formal_profile=p1, hybrid=false, reranker=false, "
            f"manifest={frozen['manifest_path']}"
        )
        return 0

    if args.command == "audit-p2-evidence":
        from elden_rag.evaluation.p2_evidence import P2EvidenceAuditError, audit_p2_evidence

        try:
            report = audit_p2_evidence(
                project_root=args.project_root,
                output_root=args.output_root,
                report_path=args.report,
            )
        except (P2EvidenceAuditError, FileNotFoundError, OSError) as exc:
            print(f"P2 evidence audit error: {exc}", file=sys.stderr)
            return 2
        quality = report["quality_reassessment"]
        print(
            "P2 evidence audit complete: "
            f"quality_gate={str(quality['quality_gate_passed']).lower()}, "
            f"overall_gate={str(quality['overall_gate_passed']).lower()}"
        )
        return 0

    if args.command == "evaluate":
        from elden_rag.evaluation.acceptance import run_p1_acceptance
        from elden_rag.storage import BuildIntegrityError

        try:
            report = run_p1_acceptance(
                output_root=args.output_root,
                suite_path=args.dev,
                build_id=args.build_id,
                report_path=args.report,
                verify_rebuild=not args.skip_rebuild_check,
            )
        except (
            ValueError,
            BuildIntegrityError,
            RepositoryVersionError,
            FileNotFoundError,
            OSError,
        ) as exc:
            print(f"evaluation error: {exc}", file=sys.stderr)
            return 2
        print(json.dumps(report, ensure_ascii=False, sort_keys=True))
        return 0

    if args.command in {"answer", "entity", "search"}:
        from elden_rag.interfaces.entry_access import active_facade_read

    if args.command == "answer":
        try:
            request = _answer_request_from_args(args)
            runtime_config = load_config(args.config) if args.config is not None else None
            with SearchService.open(
                output_root=args.output_root,
                config_path=args.config,
                project_root=args.project_root,
            ) as service:
                _bind_default_search_dataset(service, args)
                runtime = AnswerRuntime.from_config(service, runtime_config)
                facade = KnowledgeFacade(service, answer_runtime=runtime)
                with active_facade_read(facade):
                    response = facade.answer(
                        request,
                        timeout_seconds=args.timeout_seconds,
                        max_retries=args.max_retries,
                        retry_backoff_seconds=args.retry_backoff_seconds,
                    )
                    output = response.model_dump_json()
        except KnowledgeFacadeError as exc:
            if exc.code is FacadeErrorCode.CURSOR_MISMATCH:
                print(f"answer cursor mismatch: {exc.message}", file=sys.stderr)
                return 3
            print(f"answer error: {exc.message}", file=sys.stderr)
            return 2
        except CursorMismatch as exc:
            print(f"answer cursor mismatch: {exc}", file=sys.stderr)
            return 3
        except (
            ConfigurationError,
            CursorError,
            RepositoryVersionError,
            ValueError,
            FileNotFoundError,
            OSError,
        ) as exc:
            print(f"answer error: {exc}", file=sys.stderr)
            return 2
        print(output)
        return 0

    if args.command == "audit-public-fixtures":
        from elden_rag.evaluation.release_audit import audit_release

        report = audit_release(args.project_root)
        payload = report.as_dict()
        if args.report is not None:
            args.report.parent.mkdir(parents=True, exist_ok=True)
            args.report.write_text(
                json.dumps(payload, ensure_ascii=False, indent=2) + "\n",
                encoding="utf-8",
            )
        print(json.dumps(payload, ensure_ascii=False, sort_keys=True))
        return 0 if report.ok else 1

    if args.command == "audit-final":
        from elden_rag.evaluation.final_audit import FinalAuditError, run_final_audit

        try:
            report = run_final_audit(
                args.project_root,
                report_path=args.report,
                p3_report_path=args.p3_report,
            )
        except (FinalAuditError, FileNotFoundError, OSError, ValueError) as exc:
            print(f"final audit error: {exc}", file=sys.stderr)
            return 2
        print(json.dumps(report, ensure_ascii=False, sort_keys=True))
        return 0 if report["status"] == "passed" else 1

    if args.command in {"diagnostics", "diagnose"}:
        try:
            runtime_config = load_config(args.config) if args.config is not None else None
            service = SearchService.open(
                output_root=args.output_root,
                config_path=args.config,
                project_root=args.project_root,
            )
        except ConfigurationError as exc:
            print(f"diagnostics error: {exc}", file=sys.stderr)
            return 2
        except (RepositoryVersionError, FileNotFoundError, OSError, ValueError) as exc:
            print(
                json.dumps(
                    {
                        "schema_version": "p3-answer-runtime-v1",
                        "build_id": None,
                        "status": "not_ready",
                        "retrieval": {"status": "not_ready"},
                        "answering": {"status": "not_ready"},
                    },
                    ensure_ascii=False,
                    sort_keys=True,
                )
            )
            return 0
        try:
            runtime = AnswerRuntime.from_config(service, runtime_config)
            facade = KnowledgeFacade(service, answer_runtime=runtime)
            print(
                json.dumps(
                    facade.diagnostics().model_dump(mode="json"),
                    ensure_ascii=False,
                    sort_keys=True,
                )
            )
        finally:
            service.close()
        return 0

    if args.command == "entity":
        try:
            with SearchService.open(
                output_root=args.output_root,
                config_path=args.config,
                project_root=args.project_root,
            ) as service:
                facade = KnowledgeFacade(service)
                with active_facade_read(facade):
                    output = facade.get_legacy_entity(args.entity_id).model_dump_json()
        except KnowledgeFacadeError as exc:
            if exc.code is FacadeErrorCode.CURSOR_MISMATCH:
                print(f"entity cursor mismatch: {exc.message}", file=sys.stderr)
                return 3
            print(f"entity error: {exc.message}", file=sys.stderr)
            return 2
        except (
            ConfigurationError,
            RepositoryVersionError,
            ValueError,
            FileNotFoundError,
            OSError,
        ) as exc:
            print(f"entity error: {exc}", file=sys.stderr)
            return 2
        print(output)
        return 0

    if args.command == "search":
        try:
            request = SearchRequest(
                args.query,
                entity_types=tuple(args.entity_type),
                content_scope=args.content_scope,
                stat_context=args.stat_context,
                limit=args.limit,
                limit_per_group=args.limit_per_group,
                require_all_terms=args.require_all_terms,
                cursor=args.cursor,
                filters=StructuredFilters(
                    theme=args.theme,
                    subtype=args.subtype,
                    relation=args.relation,
                    region=args.region,
                    location=args.location,
                ),
            )
            with SearchService.open(
                output_root=args.output_root,
                config_path=args.config,
                project_root=args.project_root,
            ) as service:
                _bind_default_search_dataset(service, args)
                facade = KnowledgeFacade(service)
                with active_facade_read(facade):
                    output = facade.search(request).model_dump_json()
        except KnowledgeFacadeError as exc:
            if exc.code is FacadeErrorCode.CURSOR_MISMATCH:
                print(f"cursor mismatch: {exc.message}", file=sys.stderr)
                return 3
            print(f"search error: {exc.message}", file=sys.stderr)
            return 2
        except CursorMismatch as exc:
            print(f"cursor mismatch: {exc}", file=sys.stderr)
            return 3
        except (
            ConfigurationError,
            CursorError,
            RepositoryVersionError,
            ValueError,
            FileNotFoundError,
            OSError,
        ) as exc:
            print(f"search error: {exc}", file=sys.stderr)
            return 2
        print(output)
        return 0

    if args.command == "serve":
        try:
            import uvicorn

            from elden_rag.interfaces.api import create_app

            app = create_app(
                output_root=args.output_root,
                config_path=args.config,
                project_root=args.project_root,
                mcp_host=args.host,
            )
            uvicorn.run(app, host=args.host, port=args.port,
                        **({"proxy_headers": False} if app.state.feedback_config.enabled else {}))
        except (ConfigurationError, ValueError, OSError) as exc:
            print(f"serve error: {exc}", file=sys.stderr)
            return 2
        return 0

    if args.command == "mcp-stdio":
        try:
            from elden_rag.interfaces.api import create_app

            app = create_app(
                output_root=args.output_root,
                config_path=args.config,
                project_root=args.project_root,
                mcp_http_enabled=False,
            )
            return asyncio.run(_serve_stdio(app))
        except (ConfigurationError, ValueError, OSError, RuntimeError) as exc:
            print(f"mcp stdio error: {exc}", file=sys.stderr)
            return 2

    try:
        config = load_config(args.file)
        if args.resolve_data:
            resolve_data_access(config, project_root=args.project_root)
    except ConfigurationError as exc:
        print(f"configuration error: {exc}", file=sys.stderr)
        return 2

    print(
        f"configuration valid: profile={config.profile.value}, "
        f"source={config.data_source.value}"
    )
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
