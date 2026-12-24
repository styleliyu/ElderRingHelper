"""Validate reviewed spans and create a separate immutable quest input package."""

from __future__ import annotations

import argparse
import hashlib
import json
from pathlib import Path
import shutil

from elden_rag.domain.p0 import Entity
from elden_rag.ingest.quest_detail import QuestDetailImporter


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--quest-root", type=Path, required=True)
    parser.add_argument("--entities", type=Path, required=True)
    parser.add_argument("--reviewed", type=Path, required=True)
    parser.add_argument("--output-root", type=Path, required=True)
    args = parser.parse_args()
    if args.output_root.exists():
        parser.error("output directory already exists; choose a new package")
    # The original immutable package is never edited; failed packages remain
    # available for inspection and cannot be mistaken for published builds.
    args.output_root.mkdir(parents=True)
    for path in sorted(args.quest_root.glob("*.json*")):
        if path.name != "quest_mentions.jsonl":
            shutil.copyfile(path, args.output_root / path.name)
    shutil.copyfile(args.reviewed, args.output_root / "quest_mentions.jsonl")
    entities = tuple(Entity.model_validate_json(line) for line in args.entities.read_text(encoding="utf-8").splitlines() if line.strip())
    imported = QuestDetailImporter(args.output_root).load(entities=entities, document_ids=())
    report = {
        "schema_version": 1, "status": "passed", "counts": imported.counts,
        "files": imported.input_manifest["files"],
        "reviewed_sha256": hashlib.sha256(args.reviewed.read_bytes()).hexdigest(),
        "activated": False,
    }
    (args.output_root / "mentions-report.json").write_text(json.dumps(report, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")
    print(json.dumps({"status": "passed", "counts": imported.counts}))


if __name__ == "__main__":
    main()
