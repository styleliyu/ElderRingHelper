"""Build shared Vanilla 1.17.1 baseline (once) and sparse Overlay releases for The Hollow Throne."""
from __future__ import annotations

import argparse
import json
from pathlib import Path

from elden_rag.evaluation.build.overlay_builder import build_tht_overlay_release
from elden_rag.ingest.tht_adapter import THT_RELEASE_VERSION
from elden_rag.evaluation.build.vanilla_baseline import build_vanilla_shared_baseline

PROJECT_ROOT = Path(__file__).resolve().parents[1]


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    sub = parser.add_subparsers(dest="cmd", required=True)

    p_base = sub.add_parser("build-baseline", help="Build shared Vanilla 1.17.1 baseline extension once")
    p_base.add_argument("--audit-dir", type=Path, default=Path("artifacts/rag/v031-tht/audit"))
    p_base.add_argument("--output", type=Path, default=Path("artifacts/rag/v031-overlay/shared-baseline/eldenring-1.17.1"))
    p_base.add_argument("--no-vectors", action="store_true")

    p_ov = sub.add_parser("build-release", help="Build one sparse Overlay release bound to shared baseline")
    p_ov.add_argument("--audit-dir", type=Path, default=Path("artifacts/rag/v031-tht/audit"))
    p_ov.add_argument("--baseline-dir", type=Path, default=Path("artifacts/rag/v031-overlay/shared-baseline/eldenring-1.17.1"))
    p_ov.add_argument("--output", type=Path, required=True)
    p_ov.add_argument("--release-version", type=str, default=THT_RELEASE_VERSION)
    p_ov.add_argument("--salt", type=str, default="")
    p_ov.add_argument("--no-vectors", action="store_true")
    p_ov.add_argument("--no-images", action="store_true")

    args = parser.parse_args()
    if args.cmd == "build-baseline":
        manifest = build_vanilla_shared_baseline(
            output_dir=args.output,
            vanilla_decoded_dir=args.audit_dir / "decoded/vanilla-baseline",
            vanilla_zh_dir=PROJECT_ROOT / "data/sources/eldenring-local-game/zhocn",
            vanilla_en_dir=PROJECT_ROOT / "data/sources/eldenring-local-game-en/engus",
            build_vectors=not args.no_vectors,
        )
        print(json.dumps({
            "status": "ok",
            "baseline_dir": args.output.as_posix(),
            "counts": manifest["counts"],
            "elapsed_seconds": manifest["elapsed_seconds"],
        }, ensure_ascii=False, indent=2))
        return 0

    from build_p0_knowledge import CONFIG_PATH, OUTPUT, build_acquisitions, load_json

    entities = [json.loads(line) for line in (OUTPUT / "entities.jsonl").read_bytes().splitlines() if line]
    reviewed_routes, _ = build_acquisitions(entities, load_json(CONFIG_PATH))
    summary = build_tht_overlay_release(
        reviewed_routes=reviewed_routes,
        audit_dir=args.audit_dir,
        baseline_dir=args.baseline_dir,
        output_dir=args.output,
        release_version=args.release_version,
        build_vectors=not args.no_vectors,
        build_images=not args.no_images,
        extra_build_salt=args.salt,
    )
    print(json.dumps({
        "status": summary["status"],
        "release_version": summary["release_version"],
        "rag_build_id": summary["rag"]["active_build_id"],
        "detail_build_id": summary["detail"]["active_build_id"],
        "storage_mode_counts": summary["overlay_manifest"]["storage_mode_counts"],
        "chunk_reuse_stats": summary["overlay_manifest"]["chunk_reuse_stats"],
        "vectors": summary["vectors"],
        "images": summary["images"],
        "elapsed_seconds": summary["elapsed_seconds"],
    }, ensure_ascii=False, indent=2))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
