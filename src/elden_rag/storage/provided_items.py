"""Check the exact acquisition endpoints behind already visible vanilla map routes."""
from __future__ import annotations

from collections import defaultdict
from dataclasses import dataclass
import json
import re
import sqlite3
from threading import Lock
from typing import Literal

from elden_rag.domain.p0 import SourceRef
from elden_rag.storage.detail_repository import DetailReadOnlyRepository
from elden_rag.storage.map_routes import acquisition_evidence, vanilla_routes_available


ProvidedMethod = Literal["merchant", "enemy_drop", "boss_reward"]
PROVIDER_TYPES: dict[ProvidedMethod, frozenset[str]] = {
    "merchant": frozenset({"npc", "character", "creature"}),
    "enemy_drop": frozenset({"creature", "boss"}),
    "boss_reward": frozenset({"boss"}),
}
_SOURCES = (
    "local_regulation", "p10_local_original_game", "local_original_game", "local_game_zh_text",
    "local_game_en_text", "p10_archipelago_vanilla_tables", "er_archipelago_locations",
)


def vanilla_provided_items_available(repo: DetailReadOnlyRepository) -> bool:
    return bool(
        vanilla_routes_available(repo) and not getattr(repo, "_closed", False)
        and getattr(repo, "verified_database_identity", None) is not None
    )


@dataclass(frozen=True, slots=True)
class ProvidedBinding:
    member_id: str
    item_type: str
    source_member_id: str
    source_type: str
    method: ProvidedMethod


def _sources(db: sqlite3.Connection, build: str) -> set[SourceRef]:
    registered = set()
    for row in db.execute("""
        SELECT source_id,kind,path,revision,captured_at,game_version,license,usage_restrictions
        FROM sources WHERE build_id=? AND kind='fact' AND dataset IS NULL
          AND source_id IN (SELECT value FROM json_each(?))
    """, (build, json.dumps(_SOURCES))):
        try:
            registered.add(SourceRef.model_validate(dict(row)))
        except ValueError:
            continue
    return registered


def _supported(raw: str, registered: set[SourceRef]) -> bool:
    try:
        refs = json.loads(raw)
        return acquisition_evidence({"source_refs": refs}) and all(
            SourceRef.model_validate(ref) in registered for ref in refs
        )
    except (TypeError, ValueError):
        return False


def _owners(db: sqlite3.Connection, build: str, registered: set[SourceRef]) -> dict[str, str]:
    # This rechecks the NPC parameter mapping used by ingest.player_acquisition.
    # Neither the item lot nor the item's name can add an owner to an acquisition.
    candidates = defaultdict(set)
    for actor, raw_ids, raw_refs in db.execute("""
        SELECT creature_entity_id,npc_param_ids_json,source_refs_json
        FROM creature_drop_relations WHERE build_id=? AND relation='may_drop'
    """, (build,)):
        try:
            ids = json.loads(raw_ids)
        except (TypeError, ValueError):
            continue
        if not isinstance(ids, list):
            continue
        owner = actor if _supported(raw_refs, registered) else None
        for param in ids:
            if isinstance(param, str) and param.isascii() and param.isdecimal():
                candidates["npc_param:" + param].add(owner)
    return {tag: next(iter(values)) for tag, values in candidates.items() if len(values) == 1 and None not in values}


def _enemy_binding(row: sqlite3.Row, owners: dict[str, str]) -> bool:
    actor, item = row["source_entity_id"], row["entity_id"]
    if not re.fullmatch(r"enemy_drops\.tsv:[1-9][0-9]*", row["source_record_id"]):
        return False
    lot = row["local_param_row_id"]
    if not re.fullmatch(r"[0-9]+", lot):
        return False
    if not re.fullmatch(rf"p10-enemy:{re.escape(actor)}:{lot}:[1-8]:{re.escape(item)}", row["acquisition_id"]):
        return False
    try:
        tags = json.loads(row["source_tags_json"])
    except (ValueError, TypeError):
        return False
    return bool(isinstance(tags, list) and tags and all(
        isinstance(tag, str) and owners.get(tag) == actor for tag in tags
    ))


class ProviderEvidence:
    """Share the small authority tables per immutable build. Read only the candidate IDs."""

    def __init__(self) -> None:
        self._lock = Lock()
        self._identity: tuple | None = None
        self._registered: set[SourceRef] = set()
        self._owners: dict[str, str] = {}

    def bindings(self, repo: DetailReadOnlyRepository, ids: set[str]) -> dict[str, ProvidedBinding]:
        if not ids or not vanilla_provided_items_available(repo):
            return {}
        db = repo._ro_conn()
        identity = (repo, repo.build_id, repo.manifest["database_sha256"], repo.verified_database_identity)
        with self._lock:
            if self._identity != identity:
                sources = _sources(db, repo.build_id)
                owners = _owners(db, repo.build_id, sources)
                self._registered, self._owners, self._identity = sources, owners, identity
            registered, owners = self._registered, self._owners
        matches = {}
        for row in db.execute("""
            SELECT a.acquisition_id,a.acquisition_type,a.entity_id,a.source_entity_id,
                   a.source_refs_json,a.source_tags_json,a.local_param_row_id,a.source_record_id,
                   i.entity_type AS item_type,i.subcategory,p.entity_type AS source_type
            FROM acquisitions a
            JOIN entities i ON i.build_id=a.build_id AND i.entity_id=a.entity_id
            JOIN entities p ON p.build_id=a.build_id AND p.entity_id=a.source_entity_id
            WHERE a.build_id=? AND a.acquisition_id IN (SELECT value FROM json_each(?))
              AND a.acquisition_type IN ('merchant','enemy_drop','boss_reward')
              AND a.verification_status IN ('pending_region','verified_item_id_with_derived_region')
              AND length(trim(a.local_param_row_id))>0 AND length(trim(a.source_record_id))>0
        """, (repo.build_id, json.dumps(sorted(ids)))):
            method, aid = row["acquisition_type"], row["acquisition_id"]
            if row["source_type"] not in PROVIDER_TYPES[method] or not _supported(row["source_refs_json"], registered):
                continue
            enemy_row = aid.startswith("p10-enemy:") or row["source_record_id"].startswith("enemy_drops.tsv:")
            if enemy_row and (method != "enemy_drop" or not _enemy_binding(row, owners)):
                continue
            item_type = row["item_type"]
            if item_type == "weapon" and row["subcategory"] in ("arrow", "bolt"):
                item_type = "ammo"
            matches[aid] = ProvidedBinding(
                row["entity_id"], item_type, row["source_entity_id"], row["source_type"], method,
            )
        return matches
