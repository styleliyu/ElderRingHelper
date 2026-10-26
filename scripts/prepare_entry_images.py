"""Build local-only entry icon candidates without changing knowledge databases.

Commands: references reads an explicitly selected validated RAG build; render
decodes exact-name extractions using Pillow (offline build dependency only).
Generated bindings are candidates, never an implicit runtime fallback.
"""
from __future__ import annotations

import argparse
from collections import Counter
from concurrent.futures import ThreadPoolExecutor
import hashlib
import json
from pathlib import Path
import shutil
from types import SimpleNamespace
import xml.etree.ElementTree as ET

from elden_rag.application.catalog import CatalogService
from elden_rag.storage.repository import ReadOnlyRepository
from elden_rag.storage.detail_repository import DetailReadOnlyRepository

TABLES = {
    "Weapon": ("EquipParamWeapon", ("iconId",)),
    "Protector": ("EquipParamProtector", ("iconIdM", "iconIdF")),
    "Accessory": ("EquipParamAccessory", ("iconId",)),
    "Goods": ("EquipParamGoods", ("iconId",)),
    "Gem": ("EquipParamGem", ("iconId",)),
}
TARGET_TYPES = frozenset({
    "weapon", "shield", "armor", "talisman", "ammo", "item", "consumable",
    "material", "sorcery", "incantation", "spirit_ash", "ash_of_war",
})


def save(path: Path, value: object) -> None:
    path.write_text(json.dumps(value, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")


def load_params(root: Path, table: str) -> dict[str, dict[str, str]]:
    document = ET.parse(root / f"{table}.param.xml").getroot()
    defaults = {f.attrib["name"]: f.get("defaultValue", "") for f in document.findall("./fields/field")}
    rows = {}
    for row in document.findall("./rows/row"):
        if row.attrib["id"] in rows:
            raise ValueError(f"duplicate {table} row: {row.attrib['id']}")
        rows[row.attrib["id"]] = defaults | row.attrib
    return rows


def icon_references(entity: dict, tables: dict) -> list[dict]:
    namespace, separator, record_id = (entity.get("game_id") or "").partition(":")
    if not separator or namespace not in TABLES:
        return [{"entity_id": entity["entity_id"], "status": "unsupported_namespace"}]
    table, fields = TABLES[namespace]
    row = tables[table].get(record_id)
    if row is None:
        return [{"entity_id": entity["entity_id"], "table": table, "row_id": record_id, "status": "missing_param_row"}]
    # Goods identities use Goods icons, including spells. Never substitute a
    # same-numbered Magic row: the two ID namespaces have different meanings.
    return [{
        "entity_id": entity["entity_id"], "table": table, "row_id": record_id,
        "field": field, "icon_id": int(row[field]),
        "status": "referenced" if int(row[field]) > 0 else "missing_icon_reference",
    } for field in fields]


def references(args: argparse.Namespace) -> None:
    regulation = getattr(args, "regulation_source", None) or args.params.parent / "regulation.bin"
    source_bytes = regulation.read_bytes()
    if source_bytes != (args.game / "regulation.bin").read_bytes():
        raise ValueError("installed game regulation differs from the parameter source snapshot")
    source_revision = "sha256:" + hashlib.sha256(source_bytes).hexdigest()
    convergence_manifest = getattr(args, "convergence_manifest", None)
    if convergence_manifest is not None:
        from elden_rag.ingest.convergence import validate_manifest
        manifest = validate_manifest(convergence_manifest)
        if manifest["canonical_source"]["sha256"] != source_revision.removeprefix("sha256:"):
            raise ValueError("Mod regulation differs from its canonical source manifest")
        expected = {row["name"]: row["sha256"] for row in manifest["tables"]}
        for name, _ in TABLES.values():
            if hashlib.sha256((args.params / f"{name}.param.xml").read_bytes()).hexdigest() != expected.get(name):
                raise ValueError(f"Mod icon parameter source differs: {name}")
    tables = {name: load_params(args.params, name) for name, _ in TABLES.values()}
    with ReadOnlyRepository(args.database, manifest_path=args.manifest) as repository:
        if convergence_manifest is not None and any(
            source["dataset"] != "convergence" for row in repository.iter_chunks() for source in row["sources"]
        ):
            raise ValueError("Mod image references require a Convergence corpus")
        entities = list(repository.iter_entities())
        by_id = {e["entity_id"]: e for e in entities}
        # Use the product's actual identity grouping/canonical selection, without
        # building unrelated geography, numeric, or acquisition facets.
        catalog = CatalogService(SimpleNamespace(
            build_id=repository.build_id, iter_entities=lambda: iter(entities), iter_acquisitions=lambda: iter(()),
        ))
        groups = []
        for canonical, members in sorted(catalog.member_ids.items()):
            e = by_id[canonical]
            category = "ammo" if e.get("subcategory") in {"arrow", "bolt"} else e["entity_type"]
            if category not in TARGET_TYPES:
                continue
            for member in members:
                revisions = {r.get("revision") for r in by_id[member].get("source_refs", []) if r.get("source_id") == "local_regulation"}
                if revisions and revisions != {source_revision}:
                    raise ValueError(f"parameter source differs from catalog member: {member}")
            groups.append({
                "entity_id": canonical, "member_ids": list(members), "type": category,
                "name_zh": e.get("name_zh"), "name_en": e.get("name_en"), "is_dlc": e.get("is_dlc"),
                "references": [ref for member in members for ref in icon_references(by_id[member], tables)],
            })
        document = {
            "schema_version": 1, "build_id": repository.build_id,
            "dataset_id": "convergence" if convergence_manifest is not None else "eldenring",
            "database": str(args.database.resolve()), "manifest": str(args.manifest.resolve()),
            "param_root": str(args.params.resolve()), "catalog_entities": len(catalog.member_ids),
            "regulation_revision": source_revision, "regulation_matches_installed_game": True,
            "param_xml_sha256": {name: hashlib.sha256((args.params / f"{name}.param.xml").read_bytes()).hexdigest() for name, _ in TABLES.values()},
            "excluded_types": dict(Counter(by_id[e]["entity_type"] for e in catalog.member_ids if e not in {g['entity_id'] for g in groups})),
            "groups": groups,
        }
        catalog.close()
    args.output.mkdir(parents=True, exist_ok=False)
    save(args.output / "references.json", document)
    ids = sorted({r["icon_id"] for group in groups for r in group["references"] if r["status"] == "referenced"})
    # Icon zero is extracted only as a placeholder comparison, never bound.
    (args.output / "requested-icons.txt").write_text("\n".join(map(str, sorted({0, *ids}))) + "\n", encoding="utf-8")
    print(json.dumps({"target_entities": len(groups), "unique_referenced_icons": len(ids), "build_id": document["build_id"]}))


def render_image(item: dict, native: Path, output: Path, placeholder_digest: str | None = None) -> dict:
    from PIL import Image

    icon_id = item["icon_id"]
    record = dict(item)
    try:
        with Image.open(native / item["dds_path"]) as source:
            if source.format != "DDS":
                raise ValueError("not DDS content")
            source.load()
            image = source.convert("RGBA")
            record.update(format=source.format, source_size=list(source.size), alpha_bbox=image.getchannel("A").getbbox())
        record["pixel_digest"] = hashlib.sha256(image.tobytes()).hexdigest()
        if not record["alpha_bbox"]:
            record["status"] = "blank"
        elif icon_id == 0:
            record["status"] = "placeholder_reference"
        elif record["pixel_digest"] == placeholder_digest:
            record["status"] = "matches_placeholder"
        else:
            record["status"] = "decoded_pending_visual_review"
            record["variants"] = {}
            for kind, limit in (("thumb", 160), ("detail", 1024)):
                variant = image.copy()
                variant.thumbnail((limit, limit), Image.Resampling.LANCZOS)
                relative = f"{kind}/{icon_id:05}.webp"
                variant.save(output / relative, format="WEBP", quality=88, method=4)
                with Image.open(output / relative) as check:
                    check.load()
                    if check.format != "WEBP" or check.size != variant.size:
                        raise ValueError("invalid WebP roundtrip")
                    if check.convert("RGBA").getchannel("A").tobytes() != variant.getchannel("A").tobytes():
                        raise ValueError("alpha changed during WebP encoding")
                record["variants"][kind] = {"path": relative, "size": list(variant.size), "bytes": (output / relative).stat().st_size}
    except (OSError, ValueError, NotImplementedError) as exc:
        record["status"] = "decode_failed"
        record["error"] = str(exc)
        record.pop("variants", None)
    return record


def render(args: argparse.Namespace) -> None:
    references_doc = json.loads((args.references / "references.json").read_text(encoding="utf-8"))
    extraction = json.loads((args.native / "extracted.json").read_text(encoding="utf-8"))
    args.output.mkdir(parents=True, exist_ok=False)
    for size in ("thumb", "detail"):
        (args.output / size).mkdir()
    textures = sorted(extraction["textures"], key=lambda r: r["icon_id"])
    if len({r["icon_id"] for r in textures}) != len(textures):
        raise ValueError("duplicate extracted icon ID")
    images = {}
    placeholder = next((r for r in textures if r["icon_id"] == 0), None)
    if placeholder:
        images[0] = render_image(placeholder, args.native, args.output)
    with ThreadPoolExecutor(max_workers=args.workers) as pool:
        for record in pool.map(
            lambda item: render_image(item, args.native, args.output, images.get(0, {}).get("pixel_digest")),
            (r for r in textures if r["icon_id"] != 0),
        ):
            images[record["icon_id"]] = record
    groups = []
    for group in references_doc["groups"]:
        refs = [{**r, "image_status": images.get(r.get("icon_id"), {}).get("status", "not_extracted")} for r in group["references"]]
        candidates = sorted({r["icon_id"] for r in refs if r["image_status"] == "decoded_pending_visual_review"})
        groups.append({**group, "references": refs, "candidate_icon_ids": candidates,
                       "status": "candidate" if candidates else "unavailable", "visual_review": "pending"})
    report = {
        "schema_version": 1, "build_id": references_doc["build_id"],
        "target_entities": len(groups), "referenced_entities": sum(any(r["status"] == "referenced" for r in g["references"]) for g in groups),
        "unique_referenced_icons": len({r["icon_id"] for g in groups for r in g["references"] if r["status"] == "referenced"}),
        "extracted_icons_including_placeholder_probe": len(images), "image_status_counts": dict(Counter(r["status"] for r in images.values())),
        "candidate_entities": sum(g["status"] == "candidate" for g in groups),
        "unavailable_entities": sum(g["status"] == "unavailable" for g in groups),
        "multiple_icon_entities": sum(len(g["candidate_icon_ids"]) > 1 for g in groups),
        "types": dict(Counter(g["type"] for g in groups)),
        "source_sizes": dict(Counter(str(r.get("source_size")) for r in images.values())),
        "static_bytes": sum(v["bytes"] for r in images.values() for v in r.get("variants", {}).values()),
        "note": "Parameter-bound offline candidates; semantic visual review pending. Not activated, not a runtime manifest.",
    }
    save(args.output / "images.json", list(images.values()))
    save(args.output / "bindings.candidate.json", {"schema_version": 1, "build_id": references_doc["build_id"], "groups": groups})
    save(args.output / "coverage.json", report)
    print(json.dumps(report))


def release(args: argparse.Namespace) -> None:
    """Prepare a new local release from explicitly reviewed icons, never activate it."""
    bindings = json.loads((args.rendered / "bindings.candidate.json").read_text(encoding="utf-8"))
    images = {r["icon_id"]: r for r in json.loads((args.rendered / "images.json").read_text(encoding="utf-8"))}
    review = json.loads(args.review.read_text(encoding="utf-8"))
    if review.get("schema_version") != 1 or review.get("build_id") != bindings["build_id"]:
        raise ValueError("review must name this exact reference build")
    approved = set(review["approved_icon_ids"])
    excluded_entities = set(review.get("excluded_entity_ids", {}))
    if 0 in approved or not approved:
        raise ValueError("review must approve real, nonzero icons")
    for icon in approved:
        if images.get(icon, {}).get("status") != "decoded_pending_visual_review":
            raise ValueError(f"review approves an unavailable image: {icon}")
        if review.get("approved_pixel_digests", {}).get(str(icon)) != images[icon]["pixel_digest"]:
            raise ValueError(f"review is stale for icon: {icon}")
    detail_ids = []
    for path in args.detail_manifest:
        manifest = json.loads(path.read_text(encoding="utf-8"))
        if manifest.get("rag_baseline", {}).get("build_id") != bindings["build_id"]:
            raise ValueError("detail build is not paired with the selected retrieval build")
        database = path.parent.parent / manifest["database_path"]
        with DetailReadOnlyRepository(database, manifest_path=path) as repository:
            detail_ids.append(repository.build_id)
    selected = {}
    for group in bindings["groups"]:
        for entity_id in group["member_ids"]:
            if entity_id in excluded_entities:
                continue
            seen = set()
            variants = []
            for ref in group["references"]:
                icon = ref.get("icon_id")
                if ref["entity_id"] != entity_id or icon not in approved or icon in seen:
                    continue
                seen.add(icon)
                variants.append({"icon_id": icon, "label": {"iconIdM": "男式外观", "iconIdF": "女式外观"}.get(ref["field"], "游戏图标")})
            if variants:
                selected[entity_id] = variants
    resources = {}
    for icon in sorted({v["icon_id"] for values in selected.values() for v in values}):
        for kind, variant in images[icon]["variants"].items():
            data = (args.rendered / variant["path"]).read_bytes()
            resources[variant["path"]] = {"sha256": hashlib.sha256(data).hexdigest(), "bytes": len(data), "size": variant["size"]}
    identity = {"entries": selected, "resources": resources, "rag_build_id": bindings["build_id"], "detail_build_ids": sorted(detail_ids)}
    version = "ei-" + hashlib.sha256(json.dumps(identity, sort_keys=True).encode()).hexdigest()[:16]
    args.output.mkdir(parents=True, exist_ok=False)
    entries = {}
    def variant_image(variant: dict) -> dict:
        record = images[variant["icon_id"]]
        def resource(kind: str) -> dict:
            r = record["variants"][kind]
            return {"url": f"/media/entry-images/{version}/{r['path']}", "width": r["size"][0], "height": r["size"][1]}
        return {"thumbnail": resource("thumb"), "detail": resource("detail")}
    for entity_id, variants in selected.items():
        entries[entity_id] = variant_image(variants[0])
        if len(variants) > 1:
            entries[entity_id]["alternatives"] = [{"label": v["label"], **variant_image(v)} for v in variants]
    for relative in resources:
        destination = args.output / version / relative
        destination.parent.mkdir(parents=True, exist_ok=True)
        shutil.copyfile(args.rendered / relative, destination)
    manifest = {"schema_version": 1, "asset_version": version, "rag_build_id": bindings["build_id"], "detail_build_ids": sorted(detail_ids), "entries": entries}
    save(args.output / "manifest.json", manifest)
    save(args.output / "release-report.json", {
        "asset_version": version, "catalog_entities_with_images": sum(g["entity_id"] in entries for g in bindings["groups"]),
        "member_entities_with_images": len(entries), "distinct_icons": len(resources) // 2,
        "static_bytes": sum(r["bytes"] for r in resources.values()), "review": str(args.review.resolve()),
        "source_identity": identity, "activated": False,
    })
    print(json.dumps({"asset_version": version, "member_entities": len(entries), "distinct_icons": len(resources) // 2, "activated": False}))


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__)
    sub = parser.add_subparsers(dest="command", required=True)
    refs = sub.add_parser("references")
    for name in ("database", "manifest", "params", "game", "output"):
        refs.add_argument("--" + name, type=Path, required=True)
    refs.set_defaults(run=references)
    refs.add_argument("--convergence-manifest", type=Path)
    refs.add_argument("--regulation-source", type=Path)
    images = sub.add_parser("render")
    for name in ("references", "native", "output"):
        images.add_argument("--" + name, type=Path, required=True)
    images.add_argument("--workers", type=int, choices=range(1, 9), default=4)
    images.set_defaults(run=render)
    bundle = sub.add_parser("release")
    for name in ("rendered", "review", "output"):
        bundle.add_argument("--" + name, type=Path, required=True)
    bundle.add_argument("--detail-manifest", type=Path, action="append", default=[])
    bundle.set_defaults(run=release)
    args = parser.parse_args()
    args.run(args)


if __name__ == "__main__":
    main()
