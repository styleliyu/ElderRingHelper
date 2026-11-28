"""Build the paired v0.2.5 Vanilla + Convergence immutable candidates."""
from __future__ import annotations

import argparse
import json
from pathlib import Path
import shutil
import sys

ROOT = Path(__file__).resolve().parents[1]
if str(ROOT / "scripts") not in sys.path:
    sys.path.insert(0, str(ROOT / "scripts"))

import build_convergence_dataset as conv_builder
from build_v024_pair import _build_vectors, _extract_convergence_raw, _project_pair
from elden_rag.application.catalog import CatalogQuery, CatalogService
from elden_rag.application.entry_detail_service import EntryDetailService
from elden_rag.ingest.dataset_diff import compare_datasets, load_entities_from_sqlite, load_param_tables
from elden_rag.storage import DetailReadOnlyRepository


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--output", type=Path, default=ROOT / "artifacts/rag/v0.2.5-candidate")
    parser.add_argument("--vanilla-baseline", type=Path, default=ROOT / "artifacts/rag/v0.2.4-candidate/eldenring")
    parser.add_argument("--convergence-baseline", type=Path, default=ROOT / "artifacts/rag/v0.2.4-candidate/convergence")
    parser.add_argument("--convergence-archive", type=Path, default=ROOT / "artifacts/rag/_compressed-data-2026-11-12/convergence-raw-20261025.zip")
    parser.add_argument("--runtime-manifest", type=Path, default=Path(r"D:\Tools\elden-rag\p2_3-onnx-fp32\runtime-manifest.json"))
    parser.add_argument("--skip-convergence-rebuild", action="store_true")
    parser.add_argument("--keep-stage", action="store_true")
    args = parser.parse_args()

    out = args.output.resolve()
    out.mkdir(parents=True, exist_ok=True)

    # 1. Rebuild Convergence canonical candidate with v0.2.5 guide/flask improvements
    conv_stage = out / "convergence-stage"
    raw_dir = _extract_convergence_raw(args.convergence_archive.resolve(), out / "_raw_convergence")
    if not args.skip_convergence_rebuild or not (conv_stage / "dataset.json").is_file():
        if conv_stage.exists():
            shutil.rmtree(conv_stage)
        print(json.dumps({"phase": "convergence_canonical_start", "raw": str(raw_dir)}), flush=True)
        conv_builder.build(raw_dir, conv_stage, ROOT)

    # 2. Compute Vanilla <-> Convergence diff (now including SwordArtsParam + EquipParamGem)
    with DetailReadOnlyRepository.open_current(args.vanilla_baseline / "detail") as v_repo:
        v_db_path = v_repo.database_path
    with DetailReadOnlyRepository.open_current(conv_stage / "detail") as c_repo:
        c_db_path = c_repo.database_path

    v_records = load_entities_from_sqlite(v_db_path)
    c_records = load_entities_from_sqlite(c_db_path)

    v_tables = load_param_tables(
        ROOT / "data/sources/eldenring-local-params/extracted",
        ROOT / "data/sources/eldenring-local-params/regulation-bin",
    )
    c_tables = load_param_tables(raw_dir / "decoded/regulation-bin")
    conv_diffs, vanilla_diffs, diff_report = compare_datasets(
        v_records,
        c_records,
        vanilla_tables=v_tables,
        mod_tables=c_tables,
    )
    print(json.dumps({"phase": "dataset_diff_done", "report": diff_report["counts_by_status"]}), flush=True)

    # 3. Project Vanilla v0.2.5 (refreshing dataset_diff enrichments; 12 classes already present in v0.2.4 baseline)
    vanilla_out = out / "eldenring"
    if vanilla_out.exists():
        shutil.rmtree(vanilla_out)
    v_rag_id, v_detail_id = _project_pair(
        args.vanilla_baseline / "rag",
        args.vanilla_baseline / "detail",
        vanilla_out,
        tag="v0.2.5-vanilla-diff",
        new_enrichments=vanilla_diffs,
    )
    # Pre-create empty onnx-runtime mountpoint so read-only container bind mount never fails
    (vanilla_out / "rag/onnx-runtime").mkdir(parents=True, exist_ok=True)
    v_vec = _build_vectors(
        vanilla_out / "rag",
        source_rag_root=args.vanilla_baseline / "rag",
        runtime_manifest=args.runtime_manifest,
        plan_id="v0.2.5-vanilla-hybrid",
    )
    print(json.dumps({"phase": "vanilla_done", "rag": v_rag_id, "detail": v_detail_id, "vectors": v_vec}), flush=True)

    # 4. Project Convergence v0.2.5 with refreshed dataset_diff enrichments + vector reuse
    conv_out = out / "convergence"
    if conv_out.exists():
        shutil.rmtree(conv_out)
    c_rag_id, c_detail_id = _project_pair(
        conv_stage / "rag",
        conv_stage / "detail",
        conv_out,
        tag="v0.2.5-convergence-diff",
        new_enrichments=conv_diffs,
    )
    c_vec = _build_vectors(
        conv_out / "rag",
        source_rag_root=args.convergence_baseline / "rag",
        runtime_manifest=args.runtime_manifest,
        plan_id="v0.2.5-convergence-hybrid",
    )
    print(json.dumps({"phase": "convergence_done", "rag": c_rag_id, "detail": c_detail_id, "vectors": c_vec}), flush=True)

    # 5. Verification checks on both built candidates
    with DetailReadOnlyRepository.open_current(vanilla_out / "detail") as v_repo:
        v_cat = CatalogService(v_repo)
        try:
            v_total = v_cat.browse(CatalogQuery())["total"]
            v_classes = v_cat.browse(CatalogQuery(entity_types=("class",)))
        finally:
            v_cat.close()

    with DetailReadOnlyRepository.open_current(conv_out / "detail") as c_repo:
        c_cat = CatalogService(c_repo)
        c_detail_svc = EntryDetailService(c_repo)
        try:
            c_total = c_cat.browse(CatalogQuery())["total"]
            c_classes = c_cat.browse(CatalogQuery(entity_types=("class",)))
            c_changed = c_cat.browse(CatalogQuery(mod_diff="changed"))["total"]
            c_legacy_flask = c_repo.get_entity("er:goods:200")
            c_active_flask = c_repo.get_entity("er:goods:1001")
            c_skill_diff = c_detail_svc.get_detail("er:skill:100")
            c_class_3007 = c_detail_svc.get_detail("er:class:3007")
            c_class_3000 = c_detail_svc.get_detail("er:class:3000")
        finally:
            c_cat.close()

    # Check convergence class guide binding coverage
    stage_report = json.loads((conv_stage / "data/reports/convergence_build_report.json").read_text(encoding="utf-8")) if (conv_stage / "data/reports/convergence_build_report.json").is_file() else {}
    summary = {
        "eldenring": {
            "rag_build_id": v_rag_id,
            "detail_build_id": v_detail_id,
            "rag_db_bytes": (vanilla_out / "rag" / v_rag_id / "knowledge.sqlite3").stat().st_size,
            "detail_db_bytes": (vanilla_out / "detail" / v_detail_id / "knowledge.sqlite3").stat().st_size,
            "vectors": v_vec,
        },
        "convergence": {
            "rag_build_id": c_rag_id,
            "detail_build_id": c_detail_id,
            "rag_db_bytes": (conv_out / "rag" / c_rag_id / "knowledge.sqlite3").stat().st_size,
            "detail_db_bytes": (conv_out / "detail" / c_detail_id / "knowledge.sqlite3").stat().st_size,
            "vectors": c_vec,
        },
        "diff_report": diff_report,
        "checks": {
            "vanilla_catalog_total": v_total,
            "vanilla_classes": v_classes["total"],
            "convergence_catalog_total": c_total,
            "convergence_classes": c_classes["total"],
            "convergence_changed_total": c_changed,
            "convergence_legacy_flask_removed": c_legacy_flask is None,
            "convergence_active_flask_present": c_active_flask is not None,
            "convergence_skill_100_diff": any(s.kind == "dataset_diff" for s in c_skill_diff.sections),
            "convergence_class_3007_name": c_class_3007.entry.name_zh,
            "convergence_class_3000_name": c_class_3000.entry.name_zh,
            "vanilla_onnx_placeholder_exists": (vanilla_out / "rag/onnx-runtime").is_dir(),
        },
        "stage_report": stage_report,
    }
    (out / "v025-build-summary.json").write_text(json.dumps(summary, ensure_ascii=False, indent=2), encoding="utf-8")
    print(json.dumps({"phase": "v025_build_complete", "checks": summary["checks"], "diff_status": diff_report["counts_by_status"]}, ensure_ascii=False), flush=True)

    if not args.keep_stage:
        for temp in (out / "_raw_convergence", conv_stage):
            if temp.exists():
                shutil.rmtree(temp)
        print(json.dumps({"phase": "temp_cleaned"}), flush=True)


if __name__ == "__main__":
    main()
