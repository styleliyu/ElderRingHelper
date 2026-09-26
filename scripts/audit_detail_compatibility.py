"""Read-only comparison of a detail candidate with the active RAG/detail pair.

Reports hashes/counts only; does not export game text or select a build.
"""
import argparse
from collections import Counter
import hashlib
import json
from pathlib import Path
import sqlite3


def file_hash(path):
    result = hashlib.sha256()
    with path.open("rb") as stream:
        for block in iter(lambda: stream.read(1024 * 1024), b""):
            result.update(block)
    return result.hexdigest()


def open_build(directory):
    manifest = json.loads((directory / "build-manifest.json").read_text(encoding="utf-8"))
    database = directory / "knowledge.sqlite3"
    actual = file_hash(database)
    if actual != manifest["database_sha256"]:
        raise ValueError("Database hash mismatch: " + manifest["build_id"])
    connection = sqlite3.connect(database.resolve().as_uri() + "?mode=ro", uri=True)
    return manifest, connection


def table_names(db):
    return {
        row[0] for row in db.execute("select name from sqlite_master where type='table'")
        if not row[0].startswith("sqlite_") and "fts" not in row[0]
        and row[0] != "build_manifest"
    }


def quoted(name):
    return '"' + name.replace('"', '""') + '"'


def table_snapshot(db, name):
    info = list(db.execute("pragma table_info(" + quoted(name) + ")"))
    columns = [r[1] for r in info if r[1] != "build_id"]
    rows = list(db.execute("select " + ",".join(map(quoted, columns)) + " from " + quoted(name)))
    primary = [r[1] for r in sorted(info, key=lambda row: row[5]) if r[5] and r[1] != "build_id"]
    hashes = []
    by_key = {}
    for row in rows:
        encoded = json.dumps(row, ensure_ascii=False, separators=(",", ":"))
        hashes.append(hashlib.sha256(encoded.encode()).hexdigest())
        if primary:
            key = tuple(row[columns.index(column)] for column in primary)
            if key in by_key:
                raise ValueError("Non-unique key after removing build_id: " + name)
            by_key[key] = row
    fingerprint = hashlib.sha256("\n".join(sorted(hashes)).encode()).hexdigest()
    return {"columns": columns, "count": len(rows), "sha256": fingerprint,
            "by_key": by_key, "row_hashes": Counter(hashes)}


def compare_tables(left, right):
    result = {}
    for name in sorted(table_names(left) | table_names(right)):
        if name not in table_names(left) or name not in table_names(right):
            result[name] = {"status": "added_table" if name in table_names(right) else "removed_table"}
            continue
        a, b = table_snapshot(left, name), table_snapshot(right, name)
        item = {"before_count": a["count"], "after_count": b["count"],
                "before_sha256": a["sha256"], "after_sha256": b["sha256"]}
        if a["columns"] != b["columns"]:
            item["status"] = "schema_changed"
        elif a["sha256"] == b["sha256"]:
            item["status"] = "equal"
        else:
            item["status"] = "changed"
            if a["by_key"] or b["by_key"]:
                ak, bk = set(a["by_key"]), set(b["by_key"])
                changed = [key for key in ak & bk if a["by_key"][key] != b["by_key"][key]]
                item.update(added=len(bk - ak), removed=len(ak - bk), modified=len(changed))
                item["changed_columns"] = {
                    column: sum(a["by_key"][k][i] != b["by_key"][k][i] for k in changed)
                    for i, column in enumerate(a["columns"])
                    if any(a["by_key"][k][i] != b["by_key"][k][i] for k in changed)
                }
            else:
                item.update(added=sum((b["row_hashes"] - a["row_hashes"]).values()),
                            removed=sum((a["row_hashes"] - b["row_hashes"]).values()))
        result[name] = item
    return result


def quest_references(candidate, rag):
    entities = {row[0] for row in rag.execute("select entity_id from entities")}
    documents = set()
    for row in rag.execute("select document_ids_json from chunks"):
        documents.update(json.loads(row[0]))
    groups = {"characters": set(), "locations": set(), "rewards": set(),
              "search_entities": set(), "speakers": set(), "documents": set()}
    if "questlines" not in table_names(candidate):
        return {"present": False}
    groups["characters"].update(row[0] for row in candidate.execute("select character_entity_id from questline_characters"))
    groups["search_entities"].update(row[0] for row in candidate.execute("select entity_id from quest_search_documents"))
    for locations, rewards in candidate.execute("select location_entity_ids_json,rewards_json from quest_stages"):
        groups["locations"].update(json.loads(locations))
        groups["rewards"].update(r["entity_id"] for r in json.loads(rewards) if r.get("entity_id"))
    for document, speaker in candidate.execute("select document_id,speaker_entity_id from quest_dialogue_links"):
        groups["documents"].add(document)
        if speaker:
            groups["speakers"].add(speaker)
    return {name: {"referenced": len(values), "missing": len(values - (documents if name == "documents" else entities))}
            for name, values in groups.items()}


def audit(rag_dir, current_dir, candidate_dir):
    builds = []
    try:
        for directory in (rag_dir, current_dir, candidate_dir):
            builds.append(open_build(directory))
        (rm, rag), (dm, detail), (cm, candidate) = builds
        comparisons = compare_tables(detail, candidate)
        base = compare_tables(rag, candidate)
        changes = [name for name, result in comparisons.items()
                   if result["status"] != "equal" and not name.startswith("quest") and name != "sources"]
        return {"schema_version": 1, "read_only": True,
                "builds": {name: {"build_id": m["build_id"], "database_sha256": m["database_sha256"]}
                           for name, m in (("rag", rm), ("current_detail", dm), ("candidate", cm))},
                "candidate_declared_baseline": cm.get("rag_baseline"),
                "rag_comparison": base, "current_detail_comparison": comparisons,
                "active_pair_comparison": compare_tables(rag, detail),
                "quest_references_against_rag": quest_references(candidate, rag),
                "non_quest_tables_requiring_review": changes,
                "activation_verdict": "not_assessed_requires_branch_license_and_release_gates"}
    finally:
        for _, db in builds:
            db.close()


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--rag-dir", type=Path, required=True)
    parser.add_argument("--current-detail-dir", type=Path, required=True)
    parser.add_argument("--candidate-dir", type=Path, required=True)
    parser.add_argument("--output", type=Path, required=True)
    args = parser.parse_args()
    result = audit(args.rag_dir, args.current_detail_dir, args.candidate_dir)
    args.output.parent.mkdir(parents=True, exist_ok=True)
    args.output.write_text(json.dumps(result, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")
    print(json.dumps({"report": str(args.output), "non_quest_tables_requiring_review": result["non_quest_tables_requiring_review"]}))


if __name__ == "__main__":
    main()
