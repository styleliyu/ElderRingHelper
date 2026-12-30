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
from collections.abc import Iterator
from contextlib import closing
from hashlib import sha256
import json
from pathlib import Path
import sqlite3
from typing import Any

from elden_rag.domain.dataset import Release
from elden_rag.domain.entry_detail import DatasetDiffSection, StartingClassSection
from elden_rag.ingest.knowledge import release_id
from elden_rag.ingest.mechanics import (
    build_mechanic_search_text,
    declaration_to_dataset_diff_section,
    declaration_to_entity_and_enrichment,
    parse_mechanic_declarations,
    parse_tutorial_claims,
)
from elden_rag.ingest.review_input import active_review, load_review_json
from elden_rag.ingest.tht_adapter import THT_LICENSE
from elden_rag.ingest.tht_audit import DATASET_ID

_VALID_DETAIL_KINDS = frozenset({"weapon", "ammo", "shield", "armor", "talisman", "sorcery", "incantation", "boss", "creature"})
_VALID_DIFF_STATUSES = frozenset({"added", "modified", "unchanged", "partial"})
_FILTERED_ACQUISITION_METHODS = frozenset({"omnipotent_merchant"})


def _sha256_text(text: str) -> str:
    return sha256(text.encode("utf-8")).hexdigest()


def _canonical_json(value: Any) -> str:
    return json.dumps(value, ensure_ascii=False, sort_keys=True, separators=(",", ":"))


def normalize_text(value: str | None) -> str | None:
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


def _iter_detail_records(
    db: sqlite3.Connection,
    rel_key: str,
    release_version: str,
    entity_map: dict[str, dict[str, Any]],
    bundles: dict[str, list[dict[str, Any]]],
    *,
    sparse: bool,
) -> Iterator[dict[str, Any]]:
    # A stream can be consumed after the caller has changed its row factory.
    # Close the sorted cursor even if an exception retains the mapping frame.
    with closing(db.cursor()) as rows:
        rows.row_factory = sqlite3.Row
        rows.execute(
            "SELECT id, entity, context, level, affinity, kind, base, multipliers, scaling, computed, effects, proof "
            "FROM mechanics WHERE release=? ORDER BY entity, id",
            (rel_key,),
        )
        records = _project_details(rows, release_version, entity_map, bundles)
        if not sparse:
            yield from records
            return
        # The two sides of an overlay UNION can each satisfy their own primary
        # key while assigning the same detail ID to different entities.
        seen = set()
        for record in records:
            key = record["detail_record_id"]
            if key in seen:
                raise ValueError("duplicate overlay mechanics ID")
            seen.add(key)
            yield record


def _project_details(
    rows: sqlite3.Cursor,
    release_version: str,
    entity_map: dict[str, dict[str, Any]],
    bundles: dict[str, list[dict[str, Any]]],
) -> Iterator[dict[str, Any]]:
    for row in rows:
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
        yield {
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


def _projection_release(db: sqlite3.Connection, review: dict[str, Any], requested: Release) -> sqlite3.Row:
    if not isinstance(review, dict) or not active_review(review) or review.get("mode", "standard") != "standard":
        raise ValueError("inactive or nonstandard projection review")
    version = review.get("schema_version", 1)
    if type(version) is not int or version != 1:
        raise ValueError("unsupported projection review schema version")
    reviewed = {field: release_id(Release.model_validate(review[field]))
                for field in ("target_release", "base_release") if field in review}
    query = "SELECT id, game, version, scope, baseline FROM main.releases WHERE dataset=?"
    row = db.execute(query + " AND id=?", (DATASET_ID, release_id(requested))).fetchone()
    if row is None:
        # A rehearsal can rename one known source. Version labels are opaque,
        # so sorting them cannot select the right source from several releases.
        if "target_release" in reviewed:
            row = db.execute(query + " AND id=?", (DATASET_ID, reviewed["target_release"])).fetchone()
            if row is None:
                raise ValueError("review does not match overlay release")
        else:
            candidates = db.execute(query + " LIMIT 2", (DATASET_ID,)).fetchall()
            if not candidates:
                raise ValueError(f"dataset {DATASET_ID} release not found")
            if len(candidates) > 1:
                raise ValueError("ambiguous projection source release")
            row = candidates[0]
    if (row["game"] != requested.game
            or release_id(Release(game=requested.game, dataset=DATASET_ID, release=row["version"])) != row["id"]):
        raise ValueError("inconsistent overlay release identity")
    for field, expected in (("target_release", row["id"]), ("base_release", row["baseline"])):
        if field in reviewed and reviewed[field] != expected:
            raise ValueError("review does not match overlay release")
    return row


def _required_overlay_members(db: sqlite3.Connection, release: sqlite3.Row) -> set[str] | None:
    # Full staging stores can also have scope='overlay'. Only the sparse format
    # records the members already admitted to the runtime snapshot.
    if db.execute(
        "SELECT 1 FROM main.sqlite_schema WHERE type='table' AND name='ov_std_binding'"
    ).fetchone() is None:
        return None
    if db.execute(
        "SELECT count(*) FROM temp.sqlite_schema WHERE name IN ('entities','names') AND type IN ('view','table')"
    ).fetchone()[0] != 2:
        raise ValueError("sparse standard store requires a mounted standard_db")
    # TEMP views select one binding. Check it against the actual source release,
    # which may legitimately differ from the requested rehearsal version.
    bindings = db.execute(
        "SELECT format_version, mode, dataset_id, release_id, release_version, base_release_id, "
        "base_release_json, rules_version "
        "FROM main.ov_std_binding LIMIT 2"
    ).fetchall()
    key = release["id"]
    # Standard stores have their own v1 binding, independent of runtime overlay versions.
    expected = (1, "standard", DATASET_ID, key, release["version"], release["baseline"])
    if len(bindings) != 1 or release["scope"] != "overlay" or bindings[0][:6] != expected:
        raise ValueError("inconsistent overlay release binding")
    binding = bindings[0]
    # v5 always writes both tables, even with no deltas. Its missing tables
    # must not be interpreted as the older layout by a borrowed mount.
    if binding["rules_version"].partition("|")[0] == "overlay-plan-b-v5-standard-remaps":
        present = db.execute(
            "SELECT count(*) FROM main.sqlite_schema WHERE type='table' "
            "AND name IN ('ov_configurations_excluded_ids', 'ov_mechanics_patches')"
        ).fetchone()[0]
        if present != 2:
            raise ValueError("incomplete overlay release patch tables")
    baseline = Release.model_validate(load_review_json(binding["base_release_json"]))
    if (baseline.dataset != "eldenring" or release_id(baseline) != release["baseline"] or db.execute(
        "SELECT 1 FROM base.releases WHERE id=? AND game=? AND dataset=? AND version=?",
        (release["baseline"], baseline.game, baseline.dataset, baseline.release),
    ).fetchone() is None):
        raise ValueError("missing or inconsistent baseline for overlay release")
    required = set()
    for owner, entity, mode, base_entity in db.execute(
        "SELECT release, entity_id, storage_mode, base_entity_id FROM main.ov_members"
    ):
        if owner != key or (mode in ("inherited_full", "field_override") and base_entity != entity):
            raise ValueError("inconsistent overlay release membership")
        if mode != "tombstone":
            required.add(entity)
    return required


def load_standard_snapshot(
    standard_store_path: Path | None,
    review_manifest: dict[str, Any],
    release_version: str,
    *,
    standard_db: sqlite3.Connection | None = None,
    stream_detail_records: bool = False,
) -> dict[str, Any]:
    """Read full stores by path. Sparse views and streaming require a caller-owned open connection."""
    if stream_detail_records and standard_db is None:
        raise ValueError("streaming detail records requires an open standard_db")
    owner = Release(game="eldenring", dataset=DATASET_ID, release=release_version)

    def _read_from(db: sqlite3.Connection) -> dict[str, Any]:
        db.row_factory = sqlite3.Row
        rel_row = _projection_release(db, review_manifest, owner)
        rel_key = str(rel_row["id"])
        base_rel_key = str(rel_row["baseline"]) if rel_row["baseline"] else None
        required = _required_overlay_members(db, rel_row)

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
            if role == "display" and not val.strip():
                continue
            if role == "display" and lang == "zh":
                display_zh[eid] = val
            elif role == "display" and lang == "en":
                display_en[eid] = val
            else:
                aliases_by_entity[eid].append((role, val))

        # Reviewed inherited English names from resolved_fields / review manifest
        raw_reviews = review_manifest.get("entities", {})
        if not isinstance(raw_reviews, dict):
            raise ValueError("invalid projection review entities")
        review_entities: dict[str, dict[str, Any]] = {}
        for eid, rmeta in raw_reviews.items():
            if not isinstance(rmeta, dict):
                raise ValueError("invalid entity review")
            if not active_review(rmeta):
                continue
            review_entities[eid] = rmeta
            inh = rmeta.get("inherited_name_en")
            if (isinstance(inh, str) and inh.strip() and eid not in display_en
                    and rmeta.get("mapping_status", "matched") == "matched"
                    and rmeta.get("diff_status") != "added" and not rmeta.get("replacement_of")
                    and "reused_id_review" not in (rmeta.get("compared_dimensions") or ())):
                display_en[eid] = inh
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

        # A missing join or lost display name must not silently shrink a rebuild.
        # Comparison endpoints deliberately carry an address without a label.
        if required:
            for eid, kind, verification in db.execute(
                "SELECT id, kind, verification FROM entities WHERE release=?", (rel_key,)
            ):
                if (kind == "tombstone" or (kind == "reference" and verification == "address_only")
                        or display_zh.get(eid) or display_en.get(eid)):
                    required.discard(eid)
            if required:
                raise ValueError(f"missing overlay entity or display name for {len(required)} member(s), first {min(required)}")

        bundles = _evidence_refs_by_bundle(db, rel_key)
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
            if eid in entity_map:
                raise ValueError("duplicate overlay entity ID")
            raw_refs = bundles.get(str(row["proof"])) or [{"source_id": f"tht:entity:{eid}"}]
            norm_refs = _dedup_refs([_normalize_runtime_source_ref(r, release_version) for r in raw_refs])
            ent = {
                "entity_id": eid,
                "game_id": row["game_id"],
                "entity_type": str(row["kind"]),
                "subcategory": str(row["subtype"]),
                "name_zh": zh,
                "name_en": en,
                "name_zh_normalized": normalize_text(zh),
                "name_en_normalized": normalize_text(en),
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

        # Pick exactly one canonical configuration per entity/context before loading its measurements.
        cfg_rows: dict[str, sqlite3.Row] = {}
        previous: tuple[str, str] | None = None
        for row in db.execute(
            "SELECT id, entity, context, form, affinity, level, weight, fp_cost, stamina_cost, proof "
            "FROM configurations WHERE release=? "
            "ORDER BY entity, context, CASE WHEN affinity='standard' THEN 0 WHEN affinity IS NULL THEN 1 ELSE 2 END, "
            "COALESCE(level, 0), id",
            (rel_key,),
        ):
            key = (str(row["entity"]), str(row["context"]))
            if row["id"] in cfg_rows:
                raise ValueError("duplicate overlay configuration ID")
            if key != previous and key[0] in entity_map:
                cfg_rows[str(row["id"])] = row
            previous = key

        meas_by_cfg: dict[str, dict[str, dict[str, float]]] = defaultdict(lambda: defaultdict(dict))
        for row in db.execute(
            "SELECT configuration, category, attribute, magnitude FROM measurements WHERE release=?",
            (rel_key,),
        ):
            cfg_id = str(row["configuration"])
            if cfg_id in cfg_rows:
                attributes = meas_by_cfg[cfg_id][str(row["category"])]
                attribute = str(row["attribute"])
                if attribute in attributes:
                    raise ValueError("duplicate overlay measurement")
                attributes[attribute] = float(row["magnitude"])

        stats_rows: list[dict[str, Any]] = []
        for cfg_id, row in cfg_rows.items():
            eid = str(row["entity"])
            ctx = str(row["context"])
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

        del cfg_rows, meas_by_cfg
        # The overlay builder appends manual entities after projection. Keep the original membership.
        projected = entity_map.copy() if stream_detail_records else entity_map
        records = _iter_detail_records(db, rel_key, release_version, projected, bundles, sparse=required is not None)
        detail_records = records if stream_detail_records else list(records)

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
        previous_condition = None
        repeated_conditions: set[str] = set()
        for row in db.execute(
            "SELECT route, kind, position, entity, quantity, currency, output_quantity, mapping_status, summary_zh, evidence_id, recipe_id, document_id "
            "FROM conditions WHERE release=? ORDER BY route, kind, position",
            (rel_key,),
        ):
            slot = (row["route"], row["kind"], row["position"])
            if slot == previous_condition:
                repeated_conditions.add(str(row["route"]))
            previous_condition = slot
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
            # Withdrawing a positive review cannot restore stale vanilla routes
            # for a reused ID.
            if (method != "author_guide"
                    and "reused_id_review" in (raw_reviews.get(eid, {}).get("compared_dimensions") or ())):
                continue
            provider = str(row["provider"]) if row["provider"] and str(row["provider"]) in entity_map else None
            rid = str(row["id"])
            # A filtered route never contributes conditions to the projection.
            if rid in repeated_conditions or (acquisitions and acquisitions[-1]["acquisition_id"] == rid):
                raise ValueError("duplicate overlay route or condition")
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
            if rec_id in valid_recipe_ids:
                raise ValueError("duplicate overlay recipe ID")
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
            if (recipe_ingredients and recipe_ingredients[-1]["recipe_id"] == rec_id
                    and recipe_ingredients[-1]["source_entity_id"] == mat):
                raise ValueError("duplicate overlay ingredient")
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

        # A sparse mount's TEMP names view contains only the target release.
        # Read original labels solely for declared comparison endpoints, after
        # the target entities have independently passed their display gate.
        base_names: dict[str, dict[str, str]] = defaultdict(dict)
        paired_ids = {
            str(meta["original_entity_id"]) for eid, meta in review_entities.items()
            if eid in entity_map and meta.get("original_entity_id")
            and str(meta.get("diff_status") or "") in _VALID_DIFF_STATUSES
        }
        if base_rel_key and paired_ids:
            names = "base.names" if required is not None else "names"
            for eid, language, value in db.execute(
                f"SELECT entity, language, value FROM {names} WHERE release=? AND role='display' "
                "AND entity IN (SELECT value FROM json_each(?))",
                (base_rel_key, json.dumps(sorted(paired_ids))),
            ):
                base_names[eid][language] = value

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
        previous = standard_db.row_factory
        try:
            return _read_from(standard_db)
        finally:
            standard_db.row_factory = previous
    if standard_store_path is None:
        raise ValueError("either standard_store_path or standard_db must be provided")
    with closing(sqlite3.connect(standard_store_path.resolve().as_uri() + "?mode=ro", uri=True)) as db:
        return _read_from(db)


def project_tutorial_claims(
    snapshot: dict[str, Any], path: Path, dataset_id: str, release: str,
) -> str:
    """Resolve reviewed claims against this snapshot only. Never guess ambiguous names."""
    manifest_path = path.with_name("manifest.json")
    manifest = load_review_json(manifest_path.read_bytes())
    if (manifest["dataset_id"], manifest["release"]) != (dataset_id, release):
        return ""
    digest = manifest["manual_source_digest"]
    by_name: dict[str, list[str]] = defaultdict(list)
    entities = snapshot["entity_map"]
    for eid, entity in entities.items():
        if entity.get("identity_primary") and entity.get("name_zh"):
            by_name[entity["name_zh"]].append(eid)

    raw = path.read_bytes()
    resolved = []
    for claim in parse_tutorial_claims(raw):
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
        if claim.predicate != "diff_corroboration" and claim.locale != "zh-CN":
            raise ValueError(f"unsupported tutorial language for {claim.claim_id}")
        resolved.append((claim, eid))

    # Do not leave half a batch of descriptions, routes or proofs on failure.
    for claim, eid in resolved:
        ref = _normalize_runtime_source_ref({
            "source_id": "tht:author_manual", "path": "local://the-hollow-throne/manual",
            "revision": digest, "record_ids": [claim.claim_id, claim.page_or_table],
        }, release)
        entity = entities[eid]
        entity["source_refs"].append(ref)
        if claim.predicate == "diff_corroboration":
            # Corroboration qualifies evidence, it does not by itself establish a gameplay delta.
            continue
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
    return sha256(raw).hexdigest()


def inject_mechanics_into_snapshot(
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
        raw = mechanics_declarations_path.read_bytes()
        mechanics_sha = sha256(raw).hexdigest()
        declarations = parse_mechanic_declarations(raw)
        del raw
        claims_path = mechanics_declarations_path.with_name("tutorial-claims.jsonl")
        if claims_path.is_file():
            claims_sha = project_tutorial_claims(snapshot, claims_path, dataset_id, release_version)
            mechanics_sha = sha256((mechanics_sha + claims_sha).encode()).hexdigest()
        for decl in declarations:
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
                "name_zh_normalized": normalize_text(decl.name_zh),
                "name_en_normalized": normalize_text(decl.name_en),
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
