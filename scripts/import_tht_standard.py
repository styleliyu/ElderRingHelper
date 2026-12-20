"""Stage-2 CLI: import The Hollow Throne standard-mode extraction into an isolated standard store."""
from __future__ import annotations

import argparse
from contextlib import closing
import json
from pathlib import Path
import sqlite3

from elden_rag.domain.dataset import Release, ReleaseSpec
from elden_rag.evaluation.player_coverage import require_ignored
from elden_rag.ingest.knowledge import Writer, create_store
from elden_rag.ingest.tht_adapter import THT_RELEASE_VERSION, import_tht_standard


def run_stage2(audit_dir: Path, output_dir: Path) -> dict:
    project_root = Path(__file__).resolve().parents[1]
    require_ignored(output_dir / "import-report.json", project_root)
    if output_dir.exists():
        raise FileExistsError(f"output directory already exists: {output_dir}")

    audit_manifest = json.loads((audit_dir / "audit-manifest.json").read_text(encoding="utf-8"))
    if audit_manifest.get("status") != "passed":
        raise ValueError(f"stage-1 audit did not pass: {audit_manifest.get('status')}")
    expected_reg_sha = audit_manifest["standard_mode"]["active_regulation_sha256"]
    decoded_std = audit_dir / "decoded/standard"

    output_dir.mkdir(parents=True, exist_ok=False)
    store_path = output_dir / "stage2-preview.sqlite3"
    owner = Release(game="eldenring", dataset="the-hollow-throne", release=THT_RELEASE_VERSION)
    baseline = Release(game="eldenring", dataset="eldenring", release="1.17.1")

    # Preview store uses placeholder 64-hex hashes solely for stage-2 offline inspection;
    # real rag_sha256/detail_sha256 are bound only in stage 5 after projecting serving DBs.
    with create_store(store_path) as db:
        Writer(
            db,
            ReleaseSpec(identity=baseline, scope="excerpt", languages=("zh-CN", "en"), label_en="Base Game"),
        ).bind("0" * 64, "0" * 64)
        writer = Writer(
            db,
            ReleaseSpec(
                identity=owner,
                baseline=baseline,
                scope="overlay",
                languages=("zh-CN", "zh-Hant"),
                label_en="The Hollow Throne Mod",
            ),
        )
        report = import_tht_standard(writer, decoded_std, expected_regulation_sha256=expected_reg_sha)
        writer.bind("1" * 64, "1" * 64)

        table_counts = {}
        for row in db.execute("SELECT name FROM sqlite_master WHERE type IN ('table','view') ORDER BY name"):
            name = row[0]
            table_counts[name] = db.execute(f'SELECT count(*) FROM "{name}"').fetchone()[0]
        report["preview_store_table_counts"] = table_counts

    (output_dir / "import-report.json").write_text(
        json.dumps(report, ensure_ascii=False, indent=2) + "\n",
        encoding="utf-8",
    )
    return report


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--audit-dir", type=Path, required=True)
    parser.add_argument("--output", type=Path, required=True)
    args = parser.parse_args()
    report = run_stage2(args.audit_dir, args.output)
    print(json.dumps({
        "release": report["release"],
        "totals": report["totals"],
        "sources": {k: {fk: fv for fk, fv in v.items() if fk != "rejection_reasons"} for k, v in report["sources"].items()},
    }, ensure_ascii=False, indent=2))


if __name__ == "__main__":
    main()
