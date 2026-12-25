"""Build the shared offline standard baseline and bind the existing vanilla runtime in place."""
from __future__ import annotations

import json
from pathlib import Path
from time import perf_counter
from typing import Any

from elden_rag.domain.dataset import Release, ReleaseSpec
from elden_rag.evaluation.baseline.inputs import current, root
from elden_rag.ingest.knowledge import Writer, create_store, release_id
from elden_rag.ingest.tht_adapter import import_regulation_standard
from elden_rag.storage.overlay import canonical_json, sha256_file

PROJECT_ROOT = Path(__file__).resolve().parents[4]
VANILLA_BASELINE_RULES_VERSION = "vanilla-deployed-baseline-v2-2026-12-21"
VANILLA_LICENSE = "专有游戏基础数据（原版 1.17.1 共享只读基线，仅限本地）"


def build_vanilla_shared_baseline(
    *,
    output_dir: Path,
    vanilla_decoded_dir: Path,
    vanilla_zh_dir: Path,
    vanilla_en_dir: Path,
    build_vectors: bool = True,
) -> dict[str, Any]:
    """Build the shared Vanilla 1.17.1 baseline extension once under output_dir."""
    t0 = perf_counter()
    output_dir = output_dir.resolve()
    if (output_dir / "baseline-manifest.json").exists():
        raise FileExistsError(f"vanilla shared baseline already exists: {output_dir}")

    van_rag_root = root("eldenring", "rag").resolve()
    van_det_root = root("eldenring", "detail").resolve()
    van_rag_cur = current("eldenring", "rag")
    van_det_cur = current("eldenring", "detail")
    van_rag_db = (van_rag_root / van_rag_cur["database_path"]).resolve()
    van_det_db = (van_det_root / van_det_cur["database_path"]).resolve()
    van_rag_sha = sha256_file(van_rag_db)
    van_det_sha = sha256_file(van_det_db)
    van_release_ver = str(van_det_cur["options"]["detail_game_version"])
    reg_bin = (vanilla_decoded_dir / "regulation.bin").resolve()
    reg_dir = (vanilla_decoded_dir / "regulation-bin").resolve()
    reg_sha = sha256_file(reg_bin)

    output_dir.mkdir(parents=True, exist_ok=True)
    standard_path = output_dir / "standard-base.sqlite3"
    base_rel = Release(game="eldenring", dataset="eldenring", release=van_release_ver)
    base_rel_key = release_id(base_rel)

    # 1. Build ONLY the canonical offline Vanilla 1.17.1 standard-base.sqlite3
    #    (Runtime RAG/Detail/Serving/Fuzzy/Structured bind directly to the ALREADY-DEPLOYED
    #     vanilla release with ZERO runtime duplication!)
    with create_store(standard_path) as db:
        db.execute("PRAGMA cache_size=-65536")
        db.execute("PRAGMA temp_store=MEMORY")
        w = Writer(
            db,
            ReleaseSpec(
                identity=base_rel,
                scope="snapshot",
                languages=("zh-CN", "en"),
                label_en="Base Game 1.17.1 Shared Baseline",
            ),
        )
        imp = import_regulation_standard(
            w,
            reg_bin=reg_bin,
            reg_dir=reg_dir,
            zh_dir=vanilla_zh_dir,
            en_dir=vanilla_en_dir,
            tw_dir=None,
            dataset_id="eldenring",
            release_version=van_release_ver,
            formula_version=f"eldenring-{van_release_ver}-shared-v2",
            license_str=VANILLA_LICENSE,
            usage_restrictions="local-full",
            identity_namespace="eldenring",
            route_prefix="er",
        )
        # Strip repeated per-row source_refs inside mechanics.computed.equipment.rows
        # (provenance stays bound in mechanics.proof -> evidence_sources; eliminates ~68 MiB bloat)
        updates: list[tuple[str, str, str]] = []
        for row in db.execute("SELECT id, computed FROM mechanics WHERE release=? AND computed IS NOT NULL", (base_rel_key,)):
            comp = json.loads(str(row[1]))
            eq = comp.get("equipment") if isinstance(comp, dict) else None
            if isinstance(eq, dict) and isinstance(eq.get("rows"), list):
                changed = False
                new_rows = []
                for er in eq["rows"]:
                    if isinstance(er, dict) and "source_refs" in er:
                        new_rows.append({k: v for k, v in er.items() if k != "source_refs"})
                        changed = True
                    else:
                        new_rows.append(er)
                if changed:
                    eq["rows"] = new_rows
                    updates.append((canonical_json(comp), base_rel_key, str(row[0])))
        if updates:
            db.executemany("UPDATE mechanics SET computed=? WHERE release=? AND id=?", updates)
        w.bind(van_rag_sha, van_det_sha)
        db.commit()
        db.execute("VACUUM")
        print(
            f"[vanilla-baseline] compact standard-base built in {perf_counter()-t0:.1f}s: "
            f"{imp['totals']['entities']} entities, {standard_path.stat().st_size:,d} B",
            flush=True,
        )

    std_sha = sha256_file(standard_path)

    # 2. Directly bind ALREADY-DEPLOYED vanilla runtime files (ZERO duplicate runtime baseline!)
    rag_serving = van_rag_db.with_name("serving-reads.sqlite3")
    det_serving = van_det_db.with_name("serving-reads.sqlite3")
    fuzzy_bin = van_rag_db.with_name("fuzzy-index.bin")
    structured_json = van_rag_db.with_name("structured-search.json")
    vec_manifest = van_rag_db.parent / "hybrid/vector-manifest.json"

    def _rel_or_abs(p: Path) -> str:
        try:
            return p.relative_to(PROJECT_ROOT).as_posix()
        except ValueError:
            return p.as_posix()

    manifest = {
        "schema_version": 2,
        "rules_version": VANILLA_BASELINE_RULES_VERSION,
        "runtime_baseline_mode": "deployed_vanilla_direct_reuse",
        "runtime_added_baseline_bytes": 0,
        "game": "eldenring",
        "dataset": "eldenring",
        "release": van_release_ver,
        "locked_vanilla_binding": {
            "rag_root": _rel_or_abs(van_rag_root),
            "detail_root": _rel_or_abs(van_det_root),
            "rag_build_id": van_rag_cur["active_build_id"],
            "rag_database_sha256": van_rag_sha,
            "detail_build_id": van_det_cur["active_build_id"],
            "detail_database_sha256": van_det_sha,
        },
        "source_inputs": {
            "regulation_sha256": reg_sha,
            "regulation_version": "11711000",
        },
        "files": {
            "standard_base": {
                "path": standard_path.relative_to(output_dir).as_posix(),
                "sha256": std_sha,
                "release_id": base_rel_key,
                "bytes": standard_path.stat().st_size,
                "reused_deployed_vanilla": False,
                "layer": "offline_standard_build_only",
            },
            "rag_base": {
                "path": van_rag_db.as_posix(),
                "manifest_path": (van_rag_root / "current-manifest.json").as_posix(),
                "rag_root": van_rag_root.as_posix(),
                "build_id": van_rag_cur["active_build_id"],
                "sha256": van_rag_sha,
                "bytes": van_rag_db.stat().st_size,
                "reused_deployed_vanilla": True,
            },
            "detail_base": {
                "path": van_det_db.as_posix(),
                "manifest_path": (van_det_root / "current-manifest.json").as_posix(),
                "detail_root": van_det_root.as_posix(),
                "build_id": van_det_cur["active_build_id"],
                "sha256": van_det_sha,
                "bytes": van_det_db.stat().st_size,
                "reused_deployed_vanilla": True,
            },
            "serving_rag_base": {
                "path": rag_serving.as_posix(),
                "sha256": sha256_file(rag_serving),
                "bytes": rag_serving.stat().st_size,
                "reused_deployed_vanilla": True,
            },
            "serving_detail_base": {
                "path": det_serving.as_posix(),
                "sha256": sha256_file(det_serving),
                "bytes": det_serving.stat().st_size,
                "reused_deployed_vanilla": True,
            },
            "fuzzy_base": {
                "path": fuzzy_bin.as_posix(),
                "sha256": sha256_file(fuzzy_bin),
                "bytes": fuzzy_bin.stat().st_size,
                "reused_deployed_vanilla": True,
            },
            "structured_base": {
                "path": structured_json.as_posix(),
                "sha256": sha256_file(structured_json),
                "bytes": structured_json.stat().st_size,
                "reused_deployed_vanilla": True,
            },
            "hybrid_base": {
                "manifest_path": vec_manifest.as_posix() if vec_manifest.exists() else None,
                "manifest_sha256": sha256_file(vec_manifest) if vec_manifest.exists() else None,
                "text_hashes_path": None,
                "text_hashes_sha256": None,
                "reused_deployed_vanilla": True,
            },
        },
        "counts": {
            "standard_entities": imp["totals"]["entities"],
        },
        "elapsed_seconds": round(perf_counter() - t0, 2),
    }
    manifest_path = output_dir / "baseline-manifest.json"
    manifest_path.write_text(json.dumps(manifest, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")
    return manifest
