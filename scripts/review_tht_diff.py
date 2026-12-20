"""Stage-3 CLI: build release-scoped Vanilla <-> THT mappings, diffs, inheritance & review manifest."""
from __future__ import annotations

import argparse
from contextlib import closing
import json
from pathlib import Path
import sqlite3
from time import perf_counter

from elden_rag.domain.dataset import Publication, Release, ReleaseSpec
from elden_rag.evaluation.baseline.inputs import current, digest, root
from elden_rag.evaluation.player_coverage import require_ignored
from elden_rag.ingest.knowledge import Writer, create_store
from elden_rag.ingest.tht_adapter import THT_RELEASE_VERSION, import_tht_standard
from elden_rag.ingest.tht_diff import compare_tht_against_vanilla


def run_stage3(audit_dir: Path, output_dir: Path) -> dict:
    project_root = Path(__file__).resolve().parents[1]
    require_ignored(output_dir / "review-manifest.json", project_root)
    if output_dir.exists():
        raise FileExistsError(f"output directory already exists: {output_dir}")

    audit_manifest = json.loads((audit_dir / "audit-manifest.json").read_text(encoding="utf-8"))
    if audit_manifest.get("status") != "passed":
        raise ValueError("stage-1 audit must pass before stage-3 diff")

    expected_reg_sha = audit_manifest["standard_mode"]["active_regulation_sha256"]
    decoded_std = audit_dir / "decoded/standard"
    vanilla_param_dir = audit_dir / "decoded/vanilla-baseline/regulation-bin"
    vanilla_zh_dir = project_root / "data/sources/eldenring-local-game/zhocn"
    vanilla_en_dir = project_root / "data/sources/eldenring-local-game-en/engus"

    van_detail = current("eldenring", "detail")
    van_detail_db = root("eldenring", "detail") / van_detail["database_path"]
    van_rag = current("eldenring", "rag")

    output_dir.mkdir(parents=True, exist_ok=False)
    store_path = output_dir / "stage3-diff-store.sqlite3"
    base_rel = Release(game="eldenring", dataset="eldenring", release=van_detail["options"]["detail_game_version"])
    mod_rel = Release(game="eldenring", dataset="the-hollow-throne", release=THT_RELEASE_VERSION)

    t0 = perf_counter()
    with (
        closing(sqlite3.connect(van_detail_db.resolve().as_uri() + "?mode=ro", uri=True)) as van_src,
        create_store(store_path) as db,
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
        print(f"[stage3] base entities imported in {perf_counter()-t0:.1f}s", flush=True)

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
        print(f"[stage3] mod standard imported in {perf_counter()-t0:.1f}s", flush=True)
        review = compare_tht_against_vanilla(
            base_writer=base_writer,
            mod_writer=mod_writer,
            vanilla_param_dir=vanilla_param_dir,
            vanilla_zh_dir=vanilla_zh_dir,
            vanilla_en_dir=vanilla_en_dir,
            mod_decoded_root=decoded_std,
        )
        print(f"[stage3] diff completed in {perf_counter()-t0:.1f}s", flush=True)
        # Stage-3 offline review store placeholder binding (real projection digests bound in stage 5)
        mod_writer.bind("3" * 64, "3" * 64)
    print(f"[stage3] store committed & verified in {perf_counter()-t0:.1f}s", flush=True)

    review["stage2_totals"] = import_report["totals"]
    (output_dir / "review-manifest.json").write_text(
        json.dumps(review, ensure_ascii=False, indent=2) + "\n",
        encoding="utf-8",
    )
    return review


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--audit-dir", type=Path, required=True)
    parser.add_argument("--output", type=Path, required=True)
    args = parser.parse_args()
    review = run_stage3(args.audit_dir, args.output)
    print(json.dumps({
        "summary": review["summary"],
        "splits": review["splits"],
        "removed_sample": review["removed_tombstones"][:8],
        "homonym_sample": review["homonyms"][:8],
    }, ensure_ascii=False, indent=2))


if __name__ == "__main__":
    main()
