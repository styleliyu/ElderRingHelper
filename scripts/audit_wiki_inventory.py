"""Audit the existing ten-library runtime registry locally.

    uv run --offline --no-sync python scripts/audit_wiki_inventory.py --registry REGISTRY --run b01-m01

A fresh artifacts/rag/wiki-inventory/RUN holds summary.json, first-batch.json
and evidence.sqlite3. In the latter, inspect source_inventory to select a key,
then query withdrawal_impact WHERE source_key=? across libraries. Join route on
dataset and route_key=record_key, or marker on dataset and geography_key=record_key.
Article or coordinate overlap alone is never a route binding.
"""
from __future__ import annotations

import argparse
from contextlib import closing
from datetime import datetime, timezone
import json
from pathlib import Path, PureWindowsPath
import re
import sqlite3
from tempfile import TemporaryDirectory

from elden_rag.evaluation.atlas_release import regular
from elden_rag.evaluation.player_coverage import sha256
from elden_rag.evaluation.wiki_inventory import ROOT, inventory


def write_report(registry: Path, run: str) -> dict:
    if not re.fullmatch("[a-z0-9][a-z0-9_-]{0,63}", run) or PureWindowsPath(run).is_reserved():
        raise ValueError("invalid_run")
    base = ROOT / "artifacts/rag/wiki-inventory"
    target = base / run
    if base.resolve() != base or target.is_symlink() or target.exists() or registry.resolve().is_relative_to(base):
        raise ValueError("unsafe_output")
    registry = regular(registry.absolute())
    registry_digest = sha256(registry)
    base.mkdir(parents=True, exist_ok=True)
    with TemporaryDirectory(dir=base, prefix=".audit-") as staging:
        folder = Path(staging) / "report"
        folder.mkdir()
        with closing(sqlite3.connect(folder / "evidence.sqlite3")) as db, db:
            db.execute("PRAGMA temp_store=MEMORY")
            summary, batch = inventory(registry, db)
        summary["registry_sha256"] = registry_digest
        summary["generated_utc"] = datetime.now(timezone.utc).isoformat(timespec="seconds")
        for name, data in (("summary", summary), ("first-batch", batch)):
            with (folder / f"{name}.json").open("x", encoding="utf-8") as stream:
                json.dump(data, stream, indent=2, sort_keys=True, ensure_ascii=False, allow_nan=False)
                stream.write("\n")
        if sha256(regular(registry)) != registry_digest:
            raise ValueError("registry_changed")
        folder.rename(target)
    return summary["totals"]


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    parser.add_argument("--registry", type=Path, required=True, help="Assembled local-atlas registry")
    parser.add_argument("--run", default=datetime.now(timezone.utc).strftime("%Y%m%d-%H%M%S"),
                        help="New private report directory name (defaults to UTC timestamp)")
    args = parser.parse_args(argv)
    try:
        totals = write_report(args.registry, args.run)
    except (ValueError, OSError, KeyError, TypeError, sqlite3.Error, RuntimeError, AttributeError) as exc:
        print(json.dumps({"error": "inventory_incomplete", "reason": type(exc).__name__}))
        return 1
    print(json.dumps({"run": args.run, "totals": totals, "authorization": "not_assessed"}))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
