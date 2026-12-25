"""Audit bound detail, image and acquisition coverage without changing the release."""
from __future__ import annotations

import argparse
import json
from pathlib import Path
import sqlite3

from elden_rag.evaluation.catalog_gap_audit import audit_publications
from elden_rag.evaluation.player_coverage import require_ignored, write_new
from elden_rag.storage.repository import RepositoryVersionError


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__)
    for field in ("registry", "base-detail", "base-images", "output"):
        parser.add_argument("--" + field, type=Path, required=True)
    parser.add_argument("--tht-standard", type=Path, help="Paired standard.sqlite3 with an adjacent overlay manifest")
    parser.add_argument("--sample-size", type=int, default=30)
    parser.add_argument("--review-all", action="store_true", help="Also check details beyond the stratified samples")
    args = parser.parse_args()
    try:
        output = args.output.resolve()
        project = next((p for p in output.parents if (p / ".git").exists()), None)
        if project is None or not output.is_relative_to(project / "artifacts" / "rag"):
            raise ValueError("choose an ignored output below artifacts/rag")
        require_ignored(output, project)
        if output.exists() or args.sample_size < 1:
            raise ValueError("choose a new output file and a positive review sample size")
        report = audit_publications(
            registry=args.registry, base_detail=args.base_detail, base_images=args.base_images,
            sample_size=args.sample_size, review_all=args.review_all, tht_standard=args.tht_standard,
        )
        output.parent.mkdir(parents=True, exist_ok=True)
        write_new(output, report)
        for name, dataset in report["datasets"].items():
            print(name, json.dumps(dataset["acquisitions"], sort_keys=True))
    except (OSError, KeyError, ValueError, sqlite3.Error, RepositoryVersionError) as exc:
        parser.error(str(exc))


if __name__ == "__main__":
    main()
