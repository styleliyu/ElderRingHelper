"""Freeze the local P10 denominator from catalogs and read-only projections.

Presence means a value exists in the selected projection, not that a human
has verified its meaning or that the UI displays it. No raw game text is read.
"""

from __future__ import annotations

from collections import Counter, defaultdict
from contextlib import closing
import hashlib
import json
from pathlib import Path
import sqlite3
import subprocess


def sha256(path: Path) -> str:
    with path.open("rb") as stream:
        return hashlib.file_digest(stream, "sha256").hexdigest()


def require_ignored(path: Path, project: Path) -> None:
    result = subprocess.run(
        ["git", "check-ignore", "--quiet", "--", str(path.resolve())],
        cwd=project, capture_output=True, check=False,
    )
    if result.returncode != 0:
        raise ValueError("P10 assets must be Git-ignored")


def write_new(path: Path, value: object) -> None:
    with path.open("x", encoding="utf-8") as stream:
        json.dump(value, stream, ensure_ascii=False, indent=2, sort_keys=True)
        stream.write("\n")


_DAMAGE = ("physical", "magic", "fire", "lightning", "holy")
_ATTRIBUTES = ("strength", "dexterity", "intelligence", "faith", "arcane")
_AILMENTS = ("poison", "scarlet_rot", "bleed", "frost", "sleep", "madness", "death_blight")
_ARMOR_DAMAGE = ("neutral", "blow", "slash", "thrust", "magic", "fire", "lightning", "holy")


def required_fields(kind: str) -> dict[str, str]:
    """Field selectors are frozen with the manifest, including unknown contexts."""
    if kind in {"weapon", "shield", "ammo"}:
        return {
            **{f"attack.{x}": f"base.attack.{x}" for x in _DAMAGE},
            **{f"requirements.{x}": f"base.requirements.{x}" for x in _ATTRIBUTES},
            **{f"scaling.{x}": f"scaling.base_attribute_scaling.{x}" for x in _ATTRIBUTES},
            **{f"guard_absorption.{x}": f"base.guard_absorption.{x}" for x in _DAMAGE},
            **{f"status_buildup.{x}": f"base.status_buildup.{x}" for x in _AILMENTS},
            "weight": "base.weight", "guard_stamina": "base.guard.stamina",
        }
    if kind == "armor":
        return {
            **{f"damage_cut.{x}": f"base.damage_cuts.{x}" for x in _ARMOR_DAMAGE},
            **{f"defense.{x}": f"base.defense.{x}" for x in (*_DAMAGE, "blow", "slash", "thrust")},
            **{f"resistance.{x}": f"base.resistances.{x}" for x in _AILMENTS},
            "poise": "base.toughness_correction", "weight": "base.weight",
        }
    if kind in {"boss", "creature"}:
        return {key: f"unmapped.{key}" for key in (
            "hp", "stance", *(f"absorption.{x}" for x in (*_DAMAGE, "strike", "slash", "pierce")),
            *(f"resistance.{x}" for x in _AILMENTS),
        )}
    return {}


def lookup(record: dict, selector: str) -> object:
    value: object = record
    for key in selector.split("."):
        if not isinstance(value, dict) or key not in value:
            return None
        value = value[key]
    return value


def freeze_coverage(*, project: Path, data_root: Path, detail_root: Path, destination: Path) -> dict:
    require_ignored(destination / "manifest.json", project)
    if destination.exists():
        raise ValueError("coverage destination already exists")
    pointer = json.loads((detail_root / "current-manifest.json").read_text(encoding="utf-8"))
    database = (detail_root / pointer["database_path"]).resolve()
    if not database.is_relative_to(detail_root.resolve()) or sha256(database) != pointer["database_sha256"]:
        raise ValueError("detail database does not match pointer")
    entities_path = data_root / "p0/entities.jsonl"
    entities = {}
    for line in entities_path.read_text(encoding="utf-8").splitlines():
        row = json.loads(line)
        if row["entity_id"] in entities:
            raise ValueError("duplicate catalog entity")
        entities[row["entity_id"]] = row
    with closing(sqlite3.connect(database.as_uri() + "?mode=ro", uri=True)) as db:
        db.row_factory = sqlite3.Row
        db.execute("PRAGMA query_only=ON")
        for row in db.execute("SELECT * FROM entities"):
            entities.setdefault(row["entity_id"], dict(row))
        details = defaultdict(list)
        for row in db.execute("SELECT * FROM detail_records ORDER BY detail_record_id"):
            record = dict(row)
            for key in ("base", "scaling", "source_refs", "multipliers"):
                record[key] = json.loads(record.pop(key + "_json", "{}"))
            details[row["entity_id"]].append(record)
        acquisitions = defaultdict(list)
        for row in db.execute("SELECT * FROM acquisitions ORDER BY acquisition_id"):
            acquisitions[row["entity_id"]].append(dict(row))
        relations = [dict(row) for row in db.execute("SELECT * FROM relations ORDER BY relationship_id")]
        sources = [dict(row) for row in db.execute("SELECT * FROM sources ORDER BY source_key")]
    fields = []
    variant_contexts = []
    catalog = []
    for entity_id, entity in sorted(entities.items()):
        kind = entity["entity_type"]
        if kind in {"location", "skill"}:
            continue
        records = details[entity_id]
        catalog.append({key: entity.get(key) for key in (
            "entity_id", "entity_type", "name_zh", "name_en", "is_dlc", "identity_id", "form_id",
        )} | {"catalog_evidence": "p0/entities.jsonl or selected detail entities", "relation_review": "pending" if kind == "character" else "not_applicable"})
        selectors = required_fields(kind)
        for record in records or [None]:
            context = {key: record[key] if record else None for key in (
                "game_version", "context", "upgrade_level", "affinity",
            )}
            context.update(cycle=None, phase=None, region=None, multiplayer=None)
            for field, selector in selectors.items():
                value = lookup(record, selector) if record else None
                fields.append({
                    "entity_id": entity_id, "field": field, "selector": selector,
                    "context": context, "status": "known" if value is not None else "missing",
                    "value_sha256": hashlib.sha256(json.dumps(value, sort_keys=True).encode()).hexdigest() if value is not None else None,
                    "evidence_ids": [record["detail_record_id"]] if value is not None else [],
                    "source_refs": record["source_refs"] if record else [],
                    "gap_layer": "projection_present_ui_and_semantics_pending" if value is not None else "source_mapping_projection_pending",
                    "semantic_review": "pending", "unit_review": "pending",
                })
            if record:
                # Preserve every explicitly available level and custom variant.
                # Do not invent their Cartesian product or equate a multiplier
                # with a final player-facing statistic.
                for family, context_key in (("reinforcement", "level"), ("custom_variants", "variant_id")):
                    for variant in record["multipliers"].get(family, []):
                        variant_contexts.append({
                            "entity_id": entity_id, "family": family,
                            "variant_id": str(variant[context_key]),
                            "context": {**context, "upgrade_level": variant.get("level", variant.get("reinforce_level")),
                                        "affinity": None, "gem_id": variant.get("gem_id")},
                            "fields": sorted(selectors), "status": "missing",
                            "evidence_ids": [record["detail_record_id"]],
                            "source_row_id": variant.get("source_row_id"),
                            "gap_layer": "final_values_and_variant_mapping_pending",
                            "source_value_sha256": hashlib.sha256(json.dumps(variant, sort_keys=True).encode()).hexdigest(),
                        })
        if not selectors:
            fields.append({"entity_id": entity_id, "field": "equipment_or_enemy_stats", "context": {}, "status": "not_applicable", "reason": "outside equipment/enemy numeric fields", "evidence_ids": []})
        if kind not in {"character", "boss", "creature"}:
            for field in ("location", "acquisition_type", "prerequisites_json"):
                rows = acquisitions[entity_id]
                # An empty prerequisite list is not proof that no prerequisite exists.
                present = [row for row in rows if row[field] not in (None, "", "[]", "null")]
                fields.append({"entity_id": entity_id, "field": "acquisition." + field, "context": {"version": "per-source"}, "status": "known" if present else "missing", "evidence_ids": [row["acquisition_id"] for row in present], "source_refs": [json.loads(row["source_refs_json"]) for row in present], "semantic_review": "pending", "gap_layer": "projection_present_ui_and_semantics_pending" if present else "source_mapping_projection_pending"})
        else:
            fields.append({"entity_id": entity_id, "field": "acquisition", "context": {}, "status": "not_applicable", "reason": "character/enemy is not a collectible", "evidence_ids": []})
    character_ids = {row["entity_id"] for row in catalog if row["entity_type"] == "character"}
    # Named bosses and creature records may also be story characters. Keep
    # them in a separate review queue instead of silently narrowing the graph.
    relation_catalog = [
        {"entity_id": row["entity_id"], "entity_type": row["entity_type"],
         "is_dlc": row["is_dlc"], "classification_review": "pending",
         "relation_review": "pending", "exclusion_reason": None}
        for row in catalog if row["entity_type"] in {"character", "boss", "creature"}
    ]
    incident = {row[key] for row in relations for key in ("source_entity_id", "target_entity_id")}
    for row in catalog:
        if row["entity_id"] in character_ids:
            row["relation_ids"] = [r["relationship_id"] for r in relations if row["entity_id"] in (r["source_entity_id"], r["target_entity_id"])]
            row["relation_gap"] = "existing_edges_need_p10_review" if row["entity_id"] in incident else "no_edge_in_selected_build_not_no_story_relation"
    target_keys = [(row["entity_id"], row["field"], json.dumps(row["context"], sort_keys=True)) for row in fields]
    if len(target_keys) != len(set(target_keys)):
        raise ValueError("duplicate entity/field/context")
    variant_keys = [(row["entity_id"], row["family"], row["variant_id"], json.dumps(row["context"], sort_keys=True)) for row in variant_contexts]
    if len(variant_keys) != len(set(variant_keys)):
        raise ValueError("duplicate variant context")
    variant_field_count = sum(len(row["fields"]) for row in variant_contexts)
    states = Counter(row["status"] for row in fields)
    states["missing"] += variant_field_count
    source_path = data_root / "sources/detail-structured/source_manifest.json"
    manifest = {
        "schema_version": 1, "build_id": pointer["active_build_id"],
        "inputs": {"entities": sha256(entities_path), "detail_database": sha256(database), "detail_pointer": sha256(detail_root / "current-manifest.json"), "source_manifest": sha256(source_path)},
        "denominator_sha256": hashlib.sha256(json.dumps([target_keys, variant_keys, [row["fields"] for row in variant_contexts]], ensure_ascii=False).encode()).hexdigest(),
        "entity_count": len(catalog), "field_context_count": len(fields) + variant_field_count,
        "base_field_context_count": len(fields), "variant_context_count": len(variant_contexts),
        "variant_field_context_count": variant_field_count,
        "types": dict(Counter(row["entity_type"] for row in catalog)),
        "scope": dict(Counter("dlc" if row["is_dlc"] else "base" for row in catalog)),
        "states": dict(states),
        "characters": len(character_ids), "existing_relations": len(relations), "p10_reviewed_relations": 0,
        "relation_directory_candidates": len(relation_catalog),
        "characters_without_edges": len(character_ids - incident),
        "limitations": ["known means projection presence, not human verification", "unknown versions/NG/phase/multiplayer remain null", "unmapped variants must append to denominator, never replace or shrink it", "conflicting values not yet semantically reviewed", "historical screenshot entities other than Millicent are unknown", "source license strings are declarations, not redistribution authorization"],
    }
    destination.mkdir(parents=True)
    write_new(destination / "catalog.json", catalog)
    write_new(destination / "relation-catalog.json", relation_catalog)
    write_new(destination / "variant-contexts.json", variant_contexts)
    with (destination / "fields.jsonl").open("x", encoding="utf-8") as stream:
        for row in fields:
            stream.write(json.dumps(row, ensure_ascii=False, sort_keys=True) + "\n")
    write_new(destination / "sources.json", {"database_sources": sources, "declared_manifest": json.loads(source_path.read_text(encoding="utf-8")), "publication": "not_authorized", "new_import": "not_authorized"})
    manifest["outputs"] = {name: sha256(destination / name) for name in ("catalog.json", "fields.jsonl", "variant-contexts.json", "relation-catalog.json", "sources.json")}
    write_new(destination / "manifest.json", manifest)
    return manifest
