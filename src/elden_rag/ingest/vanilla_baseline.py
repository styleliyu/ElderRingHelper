"""Build the shared Vanilla 1.17.1 baseline extension once for all overlay Mods.

Binds strictly to:
- Exact locked vanilla release (artifacts/rag/v029/pair/eldenring) rag & detail hashes
- Exact vanilla 1.17.1 regulation.bin + zhocn + engus FMGs

Outputs under an ignored shared-baseline directory (counted ONCE across all Mods):
- standard-base.sqlite3
- runtime-rag-base.sqlite3 + rag/current-manifest.json
- runtime-detail-base.sqlite3 + detail/current-manifest.json
- serving-rag-base.sqlite3 (inside rag/<build_id>/serving-reads.sqlite3)
- serving-detail-base.sqlite3 (inside detail/<build_id>/serving-reads.sqlite3)
- fuzzy-base.bin + .json (inside rag/<build_id>/fuzzy-index.bin)
- structured-base.json (inside rag/<build_id>/structured-search.json)
- hybrid-base/ (vectors.npy + sidecar.json + vector-manifest.json + text-hashes.json)
- baseline-manifest.json (complete cryptographic ledger)
"""
from __future__ import annotations

from collections import defaultdict
from contextlib import closing
from hashlib import sha256
import json
from pathlib import Path
import sqlite3
from time import perf_counter
from typing import Any

from elden_rag.application.serving_projection import prepare_search
from elden_rag.domain.dataset import Release, ReleaseSpec
from elden_rag.evaluation.baseline.inputs import current, digest, read as read_json, root, vector_path
from elden_rag.ingest.knowledge import Writer, create_store, release_id
from elden_rag.ingest.tht_adapter import import_regulation_standard
from elden_rag.ingest.tht_projection import _build_vectors, _populate_database, _prepare_fuzzy_index
from elden_rag.storage import DetailReadOnlyRepository, ReadOnlyRepository
from elden_rag.storage.overlay import canonical_json, sha256_file, sha256_text
from elden_rag.storage.serving_reads import prepare as prepare_reads

PROJECT_ROOT = Path(__file__).resolve().parents[3]
_STORAGE_DIR = Path(__file__).resolve().parents[1] / "storage"
_SCHEMA_V1_PATH = _STORAGE_DIR / "schema.sql"
_SCHEMA_V2_PATH = _STORAGE_DIR / "schema_v2.sql"

VANILLA_BASELINE_RULES_VERSION = "vanilla-deployed-baseline-v2-2026-12-21"
VANILLA_LICENSE = "专有游戏基础数据（原版 1.17.1 共享只读基线，仅限本地）"


def _normalize_text(value: str | None) -> str | None:
    if not value:
        return None
    cleaned = " ".join(value.split()).casefold()
    return cleaned or None


def _load_vanilla_snapshot(db: sqlite3.Connection, rel_key: str, release_version: str) -> dict[str, Any]:
    """Extract runtime-projection snapshot from vanilla standard-base.sqlite3."""
    db.row_factory = sqlite3.Row

    sources_by_digest: dict[str, dict[str, Any]] = {}
    for row in db.execute("SELECT digest, metadata FROM sources WHERE release=?", (rel_key,)):
        sources_by_digest[str(row["digest"])] = json.loads(str(row["metadata"]))
    bundles: dict[str, list[dict[str, Any]]] = defaultdict(list)
    for row in db.execute("SELECT bundle, source FROM evidence_sources WHERE release=? ORDER BY bundle, source", (rel_key,)):
        meta = sources_by_digest.get(str(row["source"]))
        if meta is not None:
            bundles[str(row["bundle"])].append(meta)

    def _norm_ref(raw: dict[str, Any]) -> dict[str, Any]:
        source_id = str(raw.get("source_id") or "eldenring:standard")
        path = str(raw.get("path") or f"local://eldenring/{source_id}")
        if not path.startswith("local://"):
            path = f"local://eldenring/{path.lstrip('/')}"
        rids = raw.get("record_ids")
        if not isinstance(rids, list):
            rids = [str(raw["record_id"])] if raw.get("record_id") is not None else []
        return {
            "dataset": "eldenring",
            "source_id": source_id,
            "kind": "fact",
            "path": path,
            "file": str(raw.get("file") or path.removeprefix("local://eldenring/")),
            "table": str(raw["table"]) if raw.get("table") is not None else None,
            "record_ids": [str(x) for x in rids],
            "revision": str(raw.get("revision") or release_version),
            "captured_at": str(raw.get("captured_at") or "2026-12-21"),
            "game_version": release_version,
            "license": VANILLA_LICENSE,
            "usage_restrictions": "local-full",
            "repository_url": None,
            "url": str(raw.get("url") or path),
        }

    display_zh: dict[str, str] = {}
    display_en: dict[str, str] = {}
    aliases_by_entity: dict[str, list[tuple[str, str]]] = defaultdict(list)
    for row in db.execute(
        "SELECT entity, role, language, value FROM names WHERE release=? ORDER BY entity, role, language, value",
        (rel_key,),
    ):
        eid, role, lang, val = str(row["entity"]), str(row["role"]), str(row["language"]), str(row["value"])
        if role == "display" and lang == "zh":
            display_zh[eid] = val
        elif role == "display" and lang == "en":
            display_en[eid] = val
        else:
            aliases_by_entity[eid].append((role, val))

    entities: list[dict[str, Any]] = []
    entity_map: dict[str, dict[str, Any]] = {}
    for row in db.execute(
        "SELECT id, kind, subtype, game_id, identity_id, form, primary_flag, dlc, description, verification, proof "
        "FROM entities WHERE release=? AND kind != 'tombstone' ORDER BY id",
        (rel_key,),
    ):
        eid = str(row["id"])
        zh = display_zh.get(eid)
        en = display_en.get(eid)
        if not zh and not en:
            continue
        raw_refs = bundles.get(str(row["proof"])) or [{"source_id": f"eldenring:entity:{eid}"}]
        ent = {
            "entity_id": eid,
            "game_id": row["game_id"],
            "entity_type": str(row["kind"]),
            "subcategory": str(row["subtype"]),
            "name_zh": zh,
            "name_en": en,
            "name_zh_normalized": _normalize_text(zh),
            "name_en_normalized": _normalize_text(en),
            "identity_id": row["identity_id"],
            "form_id": row["form"],
            "identity_primary": int(row["primary_flag"]),
            "is_dlc": row["dlc"],
            "description": row["description"],
            "verification_status": str(row["verification"]),
            "source_refs": [_norm_ref(r) for r in raw_refs],
        }
        entities.append(ent)
        entity_map[eid] = ent

    meas_by_cfg: dict[str, dict[str, dict[str, float]]] = defaultdict(lambda: defaultdict(dict))
    for row in db.execute("SELECT configuration, category, attribute, magnitude FROM measurements WHERE release=?", (rel_key,)):
        meas_by_cfg[str(row["configuration"])][str(row["category"])][str(row["attribute"])] = float(row["magnitude"])

    stats_rows: list[dict[str, Any]] = []
    seen_stat_keys: set[tuple[str, str]] = set()
    for row in db.execute(
        "SELECT id, entity, context, form, affinity, level, weight, fp_cost, stamina_cost, proof "
        "FROM configurations WHERE release=? "
        "ORDER BY entity, context, CASE WHEN affinity='standard' THEN 0 WHEN affinity IS NULL THEN 1 ELSE 2 END, "
        "COALESCE(level, 0), id",
        (rel_key,),
    ):
        eid, ctx = str(row["entity"]), str(row["context"])
        if eid not in entity_map or (eid, ctx) in seen_stat_keys:
            continue
        seen_stat_keys.add((eid, ctx))
        cfg_id = str(row["id"])
        groups = meas_by_cfg.get(cfg_id, {})
        raw_refs = bundles.get(str(row["proof"])) or [{"source_id": f"eldenring:stat:{eid}"}]
        stats_rows.append({
            "stat_id": cfg_id,
            "entity_id": eid,
            "game_version": release_version,
            "context": ctx,
            "damage_types": groups.get("damage_types") or None,
            "requirements": {k: int(v) for k, v in groups.get("requirements", {}).items()} or None,
            "scaling": groups.get("scaling") or None,
            "weight": row["weight"],
            "fp_cost": row["fp_cost"],
            "stamina_cost": row["stamina_cost"],
            "status_buildup": groups.get("status_buildup") or None,
            "upgrade_level": row["level"],
            "affinity": row["affinity"],
            "source_refs": [_norm_ref(r) for r in raw_refs],
        })

    valid_dk = {"weapon", "ammo", "shield", "armor", "talisman", "sorcery", "incantation", "boss", "creature"}
    detail_records: list[dict[str, Any]] = []
    for row in db.execute(
        "SELECT id, entity, context, level, affinity, kind, base, multipliers, scaling, computed, effects, proof "
        "FROM mechanics WHERE release=? ORDER BY entity, id",
        (rel_key,),
    ):
        eid, dkind = str(row["entity"]), str(row["kind"])
        if eid not in entity_map or dkind not in valid_dk:
            continue
        base_obj = json.loads(str(row["base"]))
        comp_obj = json.loads(str(row["computed"])) if row["computed"] else None
        if dkind in {"weapon", "shield", "ammo"}:
            cats = dict(base_obj.get("categories") or {})
            wep_code = cats.get("wep_type_code")
            if wep_code is not None:
                try:
                    cats["weapon_type"] = int(wep_code)
                except (TypeError, ValueError):
                    pass
            base_obj["categories"] = cats
            gm = base_obj.get("gem_mount_type")
            da = base_obj.get("disable_gem_attr")
            infusion_enabled = bool(dkind != "ammo" and gm in (1, 2) and da == 0)
            if comp_obj is None:
                comp_obj = {}
            if "inputs" not in comp_obj:
                rec_tail = str(entity_map[eid]["game_id"] or eid).rsplit(":", 1)[-1]
                comp_obj["inputs"] = {
                    "context": str(row["context"]),
                    "infusion_enabled": infusion_enabled,
                    "parameter_configuration": rec_tail,
                }
        elif dkind == "armor":
            raw_slots = base_obj.get("armor_slots") or {}
            if raw_slots and "slots" not in base_obj:
                base_obj["slots"] = {
                    "head": bool(raw_slots.get("head")),
                    "body": bool(raw_slots.get("chest") or raw_slots.get("body")),
                    "arms": bool(raw_slots.get("arms")),
                    "legs": bool(raw_slots.get("legs")),
                }
        raw_refs = bundles.get(str(row["proof"])) or [{"source_id": f"eldenring:mech:{eid}"}]
        detail_records.append({
            "detail_record_id": str(row["id"]),
            "entity_id": eid,
            "detail_kind": dkind,
            "game_version": release_version,
            "context": str(row["context"]),
            "upgrade_level": row["level"],
            "affinity": row["affinity"],
            "base": base_obj,
            "multipliers": json.loads(str(row["multipliers"])),
            "scaling": json.loads(str(row["scaling"])),
            "computed": comp_obj,
            "effects": json.loads(str(row["effects"])),
            "source_refs": [_norm_ref(r) for r in raw_refs],
        })

    wsr_rows: list[dict[str, Any]] = []
    default_skill_name_by_weapon: dict[str, str] = {}
    for row in db.execute("SELECT weapon, skill, replaceable, proof FROM defaults WHERE release=? ORDER BY weapon", (rel_key,)):
        wep, sk = str(row["weapon"]), str(row["skill"])
        if wep not in entity_map or sk not in entity_map:
            continue
        default_skill_name_by_weapon[wep] = entity_map[sk]["name_zh"] or entity_map[sk]["name_en"] or sk
        raw_refs = bundles.get(str(row["proof"])) or [{"source_id": f"eldenring:default_skill:{wep}"}]
        wsr_rows.append({
            "relation_id": f"er:wsr:default:{wep}:{sk}",
            "weapon_entity_id": wep,
            "skill_entity_id": sk,
            "binding_kind": "built_in",
            "is_primary": 1,
            "slot_role": "default_active",
            "is_default": 1,
            "is_replaceable": int(row["replaceable"]),
            "compatibility_category": None,
            "resolution_status": "resolved",
            "gem_entity_ids": [],
            "source_refs": [_norm_ref(r) for r in raw_refs],
        })

    compat_grouped: dict[tuple[str, str], dict[str, Any]] = {}
    for row in db.execute(
        "SELECT c.weapon, c.ash, a.skill, c.category, c.proof "
        "FROM compatible_ashes c JOIN ashes a ON (a.release, a.ash)=(c.release, c.ash) "
        "WHERE c.release=? ORDER BY c.weapon, a.skill, c.ash",
        (rel_key,),
    ):
        wep, sk, ash = str(row["weapon"]), str(row["skill"]), str(row["ash"])
        if wep not in entity_map or sk not in entity_map:
            continue
        key = (wep, sk)
        bucket = compat_grouped.get(key)
        if bucket is None:
            raw_refs = bundles.get(str(row["proof"])) or [{"source_id": f"eldenring:compat:{wep}:{ash}"}]
            bucket = {"category": str(row["category"]), "gems": [], "source_refs": [_norm_ref(r) for r in raw_refs]}
            compat_grouped[key] = bucket
        if ash not in bucket["gems"]:
            bucket["gems"].append(ash)
    for (wep, sk), bucket in sorted(compat_grouped.items()):
        wsr_rows.append({
            "relation_id": f"er:wsr:compat:{wep}:{sk}",
            "weapon_entity_id": wep,
            "skill_entity_id": sk,
            "binding_kind": "ash_compatible",
            "is_primary": 0,
            "slot_role": "compatible_candidate",
            "is_default": 0,
            "is_replaceable": 1,
            "compatibility_category": bucket["category"],
            "resolution_status": "resolved",
            "gem_entity_ids": bucket["gems"],
            "source_refs": bucket["source_refs"],
        })

    # Routes & conditions
    conds_by_route: dict[str, dict[str, list[dict[str, Any]]]] = defaultdict(lambda: {"requirements": [], "prerequisites": []})
    for row in db.execute(
        "SELECT route, kind, position, entity, quantity, currency, output_quantity, mapping_status, summary_zh, evidence_id, recipe_id, document_id "
        "FROM conditions WHERE release=? ORDER BY route, kind, position",
        (rel_key,),
    ):
        item = {k: row[k] for k in ("entity", "quantity", "currency", "output_quantity", "mapping_status", "summary_zh", "evidence_id", "recipe_id", "document_id") if row[k] is not None}
        if "entity" in item:
            item["entity_id"] = item.pop("entity")
        conds_by_route[str(row["route"])][str(row["kind"])].append(item)

    acquisitions: list[dict[str, Any]] = []
    for row in db.execute("SELECT * FROM routes WHERE release=? ORDER BY entity, id", (rel_key,)):
        eid = str(row["entity"])
        if eid not in entity_map or str(row["method"]) == "omnipotent_merchant":
            continue
        rid = str(row["id"])
        cond = conds_by_route.get(rid, {"requirements": [], "prerequisites": []})
        raw_refs = bundles.get(str(row["proof"])) or [{"source_id": f"eldenring:route:{rid}"}]
        acquisitions.append({
            "acquisition_id": rid,
            "entity_id": eid,
            "region": row["region"],
            "location": row["location"],
            "acquisition_type": str(row["method"]),
            "source_entity_id": row["provider"] if row["provider"] in entity_map else None,
            "requirements": cond["requirements"] or None,
            "prerequisites": cond["prerequisites"] or None,
            "earliest_stage": row["earliest"],
            "is_repeatable": row["repeatable"],
            "local_param_row_id": str(row["param_row"]),
            "source_flag_id": row["flag"],
            "source_record_id": str(row["record"]),
            "source_tags": json.loads(str(row["tags"])),
            "verification_status": str(row["verification"]),
            "source_refs": [_norm_ref(r) for r in raw_refs],
        })

    # Crafts & ingredients
    recipes: list[dict[str, Any]] = []
    recipe_ingredients: list[dict[str, Any]] = []
    craft_map: dict[str, dict[str, Any]] = {}
    for row in db.execute("SELECT * FROM crafts WHERE release=? ORDER BY id", (rel_key,)):
        prod = str(row["product"])
        if prod not in entity_map:
            continue
        raw_refs = bundles.get(str(row["proof"])) or [{"source_id": f"eldenring:craft:{row['id']}"}]
        unlock_flag = row["unlock_flag"]
        unlock_entity = row["unlock_item"] if row["unlock_item"] in entity_map else None
        if unlock_flag is None:
            unlock_status, unlock_entity = "not_required", None
        elif unlock_entity is not None:
            unlock_status = "mapped"
        else:
            unlock_status = "unmapped"
        rec = {
            "recipe_id": str(row["id"]),
            "output_entity_id": prod,
            "output_game_id": entity_map[prod]["game_id"] or prod,
            "output_name_zh": entity_map[prod]["name_zh"],
            "output_name_en": entity_map[prod]["name_en"],
            "output_quantity": int(row["amount"]),
            "game_version": release_version,
            "unlock_event_flag": unlock_flag,
            "unlock_status": unlock_status,
            "unlock_entity_id": unlock_entity,
            "source_refs": [_norm_ref(r) for r in raw_refs],
        }
        recipes.append(rec)
        craft_map[rec["recipe_id"]] = rec

    for row in db.execute("SELECT * FROM ingredients WHERE release=? ORDER BY recipe, material", (rel_key,)):
        cid, mat = str(row["recipe"]), str(row["material"])
        if cid not in craft_map or mat not in entity_map:
            continue
        rec = craft_map[cid]
        raw_refs = bundles.get(str(row["proof"])) or rec["source_refs"]
        recipe_ingredients.append({
            "relation_id": f"er:ing:{cid}:{mat}",
            "recipe_id": cid,
            "source_entity_id": mat,
            "target_entity_id": rec["output_entity_id"],
            "quantity": int(row["quantity"]),
            "output_quantity": rec["output_quantity"],
            "game_version": release_version,
            "unlock_event_flag": rec["unlock_event_flag"],
            "source_refs": [_norm_ref(r) for r in raw_refs],
        })

    drops: list[dict[str, Any]] = []
    for row in db.execute("SELECT * FROM drops WHERE release=? ORDER BY creature, item", (rel_key,)):
        cr, it = str(row["creature"]), str(row["item"])
        if cr not in entity_map or it not in entity_map:
            continue
        raw_refs = bundles.get(str(row["proof"])) or [{"source_id": f"eldenring:drop:{cr}:{it}"}]
        drops.append({
            "relation_id": f"er:drop:{cr}:{it}",
            "creature_entity_id": cr,
            "item_entity_id": it,
            "npc_param_ids": json.loads(str(row["npc_rows"])),
            "item_lot_ids": json.loads(str(row["lots"])),
            "source_refs": [_norm_ref(r) for r in raw_refs],
        })

    return {
        "entities": entities,
        "entity_map": entity_map,
        "aliases_by_entity": aliases_by_entity,
        "stats_rows": stats_rows,
        "detail_records": detail_records,
        "wsr_rows": wsr_rows,
        "default_skill_name_by_weapon": default_skill_name_by_weapon,
        "acquisitions": acquisitions,
        "recipes": recipes,
        "recipe_ingredients": recipe_ingredients,
        "drops": drops,
        "enrichments": [],
    }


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
