"""Recheck private original-game pickup geometry against a B01/M01 inventory.

    uv run --offline --no-sync python scripts/audit_wiki_map_calibration.py \
        --registry REGISTRY --inventory B01_DIR --run m02 \
        --conversion-audit VANILLA_AUDIT_DIR --conversion-sha256 XML_SHA256

Without the optional audit + digest pair only direct grid projections are tried.
The digest pins an existing XML input, never a publication or accuracy approval.
Optional --checkpoints JSON follows Checkpoints.model_json_schema(). Supply only
separately reviewed held-out observations in the original L0 frame. Each requires
a distinct evidence digest and a known layer and floor. Neither projected markers
nor fitting anchors are independent observations. Results never authorize a map.
"""
from __future__ import annotations

import argparse
from datetime import datetime, timezone
import json
from pathlib import Path
import re
import sqlite3
from tempfile import TemporaryDirectory

from elden_rag.evaluation.map_calibration import ROOT, audit


def write_report(registry: Path, inventory: Path, run: str, conversion_audit: Path | None = None,
                 conversion_sha256: str | None = None, checkpoints: Path | None = None) -> dict:
    if not re.fullmatch("[a-z0-9][a-z0-9_-]{0,63}", run) or Path(run).is_reserved():
        raise ValueError("invalid_run")
    base = ROOT / "artifacts/rag/wiki-map-calibration"
    target = base / run
    inputs = (registry, inventory, conversion_audit, checkpoints)
    if (base.resolve() != base or target.is_symlink() or target.exists()
            or any(path.resolve().is_relative_to(base) for path in inputs if path)):
        raise ValueError("unsafe_output")
    summary = audit(registry, inventory, conversion_audit, conversion_sha256, checkpoints)
    base.mkdir(parents=True, exist_ok=True)
    with TemporaryDirectory(dir=base, prefix=".audit-") as staging:
        folder = Path(staging) / "report"
        folder.mkdir()
        with (folder / "summary.json").open("x", encoding="utf-8") as stream:
            json.dump(summary, stream, indent=2, sort_keys=True, ensure_ascii=False, allow_nan=False)
            stream.write("\n")
        folder.rename(target)
    return summary["totals"]


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    parser.add_argument("--registry", type=Path, required=True)
    parser.add_argument("--inventory", type=Path, required=True)
    parser.add_argument("--conversion-audit", type=Path)
    parser.add_argument("--conversion-sha256")
    parser.add_argument("--checkpoints", type=Path)
    parser.add_argument("--run", default=datetime.now(timezone.utc).strftime("%Y%m%d-%H%M%S"))
    args = parser.parse_args(argv)
    try:
        totals = write_report(**vars(args))
    except (ValueError, OSError, KeyError, TypeError, sqlite3.Error, RuntimeError, AttributeError) as exc:
        print(json.dumps({"error": "calibration_incomplete", "reason": type(exc).__name__}))
        return 1
    print(json.dumps({"run": args.run, "totals": totals, "publication": "not_authorized"}))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
