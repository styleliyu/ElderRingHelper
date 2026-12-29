"""Fast, index-guided read-only relation, chunk, and remembrance lookups.

All helpers avoid forcing SQLite to materialize overlay UNION ALL views (such
as ``entities`` or ``chunks``) during joins by narrowing relation/link keys
first and then hydrating target rows via bounded primary-key batches.  Every
function uses the repository's thread-local read-only connection ``_ro_conn()``
when available so multi-threaded detail requests do not contend on one cursor.
"""

from __future__ import annotations

import json
from dataclasses import dataclass
from pathlib import Path
import sqlite3
from typing import Any


def _sqlite_ascii_lower(value: str) -> str:
    """Match SQLite's built-in ASCII-only ``lower()`` semantics."""

    return "".join(ch.lower() if "A" <= ch <= "Z" else ch for ch in value)


def _conn(repository: Any) -> sqlite3.Connection:
    ro = getattr(repository, "_ro_conn", None)
    if callable(ro):
        return ro()
    return repository._connection


def _has_index(conn: sqlite3.Connection, index_name: str, *, schema: str = "main") -> bool:
    row = conn.execute(
        f"SELECT 1 FROM {schema}.sqlite_master WHERE type = 'index' AND name = ?",
        (index_name,),
    ).fetchone()
    return row is not None


def _decode_overlay_desc(value: Any) -> Any:
    if isinstance(value, str) and value.startswith('{"_ov_desc":1,'):
        from elden_rag.storage.overlay import decode_overlay_description

        return decode_overlay_description(value)
    return value


@dataclass(frozen=True, slots=True)
class RemembranceOffers:
    excluded: frozenset[str]
    offered: frozenset[tuple[str, str | None]]


def _current_original(repository: Any) -> bool:
    if (getattr(repository, "verified_database_identity", None) is None or repository.public_only
            or repository.is_mod_guide or getattr(repository, "_overlay_mode", False)):
        return False
    try:
        release = Path(__file__).resolve().parents[3] / "config/rag/catalog-release.json"
        pins = json.loads(release.read_bytes())["player-v5"]["eldenring"]
        manifest = repository.manifest
        identity = [repository.build_id, manifest["database_sha256"]]
        if identity == pins["rag"]:
            return True
        if identity != pins["detail"]:
            return False
        baseline = manifest["rag_baseline"]
        return ([baseline["build_id"], baseline["database_sha256"]] == pins["rag"]
                and manifest["options"]["detail_game_version"] == "1.17.1")
    except (OSError, ValueError, KeyError, TypeError, AttributeError):
        return False


def remembrance_offers(repository: Any) -> RemembranceOffers | None:
    """Correct only the pinned original. Other worlds reuse the same shop row IDs."""
    if not _current_original(repository):
        return None
    from elden_rag.storage.topic_remembrances import is_remembrance_exchange

    excluded, offered = set(), set()
    for row in _conn(repository).execute(
        "SELECT * FROM acquisitions WHERE build_id=? AND acquisition_type='remembrance_exchange'",
        (repository.build_id,),
    ):
        record = repository._decode_row("acquisitions", row)
        if is_remembrance_exchange(record):
            offered.add((record["entity_id"], record.get("region")))
        else:
            excluded.add(record["acquisition_id"])
    return RemembranceOffers(frozenset(excluded), frozenset(offered))


def build_remembrance_reward_index(repository: Any) -> dict[str, tuple[dict[str, Any], ...]]:
    """Build a compact reverse map ``material_entity_id -> acquisitions`` once.

    Each dataset only holds ~5–60 ``remembrance_exchange`` rows; indexing them
    once eliminates a full ``acquisitions`` scan + ``json_each`` on every entry
    detail request while preserving multi-material, deduplication, and
    ``(entity_id, acquisition_id)`` ordering semantics.
    """

    conn = _conn(repository)
    rows = conn.execute(
        "SELECT * FROM acquisitions WHERE build_id = ? AND acquisition_type = 'remembrance_exchange'",
        (repository.build_id,),
    ).fetchall()
    excluded = getattr(repository, "excluded_acquisition_ids", ())
    by_material: dict[str, dict[str, dict[str, Any]]] = {}
    for raw_row in rows:
        decoded = repository._decode_row("acquisitions", raw_row)
        if decoded.get("acquisition_id") in excluded:
            continue
        reqs = decoded.get("requirements") or []
        if not isinstance(reqs, list):
            continue
        acq_id = str(decoded.get("acquisition_id") or "")
        for req in reqs:
            if not isinstance(req, dict):
                continue
            mat_id = req.get("entity_id")
            if mat_id is None or mat_id == "":
                continue
            bucket = by_material.setdefault(str(mat_id), {})
            if acq_id not in bucket:
                bucket[acq_id] = decoded
    return {
        mat_id: tuple(
            sorted(
                items.values(),
                key=lambda item: (str(item.get("entity_id") or ""), str(item.get("acquisition_id") or "")),
            )
        )
        for mat_id, items in by_material.items()
    }


def _hydrate_skill_relation_rows(
    repository: Any,
    raw_rows: list[sqlite3.Row],
    *,
    target_column: str,
    sort_by_primary: bool,
    modern: bool,
) -> tuple[dict[str, Any], ...]:
    if not raw_rows:
        return ()
    target_ids = tuple(dict.fromkeys(str(row[target_column]) for row in raw_rows if row[target_column]))
    entities = repository.get_entities_many(target_ids)
    hydrated: list[tuple[tuple[Any, ...], dict[str, Any]]] = []
    for row in raw_rows:
        target_id = str(row[target_column])
        entity = entities.get(target_id)
        if entity is None:
            continue
        value = dict(row)
        value["game_id"] = entity.get("game_id")
        value["entity_type"] = entity.get("entity_type")
        value["subcategory"] = entity.get("subcategory")
        value["name_zh"] = entity.get("name_zh")
        value["name_en"] = entity.get("name_en")
        value["description"] = _decode_overlay_desc(entity.get("description"))
        value["is_dlc"] = bool(entity.get("is_dlc"))
        value["source_refs"] = json.loads(value.pop("source_refs_json"))
        value["gem_entity_ids"] = json.loads(value.pop("gem_entity_ids_json", "[]"))
        value["entity_source_refs"] = list(entity.get("source_refs") or [])
        value["is_primary"] = bool(value["is_primary"])
        value["slot_role"] = value.get("slot_role", "default_active")
        value["is_default"] = bool(value.get("is_default", value["is_primary"]))
        value["is_replaceable"] = bool(value.get("is_replaceable", False))
        value["compatibility_category"] = value.get("compatibility_category")
        value["resolution_status"] = value.get("resolution_status", "unresolved")

        name_norm = entity.get("name_zh_normalized")
        name_sort = (0, "") if name_norm is None else (1, str(name_norm))
        if sort_by_primary:
            if modern:
                slot_val = value.get("slot_role")
                slot_sort = (0, "") if slot_val is None else (1, str(slot_val))
                sort_key: tuple[Any, ...] = (
                    0 if value["is_primary"] else 1,
                    slot_sort,
                    name_sort,
                    str(value["skill_entity_id"]),
                )
            else:
                sort_key = (0 if value["is_primary"] else 1, str(value["skill_entity_id"]))
        else:
            sort_key = (name_sort, str(entity.get("entity_id") or target_id))
        hydrated.append((sort_key, value))
    hydrated.sort(key=lambda item: item[0])
    return tuple(item[1] for item in hydrated)


def skills_for_weapon_fast(repository: Any, entity_id: str) -> tuple[dict[str, Any], ...]:
    """Read weapon->skill bindings without joining the full ``entities`` view."""

    if not repository._table_exists("weapon_skill_relations"):
        return ()
    modern = repository._column_exists("weapon_skill_relations", "slot_role")
    conn = _conn(repository)
    rows = conn.execute(
        "SELECT * FROM weapon_skill_relations WHERE build_id = ? AND weapon_entity_id = ?",
        (repository.build_id, entity_id),
    ).fetchall()
    return _hydrate_skill_relation_rows(
        repository,
        rows,
        target_column="skill_entity_id",
        sort_by_primary=True,
        modern=modern,
    )


def weapons_for_skill_fast(repository: Any, entity_id: str) -> tuple[dict[str, Any], ...]:
    """Read skill->weapon bindings without joining the full ``entities`` view."""

    if not repository._table_exists("weapon_skill_relations"):
        return ()
    modern = repository._column_exists("weapon_skill_relations", "slot_role")
    active_filter = "AND slot_role = 'default_active'" if modern else ""
    members = repository.article_member_ids(entity_id)
    if not members:
        return ()
    placeholders = ",".join("?" for _ in members)
    conn = _conn(repository)
    rows = conn.execute(
        f"SELECT * FROM weapon_skill_relations "
        f"WHERE build_id = ? AND skill_entity_id IN ({placeholders}) {active_filter}",
        (repository.build_id, *members),
    ).fetchall()
    return _hydrate_skill_relation_rows(
        repository,
        rows,
        target_column="weapon_entity_id",
        sort_by_primary=False,
        modern=modern,
    )


def _hydrate_drop_relation_rows(
    repository: Any,
    raw_rows: list[sqlite3.Row],
    *,
    target_column: str,
    limit: int,
) -> tuple[dict[str, Any], ...]:
    if not raw_rows:
        return ()
    target_ids = tuple(dict.fromkeys(str(row[target_column]) for row in raw_rows if row[target_column]))
    entities = repository.get_entities_many(target_ids)
    hydrated: list[tuple[tuple[Any, ...], dict[str, Any]]] = []
    for row in raw_rows:
        target_id = str(row[target_column])
        entity = entities.get(target_id)
        if entity is None:
            continue
        value = dict(row)
        value["game_id"] = entity.get("game_id")
        value["entity_type"] = entity.get("entity_type")
        value["subcategory"] = entity.get("subcategory")
        value["name_zh"] = entity.get("name_zh")
        value["name_en"] = entity.get("name_en")
        value["is_dlc"] = bool(entity.get("is_dlc"))
        for column in ("npc_param_ids_json", "item_lot_ids_json", "source_refs_json"):
            value[column.removesuffix("_json")] = json.loads(value.pop(column))
        value["entity_source_refs"] = list(entity.get("source_refs") or [])
        name_norm = entity.get("name_zh_normalized")
        name_sort = (0, "") if name_norm is None else (1, str(name_norm))
        hydrated.append(((name_sort, str(entity.get("entity_id") or target_id)), value))
    hydrated.sort(key=lambda item: item[0])
    return tuple(item[1] for item in hydrated[:limit])


def drops_for_creature_fast(
    repository: Any, creature_entity_id: str, *, limit: int = 100
) -> tuple[dict[str, Any], ...]:
    if not repository._table_exists("creature_drop_relations"):
        return ()
    conn = _conn(repository)
    rows = conn.execute(
        "SELECT * FROM creature_drop_relations WHERE build_id = ? AND creature_entity_id = ?",
        (repository.build_id, creature_entity_id),
    ).fetchall()
    return _hydrate_drop_relation_rows(repository, rows, target_column="item_entity_id", limit=limit)


def creatures_for_drop_fast(
    repository: Any, item_entity_id: str, *, limit: int = 100
) -> tuple[dict[str, Any], ...]:
    if not repository._table_exists("creature_drop_relations"):
        return ()
    conn = _conn(repository)
    rows = conn.execute(
        "SELECT * FROM creature_drop_relations WHERE build_id = ? AND item_entity_id = ?",
        (repository.build_id, item_entity_id),
    ).fetchall()
    return _hydrate_drop_relation_rows(repository, rows, target_column="creature_entity_id", limit=limit)


def _chunk_ids_for_entity(repository: Any, conn: sqlite3.Connection, entity_id: str) -> list[str]:
    if getattr(repository, "_overlay_mode", False):
        base_bid = str((repository._overlay_base_info or {}).get("build_id") or "")
        # Hit idx_ov_chunks_inh_ent directly instead of letting SQLite scan
        # base.chunk_entities inside the UNION ALL chunk_entities view.
        inh_rows = conn.execute(
            "SELECT ic.chunk_id, ic.base_chunk_id "
            "FROM main.ov_chunks_inherited AS ic "
            "WHERE ic.entity_id = ?",
            (entity_id,),
        ).fetchall()
        chunk_ids: list[str] = []
        if inh_rows:
            base_cids = tuple(dict.fromkeys(str(r[1]) for r in inh_rows if r[1]))
            present: dict[str, int] = {}
            for batch in repository._batches(base_cids):
                ph = ",".join("?" for _ in batch)
                for row in conn.execute(
                    f"SELECT chunk_id, COUNT(*) FROM base.chunk_entities "
                    f"WHERE build_id = ? AND chunk_id IN ({ph}) GROUP BY chunk_id",
                    (base_bid, *batch),
                ):
                    present[str(row[0])] = int(row[1])
            for r in inh_rows:
                cnt = present.get(str(r[1]), 0)
                for _ in range(cnt):
                    chunk_ids.append(str(r[0]))
        local_rows = conn.execute(
            "SELECT chunk_id FROM main.ov_chunk_entities_local WHERE entity_id = ?",
            (entity_id,),
        ).fetchall()
        chunk_ids.extend(str(r[0]) for r in local_rows)
        return chunk_ids

    indexed = " INDEXED BY idx_chunk_entities_entity" if _has_index(conn, "idx_chunk_entities_entity") else ""
    rows = conn.execute(
        f"SELECT chunk_id FROM chunk_entities{indexed} WHERE build_id = ? AND entity_id = ?",
        (repository.build_id, entity_id),
    ).fetchall()
    return [str(r[0]) for r in rows]


def _chunk_title_rank(
    title: Any,
    name_zh_norm: str | None,
    name_en_norm: str | None,
) -> int:
    if title is None:
        return 2
    compact_title = _sqlite_ascii_lower(str(title).strip()).replace(" ", "")
    zh_compact = name_zh_norm.replace(" ", "") if name_zh_norm is not None else None
    en_compact = name_en_norm.replace(" ", "") if name_en_norm is not None else None
    if (zh_compact is not None and compact_title == zh_compact) or (
        en_compact is not None and compact_title == en_compact
    ):
        return 0
    if (zh_compact and zh_compact in compact_title) or (en_compact and en_compact in compact_title):
        return 1
    return 2


def chunks_for_entity_fast(
    repository: Any, entity_id: str, *, limit: int = 100
) -> tuple[dict[str, Any], ...]:
    """Two-step indexed chunk lookup matching ``chunks_for_entity`` ordering exactly."""

    entity = repository.get_entity(entity_id)
    if entity is None:
        return ()
    conn = _conn(repository)
    chunk_id_list = _chunk_ids_for_entity(repository, conn, entity_id)
    if not chunk_id_list:
        return ()

    unique_ids = tuple(dict.fromkeys(chunk_id_list))
    chunks_by_id: dict[str, dict[str, Any]] = {}
    visibility = " AND publicly_releasable = 1" if repository.public_only else ""
    for batch in repository._batches(unique_ids):
        ph = ",".join("?" for _ in batch)
        rows = conn.execute(
            f"SELECT * FROM chunks WHERE build_id = ? AND chunk_id IN ({ph}){visibility}",
            (repository.build_id, *batch),
        ).fetchall()
        for row in rows:
            decoded = repository._decode_row("chunks", row)
            chunks_by_id[str(decoded["chunk_id"])] = decoded

    name_zh_norm = entity.get("name_zh_normalized")
    name_en_norm = entity.get("name_en_normalized")
    matched: list[dict[str, Any]] = []
    for cid in chunk_id_list:
        chunk = chunks_by_id.get(cid)
        if chunk is not None:
            matched.append(chunk)
    matched.sort(
        key=lambda c: (
            _chunk_title_rank(c.get("title"), name_zh_norm, name_en_norm),
            str(c.get("chunk_id") or ""),
        )
    )
    return tuple(matched[:limit])


def entities_for_chunk_fast(
    repository: Any, chunk_id: str, *, limit: int = 12
) -> tuple[dict[str, Any], ...]:
    return entities_for_chunks_fast(repository, (chunk_id,), limit=limit)[chunk_id]


def entities_for_chunks_fast(
    repository: Any, chunk_ids: tuple[str, ...], *, limit: int = 12
) -> dict[str, tuple[dict[str, Any], ...]]:
    """Resolve shared entities once and apply each chunk's limit after visibility checks."""

    conn = _conn(repository)
    links: dict[str, list[str]] = {key: [] for key in chunk_ids}
    for batch in repository._batches(chunk_ids):
        slots = ",".join("?" for _ in batch)
        rows = conn.execute(
            f"SELECT chunk_id, entity_id FROM chunk_entities WHERE build_id = ? AND chunk_id IN ({slots}) "
            "ORDER BY chunk_id, entity_id",
            (repository.build_id, *batch),
        )
        for chunk_id, entity_id in rows:
            links[chunk_id].append(entity_id)
    unique_ids = tuple(dict.fromkeys(key for group in links.values() for key in group))
    entities: dict[str, dict[str, Any]] = {}
    for batch in repository._batches(unique_ids):
        for key, raw in repository.get_entities_many(batch).items():
            if (entity := repository._redact_entity(raw)) is not None:
                entities[key] = entity
    return {
        chunk_id: tuple(entities[key] for key in keys if key in entities)[:limit]
        for chunk_id, keys in links.items()
    }


def same_named_entity_ids_fast(repository: Any, entity_id: str) -> tuple[str, ...]:
    """Use normalized-name indexes before exact equality filtering."""

    entity = repository.get_entity(entity_id)
    if repository.public_only or not entity or entity.get("entity_type") not in {"weapon", "shield"}:
        return ()
    has_zh = bool(entity.get("name_zh"))
    name = entity.get("name_zh") if has_zh else entity.get("name_en")
    if not name:
        return ()
    etype = str(entity["entity_type"])
    norm_col = "name_zh_normalized" if has_zh else "name_en_normalized"
    raw_col = "name_zh" if has_zh else "name_en"
    norm_val = entity.get(norm_col)
    conn = _conn(repository)

    if getattr(repository, "_overlay_mode", False) and norm_val is not None:
        base_bid = str((repository._overlay_base_info or {}).get("build_id") or "")
        candidate_ids: set[str] = set()
        for r in conn.execute(
            f"SELECT entity_id FROM main.ov_entity_local WHERE {norm_col} = ?",
            (norm_val,),
        ):
            candidate_ids.add(str(r[0]))
        base_eids = [
            str(r[0])
            for r in conn.execute(
                f"SELECT entity_id FROM base.entities WHERE build_id = ? AND {norm_col} = ?",
                (base_bid, norm_val),
            )
        ]
        if base_eids:
            for batch in repository._batches(tuple(base_eids)):
                ph = ",".join("?" for _ in batch)
                for r in conn.execute(
                    f"SELECT entity_id FROM main.ov_members "
                    f"WHERE base_entity_id IN ({ph}) AND storage_mode IN ('inherited_full', 'field_override')",
                    batch,
                ):
                    candidate_ids.add(str(r[0]))
        # Include any field_override entity whose patched name was overridden.
        if repository._table_exists("ov_entity_field_overrides"):
            for r in conn.execute(
                "SELECT entity_id FROM main.ov_entity_field_overrides WHERE field_name = ? AND op = 'set'",
                (raw_col,),
            ):
                candidate_ids.add(str(r[0]))
        if not candidate_ids:
            return ()
        hydrated = repository.get_entities_many(tuple(sorted(candidate_ids)))
        matched = sorted(
            eid
            for eid, ent in hydrated.items()
            if ent.get("entity_type") == etype and ent.get(raw_col) == name
        )
        return tuple(matched[:50])

    if norm_val is not None:
        idx_name = "idx_entities_name_zh" if has_zh else "idx_entities_name_en"
        indexed = f" INDEXED BY {idx_name}" if _has_index(conn, idx_name) else ""
        rows = conn.execute(
            f"SELECT entity_id FROM entities{indexed} "
            f"WHERE build_id = ? AND {norm_col} = ? AND entity_type = ? AND {raw_col} = ? "
            f"ORDER BY entity_id LIMIT 50",
            (repository.build_id, norm_val, etype, name),
        ).fetchall()
        return tuple(str(r[0]) for r in rows)

    rows = conn.execute(
        f"SELECT entity_id FROM entities "
        f"WHERE build_id = ? AND entity_type = ? AND {raw_col} = ? ORDER BY entity_id LIMIT 50",
        (repository.build_id, etype, name),
    ).fetchall()
    return tuple(str(r[0]) for r in rows)


__all__ = [
    "build_remembrance_reward_index",
    "chunks_for_entity_fast",
    "creatures_for_drop_fast",
    "drops_for_creature_fast",
    "entities_for_chunk_fast",
    "entities_for_chunks_fast",
    "same_named_entity_ids_fast",
    "skills_for_weapon_fast",
    "weapons_for_skill_fast",
]
