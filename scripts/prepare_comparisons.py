"""Discover local candidates or package an independently approved comparison review."""
from __future__ import annotations

import argparse
import json
from pathlib import Path
import sqlite3

from elden_rag.evaluation.baseline.inputs import write
from elden_rag.evaluation.build.comparisons import build_comparisons
from elden_rag.evaluation.comparison_audit import comparison_audit
from elden_rag.evaluation.comparison_inventory import inventory, snapshots
from elden_rag.evaluation.player_coverage import require_ignored
from elden_rag.ingest.comparison_review import ComparisonReview
from elden_rag.storage.repository import RepositoryVersionError


def run(args: argparse.Namespace) -> dict:
    if args.command == "schema":
        return ComparisonReview.model_json_schema()
    destination = args.output.resolve()
    project = next((p for p in destination.parents if (p / ".git").exists()), None)
    if project is None or not destination.is_relative_to(project / "artifacts" / "rag"):
        raise ValueError("use an ignored output under artifacts/rag")
    require_ignored(destination, project)
    if destination.exists():
        raise FileExistsError("choose a new output path")
    stores = snapshots(args.registry, args.base_detail)
    if args.command in ("discover", "audit"):
        report = (inventory(stores) if args.command == "discover"
                  else comparison_audit(stores, base_npc=args.base_npcs, mod_npc=args.mod_npcs))
        destination.parent.mkdir(exist_ok=True, parents=True)
        write(destination, report)
        return report["summary"]
    pin, pairs = build_comparisons(args.review, destination, approved_review=args.approval, stores=stores)
    return dict(manifest_sha256=pin, pairs=pairs, activated=False)


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__)
    commands = parser.add_subparsers(dest="command", required=True)
    commands.add_parser("schema")
    for name in ("discover", "audit", "build"):
        action = commands.add_parser(name)
        action.add_argument("--registry", required=True, type=Path)
        action.add_argument("--base-detail", required=True, type=Path)
        action.add_argument("--output", required=True, type=Path)
        if name == "audit":
            action.add_argument("--base-npcs", required=True, type=Path)
            action.add_argument("--mod-npcs", required=True, type=Path)
        if name == "build":
            action.add_argument("--review", required=True, type=Path)
            action.add_argument("--approval", required=True)
    try:
        print(json.dumps(run(parser.parse_args()), indent=2, ensure_ascii=False))
    except (OSError, ValueError, KeyError, sqlite3.Error, RepositoryVersionError) as exc:
        parser.error(str(exc))


if __name__ == "__main__":
    main()
