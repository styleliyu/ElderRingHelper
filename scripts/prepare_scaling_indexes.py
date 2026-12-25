"""Build an optional, digest-pinned set of local weapon scaling indexes."""

from __future__ import annotations

import argparse
import json
from pathlib import Path
import sys

from elden_rag.evaluation.build.scaling_bundle import build_scaling_bundle
from elden_rag.evaluation.catalog_release import available_versions
from elden_rag.storage.repository import RepositoryVersionError


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description=__doc__, allow_abbrev=False)
    parser.add_argument("--tree", type=Path, required=True)
    parser.add_argument("--output", type=Path, required=True, help="New directory outside the serving tree")
    parser.add_argument("--catalog-version", choices=available_versions(), required=True)
    args = parser.parse_args(argv)
    try:
        report = build_scaling_bundle(args.tree, args.output, args.catalog_version)
    except (OSError, ValueError, RepositoryVersionError) as exc:
        print(f"Scaling index build failed ({type(exc).__name__}). Check inputs, version and output.", file=sys.stderr)
        return 1
    print(json.dumps(report, sort_keys=True))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
