"""Build the small synthetic SQLite release used by the synthetic fixture.

The catalog is the only synthetic fact source.  The generated SQLite file is
an immutable projection in the release directory; it never reads ``data/`` or
the local-full environment.
"""

from __future__ import annotations

import hashlib
import json
import os
from pathlib import Path
import shutil
import sqlite3
from typing import Any

from elden_rag.retrieval.tokenization import lexicon_from_aliases
from elden_rag.storage.fts_builder import build_fts_index, load_lexical_config


ROOT = Path(__file__).resolve().parents[2]
PUBLIC_DATA = ROOT / "tests/fixtures/synthetic_release"
CATALOG_PATH = PUBLIC_DATA / "catalog.json"
DATABASE_PATH = PUBLIC_DATA / "public-demo.sqlite3"
RELEASE_MANIFEST_PATH = PUBLIC_DATA / "release-manifest.json"
SCHEMA_PATH = ROOT / "src" / "elden_rag" / "storage" / "schema.sql"
LEXICAL_CONFIG_PATH = ROOT / "config" / "rag" / "lexical.toml"


def _canonical(value: Any) -> str:
    return json.dumps(value, ensure_ascii=False, sort_keys=True, separators=(",", ":"))


def _json(value: Any) -> str:
    return _canonical(value)


def _hash_bytes(value: bytes) -> str:
    return hashlib.sha256(value).hexdigest()


def _hash_file(path: Path) -> str:
    return _hash_bytes(path.read_bytes())


def _normalise(value: str | None) -> str | None:
    if value is None:
        return None
    return " ".join(value.casefold().split())


def _source_ref(source: dict[str, Any], record_id: str) -> dict[str, Any]:
    return {
        "source_id": source["source_id"],
        "kind": source["kind"],
        "dataset": source["dataset"],
        "file": source["file"],
        "path": source["path"],
        "record_ids": [record_id],
        "repository_url": source["repository_url"],
        "revision": source["revision"],
        "url": source["url"],
        "license": source["license"],
        "usage_restrictions": source["usage_restrictions"],
    }


def _load_catalog() -> tuple[dict[str, Any], bytes]:
    raw_bytes = CATALOG_PATH.read_bytes()
    catalog = json.loads(raw_bytes.decode("utf-8"))
    if not isinstance(catalog, dict) or catalog.get("schema_version") != 1:
        raise ValueError("public catalog schema_version must equal 1")
    required = ("release_id", "catalog_version", "source", "entities", "facts", "acquisitions", "chunks")
    if any(key not in catalog for key in required):
        raise ValueError("public catalog is missing a required section")
    source = catalog["source"]
    if not isinstance(source, dict) or source.get("kind") != "fact":
        raise ValueError("public catalog source must be a fact source")
    for section in required[4:]:
        if not isinstance(catalog[section], list):
            raise ValueError(f"public catalog {section} must be an array")
    return catalog, raw_bytes


def _rows(catalog: dict[str, Any], build_id: str) -> dict[str, list[tuple[Any, ...]]]:
    source = catalog["source"]
    source_ids = [
        str(item["entity_id"]) for item in catalog["entities"]
    ] + [
        str(item["fact_id"]) for item in catalog["facts"]
    ] + [
        str(item["acquisition_id"]) for item in catalog["acquisitions"]
    ] + [
        str(item["evidence_id"]) for item in catalog["chunks"]
    ]
    source_row = (
        "source:demo-public-catalog",
        build_id,
        source["source_id"],
        source["kind"],
        source["path"],
        source["dataset"],
        source["file"],
        source["license"],
        source["repository_url"],
        source["revision"],
        source["captured_at"],
        source["game_version"],
        source["usage_restrictions"],
        _json(source_ids),
        "demo_catalog",
        source["url"],
    )
    rows: dict[str, list[tuple[Any, ...]]] = {
        "sources": [source_row],
        "entities": [],
        "aliases": [],
        "facts": [],
        "stats": [],
        "acquisitions": [],
        "relations": [],
        "chunks": [],
        "chunk_entities": [],
    }
    for entity in sorted(catalog["entities"], key=lambda item: str(item["entity_id"])):
        entity_id = str(entity["entity_id"])
        refs = [_source_ref(source, entity_id)]
        rows["entities"].append(
            (
                entity_id,
                build_id,
                entity.get("game_id"),
                entity["entity_type"],
                entity["subcategory"],
                entity.get("name_zh"),
                entity.get("name_en"),
                _normalise(entity.get("name_zh")),
                _normalise(entity.get("name_en")),
                entity_id,
                None,
                1,
                int(bool(entity.get("is_dlc", False))),
                entity.get("description"),
                "verified_public_demo",
                _json(refs),
            )
        )
        aliases: list[tuple[Any, ...]] = []
        seen: set[tuple[str, str]] = set()
        values = [("name_zh", entity.get("name_zh")), ("name_en", entity.get("name_en"))]
        values.extend(("alias", alias) for alias in entity.get("aliases", []))
        for alias_type, alias in values:
            if not alias:
                continue
            normalized = _normalise(str(alias))
            if not normalized or (alias_type, normalized) in seen:
                continue
            seen.add((alias_type, normalized))
            alias_id = "alias:" + hashlib.sha256(
                f"{entity_id}\0{alias_type}\0{normalized}".encode("utf-8")
            ).hexdigest()[:32]
            aliases.append((alias_id, build_id, entity_id, str(alias), normalized, alias_type))
        rows["aliases"].extend(sorted(aliases, key=lambda item: str(item[0])))

    for fact in sorted(catalog["facts"], key=lambda item: str(item["fact_id"])):
        fact_id = str(fact["fact_id"])
        payload = dict(fact)
        payload["publicly_releasable"] = True
        rows["facts"].append(
            (
                fact_id,
                build_id,
                fact["entity_id"],
                "theme_tag",
                fact.get("theme"),
                fact.get("subtype"),
                fact.get("relation"),
                fact.get("basis"),
                fact.get("evidence"),
                int(bool(fact.get("include_in_build", True))),
                _json(payload),
                _json([_source_ref(source, fact_id)]),
            )
        )

    for acquisition in sorted(catalog["acquisitions"], key=lambda item: str(item["acquisition_id"])):
        acquisition_id = str(acquisition["acquisition_id"])
        rows["acquisitions"].append(
            (
                acquisition_id,
                build_id,
                acquisition["entity_id"],
                acquisition.get("region"),
                acquisition.get("location"),
                acquisition["acquisition_type"],
                acquisition.get("source_entity_id"),
                _json(acquisition.get("requirements", {})),
                _json(acquisition.get("prerequisites", [])),
                acquisition.get("earliest_stage"),
                int(bool(acquisition["is_repeatable"])),
                acquisition["local_param_row_id"],
                acquisition.get("source_flag_id"),
                acquisition["source_record_id"],
                _json(acquisition.get("source_tags", [])),
                acquisition["verification_status"],
                _json([_source_ref(source, acquisition_id)]),
            )
        )

    for chunk in sorted(catalog["chunks"], key=lambda item: str(item["chunk_id"])):
        chunk_id = str(chunk["chunk_id"])
        evidence_id = str(chunk["evidence_id"])
        text = str(chunk["text"])
        document_id = f"demo-document:{chunk_id.removeprefix('demo:chunk:')}"
        refs = [_source_ref(source, evidence_id)]
        rows["chunks"].append(
            (
                chunk_id,
                build_id,
                evidence_id,
                chunk["content_type"],
                chunk["category"],
                chunk["subcategory"],
                chunk["title"],
                text,
                "zh-CN",
                _json([document_id]),
                _json([{"document_id": document_id, "start": 0, "end": len(text)}]),
                _json([]),
                0,
                1,
                None,
                None,
                _json(chunk["entity_ids"]),
                chunk["evidence_kind"],
                chunk["evidence_strength"],
                _json(refs),
                "demo-synthetic-1",
                catalog["catalog_version"],
                "p3-public-demo-v1",
                hashlib.sha256(text.encode("utf-8")).hexdigest(),
                0,
                1,
            )
        )
        for entity_id in sorted(set(chunk["entity_ids"])):
            entity = next(item for item in catalog["entities"] if item["entity_id"] == entity_id)
            rows["chunk_entities"].append(
                (
                    build_id,
                    chunk_id,
                    entity_id,
                    "public-demo-catalog",
                    entity.get("name_zh") or entity.get("name_en") or entity_id,
                    1.0,
                )
            )
    return rows


def _insert_rows(connection: sqlite3.Connection, rows: dict[str, list[tuple[Any, ...]]]) -> None:
    statements = {
        "sources": "INSERT INTO sources VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)",
        "entities": "INSERT INTO entities VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)",
        "aliases": "INSERT INTO aliases VALUES (?, ?, ?, ?, ?, ?)",
        "facts": "INSERT INTO facts VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)",
        "stats": "INSERT INTO stats VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)",
        "acquisitions": "INSERT INTO acquisitions VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)",
        "relations": "INSERT INTO relations VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)",
        "chunks": "INSERT INTO chunks VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)",
        "chunk_entities": "INSERT INTO chunk_entities VALUES (?, ?, ?, ?, ?, ?)",
    }
    for table in ("sources", "entities", "aliases", "facts", "stats", "acquisitions", "relations", "chunks", "chunk_entities"):
        if rows[table]:
            connection.executemany(statements[table], rows[table])


def build_public_data() -> dict[str, Any]:
    catalog, catalog_bytes = _load_catalog()
    build_id = "p1-" + _hash_bytes(catalog_bytes)[:16]
    rows = _rows(catalog, build_id)
    lexical = load_lexical_config(LEXICAL_CONFIG_PATH)
    counts = {table: len(values) for table, values in rows.items()}
    semantic_payload = {
        "schema_version": 1,
        "build_id": build_id,
        "profile": "public-demo",
        "release_id": catalog["release_id"],
        "catalog_version": catalog["catalog_version"],
        "source_catalog": {
            "path": "demo/public_data/catalog.json",
            "sha256": _hash_bytes(catalog_bytes),
        },
        "lexical_config": {
            "config_version": lexical.config_version,
            "selected_candidate": lexical.selected_candidate.candidate_id,
            "sha256": lexical.sha256,
        },
        "public_only": True,
        "counts": counts,
    }
    manifest_sha256 = _hash_bytes(_canonical(semantic_payload).encode("utf-8"))
    PUBLIC_DATA.mkdir(parents=True, exist_ok=True)
    temporary_path = PUBLIC_DATA / f".{DATABASE_PATH.name}.tmp"
    if temporary_path.exists():
        temporary_path.unlink()
    connection = sqlite3.connect(temporary_path)
    try:
        connection.execute("PRAGMA foreign_keys = ON")
        connection.execute("PRAGMA journal_mode = DELETE")
        connection.execute("PRAGMA synchronous = FULL")
        connection.executescript(SCHEMA_PATH.read_text(encoding="utf-8"))
        connection.execute(
            "INSERT INTO build_manifest(build_id, schema_version, manifest_sha256, manifest_json) VALUES (?, ?, ?, ?)",
            (build_id, 1, manifest_sha256, _canonical(semantic_payload)),
        )
        _insert_rows(connection, rows)
        aliases = (row[3] for row in rows["aliases"])
        build_fts_index(
            connection,
            lexical.selected_candidate,
            lexicon=lexicon_from_aliases(aliases),
            index_title=lexical.index_title,
        )
        connection.commit()
        if connection.execute("PRAGMA integrity_check").fetchone()[0] != "ok":
            raise RuntimeError("synthetic fixture SQLite integrity check failed")
        if connection.execute("PRAGMA foreign_key_check").fetchall():
            raise RuntimeError("synthetic fixture SQLite foreign key check failed")
    finally:
        connection.close()
    os.replace(temporary_path, DATABASE_PATH)
    release_manifest = {
        "schema_version": 1,
        "active_build_id": build_id,
        "build_id": build_id,
        "profile": "public-demo",
        "release_id": catalog["release_id"],
        "database_path": DATABASE_PATH.name,
        "database_sha256": _hash_file(DATABASE_PATH),
        "manifest_sha256": manifest_sha256,
        "source_catalog_path": CATALOG_PATH.name,
        "source_catalog_sha256": _hash_bytes(catalog_bytes),
        "public_only": True,
        "counts": counts,
    }
    RELEASE_MANIFEST_PATH.write_text(
        json.dumps(release_manifest, ensure_ascii=False, indent=2) + "\n",
        encoding="utf-8",
    )
    return release_manifest


def main() -> int:
    manifest = build_public_data()
    print(json.dumps(manifest, ensure_ascii=False, sort_keys=True))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
