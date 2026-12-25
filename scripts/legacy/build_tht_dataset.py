"""End-to-end builder for a self-contained local release of The Hollow Throne (重回巅峰) standard mode.

Produces under an ignored output directory:
- standard.sqlite3 (fully bound via Writer.bind with exact rag_sha256 & detail_sha256 + 14 native icon_links)
- review-manifest.json
- rag/<build_id>/knowledge.sqlite3 + serving projections + fuzzy index + hybrid vectors
- detail/<build_id>/knowledge.sqlite3 + precomputed catalog
- images/ (14 mod-native DDS -> WebP thumb/detail, bound to exact rag_build_id, zero vanilla atlas borrowing)
- publication.json (exact Publication contract with scope='overlay' and baseline=eldenring/1.17.1)
"""
from __future__ import annotations

import argparse
from contextlib import closing
import json
from pathlib import Path
import sqlite3
import subprocess
import sys
from time import perf_counter

from elden_rag.domain.dataset import Publication, Release, ReleaseSpec
from elden_rag.evaluation.baseline.inputs import current, digest, root
from elden_rag.evaluation.player_coverage import require_ignored
from elden_rag.ingest.knowledge import Writer, create_store, release_id
from elden_rag.ingest.tht_adapter import THT_RELEASE_VERSION, import_tht_standard
from elden_rag.ingest.tht_audit import DATASET_ID, file_sha256
from elden_rag.ingest.tht_diff import compare_tht_against_vanilla
from elden_rag.ingest.tht_icons import audit_tht_icons, bind_tht_icons
from elden_rag.evaluation.build.tht_projection import project_tht_from_standard

PROJECT_ROOT = Path(__file__).resolve().parents[1]


def build_release(
    *,
    audit_dir: Path,
    output_dir: Path,
    release_version: str = THT_RELEASE_VERSION,
    build_vectors: bool = True,
    build_images: bool = True,
    extra_build_salt: str = "",
    mechanics_declarations_path: Path | None = None,
) -> dict:
    require_ignored(output_dir / "publication.json", PROJECT_ROOT)
    if output_dir.exists():
        raise FileExistsError(f"output directory already exists: {output_dir}")

    audit_manifest = json.loads((audit_dir / "audit-manifest.json").read_text(encoding="utf-8"))
    if audit_manifest.get("status") != "passed":
        raise ValueError("stage-1 audit must pass before building release")

    expected_reg_sha = str(audit_manifest["standard_mode"]["active_regulation_sha256"])
    decoded_std = audit_dir / "decoded/standard"
    actual_reg_sha = file_sha256(decoded_std / "regulation.bin")
    if actual_reg_sha != expected_reg_sha:
        raise ValueError("decoded standard regulation.bin SHA-256 mismatch (possible randomizer contamination)")

    # Guard against accidental randomizer hash
    rand_sha = (audit_manifest.get("standard_mode") or {}).get("backup_randomizer_regulation_sha256")
    if rand_sha and actual_reg_sha == rand_sha:
        raise ValueError("randomizer regulation.bin detected; standard mode builder refuses randomizer input")

    vanilla_param_dir = audit_dir / "decoded/vanilla-baseline/regulation-bin"
    vanilla_zh_dir = PROJECT_ROOT / "data/sources/eldenring-local-game/zhocn"
    vanilla_en_dir = PROJECT_ROOT / "data/sources/eldenring-local-game-en/engus"
    solo_dds_dir = audit_dir / "decoded/icons/solo"

    van_detail = current("eldenring", "detail")
    van_detail_db = root("eldenring", "detail") / van_detail["database_path"]
    van_rag = current("eldenring", "rag")

    output_dir.mkdir(parents=True, exist_ok=False)
    standard_path = output_dir / "standard.sqlite3"
    review_path = output_dir / "review-manifest.json"

    base_rel = Release(game="eldenring", dataset="eldenring", release=van_detail["options"]["detail_game_version"])
    mod_rel = Release(game="eldenring", dataset=DATASET_ID, release=release_version)

    t0 = perf_counter()
    # Step 1: Build draft standard store (uncommitted until rag/detail hashes are bound)
    # Because projection reads the standard store from another connection, build standard store
    # into a verified staging draft first or commit with two-phase verified publication.
    # To satisfy create_store's unpublished-draft guard strictly without placeholder hashes in
    # the final standard.sqlite3, we build an isolated staging store, project rag+detail, then
    # write the final standard.sqlite3 bound directly to the real rag_sha256 & detail_sha256.
    with (
        closing(sqlite3.connect(van_detail_db.resolve().as_uri() + "?mode=ro", uri=True)) as van_src,
        create_store(standard_path) as db,
    ):
        db.execute("PRAGMA cache_size=-65536")
        db.execute("PRAGMA temp_store=MEMORY")
        van_src.row_factory = sqlite3.Row

        base_writer = Writer(
            db,
            Publication(
                identity=base_rel,
                scope="excerpt",
                languages=("zh-CN", "en"),
                label_en="Base Game",
                rag_sha256=van_rag["database_sha256"],
                detail_sha256=digest(van_detail_db),
            ),
        )
        base_writer.import_entities(van_src)

        mod_writer = Writer(
            db,
            ReleaseSpec(
                identity=mod_rel,
                baseline=base_rel,
                scope="overlay",
                languages=("zh-CN", "zh-Hant"),
                label_en="The Hollow Throne Mod",
            ),
        )
        import_report = import_tht_standard(
            mod_writer,
            decoded_std,
            expected_regulation_sha256=expected_reg_sha,
        )
        print(f"[build] standard store populated in {perf_counter()-t0:.1f}s", flush=True)

        review = compare_tht_against_vanilla(
            base_writer=base_writer,
            mod_writer=mod_writer,
            vanilla_param_dir=vanilla_param_dir,
            vanilla_zh_dir=vanilla_zh_dir,
            vanilla_en_dir=vanilla_en_dir,
            mod_decoded_root=decoded_std,
        )
        print(f"[build] diff & inheritance completed in {perf_counter()-t0:.1f}s", flush=True)

        icon_audit = audit_tht_icons(
            db,
            mod_writer.key,
            decoded_std / "regulation-bin",
            solo_dds_dir,
            vanilla_param_dir=vanilla_param_dir,
        )
        icon_bind = bind_tht_icons(
            mod_writer,
            icon_audit,
            solo_dds_dir,
            allow_local_display=True,
            revision=release_version,
        )
        print(
            f"[build] bound {icon_bind['assets_bound']} native icons / {icon_bind['links_bound']} links in {perf_counter()-t0:.1f}s",
            flush=True,
        )

        review["stage2_totals"] = import_report["totals"]
        review["icon_audit_summary"] = icon_audit["summary"]
        review_path.write_text(json.dumps(review, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")

        default_mech_path = PROJECT_ROOT / "data/sources/tht-manual/declarations.jsonl"
        mech_path = mechanics_declarations_path if mechanics_declarations_path is not None else (
            default_mech_path if default_mech_path.is_file() else None
        )
        # Project directly from the open canonical transaction so rag & detail SHA-256 can be bound atomically.
        proj = project_tht_from_standard(
            standard_db=db,
            review_manifest_path=review_path,
            output_dir=output_dir,
            release_version=release_version,
            prepare_serving=True,
            build_vectors=build_vectors,
            extra_build_salt=extra_build_salt,
            mechanics_declarations_path=mech_path,
        )

        pub = mod_writer.bind(proj["rag"]["database_sha256"], proj["detail"]["database_sha256"])
        print(f"[build] standard store bound & verified in {perf_counter()-t0:.1f}s", flush=True)

    (output_dir / "publication.json").write_text(
        json.dumps(pub.model_dump(), ensure_ascii=False, indent=2) + "\n",
        encoding="utf-8",
    )

    image_report = None
    if build_images:
        img_cmd = [
            "uv",
            "run",
            "--with",
            "pillow",
            "python",
            str(PROJECT_ROOT / "scripts/prepare_tht_images.py"),
            "--standard-store",
            str(standard_path),
            "--rag-manifest",
            str(output_dir / "rag/current-manifest.json"),
            "--detail-manifest",
            str(output_dir / "detail/current-manifest.json"),
            "--standard-params",
            str(decoded_std / "regulation-bin"),
            "--vanilla-params",
            str(vanilla_param_dir),
            "--solo-dds",
            str(solo_dds_dir),
            "--output",
            str(output_dir / "images"),
            "--release-version",
            release_version,
        ]
        proc = subprocess.run(img_cmd, check=True, capture_output=True, text=True)
        image_report = json.loads(proc.stdout.strip().splitlines()[-1])
        print(f"[build] image pack generated in {perf_counter()-t0:.1f}s: {image_report}", flush=True)

    summary = {
        "status": "ok",
        "dataset_id": DATASET_ID,
        "release_version": release_version,
        "output_dir": output_dir.as_posix(),
        "publication": pub.model_dump(),
        "projection": proj,
        "images": image_report,
        "elapsed_seconds": round(perf_counter() - t0, 2),
    }
    (output_dir / "build-summary.json").write_text(
        json.dumps(summary, ensure_ascii=False, indent=2) + "\n",
        encoding="utf-8",
    )
    return summary


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--audit-dir", type=Path, default=Path("artifacts/rag/v031-tht/audit"))
    parser.add_argument("--output", type=Path, required=True)
    parser.add_argument("--release-version", type=str, default=THT_RELEASE_VERSION)
    parser.add_argument("--no-vectors", action="store_true")
    parser.add_argument("--no-images", action="store_true")
    parser.add_argument("--salt", type=str, default="")
    parser.add_argument(
        "--mechanics-declarations",
        type=Path,
        default=None,
        help="Optional JSONL path of reviewed mechanic declarations (defaults to data/sources/tht-manual/declarations.jsonl if present)",
    )
    args = parser.parse_args()

    summary = build_release(
        audit_dir=args.audit_dir,
        output_dir=args.output,
        release_version=args.release_version,
        build_vectors=not args.no_vectors,
        build_images=not args.no_images,
        extra_build_salt=args.salt,
        mechanics_declarations_path=args.mechanics_declarations,
    )
    print(json.dumps({
        "status": summary["status"],
        "release_version": summary["release_version"],
        "rag_build_id": summary["projection"]["rag"]["active_build_id"],
        "detail_build_id": summary["projection"]["detail"]["active_build_id"],
        "counts": summary["projection"]["counts"],
        "vectors": summary["projection"]["vectors"],
        "images": summary["images"],
        "elapsed_seconds": summary["elapsed_seconds"],
    }, ensure_ascii=False, indent=2))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
