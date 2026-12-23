"""Project The Hollow Throne (重回巅峰) canonical standard store into servable RAG/Detail databases.

All projected runtime records strictly originate from the verified standard-mode
knowledge store and Stage-3 reviewed diff/inheritance manifest:
- Zero tombstones leak into runtime entities/catalog.
- Zero foreign dataset sources appear in RAG chunks (dataset='the-hollow-throne').
- Omnipotent grace merchant rows (id>=9080000) are already dropped at ingest in tht_adapter;
  projection retains a defensive filter so none can ever enter runtime acquisitions.
- Only reviewed inherited English names populate name_en; unreviewed/reused-ID entries stay None.
"""
from __future__ import annotations

from collections import defaultdict
from contextlib import closing
from hashlib import sha256
import json
from pathlib import Path
import sqlite3
from typing import Any

from elden_rag.application.serving_projection import prepare_catalog, prepare_search
from elden_rag.domain.dataset import Release
from elden_rag.domain.entry_detail import DatasetDiffSection, StartingClassSection
from elden_rag.ingest.knowledge import release_id
from elden_rag.ingest.mechanics import (
    build_mechanic_search_text,
    declaration_to_dataset_diff_section,
    declaration_to_entity_and_enrichment,
    load_mechanic_declarations,
    load_tutorial_claims,
)
from elden_rag.ingest.tht_adapter import THT_LICENSE, THT_RELEASE_VERSION
from elden_rag.ingest.tht_audit import DATASET_ID
from elden_rag.storage import ReadOnlyRepository

_STORAGE_DIR = Path(__file__).resolve().parents[1] / "storage"
_SCHEMA_V1_PATH = _STORAGE_DIR / "schema.sql"
_SCHEMA_V2_PATH = _STORAGE_DIR / "schema_v2.sql"
_PROJECT_ROOT = Path(__file__).resolve().parents[3]

_VALID_DETAIL_KINDS = frozenset({"weapon", "ammo", "shield", "armor", "talisman", "sorcery", "incantation", "boss", "creature"})
_VALID_DIFF_STATUSES = frozenset({"added", "modified", "unchanged", "partial"})
_FILTERED_ACQUISITION_METHODS = frozenset({"omnipotent_merchant"})


def _sha256_text(text: str) -> str:
    return sha256(text.encode("utf-8")).hexdigest()


def _sha256_file(path: Path) -> str:
    h = sha256()
    with path.open("rb") as fh:
        for chunk in iter(lambda: fh.read(1 << 20), b""):
            h.update(chunk)
    return h.hexdigest()


def _canonical_json(value: Any) -> str:
    return json.dumps(value, ensure_ascii=False, sort_keys=True, separators=(",", ":"))


def _normalize_text(value: str | None) -> str | None:
    if not value:
        return None
    cleaned = " ".join(value.split()).casefold()
    return cleaned or None


def _evidence_refs_by_bundle(db: sqlite3.Connection, rel_key: str) -> dict[str, list[dict[str, Any]]]:
    sources_by_digest: dict[str, dict[str, Any]] = {}
    for row in db.execute("SELECT digest, metadata FROM sources WHERE release=?", (rel_key,)):
        sources_by_digest[str(row["digest"])] = json.loads(str(row["metadata"]))

    bundles: dict[str, list[dict[str, Any]]] = defaultdict(list)
    for row in db.execute("SELECT bundle, source FROM evidence_sources WHERE release=? ORDER BY bundle, source", (rel_key,)):
        meta = sources_by_digest.get(str(row["source"]))
        if meta is not None:
            bundles[str(row["bundle"])].append(meta)
    return bundles


def _normalize_runtime_source_ref(raw: dict[str, Any], release_version: str) -> dict[str, Any]:
    """Rewrite a standard-store source ref into runtime schema source_ref with strict dataset ownership."""
    source_id = str(raw.get("source_id") or raw.get("source") or "tht:standard")
    if not source_id.startswith(("tht:", "the-hollow-throne:", "dataset-diff:the-hollow-throne:")):
        source_id = f"tht:{source_id}"
    path = str(raw.get("path") or raw.get("locator") or f"local://{DATASET_ID}/{source_id}")
    if not path.startswith("local://"):
        path = f"local://{DATASET_ID}/{path.lstrip('/')}"
    table = raw.get("table")
    record_id = raw.get("record_id")
    record_ids = raw.get("record_ids")
    if not isinstance(record_ids, list):
        record_ids = [str(record_id)] if record_id is not None else []
    revision = str(raw.get("revision") or release_version)
    url = str(raw.get("url") or path)
    return {
        "dataset": DATASET_ID,
        "source_id": source_id,
        "kind": "fact",
        "path": path,
        "file": str(raw.get("file") or path.removeprefix(f"local://{DATASET_ID}/")),
        "table": str(table) if table is not None else None,
        "record_ids": [str(x) for x in record_ids],
        "revision": revision,
        "captured_at": str(raw.get("captured_at") or "2026-12-20"),
        "game_version": release_version,
        "license": "专有游戏与 Mod 内容",
        "usage_restrictions": "local-full",
        "repository_url": None,
        "url": url,
    }


def _dedup_refs(refs: list[dict[str, Any]]) -> list[dict[str, Any]]:
    seen: set[tuple[str, str | None, tuple[str, ...]]] = set()
    out: list[dict[str, Any]] = []
    for ref in refs:
        key = (ref["source_id"], ref["table"], tuple(ref["record_ids"]))
        if key not in seen:
            seen.add(key)
            out.append(ref)
    return out


def _load_standard_snapshot(
    standard_store_path: Path | None,
    review_manifest: dict[str, Any],
    release_version: str,
    *,
    standard_db: sqlite3.Connection | None = None,
) -> dict[str, Any]:
    owner = Release(game="eldenring", dataset=DATASET_ID, release=release_version)
    rel_key = release_id(owner)

    def _read_from(db: sqlite3.Connection) -> dict[str, Any]:
        nonlocal rel_key
        db.row_factory = sqlite3.Row
        rel_row = db.execute("SELECT id, baseline FROM releases WHERE id=?", (rel_key,)).fetchone()
        if rel_row is None:
            # Allow projecting from a store whose release version differs from target release_version (e.g. v2 rehearsal)
            rel_row = db.execute(
                "SELECT id, baseline FROM releases WHERE dataset=? ORDER BY version DESC LIMIT 1",
                (DATASET_ID,),
            ).fetchone()
            if rel_row is None:
                raise ValueError(f"dataset {DATASET_ID} release not found in {standard_store_path}")
            rel_key = str(rel_row["id"])
        base_rel_key = str(rel_row["baseline"]) if rel_row["baseline"] else None

        bundles = _evidence_refs_by_bundle(db, rel_key)

        # Base release names for cross-dataset diff cards (paired_name_zh / paired_name_en)
        base_names: dict[str, dict[str, str]] = defaultdict(dict)
        if base_rel_key:
            for row in db.execute(
                "SELECT entity, language, value FROM names WHERE release=? AND role='display'",
                (base_rel_key,),
            ):
                base_names[str(row["entity"])][str(row["language"])] = str(row["value"])

        # Names & aliases for THT entities
        display_zh: dict[str, str] = {}
        display_en: dict[str, str] = {}
        aliases_by_entity: dict[str, list[tuple[str, str]]] = defaultdict(list)
        for row in db.execute(
            "SELECT entity, role, language, value FROM names WHERE release=? ORDER BY entity, role, language, value",
            (rel_key,),
        ):
            eid = str(row["entity"])
            role = str(row["role"])
            lang = str(row["language"])
            val = str(row["value"])
            if role == "display" and lang == "zh":
                display_zh[eid] = val
            elif role == "display" and lang == "en":
                display_en[eid] = val
            else:
                aliases_by_entity[eid].append((role, val))

        # Reviewed inherited English names from resolved_fields / review manifest
        review_entities: dict[str, dict[str, Any]] = review_manifest.get("entities") or {}
        for eid, rmeta in review_entities.items():
            inh = rmeta.get("inherited_name_en")
            if inh and eid not in display_en:
                display_en[eid] = str(inh)
        # Also honor resolved_fields in standard store if present
        for row in db.execute(
            "SELECT entity, value FROM resolved_fields WHERE release=? AND state='known' "
            "AND json_extract(slot, '$.field')='name_en'",
            (rel_key,),
        ):
            eid = str(row["entity"])
            if eid not in display_en and row["value"]:
                val = json.loads(str(row["value"]))
                if isinstance(val, str) and val.strip():
                    display_en[eid] = val.strip()

        # Entities (strictly exclude tombstones!)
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
            raw_refs = bundles.get(str(row["proof"])) or [{"source_id": f"tht:entity:{eid}"}]
            norm_refs = _dedup_refs([_normalize_runtime_source_ref(r, release_version) for r in raw_refs])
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
                "source_refs": norm_refs,
            }
            entities.append(ent)
            entity_map[eid] = ent

        # Measurements grouped by configuration id
        meas_by_cfg: dict[str, dict[str, dict[str, float]]] = defaultdict(lambda: defaultdict(dict))
        for row in db.execute(
            "SELECT configuration, category, attribute, magnitude FROM measurements WHERE release=?",
            (rel_key,),
        ):
            meas_by_cfg[str(row["configuration"])][str(row["category"])][str(row["attribute"])] = float(row["magnitude"])

        # Select one canonical base stat row per (entity, context) for runtime `stats` table
        # (full 0..25 upgrade & all-affinity matrix lives inside detail_records.computed_json).
        stats_rows: list[dict[str, Any]] = []
        seen_stat_keys: set[tuple[str, str]] = set()
        cfg_rows = db.execute(
            "SELECT id, entity, context, form, affinity, level, weight, fp_cost, stamina_cost, proof "
            "FROM configurations WHERE release=? "
            "ORDER BY entity, context, CASE WHEN affinity='standard' THEN 0 WHEN affinity IS NULL THEN 1 ELSE 2 END, "
            "COALESCE(level, 0), id",
            (rel_key,),
        ).fetchall()
        for row in cfg_rows:
            eid = str(row["entity"])
            ctx = str(row["context"])
            if eid not in entity_map or (eid, ctx) in seen_stat_keys:
                continue
            seen_stat_keys.add((eid, ctx))
            cfg_id = str(row["id"])
            groups = meas_by_cfg.get(cfg_id, {})
            raw_refs = bundles.get(str(row["proof"])) or [{"source_id": f"tht:stat:{eid}"}]
            norm_refs = [_normalize_runtime_source_ref(r, release_version) for r in raw_refs]
            stats_rows.append(
                {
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
                    "source_refs": norm_refs,
                }
            )

        # Detail records from mechanics
        detail_records: list[dict[str, Any]] = []
        for row in db.execute(
            "SELECT id, entity, context, level, affinity, kind, base, multipliers, scaling, computed, effects, proof "
            "FROM mechanics WHERE release=? ORDER BY entity, id",
            (rel_key,),
        ):
            eid = str(row["entity"])
            dkind = str(row["kind"])
            if eid not in entity_map or dkind not in _VALID_DETAIL_KINDS:
                continue
            base_obj = json.loads(str(row["base"]))
            comp_obj = json.loads(str(row["computed"])) if row["computed"] else None

            # Normalize weapon_type to numeric Param code & populate computed.inputs.infusion_enabled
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
                # detail_repository.iter_catalog_armor_slots expects $.slots.{head,body,arms,legs}
                raw_slots = base_obj.get("armor_slots") or {}
                if raw_slots and "slots" not in base_obj:
                    base_obj["slots"] = {
                        "head": bool(raw_slots.get("head")),
                        "body": bool(raw_slots.get("chest") or raw_slots.get("body")),
                        "arms": bool(raw_slots.get("arms")),
                        "legs": bool(raw_slots.get("legs")),
                    }

            raw_refs = bundles.get(str(row["proof"])) or [{"source_id": f"tht:mech:{eid}"}]
            norm_refs = [_normalize_runtime_source_ref(r, release_version) for r in raw_refs]
            detail_records.append(
                {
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
                    "source_refs": norm_refs,
                }
            )

        # Weapon skill relations: defaults + compatible_ashes -> ashes -> skill
        wsr_rows: list[dict[str, Any]] = []
        default_skill_name_by_weapon: dict[str, str] = {}
        for row in db.execute(
            "SELECT weapon, skill, replaceable, proof FROM defaults WHERE release=? ORDER BY weapon",
            (rel_key,),
        ):
            wep = str(row["weapon"])
            sk = str(row["skill"])
            if wep not in entity_map or sk not in entity_map:
                continue
            default_skill_name_by_weapon[wep] = entity_map[sk]["name_zh"] or entity_map[sk]["name_en"] or sk
            raw_refs = bundles.get(str(row["proof"])) or [{"source_id": f"tht:default_skill:{wep}"}]
            norm_refs = [_normalize_runtime_source_ref(r, release_version) for r in raw_refs]
            wsr_rows.append(
                {
                    "relation_id": f"tht:wsr:default:{wep}:{sk}",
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
                    "source_refs": norm_refs,
                }
            )

        compat_grouped: dict[tuple[str, str], dict[str, Any]] = {}
        for row in db.execute(
            "SELECT c.weapon, c.ash, a.skill, c.category, c.proof "
            "FROM compatible_ashes c JOIN ashes a ON (a.release, a.ash)=(c.release, c.ash) "
            "WHERE c.release=? ORDER BY c.weapon, a.skill, c.ash",
            (rel_key,),
        ):
            wep = str(row["weapon"])
            sk = str(row["skill"])
            ash = str(row["ash"])
            if wep not in entity_map or sk not in entity_map:
                continue
            key = (wep, sk)
            bucket = compat_grouped.get(key)
            if bucket is None:
                raw_refs = bundles.get(str(row["proof"])) or [{"source_id": f"tht:compat:{wep}:{ash}"}]
                norm_refs = [_normalize_runtime_source_ref(r, release_version) for r in raw_refs]
                bucket = {
                    "category": str(row["category"]),
                    "gems": [],
                    "source_refs": norm_refs,
                }
                compat_grouped[key] = bucket
            if ash not in bucket["gems"]:
                bucket["gems"].append(ash)

        for (wep, sk), bucket in sorted(compat_grouped.items()):
            wsr_rows.append(
                {
                    "relation_id": f"tht:wsr:compat:{wep}:{sk}",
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
                }
            )

        # Acquisitions: strictly filter out omnipotent_merchant (reserved for future Mod-mechanics feature)
        conds_by_route: dict[str, dict[str, list[dict[str, Any]]]] = defaultdict(lambda: {"requirements": [], "prerequisites": []})
        for row in db.execute(
            "SELECT route, kind, position, entity, quantity, currency, output_quantity, mapping_status, summary_zh, evidence_id, recipe_id, document_id "
            "FROM conditions WHERE release=? ORDER BY route, kind, position",
            (rel_key,),
        ):
            item: dict[str, Any] = {}
            for col in ("entity", "quantity", "currency", "output_quantity", "mapping_status", "summary_zh", "evidence_id", "recipe_id", "document_id"):
                val = row[col]
                if val is not None:
                    item["entity_id" if col == "entity" else col] = val
            if item:
                conds_by_route[str(row["route"])][str(row["kind"])].append(item)

        acquisitions: list[dict[str, Any]] = []
        for row in db.execute(
            "SELECT id, entity, method, provider, region, location, earliest, repeatable, param_row, flag, record, tags, verification, proof "
            "FROM routes WHERE release=? ORDER BY id",
            (rel_key,),
        ):
            method = str(row["method"])
            if method in _FILTERED_ACQUISITION_METHODS:
                continue
            eid = str(row["entity"])
            if eid not in entity_map:
                continue
            # Reused IDs can still have unreachable vanilla map and shop rows.
            if (method != "author_guide"
                    and "reused_id_review" in review_entities.get(eid, {}).get("compared_dimensions", [])):
                continue
            provider = str(row["provider"]) if row["provider"] and str(row["provider"]) in entity_map else None
            rid = str(row["id"])
            c = conds_by_route.get(rid, {"requirements": [], "prerequisites": []})
            raw_refs = bundles.get(str(row["proof"])) or [{"source_id": f"tht:route:{rid}"}]
            norm_refs = [_normalize_runtime_source_ref(r, release_version) for r in raw_refs]
            acquisitions.append(
                {
                    "acquisition_id": rid,
                    "entity_id": eid,
                    "region": row["region"],
                    "location": row["location"],
                    "acquisition_type": method,
                    "source_entity_id": provider,
                    "requirements": c["requirements"] or None,
                    "prerequisites": c["prerequisites"] or None,
                    "earliest_stage": row["earliest"],
                    "is_repeatable": row["repeatable"],
                    "local_param_row_id": str(row["param_row"]),
                    "source_flag_id": row["flag"],
                    "source_record_id": str(row["record"]),
                    "source_tags": json.loads(str(row["tags"])),
                    "verification_status": str(row["verification"]),
                    "source_refs": norm_refs,
                }
            )

        # Crafts & ingredients -> recipes & recipe_ingredients
        recipes: list[dict[str, Any]] = []
        recipe_ingredients: list[dict[str, Any]] = []
        valid_recipe_ids: set[str] = set()
        for row in db.execute(
            "SELECT id, product, amount, version, unlock_flag, unlock_status, unlock_item, proof "
            "FROM crafts WHERE release=? ORDER BY id",
            (rel_key,),
        ):
            prod = str(row["product"])
            if prod not in entity_map:
                continue
            rec_id = str(row["id"])
            unlock_flag = row["unlock_flag"]
            unlock_item = str(row["unlock_item"]) if row["unlock_item"] and str(row["unlock_item"]) in entity_map else None
            if unlock_flag is None:
                unlock_status = "not_required"
                unlock_item = None
            elif unlock_item is not None:
                unlock_status = "mapped"
            else:
                unlock_status = "unmapped"
                unlock_item = None
            raw_refs = bundles.get(str(row["proof"])) or [{"source_id": f"tht:recipe:{rec_id}"}]
            norm_refs = _dedup_refs([_normalize_runtime_source_ref(r, release_version) for r in raw_refs])
            out_ent = entity_map[prod]
            recipes.append(
                {
                    "recipe_id": rec_id,
                    "output_entity_id": prod,
                    "output_game_id": str(out_ent["game_id"] or prod),
                    "output_name_zh": out_ent["name_zh"],
                    "output_name_en": out_ent["name_en"],
                    "output_quantity": int(row["amount"]),
                    "game_version": release_version,
                    "unlock_event_flag": unlock_flag,
                    "unlock_status": unlock_status,
                    "unlock_entity_id": unlock_item,
                    "source_refs": norm_refs,
                }
            )
            valid_recipe_ids.add(rec_id)

        recipe_by_id = {r["recipe_id"]: r for r in recipes}
        ing_pos: dict[str, int] = defaultdict(int)
        for row in db.execute(
            "SELECT recipe, material, quantity, proof FROM ingredients WHERE release=? ORDER BY recipe, material",
            (rel_key,),
        ):
            rec_id = str(row["recipe"])
            mat = str(row["material"])
            if rec_id not in valid_recipe_ids or mat not in entity_map:
                continue
            ing_pos[rec_id] += 1
            rec = recipe_by_id[rec_id]
            raw_refs = bundles.get(str(row["proof"])) or [{"source_id": f"tht:ingredient:{rec_id}:{mat}"}]
            norm_refs = [_normalize_runtime_source_ref(r, release_version) for r in raw_refs]
            recipe_ingredients.append(
                {
                    "relation_id": f"{rec_id}:ingredient:{ing_pos[rec_id]}",
                    "recipe_id": rec_id,
                    "source_entity_id": mat,
                    "target_entity_id": rec["output_entity_id"],
                    "quantity": int(row["quantity"]),
                    "output_quantity": rec["output_quantity"],
                    "game_version": release_version,
                    "unlock_event_flag": rec["unlock_event_flag"],
                    "source_refs": norm_refs,
                }
            )

        # Enemy drops
        drops: list[dict[str, Any]] = []
        for row in db.execute(
            "SELECT creature, item, npc_rows, lots, proof FROM drops WHERE release=? ORDER BY creature, item",
            (rel_key,),
        ):
            creature = str(row["creature"])
            item = str(row["item"])
            if creature not in entity_map or item not in entity_map:
                continue
            raw_refs = bundles.get(str(row["proof"])) or [{"source_id": f"tht:drop:{creature}:{item}"}]
            norm_refs = [_normalize_runtime_source_ref(r, release_version) for r in raw_refs]
            drops.append(
                {
                    "relation_id": "tht-drop:" + _sha256_text(f"{creature}:{item}")[:20],
                    "creature_entity_id": creature,
                    "item_entity_id": item,
                    "npc_param_ids": json.loads(str(row["npc_rows"])),
                    "item_lot_ids": json.loads(str(row["lots"])),
                    "source_refs": norm_refs,
                }
            )

        # Starting classes -> entry_enrichments(kind='starting_class')
        starting_items_by_class: dict[str, dict[str, list[dict[str, Any]]]] = defaultdict(
            lambda: {"starting_equipment": [], "starting_spells": [], "starting_items": []}
        )
        for row in db.execute(
            "SELECT class, category, position, slot, slot_label, name, item, quantity "
            "FROM starting_items WHERE release=? ORDER BY class, category, position",
            (rel_key,),
        ):
            cls_id = str(row["class"])
            cat = str(row["category"])
            if cat not in ("starting_equipment", "starting_spells", "starting_items"):
                continue
            item_eid = str(row["item"]) if row["item"] and str(row["item"]) in entity_map else None
            starting_items_by_class[cls_id][cat].append(
                {
                    "slot": str(row["slot"] or f"slot_{row['position']}"),
                    "slot_label": str(row["slot_label"] or row["slot"] or "初始装备"),
                    "name": str(row["name"]),
                    "entity_id": item_eid,
                    "quantity": int(row["quantity"]) if row["quantity"] is not None else None,
                }
            )

        enrichments: list[dict[str, Any]] = []
        for row in db.execute(
            "SELECT entity, level, stats, extras, proof FROM classes WHERE release=? ORDER BY entity",
            (rel_key,),
        ):
            cls_id = str(row["entity"])
            if cls_id not in entity_map:
                continue
            extras = json.loads(str(row["extras"]))
            raw_refs = bundles.get(str(row["proof"])) or [{"source_id": f"tht:class:{cls_id}"}]
            norm_refs = [_normalize_runtime_source_ref(r, release_version) for r in raw_refs]
            items_grouped = starting_items_by_class.get(cls_id, {})
            section = StartingClassSection.model_validate(
                {
                    "kind": "starting_class",
                    "availability": "available",
                    "context": {},
                    "source_refs": [
                        {
                            "source_id": r["source_id"],
                            "kind": "fact",
                            "revision": r["revision"],
                            "captured_at": r["captured_at"],
                            "game_version": release_version,
                            "license": THT_LICENSE,
                            "usage_restrictions": "local-full",
                            "url": None,
                        }
                        for r in norm_refs
                    ],
                    "data": {
                        "dataset_id": DATASET_ID,
                        "level": int(row["level"] or 1),
                        "stats": {str(k): int(v) for k, v in json.loads(str(row["stats"])).items()},
                        "primary_stats": list(extras.get("primary_stats") or []),
                        "summary": extras.get("summary") or entity_map[cls_id].get("description"),
                        "starting_equipment": items_grouped.get("starting_equipment", []),
                        "starting_spells": items_grouped.get("starting_spells", []),
                        "starting_items": items_grouped.get("starting_items", []),
                        "spell_runes": [],
                        "armor_sets": [],
                        "recommended_weapons": [],
                        "guide_note_ids": [],
                    },
                }
            )
            enrichments.append(
                {
                    "entity_id": cls_id,
                    "kind": "starting_class",
                    "section_json": section.model_dump_json(),
                }
            )

        # Dataset diff enrichments from Stage-3 reviewed manifest.
        # Keep primary entities plus all goods-appearance replacement members so old-ID detail
        # links always preserve their own verified diff mapping (catalog mod_diff facets filter
        # to primary entities in DetailReadOnlyRepository.iter_catalog_mod_diff).
        goods_appearance_prefix = f"er:identity:entry:{DATASET_ID}:goods-appearance:"

        for eid, ent in sorted(entity_map.items()):
            rmeta = review_entities.get(eid)
            if not rmeta:
                continue
            status = str(rmeta.get("diff_status") or "")
            if status not in _VALID_DIFF_STATUSES:
                continue
            if ent["identity_primary"] != 1:
                ident = str(ent.get("identity_id") or "")
                if not ident.startswith(goods_appearance_prefix):
                    continue
            paired_id = rmeta.get("original_entity_id")
            paired_zh = base_names.get(str(paired_id), {}).get("zh") if paired_id else None
            paired_en = base_names.get(str(paired_id), {}).get("en") if paired_id else None
            raw_diffs = rmeta.get("diff_items") or []
            diff_items: list[dict[str, Any]] = []
            for d in raw_diffs:
                field_name = str(d.get("field") or "").strip()
                label = str(d.get("label") or field_name).strip()
                if not field_name or not label:
                    continue
                cat = str(d.get("category") or "other")
                if cat not in {"requirement", "attack", "defense", "cost", "weight", "status", "text", "acquisition", "other"}:
                    cat = "other"
                diff_items.append(
                    {
                        "field": field_name,
                        "label": label,
                        "vanilla_value": d.get("vanilla_value"),
                        "mod_value": d.get("mod_value"),
                        "delta": str(d["delta"]) if d.get("delta") is not None else None,
                        "unit": str(d["unit"]) if d.get("unit") is not None else None,
                        "category": cat,
                    }
                )
            dims = [str(x) for x in (rmeta.get("compared_dimensions") or []) if str(x).strip()]
            note = str(rmeta.get("coverage_note") or "已对照原版 1.17.1 标准基线参数与文本。").strip()
            section = DatasetDiffSection.model_validate(
                {
                    "kind": "dataset_diff",
                    "availability": "available",
                    "context": {},
                    "source_refs": [
                        {
                            "source_id": f"dataset-diff:{DATASET_ID}:{eid}",
                            "kind": "fact",
                            "revision": str(review_manifest.get("rules_version") or "tht-diff-v1"),
                            "captured_at": "2026-12-20",
                            "game_version": release_version,
                            "license": "离线跨数据集对照",
                            "usage_restrictions": "local-full",
                            "url": None,
                        }
                    ],
                    "data": {
                        "dataset_id": DATASET_ID,
                        "paired_dataset_id": "eldenring",
                        "paired_entity_id": str(paired_id) if paired_id else None,
                        "paired_name_zh": paired_zh,
                        "paired_name_en": paired_en,
                        "status": status,
                        "compared_dimensions": dims,
                        "diff_items": diff_items,
                        "coverage_note": note,
                    },
                }
            )
            enrichments.append(
                {
                    "entity_id": eid,
                    "kind": "dataset_diff",
                    "section_json": section.model_dump_json(),
                }
            )

        return {
            "release_key": rel_key,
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
            "enrichments": enrichments,
        }

    if standard_db is not None:
        return _read_from(standard_db)
    if standard_store_path is None:
        raise ValueError("either standard_store_path or standard_db must be provided")
    with closing(sqlite3.connect(f"file:{standard_store_path.resolve().as_posix()}?mode=ro", uri=True)) as db:
        return _read_from(db)


def _populate_database(
    db: sqlite3.Connection,
    *,
    build_id: str,
    schema_version: int,
    release_version: str,
    data_version: str,
    snapshot: dict[str, Any],
    dataset_id: str = DATASET_ID,
    category_label: str = "重回巅峰词条",
) -> None:
    db.execute("PRAGMA cache_size=-65536")
    db.execute("PRAGMA temp_store=MEMORY")

    entities = snapshot["entities"]
    entity_map = snapshot["entity_map"]
    aliases_by_entity = snapshot["aliases_by_entity"]
    default_skill_name_by_weapon = snapshot["default_skill_name_by_weapon"]

    # 1. Sources (deduplicated across entities, strict dataset ownership)
    inserted_source_keys: set[tuple[str, str, str, str | None, str, str]] = set()

    def _register_source(ref: dict[str, Any]) -> None:
        rec_json = _canonical_json(ref["record_ids"])
        ukey = (ref["source_id"], ref["path"], ref["revision"], ref["table"], ref["url"], rec_json)
        if ukey in inserted_source_keys:
            return
        inserted_source_keys.add(ukey)
        skey = _sha256_text(f"{build_id}|{_canonical_json(ukey)}")
        db.execute(
            "INSERT INTO sources VALUES (?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?)",
            (
                skey, build_id, ref["source_id"], "fact", ref["path"], dataset_id, ref["file"],
                ref["license"], None, ref["revision"], ref["captured_at"], release_version,
                ref["usage_restrictions"], rec_json, ref["table"], ref["url"],
            ),
        )

    # 2. Entities & Aliases
    for ent in entities:
        for ref in ent["source_refs"]:
            _register_source(ref)
        db.execute(
            "INSERT INTO entities VALUES (?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?)",
            (
                ent["entity_id"], build_id, ent["game_id"], ent["entity_type"], ent["subcategory"],
                ent["name_zh"], ent["name_en"], ent["name_zh_normalized"], ent["name_en_normalized"],
                ent["identity_id"], ent["form_id"], ent["identity_primary"], ent["is_dlc"],
                ent["description"], ent["verification_status"], _canonical_json(ent["source_refs"]),
            ),
        )
        seen_alias: set[tuple[str, str]] = set()

        def _add_alias(atype: str, text_val: str | None) -> None:
            norm = _normalize_text(text_val)
            if not text_val or not norm:
                return
            ak = (atype, norm)
            if ak in seen_alias:
                return
            seen_alias.add(ak)
            aid = "alias:" + _sha256_text(f"{ent['entity_id']}|{atype}|{norm}")[:24]
            db.execute(
                "INSERT INTO aliases VALUES (?,?,?,?,?,?)",
                (aid, build_id, ent["entity_id"], text_val, norm, atype),
            )

        _add_alias("name_zh", ent["name_zh"])
        _add_alias("name_en", ent["name_en"])
        for _role, alias_val in aliases_by_entity.get(ent["entity_id"], ()):
            _add_alias("alias", alias_val)

    # 3. Stats
    for st in snapshot["stats_rows"]:
        db.execute(
            "INSERT INTO stats VALUES (?,?,?,?,?,?,?,?,?,?,?,?,?,?,?)",
            (
                st["stat_id"], build_id, st["entity_id"], st["game_version"], st["context"],
                _canonical_json(st["damage_types"]) if st["damage_types"] else None,
                _canonical_json(st["requirements"]) if st["requirements"] else None,
                _canonical_json(st["scaling"]) if st["scaling"] else None,
                st["weight"], st["fp_cost"], st["stamina_cost"],
                _canonical_json(st["status_buildup"]) if st["status_buildup"] else None,
                st["upgrade_level"], st["affinity"], _canonical_json(st["source_refs"]),
            ),
        )

    # 4. Acquisitions (omnipotent_merchant already excluded)
    for acq in snapshot["acquisitions"]:
        db.execute(
            "INSERT INTO acquisitions VALUES (?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?)",
            (
                acq["acquisition_id"], build_id, acq["entity_id"], acq["region"], acq["location"],
                acq["acquisition_type"], acq["source_entity_id"],
                _canonical_json(acq["requirements"]) if acq["requirements"] else None,
                _canonical_json(acq["prerequisites"]) if acq["prerequisites"] else None,
                acq["earliest_stage"], acq["is_repeatable"], acq["local_param_row_id"],
                acq["source_flag_id"], acq["source_record_id"],
                _canonical_json(acq["source_tags"]), acq["verification_status"],
                _canonical_json(acq["source_refs"]),
            ),
        )

    # 5. Chunks & Chunk Entities (one rich retrieval chunk per primary entity -> fast hybrid index & crisp ranking)
    stats_by_ent = {st["entity_id"]: st for st in snapshot["stats_rows"]}
    for ent in entities:
        if ent["identity_primary"] != 1:
            continue
        eid = ent["entity_id"]
        zh = ent["name_zh"] or ""
        en = ent["name_en"] or ""
        title = zh or en or eid
        alias_vals = [val for _r, val in aliases_by_entity.get(eid, ()) if val and val != zh and val != en]
        lines: list[str] = [title]
        if en and en != title:
            lines.append(en)
        if alias_vals:
            lines.append("别名：" + "、".join(alias_vals[:6]))
        if ent["description"]:
            lines.append(str(ent["description"]))
        def_skill = default_skill_name_by_weapon.get(eid)
        if def_skill:
            lines.append(f"默认战技：{def_skill}")
        st = stats_by_ent.get(eid)
        if st:
            parts: list[str] = []
            if st["weight"] is not None:
                parts.append(f"重量 {st['weight']}")
            if st["fp_cost"] is not None:
                parts.append(f"专注值消耗 {int(st['fp_cost']) if float(st['fp_cost']).is_integer() else st['fp_cost']}")
            if parts:
                lines.append("；".join(parts))

        text = (snapshot.get("mechanic_search_texts") or {}).get(eid) or "\n".join(line for line in lines if line.strip())
        doc_id = f"{dataset_id}:entry:{eid}"
        chunk_hash = _sha256_text(f"{eid}|{text}")
        chunk_id = f"chunk:{chunk_hash[:32]}"
        evidence_id = f"evidence:{chunk_hash[:32]}"
        sources_json = _canonical_json(ent["source_refs"])
        db.execute(
            "INSERT INTO chunks VALUES (?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?)",
            (
                chunk_id, build_id, evidence_id, "item_description", category_label, ent["entity_type"],
                title, text, "zh-CN", _canonical_json([doc_id]),
                _canonical_json([{"document_id": doc_id, "document_sequence": 0, "start": 0, "end": len(text)}]),
                "[]", 0, 1, None, None, _canonical_json([eid]),
                "original_text", "direct", sources_json, release_version,
                data_version, "tht-chunk-v1", f"sha256:{chunk_hash}", ent["is_dlc"], 0,
            ),
        )
        db.execute(
            "INSERT INTO chunk_entities VALUES (?,?,?,?,?,?)",
            (build_id, chunk_id, eid, "direct", title, 1.0),
        )

    # 6. Schema v2 detail-only tables
    if schema_version == 2:
        for dr in snapshot["detail_records"]:
            base_j = _canonical_json(dr["base"])
            mult_j = _canonical_json(dr["multipliers"])
            scal_j = _canonical_json(dr["scaling"])
            comp_j = _canonical_json(dr["computed"]) if dr["computed"] is not None else None
            eff_j = _canonical_json(dr["effects"])
            refs_j = _canonical_json(dr["source_refs"])
            r_hash = _sha256_text(f"{dr['entity_id']}|{dr['detail_kind']}|{base_j}|{comp_j or ''}")
            r_key = f"{dr['entity_id']}:{dr['detail_kind']}:{dr['context']}:{dr['affinity'] or ''}:{dr['upgrade_level'] if dr['upgrade_level'] is not None else -1}:{dr['detail_record_id']}"
            db.execute(
                "INSERT INTO detail_records VALUES (?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?)",
                (
                    dr["detail_record_id"], build_id, dr["entity_id"], dr["detail_kind"], dr["game_version"],
                    dr["context"], dr["upgrade_level"], dr["affinity"], base_j, mult_j, scal_j, comp_j,
                    eff_j, refs_j, "local_only", r_hash, r_key,
                ),
            )

        for wsr in snapshot["wsr_rows"]:
            db.execute(
                "INSERT INTO weapon_skill_relations VALUES (?,?,?,?,?,?,?,?,?,?,?,?,?)",
                (
                    wsr["relation_id"], build_id, wsr["weapon_entity_id"], wsr["skill_entity_id"],
                    wsr["binding_kind"], wsr["is_primary"], wsr["slot_role"], wsr["is_default"],
                    wsr["is_replaceable"], wsr["compatibility_category"], wsr["resolution_status"],
                    _canonical_json(wsr["gem_entity_ids"]), _canonical_json(wsr["source_refs"]),
                ),
            )

        for rec in snapshot["recipes"]:
            refs_j = _canonical_json(rec["source_refs"])
            rec_hash = _sha256_text(f"{rec['recipe_id']}|{rec['output_entity_id']}|{rec['output_quantity']}|{rec['unlock_status']}")
            db.execute(
                "INSERT INTO recipes VALUES (?,?,?,?,?,?,?,?,?,?,?,?,?,?)",
                (
                    rec["recipe_id"], build_id, rec["output_entity_id"], rec["output_game_id"],
                    rec["output_name_zh"], rec["output_name_en"], rec["output_quantity"], rec["game_version"],
                    rec["unlock_event_flag"], rec["unlock_status"], rec["unlock_entity_id"],
                    refs_j, "local_only", rec_hash,
                ),
            )

        for ing in snapshot["recipe_ingredients"]:
            refs_j = _canonical_json(ing["source_refs"])
            edge_hash = _sha256_text(f"{ing['recipe_id']}|{ing['source_entity_id']}|{ing['quantity']}")
            db.execute(
                "INSERT INTO recipe_ingredients VALUES (?,?,?,?,?,?,?,?,?,?,?,?,?)",
                (
                    ing["relation_id"], build_id, ing["recipe_id"], ing["source_entity_id"], ing["target_entity_id"],
                    "crafts_into", ing["quantity"], ing["output_quantity"], ing["game_version"],
                    ing["unlock_event_flag"], refs_j, "local_only", edge_hash,
                ),
            )

        for drop in snapshot["drops"]:
            db.execute(
                "INSERT INTO creature_drop_relations VALUES (?,?,?,?,?,?,?,?)",
                (
                    drop["relation_id"], build_id, drop["creature_entity_id"], drop["item_entity_id"],
                    "may_drop", _canonical_json(drop["npc_param_ids"]), _canonical_json(drop["item_lot_ids"]),
                    _canonical_json(drop["source_refs"]),
                ),
            )

        for enr in snapshot["enrichments"]:
            db.execute(
                "INSERT INTO entry_enrichments VALUES (?,?,?,?,?)",
                (enr["entity_id"], build_id, enr["kind"], enr["section_json"], "local_only"),
            )

    # 7. Rebuild FTS5 index & verify DB integrity
    db.execute("INSERT INTO chunks_fts(chunks_fts) VALUES ('rebuild')")
    fk_errors = db.execute("PRAGMA foreign_key_check").fetchall()
    if fk_errors:
        raise ValueError(f"projected schema_v{schema_version} foreign key errors: {fk_errors[:5]}")
    integrity = db.execute("PRAGMA integrity_check").fetchone()[0]
    if integrity != "ok":
        raise ValueError(f"projected schema_v{schema_version} integrity check failed: {integrity}")


_WORKER_ENCODER: Any = None


def _init_vector_worker(candidate_map: dict[str, Any], protocol_map: dict[str, Any], runtime_path_str: str) -> None:
    global _WORKER_ENCODER
    from elden_rag.retrieval.embedding import EmbeddingCandidate, EmbeddingProtocol, OnnxEmbeddingAdapter

    _WORKER_ENCODER = OnnxEmbeddingAdapter(
        EmbeddingCandidate.from_mapping(candidate_map),
        EmbeddingProtocol.from_mapping(protocol_map),
        runtime_manifest_path=Path(runtime_path_str),
    )


def _encode_vector_batch(batch: tuple[list[int], list[str]]) -> tuple[list[int], Any]:
    indices, texts = batch
    assert _WORKER_ENCODER is not None
    vecs = _WORKER_ENCODER.encode(texts, batch_size=len(texts))
    return indices, vecs


def _build_vectors(rag_root: Path, release_version: str) -> dict[str, Any]:
    from concurrent.futures import ProcessPoolExecutor
    import os
    from time import perf_counter
    import numpy as np

    from elden_rag.evaluation.baseline.inputs import read as read_json, vector_path
    from elden_rag.retrieval.embedding import EmbeddingCandidate, EmbeddingProtocol, OnnxEmbeddingAdapter
    from elden_rag.storage.vector_store import P22NumpyVectorIndexBuilder

    settings = read_json(vector_path("eldenring"))
    candidate = EmbeddingCandidate.from_mapping(settings["candidate"])
    protocol = EmbeddingProtocol.from_mapping(settings["protocol"])
    runtime = Path(settings["selection"]["runtime_manifest_path"])
    if not runtime.is_absolute():
        runtime = (_PROJECT_ROOT / runtime).resolve()

    with ReadOnlyRepository.open_current(rag_root) as repo:
        chunks = sorted(repo.iter_chunks(), key=lambda c: c["chunk_id"])
        texts = [protocol.document_text(c) for c in chunks]
        t0 = perf_counter()
        if not texts:
            matrix = np.empty((0, candidate.embedding_dimension), dtype=np.float32)
        else:
            # Sort by text length to eliminate worst-case padding waste inside batches, then restore exact order.
            order = sorted(range(len(texts)), key=lambda i: len(texts[i]))
            batch_size = 32
            batches: list[tuple[list[int], list[str]]] = [
                (order[i : i + batch_size], [texts[j] for j in order[i : i + batch_size]])
                for i in range(0, len(order), batch_size)
            ]
            # Round-robin long & short batches so workers balance load evenly.
            batches = batches[::-1]
            matrix = np.empty((len(texts), candidate.embedding_dimension), dtype=np.float32)
            workers = min(8, max(1, (os.cpu_count() or 2) // 2), len(batches))
            if workers <= 1 or len(texts) < 64:
                encoder = OnnxEmbeddingAdapter(candidate, protocol, runtime_manifest_path=runtime)
                for idxs, btexts in batches:
                    matrix[idxs] = encoder.encode(btexts, batch_size=len(btexts))
            else:
                done = 0
                with ProcessPoolExecutor(
                    max_workers=workers,
                    initializer=_init_vector_worker,
                    initargs=(settings["candidate"], settings["protocol"], str(runtime)),
                ) as pool:
                    for idxs, vecs in pool.map(_encode_vector_batch, batches):
                        matrix[idxs] = vecs
                        done += len(idxs)
                        if done == len(texts) or done % 1024 < batch_size:
                            print(f"[vectors] encoded {done}/{len(texts)} in {perf_counter()-t0:.1f}s (workers={workers})", flush=True)

        target = repo.database_path.parent / "hybrid"
        entities = {e["entity_id"]: e for e in repo.iter_entities()}
        manifest = P22NumpyVectorIndexBuilder(
            vectors_path=target / "vectors.npy",
            sidecar_path=target / "sidecar.json",
            manifest_path=target / "vector-manifest.json",
            plan_id=release_version,
            build_id=repo.build_id,
            chunk_schema_sha256=settings["chunk_schema_sha256"],
            candidate=candidate,
            protocol=protocol,
            query_instruction_mode="plain",
            vector_top_k=200,
            database_sha256=repo.manifest["database_sha256"],
            selection={"dataset_id": DATASET_ID, "runtime_manifest_path": str(runtime)},
        ).build(
            chunks,
            matrix,
            entities=entities,
            stats_by_entity={eid: ["shared"] for eid in entities},
        )
    return {
        "vector_manifest_path": (target / "vector-manifest.json").as_posix(),
        "chunk_count": len(chunks),
        "dimension": int(matrix.shape[1]) if len(chunks) else 0,
        "manifest_plan_id": manifest.get("plan_id") if isinstance(manifest, dict) else release_version,
    }


def _prepare_fuzzy_index(rag_root: Path, fuzzy_config: Path) -> None:
    import sys

    scripts_dir = str(_PROJECT_ROOT / "scripts")
    if scripts_dir not in sys.path:
        sys.path.insert(0, scripts_dir)
    from prepare_fuzzy_index import prepare as prepare_fuzzy  # type: ignore[import-not-found]

    prepare_fuzzy(rag_root, fuzzy_config)


def _project_tutorial_claims(
    snapshot: dict[str, Any], path: Path, dataset_id: str, release: str,
) -> str:
    """Resolve reviewed claims against this snapshot only. Never guess ambiguous names."""
    manifest_path = path.with_name("manifest.json")
    manifest = json.loads(manifest_path.read_bytes())
    if (manifest["dataset_id"], manifest["release"]) != (dataset_id, release):
        return ""
    digest = manifest["manual_source_digest"]
    by_name: dict[str, list[str]] = defaultdict(list)
    entities = snapshot["entity_map"]
    for eid, entity in entities.items():
        if entity.get("identity_primary") and entity.get("name_zh"):
            by_name[entity["name_zh"]].append(eid)

    for claim in load_tutorial_claims(path):
        if (claim.dataset, claim.release, claim.mode, claim.review_status) != (
            dataset_id, release, "standard", "approved",
        ):
            continue
        if claim.source_digest != digest:
            raise ValueError(f"stale manual source for {claim.claim_id}")
        eid = claim.subject
        if eid.startswith("EquipParamWeapon#"):
            eid = "er:weapon:" + eid.removeprefix("EquipParamWeapon#")
        if eid not in entities and len(by_name.get(eid, [])) == 1:
            eid = by_name[eid][0]
        if eid not in entities:
            raise ValueError(f"unresolved tutorial subject for {claim.claim_id}")
        ref = _normalize_runtime_source_ref({
            "source_id": "tht:author_manual", "path": "local://the-hollow-throne/manual",
            "revision": digest, "record_ids": [claim.claim_id, claim.page_or_table],
        }, release)
        entity = entities[eid]
        entity["source_refs"].append(ref)
        if claim.predicate == "diff_corroboration":
            # Corroboration qualifies evidence, it does not by itself establish a gameplay delta.
            continue
        if claim.locale != "zh-CN":
            raise ValueError(f"unsupported tutorial language for {claim.claim_id}")
        summary = f"作者说明 · {claim.page_or_table}  {claim.value}"
        entity["description"] = "\n".join(filter(None, [entity.get("description"), summary]))
        if claim.predicate in {"acquisition_route", "acquisition_and_behavior"}:
            snapshot["acquisitions"].append({
                "acquisition_id": claim.claim_id, "entity_id": eid,
                "acquisition_type": "author_guide", "source_entity_id": None,
                "region": None, "location": None, "earliest_stage": None, "is_repeatable": None,
                "requirements": [{"summary_zh": summary}], "prerequisites": None,
                "local_param_row_id": "", "source_flag_id": None, "source_record_id": claim.claim_id,
                "source_tags": ["author_guide"], "verification_status": "verified_source_record_identity",
                "source_refs": [ref],
            })
    return _sha256_file(path)


def _inject_mechanics_into_snapshot(
    snapshot: dict[str, Any],
    mechanics_declarations_path: Path | None,
    release_version: str,
    *,
    dataset_id: str = DATASET_ID,
) -> tuple[str, int]:
    """Inject reviewed, published mechanic declarations into a projected runtime snapshot."""
    mechanics_sha = ""
    mechanics_count = 0
    mechanic_search_texts: dict[str, str] = {}
    if mechanics_declarations_path is not None and mechanics_declarations_path.is_file():
        mechanics_sha = _sha256_file(mechanics_declarations_path)
        claims_path = mechanics_declarations_path.with_name("tutorial-claims.jsonl")
        if claims_path.is_file():
            claims_sha = _project_tutorial_claims(snapshot, claims_path, dataset_id, release_version)
            mechanics_sha = sha256((mechanics_sha + claims_sha).encode()).hexdigest()
        for decl in load_mechanic_declarations(mechanics_declarations_path):
            if (decl.dataset_id != dataset_id or decl.release != release_version
                    or decl.status != "published" or decl.mode != "standard"):
                continue
            eid = decl.mechanic_id
            if eid in snapshot["entity_map"]:
                continue
            ent_row, mech_section = declaration_to_entity_and_enrichment(decl)
            norm_refs = _dedup_refs([
                _normalize_runtime_source_ref(
                    {
                        "source_id": ref.source_id,
                        "path": ref.locator,
                        "revision": ref.revision,
                        "record_ids": [ref.page_or_table] if ref.page_or_table else [],
                        "table": decl.evidence_level,
                    },
                    release_version,
                )
                for ref in decl.source_refs
            ])
            projected_ent = {
                "entity_id": eid,
                "game_id": None,
                "entity_type": "mechanic",
                "subcategory": decl.subcategory,
                "name_zh": decl.name_zh,
                "name_en": decl.name_en,
                "name_zh_normalized": _normalize_text(decl.name_zh),
                "name_en_normalized": _normalize_text(decl.name_en),
                "identity_id": None,
                "form_id": None,
                "identity_primary": 1,
                "is_dlc": (1 if decl.is_dlc else 0) if decl.is_dlc is not None else None,
                "description": decl.summary_zh,
                "verification_status": ent_row["verification_status"],
                "source_refs": norm_refs,
            }
            snapshot["entities"].append(projected_ent)
            snapshot["entity_map"][eid] = projected_ent
            for alias_val in decl.aliases:
                snapshot["aliases_by_entity"][eid].append(("alias", alias_val))
            snapshot["enrichments"].append(
                {
                    "entity_id": eid,
                    "kind": "mechanic",
                    "section_json": mech_section.model_dump_json(),
                }
            )
            diff_section = declaration_to_dataset_diff_section(decl)
            if diff_section is not None:
                snapshot["enrichments"].append(
                    {
                        "entity_id": eid,
                        "kind": "dataset_diff",
                        "section_json": json.dumps(diff_section, ensure_ascii=False),
                    }
                )
            mechanic_search_texts[eid] = build_mechanic_search_text(decl)
            mechanics_count += 1
    snapshot["mechanic_search_texts"] = mechanic_search_texts
    return mechanics_sha, mechanics_count


def project_tht_from_standard(
    *,
    standard_store_path: Path | None = None,
    standard_db: sqlite3.Connection | None = None,
    review_manifest_path: Path,
    output_dir: Path,
    release_version: str = THT_RELEASE_VERSION,
    prepare_serving: bool = True,
    build_vectors: bool = True,
    extra_build_salt: str = "",
    mechanics_declarations_path: Path | None = None,
) -> dict[str, Any]:
    """Project verified standard store + Stage-3 review manifest into rag/detail (+ serving & vectors)."""
    review_manifest = json.loads(review_manifest_path.read_text(encoding="utf-8"))
    snapshot = _load_standard_snapshot(
        standard_store_path,
        review_manifest,
        release_version,
        standard_db=standard_db,
    )
    mechanics_sha, mechanics_count = _inject_mechanics_into_snapshot(
        snapshot, mechanics_declarations_path, release_version
    )

    review_sha = _sha256_file(review_manifest_path)
    store_sha = (
        _sha256_file(standard_store_path)
        if standard_store_path is not None and standard_store_path.exists() and standard_db is None
        else _sha256_text(f"{review_sha}|{len(snapshot['entities'])}|{len(snapshot['detail_records'])}|{len(snapshot['wsr_rows'])}")
    )
    data_version = f"sha256:{store_sha}"
    output_dir.mkdir(parents=True, exist_ok=True)

    # 1. Build RAG database (schema v1)
    rag_payload = {
        "dataset_id": DATASET_ID,
        "release_version": release_version,
        "standard_store_sha256": store_sha,
        "review_manifest_sha256": review_sha,
        "schema_sha256": _sha256_file(_SCHEMA_V1_PATH),
        "projector_sha256": _sha256_file(Path(__file__)),
        "mechanics_declarations_sha256": mechanics_sha,
        "salt": extra_build_salt,
    }
    rag_serialized = _canonical_json(rag_payload)
    rag_manifest_sha = _sha256_text(rag_serialized)
    rag_build_id = f"p1-{rag_manifest_sha[:16]}"
    rag_folder = output_dir / "rag"
    rag_db_path = rag_folder / rag_build_id / "knowledge.sqlite3"
    rag_db_path.parent.mkdir(parents=True, exist_ok=False)

    with closing(sqlite3.connect(rag_db_path)) as db, db:
        db.executescript(_SCHEMA_V1_PATH.read_text(encoding="utf-8"))
        db.execute("INSERT INTO build_manifest VALUES (?,?,?,?)", (rag_build_id, 1, rag_manifest_sha, rag_serialized))
        _populate_database(
            db,
            build_id=rag_build_id,
            schema_version=1,
            release_version=release_version,
            data_version=data_version,
            snapshot=snapshot,
        )

    rag_db_sha = _sha256_file(rag_db_path)
    rag_pointer = {
        "active_build_id": rag_build_id,
        "schema_version": 1,
        "database_sha256": rag_db_sha,
        "database_path": rag_db_path.relative_to(rag_folder).as_posix(),
        "manifest_sha256": rag_manifest_sha,
    }
    (rag_folder / "current-manifest.json").write_text(
        json.dumps(rag_pointer, ensure_ascii=False, indent=2) + "\n",
        encoding="utf-8",
    )

    # 2. Build Detail database (schema v2) explicitly paired with rag_pointer
    detail_payload = {
        **rag_payload,
        "schema_sha256": _sha256_file(_SCHEMA_V2_PATH),
        "rag_baseline": {"build_id": rag_build_id, "database_sha256": rag_db_sha},
    }
    detail_serialized = _canonical_json(detail_payload)
    detail_manifest_sha = _sha256_text(detail_serialized)
    detail_build_id = f"p5-{detail_manifest_sha[:16]}"
    detail_folder = output_dir / "detail"
    detail_db_path = detail_folder / detail_build_id / "knowledge.sqlite3"
    detail_db_path.parent.mkdir(parents=True, exist_ok=False)

    with closing(sqlite3.connect(detail_db_path)) as db, db:
        db.executescript(_SCHEMA_V2_PATH.read_text(encoding="utf-8"))
        db.execute("INSERT INTO build_manifest VALUES (?,?,?,?)", (detail_build_id, 2, detail_manifest_sha, detail_serialized))
        _populate_database(
            db,
            build_id=detail_build_id,
            schema_version=2,
            release_version=release_version,
            data_version=data_version,
            snapshot=snapshot,
        )

    detail_db_sha = _sha256_file(detail_db_path)
    detail_pointer = {
        "active_build_id": detail_build_id,
        "schema_version": 2,
        "database_sha256": detail_db_sha,
        "database_path": detail_db_path.relative_to(detail_folder).as_posix(),
        "manifest_sha256": detail_manifest_sha,
        "rag_baseline": {"build_id": rag_build_id, "database_sha256": rag_db_sha},
        "options": {"detail_game_version": release_version},
    }
    (detail_folder / "current-manifest.json").write_text(
        json.dumps(detail_pointer, ensure_ascii=False, indent=2) + "\n",
        encoding="utf-8",
    )

    # 3. Precompute serving read projections, fuzzy index & catalog
    if prepare_serving:
        prepare_search(rag_folder)
        fuzzy_cfg = _PROJECT_ROOT / "config/rag/fuzzy.toml"
        if fuzzy_cfg.exists():
            _prepare_fuzzy_index(rag_folder, fuzzy_cfg)
        prepare_catalog(detail_folder, detail=True)

    vector_info: dict[str, Any] | None = None
    if build_vectors:
        vector_info = _build_vectors(rag_folder, release_version)

    primary_count = sum(1 for e in snapshot["entities"] if e["identity_primary"] == 1)
    return {
        "dataset_id": DATASET_ID,
        "release_version": release_version,
        "rag": rag_pointer,
        "detail": detail_pointer,
        "counts": {
            "entities": len(snapshot["entities"]),
            "primary_entities": primary_count,
            "stats": len(snapshot["stats_rows"]),
            "detail_records": len(snapshot["detail_records"]),
            "weapon_skill_relations": len(snapshot["wsr_rows"]),
            "acquisitions": len(snapshot["acquisitions"]),
            "recipes": len(snapshot["recipes"]),
            "recipe_ingredients": len(snapshot["recipe_ingredients"]),
            "drops": len(snapshot["drops"]),
            "enrichments": len(snapshot["enrichments"]),
            "mechanics": mechanics_count,
        },
        "vectors": vector_info,
    }
