"""Bind base images and independently verified Mod mappings (including derived skills) to a local three-dataset build."""
from __future__ import annotations

import argparse
from collections import Counter, defaultdict
from contextlib import closing
from hashlib import sha256
import json
from pathlib import Path
import sqlite3
from typing import Any
import xml.etree.ElementTree as ET

from elden_rag.ingest.image_mapping import (
    build_cross_dataset_image_mapping,
    build_skill_image_bindings,
    manifest_sha256,
    rebind_image_manifest,
)
from elden_rag.ingest.tht_icons import extract_entity_icon_ids
from elden_rag.storage import DetailReadOnlyRepository
from elden_rag.storage.entry_images import EntryImageStore


def read(path: Path) -> dict[str, Any]:
    return json.loads(path.read_bytes())


def builds(root: Path) -> tuple[str, str, str]:
    rag = read(root / "rag/current-manifest.json")["active_build_id"]
    detail = read(root / "detail/current-manifest.json")
    if detail["rag_baseline"]["build_id"] != rag:
        raise ValueError(f"unpaired RAG and detail builds in {root}")
    return rag, detail["active_build_id"], detail["options"]["detail_game_version"]


def detail_db(root: Path, build: str) -> sqlite3.Connection:
    path = root / "detail" / build / "knowledge.sqlite3"
    db = sqlite3.connect(path.resolve().as_uri() + "?mode=ro", uri=True)
    db.row_factory = sqlite3.Row
    return db


def _extract_icon_id_from_entry(entry: dict[str, Any]) -> int | None:
    thumb = entry.get("thumbnail")
    url = thumb.get("url") if isinstance(thumb, dict) else None
    if not isinstance(url, str):
        return None
    stem = Path(url).stem
    return int(stem) if stem.isdecimal() and int(stem) > 0 else None


def _load_direct_ash_by_skill_from_gem_param(
    params_dir: Path,
    valid_ash_ids: set[str],
) -> dict[str, list[str]]:
    gem_path = params_dir / "EquipParamGem.param.xml"
    if not gem_path.is_file():
        return {}
    doc = ET.parse(gem_path).getroot()
    defaults = {f.attrib["name"]: f.get("defaultValue", "") for f in doc.findall("./fields/field")}
    by_skill: dict[str, set[str]] = defaultdict(set)
    for row in doc.findall("./rows/row"):
        rid = row.attrib["id"]
        gem_eid = f"er:gem:{rid}"
        if gem_eid not in valid_ash_ids:
            continue
        merged = defaults | row.attrib
        raw_sid = merged.get("swordArtsParamId")
        try:
            sid = int(float(raw_sid)) if raw_sid not in (None, "") else 0
        except (TypeError, ValueError):
            sid = 0
        if sid > 0:
            by_skill[f"er:skill:{sid}"].add(gem_eid)
    return {k: sorted(v) for k, v in by_skill.items()}


def _load_target_dataset_graph(
    root: Path,
) -> tuple[dict[str, dict[str, Any]], list[str], set[str], list[dict[str, Any]], dict[str, str], dict[str, str]]:
    """Read entities, skills, ashes, weapon_skill_relations, and canonical weapon map via DetailReadOnlyRepository."""
    with DetailReadOnlyRepository.open_current(root / "detail") as repo:
        entities = {e["entity_id"]: e for e in repo.iter_entities()}
        skills = sorted(eid for eid, ent in entities.items() if ent.get("entity_type") == "skill")
        valid_ashes = {eid for eid, ent in entities.items() if ent.get("entity_type") == "ash_of_war"}
        relations = [
            dict(row)
            for row in repo._connection.execute(
                "SELECT * FROM weapon_skill_relations WHERE build_id=?",
                (repo.build_id,),
            )
        ]
        # Canonical weapon mapping from prepared catalog (groups infusions -> canonical weapon)
        canonical_map: dict[str, str] = {}
        canonical_types: dict[str, str] = {}
        cat_path = repo.database_path.parent / "catalog.sqlite3"
        if cat_path.is_file():
            with closing(sqlite3.connect(cat_path.resolve().as_uri() + "?mode=ro", uri=True)) as cdb:
                for mid, cid in cdb.execute("SELECT id, canonical_id FROM member"):
                    canonical_map[str(mid)] = str(cid)
                for cid, ctype in cdb.execute("SELECT id, type FROM entity"):
                    canonical_types[str(cid)] = str(ctype)
        return entities, skills, valid_ashes, relations, canonical_map, canonical_types


def _verified_gem_rows(params: Path, manifest: Path, release: str) -> tuple[str, str, dict[str, dict[str, str]]]:
    catalog = read(manifest)
    origin = catalog["canonical_source"]
    tables = [row for row in catalog["tables"] if row["name"] == "EquipParamGem"]
    raw = (params / "EquipParamGem.param.xml").read_bytes()
    digest = sha256(raw).hexdigest()
    if (catalog["schema_version"] != 1 or catalog["scope"] != "structured_entry_detail_non_rag"
            or release != "1.17.1" or str(origin["regulation_version_code"]) != "11711000"
            or origin["sha256"] != manifest_sha256(params.parent / "regulation.bin")
            or len(tables) != 1 or tables[0]["sha256"] != digest):
        raise ValueError("base parameter source is not paired with this release")
    doc = ET.fromstring(raw)
    fields = doc.findall("./fields/field")
    defaults = {f.attrib["name"]: f.get("defaultValue", "") for f in fields}
    if len(defaults) != len(fields):
        raise ValueError("base gem fields are ambiguous")
    rows: dict[str, dict[str, str]] = {}
    for row in doc.findall("./rows/row"):
        rid = row.attrib["id"]
        if rid in rows or not rid.isdecimal() or str(int(rid)) != rid:
            raise ValueError("base gem row ID is ambiguous")
        rows[rid] = defaults | row.attrib
    return "sha256:" + origin["sha256"], digest, rows


def _verified_base_entity(row: dict, game_id: str, detail: str, revision: str) -> bool:
    sources = {r.get("revision") for r in row.get("source_refs", ())
               if r.get("source_id") == "local_regulation" and r.get("kind") == "fact"}
    return (row.get("build_id") == detail and row.get("game_id") == game_id
            and row.get("verification_status") == "verified_by_game_id" and sources == {revision})


def _base_ash_review(
    *, params: Path, source_manifest: Path | None, release: str, detail: str,
    entities: dict[str, dict], unresolved: dict[str, dict], images: EntryImageStore,
) -> dict[str, Any]:
    """Supplement unresolved skills using only one directly linked, already approved Ash image."""
    manifest = source_manifest or params.parent.parent / "detail-structured/source_manifest.json"
    if source_manifest is None and not manifest.is_file():
        return {"status": "no_source_manifest", "links": {}}
    revision, digest, rows = _verified_gem_rows(params, manifest, release)
    candidates: dict[str, list[str]] = defaultdict(list)
    for rid, row in rows.items():
        ash = f"er:gem:{rid}"
        if entities.get(ash, {}).get("entity_type") != "ash_of_war":
            continue
        raw = row.get("swordArtsParamId", "")
        if not raw.removeprefix("-").isdecimal():
            raise ValueError("base gem skill ID must be an integer")
        if int(raw) > 0:
            candidates[f"er:skill:{int(raw)}"].append(rid)

    links: dict[str, str] = {}
    for skill, gap in unresolved.items():
        if gap["reason"] not in {"ambiguous_multiple_weapons", "no_relation_candidate", "unique_weapon_missing_image"}:
            continue
        if len(candidates[skill]) != 1:
            continue
        rid = candidates[skill][0]
        ash = f"er:gem:{rid}"
        skill_game_id = f"SwordArts:{skill.removeprefix('er:skill:')}"
        if (not _verified_base_entity(entities[ash], f"Gem:{rid}", detail, revision)
                or not _verified_base_entity(entities[skill], skill_game_id, detail, revision)):
            continue
        icon = rows[rid].get("iconId", "")
        approved = images.images.get(ash)
        if not icon.isdecimal() or int(icon) <= 0 or not approved or approved.alternatives:
            continue
        filename = f"{int(icon):05}.webp"
        for kind, resource in (("thumb", approved.thumbnail), ("detail", approved.detail)):
            path = images.file(images.version, kind, filename)
            if (resource.url != f"/media/entry-images/{images.version}/{kind}/{filename}"
                    or not path or not path.stat().st_size):
                break
        else:
            links[skill] = ash
    return {
        "status": "verified", "release": release, "regulation_revision": revision,
        "gem_xml_sha256": digest, "source_image_manifest_sha256": images.manifest_sha256, "links": links,
    }


def prepare_base(
    root: Path, source: Path, output: Path, *, params: Path | None = None, source_manifest: Path | None = None,
) -> tuple[EntryImageStore, dict[str, str], dict[str, Any]]:
    rag, detail, release = builds(root)
    original = read(source / "manifest.json")
    entities_map, skills, valid_ashes, relations, canonical_map, _ = _load_target_dataset_graph(root)
    entities = {eid: ent["game_id"] for eid, ent in entities_map.items() if ent.get("game_id")}
    entries = original["entries"]

    def derive(direct: dict[str, str]) -> tuple[dict, dict]:
        return build_skill_image_bindings(
            skill_entity_ids=skills, weapon_skill_relations=relations, source_entries=entries,
            canonical_weapon_map=canonical_map, valid_ash_entity_ids=valid_ashes,
            direct_ash_by_skill={sid: [aid] for sid, aid in direct.items()},
        )

    bindings, skill_audit = derive({})
    if params is not None:
        review = _base_ash_review(
            params=params, source_manifest=source_manifest, release=release, detail=detail,
            entities=entities_map, unresolved=skill_audit["unresolved_by_skill"],
            images=EntryImageStore(source, rag_build_id=original["rag_build_id"]),
        )
        if review["links"]:
            bindings, skill_audit = derive(review["links"])
        skill_audit["base_parameter_review"] = review
    extra = {eid: entries[row["source_entity_id"]] for eid, row in bindings.items()}
    rebind_image_manifest(
        source_manifest_path=source / "manifest.json",
        target_rag_build_id=rag,
        target_detail_build_ids=[detail],
        extra_entries=extra,
        output_manifest_path=output / "manifest.json",
    )
    version = original["asset_version"]
    for kind in ("thumb", "detail"):
        folder = output / version / kind
        folder.mkdir(parents=True, exist_ok=False)
        for path in (source / version / kind).glob("*.webp"):
            (folder / path.name).hardlink_to(path)
    return EntryImageStore(output, rag_build_id=rag), entities, skill_audit


def paired_entities(root: Path, dataset: str, detail: str) -> dict[str, tuple[str, str]]:
    if dataset == "the-hollow-throne":
        reviews = read(root / "review-manifest.json")["entities"]
        return {
            eid: ("same_entity", meta["original_entity_id"])
            for eid, meta in reviews.items()
            if meta.get("mapping_status") == "matched"
            and meta.get("original_entity_id")
            and not meta.get("replacement_of")
            and meta.get("diff_status") in {"modified", "unchanged", "partial"}
        }
    pairs: dict[str, tuple[str, str]] = {}
    with closing(detail_db(root, detail)) as db:
        rows = db.execute(
            "SELECT entity_id,section_json FROM entry_enrichments WHERE build_id=? AND kind='dataset_diff'",
            (detail,),
        )
        for eid, section in rows:
            data = json.loads(section)["data"]
            if (
                data["dataset_id"] == dataset
                and data["paired_dataset_id"] == "eldenring"
                and data["status"] in {"modified", "unchanged", "partial"}
                and data.get("paired_entity_id")
            ):
                pairs[eid] = ("same_entity", data["paired_entity_id"])
    return pairs


def _build_missing_image_audit(
    *,
    dataset: str,
    entities: dict[str, dict[str, Any]],
    canonical_types: dict[str, str],
    native_entries: dict[str, Any],
    mapped_entries: dict[str, Any],
    mod_icons: dict[str, int],
    pairs: dict[str, tuple[str, str]],
    skill_audit: dict[str, Any],
    tht_reviews: dict[str, Any] | None = None,
) -> dict[str, Any]:
    icon_bearing_types = {
        "weapon", "shield", "ammo", "armor", "talisman", "sorcery",
        "incantation", "ash_of_war", "spirit_ash", "consumable", "item", "material", "skill",
    }
    by_type_counts: dict[str, dict[str, int]] = defaultdict(lambda: {"total": 0, "bound": 0, "missing": 0})
    by_type_reasons: dict[str, Counter[str]] = defaultdict(Counter)
    missing_samples: dict[str, list[dict[str, Any]]] = defaultdict(list)
    skill_unresolved = skill_audit.get("unresolved_by_skill") or {}

    for cid, ctype in sorted(canonical_types.items()):
        if ctype not in icon_bearing_types:
            continue
        by_type_counts[ctype]["total"] += 1
        if cid in native_entries or cid in mapped_entries:
            by_type_counts[ctype]["bound"] += 1
            continue
        by_type_counts[ctype]["missing"] += 1
        ent = entities.get(cid) or {}
        if ctype == "skill":
            reason = str((skill_unresolved.get(cid) or {}).get("reason") or "no_relation_candidate")
        else:
            gid = ent.get("game_id")
            ic = mod_icons.get(cid)
            if not gid or ":" not in str(gid) or str(gid).split(":")[0] not in {"Weapon", "Protector", "Accessory", "Goods", "Gem"}:
                reason = "missing_param_game_id"
            elif ic is None or ic <= 0:
                reason = "param_icon_id_zero_or_missing"
            elif tht_reviews is not None:
                meta = tht_reviews.get(cid) or {}
                if meta.get("replacement_of") or meta.get("mapping_status") == "new":
                    reason = "mod_new_or_replaced_no_native_asset"
                elif meta.get("mapping_status") != "matched":
                    reason = f"pairing_unverified:{meta.get('mapping_status') or 'unknown'}"
                else:
                    reason = "base_asset_unavailable_or_icon_changed"
            else:
                if cid not in pairs:
                    reason = "mod_new_or_unpaired_no_native_asset"
                else:
                    reason = "icon_changed_or_missing_in_source"
        by_type_reasons[ctype][reason] += 1
        if len(missing_samples[ctype]) < 15:
            missing_samples[ctype].append({
                "entity_id": cid,
                "name_zh": ent.get("name_zh"),
                "reason": reason,
                "icon_id": mod_icons.get(cid),
            })

    return {
        "dataset": dataset,
        "by_type": {
            t: {
                **by_type_counts[t],
                "missing_reasons": dict(sorted(by_type_reasons[t].items())),
                "missing_samples": missing_samples[t],
            }
            for t in sorted(by_type_counts)
        },
        "skill_derivation": {
            "total_skills": skill_audit.get("total_skills"),
            "mapped_total": skill_audit.get("mapped_total"),
            "counts": skill_audit.get("counts"),
        },
    }


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__)
    for name in ("pair", "tht", "base-images", "base-params", "convergence-params", "tht-params", "output"):
        parser.add_argument("--" + name, required=True, type=Path)
    parser.add_argument("--convergence-native-images", type=Path, default=None)
    parser.add_argument("--tht-native-images", type=Path, default=None)
    parser.add_argument("--base-parameter-manifest", type=Path, help="Optional explicit base detail source manifest")
    args = parser.parse_args()
    args.output.mkdir(parents=True, exist_ok=False)

    base_path = args.output / "eldenring"
    base, base_entities_gid, base_skill_audit = prepare_base(
        args.pair / "eldenring", args.base_images, base_path,
        params=args.base_params, source_manifest=args.base_parameter_manifest,
    )
    base_manifest = read(base_path / "manifest.json")
    base_manifest_entries = base_manifest["entries"]

    base_ids = [(eid, gid) for eid, gid in base_entities_gid.items() if gid and eid in base.images]
    base_icons = extract_entity_icon_ids(base_ids, args.base_params)

    full_audit: dict[str, Any] = {
        "eldenring": {
            "native_entries": len(base.images),
            "skill_derivation": {
                "total_skills": base_skill_audit.get("total_skills"),
                "mapped_total": base_skill_audit.get("mapped_total"),
                "counts": base_skill_audit.get("counts"),
                "base_parameter_review": base_skill_audit["base_parameter_review"],
            },
        }
    }

    for dataset, root, params, native_override in (
        ("convergence", args.pair / "convergence", args.convergence_params, args.convergence_native_images),
        ("the-hollow-throne", args.tht, args.tht_params, args.tht_native_images),
    ):
        rag, detail, release = builds(root)
        entities, skills, valid_ashes, relations, canonical_map, canonical_types = _load_target_dataset_graph(root)
        pairs = paired_entities(root, dataset, detail)

        native_path = native_override if native_override and (native_override / "manifest.json").is_file() else (
            root / "images" if (root / "images/manifest.json").is_file() else None
        )
        native_manifest = read(native_path / "manifest.json") if native_path else None
        native_entries = native_manifest["entries"] if native_manifest else {}

        # Extract icon IDs for ALL target entities with a 5-table game_id (supports cross-ID pairs & full audit)
        all_target_gids = [(eid, ent["game_id"]) for eid, ent in entities.items() if ent.get("game_id")]
        mod_icons = extract_entity_icon_ids(all_target_gids, params)

        mapping, report = build_cross_dataset_image_mapping(
            target_dataset=dataset,
            target_release=release,
            target_rag_build_id=rag,
            target_detail_build_ids=[detail],
            source_manifest_path=base_path / "manifest.json",
            target_entities=({"entity_id": eid} for eid in entities),
            identity_relations=pairs,
            target_icon_ids=mod_icons,
            source_icon_ids=base_icons,
            native_entity_ids=native_entries,
        )

        # Build unified approved image candidate pool for target-dataset skill derivation:
        # 1. Verified cross-dataset mapped entities (source_dataset='eldenring')
        # 2. Target-dataset native verified entities (source_dataset=dataset) — takes precedence
        resolved_sources: dict[str, dict[str, Any]] = {}
        for eid, rec in mapping["entries"].items():
            src_eid = rec["source_entity_id"]
            src_entry = base_manifest_entries.get(src_eid)
            thumb_url = (src_entry.get("thumbnail") or {}).get("url") if isinstance(src_entry, dict) else None
            resolved_sources[eid] = {
                "source_dataset": rec["source_dataset"],
                "source_entity_id": src_eid,
                "source_variant": rec.get("source_variant"),
                "icon_id": rec["icon_id"],
                "thumb_url": thumb_url or f"eldenring:{rec['icon_id']}",
            }
        for eid, entry in native_entries.items():
            ic = _extract_icon_id_from_entry(entry)
            if ic is not None:
                thumb_url = (entry.get("thumbnail") or {}).get("url")
                resolved_sources[eid] = {
                    "source_dataset": dataset,
                    "source_entity_id": eid,
                    "source_variant": None,
                    "icon_id": ic,
                    "thumb_url": thumb_url or f"{dataset}:{ic}",
                }

        direct_ash_by_skill = _load_direct_ash_by_skill_from_gem_param(params, valid_ashes)
        skill_bindings, skill_audit = build_skill_image_bindings(
            skill_entity_ids=skills,
            weapon_skill_relations=relations,
            resolved_sources=resolved_sources,
            canonical_weapon_map=canonical_map,
            direct_ash_by_skill=direct_ash_by_skill,
            valid_ash_entity_ids=valid_ashes,
            default_source_dataset=dataset,
        )

        uses_native_derivation = False
        for skill_id, srec in sorted(skill_bindings.items()):
            if skill_id in native_entries or skill_id in mapping["entries"]:
                continue
            mapping["entries"][skill_id] = srec
            if srec["source_dataset"] == dataset:
                uses_native_derivation = True

        if uses_native_derivation:
            assert native_path is not None and native_manifest is not None
            mapping["native_asset_version"] = native_manifest["asset_version"]
            mapping["native_manifest_sha256"] = manifest_sha256(native_path / "manifest.json")

        mapping["entries"] = dict(sorted(mapping["entries"].items()))
        if not mapping["entries"]:
            raise ValueError(f"no verified icon matches for {dataset}")

        path = args.output / f"{dataset}.json"
        path.write_text(json.dumps(mapping, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")

        # Strict runtime verification via EntryImageStore
        EntryImageStore(
            native_path,
            rag_build_id=rag,
            dataset_id=dataset,
            api_prefix=f"/datasets/{dataset}",
            mapping_manifest_path=path,
            source_stores={"eldenring": base},
        )

        tht_reviews = read(root / "review-manifest.json")["entities"] if dataset == "the-hollow-throne" else None
        ds_audit = _build_missing_image_audit(
            dataset=dataset,
            entities=entities,
            canonical_types=canonical_types,
            native_entries=native_entries,
            mapped_entries=mapping["entries"],
            mod_icons=mod_icons,
            pairs=pairs,
            skill_audit=skill_audit,
            tht_reviews=tht_reviews,
        )
        ds_audit["cross_dataset_report"] = report
        ds_audit["native_entries"] = len(native_entries)
        ds_audit["mapped_entries"] = len(mapping["entries"])
        full_audit[dataset] = ds_audit
        print(json.dumps({"dataset": dataset, "cross_mapped": report["mapped_total"], "native": len(native_entries), "skills_bound": skill_audit["mapped_total"], "skill_counts": skill_audit["counts"]}, ensure_ascii=False))

    (args.output / "image-audit-report.json").write_text(
        json.dumps(full_audit, ensure_ascii=False, indent=2) + "\n",
        encoding="utf-8",
    )


if __name__ == "__main__":
    main()
