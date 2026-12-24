"""Build or verify an isolated serving tree. Never write into the source tree."""

from __future__ import annotations

import argparse
import json
from pathlib import Path
import shutil
import tempfile

from elden_rag.evaluation.catalog_release import (
    available_versions,
    expectations,
    inspect_serving_tree_subprocess,
)
from elden_rag.storage import DetailReadOnlyRepository, ReadOnlyRepository
from elden_rag.storage.overlay import sha256_file
from elden_rag.storage.serving_reads import prepare, prepare_overlay


def build_serving_reads(root: Path, *, catalog_version: str = "player-v3") -> None:
    """Rebuild all 8 serving-reads.sqlite3 files in-place inside an isolated tree."""
    spec = expectations(catalog_version)
    for layer, cls in (
        ("rag", ReadOnlyRepository),
        ("detail", DetailReadOnlyRepository),
    ):
        base_target: Path | None = None
        for name in ("baseline", "eldenring", "convergence", "the-hollow-throne"):
            directory = root / name / layer
            expected_id, expected_sha = spec[name][layer]
            overlay = name == "the-hollow-throne"
            detail = layer == "detail"
            with cls.open_current(directory) as repo:
                if (
                    repo.build_id != expected_id
                    or sha256_file(repo.database_path) != expected_sha
                ):
                    raise ValueError(f"{name}/{layer}: source mismatch")
                target = repo.database_path.with_name("serving-reads.sqlite3")
                if target.exists():
                    raise FileExistsError(target)
                if overlay:
                    if base_target is None:
                        raise RuntimeError(f"{layer}: baseline serving-reads missing")
                    prepare_overlay(repo, base_serving_path=base_target, detail=detail)
                else:
                    out = prepare(repo, detail=detail)
                    if name == "baseline":
                        base_target = out


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("root", type=Path)
    parser.add_argument("--build-to", type=Path)
    parser.add_argument("--registry", type=Path)
    parser.add_argument("--runtime-manifest", type=Path)
    parser.add_argument(
        "--catalog-version", choices=available_versions(), default="player-v3"
    )
    parser.add_argument("--verify-relocation", action="store_true")
    parser.add_argument("--report", type=Path, required=True)
    args = parser.parse_args()
    root = args.root.resolve()
    if args.build_to:
        dest = args.build_to.resolve()
        if dest.is_relative_to(root):
            parser.error("choose a new sibling tree")
        dest.mkdir(parents=True, exist_ok=False)
        for name in expectations(args.catalog_version):
            for layer in ("rag", "detail"):
                shutil.copytree(
                    root / name / layer,
                    dest / name / layer,
                    ignore=shutil.ignore_patterns("serving-reads.sqlite3", "reports"),
                )
        build_serving_reads(dest, catalog_version=args.catalog_version)
        root = dest

    report = inspect_serving_tree_subprocess(
        root,
        registry_path=args.registry,
        runtime_manifest_path=args.runtime_manifest,
        catalog_version=args.catalog_version,
        execute_probes=True,
    )

    if args.verify_relocation and report["ok"]:
        with tempfile.TemporaryDirectory(
            prefix=".reloc-check-", dir=root.parent
        ) as reloc_parent:
            moved = Path(reloc_parent) / "relocated-tree"
            shutil.move(str(root), str(moved))
            try:
                reloc_report = inspect_serving_tree_subprocess(
                    moved,
                    registry_path=None,
                    runtime_manifest_path=args.runtime_manifest,
                    catalog_version=args.catalog_version,
                    execute_probes=True,
                )
                report["relocation_verified"] = bool(reloc_report["ok"])
                if not reloc_report["ok"]:
                    report["ok"] = False
                    report["errors"].extend(
                        f"relocation/{e}" for e in reloc_report["errors"]
                    )
            finally:
                shutil.move(str(moved), str(root))

    args.report.parent.mkdir(parents=True, exist_ok=True)
    args.report.write_text(
        json.dumps(report, ensure_ascii=False, indent=2) + "\n", encoding="utf8"
    )
    for row in report["files"]:
        print(json.dumps(row, ensure_ascii=False), flush=True)
    if not report["ok"]:
        print(json.dumps({"errors": report["errors"]}, ensure_ascii=False), flush=True)
        return 1
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
