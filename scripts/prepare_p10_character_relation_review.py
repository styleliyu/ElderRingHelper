"""Prepare local source packets for manual P10 relation review without making decisions."""

from __future__ import annotations

import argparse
from collections import defaultdict
import hashlib
import json
from pathlib import Path
import xml.etree.ElementTree as ET


ROOT = Path(__file__).resolve().parents[1]


def canonical(value: object) -> str:
    return json.dumps(value, ensure_ascii=False, sort_keys=True, separators=(",", ":"))


def rows(path: Path) -> list[dict]:
    return [json.loads(line) for line in path.read_text(encoding="utf-8").splitlines() if line]


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--scan-root", type=Path, default=ROOT / "artifacts/rag/p10/p3/character-relation-scan-v2")
    parser.add_argument("--candidates", type=Path, default=ROOT / "artifacts/rag/p10/p3/character-directory-v6/candidates.jsonl")
    parser.add_argument("--entities", type=Path, default=ROOT / "data/p0/entities.jsonl")
    parser.add_argument("--output", type=Path, default=ROOT / "artifacts/rag/p10/p3/character-review-packets-v1")
    args = parser.parse_args()
    if args.output.exists():
        parser.error(f"output already exists: {args.output}")
    scan_summary = json.loads((args.scan_root / "summary.json").read_text(encoding="utf-8"))
    scan_path = args.scan_root / "candidates.jsonl"
    if hashlib.sha256(scan_path.read_bytes()).hexdigest() != scan_summary["scan_rows_sha256"]:
        parser.error("scan snapshot hash differs")
    candidates = {row["entity_id"]: row for row in rows(args.candidates)}
    entities = {row["entity_id"]: row for row in rows(args.entities) if row["entity_id"] in candidates}
    record_candidates: dict[tuple[str, str], set[str]] = defaultdict(set)
    for row in rows(scan_path):
        for hit in row["source_hits"]:
            source_file, record_id = hit["source_record"].rsplit(":", 1)
            record_candidates[(source_file, record_id)].add(row["entity_id"])

    records_by_hash: dict[str, dict] = {}
    group_sources: dict[str, set[str]] = defaultdict(set)
    for source_file in sorted({key[0] for key in record_candidates}):
        path = ROOT / source_file
        if hashlib.sha256(path.read_bytes()).hexdigest() != scan_summary["source_file_sha256"][source_file]:
            parser.error(f"source file changed: {source_file}")
        for entry in ET.parse(path).findall("./entries/text"):
            record_id = entry.attrib["id"]
            member_ids = record_candidates.get((source_file, record_id))
            if not member_ids or not entry.text:
                continue
            text_hash = hashlib.sha256(entry.text.encode("utf-8")).hexdigest()
            record = records_by_hash.setdefault(text_hash, {
                "text_sha256": text_hash,
                "text": entry.text,
                "locators": [],
                "candidate_ids": set(),
            })
            record["locators"].append({"source_file": source_file, "source_record_id": record_id})
            record["candidate_ids"].update(member_ids)
            for entity_id in member_ids:
                group_id = entities[entity_id].get("identity_id") or entity_id
                group_sources[group_id].add(text_hash)

    records = []
    for text_hash, record in sorted(records_by_hash.items()):
        record["candidate_ids"] = sorted(record["candidate_ids"])
        record["actor_group_ids"] = sorted({
            entities[entity_id].get("identity_id") or entity_id
            for entity_id in record["candidate_ids"]
            if candidates[entity_id]["classification"] == "story_actor"
        })
        records.append(record)
    groups: dict[str, list[str]] = defaultdict(list)
    for entity_id, row in candidates.items():
        group_id = entities[entity_id].get("identity_id") or entity_id
        groups[group_id].append(entity_id)
    group_rows = [{
        "group_id": group_id,
        "members": [{
            "entity_id": entity_id,
            "name_zh": candidates[entity_id]["name_zh"],
            "name_en": candidates[entity_id]["name_en"],
            "classification": candidates[entity_id]["classification"],
            "identity_primary": bool(entities[entity_id].get("identity_primary")),
        } for entity_id in sorted(member_ids)],
        "source_text_sha256": sorted(group_sources[group_id]),
        "review_status": "pending",
    } for group_id, member_ids in sorted(groups.items())]
    args.output.mkdir(parents=True)
    for name, values in (("records.jsonl", records), ("groups.jsonl", group_rows)):
        (args.output / name).write_text("".join(canonical(row) + "\n" for row in values), encoding="utf-8")
    summary = {
        "schema_version": "p10-character-relation-review-packets-v1",
        "scan_summary_sha256": hashlib.sha256((args.scan_root / "summary.json").read_bytes()).hexdigest(),
        "candidate_count": len(candidates),
        "group_count": len(group_rows),
        "unique_text_count": len(records),
        "english_item_text_count": sum(any("-en/" in loc["source_file"] for loc in row["locators"]) for row in records),
        "multi_actor_text_count": sum(len(row["actor_group_ids"]) >= 2 for row in records),
        "outputs": {name: hashlib.sha256((args.output / name).read_bytes()).hexdigest() for name in ("records.jsonl", "groups.jsonl")},
        "note": "Source packets are unreviewed leads. Repeated identity IDs reuse existing P0 metadata; shared names alone are not grouped as one identity.",
    }
    (args.output / "summary.json").write_text(canonical(summary) + "\n", encoding="utf-8")
    print(canonical(summary))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
