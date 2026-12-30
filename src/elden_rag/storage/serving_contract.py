"""Generation identity and data binding for the two serving projection formats."""

from __future__ import annotations

import hashlib
import inspect
import json
from pathlib import Path
import sqlite3
from typing import Any

from elden_rag.domain.tokenization import normalize_text
from elden_rag.storage.detail_repository import DetailReadOnlyRepository
from elden_rag.storage.equipment_filtering import COLUMNS
from elden_rag.storage.overlay import (
    _strip_row_source_refs,
    expand_source_refs_json,
    expand_source_refs_list,
    merge_equipment_computed_dict,
)
from elden_rag.storage.repository import ReadOnlyRepository


EQUIPMENT_COLUMNS = ("entity_id", "context", "ordinal", "payload", *COLUMNS.values(), "affinity", "upgrade_level")


def _generation_rules() -> str:
    """Fingerprint materialization code and decoded inputs independently of query code."""
    inputs = (
        ReadOnlyRepository.iter_chunks,
        ReadOnlyRepository._decode_row,
        DetailReadOnlyRepository._decode_row,
        expand_source_refs_json,
        expand_source_refs_list,
        merge_equipment_computed_dict,
        _strip_row_source_refs,
        normalize_text,
    )
    generation = {
        "writer": Path(__file__).with_name("serving_builder.py").read_text(encoding="utf-8"),
        "decoders": [inspect.getsource(function) for function in inputs],
        "chunk_columns": sorted(ReadOnlyRepository._JSON_COLUMNS["chunks"]),
        "detail_columns": sorted(DetailReadOnlyRepository._JSON_COLUMNS["detail_records"]),
        "equipment_columns": list(COLUMNS.items()),
        "equipment_layout": EQUIPMENT_COLUMNS,
    }
    return hashlib.sha256(json.dumps(generation, separators=(",", ":")).encode("utf-8")).hexdigest()


_RULES = _generation_rules()
# Read compatibility is limited to reviewed writers. Release validation still
# requires the current generator fingerprint, including on a shared baseline.
_PREVIOUS_AXES_RULES = "160fa6e83110a915b42e0f2752467c286acf637f131ef3f0833eb3cb4fe803df"
_REVIEWED_WRITER = "a2dd0604ff04f58f13622f41a3bcc896e1cc62bf442825d0d36fa3ff94a14149"
_COMPATIBLE_V1_RULES = (
    _PREVIOUS_AXES_RULES,
    '64db62a2e53bc57c9ecc3be632b76192c93c36cc95ce6a5291dcdc3ff7a645ef',
    '84f4340451007c18418e2d319bcd94a7b1638e94822407681081b9b2d68a82c4',
    'aa7c90217cb33ebd9d6a76d227a02120c82e894d058a9014c03bd660962728d1',
    '9c6c542e66eddca88820b8739dc26213816dd7a575995c588500badecf5400ac',
    'b3d4af21d9fa31cfdbb9b81573c61924842270e18554fb6c5dd98de3ee94b777',
    '56a0bcc3336077b1ca2d4a42ea70f47c3d295472ec97db96891fc80ee12f24e0',
    # The initial player-v5 and earlier writers store affinity and level only in the payload.
    'f0f3d367d698aa21b003b3cdd14015492f88f9c6075cde19438ec7d7a9a30983',
    # Player-v4 has identical numeric columns, payload keys and overlay row ownership.
    '7eb3967b2c1bb4de78d3f711f3e24fb4cbb6620c0b63079e92b6e0b1a88b5e4a',
)


def _compatible_rules(actual: object, expected: str, *, public_only: bool) -> bool:
    # A later materialization change requires a new review. Old writers also
    # included non-public rows in auxiliary tables of public projections.
    return actual == expected or (
        expected == _REVIEWED_WRITER and not public_only and actual in _COMPATIBLE_V1_RULES
    )


def _binding(repository: Any) -> dict[str, Any]:
    return {'version': 1, 'rules': _RULES, 'build_id': repository.build_id,
            'database_sha256': repository.manifest.get('database_sha256'),
            'public_only': repository.public_only}


def _valid_digest(value: Any) -> bool:
    return isinstance(value, str) and len(value) == 64 and all(c in "0123456789abcdef" for c in value)


def _valid_source(repository: Any, *, kind: str, overlay: bool) -> bool:
    manifest = repository.manifest
    expected = 2 if kind == "detail" else 1
    schema = getattr(repository, "database_schema_version", 1 if isinstance(repository, ReadOnlyRepository) else expected)
    declared = manifest.get("schema_version", schema)
    return (
        isinstance(repository.build_id, str) and bool(repository.build_id.strip())
        and _valid_digest(manifest.get("database_sha256"))
        and type(repository.public_only) is bool
        and type(schema) is int and type(declared) is int and declared == schema == expected
        and getattr(repository, "_overlay_mode", "overlay_base" in manifest) is overlay
        and ("overlay_base" in manifest) is overlay
    )


def _metadata(db: sqlite3.Connection, *, schema: str = "main") -> dict[str, Any]:
    rows = db.execute(f"SELECT payload FROM {schema}.metadata LIMIT 2").fetchall()
    data = json.loads(rows[0][0]) if len(rows) == 1 else None
    if (not isinstance(data, dict) or data.get("kind") not in ("rag", "detail")
            or type(data.get("overlay", False)) is not bool
            or (not data.get("overlay") and "overlay_base" in data)):
        raise ValueError("invalid serving read projection metadata")
    return data


def _matches(data: dict[str, Any], expected: dict[str, Any]) -> bool:
    return all(type(data.get(k)) is type(v) and data[k] == v for k, v in expected.items())


def _check_base(
    db: sqlite3.Connection, repository: Any, *, schema: str, kind: str, rules: str,
) -> None:
    source = repository.manifest.get("overlay_base")
    if not isinstance(source, dict):
        raise ValueError("missing overlay base binding")
    expected = {
        "version": 1, "kind": kind, "public_only": repository.public_only,
        "build_id": source.get("build_id"), "database_sha256": source.get("database_sha256"), "rules": rules,
    }
    data = _metadata(db, schema=schema)
    if (not isinstance(expected["build_id"], str) or not expected["build_id"].strip()
            or not _valid_digest(expected["database_sha256"]) or data.get("overlay")
            or not _matches(data, expected)):
        raise ValueError("incompatible serving projection base binding")
    _check_layout(db, schema=schema, kind=kind, rules=rules, overlay=False)


_PAYLOAD = ("chunk_id", "evidence_id", "payload")
_CHUNKS = ("entity_id", "chunk_id", "content_type", "public")
_SELECTION = ("chunk_id", "evidence_id", "title", "search_text", "content_type", "public", "sourced", "owners")
_INHERITED = ("base_chunk_id", "chunk_id", "evidence_id", "entity_id", "entity_type", "is_dlc",
              "sources_json", "game_version", "data_version")


def _check_layout(
    db: sqlite3.Connection, *, schema: str, kind: str, rules: str, overlay: bool,
) -> None:
    """Check physical inputs before SQLite can defer a broken view until the first request."""
    required: dict[str, tuple[str, ...]]
    if kind == "detail":
        columns = EQUIPMENT_COLUMNS if rules in (_RULES, _PREVIOUS_AXES_RULES) else EQUIPMENT_COLUMNS[:-2]
        required = {
            "ov_base_equipment_entities": ("entity_id",),
            "ov_equipment_entities_local": ("entity_id",),
            "ov_equipment_row_excluded": ("entity_id", "context", "ordinal"),
            "ov_equipment_local": columns,
        } if overlay else {"equipment_entities": ("entity_id",), "equipment": columns}
    elif overlay:
        required = {
            "ov_inherited_chunks": _INHERITED + (("category", "document_ids", "document_spans", "owners")
                                                if rules == _RULES else ()),
            "ov_chunks_local": _CHUNKS,
            "ov_chunk_payloads_local": _PAYLOAD,
            "ov_evidence_selection_local": _SELECTION,
        }
    else:
        required = {
            "chunks": _CHUNKS, "chunk_payloads": _PAYLOAD, "evidence_selection": _SELECTION,
            "fts_links": ("chunk_rowid", "chunk_id", "entity_id", "entity_type", "is_dlc",
                          "method", "matched_value", "public"),
        }
        # Both chunk lookup and ranking explicitly use INDEXED BY chunks_scope.
        if not any(row[1] == "chunks_scope" and not row[4]
                   for row in db.execute(f"PRAGMA {schema}.index_list(chunks)")):
            raise ValueError("missing chunks_scope index")
    tables = {r[0] for r in db.execute(f"SELECT name FROM {schema}.sqlite_schema WHERE type='table'")}
    if not required.keys() <= tables:
        raise ValueError("incomplete serving projection")
    for table, expected in required.items():
        if tuple(r[1] for r in db.execute(f"PRAGMA {schema}.table_info({table})")) != expected:
            raise ValueError(f"invalid projection columns for {table}")
