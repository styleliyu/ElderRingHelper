"""Build the local-only WebP entry image package for The Hollow Throne's 14 mod-native DDS icons.

Run offline with Pillow (without adding runtime dependencies to pyproject.toml):
    uv run --with pillow python scripts/prepare_tht_images.py --release-dir <dir> ...
"""
from __future__ import annotations

import argparse
from contextlib import closing
from hashlib import sha256
import json
from pathlib import Path
import sqlite3
from typing import Any

from PIL import Image

from elden_rag.domain.dataset import Release
from elden_rag.ingest.image_mapping import build_cross_dataset_image_mapping
from elden_rag.ingest.knowledge import release_id
from elden_rag.ingest.tht_adapter import THT_RELEASE_VERSION
from elden_rag.ingest.tht_audit import DATASET_ID
from elden_rag.ingest.tht_icons import audit_tht_icons, extract_entity_icon_ids


def build_tht_image_pack(
    *,
    standard_store: Path,
    rag_manifest: Path,
    detail_manifest: Path | None = None,
    standard_params: Path,
    vanilla_params: Path,
    solo_dds_dir: Path,
    output_dir: Path,
    release_version: str = THT_RELEASE_VERSION,
    vanilla_image_manifest: Path | None = None,
    identity_audit_jsonl: Path | None = None,
) -> dict[str, Any]:
    rag_meta = json.loads(rag_manifest.read_text(encoding="utf-8"))
    rag_build_id = str(rag_meta["active_build_id"])
    detail_build_ids: list[str] = []
    if detail_manifest is not None:
        detail_meta = json.loads(detail_manifest.read_text(encoding="utf-8"))
        if (detail_meta.get("rag_baseline") or {}).get("build_id") != rag_build_id:
            raise ValueError("detail manifest is not paired with rag manifest")
        detail_build_ids.append(str(detail_meta["active_build_id"]))

    owner = Release(game="eldenring", dataset=DATASET_ID, release=release_version)
    rel_key = release_id(owner)

    from elden_rag.storage.overlay import open_standard_store_ro

    with closing(open_standard_store_ro(standard_store)) as db:
        db.row_factory = sqlite3.Row
        row = db.execute("SELECT id FROM releases WHERE id=?", (rel_key,)).fetchone()
        if row is None:
            row = db.execute(
                "SELECT id FROM releases WHERE dataset=? ORDER BY version DESC LIMIT 1",
                (DATASET_ID,),
            ).fetchone()
            if row is None:
                raise ValueError(f"dataset {DATASET_ID} not found in {standard_store}")
            rel_key = str(row["id"])
        audit = audit_tht_icons(
            db,
            rel_key,
            standard_params,
            solo_dds_dir,
            vanilla_param_dir=vanilla_params,
        )

    native_assets = [a for a in audit["native_assets"] if a["linked_count"] > 0]
    if not native_assets:
        raise ValueError("no referenced mod-native DDS icons found")

    # Decode all 14 DDS icons and encode into memory first so asset_version hashes exact WebP outputs
    encoded: list[dict[str, Any]] = []
    digest_acc = sha256()
    digest_acc.update(rag_build_id.encode("utf-8"))

    output_dir.mkdir(parents=True, exist_ok=True)
    staging = output_dir / "_staging"
    if staging.exists():
        raise FileExistsError(f"staging directory already exists: {staging}")
    (staging / "thumb").mkdir(parents=True)
    (staging / "detail").mkdir(parents=True)

    try:
        for asset in sorted(native_assets, key=lambda x: int(x["icon_id"])):
            icon_id = int(asset["icon_id"])
            dds_path = solo_dds_dir / Path(asset["relative_path"])
            with Image.open(dds_path) as raw_img:
                raw_img.load()
                rgba = raw_img.convert("RGBA")

            variants: dict[str, dict[str, Any]] = {}
            for kind, limit in (("thumb", 160), ("detail", 1024)):
                variant = rgba.copy()
                variant.thumbnail((limit, limit), Image.Resampling.LANCZOS)
                filename = f"{icon_id:05d}.webp"
                out_file = staging / kind / filename
                variant.save(out_file, format="WEBP", quality=88, method=4)
                with Image.open(out_file) as verify_img:
                    verify_img.load()
                    if verify_img.format != "WEBP" or verify_img.size != variant.size:
                        raise ValueError(f"invalid WebP roundtrip for icon {icon_id} ({kind})")
                    if verify_img.convert("RGBA").getchannel("A").tobytes() != variant.getchannel("A").tobytes():
                        raise ValueError(f"alpha channel drifted for icon {icon_id} ({kind})")
                file_bytes = out_file.read_bytes()
                file_sha = sha256(file_bytes).hexdigest()
                digest_acc.update(f"{icon_id}:{kind}:{file_sha}".encode("utf-8"))
                variants[kind] = {
                    "filename": filename,
                    "width": variant.size[0],
                    "height": variant.size[1],
                    "bytes": len(file_bytes),
                    "sha256": file_sha,
                }

            encoded.append(
                {
                    "icon_id": icon_id,
                    "asset": asset["asset"],
                    "source_dds_sha256": asset["sha256"],
                    "linked_entities": list(asset["linked_entities"]),
                    "variants": variants,
                }
            )

        asset_version = "ei-" + digest_acc.hexdigest()[:16]
        version_dir = output_dir / asset_version
        if version_dir.exists():
            raise FileExistsError(f"asset version directory already exists: {version_dir}")
        staging.rename(version_dir)
    except Exception:
        if staging.exists():
            import shutil

            shutil.rmtree(staging, ignore_errors=True)
        raise

    entries: dict[str, dict[str, Any]] = {}
    for item in encoded:
        thumb_v = item["variants"]["thumb"]
        detail_v = item["variants"]["detail"]
        binding = {
            "thumbnail": {
                "url": f"/media/entry-images/{asset_version}/thumb/{thumb_v['filename']}",
                "width": thumb_v["width"],
                "height": thumb_v["height"],
            },
            "detail": {
                "url": f"/media/entry-images/{asset_version}/detail/{detail_v['filename']}",
                "width": detail_v["width"],
                "height": detail_v["height"],
            },
        }
        for eid in item["linked_entities"]:
            entries[eid] = binding

    manifest = {
        "schema_version": 1,
        "asset_version": asset_version,
        "rag_build_id": rag_build_id,
        "detail_build_ids": detail_build_ids,
        "entries": dict(sorted(entries.items())),
    }
    (output_dir / "manifest.json").write_text(
        json.dumps(manifest, ensure_ascii=False, indent=2) + "\n",
        encoding="utf-8",
    )

    mapping_report: dict[str, Any] | None = None
    if vanilla_image_manifest is not None and vanilla_image_manifest.is_file():
        identity_relations: dict[str, tuple[str, str | None]] | None = None
        if identity_audit_jsonl is not None and identity_audit_jsonl.is_file():
            identity_relations = {}
            for line in identity_audit_jsonl.read_text(encoding="utf-8").splitlines():
                if not line.strip():
                    continue
                rec = json.loads(line)
                if (rec.get("dataset"), rec.get("release"), rec.get("mode")) != (DATASET_ID, release_version, "standard"):
                    raise ValueError("identity audit belongs to a different dataset, version or mode")
                if rec.get("variant_key") == "primary" and rec.get("review_status") == "approved":
                    identity_relations[str(rec["entity_id"])] = (str(rec["relation"]), rec.get("base_id"))
        with closing(open_standard_store_ro(standard_store)) as db:
            db.row_factory = sqlite3.Row
            ent_rows = [
                {"entity_id": str(r["id"]), "game_id": str(r["game_id"] or "")}
                for r in db.execute("SELECT id, game_id FROM entities WHERE release=? ORDER BY id", (rel_key,))
            ]
        ent_pairs = [(e["entity_id"], e["game_id"]) for e in ent_rows]
        t_icons = extract_entity_icon_ids(ent_pairs, standard_params)
        s_icons = extract_entity_icon_ids(ent_pairs, vanilla_params)
        mapping_manifest, mapping_report = build_cross_dataset_image_mapping(
            target_dataset=DATASET_ID,
            target_release=release_version,
            target_rag_build_id=rag_build_id,
            target_detail_build_ids=detail_build_ids,
            source_manifest_path=vanilla_image_manifest,
            target_entities=ent_rows,
            identity_relations=identity_relations,
            target_icon_ids=t_icons,
            source_icon_ids=s_icons,
            native_entity_ids=entries.keys(),
        )
        (output_dir / "image-mapping.json").write_text(
            json.dumps(mapping_manifest, ensure_ascii=False, indent=2) + "\n",
            encoding="utf-8",
        )

    report = {
        "schema_version": 1,
        "dataset_id": DATASET_ID,
        "rag_build_id": rag_build_id,
        "asset_version": asset_version,
        "mod_native_icons_rendered": len(encoded),
        "bound_entities": len(entries),
        "vanilla_atlas_borrowed": False,
        "controlled_mapping": mapping_report,
        "total_webp_bytes": sum(
            v["bytes"] for item in encoded for v in item["variants"].values()
        ),
        "icons": encoded,
    }
    (output_dir / "image-pack-report.json").write_text(
        json.dumps(report, ensure_ascii=False, indent=2) + "\n",
        encoding="utf-8",
    )
    return report


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--standard-store", type=Path, required=True)
    parser.add_argument("--rag-manifest", type=Path, required=True)
    parser.add_argument("--detail-manifest", type=Path)
    parser.add_argument(
        "--standard-params",
        type=Path,
        default=Path("artifacts/rag/v031-tht/audit/decoded/standard/regulation-bin"),
    )
    parser.add_argument(
        "--vanilla-params",
        type=Path,
        default=Path("artifacts/rag/v031-tht/audit/decoded/vanilla-baseline/regulation-bin"),
    )
    parser.add_argument(
        "--solo-dds",
        type=Path,
        default=Path("artifacts/rag/v031-tht/audit/decoded/icons/solo"),
    )
    parser.add_argument("--output", type=Path, required=True)
    parser.add_argument("--release-version", type=str, default=THT_RELEASE_VERSION)
    parser.add_argument("--vanilla-image-manifest", type=Path)
    parser.add_argument("--identity-audit", type=Path)
    args = parser.parse_args()

    report = build_tht_image_pack(
        standard_store=args.standard_store,
        rag_manifest=args.rag_manifest,
        detail_manifest=args.detail_manifest,
        standard_params=args.standard_params,
        vanilla_params=args.vanilla_params,
        solo_dds_dir=args.solo_dds,
        output_dir=args.output,
        release_version=args.release_version,
        vanilla_image_manifest=args.vanilla_image_manifest,
        identity_audit_jsonl=args.identity_audit,
    )
    print(
        json.dumps(
            {
                "status": "ok",
                "asset_version": report["asset_version"],
                "mod_native_icons_rendered": report["mod_native_icons_rendered"],
                "bound_entities": report["bound_entities"],
                "total_webp_bytes": report["total_webp_bytes"],
                "vanilla_atlas_borrowed": report["vanilla_atlas_borrowed"],
            },
            ensure_ascii=False,
        )
    )
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
