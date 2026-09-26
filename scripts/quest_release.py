"""Private immutable quest package staging and transactional activation (Python 3.6+)."""
import argparse
import hashlib
import json
import os
from pathlib import Path
import re
import shutil
import sqlite3
import tarfile
import tempfile
import time
import urllib.request

from audit_detail_compatibility import compare_tables, file_hash, open_build, quest_references
import deployment_state


FILES = ("knowledge.sqlite3", "build-manifest.json", "reports/data-quality.json",
         "reports/compatibility.json", "licenses/questpath-LICENSE", "licenses/tracker-LICENSE")
QUEST_TABLES = {"questlines", "questline_characters", "quest_stages", "quest_transitions",
                "quest_dialogue_links", "quest_search_documents"}


def canonical(value):
    return json.dumps(value, ensure_ascii=False, sort_keys=True, separators=(",", ":"))


def pack(candidate, archive, source_root):
    manifest, db = open_build(candidate)
    db.close()
    licenses = {"licenses/questpath-LICENSE": source_root / "questpath-lang/LICENSE",
                "licenses/tracker-LICENSE": source_root / "er-quest-tracker/LICENSE"}
    paths = {name: licenses.get(name, candidate / name) for name in FILES}
    metadata = {"schema_version": 1, "build_id": manifest["build_id"],
                "files": {name: file_hash(path) for name, path in paths.items()}}
    archive.parent.mkdir(parents=True, exist_ok=True)
    with tempfile.TemporaryDirectory(prefix="quest-package-") as tmp:
        metadata_path = Path(tmp) / "package.json"
        metadata_path.write_text(canonical(metadata) + "\n", encoding="utf-8")
        with tarfile.open(str(archive), "w:gz") as tar:
            tar.add(str(metadata_path), arcname="package.json")
            for name, path in paths.items():
                tar.add(str(path), arcname=name)
    return file_hash(archive)


def current_build(root):
    pointer = json.loads((root / "current-manifest.json").read_text(encoding="utf-8"))
    build_id = pointer["active_build_id"]
    if not re.fullmatch(r"p[15]-[0-9a-f]{16}", build_id):
        raise ValueError("Invalid active build ID")
    return root / build_id


def validate_candidate(candidate, rag_dir, detail_dir):
    connections = []
    try:
        for directory in (candidate, rag_dir, detail_dir):
            connections.append(open_build(directory))
        (manifest, db), (rag_manifest, rag), (detail_manifest, detail) = connections
        quality_path = candidate / "reports/data-quality.json"
        if file_hash(quality_path) != manifest["quality_report_sha256"]:
            raise ValueError("Candidate quality hash mismatch")
        quality = json.loads(quality_path.read_text(encoding="utf-8"))
        for field in ("build_id", "counts", "table_hashes", "rag_baseline"):
            if quality[field] != manifest[field]:
                raise ValueError("Quality and manifest disagree: " + field)
        provenance = manifest["options"]["quest_overlay"]
        if (provenance["detail_database_sha256"] != detail_manifest["database_sha256"]
                or provenance["rag_database_sha256"] != rag_manifest["database_sha256"]):
            raise ValueError("Active baseline changed since candidate construction")
        if manifest["rag_baseline"]["database_sha256"] != rag_manifest["database_sha256"]:
            raise ValueError("Candidate declares a different RAG baseline")
        embedded = db.execute("select build_id,schema_version,manifest_sha256,manifest_json from build_manifest").fetchone()
        semantic = json.loads(embedded[3])
        if (embedded[:3] != (manifest["build_id"], 2, manifest["manifest_sha256"])
                or hashlib.sha256(canonical(semantic).encode("utf-8")).hexdigest() != manifest["manifest_sha256"]
                or any(manifest.get(k) != v for k, v in semantic.items())):
            raise ValueError("Embedded manifest integrity failure")
        differences = compare_tables(detail, db)
        for name, change in differences.items():
            if name in QUEST_TABLES:
                if change["status"] != "added_table":
                    raise ValueError("Candidate must add quest tables")
            elif name == "sources":
                if change.get("removed", 0) or change.get("modified", 0) or change["status"] == "schema_changed":
                    raise ValueError("Candidate changes inherited sources")
            elif change["status"] != "equal":
                raise ValueError("Candidate changes non-quest table: " + name)
        references = quest_references(db, rag)
        if any(group["missing"] for group in references.values()):
            raise ValueError("Candidate references missing entities")
        if db.execute("pragma foreign_key_check").fetchall() or db.execute("pragma integrity_check").fetchone()[0] != "ok":
            raise ValueError("Candidate SQLite integrity failure")
        for table, expected in manifest["table_hashes"].items():
            if not re.fullmatch(r"[a-z_]+", table):
                raise ValueError("Invalid table name")
            values = list(db.execute('select * from "' + table + '"'))
            values.sort(key=lambda row: tuple("" if v is None else str(v) for v in row))
            if (len(values) != manifest["counts"][table]
                    or hashlib.sha256(canonical(values).encode("utf-8")).hexdigest() != expected):
                raise ValueError("Candidate table integrity failure: " + table)
        return manifest
    finally:
        for _, db in connections:
            db.close()


def stage(archive, expected_hash, rag_root, detail_root):
    if file_hash(archive) != expected_hash:
        raise ValueError("Archive SHA256 mismatch")
    with tempfile.TemporaryDirectory(prefix=".quest-stage-", dir=str(detail_root)) as tmp:
        staging = Path(tmp)
        with tarfile.open(str(archive), "r:gz") as tar:
            members = tar.getmembers()
            if (len(members) != len(FILES) + 1 or {m.name for m in members} != set(FILES) | {"package.json"}
                    or any(not m.isfile() or m.size > 512 * 1024 * 1024 for m in members)):
                raise ValueError("Unsafe or unexpected archive contents")
            # Exact allowlist; no archive links, directories, permissions or paths are trusted.
            for member in members:
                target = staging / member.name
                target.parent.mkdir(parents=True, exist_ok=True)
                with tar.extractfile(member) as source, target.open("wb") as dest:
                    shutil.copyfileobj(source, dest)
                target.chmod(0o644)
        metadata = json.loads((staging / "package.json").read_text(encoding="utf-8"))
        if set(metadata["files"]) != set(FILES) or any(file_hash(staging / n) != h for n, h in metadata["files"].items()):
            raise ValueError("Package file integrity failure")
        build_id = metadata["build_id"]
        if not re.fullmatch(r"p5-[0-9a-f]{16}", build_id):
            raise ValueError("Invalid candidate build ID")
        manifest = validate_candidate(staging, current_build(rag_root), current_build(detail_root))
        if manifest["build_id"] != build_id:
            raise ValueError("Package and build identity differ")
        destination = detail_root / build_id
        staging.chmod(0o755)
        if destination.exists():
            if any(file_hash(destination / n) != h for n, h in metadata["files"].items()):
                raise ValueError("Refusing to overwrite immutable candidate")
        else:
            os.replace(str(staging), str(destination))
        return destination


def request_json(path):
    with urllib.request.urlopen("http://127.0.0.1:18081" + path, timeout=15) as response:
        return json.load(response)


def smoke():
    if request_json("/v1/diagnostics").get("profile") != "local-full":
        raise ValueError("Unexpected runtime profile")
    results = {}
    for entity in ("122800", "134800", "140600"):
        detail = request_json("/v1/entries/er%3Anpc%3A" + entity + "/detail")
        sections = [s for s in detail["sections"] if s.get("kind") == "questline"]
        if not sections or sections[0]["availability"] not in ("available", "partial") or not sections[0].get("data", {}).get("stages"):
            raise ValueError("Missing representative questline: " + entity)
        results[entity] = {"availability": sections[0]["availability"], "stages": len(sections[0]["data"]["stages"])}
    return results


def activate(candidate, rag_root, detail_root, deploy_root):
    manifest = validate_candidate(candidate, current_build(rag_root), current_build(detail_root))
    os.chdir(str(deploy_root))
    releases = Path("/opt/elder-rag-private/releases")
    snapshot = deployment_state.capture(releases)
    record = deployment_state.validate_snapshot(snapshot)
    actual = {d["target"]: d["database_sha256"] for d in record["identity"]["data"]}
    provenance = manifest["options"]["quest_overlay"]
    if (actual["/app/artifacts/rag"] != provenance["rag_database_sha256"]
            or actual["/app/artifacts/detail-v2"] != provenance["detail_database_sha256"]):
        raise ValueError("Running container baseline differs from host pointers")
    config = deploy_root / "config/rag/local-full.toml"
    previous_config = config.read_bytes()
    pointer = detail_root / "current-manifest.json"
    previous_pointer = pointer.read_bytes()
    try:
        text = previous_config.decode("utf-8")
        text, count = re.subn(r"(?m)^quest_enabled = (?:false|true)$", "quest_enabled = true", text)
        if count != 1:
            raise ValueError("Expected an explicit quest master switch")
        config.write_text(text, encoding="utf-8")
        payload = {k: manifest[k] for k in ("schema_version", "database_path", "quality_report_path",
                    "database_sha256", "manifest_sha256", "quality_report_sha256", "options", "rag_baseline")}
        payload.update(active_build_id=manifest["build_id"], build_manifest_path=manifest["build_id"] + "/build-manifest.json")
        deployment_state.write_json(pointer, payload)
        pointer.chmod(0o644)
        deployment_state.command("docker", "compose", "up", "-d", "--no-build", "--force-recreate", "--remove-orphans", "elden-rag")
        for _ in range(40):
            cid = deployment_state.command("docker", "compose", "ps", "-q", "elden-rag")
            state = json.loads(deployment_state.command("docker", "inspect", cid))[0]
            if state["State"].get("Health", {}).get("Status") == "healthy":
                break
            time.sleep(3)
        else:
            raise ValueError("Candidate runtime did not become healthy")
        results = smoke()
        deployment_state.accept(releases, snapshot, record["revision"])
        deployment_state.write_json(releases / "quest-release-report.json", {"build_id": manifest["build_id"], "smoke": results, "rollback": str(snapshot)})
        return results
    except BaseException:
        config.write_bytes(previous_config)
        pointer.write_bytes(previous_pointer)
        deployment_state.restore(snapshot)
        raise


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("action", choices=("pack", "stage", "activate", "smoke"))
    parser.add_argument("--candidate", type=Path)
    parser.add_argument("--archive", type=Path)
    parser.add_argument("--sha256")
    parser.add_argument("--source-root", type=Path, default=Path("data/sources"))
    parser.add_argument("--rag-root", type=Path, default=Path("/opt/elder-rag-private/artifacts/rag"))
    parser.add_argument("--detail-root", type=Path, default=Path("/opt/elder-rag-private/artifacts/detail-v2"))
    parser.add_argument("--deploy-root", type=Path, default=Path("/opt/elder-rag"))
    args = parser.parse_args()
    if args.action == "pack":
        print(pack(args.candidate, args.archive, args.source_root))
    elif args.action == "stage":
        print(stage(args.archive, args.sha256, args.rag_root, args.detail_root))
    elif args.action == "activate":
        print(json.dumps(activate(args.candidate, args.rag_root, args.detail_root, args.deploy_root)))
    else:
        print(json.dumps(smoke()))


if __name__ == "__main__":
    main()
