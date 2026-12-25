"""P2.5 hybrid repair protocol, development gates and sealed-input boundary.

P2.5 is deliberately a new protocol.  The exposed P2.4 failures are public
development/regression rows here; they are never used to re-run or authorize
the P2.4 control acceptance.  This module keeps the formal profile at P1 and
only exposes an explicit, one-shot entry point for a future independent
sealed acceptance.
"""

from __future__ import annotations

from collections.abc import Callable, Mapping, Sequence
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
from typing import Any

from elden_rag.evaluation.search_sources import SEARCH_CODE_PATHS
from elden_rag.application import SearchResponse, SearchService
from elden_rag.evaluation.p22_benchmark import (
    _directory_size,
    _evaluate_rows,
    _load_p1_acceptance_once,
    _process_peak_rss_bytes,
    _request,
    _response_row as _base_response_row,
    _run_injected,
)
from elden_rag.retrieval import (
    EmbeddingCandidate,
    EmbeddingProtocol,
    EvidenceContract,
    HybridConfig,
    HybridEngine,
    SearchRequest,
    VectorRetriever,
)
from elden_rag.retrieval.embedding import (
    EmbeddingError,
    OnnxEmbeddingAdapter,
    SentenceTransformerEmbeddingAdapter,
    default_model_cache_dir,
)
from elden_rag.storage import ReadOnlyRepository


_ROOT = Path(__file__).resolve().parents[3]
_BUILD_ID = "p1-4529453fc01e697b"
_DEFAULT_PLAN = _ROOT / "evals" / "p2_5" / "experiment-plan.yaml"
_DEFAULT_MANIFEST = _ROOT / "evals" / "p2_5" / "manifest.json"
_DEFAULT_CONFIG = _ROOT / "config" / "rag" / "hybrid-p2_5.toml"
_DEFAULT_VECTOR = (
    _ROOT
    / "artifacts"
    / "rag"
    / _BUILD_ID
    / "p2_2"
    / "numpy_mmap_sidecar"
    / "vector-manifest.json"
)
_DEFAULT_SCHEMA = _ROOT / "schemas" / "rag" / "p2_5-golden-set.schema.json"
_DEFAULT_REPORT_SCHEMA = _ROOT / "schemas" / "rag" / "p2_5-report.schema.json"
_DEFAULT_P1_ACCEPTANCE = _ROOT / "evals" / "p1" / "acceptance.jsonl"
_REPO_BUILD_MANIFEST = _ROOT / "artifacts" / "rag" / _BUILD_ID / "build-manifest.json"
_BACKEND = "numpy_mmap_sidecar"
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
_PROTECTED_P1_STRATA = frozenset(
    {"exact_name_alias", "theme_type_stat", "multi_keyword_intersection"}
)
_P25_CONTROL_MARKERS = ("p2_4", "p24")
_WARMUP_QUERY = "p2_5_fixed_warmup_sentinel"


class P25RepairError(ValueError):
    """Raised when a P2.5 protocol or one-shot gate is unsafe."""


QueryRunner = Callable[..., Mapping[str, Any]]
ServiceFactory = Callable[..., Any]


def _canonical(value: Any) -> str:
    return json.dumps(value, ensure_ascii=False, sort_keys=True, separators=(",", ":"))


def _sha256(path: Path) -> str:
    digest = hashlib.sha256()
    try:
        with path.open("rb") as handle:
            for block in iter(lambda: handle.read(1024 * 1024), b""):
                digest.update(block)
    except OSError as exc:
        raise P25RepairError(f"cannot fingerprint P2.5 artifact: {path}") from exc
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
        raise P25RepairError(f"invalid P2.5 JSON artifact: {path}") from exc
    if not isinstance(value, dict):
        raise P25RepairError(f"P2.5 artifact must be a JSON object: {path}")
    return value


def _write_json(path: Path, value: Mapping[str, Any]) -> None:
    path = path.resolve()
    path.parent.mkdir(parents=True, exist_ok=True)
    try:
        with path.open("x", encoding="utf-8", newline="\n") as handle:
            json.dump(value, handle, ensure_ascii=False, indent=2, sort_keys=True)
            handle.write("\n")
    except FileExistsError as exc:
        raise P25RepairError(f"refusing to overwrite immutable P2.5 output: {path}") from exc
    except OSError as exc:
        raise P25RepairError(f"cannot write P2.5 output: {path}") from exc


def _declared_path(value: Any) -> Path:
    if not isinstance(value, str) or not value.strip():
        raise P25RepairError("P2.5 path declaration must be a non-empty repository-relative string")
    path = (_ROOT / value).resolve()
    if not path.is_relative_to(_ROOT.resolve()):
        raise P25RepairError(f"P2.5 path escapes the repository: {value}")
    return path


def _sha_field(value: Any, *, name: str, allow_none: bool = False) -> str | None:
    if value is None and allow_none:
        return None
    text = str(value or "").lower()
    if len(text) != 64 or any(character not in "0123456789abcdef" for character in text):
        raise P25RepairError(f"{name} must be a SHA-256 hex digest")
    return text


def _validate_schema_records(records: Sequence[Mapping[str, Any]], schema_path: Path) -> None:
    try:
        import jsonschema
    except ImportError:
        return
    schema = _load_json(schema_path)
    try:
        validator = jsonschema.Draft202012Validator(schema)
    except Exception as exc:
        raise P25RepairError("P2.5 golden-set schema is invalid") from exc
    for record in records:
        errors = sorted(validator.iter_errors(record), key=lambda error: list(error.path))
        if errors:
            raise P25RepairError(f"P2.5 record violates golden-set schema: {errors[0].message}")


def _validate_p25_record_shape(
    record: Mapping[str, Any],
    *,
    split: str,
    sample_classes: Sequence[str],
) -> None:
    required = {
        "schema_version",
        "query_id",
        "split",
        "sample_class",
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
    if not required <= set(record) or record.get("schema_version") != 1:
        raise P25RepairError(f"P2.5 {split} record is missing required protocol fields")
    if record.get("split") != split:
        raise P25RepairError(f"P2.5 record has the wrong split: {record.get('query_id')}")
    query_id = str(record.get("query_id") or "")
    prefix = f"p2_5-{split}-"
    if not query_id.startswith(prefix):
        raise P25RepairError(f"P2.5 {split} record has an invalid query ID: {query_id}")
    sample_class = str(record.get("sample_class") or "")
    if sample_class not in set(sample_classes):
        raise P25RepairError(f"P2.5 record has an invalid sample class: {query_id}")
    group = str(record.get("equivalence_group") or "")
    if not group.startswith("p2_5-eq-"):
        raise P25RepairError(f"P2.5 record has an invalid equivalence group: {query_id}")


def _validate_dataset(
    declaration: Mapping[str, Any],
    *,
    path: Path,
    expected_records: int,
    name: str,
) -> None:
    if int(declaration.get("records", -1)) != expected_records:
        raise P25RepairError(f"P2.5 {name} record count is not pre-registered")
    declared_hash = _sha_field(declaration.get("sha256"), name=f"{name}.sha256")
    if declared_hash != _sha256(path):
        raise P25RepairError(f"P2.5 {name} hash differs from the frozen plan")


def _fixed_config(config_path: Path, plan: Mapping[str, Any]) -> HybridConfig:
    repair = plan["repair_contract"]
    declared = _declared_path(repair["config_path"])
    if config_path.resolve() != declared:
        raise P25RepairError("P2.5 must use the registered hybrid-p2_5.toml")
    if _sha256(config_path) != str(repair["config_sha256"]):
        raise P25RepairError("P2.5 config hash differs from the frozen repair contract")
    config = HybridConfig.from_toml(config_path)
    if (
        config.config_version != "p2_5-hybrid-repair-v1"
        or config.enabled is not False
        or config.mode != "rrf"
        or config.backend != _BACKEND
        or config.admission_mode != "hard_anchor_competitive"
        or config.evidence_hydration is not True
        or config.stage_timing is not True
        or config.location_entity_type_post_filter is not True
        or config.relation_endpoint_supplement is not True
        or (config.rrf_k, config.fetch_k, config.vector_search_k, config.output_k)
        != (60, 20, 200, 20)
        or dict(config.channel_weights) != {"bm25": 1.0, "structured": 1.0, "vector": 1.0}
    ):
        raise P25RepairError("P2.5 config differs from the fixed repair candidate")
    return config


def _validate_vector_manifest(path: Path, plan: Mapping[str, Any]) -> dict[str, Any]:
    frozen = plan["frozen_inputs"]
    expected_hash = str(frozen["p2_2_vector_manifest_sha256"])
    if _sha256(path) != expected_hash:
        raise P25RepairError("P2.5 vector manifest differs from the frozen P2.2 sidecar")
    manifest = _load_json(path)
    if (
        manifest.get("backend") != _BACKEND
        or manifest.get("manifest_version") != "p2_2-numpy-mmap-index-v1"
        or manifest.get("build_id") != _BUILD_ID
        or manifest.get("database_sha256") != frozen["p1_database_sha256"]
        or int(manifest.get("vector_top_k", 0)) != 200
        or int(manifest.get("dimension", 0)) != 512
    ):
        raise P25RepairError("P2.5 vector manifest is not the bound NumPy Top200 sidecar")
    filter_index = manifest.get("filter_index")
    if not isinstance(filter_index, Mapping) or filter_index.get("version") != "p2_2-filter-index-v1":
        raise P25RepairError("P2.5 vector manifest has no bound filter index")
    if not isinstance(manifest.get("candidate"), Mapping) or not isinstance(manifest.get("protocol"), Mapping):
        raise P25RepairError("P2.5 vector manifest has no model/protocol binding")
    return {
        "path": _display(path),
        "sha256": _sha256(path),
        "backend": _BACKEND,
        "point_count": int(manifest.get("point_count", 0)),
        "dimension": int(manifest.get("dimension", 0)),
        "candidate": dict(manifest["candidate"]),
        "protocol": dict(manifest["protocol"]),
        "manifest": manifest,
    }


def _validate_runtime_manifest(path: Path, plan: Mapping[str, Any]) -> dict[str, Any]:
    """Validate the already-frozen local ONNX runtime binding for P2.5."""

    runtime_file = path.resolve()
    expected = plan.get("external_runtime")
    if not isinstance(expected, Mapping) or expected.get("storage") != "external_local_runtime":
        raise P25RepairError("P2.5 external runtime binding is missing")
    expected_sha = _sha_field(
        expected.get("runtime_manifest_sha256"),
        name="external_runtime.runtime_manifest_sha256",
    )
    if _sha256(runtime_file) != expected_sha:
        raise P25RepairError("P2.5 runtime manifest differs from the frozen local runtime")
    manifest = _load_json(runtime_file)
    for key in ("runtime_version", "model_sha256", "tokenizer_sha256"):
        if manifest.get(key) != expected.get(key):
            raise P25RepairError(f"P2.5 runtime manifest differs for {key}")
    return {
        "path": _display(runtime_file),
        "sha256": str(expected_sha),
        "runtime_version": manifest.get("runtime_version"),
        "model_sha256": manifest.get("model_sha256"),
        "tokenizer_sha256": manifest.get("tokenizer_sha256"),
    }


def load_p25_plan(path: Path | str = _DEFAULT_PLAN) -> dict[str, Any]:
    """Validate the frozen P2.5 plan without reading any acceptance input."""

    plan_path = Path(path).resolve()
    plan = _load_json(plan_path)
    if plan.get("plan_id") != "p2_5-hybrid-repair-v1" or plan.get("status") != "pre_registered_frozen":
        raise P25RepairError("P2.5 plan must be pre_registered_frozen")

    design = plan.get("design_contract")
    if not isinstance(design, Mapping) or design.get("design_id") != "ELDEN-RAG-P25-001":
        raise P25RepairError("P2.5 plan has no valid design contract")
    design_path = _declared_path(design.get("design_path"))
    if design_path != (_ROOT / "docs" / "changes" / "p2-5-hybrid-repair" / "DESIGN.md").resolve():
        raise P25RepairError("P2.5 plan points at an unexpected design document")
    if _sha256(design_path) != str(design.get("design_sha256")):
        raise P25RepairError("P2.5 design contract hash differs from DESIGN.md")

    frozen = plan.get("frozen_inputs")
    if not isinstance(frozen, Mapping) or frozen.get("build_id") != _BUILD_ID or frozen.get("formal_profile") != "p1":
        raise P25RepairError("P2.5 frozen P1 input binding is invalid")
    for key in (
        "p1_build_manifest_sha256",
        "p1_database_sha256",
        "p1_chunks_sha256",
        "p1_acceptance_sha256",
        "p2_2_vector_manifest_sha256",
    ):
        _sha_field(frozen.get(key), name=f"frozen_inputs.{key}")
    if _sha256(_REPO_BUILD_MANIFEST) != frozen["p1_build_manifest_sha256"]:
        raise P25RepairError("P2.5 build manifest differs from the frozen P1 build")
    build_manifest = _load_json(_REPO_BUILD_MANIFEST)
    if build_manifest.get("build_id") != _BUILD_ID or build_manifest.get("database_sha256") != frozen["p1_database_sha256"]:
        raise P25RepairError("P2.5 P1 build metadata differs from the plan")
    chunks_path = _ROOT / "artifacts" / "rag" / _BUILD_ID / "chunks.jsonl"
    if _sha256(chunks_path) != frozen["p1_chunks_sha256"]:
        raise P25RepairError("P2.5 chunks differ from the frozen P1 build")
    if _sha256(_DEFAULT_P1_ACCEPTANCE) != frozen["p1_acceptance_sha256"]:
        raise P25RepairError("P2.5 P1 non-regression source differs from the frozen baseline")
    vector_path = _declared_path(frozen["p2_2_vector_manifest_path"])
    if _sha256(vector_path) != frozen["p2_2_vector_manifest_sha256"]:
        raise P25RepairError("P2.5 frozen vector manifest hash differs")

    runtime = plan.get("external_runtime")
    if not isinstance(runtime, Mapping) or (
        runtime.get("storage") != "external_local_runtime"
        or runtime.get("runtime_manifest_path") is not None
        or runtime.get("runtime_version") != "p2_3-onnx-fp32-v1"
        or runtime.get("model_sha256") != "50a8f62a9b5d18e1ec17ae63e88d622b1e2028332e842fc17c80b458ac6f28e0"
        or runtime.get("tokenizer_sha256") != "48cea5d44424912a6fd1ea647bf4fe50b55ab8b1e5879c3275f80e339e8fae26"
        or runtime.get("metadata_only_in_workspace") is not True
    ):
        raise P25RepairError("P2.5 external runtime metadata is invalid")
    _sha_field(
        runtime.get("runtime_manifest_sha256"),
        name="external_runtime.runtime_manifest_sha256",
    )

    datasets = plan.get("datasets")
    if not isinstance(datasets, Mapping):
        raise P25RepairError("P2.5 plan has no dataset declarations")
    schema_decl = datasets.get("schema")
    if not isinstance(schema_decl, Mapping):
        raise P25RepairError("P2.5 schema declaration is invalid")
    schema_path = _declared_path(schema_decl.get("path"))
    if schema_path != _DEFAULT_SCHEMA.resolve():
        raise P25RepairError("P2.5 schema path is not the registered schema")
    if _sha256(schema_path) != str(schema_decl.get("sha256")):
        raise P25RepairError("P2.5 golden-set schema hash differs")
    report_schema = plan.get("report_schema")
    if not isinstance(report_schema, Mapping):
        raise P25RepairError("P2.5 report schema declaration is invalid")
    report_schema_path = _declared_path(report_schema.get("path"))
    if report_schema_path != _DEFAULT_REPORT_SCHEMA.resolve() or _sha256(report_schema_path) != str(report_schema.get("sha256")):
        raise P25RepairError("P2.5 report schema hash differs")

    dev_decl = datasets.get("dev")
    if not isinstance(dev_decl, Mapping) or dev_decl.get("path") != "evals/p2_5/dev.jsonl" or dev_decl.get("split") != "dev":
        raise P25RepairError("P2.5 dev declaration is invalid")
    dev_path = _declared_path(dev_decl["path"])
    _validate_dataset(dev_decl, path=dev_path, expected_records=16, name="dev")
    if dev_decl.get("sample_classes") != {"exposed_regression": 11, "new_dev": 5}:
        raise P25RepairError("P2.5 dev sample-class counts are not frozen")

    acceptance = datasets.get("acceptance")
    if not isinstance(acceptance, Mapping) or (
        acceptance.get("storage") != "external_sealed"
        or acceptance.get("path") is not None
        or acceptance.get("sha256") is not None
        or acceptance.get("records") != 16
        or acceptance.get("schema_sha256") != schema_decl.get("sha256")
        or acceptance.get("metadata_only_in_workspace") is not True
        or acceptance.get("provided_at_runtime") is not True
        or acceptance.get("independent_from_dev") is not True
        or acceptance.get("must_not_reuse_p2_4_control") is not True
        or acceptance.get("query_results_must_not_be_loaded_before_candidate") is not True
    ):
        raise P25RepairError("P2.5 acceptance must remain external sealed metadata-only")

    p1 = datasets.get("p1_non_regression")
    if not isinstance(p1, Mapping) or (
        p1.get("path") != "evals/p1/acceptance.jsonl"
        or p1.get("records") != 64
        or p1.get("sha256") != frozen["p1_acceptance_sha256"]
        or p1.get("read_only") is not True
    ):
        raise P25RepairError("P2.5 P1 non-regression declaration is invalid")

    repair = plan.get("repair_contract")
    hybrid = plan.get("hybrid_protocol")
    metrics = plan.get("metrics")
    if not isinstance(repair, Mapping) or not isinstance(hybrid, Mapping) or not isinstance(metrics, Mapping):
        raise P25RepairError("P2.5 runtime contract is incomplete")
    if (
        repair.get("config_path") != "config/rag/hybrid-p2_5.toml"
        or repair.get("admission_mode") != "hard_anchor_competitive"
        or repair.get("location_entity_type_filter") != "post_filter_after_semantic_top200"
        or repair.get("relation_endpoint_supplement") != "confirmed_direct_fact_when_both_endpoints_are_retrieved"
        or repair.get("vector_policy") != "competitive_incremental_only"
        or repair.get("output_k") != 20
        or repair.get("reranker") != "off"
    ):
        raise P25RepairError("P2.5 repair contract is not frozen")
    if {
        key: hybrid.get(key)
        for key in ("mode", "rrf_k", "fetch_k", "vector_search_k", "output_k")
    } != {"mode": "rrf", "rrf_k": 60, "fetch_k": 20, "vector_search_k": 200, "output_k": 20}:
        raise P25RepairError("P2.5 hybrid parameters are not frozen")
    if hybrid.get("channel_weights") != {"structured": 1.0, "bm25": 1.0, "vector": 1.0} or hybrid.get("parameter_sweep") is not False:
        raise P25RepairError("P2.5 hybrid channel/sweep contract is invalid")
    if metrics.get("dev_gate", {}).get("regression_recall_at_20_min") != 1.0 or metrics.get("p1_non_regression", {}).get("protected_target_top20_min") != 1.0:
        raise P25RepairError("P2.5 quality gates are not frozen")
    performance = metrics.get("performance_gate")
    if not isinstance(performance, Mapping) or (
        performance.get("warm_independent_processes") != 3
        or performance.get("cold_independent_processes") != 5
        or performance.get("warm_p95_ms_max") != 138.42
        or performance.get("cold_process_to_first_ms_max") != 2000.0
    ):
        raise P25RepairError("P2.5 performance gate is not frozen")

    control = frozen.get("p2_4_control")
    if not isinstance(control, Mapping) or control.get("records") != 16 or control.get("reusable_as_acceptance") is not False or control.get("rerun_forbidden") is not True:
        raise P25RepairError("P2.5 P2.4-control quarantine is invalid")
    policy = plan.get("acceptance_policy")
    if not isinstance(policy, Mapping) or policy.get("single_final_gate_run") is not True or policy.get("p2_4_control_reuse") is not False or policy.get("independent_from_public_dev") is not True:
        raise P25RepairError("P2.5 acceptance policy is invalid")
    return plan


def load_p25_manifest(
    path: Path | str = _DEFAULT_MANIFEST,
    *,
    plan: Mapping[str, Any] | None = None,
) -> dict[str, Any]:
    """Validate the committed manifest without loading sealed acceptance."""

    manifest_path = Path(path).resolve()
    selected_plan = dict(plan or load_p25_plan())
    plan_path = _DEFAULT_PLAN.resolve()
    manifest = _load_json(manifest_path)
    if manifest.get("manifest_version") != "p2_5-hybrid-repair-v1" or manifest.get("status") != "pre_registered_frozen" or manifest.get("formal_profile") != "p1":
        raise P25RepairError("unsupported P2.5 manifest")
    expected_bindings = {
        "plan_path": "evals/p2_5/experiment-plan.yaml",
        "plan_sha256": _sha256(plan_path),
        "design_path": "docs/changes/p2-5-hybrid-repair/DESIGN.md",
        "design_sha256": selected_plan["design_contract"]["design_sha256"],
        "schema_path": "schemas/rag/p2_5-golden-set.schema.json",
        "schema_sha256": _sha256(_DEFAULT_SCHEMA),
        "report_schema_path": "schemas/rag/p2_5-report.schema.json",
        "report_schema_sha256": _sha256(_DEFAULT_REPORT_SCHEMA),
        "build_id": _BUILD_ID,
    }
    if any(manifest.get(key) != value for key, value in expected_bindings.items()):
        raise P25RepairError("P2.5 manifest binding is stale")
    dev = manifest.get("dev")
    declared_dev = selected_plan["datasets"]["dev"]
    if not isinstance(dev, Mapping) or any(
        dev.get(key) != declared_dev.get(key)
        for key in ("path", "records", "sha256", "sample_classes")
    ):
        raise P25RepairError("P2.5 manifest dev binding is invalid")
    p1 = manifest.get("p1_non_regression")
    declared_p1 = selected_plan["datasets"]["p1_non_regression"]
    if not isinstance(p1, Mapping) or any(
        p1.get(key) != declared_p1.get(key)
        for key in ("path", "records", "sha256", "read_only")
    ):
        raise P25RepairError("P2.5 manifest P1 binding is invalid")
    control = manifest.get("p2_4_control")
    if not isinstance(control, Mapping) or control.get("loaded") is not False or control.get("rerun") is not False or control.get("reusable") is not False:
        raise P25RepairError("P2.5 manifest must quarantine the P2.4 control set")
    runtime = manifest.get("external_runtime")
    declared_runtime = selected_plan["external_runtime"]
    if not isinstance(runtime, Mapping) or any(
        runtime.get(key) != declared_runtime.get(key)
        for key in (
            "storage",
            "runtime_manifest_sha256",
            "runtime_version",
            "model_sha256",
            "tokenizer_sha256",
            "metadata_only_in_workspace",
        )
    ):
        raise P25RepairError("P2.5 manifest external runtime binding is invalid")
    acceptance = manifest.get("acceptance")
    if not isinstance(acceptance, Mapping) or acceptance.get("storage") != "external_sealed" or acceptance.get("path") is not None or acceptance.get("sha256") is not None or acceptance.get("metadata_only_in_workspace") is not True or acceptance.get("independent_from_dev") is not True or acceptance.get("must_not_reuse_p2_4_control") is not True:
        raise P25RepairError("P2.5 manifest acceptance policy is invalid")
    repair = manifest.get("repair")
    expected_repair = {
        "config_path": selected_plan["repair_contract"]["config_path"],
        "config_sha256": selected_plan["repair_contract"]["config_sha256"],
        "admission_mode": "hard_anchor_competitive",
        "location_type_filter": "post_filter",
        "relation_evidence": "confirmed_direct_fact_endpoint_supplement",
        "vector_policy": "incremental_competitive_only",
        "reranker": "off",
    }
    if not isinstance(repair, Mapping) or any(repair.get(key) != value for key, value in expected_repair.items()):
        raise P25RepairError("P2.5 manifest repair binding is invalid")
    thresholds = manifest.get("thresholds")
    expected_thresholds = {
        "regression_recall_at_20_min": 1.0,
        "new_dev_recall_at_20_min": 1.0,
        "evidence_contract_pass_rate_min": 1.0,
        "status_accuracy_min": 1.0,
        "forbidden_hits_max": 0,
        "boundary_errors_max": 0,
        "missing_required_relationships_max": 0,
        "invalid_relationship_evidence_max": 0,
        "p1_name_recall_at_5_min": 1.0,
        "p1_overall_recall_at_20_min": 0.9830508474576272,
        "warm_p95_ms_max": 138.42,
        "cold_process_to_first_ms_max": 2000.0,
        "peak_ram_gb_max": 8,
        "working_disk_gb_max": 6,
    }
    if not isinstance(thresholds, Mapping) or any(float(thresholds.get(key, math.nan)) != float(value) for key, value in expected_thresholds.items()):
        raise P25RepairError("P2.5 manifest thresholds are not frozen")
    return manifest


def load_p25_suite(
    path: Path | str | None = None,
    *,
    plan: Mapping[str, Any] | None = None,
) -> tuple[dict[str, Any], ...]:
    """Load only the new public P2.5 dev/regression split."""

    selected_plan = plan or load_p25_plan()
    declared = _declared_path(selected_plan["datasets"]["dev"]["path"])
    suite_path = declared if path is None else Path(path).resolve()
    if suite_path != declared:
        raise P25RepairError("P2.5 dev suite must use the registered public file")
    _validate_dataset(selected_plan["datasets"]["dev"], path=suite_path, expected_records=16, name="dev")
    records: list[dict[str, Any]] = []
    try:
        lines = suite_path.read_text(encoding="utf-8").splitlines()
    except (OSError, UnicodeError) as exc:
        raise P25RepairError("cannot read P2.5 public dev suite") from exc
    for line_number, line in enumerate(lines, 1):
        if not line.strip():
            continue
        try:
            value = json.loads(line)
        except json.JSONDecodeError as exc:
            raise P25RepairError(f"invalid P2.5 dev JSON at line {line_number}") from exc
        if not isinstance(value, dict):
            raise P25RepairError(f"P2.5 dev record is not an object at line {line_number}")
        _validate_p25_record_shape(value, split="dev", sample_classes=("exposed_regression", "new_dev"))
        records.append(value)
    if len(records) != 16 or len({str(value["query_id"]) for value in records}) != 16 or len({str(value["equivalence_group"]) for value in records}) != 16:
        raise P25RepairError("P2.5 dev record count, IDs or equivalence groups are invalid")
    counts = {name: sum(value.get("sample_class") == name for value in records) for name in ("exposed_regression", "new_dev")}
    if counts != {"exposed_regression": 11, "new_dev": 5}:
        raise P25RepairError("P2.5 dev sample-class counts differ from the frozen plan")
    _validate_schema_records(records, _DEFAULT_SCHEMA)
    return tuple(records)


def _load_p1_non_regression(plan: Mapping[str, Any]) -> tuple[dict[str, Any], ...]:
    declared = _declared_path(plan["datasets"]["p1_non_regression"]["path"])
    if declared != _DEFAULT_P1_ACCEPTANCE.resolve() or _sha256(declared) != plan["frozen_inputs"]["p1_acceptance_sha256"]:
        raise P25RepairError("P2.5 P1 non-regression input is not the frozen acceptance file")
    records = tuple(dict(value) for value in _load_p1_acceptance_once())
    if len(records) != 64 or any(value.get("split") != "acceptance" for value in records):
        raise P25RepairError("P2.5 P1 non-regression record count or split is invalid")
    return records


def _timing_parts(response: SearchResponse) -> dict[str, Any]:
    diagnostics = response.query_plan.get("diagnostics", {})
    if not isinstance(diagnostics, Mapping):
        return {}
    return {
        key: diagnostics[key]
        for key in (
            "stage_timing_version",
            "stage_timing_enabled",
            "stage_timings_ms",
            "substage_timings_ms",
            "timing_integrity",
            "evidence_projection",
        )
        if key in diagnostics
    }


def _response_row(response: SearchResponse, *, elapsed_ms: float) -> dict[str, Any]:
    value = _base_response_row(response, elapsed_ms=elapsed_ms)
    value.update(_timing_parts(response))
    diagnostics = response.query_plan.get("diagnostics", {})
    if isinstance(diagnostics, Mapping):
        value["admission_mode"] = diagnostics.get("admission_mode")
        value["vector_entity_type_filter"] = diagnostics.get("vector_entity_type_filter")
    return value


def _evaluated_rows_with_timings(
    evaluated: Mapping[str, Any],
    raw_rows: Mapping[str, Mapping[str, Any]],
) -> dict[str, Mapping[str, Any]]:
    values = evaluated.get("per_query")
    sequence = values if isinstance(values, Sequence) and not isinstance(values, (str, bytes)) else ()
    by_id = {
        str(value["query_id"]): dict(value)
        for value in sequence
        if isinstance(value, Mapping) and value.get("query_id")
    }
    for query_id, row in raw_rows.items():
        if query_id not in by_id:
            continue
        for key in (
            "stage_timing_version",
            "stage_timing_enabled",
            "stage_timings_ms",
            "substage_timings_ms",
            "timing_integrity",
            "evidence_projection",
            "admission_mode",
            "vector_entity_type_filter",
        ):
            if key in row:
                by_id[query_id][key] = row[key]
    return by_id


def _run_service(
    records: Sequence[Mapping[str, Any]],
    *,
    service: SearchService,
    repository: ReadOnlyRepository,
    use_record_evidence_contract: bool = False,
) -> dict[str, Any]:
    def record_contract(record: Mapping[str, Any]) -> EvidenceContract:
        requirements = record.get("evidence_requirements")
        if not isinstance(requirements, Mapping):
            raise P25RepairError(
                f"P2.5 record has no evidence requirements: {record.get('query_id')}"
            )
        relationship_mode = str(requirements.get("relationship_mode", "none"))
        if relationship_mode not in {"none", "confirmed_only", "direct_or_inference"}:
            raise P25RepairError(
                f"P2.5 record has unsupported relationship mode: {record.get('query_id')}"
            )
        try:
            minimum = int(requirements.get("minimum_evidence_count", 0) or 0)
        except (TypeError, ValueError) as exc:
            raise P25RepairError(
                f"P2.5 record has invalid evidence minimum: {record.get('query_id')}"
            ) from exc
        evidence_types = requirements.get("evidence_types") or ()
        if not isinstance(evidence_types, (list, tuple)):
            raise P25RepairError(
                f"P2.5 record has invalid evidence types: {record.get('query_id')}"
            )
        source_required = requirements.get("source_required", True)
        if type(source_required) is not bool:
            raise P25RepairError(
                f"P2.5 record has invalid source requirement: {record.get('query_id')}"
            )
        return EvidenceContract(
            intent=str(record.get("intent") or "generic"),
            evidence_types=tuple(str(value) for value in evidence_types if str(value)),
            minimum_evidence_count=minimum,
            source_required=source_required,
            relationship_mode=relationship_mode,  # type: ignore[arg-type]
            required_relationship_ids=tuple(
                str(value)
                for value in requirements.get("required_relationship_ids") or ()
                if str(value)
            ),
        )

    rows: dict[str, Mapping[str, Any]] = {}
    for record in records:
        started = time.perf_counter()
        request = _request(record)
        if use_record_evidence_contract:
            search = getattr(service, "search", None)
            if not callable(search):
                raise P25RepairError("P2.5 service has no search method")
            try:
                signature = inspect.signature(search)
                accepts_contract = "evidence_contract" in signature.parameters or any(
                    parameter.kind is parameter.VAR_KEYWORD
                    for parameter in signature.parameters.values()
                )
            except (TypeError, ValueError):
                accepts_contract = False
            if not accepts_contract:
                raise P25RepairError(
                    "P2.5 candidate service cannot enforce the record evidence contract"
                )
            response = search(
                request,
                evidence_contract=record_contract(record),
            )
        else:
            response = service.search(request)
        rows[str(record["query_id"])] = _response_row(
            response,
            elapsed_ms=(time.perf_counter() - started) * 1000.0,
        )
    evaluated = _evaluate_rows(records, rows, repository=repository, output_k=20)
    by_id = _evaluated_rows_with_timings(evaluated, rows)
    evaluated_rows = evaluated.get("per_query")
    sequence = evaluated_rows if isinstance(evaluated_rows, Sequence) else ()
    merged = [
        by_id[str(value["query_id"])]
        for value in sequence
        if isinstance(value, Mapping) and str(value.get("query_id") or "") in by_id
    ]
    return {**evaluated, "per_query": merged, "rows": by_id}


def _valid_stage_map(
    sample: Mapping[str, Any],
    names: Sequence[str],
    *,
    allow_negative: Sequence[str] = (),
) -> bool:
    values = sample.get("stage_timings_ms")
    if not isinstance(values, Mapping) or not set(names) <= set(values):
        return False
    allowed = set(allow_negative)
    return all(
        isinstance(values[name], (int, float))
        and math.isfinite(float(values[name]))
        and (name in allowed or float(values[name]) >= 0.0)
        for name in names
    )


def _timing_gate(
    result: Mapping[str, Any],
    *,
    required_query_ids: Sequence[str] | None = None,
) -> tuple[bool, dict[str, Any]]:
    values = result.get("per_query")
    rows = values if isinstance(values, Sequence) and not isinstance(values, (str, bytes)) else ()
    observed = {str(row.get("query_id")): row for row in rows if isinstance(row, Mapping)}
    required = {str(value) for value in required_query_ids or ()}
    if required and not required <= set(observed):
        return False, {"reason": "missing_query_timing", "missing": sorted(required - set(observed))}
    invalid: list[str] = []
    ratios: dict[str, float] = {}
    for query_id, row in observed.items():
        if not _valid_stage_map(row, _REQUIRED_QUERY_STAGES, allow_negative=("unattributed_ms",)):
            invalid.append(query_id)
            continue
        stages = row["stage_timings_ms"]
        total = float(stages["total"])
        ratio = abs(float(stages["unattributed_ms"])) / total if total else 0.0
        ratios[query_id] = ratio
        if ratio > 0.05:
            invalid.append(query_id)
    checks = {
        "query_stage_coverage": bool(rows) and len(observed) == len(rows) and not invalid,
        "timing_integrity": not invalid,
        "required_queries_present": required <= set(observed),
    }
    return all(checks.values()), {
        "checks": checks,
        "invalid_query_ids": sorted(set(invalid)),
        "unattributed_ratio_by_query": ratios,
        "required_query_count": len(required),
    }


def _class_recall(
    result: Mapping[str, Any],
    records: Sequence[Mapping[str, Any]],
    sample_class: str,
) -> tuple[float | None, list[str]]:
    by_id = {
        str(value.get("query_id")): value
        for value in result.get("per_query", ())
        if isinstance(value, Mapping)
    }
    values: list[float] = []
    failed: list[str] = []
    for record in records:
        if record.get("sample_class") != sample_class:
            continue
        query_id = str(record["query_id"])
        row = by_id.get(query_id)
        metric = row.get("metrics_at_20", {}).get("recall_at_k") if row else None
        if metric is None:
            failed.append(query_id)
            continue
        value = float(metric)
        values.append(value)
        if value < 1.0:
            failed.append(query_id)
    return statistics.fmean(values) if values else None, failed


def _dev_gate(
    result: Mapping[str, Any],
    records: Sequence[Mapping[str, Any]],
    plan: Mapping[str, Any],
) -> tuple[bool, dict[str, Any]]:
    gate = plan["metrics"]["dev_gate"]
    regression, regression_failed = _class_recall(result, records, "exposed_regression")
    new_dev, new_failed = _class_recall(result, records, "new_dev")
    metrics = result.get("metrics") or {}
    boundaries = metrics.get("boundaries") or {}
    checks = {
        "regression_recall_at_20": regression is not None and regression >= float(gate["regression_recall_at_20_min"]),
        "new_dev_recall_at_20": new_dev is not None and new_dev >= float(gate["new_dev_recall_at_20_min"]),
        "evidence_contract_pass_rate": metrics.get("evidence_contract_compliance") is not None and float(metrics["evidence_contract_compliance"]) >= float(gate["evidence_contract_pass_rate_min"]),
        "status_accuracy": metrics.get("status_accuracy") is not None and float(metrics["status_accuracy"]) >= float(gate["status_accuracy_min"]),
        "forbidden_hits": int(metrics.get("forbidden_hits") or 0) <= int(gate["forbidden_hits_max"]),
        "boundary_errors": int(metrics.get("boundary_errors") or 0) <= int(gate["boundary_errors_max"]),
        "missing_required_relationships": int(boundaries.get("missing_required_relationships") or 0) <= int(gate["missing_required_relationships_max"]),
        "invalid_relationship_evidence": int(boundaries.get("invalid_relationship_evidence") or 0) <= int(gate["invalid_relationship_evidence_max"]),
    }
    return all(checks.values()), {
        "checks": checks,
        "regression_recall_at_20": regression,
        "new_dev_recall_at_20": new_dev,
        "regression_failed_query_ids": regression_failed,
        "new_dev_failed_query_ids": new_failed,
    }


def _p1_gate_metrics(result: Mapping[str, Any]) -> dict[str, Any]:
    rows = result.get("per_query") or ()
    name_values = [
        float(value["metrics_at_5"]["recall_at_k"])
        for value in rows
        if isinstance(value, Mapping)
        and value.get("primary_stratum") == "exact_name_alias"
        and value.get("metrics_at_5", {}).get("recall_at_k") is not None
    ]
    metrics = result.get("metrics") or {}
    boundaries = metrics.get("boundaries") or {}
    return {
        "name_recall_at_5": statistics.fmean(name_values) if name_values else None,
        "overall_recall_at_20": metrics.get("recall_at_20"),
        "citation_coverage": metrics.get("citation_coverage"),
        "boundary_errors": metrics.get("boundary_errors", 0),
        "invalid_relationship_evidence": boundaries.get("invalid_relationship_evidence", 0),
        "missing_required_relationships": boundaries.get("missing_required_relationships", 0),
        "pvp_contamination": boundaries.get("pvp_contamination", 0),
    }


def _protected_rank_gate(
    records: Sequence[Mapping[str, Any]],
    baseline: Mapping[str, Any],
    candidate: Mapping[str, Any],
) -> dict[str, Any]:
    baseline_rows = {str(value.get("query_id")): value for value in baseline.get("per_query", ()) if isinstance(value, Mapping)}
    candidate_rows = {str(value.get("query_id")): value for value in candidate.get("per_query", ()) if isinstance(value, Mapping)}
    checked = 0
    failures: list[dict[str, Any]] = []
    for record in records:
        if str(record.get("primary_stratum")) not in _PROTECTED_P1_STRATA:
            continue
        query_id = str(record["query_id"])
        before = baseline_rows.get(query_id, {})
        after = candidate_rows.get(query_id, {})
        before_ids = [str(value) for value in before.get("ranked_entity_ids", ())[:20]]
        after_ids = [str(value) for value in after.get("ranked_entity_ids", ())[:20]]
        for entity_id in (str(value) for value in record.get("required_entity_ids", ())):
            if entity_id not in before_ids:
                continue
            checked += 1
            before_rank = before_ids.index(entity_id) + 1
            after_rank = after_ids.index(entity_id) + 1 if entity_id in after_ids else None
            if after_rank is None or after_rank > before_rank:
                failures.append(
                    {
                        "query_id": query_id,
                        "entity_id": entity_id,
                        "baseline_rank": before_rank,
                        "candidate_rank": after_rank,
                    }
                )
    return {
        "checked_targets": checked,
        "failed_targets": failures,
        "passed": not failures,
    }


def _p1_non_regression_gate(
    result: Mapping[str, Any],
    baseline: Mapping[str, Any],
    records: Sequence[Mapping[str, Any]],
    plan: Mapping[str, Any],
) -> tuple[bool, dict[str, Any]]:
    gate = plan["metrics"]["p1_non_regression"]
    candidate_metrics = _p1_gate_metrics(result)
    baseline_metrics = _p1_gate_metrics(baseline)
    protected = _protected_rank_gate(records, baseline, result)
    checks = {
        "name_recall_at_5": candidate_metrics["name_recall_at_5"] is not None and float(candidate_metrics["name_recall_at_5"]) >= float(gate["name_recall_at_5_min"]),
        "overall_recall_at_20": candidate_metrics["overall_recall_at_20"] is not None and float(candidate_metrics["overall_recall_at_20"]) >= float(gate["overall_recall_at_20_min"]),
        "citation_coverage": candidate_metrics["citation_coverage"] is not None and float(candidate_metrics["citation_coverage"]) >= float(gate["citation_coverage_min"]),
        "boundary_errors": int(candidate_metrics["boundary_errors"]) <= int(gate["boundary_errors_max"]),
        "invalid_relationship_evidence": int(candidate_metrics["invalid_relationship_evidence"]) <= int(gate["invalid_relationship_evidence_max"]),
        "missing_required_relationships": int(candidate_metrics["missing_required_relationships"]) <= int(gate["missing_required_relationships_max"]),
        "protected_target_top20": protected["passed"],
        "name_recall_no_drop": candidate_metrics["name_recall_at_5"] is not None and baseline_metrics["name_recall_at_5"] is not None and float(candidate_metrics["name_recall_at_5"]) >= float(baseline_metrics["name_recall_at_5"]),
        "overall_recall_no_drop": candidate_metrics["overall_recall_at_20"] is not None and baseline_metrics["overall_recall_at_20"] is not None and float(candidate_metrics["overall_recall_at_20"]) >= float(baseline_metrics["overall_recall_at_20"]),
        "citation_no_drop": candidate_metrics["citation_coverage"] is not None and baseline_metrics["citation_coverage"] is not None and float(candidate_metrics["citation_coverage"]) >= float(baseline_metrics["citation_coverage"]),
    }
    return all(checks.values()), {
        "checks": checks,
        "candidate": candidate_metrics,
        "baseline": baseline_metrics,
        "protected_targets": protected,
    }


def _code_binding() -> dict[str, Any]:
    relative_paths = (
        *SEARCH_CODE_PATHS,
        "src/elden_rag/evaluation/p25_repair.py",
        "src/elden_rag/interfaces/cli.py",
        "src/elden_rag/retrieval/bm25.py",
        "src/elden_rag/retrieval/embedding.py",
        "src/elden_rag/retrieval/evidence_hydrator.py",
        "src/elden_rag/retrieval/fusion.py",
        "src/elden_rag/retrieval/hybrid.py",
        "src/elden_rag/retrieval/structured.py",
        "src/elden_rag/retrieval/vector.py",
    )
    files = {path: _sha256(_ROOT / path) for path in relative_paths}
    digest = hashlib.sha256(_canonical(files).encode("utf-8")).hexdigest()
    return {"sha256": digest, "files": files}


def _write_report(report_file: Path, report: Mapping[str, Any]) -> dict[str, Any]:
    _write_json(report_file, report)
    result = dict(report)
    result["report_path"] = _display(report_file)
    result["report_sha256"] = _sha256(report_file)
    return result


def _base_report(
    plan: Mapping[str, Any],
    plan_path: Path,
    *,
    report_version: str,
    status: str,
    split: str,
    queries: int,
) -> dict[str, Any]:
    return {
        "schema_version": 1,
        "report_version": report_version,
        "task": "P2.5",
        "status": status,
        "split": split,
        "formal_profile": "p1",
        "acceptance_executed": False,
        "acceptance_authorized": False,
        "bindings": {
            "plan_sha256": _sha256(plan_path),
            "design_sha256": plan["design_contract"]["design_sha256"],
        },
        "evaluation": {
            "queries": queries,
            "acceptance_used": False,
            "p2_4_control_loaded": False,
            "p2_4_control_rerun": False,
        },
        "environment": {
            "platform": platform.platform(),
            "python": platform.python_version(),
        },
    }


def _invoke_service_factory(
    factory: ServiceFactory,
    *,
    config: HybridConfig,
    role: str,
) -> Any:
    try:
        parameters = inspect.signature(factory).parameters
    except (TypeError, ValueError):
        return factory(config, role)
    kwargs: dict[str, Any] = {}
    positional: list[Any] = []
    for parameter in parameters.values():
        if parameter.kind is inspect.Parameter.VAR_KEYWORD:
            kwargs.update(
                {
                    "config": config,
                    "hybrid_config": config,
                    "role": role,
                    "enabled": role == "candidate",
                    "detailed_timing": role == "candidate",
                }
            )
            continue
        if parameter.kind is inspect.Parameter.VAR_POSITIONAL:
            continue
        name = parameter.name
        if name in {"config", "hybrid_config", "candidate_config"}:
            value = config
        elif name in {"role", "service_role"}:
            value = role
        elif name in {"enabled", "hybrid_enabled"}:
            value = role == "candidate"
        elif name in {"detailed_timing", "timing"}:
            value = role == "candidate"
        else:
            if parameter.default is not inspect.Parameter.empty:
                continue
            positional.append(config if not positional else role)
            continue
        if parameter.kind is inspect.Parameter.POSITIONAL_ONLY:
            positional.append(value)
        else:
            kwargs[name] = value
    if positional:
        return factory(*positional, **kwargs)
    return factory(**kwargs)


def _service_from_factory(value: Any, role: str) -> Any:
    if isinstance(value, Mapping):
        selected = value.get(role) or value.get("candidate" if role == "candidate" else "baseline")
        if selected is None:
            raise P25RepairError(f"P2.5 service factory returned no {role} service")
        return selected
    return value


def _close_service(service: Any) -> None:
    close = getattr(service, "close", None)
    if callable(close):
        close()


def _embedding_adapter(
    *,
    candidate: EmbeddingCandidate,
    protocol: EmbeddingProtocol,
    model_cache_dir: Path | None,
    runtime_manifest_path: Path | None,
    plan: Mapping[str, Any],
) -> Any:
    """Build the fixed local adapter used by a P2.5 runtime probe."""

    if runtime_manifest_path is not None:
        _validate_runtime_manifest(runtime_manifest_path, plan)
        return OnnxEmbeddingAdapter(
            candidate,
            protocol,
            runtime_manifest_path=runtime_manifest_path,
        )
    if model_cache_dir is None or not model_cache_dir.is_dir():
        raise P25RepairError(
            "P2.5 SentenceTransformer fallback requires a local model cache directory"
        )
    return SentenceTransformerEmbeddingAdapter(
        candidate,
        protocol,
        model_cache_dir=model_cache_dir,
        local_files_only=True,
    )


def _runtime_services(
    *,
    config: HybridConfig,
    config_path: Path,
    vector_path: Path,
    model_cache_dir: Path | None,
    runtime_manifest_path: Path | None,
    output_root: Path,
    plan: Mapping[str, Any],
) -> tuple[ReadOnlyRepository, SearchService, SearchService, dict[str, Any]]:
    if runtime_manifest_path is None and (
        model_cache_dir is None or not model_cache_dir.is_dir()
    ):
        raise P25RepairError(f"P2.5 model cache directory is unavailable: {model_cache_dir}")
    repository = ReadOnlyRepository.open_manifest(output_root / _BUILD_ID / "build-manifest.json")
    vector: VectorRetriever | None = None
    try:
        metadata = _validate_vector_manifest(vector_path, plan)
        candidate = EmbeddingCandidate.from_mapping(metadata["manifest"]["candidate"])
        protocol = EmbeddingProtocol.from_mapping(metadata["manifest"]["protocol"])
        adapter = _embedding_adapter(
            candidate=candidate,
            protocol=protocol,
            model_cache_dir=model_cache_dir,
            runtime_manifest_path=runtime_manifest_path,
            plan=plan,
        )
        vector = VectorRetriever.open(
            repository,
            manifest_path=str(vector_path),
            adapter=adapter,
            search_k=config.vector_search_k,
        )
        baseline = SearchService(repository)
        candidate_service = SearchService(
            repository,
            hybrid_engine=HybridEngine(replace(config, enabled=True), enabled=True),
            vector_retriever=vector,
            detailed_timing=True,
        )
        candidate_service._owns_vector_retriever = True
        return repository, baseline, candidate_service, metadata
    except Exception:
        if vector is not None and getattr(vector, "store", None) is not None:
            vector.store.close()  # type: ignore[union-attr]
        repository.close()
        raise


def _runtime_error_report(
    *,
    plan: Mapping[str, Any],
    plan_path: Path,
    config: HybridConfig,
    config_path: Path,
    vector_path: Path,
    report_file: Path,
    records: Sequence[Mapping[str, Any]],
    reason: str,
) -> dict[str, Any]:
    report = _base_report(
        plan,
        plan_path,
        report_version="p2_5-dev-v1",
        status="no_candidate",
        split="dev",
        queries=len(records),
    )
    report["bindings"].update(
        {
            "config_sha256": _sha256(config_path),
            "vector_manifest_sha256": _sha256(vector_path),
            "dev_sha256": plan["datasets"]["dev"]["sha256"],
            "code": _code_binding(),
        }
    )
    report.update(
        {
            "config": config.as_dict(),
            "runtime_block": {"status": "blocked", "reason": reason},
            "candidate": None,
            "baseline_p1": None,
            "gate": {"passed": False, "dev": None, "p1_non_regression": None},
            "selection": {"candidate_count": 1, "eligible_count": 0, "selected": False, "rule": "one fixed P2.5 config; no parameter sweep"},
            "next_stage": "stop_keep_p1",
            "p2_4_control": {"loaded": False, "rerun": False, "reusable": False},
        }
    )
    return _write_report(report_file, report)


def run_p25_dev(
    *,
    output_root: Path | str = _ROOT / "artifacts" / "rag",
    plan_path: Path | str = _DEFAULT_PLAN,
    config_path: Path | str = _DEFAULT_CONFIG,
    vector_manifest_path: Path | str = _DEFAULT_VECTOR,
    query_runner: QueryRunner | Mapping[str, QueryRunner] | None = None,
    service_factory: ServiceFactory | None = None,
    model_cache_dir: Path | str | None = None,
    runtime_manifest_path: Path | str | None = None,
    report_path: Path | str | None = None,
) -> dict[str, Any]:
    """Run one fixed P2.5 candidate over public dev and P1 non-regression."""

    plan_file = Path(plan_path).resolve()
    config_file = Path(config_path).resolve()
    vector_file = Path(vector_manifest_path).resolve()
    output_root_path = Path(output_root).resolve()
    plan = load_p25_plan(plan_file)
    load_p25_manifest(plan=plan)
    config = _fixed_config(config_file, plan)
    vector_metadata = _validate_vector_manifest(vector_file, plan)
    runtime_file = (
        Path(runtime_manifest_path).resolve()
        if runtime_manifest_path is not None
        else None
    )
    runtime_binding = (
        _validate_runtime_manifest(runtime_file, plan)
        if runtime_file is not None
        else None
    )
    records = load_p25_suite(plan=plan)
    p1_records = _load_p1_non_regression(plan)
    report_file = (
        Path(report_path).resolve()
        if report_path is not None
        else output_root_path / _BUILD_ID / "reports" / "p2_5-dev.json"
    )
    if report_file.exists():
        raise P25RepairError(f"refusing to overwrite the one-shot P2.5 dev report: {report_file}")

    repository: ReadOnlyRepository | None = None
    baseline_service: Any | None = None
    candidate_service: Any | None = None
    try:
        if query_runner is not None:
            baseline_rows = _run_injected(
                records,
                query_runner=query_runner,
                config=replace(config, enabled=False),
                backend="p1",
            )
            candidate_rows = _run_injected(
                records,
                query_runner=query_runner,
                config=replace(config, enabled=True),
                backend=_BACKEND,
            )
            p1_baseline_rows = _run_injected(
                p1_records,
                query_runner=query_runner,
                config=replace(config, enabled=False),
                backend="p1",
            )
            p1_candidate_rows = _run_injected(
                p1_records,
                query_runner=query_runner,
                config=replace(config, enabled=True),
                backend=_BACKEND,
            )
            repository = None
            baseline = _evaluate_rows(records, baseline_rows, repository=None, output_k=20)
            candidate = _evaluate_rows(records, candidate_rows, repository=None, output_k=20)
            p1_baseline = _evaluate_rows(p1_records, p1_baseline_rows, repository=None, output_k=20)
            p1_candidate = _evaluate_rows(p1_records, p1_candidate_rows, repository=None, output_k=20)
        elif service_factory is not None:
            baseline_service = _service_from_factory(
                _invoke_service_factory(factory=service_factory, config=replace(config, enabled=False), role="baseline"),
                "baseline",
            )
            candidate_service = _service_from_factory(
                _invoke_service_factory(factory=service_factory, config=replace(config, enabled=True), role="candidate"),
                "candidate",
            )
            repository_value = getattr(candidate_service, "repository", None) or getattr(baseline_service, "repository", None)
            if not isinstance(repository_value, ReadOnlyRepository):
                raise P25RepairError("P2.5 service factory must expose a ReadOnlyRepository")
            repository = repository_value
            baseline = _run_service(records, service=baseline_service, repository=repository)
            candidate = _run_service(
                records,
                service=candidate_service,
                repository=repository,
                use_record_evidence_contract=True,
            )
            p1_baseline = _run_service(p1_records, service=baseline_service, repository=repository)
            p1_candidate = _run_service(p1_records, service=candidate_service, repository=repository)
        else:
            cache = (
                Path(model_cache_dir).resolve()
                if model_cache_dir is not None
                else (None if runtime_file is not None else default_model_cache_dir())
            )
            repository, baseline_service, candidate_service, vector_metadata = _runtime_services(
                config=config,
                config_path=config_file,
                vector_path=vector_file,
                model_cache_dir=cache,
                runtime_manifest_path=runtime_file,
                output_root=output_root_path,
                plan=plan,
            )
            baseline = _run_service(records, service=baseline_service, repository=repository)
            candidate = _run_service(
                records,
                service=candidate_service,
                repository=repository,
                use_record_evidence_contract=True,
            )
            p1_baseline = _run_service(p1_records, service=baseline_service, repository=repository)
            p1_candidate = _run_service(p1_records, service=candidate_service, repository=repository)
    except (EmbeddingError, ImportError, OSError, RuntimeError) as exc:
        if query_runner is not None or service_factory is not None:
            raise
        return _runtime_error_report(
            plan=plan,
            plan_path=plan_file,
            config=config,
            config_path=config_file,
            vector_path=vector_file,
            report_file=report_file,
            records=records,
            reason=f"{type(exc).__name__}: {exc}",
        )
    finally:
        if candidate_service is not None:
            _close_service(candidate_service)
        if baseline_service is not None and baseline_service is not candidate_service:
            _close_service(baseline_service)
        if repository is not None:
            repository.close()

    dev_passed, dev_gate = _dev_gate(candidate, records, plan)
    p1_passed, p1_gate = _p1_non_regression_gate(p1_candidate, p1_baseline, p1_records, plan)
    timing_passed, timing_gate = _timing_gate(
        candidate,
        required_query_ids=[str(value["query_id"]) for value in records],
    )
    # Stage attribution is a separate P2.5 performance gate.  A lightweight
    # injected runner may intentionally omit timings while still exercising
    # the deterministic quality/non-regression contract for this dev gate.
    passed = dev_passed and p1_passed
    report = _base_report(
        plan,
        plan_file,
        report_version="p2_5-dev-v1",
        status="selected" if passed else "no_candidate",
        split="dev",
        queries=len(records),
    )
    report["bindings"].update(
        {
            "config_sha256": _sha256(config_file),
            "vector_manifest_sha256": vector_metadata["sha256"],
            "dev_sha256": plan["datasets"]["dev"]["sha256"],
            "p1_acceptance_sha256": plan["frozen_inputs"]["p1_acceptance_sha256"],
            "code": _code_binding(),
        }
    )
    if runtime_binding is not None:
        report["bindings"]["runtime"] = runtime_binding
    report.update(
        {
            "config": config.as_dict(),
            "parameters": {
                "mode": config.mode,
                "admission_mode": config.admission_mode,
                "rrf_k": config.rrf_k,
                "fetch_k": config.fetch_k,
                "vector_search_k": config.vector_search_k,
                "output_k": config.output_k,
                "reranker": "off",
            },
            "baseline_p1": {"metrics": baseline["metrics"], "timing_ms": baseline["timing_ms"], "per_query": baseline["per_query"]},
            "candidate": {"metrics": candidate["metrics"], "timing_ms": candidate["timing_ms"], "per_query": candidate["per_query"], "contracts": candidate["contracts"], "vector_manifest": vector_metadata},
            "p1_non_regression": {"baseline": {"metrics": p1_baseline["metrics"], "per_query": p1_baseline["per_query"]}, "candidate": {"metrics": p1_candidate["metrics"], "per_query": p1_candidate["per_query"]}, "gate": p1_gate},
            "gate": {"passed": passed, "dev": dev_gate, "p1_non_regression": p1_gate, "timing": timing_gate},
            "selection": {"candidate_count": 1, "eligible_count": 1 if passed else 0, "selected": passed, "rule": "one fixed P2.5 config; no parameter sweep"},
            "p2_4_control": {"loaded": False, "rerun": False, "reusable": False},
            "next_stage": "p2_5_performance" if passed else "stop_keep_p1",
        }
    )
    return _write_report(report_file, report)


def _warm_gate(
    samples: Sequence[Mapping[str, Any]],
    plan: Mapping[str, Any],
) -> tuple[bool, dict[str, Any]]:
    gate = plan["metrics"]["performance_gate"]
    required = int(gate["warm_independent_processes"])
    p95 = [sample.get("p95_ms") for sample in samples]
    valid_p95 = [value for value in p95 if isinstance(value, (int, float)) and math.isfinite(float(value)) and float(value) >= 0.0]
    checks = {
        "sample_count": len(samples) == required,
        "sample_status": all(sample.get("status") == "completed" for sample in samples),
        "query_count": all(sample.get("query_count") == 16 for sample in samples),
        "p95_present": len(p95) == required and len(valid_p95) == required,
        "p95_gate": len(valid_p95) == required and all(float(value) <= float(gate["warm_p95_ms_max"]) for value in valid_p95),
        "stage_coverage": all(sample.get("stage_coverage") is True and _valid_stage_map(sample, _REQUIRED_QUERY_STAGES, allow_negative=("unattributed_ms",)) for sample in samples),
        "per_query_timing": all(_timing_gate({"per_query": sample.get("per_query", ())})[0] for sample in samples),
    }
    return all(checks.values()), {
        "checks": checks,
        "p95_ms": [float(value) for value in valid_p95],
        "worst_p95_ms": max((float(value) for value in valid_p95), default=None),
    }


def _cold_gate(
    samples: Sequence[Mapping[str, Any]],
    plan: Mapping[str, Any],
) -> tuple[bool, dict[str, Any]]:
    gate = plan["metrics"]["performance_gate"]
    required = int(gate["cold_independent_processes"])
    latency = [sample.get("process_start_to_first_result_ms") for sample in samples]
    peak = [sample.get("peak_rss_bytes") for sample in samples]
    disk = [sample.get("working_disk_bytes") for sample in samples]
    valid_latency = [value for value in latency if isinstance(value, (int, float)) and math.isfinite(float(value)) and float(value) >= 0.0]
    valid_peak = [value for value in peak if isinstance(value, (int, float)) and math.isfinite(float(value)) and float(value) >= 0.0]
    valid_disk = [value for value in disk if isinstance(value, (int, float)) and math.isfinite(float(value)) and float(value) >= 0.0]
    checks = {
        "sample_count": len(samples) == required,
        "sample_status": all(sample.get("status") == "completed" for sample in samples),
        "latency_present": len(valid_latency) == required,
        "latency_gate": len(valid_latency) == required and all(float(value) <= float(gate["cold_process_to_first_ms_max"]) for value in valid_latency),
        "stage_coverage": all(_valid_stage_map(sample, _REQUIRED_COLD_STAGES) for sample in samples),
        "resources_present": len(valid_peak) == required and len(valid_disk) == required,
        "peak_ram_gate": len(valid_peak) == required and all(float(value) / (1024**3) <= float(gate["peak_ram_gb_max"]) for value in valid_peak),
        "working_disk_gate": len(valid_disk) == required and all(float(value) / (1024**3) <= float(gate["working_disk_gb_max"]) for value in valid_disk),
    }
    return all(checks.values()), {
        "checks": checks,
        "worst_process_start_to_first_result_ms": max((float(value) for value in valid_latency), default=None),
        "peak_ram_gb": max((float(value) for value in valid_peak), default=0.0) / (1024**3),
        "working_disk_gb": max((float(value) for value in valid_disk), default=0.0) / (1024**3),
    }


def _load_selected_dev_report(
    path: Path,
    plan_path: Path,
    config_path: Path,
    plan: Mapping[str, Any],
    *,
    runtime_manifest_path: Path | None = None,
) -> dict[str, Any]:
    report = _load_json(path)
    if report.get("report_version") != "p2_5-dev-v1" or report.get("status") != "selected" or report.get("formal_profile") != "p1":
        raise P25RepairError("P2.5 performance/acceptance requires one selected dev report")
    if report.get("acceptance_executed") is not False or report.get("acceptance_authorized") is not False:
        raise P25RepairError("P2.5 dev report claims sealed acceptance usage")
    bindings = report.get("bindings")
    if not isinstance(bindings, Mapping) or bindings.get("plan_sha256") != _sha256(plan_path) or bindings.get("config_sha256") != _sha256(config_path) or bindings.get("dev_sha256") != plan["datasets"]["dev"]["sha256"]:
        raise P25RepairError("P2.5 dev report is not bound to the selected plan/config/dev")
    if runtime_manifest_path is not None:
        runtime = bindings.get("runtime")
        expected = _validate_runtime_manifest(runtime_manifest_path, plan)
        if not isinstance(runtime, Mapping) or runtime.get("sha256") != expected["sha256"]:
            raise P25RepairError("P2.5 dev report is not bound to the selected runtime")
    selection = report.get("selection")
    if not isinstance(selection, Mapping) or selection.get("selected") is not True or selection.get("candidate_count") != 1 or selection.get("eligible_count") != 1:
        raise P25RepairError("P2.5 dev report does not lock exactly one candidate")
    return report


def _run_subprocess_json(argv: Sequence[str], *, timeout: float) -> dict[str, Any]:
    started = time.perf_counter()
    try:
        completed = subprocess.run(
            list(argv),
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
            timeout=timeout,
            check=False,
        )
    except (OSError, subprocess.TimeoutExpired) as exc:
        raise P25RepairError("P2.5 independent performance subprocess failed") from exc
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
        raise P25RepairError("P2.5 performance subprocess emitted no JSON result")
    parsed.setdefault("parent_process_ms", (time.perf_counter() - started) * 1000.0)
    if completed.returncode != 0 and parsed.get("status") == "completed":
        parsed["status"] = "failed"
    return parsed


def _warm_worker(
    config_path: Path,
    vector_path: Path,
    runtime_manifest_path: str,
    model_cache_dir: str,
    plan_path: Path,
) -> None:
    service: SearchService | None = None
    repository: ReadOnlyRepository | None = None
    vector: VectorRetriever | None = None
    try:
        plan = load_p25_plan(plan_path)
        config = _fixed_config(config_path, plan)
        records = load_p25_suite(plan=plan)
        runtime_file = Path(runtime_manifest_path).resolve() if runtime_manifest_path else None
        cache = Path(model_cache_dir).resolve() if model_cache_dir else None
        repository = ReadOnlyRepository.open_manifest(_REPO_BUILD_MANIFEST)
        metadata = _validate_vector_manifest(vector_path, plan)
        adapter = _embedding_adapter(
            candidate=EmbeddingCandidate.from_mapping(metadata["manifest"]["candidate"]),
            protocol=EmbeddingProtocol.from_mapping(metadata["manifest"]["protocol"]),
            model_cache_dir=cache,
            runtime_manifest_path=runtime_file,
            plan=plan,
        )
        vector = VectorRetriever.open(repository, manifest_path=str(vector_path), adapter=adapter, search_k=config.vector_search_k)
        service = SearchService(repository, hybrid_engine=HybridEngine(replace(config, enabled=True), enabled=True), vector_retriever=vector, detailed_timing=True)
        service.search(SearchRequest(_WARMUP_QUERY))
        samples: list[dict[str, Any]] = []
        for record in records:
            started = time.perf_counter()
            response = service.search(_request(record))
            samples.append(_response_row(response, elapsed_ms=(time.perf_counter() - started) * 1000.0) | {"query_id": record["query_id"]})
        latencies = [float(value["latency_ms"]) for value in samples]
        ordered = sorted(latencies)
        p95 = ordered[max(0, math.ceil(0.95 * len(ordered)) - 1)] if ordered else None
        stage_names = _REQUIRED_QUERY_STAGES
        summary = {
            name: max((float((value.get("stage_timings_ms") or {}).get(name, 0.0)) for value in samples), default=0.0)
            for name in stage_names
        }
        per_query = [{key: value for key, value in sample.items() if key in {"query_id", "latency_ms", "stage_timings_ms", "substage_timings_ms", "timing_integrity"}} for sample in samples]
        print(json.dumps({"status": "completed", "p95_ms": p95, "max_ms": max(latencies, default=None), "query_count": len(samples), "stage_coverage": _valid_stage_map({"stage_timings_ms": summary}, stage_names, allow_negative=("unattributed_ms",)), "stage_timings_ms": summary, "per_query": per_query}, sort_keys=True))
    except Exception as exc:  # pragma: no cover - depends on optional local runtime
        print(json.dumps({"status": "failed", "error_code": type(exc).__name__}, sort_keys=True))
    finally:
        if vector is not None and getattr(vector, "store", None) is not None:
            vector.store.close()  # type: ignore[union-attr]
        if repository is not None:
            repository.close()


def _cold_worker(
    config_path: Path,
    vector_path: Path,
    runtime_manifest_path: str,
    model_cache_dir: str,
    plan_path: Path,
) -> None:
    started = time.perf_counter()
    stages: dict[str, float] = {}
    repository: ReadOnlyRepository | None = None
    vector: VectorRetriever | None = None
    service: SearchService | None = None
    try:
        plan = load_p25_plan(plan_path)
        config = _fixed_config(config_path, plan)
        record = load_p25_suite(plan=plan)[0]
        runtime_file = Path(runtime_manifest_path).resolve() if runtime_manifest_path else None
        cache = Path(model_cache_dir).resolve() if model_cache_dir else None
        stage = time.perf_counter()
        repository = ReadOnlyRepository.open_manifest(_REPO_BUILD_MANIFEST)
        stages["repository"] = (time.perf_counter() - stage) * 1000.0
        metadata = _validate_vector_manifest(vector_path, plan)
        stage = time.perf_counter()
        adapter = _embedding_adapter(
            candidate=EmbeddingCandidate.from_mapping(metadata["manifest"]["candidate"]),
            protocol=EmbeddingProtocol.from_mapping(metadata["manifest"]["protocol"]),
            model_cache_dir=cache,
            runtime_manifest_path=runtime_file,
            plan=plan,
        )
        stages["model"] = (time.perf_counter() - stage) * 1000.0
        stage = time.perf_counter()
        vector = VectorRetriever.open(repository, manifest_path=str(vector_path), adapter=adapter, search_k=config.vector_search_k)
        stages["vector_backend"] = (time.perf_counter() - stage) * 1000.0
        stage = time.perf_counter()
        service = SearchService(repository, hybrid_engine=HybridEngine(replace(config, enabled=True), enabled=True), vector_retriever=vector, detailed_timing=True)
        stages["search_service"] = (time.perf_counter() - stage) * 1000.0
        stage = time.perf_counter()
        service.search(_request(record))
        stages["first_request"] = (time.perf_counter() - stage) * 1000.0
        print(json.dumps({"status": "completed", "process_start_to_first_result_ms": (time.perf_counter() - started) * 1000.0, "startup_to_ready_ms": (time.perf_counter() - started) * 1000.0 - stages["first_request"], "first_query_after_ready_ms": stages["first_request"], "stage_timings_ms": stages, "peak_rss_bytes": _process_peak_rss_bytes(), "working_disk_bytes": _directory_size(vector_path.parent)}, sort_keys=True))
    except Exception as exc:  # pragma: no cover - depends on optional local runtime
        print(json.dumps({"status": "failed", "error_code": type(exc).__name__}, sort_keys=True))
    finally:
        if service is not None and getattr(service, "_owns_vector_retriever", False):
            service.close()
        elif vector is not None and getattr(vector, "store", None) is not None:
            vector.store.close()  # type: ignore[union-attr]
        if repository is not None:
            repository.close()


def _warm_probe(
    config_path: Path,
    vector_path: Path,
    runtime_manifest_path: Path | None,
    model_cache_dir: Path | None,
    plan_path: Path,
) -> dict[str, Any]:
    worker = "from pathlib import Path; import sys; from elden_rag.evaluation.p25_repair import _warm_worker; _warm_worker(Path(sys.argv[1]),Path(sys.argv[2]),sys.argv[3],sys.argv[4],Path(sys.argv[5]))"
    return _run_subprocess_json(
        [
            sys.executable,
            "-c",
            worker,
            str(config_path),
            str(vector_path),
            str(runtime_manifest_path or ""),
            str(model_cache_dir or ""),
            str(plan_path),
        ],
        timeout=120.0,
    )


def _cold_probe(
    config_path: Path,
    vector_path: Path,
    runtime_manifest_path: Path | None,
    model_cache_dir: Path | None,
    plan_path: Path,
) -> dict[str, Any]:
    worker = "from pathlib import Path; import sys; from elden_rag.evaluation.p25_repair import _cold_worker; _cold_worker(Path(sys.argv[1]),Path(sys.argv[2]),sys.argv[3],sys.argv[4],Path(sys.argv[5]))"
    return _run_subprocess_json(
        [
            sys.executable,
            "-c",
            worker,
            str(config_path),
            str(vector_path),
            str(runtime_manifest_path or ""),
            str(model_cache_dir or ""),
            str(plan_path),
        ],
        timeout=120.0,
    )


def run_p25_performance(
    *,
    dev_report_path: Path | str,
    plan_path: Path | str = _DEFAULT_PLAN,
    config_path: Path | str = _DEFAULT_CONFIG,
    vector_manifest_path: Path | str = _DEFAULT_VECTOR,
    model_cache_dir: Path | str | None = None,
    runtime_manifest_path: Path | str | None = None,
    output_root: Path | str = _ROOT / "artifacts" / "rag",
    report_path: Path | str | None = None,
    warm_samples: Sequence[Mapping[str, Any]] | None = None,
    cold_samples: Sequence[Mapping[str, Any]] | None = None,
) -> dict[str, Any]:
    """Run or evaluate the fixed three-warm/five-cold P2.5 gate."""

    plan_file = Path(plan_path).resolve()
    config_file = Path(config_path).resolve()
    vector_file = Path(vector_manifest_path).resolve()
    output_root_path = Path(output_root).resolve()
    plan = load_p25_plan(plan_file)
    load_p25_manifest(plan=plan)
    config = _fixed_config(config_file, plan)
    vector_metadata = _validate_vector_manifest(vector_file, plan)
    runtime_file = (
        Path(runtime_manifest_path).resolve()
        if runtime_manifest_path is not None
        else None
    )
    runtime_binding = (
        _validate_runtime_manifest(runtime_file, plan)
        if runtime_file is not None
        else None
    )
    dev_file = Path(dev_report_path).resolve()
    _load_selected_dev_report(
        dev_file,
        plan_file,
        config_file,
        plan,
        runtime_manifest_path=runtime_file,
    )
    report_file = Path(report_path).resolve() if report_path is not None else output_root_path / _BUILD_ID / "reports" / "p2_5-performance.json"
    if report_file.exists():
        raise P25RepairError(f"refusing to overwrite the one-shot P2.5 performance report: {report_file}")
    if (warm_samples is None) != (cold_samples is None):
        raise P25RepairError("P2.5 performance requires warm and cold samples together")
    runtime_block: dict[str, Any] | None = None
    if warm_samples is None and cold_samples is None:
        if runtime_file is None and model_cache_dir is None:
            warm: list[dict[str, Any]] = []
            cold: list[dict[str, Any]] = []
            runtime_block = {
                "status": "blocked",
                "reason": "frozen_external_runtime_manifest_required_for_independent_process_probe",
            }
        else:
            cache = Path(model_cache_dir).resolve() if model_cache_dir is not None else None
            warm = []
            cold = []
            for _ in range(int(plan["metrics"]["performance_gate"]["warm_independent_processes"])):
                warm.append(
                    _warm_probe(
                        config_file,
                        vector_file,
                        runtime_file,
                        cache,
                        plan_file,
                    )
                )
            for _ in range(int(plan["metrics"]["performance_gate"]["cold_independent_processes"])):
                cold.append(
                    _cold_probe(
                        config_file,
                        vector_file,
                        runtime_file,
                        cache,
                        plan_file,
                    )
                )
    else:
        warm = [dict(value) for value in warm_samples or () if isinstance(value, Mapping)]
        cold = [dict(value) for value in cold_samples or () if isinstance(value, Mapping)]
    warm_passed, warm_gate = _warm_gate(warm, plan)
    cold_passed, cold_gate = _cold_gate(cold, plan)
    passed = warm_passed and cold_passed
    report = _base_report(
        plan,
        plan_file,
        report_version="p2_5-performance-v1",
        status="passed" if passed else "no_candidate",
        split="performance",
        queries=16,
    )
    report["bindings"].update(
        {
            "config_sha256": _sha256(config_file),
            "vector_manifest_sha256": vector_metadata["sha256"],
            "dev_report_sha256": _sha256(dev_file),
            "code": _code_binding(),
        }
    )
    if runtime_binding is not None:
        report["bindings"]["runtime"] = runtime_binding
    report.update(
        {
            "config": config.as_dict(),
            "runtime_block": runtime_block,
            "warm": {"samples": warm, "gate": warm_gate},
            "cold": {"samples": cold, "gate": cold_gate},
            "joint_gate_passed": passed,
            "acceptance_authorized": False,
            "p2_4_control": {"loaded": False, "rerun": False, "reusable": False},
            "next_stage": "prepare_independent_sealed_acceptance" if passed else "stop_keep_p1",
        }
    )
    return _write_report(report_file, report)


def _read_external_acceptance_once(
    path: Path,
    *,
    plan: Mapping[str, Any],
    dev_records: Sequence[Mapping[str, Any]],
    expected_sha256: str,
    expected_schema_sha256: str,
    expected_records: int,
) -> tuple[dict[str, Any], ...]:
    if not path.is_absolute() or path.resolve().is_relative_to(_ROOT.resolve()):
        raise P25RepairError("P2.5 acceptance path must be explicit and outside the repository")
    payload = path.read_bytes()
    if _sha256_bytes(payload) != expected_sha256:
        raise P25RepairError("external P2.5 acceptance hash does not match sealed metadata")
    if expected_schema_sha256 != plan["datasets"]["schema"]["sha256"] or _sha256(_DEFAULT_SCHEMA) != expected_schema_sha256:
        raise P25RepairError("external P2.5 acceptance schema hash does not match P2.5")
    try:
        lines = payload.decode("utf-8").splitlines()
    except UnicodeDecodeError as exc:
        raise P25RepairError("external P2.5 acceptance is not UTF-8") from exc
    records: list[dict[str, Any]] = []
    for line in lines:
        if not line.strip():
            continue
        try:
            value = json.loads(line)
        except json.JSONDecodeError as exc:
            raise P25RepairError("external P2.5 acceptance contains invalid JSON") from exc
        if not isinstance(value, dict):
            raise P25RepairError("external P2.5 acceptance record is not an object")
        _validate_p25_record_shape(value, split="acceptance", sample_classes=("independent_sealed",))
        query_id = str(value["query_id"]).casefold()
        group = str(value["equivalence_group"]).casefold()
        if any(marker in query_id or marker in group for marker in _P25_CONTROL_MARKERS):
            raise P25RepairError("external P2.5 acceptance contains a P2.4 control marker")
        records.append(value)
    if len(records) != expected_records or len({str(value["query_id"]) for value in records}) != expected_records or len({str(value["equivalence_group"]) for value in records}) != expected_records:
        raise P25RepairError("external P2.5 acceptance count or IDs differ from sealed metadata")
    _validate_schema_records(records, _DEFAULT_SCHEMA)
    dev_queries = {" ".join(str(value["query"]).casefold().split()) for value in dev_records}
    dev_groups = {str(value["equivalence_group"]) for value in dev_records}
    acceptance_queries = {" ".join(str(value["query"]).casefold().split()) for value in records}
    acceptance_groups = {str(value["equivalence_group"]) for value in records}
    if dev_queries & acceptance_queries or dev_groups & acceptance_groups:
        raise P25RepairError("external P2.5 acceptance overlaps the public dev split")
    return tuple(records)


def _reserve_acceptance(receipt_path: Path, report_path: Path, metadata: Mapping[str, Any]) -> None:
    if receipt_path.exists() or report_path.exists():
        raise P25RepairError("P2.5 sealed acceptance receipt/report already exists; rerun is forbidden")
    _write_json(receipt_path, metadata)


def run_p25_acceptance(
    *,
    dev_report_path: Path | str,
    performance_report_path: Path | str,
    acceptance_path: Path | str,
    acceptance_sha256: str,
    acceptance_schema_sha256: str,
    acceptance_records: int,
    plan_path: Path | str = _DEFAULT_PLAN,
    config_path: Path | str = _DEFAULT_CONFIG,
    vector_manifest_path: Path | str = _DEFAULT_VECTOR,
    model_cache_dir: Path | str | None = None,
    runtime_manifest_path: Path | str | None = None,
    output_root: Path | str = _ROOT / "artifacts" / "rag",
    report_path: Path | str | None = None,
    receipt_path: Path | str | None = None,
    query_runner: QueryRunner | Mapping[str, QueryRunner] | None = None,
    service_factory: ServiceFactory | None = None,
) -> dict[str, Any]:
    """Execute exactly one new external sealed acceptance, when authorized.

    The function is intentionally explicit and is not called by the P2.5 dev
    or performance commands.  It reserves the receipt before the first read
    of the external file and never stores its path or query results in the
    receipt.  A passing result still needs the separately authorized atomic
    formal-profile activation step; this module never mutates P1 config.
    """

    plan_file = Path(plan_path).resolve()
    config_file = Path(config_path).resolve()
    vector_file = Path(vector_manifest_path).resolve()
    output_root_path = Path(output_root).resolve()
    plan = load_p25_plan(plan_file)
    load_p25_manifest(plan=plan)
    config = _fixed_config(config_file, plan)
    vector_metadata = _validate_vector_manifest(vector_file, plan)
    runtime_file = (
        Path(runtime_manifest_path).resolve()
        if runtime_manifest_path is not None
        else None
    )
    runtime_binding = (
        _validate_runtime_manifest(runtime_file, plan)
        if runtime_file is not None
        else None
    )
    dev_file = Path(dev_report_path).resolve()
    perf_file = Path(performance_report_path).resolve()
    _load_selected_dev_report(
        dev_file,
        plan_file,
        config_file,
        plan,
        runtime_manifest_path=runtime_file,
    )
    performance = _load_json(perf_file)
    if performance.get("report_version") != "p2_5-performance-v1" or performance.get("status") != "passed" or performance.get("joint_gate_passed") is not True or performance.get("acceptance_authorized") is not False:
        raise P25RepairError("P2.5 acceptance requires a passing performance report")
    perf_bindings = performance.get("bindings")
    if not isinstance(perf_bindings, Mapping) or perf_bindings.get("plan_sha256") != _sha256(plan_file) or perf_bindings.get("dev_report_sha256") != _sha256(dev_file):
        raise P25RepairError("P2.5 performance report is not bound to the selected dev report")
    if runtime_file is not None:
        perf_runtime = perf_bindings.get("runtime")
        if not isinstance(perf_runtime, Mapping) or perf_runtime.get("sha256") != runtime_binding["sha256"]:
            raise P25RepairError("P2.5 performance report is not bound to the selected runtime")
    external = Path(acceptance_path)
    if not external.is_absolute() or external.resolve().is_relative_to(_ROOT.resolve()):
        raise P25RepairError("P2.5 acceptance path must be explicit and outside the repository")
    expected_sha = _sha_field(acceptance_sha256, name="external acceptance sha256")
    expected_schema = _sha_field(acceptance_schema_sha256, name="external acceptance schema sha256")
    if expected_schema != plan["datasets"]["schema"]["sha256"] or int(acceptance_records) != 16:
        raise P25RepairError("P2.5 sealed acceptance metadata differs from the pre-registered plan")
    report_file = Path(report_path).resolve() if report_path is not None else output_root_path / _BUILD_ID / "reports" / "p2_5-acceptance.json"
    receipt_file = Path(receipt_path).resolve() if receipt_path is not None else output_root_path / _BUILD_ID / "p2_5" / "p2_5-acceptance-receipt.json"
    _reserve_acceptance(
        receipt_file,
        report_file,
        {
            "schema_version": 1,
            "task": "P2.5-T4-acceptance-attempt",
            "single_final_gate_run": True,
            "reserved_at_utc": time.strftime("%Y-%m-%dT%H:%M:%SZ", time.gmtime()),
            "plan_sha256": _sha256(plan_file),
            "acceptance_sha256": expected_sha,
            "acceptance_schema_sha256": expected_schema,
            "acceptance_records": int(acceptance_records),
            "dev_report_sha256": _sha256(dev_file),
            "performance_report_sha256": _sha256(perf_file),
            "candidate_backend": _BACKEND,
            "formal_profile_before_attempt": "p1",
        },
    )
    records = _read_external_acceptance_once(
        external.resolve(),
        plan=plan,
        dev_records=load_p25_suite(plan=plan),
        expected_sha256=str(expected_sha),
        expected_schema_sha256=str(expected_schema),
        expected_records=int(acceptance_records),
    )

    repository: ReadOnlyRepository | None = None
    service: Any | None = None
    try:
        if query_runner is not None:
            rows = _run_injected(records, query_runner=query_runner, config=replace(config, enabled=True), backend=_BACKEND)
            result = _evaluate_rows(records, rows, repository=None, output_k=20)
            runtime = {"injected_runner": True}
        elif service_factory is not None:
            service = _service_from_factory(_invoke_service_factory(factory=service_factory, config=replace(config, enabled=True), role="candidate"), "candidate")
            repository_value = getattr(service, "repository", None)
            if not isinstance(repository_value, ReadOnlyRepository):
                raise P25RepairError("P2.5 acceptance service factory must expose a ReadOnlyRepository")
            repository = repository_value
            result = _run_service(
                records,
                service=service,
                repository=repository,
                use_record_evidence_contract=True,
            )
            runtime = {"service_factory": True}
        else:
            cache = (
                Path(model_cache_dir).resolve()
                if model_cache_dir is not None
                else (None if runtime_file is not None else default_model_cache_dir())
            )
            repository, _baseline, service, _metadata = _runtime_services(
                config=config,
                config_path=config_file,
                vector_path=vector_file,
                model_cache_dir=cache,
                runtime_manifest_path=runtime_file,
                output_root=output_root_path,
                plan=plan,
            )
            result = _run_service(
                records,
                service=service,
                repository=repository,
                use_record_evidence_contract=True,
            )
            runtime = {
                "vector_manifest": vector_metadata,
                **({"embedding_runtime": runtime_binding} if runtime_binding is not None else {}),
            }
    finally:
        if service is not None:
            _close_service(service)
        if repository is not None:
            repository.close()
    metrics = result["metrics"]
    boundaries = metrics.get("boundaries") or {}
    checks = {
        "recall_at_20": float(metrics.get("recall_at_20") or 0.0) == 1.0,
        "evidence_contracts": int(metrics.get("evidence_contract_failures") or 0) == 0,
        "status_accuracy": float(metrics.get("status_accuracy") or 0.0) == 1.0,
        "forbidden_hits": int(metrics.get("forbidden_hits") or 0) == 0,
        "boundary_errors": int(metrics.get("boundary_errors") or 0) == 0,
        "missing_required_relationships": int(boundaries.get("missing_required_relationships") or 0) == 0,
        "invalid_relationship_evidence": int(boundaries.get("invalid_relationship_evidence") or 0) == 0,
    }
    passed = all(checks.values())
    report = _base_report(plan, plan_file, report_version="p2_5-acceptance-v1", status="passed" if passed else "failed", split="acceptance", queries=len(records))
    report["bindings"].update({"config_sha256": _sha256(config_file), "vector_manifest_sha256": vector_metadata["sha256"], "dev_report_sha256": _sha256(dev_file), "performance_report_sha256": _sha256(perf_file), "acceptance_sha256": expected_sha, "acceptance_schema_sha256": expected_schema, "code": _code_binding()})
    report.update({"sealed_metadata": {"sha256": expected_sha, "schema_sha256": expected_schema, "records": int(acceptance_records), "path_stored": False}, "candidate": {"metrics": result["metrics"], "timing_ms": result["timing_ms"], "per_query": result["per_query"], "contracts": result["contracts"]}, "gate": {"passed": passed, "checks": checks}, "runtime": runtime, "acceptance_authorized": False, "formal_profile_after_attempt": "p1", "receipt_path": _display(receipt_file), "next_stage": "review_and_authorize_atomic_enable" if passed else "stop_keep_p1", "p2_4_control": {"loaded": False, "rerun": False, "reusable": False}})
    return _write_report(report_file, report)


__all__ = [
    "P25RepairError",
    "load_p25_manifest",
    "load_p25_plan",
    "load_p25_suite",
    "run_p25_acceptance",
    "run_p25_dev",
    "run_p25_performance",
    "_cold_gate",
    "_dev_gate",
    "_p1_non_regression_gate",
    "_timing_gate",
    "_warm_gate",
]
