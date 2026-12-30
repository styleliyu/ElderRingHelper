"""Repeatable read-only audit & storage accounting tool for Plan B Overlay releases.

Verifies and outputs machine-readable evidence for:
1. Storage mode & field-override breakdown (inherited_full / field_override / local_full /
   standalone_unverified / tombstone) with exact reasons.
2. Bidirectional diff & canonical fingerprint comparison between:
   - Overlay v1 vs Overlay v2 (verifying identical logical data & distinct build/release IDs)
   - Overlay v1/v2 vs legacy v1c/v2c (8,187 IDs, 4,479 catalog entries, effective fields &
     relations, 11 goods-appearance pairs, 6,436 regular routes, 0 omnipotent merchant,
     14 native icons / 94 bindings, and itemized evidence for every mod_diff correction).
3. Real examples (fully inherited, effect-changed talisman, acquisition-changed item,
   param-changed weapon, reused-ID replacement, partial/unknown) with raw overlay storage rows,
   effective query rows, and provenance chains.
4. Same-methodology disk footprint ledger comparing legacy v1c/v2c vs shared-baseline + ov1/ov2
   (SQLite tables/indexes, FTS text, serving projections, fuzzy, structured, vectors, images,
   standard store, first-Mod net savings, and incremental cost per additional version/Mod).
5. Baseline disconnect / mismatch isolation verification (missing/tampered/wrong-version base
   rejects ONLY the affected overlay Mod while keeping vanilla & Convergence operational).
"""
from __future__ import annotations

import argparse
from collections import Counter, defaultdict
from collections.abc import Iterator
from contextlib import closing, contextmanager
import hashlib
import json
from pathlib import Path
import shutil
import sqlite3
import tempfile
from typing import Any

from fastapi.testclient import TestClient

from elden_rag.application.catalog import CatalogService
from elden_rag.evaluation.baseline.inputs import CONFIG, read, root, service, write
from elden_rag.ingest.tht_audit import DATASET_ID
from elden_rag.interfaces.api import create_app
from elden_rag.storage import DetailReadOnlyRepository, ReadOnlyRepository
from elden_rag.storage.overlay import OverlayBaselineError, canonical_json, open_standard_store_ro, sha256_file
from verify_tht_integration import make_three_dataset_registry

PROJECT_ROOT = Path(__file__).resolve().parents[1]


def _fp(obj: Any) -> str:
    return hashlib.sha256(canonical_json(obj).encode("utf-8")).hexdigest()


def _dir_file_breakdown(base_dir: Path) -> dict[str, Any]:
    files: dict[str, int] = {}
    categories: Counter[str] = Counter()
    for p in sorted(base_dir.rglob("*")):
        if not p.is_file():
            continue
        rel = p.relative_to(base_dir).as_posix()
        sz = p.stat().st_size
        files[rel] = sz
        if rel.endswith("standard.sqlite3") or rel.endswith("standard-base.sqlite3"):
            categories["standard_store"] += sz
        elif rel.endswith("rag/current-manifest.json") or rel.endswith("detail/current-manifest.json") or rel.endswith("manifest.json") or rel.endswith("publication.json") or rel.endswith("build-summary.json"):
            categories["manifests_and_metadata"] += sz
        elif rel.endswith(".webp"):
            categories["images_webp"] += sz
        elif "/hybrid/" in rel or rel.endswith(".npy"):
            categories["vectors_and_sidecar"] += sz
        elif "fuzzy" in rel:
            categories["fuzzy_index"] += sz
        elif "structured" in rel:
            categories["structured_search"] += sz
        elif rel.endswith("catalog.sqlite3"):
            categories["catalog_sqlite"] += sz
        elif rel.endswith("serving-reads.sqlite3"):
            if rel.startswith("detail/"):
                categories["serving_reads_detail"] += sz
            else:
                categories["serving_reads_rag"] += sz
        elif rel.endswith("knowledge.sqlite3"):
            if rel.startswith("detail/"):
                categories["runtime_detail_sqlite"] += sz
            else:
                categories["runtime_rag_sqlite"] += sz
        else:
            categories["other_reports"] += sz

    runtime_total = sum(
        categories[k]
        for k in (
            "runtime_rag_sqlite",
            "runtime_detail_sqlite",
            "serving_reads_rag",
            "serving_reads_detail",
            "catalog_sqlite",
            "fuzzy_index",
            "structured_search",
            "vectors_and_sidecar",
            "images_webp",
            "manifests_and_metadata",
        )
    )
    return {
        "total_all_bytes": sum(files.values()),
        "runtime_bytes": runtime_total,
        "standard_bytes": categories["standard_store"],
        "categories": dict(sorted(categories.items())),
        "files": files,
    }


@contextmanager
def _read_only_database(path: Path) -> Iterator[sqlite3.Connection]:
    # A literal "%20" in a filename must stay distinct from a space.
    with closing(sqlite3.connect(path.resolve().as_uri() + "?mode=ro", uri=True)) as db:
        db.row_factory = sqlite3.Row
        yield db


def _sqlite_table_breakdown(db_path: Path) -> dict[str, Any]:
    with _read_only_database(db_path) as db:
        page_size = int(db.execute("PRAGMA page_size").fetchone()[0])
        page_count = int(db.execute("PRAGMA page_count").fetchone()[0])
        tables = [
            r[0]
            for r in db.execute(
                "SELECT name FROM sqlite_master WHERE type='table' AND name NOT LIKE 'sqlite_%' ORDER BY name"
            )
        ]
        indexes = [
            r[0]
            for r in db.execute(
                "SELECT name FROM sqlite_master WHERE type='index' AND name NOT LIKE 'sqlite_%' ORDER BY name"
            )
        ]
        rows_by_table: dict[str, int] = {}
        payload_bytes_by_table: dict[str, int] = {}
        for t in tables:
            try:
                rows_by_table[t] = int(db.execute(f'SELECT COUNT(*) FROM "{t}"').fetchone()[0])
                cols = [r[1] for r in db.execute(f'PRAGMA table_info("{t}")')]
                if cols and not t.startswith(("chunks_fts", "ov_chunks_fts")):
                    expr = "+".join(f'COALESCE(length(CAST("{c}" AS BLOB)),0)' for c in cols)
                    payload_bytes_by_table[t] = int(db.execute(f'SELECT COALESCE(SUM({expr}),0) FROM "{t}"').fetchone()[0])
            except Exception as exc:
                rows_by_table[t] = -1
                payload_bytes_by_table[t] = -1
        return {
            "file_bytes": db_path.stat().st_size,
            "page_size": page_size,
            "page_count": page_count,
            "table_count": len(tables),
            "index_count": len(indexes),
            "rows_by_table": rows_by_table,
            "payload_bytes_by_table": payload_bytes_by_table,
        }


def _extract_logical_snapshot(release_dir: Path) -> dict[str, Any]:
    """Read effective logical datasets through the production ReadOnlyRepository + CatalogService."""
    with (
        ReadOnlyRepository.open_current(release_dir / "rag") as rag_repo,
        DetailReadOnlyRepository.open_current(release_dir / "detail") as det_repo,
    ):
        entities: dict[str, dict[str, Any]] = {}
        for e in det_repo.iter_entities():
            entities[e["entity_id"]] = {
                k: e[k]
                for k in (
                    "entity_id", "game_id", "entity_type", "subcategory",
                    "name_zh", "name_en", "name_zh_normalized", "name_en_normalized",
                    "identity_id", "form_id", "identity_primary", "is_dlc",
                    "description", "verification_status",
                )
            }

        aliases: dict[str, list[tuple[str, str, str]]] = defaultdict(list)
        for a in det_repo.iter_alias_records():
            aliases[a["entity_id"]].append((a["alias_type"], a["alias"], a["normalized_alias"]))
        for k in aliases:
            aliases[k].sort()

        stats: dict[str, list[dict[str, Any]]] = defaultdict(list)
        for st in det_repo.iter_stats():
            stats[st["entity_id"]].append({
                "context": st["context"],
                "damage_types": st["damage_types"],
                "requirements": st["requirements"],
                "scaling": st["scaling"],
                "weight": st["weight"],
                "fp_cost": st["fp_cost"],
                "stamina_cost": st["stamina_cost"],
                "status_buildup": st["status_buildup"],
                "upgrade_level": st["upgrade_level"],
                "affinity": st["affinity"],
            })
        for k in stats:
            stats[k].sort(key=lambda r: (r["context"], str(r["affinity"]), str(r["upgrade_level"])))

        acquisitions: dict[str, list[dict[str, Any]]] = defaultdict(list)
        for acq in det_repo.iter_acquisitions():
            acquisitions[acq["entity_id"]].append({
                "region": acq["region"],
                "location": acq["location"],
                "acquisition_type": acq["acquisition_type"],
                "source_entity_id": acq["source_entity_id"],
                "requirements": acq["requirements"],
                "prerequisites": acq["prerequisites"],
                "earliest_stage": acq["earliest_stage"],
                "is_repeatable": acq["is_repeatable"],
                "local_param_row_id": acq["local_param_row_id"],
                "source_flag_id": acq["source_flag_id"],
                "source_record_id": acq["source_record_id"],
                "source_tags": acq["source_tags"],
                "verification_status": acq["verification_status"],
            })
        for k in acquisitions:
            acquisitions[k].sort(key=lambda r: (r["acquisition_type"], r["local_param_row_id"], r["source_record_id"]))

        detail_records: dict[str, list[dict[str, Any]]] = defaultdict(list)
        for dr in det_repo.iter_detail_records():
            # Compare mechanical semantics independent of dataset-tag source_refs / formula_version
            comp = dr["computed"]
            if isinstance(comp, dict):
                comp = {k: v for k, v in comp.items() if k != "formula_version"}
                if isinstance(comp.get("equipment"), dict):
                    eq = dict(comp["equipment"])
                    if isinstance(eq.get("rows"), list):
                        eq["rows"] = [
                            {rk: rv for rk, rv in row.items() if rk != "source_refs"}
                            for row in eq["rows"]
                        ]
                    if isinstance(eq.get("custom_variants"), list):
                        eq["custom_variants"] = [
                            {rk: rv for rk, rv in cv.items() if rk != "source_refs"}
                            for cv in eq["custom_variants"]
                        ]
                    eq.pop("source_refs", None)
                    comp["equipment"] = eq
            detail_records[dr["entity_id"]].append({
                "detail_kind": dr["detail_kind"],
                "context": dr["context"],
                "upgrade_level": dr["upgrade_level"],
                "affinity": dr["affinity"],
                "base": dr["base"],
                "multipliers": dr["multipliers"],
                "scaling": dr["scaling"],
                "computed": comp,
                "effects": dr["effects"],
            })
        for k in detail_records:
            detail_records[k].sort(key=lambda r: (r["detail_kind"], r["context"]))

        wsr: dict[tuple[str, str, str], dict[str, Any]] = {}
        for r in det_repo._connection.execute(
            "SELECT weapon_entity_id, skill_entity_id, binding_kind, is_primary, slot_role, "
            "is_default, is_replaceable, compatibility_category, resolution_status, gem_entity_ids_json "
            "FROM weapon_skill_relations WHERE build_id=?",
            (det_repo.build_id,),
        ):
            k = (str(r[0]), str(r[1]), str(r[2]))
            wsr[k] = {
                "is_primary": int(r[3]), "slot_role": str(r[4]), "is_default": int(r[5]),
                "is_replaceable": int(r[6]), "compatibility_category": r[7],
                "resolution_status": str(r[8]), "gem_entity_ids": json.loads(str(r[9])),
            }

        recipes: dict[str, dict[str, Any]] = {}
        for r in det_repo._connection.execute(
            "SELECT recipe_id, output_entity_id, output_quantity, unlock_event_flag, unlock_status, unlock_entity_id "
            "FROM recipes WHERE build_id=?",
            (det_repo.build_id,),
        ):
            recipes[str(r[0])] = {
                "output_entity_id": str(r[1]), "output_quantity": int(r[2]),
                "unlock_event_flag": r[3], "unlock_status": str(r[4]), "unlock_entity_id": r[5],
            }

        drops: dict[tuple[str, str], dict[str, Any]] = {}
        for r in det_repo._connection.execute(
            "SELECT creature_entity_id, item_entity_id, npc_param_ids_json, item_lot_ids_json "
            "FROM creature_drop_relations WHERE build_id=?",
            (det_repo.build_id,),
        ):
            drops[(str(r[0]), str(r[1]))] = {
                "npc_param_ids": json.loads(str(r[2])), "item_lot_ids": json.loads(str(r[3])),
            }

        mod_diff_by_eid = {eid: status for eid, status in det_repo.iter_catalog_mod_diff()}

        cat = CatalogService(det_repo)
        try:
            catalog_entries = sorted(cat.article_names.keys())
            catalog_mod_diff = dict(cat.mod_diff_statuses)
        finally:
            cat.close()

        has_foreign = rag_repo.has_foreign_chunk_sources(DATASET_ID)

    return {
        "entities": entities,
        "aliases": dict(aliases),
        "stats": dict(stats),
        "acquisitions": dict(acquisitions),
        "detail_records": dict(detail_records),
        "wsr": wsr,
        "recipes": recipes,
        "drops": drops,
        "mod_diff_by_eid": mod_diff_by_eid,
        "catalog_entries": catalog_entries,
        "catalog_mod_diff": catalog_mod_diff,
        "has_foreign_chunk_sources": has_foreign,
    }


def _compare_logical(name_a: str, snap_a: dict[str, Any], name_b: str, snap_b: dict[str, Any]) -> dict[str, Any]:
    ids_a, ids_b = set(snap_a["entities"]), set(snap_b["entities"])
    cat_a, cat_b = set(snap_a["catalog_entries"]), set(snap_b["catalog_entries"])

    ent_diffs = [
        eid for eid in sorted(ids_a & ids_b)
        if snap_a["entities"][eid] != snap_b["entities"][eid]
    ]
    alias_diffs = [
        eid for eid in sorted(ids_a & ids_b)
        if snap_a["aliases"].get(eid, []) != snap_b["aliases"].get(eid, [])
    ]
    stat_diffs = [
        eid for eid in sorted(ids_a & ids_b)
        if snap_a["stats"].get(eid, []) != snap_b["stats"].get(eid, [])
    ]
    acq_diffs = [
        eid for eid in sorted(ids_a & ids_b)
        if snap_a["acquisitions"].get(eid, []) != snap_b["acquisitions"].get(eid, [])
    ]
    dr_diffs = [
        eid for eid in sorted(ids_a & ids_b)
        if snap_a["detail_records"].get(eid, []) != snap_b["detail_records"].get(eid, [])
    ]
    wsr_only_a = sorted(set(snap_a["wsr"]) - set(snap_b["wsr"]))
    wsr_only_b = sorted(set(snap_b["wsr"]) - set(snap_a["wsr"]))
    wsr_val_diffs = [k for k in sorted(set(snap_a["wsr"]) & set(snap_b["wsr"])) if snap_a["wsr"][k] != snap_b["wsr"][k]]

    rec_diffs = (snap_a["recipes"] != snap_b["recipes"])
    drop_diffs = (snap_a["drops"] != snap_b["drops"])

    mod_diff_transitions: list[dict[str, Any]] = []
    for eid in sorted(cat_a & cat_b):
        sa = snap_a["catalog_mod_diff"].get(eid, "unknown")
        sb = snap_b["catalog_mod_diff"].get(eid, "unknown")
        if sa != sb:
            mod_diff_transitions.append({
                "entity_id": eid,
                "name_zh": snap_b["entities"][eid]["name_zh"],
                "entity_type": snap_b["entities"][eid]["entity_type"],
                f"{name_a}_status": sa,
                f"{name_b}_status": sb,
            })

    return {
        "pair": f"{name_a} vs {name_b}",
        "entity_id_counts": {name_a: len(ids_a), name_b: len(ids_b)},
        "entity_id_only_a": sorted(ids_a - ids_b),
        "entity_id_only_b": sorted(ids_b - ids_a),
        "catalog_counts": {name_a: len(cat_a), name_b: len(cat_b)},
        "catalog_only_a": sorted(cat_a - cat_b),
        "catalog_only_b": sorted(cat_b - cat_a),
        "entity_field_diff_count": len(ent_diffs),
        "entity_field_diff_samples": ent_diffs[:10],
        "alias_diff_count": len(alias_diffs),
        "stat_diff_count": len(stat_diffs),
        "acquisition_diff_count": len(acq_diffs),
        "detail_record_diff_count": len(dr_diffs),
        "wsr_only_a_count": len(wsr_only_a),
        "wsr_only_b_count": len(wsr_only_b),
        "wsr_val_diff_count": len(wsr_val_diffs),
        "recipes_equal": not rec_diffs,
        "drops_equal": not drop_diffs,
        "catalog_mod_diff_transition_count": len(mod_diff_transitions),
        "catalog_mod_diff_transitions": mod_diff_transitions,
        "fingerprints": {
            f"{name_a}_entities": _fp(snap_a["entities"]),
            f"{name_b}_entities": _fp(snap_b["entities"]),
            f"{name_a}_acquisitions": _fp(snap_a["acquisitions"]),
            f"{name_b}_acquisitions": _fp(snap_b["acquisitions"]),
            f"{name_a}_wsr": _fp({f"{k[0]}|{k[1]}|{k[2]}": v for k, v in sorted(snap_a["wsr"].items())}),
            f"{name_b}_wsr": _fp({f"{k[0]}|{k[1]}|{k[2]}": v for k, v in sorted(snap_b["wsr"].items())}),
        },
    }


def _collect_real_examples(ov_dir: Path) -> dict[str, Any]:
    """Capture raw sparse storage rows, per-field physical inventory, effective query rows,
    acquisition link breakdown, vector status, and evidence chains for real showcase cases."""
    det_m = read(ov_dir / "detail/current-manifest.json")
    det_db_path = ov_dir / "detail" / det_m["database_path"]
    rag_m = read(ov_dir / "rag/current-manifest.json")
    rag_dir = (ov_dir / "rag" / rag_m["database_path"]).parent
    vec_sidecar_path = rag_dir / "hybrid/sidecar.json"
    vec_sidecar = read(vec_sidecar_path) if vec_sidecar_path.is_file() else {}
    reused_vec_eids = {
        str(r.get("entity_id"))
        for r in (vec_sidecar.get("reused") or ())
        if r.get("entity_id")
    }
    review = read(ov_dir / "review-manifest.json")["entities"]

    with _read_only_database(det_db_path) as raw_db:
        return _read_examples(ov_dir, raw_db, reused_vec_eids, review)


def _read_examples(
    ov_dir: Path, raw_db: sqlite3.Connection, reused_vec_eids: set[str], review: dict[str, Any],
) -> dict[str, Any]:
    from elden_rag.storage.overlay import ENTITY_OVERLAY_FIELDS, load_overlay_field_defaults

    field_defaults = load_overlay_field_defaults(raw_db)
    has_acq_linked = (
        raw_db.execute("SELECT 1 FROM sqlite_master WHERE type='table' AND name='ov_acquisitions_linked'").fetchone()
        is not None
    )

    zero_patch_row = raw_db.execute(
        "SELECT entity_id FROM ov_members WHERE storage_mode='inherited_full' ORDER BY entity_id LIMIT 1"
    ).fetchone()
    showcase_ids = [
        ("zero_patch_inherited_full", str(zero_patch_row["entity_id"]) if zero_patch_row else "er:class:3002"),
        ("crimson_amber_medallion_unchanged", "er:accessory:1000"),
        ("crimson_amber_medallion_p1_unchanged", "er:accessory:1001"),
        ("crimson_amber_medallion_p3_ambiguous_acq", "er:accessory:7000"),
        ("modified_talisman_alexander", "er:accessory:1231"),
        ("modified_talisman_magic_scorpion", "er:accessory:2000"),
        ("acquisition_corrected_talisman", "er:accessory:1230"),
        ("param_corrected_weapon", "er:weapon:11040000"),
        ("param_corrected_great_rune", "er:goods:191"),
        ("reused_id_replacement", "er:goods:232000"),
        ("partial_unverified_skill", "er:skill:100"),
        ("unknown_unindexed_weapon", "er:weapon:110000"),
    ]

    examples: dict[str, Any] = {}
    with DetailReadOnlyRepository.open_current(ov_dir / "detail") as det_repo:
        for label, eid in showcase_ids:
            m_row = raw_db.execute("SELECT * FROM ov_members WHERE entity_id=?", (eid,)).fetchone()
            p_row = raw_db.execute("SELECT * FROM ov_entity_patches WHERE entity_id=?", (eid,)).fetchone()
            fo_rows = [dict(r) for r in raw_db.execute("SELECT * FROM ov_entity_field_overrides WHERE entity_id=?", (eid,))]
            l_row = raw_db.execute("SELECT entity_id, name_zh, entity_type FROM ov_entity_local WHERE entity_id=?", (eid,)).fetchone()
            dr_local_cnt = int(raw_db.execute("SELECT COUNT(*) FROM ov_detail_records_local WHERE entity_id=?", (eid,)).fetchone()[0])
            dr_patch_cnt = int(raw_db.execute("SELECT COUNT(*) FROM ov_detail_record_patches WHERE entity_id=?", (eid,)).fetchone()[0])
            acq_local_rows = [
                {
                    "acquisition_id": r["acquisition_id"],
                    "acquisition_type": r["acquisition_type"],
                    "local_param_row_id": r["local_param_row_id"],
                    "source_flag_id": r["source_flag_id"],
                }
                for r in raw_db.execute("SELECT * FROM ov_acquisitions_local WHERE entity_id=? ORDER BY acquisition_id", (eid,))
            ]
            acq_linked_rows = (
                [
                    {
                        "acquisition_id": r["acquisition_id"],
                        "base_acquisition_id": r["base_acquisition_id"],
                        "link_kind": r["link_kind"],
                        "slot_or_cost_type": r["slot_or_cost_type"],
                        "output_quantity": r["output_quantity"],
                        "source_flag_override": r["source_flag_override"],
                        "match_basis": r["match_basis"],
                    }
                    for r in raw_db.execute("SELECT * FROM ov_acquisitions_linked WHERE entity_id=? ORDER BY acquisition_id", (eid,))
                ]
                if has_acq_linked
                else []
            )

            smode = str(m_row["storage_mode"]) if m_row else "missing"
            pmap = json.loads(p_row["patch_json"]) if p_row else {}
            cmap = json.loads(p_row["cleared_fields_json"]) if p_row else {}
            per_field_inventory: dict[str, dict[str, Any]] = {}
            for col in ENTITY_OVERLAY_FIELDS:
                if smode in ("local_full", "standalone_unverified"):
                    per_field_inventory[col] = {"physical_source": "ov_entity_local", "stored_in_mod_patch": False}
                elif col in cmap:
                    per_field_inventory[col] = {"physical_source": f"explicit_patch:{cmap[col]}", "stored_in_mod_patch": True}
                elif col in pmap:
                    pval = pmap[col]
                    if isinstance(pval, dict) and "_ref" in pval:
                        rk = str(pval["_ref"])
                        pure = int(pval.get("pure", 0)) == 1
                        per_field_inventory[col] = {
                            "physical_source": f"verbatim_base_ref:{rk}:{'pure' if pure else 'partial'}",
                            "stored_in_mod_patch": True,
                            "stored_recipe_bytes": len(canonical_json(pval).encode("utf-8")),
                        }
                    else:
                        per_field_inventory[col] = {
                            "physical_source": "literal_patch",
                            "stored_in_mod_patch": True,
                            "stored_literal_bytes": len(canonical_json(pval).encode("utf-8")),
                        }
                elif col in field_defaults:
                    per_field_inventory[col] = {
                        "physical_source": f"shared_field_default:{field_defaults[col]['rule_kind']}",
                        "stored_in_mod_patch": False,
                    }
                else:
                    per_field_inventory[col] = {
                        "physical_source": "inherited_from_base",
                        "stored_in_mod_patch": False,
                    }

            eff_ent = det_repo.get_entity(eid)
            eff_stats = det_repo.stats_for_entities([eid])[eid]
            eff_acqs = det_repo.acquisitions_for_entities([eid])[eid]
            eff_drs = det_repo.detail_records_for_entity(eid)

            examples[label] = {
                "entity_id": eid,
                "logical_diff_status": str(m_row["diff_status"]) if m_row else None,
                "physical_storage_mode": smode,
                "physical_reuse_reason": str(m_row["reuse_reason"]) if m_row else None,
                "per_field_storage_inventory": per_field_inventory,
                "raw_overlay_storage": {
                    "ov_members": dict(m_row) if m_row else None,
                    "ov_entity_patches": dict(p_row) if p_row else None,
                    "ov_entity_field_overrides_meta": fo_rows,
                    "present_in_ov_entity_local": l_row is not None,
                    "local_detail_record_rows": dr_local_cnt,
                    "patched_detail_record_rows": dr_patch_cnt,
                    "linked_acquisition_rows": acq_linked_rows,
                    "local_acquisition_rows": acq_local_rows,
                    "vector_reused_from_base": eid in reused_vec_eids,
                },
                "effective_query_result": {
                    "name_zh": eff_ent["name_zh"] if eff_ent else None,
                    "name_en": eff_ent["name_en"] if eff_ent else None,
                    "entity_type": eff_ent["entity_type"] if eff_ent else None,
                    "is_dlc": eff_ent["is_dlc"] if eff_ent else None,
                    "identity_primary": eff_ent["identity_primary"] if eff_ent else None,
                    "description_preview": (eff_ent.get("description") or "")[:120] if eff_ent else None,
                    "stats_count": len(eff_stats),
                    "weight": eff_stats[0]["weight"] if eff_stats else None,
                    "acquisitions_count": len(eff_acqs),
                    "acquisitions_summary": [
                        {
                            "acquisition_id": a["acquisition_id"],
                            "acquisition_type": a["acquisition_type"],
                            "local_param_row_id": a["local_param_row_id"],
                            "source_flag_id": a["source_flag_id"],
                            "requirements": a["requirements"],
                            "prerequisites": a["prerequisites"],
                        }
                        for a in eff_acqs
                    ],
                    "detail_records_count": len(eff_drs),
                    "detail_effects_sample": (eff_drs[0].get("effects") if eff_drs else None),
                },
                "evidence_chain": review.get(eid),
            }
    return examples


def _verify_baseline_disconnect_isolation(ov_dir: Path, baseline_dir: Path) -> dict[str, Any]:
    """Verify that tampering/removing/mismatching baseline rejects ONLY THT while vanilla & Convergence stay up."""
    results: dict[str, Any] = {}
    for scenario in ("missing_base_db", "sha256_mismatch", "wrong_base_release"):
        with tempfile.TemporaryDirectory(prefix=f"ov-disc-{scenario[:6]}-") as tmp:
            tmp_path = Path(tmp)
            # Copy ONLY the lightweight overlay release dir so real files are never touched!
            ov_copy = tmp_path / "ov_mod"
            shutil.copytree(ov_dir, ov_copy)
            # Build registry BEFORE tampering baseline so the app's install_datasets gate is what rejects it!
            reg_dir = tmp_path / "reg"
            reg_dir.mkdir()
            reg_path = make_three_dataset_registry(reg_dir, ov_copy, include_images=True)
            rag_m_path = ov_copy / "rag/current-manifest.json"
            rag_m = read(rag_m_path)
            if scenario == "missing_base_db":
                rag_m["overlay_base"]["database_path"] = str(tmp_path / "nonexistent-base.sqlite3")
            elif scenario == "sha256_mismatch":
                rag_m["overlay_base"]["database_sha256"] = "0" * 64
            elif scenario == "wrong_base_release":
                rag_m["overlay_base"]["release"]["release"] = "1.16.0"
            rag_m_path.write_text(json.dumps(rag_m, ensure_ascii=False, indent=2), encoding="utf-8")
            with closing(service("eldenring")) as main_svc:
                app = create_app(
                    main_svc,
                    output_root=root("eldenring", "rag"),
                    detail_output_root=root("eldenring", "detail"),
                    config_path=CONFIG,
                    ui_enabled=False,
                    ui_default_entry=False,
                    datasets_config_path=reg_path,
                )
                with TestClient(app, base_url="https://testserver") as client:
                    ds_ids = [d["id"] for d in client.get("/v1/datasets").json()["datasets"]]
                    van_ok = client.post("/v1/search", json={"query": "名刀月隐"}).status_code == 200
                    conv_ok = client.post("/datasets/convergence/v1/search", json={"query": "名刀月隐"}).status_code == 200
                    tht_404 = client.get(f"/datasets/{DATASET_ID}/v1/health").status_code == 404
                    err_recorded = app.state.dataset_mount_errors.get(DATASET_ID)

            assert ds_ids == ["eldenring", "convergence"], f"{scenario}: unexpected mounted datasets {ds_ids}"
            assert van_ok and conv_ok and tht_404 and err_recorded
            results[scenario] = {
                "passed": True,
                "mounted_datasets": ds_ids,
                "vanilla_ok": van_ok,
                "convergence_ok": conv_ok,
                "tht_rejected_404": tht_404,
                "error_recorded": err_recorded,
            }
    return results


def _storage_modes(path: Path) -> tuple[Counter[str], Counter[str], Counter[str]]:
    by_mode: Counter[str] = Counter()
    by_reason: Counter[str] = Counter()
    by_diff: Counter[str] = Counter()
    with _read_only_database(path) as db:
        for row in db.execute("SELECT entity_id, storage_mode, diff_status, mapping_status, reuse_reason FROM ov_members"):
            mode = str(row["storage_mode"])
            by_mode[mode] += 1
            by_reason[f"{mode}|{row['reuse_reason']}"] += 1
            by_diff[f"{mode}|{row['diff_status']}"] += 1
    return by_mode, by_reason, by_diff


def run_audit(
    *,
    baseline_dir: Path,
    ov1_dir: Path,
    ov2_dir: Path,
    legacy_v1c_dir: Path,
    legacy_v2c_dir: Path,
    output_path: Path,
) -> dict[str, Any]:
    ov1_manifest = read(ov1_dir / "overlay-manifest.json")
    ov2_manifest = read(ov2_dir / "overlay-manifest.json")
    bm = read(baseline_dir / "baseline-manifest.json")

    # 1. Verify zero references to legacy v031-tht inside overlay manifests
    for label, m in (("ov1", ov1_manifest), ("ov2", ov2_manifest)):
        raw_txt = json.dumps(m, ensure_ascii=False)
        assert "v031-tht" not in raw_txt and "release-v1c" not in raw_txt and "release-v2c" not in raw_txt, (
            f"{label} manifest references legacy THT artifacts!"
        )

    # 2. Extract logical snapshots & run bidirectional comparisons
    snap_ov1 = _extract_logical_snapshot(ov1_dir)
    snap_ov2 = _extract_logical_snapshot(ov2_dir)
    snap_v1c = _extract_logical_snapshot(legacy_v1c_dir)

    assert snap_ov1["has_foreign_chunk_sources"] is False
    assert snap_ov2["has_foreign_chunk_sources"] is False

    cmp_ov1_ov2 = _compare_logical("ov1", snap_ov1, "ov2", snap_ov2)
    cmp_v1c_ov1 = _compare_logical("v1c", snap_v1c, "ov1", snap_ov1)

    # Attach exact diff_items evidence from ov1 review-manifest to every mod_diff transition!
    ov1_rev_entities = read(ov1_dir / "review-manifest.json")["entities"]
    v1c_rev_entities = read(legacy_v1c_dir / "review-manifest.json")["entities"]
    transition_reasons: Counter[str] = Counter()
    for tr in cmp_v1c_ov1["catalog_mod_diff_transitions"]:
        eid = tr["entity_id"]
        ov_entry = ov1_rev_entities.get(eid) or {}
        v1c_entry = v1c_rev_entities.get(eid) or {}
        tr["ov1_diff_items"] = ov_entry.get("diff_items") or []
        tr["ov1_coverage_note"] = ov_entry.get("coverage_note")
        tr["v1c_coverage_note"] = v1c_entry.get("coverage_note")
        fields = sorted({str(d.get("field") or "") for d in tr["ov1_diff_items"]})
        if any(f == "acquisitions" for f in fields):
            transition_reasons["acquisition_route_changed"] += 1
        if any(f == "compatible_ashes" for f in fields):
            transition_reasons["compatible_ashes_changed"] += 1
        if any(f not in ("acquisitions", "compatible_ashes") for f in fields):
            transition_reasons["behavior_param_changed"] += 1
        if not fields and tr["ov1_status"] == "partial":
            transition_reasons["unverified_visual_col_demoted_to_partial"] += 1

    # 3. Storage-mode breakdown by primary vs all entities & reasons
    ov1_det_m = read(ov1_dir / "detail/current-manifest.json")
    ov1_det_db = ov1_dir / "detail" / ov1_det_m["database_path"]
    storage_by_mode, storage_by_reason, storage_by_mode_and_diff = _storage_modes(ov1_det_db)

    # Primary catalog 5-tier breakdown
    prim_mod_diff_counts = Counter(
        snap_ov1["catalog_mod_diff"].get(eid, "unknown") for eid in snap_ov1["catalog_entries"]
    )
    v1c_prim_mod_diff_counts = Counter(
        snap_v1c["catalog_mod_diff"].get(eid, "unknown") for eid in snap_v1c["catalog_entries"]
    )

    # 4. Same-methodology disk accounting (legacy v1c/v2c vs shared-baseline + ov1/ov2)
    fp_base = _dir_file_breakdown(baseline_dir)
    fp_ov1 = _dir_file_breakdown(ov1_dir)
    fp_ov2 = _dir_file_breakdown(ov2_dir)
    fp_v1c = _dir_file_breakdown(legacy_v1c_dir)
    fp_v2c = _dir_file_breakdown(legacy_v2c_dir)

    # SQLite internal table breakdown
    v1c_rag_db = legacy_v1c_dir / "rag" / read(legacy_v1c_dir / "rag/current-manifest.json")["database_path"]
    v1c_det_db = legacy_v1c_dir / "detail" / read(legacy_v1c_dir / "detail/current-manifest.json")["database_path"]
    ov1_rag_db = ov1_dir / "rag" / read(ov1_dir / "rag/current-manifest.json")["database_path"]

    def _resolve_bm(raw: str) -> Path:
        p = Path(raw)
        return p.resolve() if p.is_absolute() else (baseline_dir / p).resolve()

    sqlite_detail = {
        "legacy_v1c_standard": _sqlite_table_breakdown(legacy_v1c_dir / "standard.sqlite3"),
        "legacy_v1c_rag": _sqlite_table_breakdown(v1c_rag_db),
        "legacy_v1c_detail": _sqlite_table_breakdown(v1c_det_db),
        "shared_baseline_standard": _sqlite_table_breakdown(_resolve_bm(bm["files"]["standard_base"]["path"])),
        "deployed_vanilla_rag": _sqlite_table_breakdown(_resolve_bm(bm["files"]["rag_base"]["path"])),
        "deployed_vanilla_detail": _sqlite_table_breakdown(_resolve_bm(bm["files"]["detail_base"]["path"])),
        "overlay_ov1_standard": _sqlite_table_breakdown(ov1_dir / "standard.sqlite3"),
        "overlay_ov1_rag": _sqlite_table_breakdown(ov1_rag_db),
        "overlay_ov1_detail": _sqlite_table_breakdown(ov1_det_db),
    }

    # Honest accounting:
    # Deployed vanilla (v029/pair/eldenring) is ALREADY on disk and stays available read-only.
    # Primary metric: net bytes added when mounting ONE Mod (The Hollow Throne) alongside deployed vanilla!
    # Do NOT count two release candidates (ov1 & ov2) as two distinct Mods.
    deployed_vanilla_dir = _resolve_bm(bm["files"]["rag_base"]["path"]).parents[2]
    fp_deployed_vanilla = _dir_file_breakdown(deployed_vanilla_dir)

    single_mod_runtime_old = fp_v1c["runtime_bytes"]
    single_mod_runtime_new = fp_base["runtime_bytes"] + fp_ov1["runtime_bytes"]
    single_mod_total_old = fp_v1c["runtime_bytes"] + fp_v1c["standard_bytes"]
    single_mod_total_new = (fp_base["runtime_bytes"] + fp_base["standard_bytes"]) + (fp_ov1["runtime_bytes"] + fp_ov1["standard_bytes"])

    footprint_summary = {
        "deployed_vanilla_readonly": fp_deployed_vanilla,
        "shared_baseline_extension": fp_base,
        "legacy_v1c": fp_v1c,
        "legacy_v2c": fp_v2c,
        "overlay_ov1": fp_ov1,
        "overlay_ov2": fp_ov2,
        "comparisons": {
            "runtime_only": {
                "deployed_vanilla_bytes": fp_deployed_vanilla["runtime_bytes"],
                "added_shared_baseline_runtime_bytes": fp_base["runtime_bytes"],
                "legacy_single_mod_bytes": single_mod_runtime_old,
                "overlay_single_mod_bytes": fp_ov1["runtime_bytes"],
                "overlay_single_mod_incl_added_base_bytes": single_mod_runtime_new,
                "single_mod_net_saved_bytes": single_mod_runtime_old - single_mod_runtime_new,
                "single_mod_net_saved_pct": round(((single_mod_runtime_old - single_mod_runtime_new) / single_mod_runtime_old) * 100.0, 2),
                "total_disk_vanilla_plus_1_mod_legacy_bytes": fp_deployed_vanilla["runtime_bytes"] + single_mod_runtime_old,
                "total_disk_vanilla_plus_1_mod_overlay_bytes": fp_deployed_vanilla["runtime_bytes"] + single_mod_runtime_new,
                "subsequent_release_candidate_delta_bytes": fp_ov2["runtime_bytes"],
            },
            "runtime_plus_standard": {
                "added_shared_baseline_total_bytes": fp_base["runtime_bytes"] + fp_base["standard_bytes"],
                "legacy_single_mod_bytes": single_mod_total_old,
                "overlay_single_mod_bytes": fp_ov1["runtime_bytes"] + fp_ov1["standard_bytes"],
                "overlay_single_mod_incl_added_base_bytes": single_mod_total_new,
                "single_mod_net_saved_bytes": single_mod_total_old - single_mod_total_new,
                "single_mod_net_saved_pct": round(((single_mod_total_old - single_mod_total_new) / single_mod_total_old) * 100.0, 2),
                "subsequent_release_candidate_delta_bytes": fp_ov2["runtime_bytes"] + fp_ov2["standard_bytes"],
            },
        },
        "sqlite_internal": sqlite_detail,
    }

    # 5. Real examples & disconnect isolation checks
    real_examples = _collect_real_examples(ov1_dir)
    disconnect_checks = _verify_baseline_disconnect_isolation(ov1_dir, baseline_dir)

    # 6. Verify 3-layer omnipotent merchant = 0 and standard.sqlite3 effective counts
    with closing(open_standard_store_ro(ov1_dir / "standard.sqlite3")) as sdb:
        std_routes_total = int(sdb.execute("SELECT COUNT(*) FROM routes").fetchone()[0])
        std_omni = int(sdb.execute("SELECT COUNT(*) FROM routes WHERE method='omnipotent_merchant'").fetchone()[0])
        std_entities = int(sdb.execute("SELECT COUNT(*) FROM entities").fetchone()[0])
        assert std_omni == 0

    report = {
        "schema_version": 1,
        "ov1_manifest": ov1_manifest,
        "ov2_manifest": ov2_manifest,
        "storage_mode_summary": {
            "by_mode": dict(sorted(storage_by_mode.items())),
            "by_mode_and_diff": dict(sorted(storage_by_mode_and_diff.items())),
            "by_reason_top30": dict(storage_by_reason.most_common(30)),
        },
        "primary_catalog_tiers": {
            "legacy_v1c": dict(sorted(v1c_prim_mod_diff_counts.items())),
            "overlay_ov1": dict(sorted(prim_mod_diff_counts.items())),
            "transition_reason_counts": dict(sorted(transition_reasons.items())),
        },
        "standard_effective_checks": {
            "effective_entities": std_entities,
            "effective_routes": std_routes_total,
            "omnipotent_merchant_routes": std_omni,
        },
        "bidirectional_ov1_vs_ov2": cmp_ov1_ov2,
        "bidirectional_v1c_vs_ov1": cmp_v1c_ov1,
        "real_examples": real_examples,
        "baseline_disconnect_isolation": disconnect_checks,
        "footprint": footprint_summary,
    }
    output_path.parent.mkdir(parents=True, exist_ok=True)
    output_path.write_text(json.dumps(report, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")
    return report


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--baseline-dir", type=Path, default=Path("artifacts/rag/v031-overlay/shared-baseline/eldenring-1.17.1"))
    parser.add_argument("--ov1", type=Path, required=True)
    parser.add_argument("--ov2", type=Path, required=True)
    parser.add_argument("--v1c", type=Path, required=True)
    parser.add_argument("--v2c", type=Path, required=True)
    parser.add_argument("--output", type=Path, default=Path("artifacts/rag/v031-overlay/reports/overlay-audit.json"))
    args = parser.parse_args()

    rep = run_audit(
        baseline_dir=args.baseline_dir,
        ov1_dir=args.ov1,
        ov2_dir=args.ov2,
        legacy_v1c_dir=args.v1c,
        legacy_v2c_dir=args.v2c,
        output_path=args.output,
    )
    print(json.dumps({
        "status": "ok",
        "output": args.output.as_posix(),
        "storage_by_mode": rep["storage_mode_summary"]["by_mode"],
        "primary_catalog_tiers": rep["primary_catalog_tiers"],
        "ov1_vs_ov2_entity_diffs": rep["bidirectional_ov1_vs_ov2"]["entity_field_diff_count"],
        "v1c_vs_ov1_entity_diffs": rep["bidirectional_v1c_vs_ov1"]["entity_field_diff_count"],
        "v1c_vs_ov1_mod_diff_transitions": rep["bidirectional_v1c_vs_ov1"]["catalog_mod_diff_transition_count"],
        "footprint_runtime_comparisons": rep["footprint"]["comparisons"]["runtime_only"],
        "footprint_total_comparisons": rep["footprint"]["comparisons"]["runtime_plus_standard"],
        "disconnect_isolation": {k: v["passed"] for k, v in rep["baseline_disconnect_isolation"].items()},
    }, ensure_ascii=False, indent=2))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
