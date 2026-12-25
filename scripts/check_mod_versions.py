"""Compare package releases and report independent guide editions separately.

Only explicitly selected public metadata is requested.
"""
from __future__ import annotations

import argparse
from datetime import datetime, timezone
import json
from pathlib import Path
import sys

if __package__:
    from .mod_versions.compare import LIVE, needs_review, version_report
    from .mod_versions.http import fetch_metadata
else:
    from mod_versions.compare import LIVE, needs_review, version_report
    from mod_versions.http import fetch_metadata


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--registry", type=Path, required=True, help="local v2 registry.json, read only")
    parser.add_argument("--online", action="append", choices=tuple(LIVE), default=[],
                        help="fetch this one author's public metadata, may be repeated")
    parser.add_argument("--fail-on-change", action="store_true", help="exit 1 when review is required")
    args = parser.parse_args(argv)
    try:
        report = version_report(args.registry, online=args.online, fetch=fetch_metadata)
    except (OSError, ValueError, KeyError, TypeError):
        print("Cannot validate the v2 registry or the reviewed version table.", file=sys.stderr)
        return 2
    report["needs_review"] = needs_review(report)
    report["checked_at"] = datetime.now(timezone.utc).isoformat(timespec="seconds")
    print(json.dumps(report, indent=2, sort_keys=True))
    if report["live_failures"]:
        return 2
    return int(args.fail_on_change and report["needs_review"])


if __name__ == "__main__":
    raise SystemExit(main())
