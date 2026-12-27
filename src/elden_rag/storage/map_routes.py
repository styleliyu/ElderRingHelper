"""Read the selected vanilla build's route evidence without loading map crops or raw positions."""
from __future__ import annotations

from collections import defaultdict
from collections.abc import Callable, Iterator, Mapping
from dataclasses import dataclass
import json
import re
import sqlite3
from typing import Any, Literal
from unicodedata import normalize

from elden_rag.storage.detail_repository import DetailReadOnlyRepository
from elden_rag.storage.local_repairs import active_repairs


_VERSION = "1.17.1"
_BUILD = "exe 2.7.1.0; Steam build 25080141"
_PRIMARY = {"local_regulation", "p10_local_original_game", "local_original_game", "detail_recipes"}
_LOCAL = _PRIMARY | {"local_game_en_text", "local_game_zh_text", "detail_recipe_edges", "detail_recipe_ammo_candidates"}
_SUPPORTING = {"p10_archipelago_vanilla_tables", "er_archipelago_locations"}
_GEOGRAPHY = {"local_original_game_geography", "vanilla_verified_marker"}


def vanilla_routes_available(repo: DetailReadOnlyRepository) -> bool:
    options = repo.manifest.get("options")
    content = options.get("entry_content") if isinstance(options, Mapping) else None
    return bool(
        not repo.public_only and not repo.is_mod_guide and not getattr(repo, "_overlay_mode", False)
        and repo.manifest.get("overlay_base") is None and isinstance(content, Mapping)
        and options.get("detail_game_version") == _VERSION and content.get("version") == "entry-content-build-v1"
        and isinstance(content.get("enrichments"), str) and re.fullmatch(r"[0-9a-f]{64}", content["enrichments"])
        and callable(getattr(repo, "iter_acquisitions", None))
        and callable(getattr(repo, "_ro_conn", None))
    )


def route_acquisitions(repo: DetailReadOnlyRepository) -> Iterator[dict[str, Any]]:
    """Project registered substitutions before discarding any unmatched old identities."""
    repairs = active_repairs(repo)
    if repairs is None:
        yield from _route_rows(repo)
        return
    for row in _route_rows(repo):
        projected = repairs.project(row)
        if projected.get("acquisition_id") not in repairs.excluded:
            yield projected


def _route_rows(repo: DetailReadOnlyRepository) -> Iterator[dict[str, Any]]:
    """Read possible vanilla clues in repository order, decoding each JSON column group once per scan.

    The projection only reads the nested fields. Custom repositories retain their own iterators.
    """
    if (getattr(repo.iter_acquisitions, "__func__", None) is not DetailReadOnlyRepository.iter_acquisitions
            or getattr(repo, "_overlay_mode", False)):
        yield from repo.iter_acquisitions()
        return
    records = repo._ro_conn().execute("""
        SELECT * FROM acquisitions WHERE build_id=? AND (
            region IS NOT NULL OR location IS NOT NULL OR source_entity_id IS NOT NULL OR earliest_stage IS NOT NULL
            OR requirements_json IS NOT NULL OR prerequisites_json IS NOT NULL
            OR acquisition_type IN ('crafting', 'starting_equipment')
        ) ORDER BY rowid
    """, (repo.build_id,))
    decode = acquisition_decoder(repo, records)
    for record in records:
        yield decode(record)


def acquisition_decoder(
    repo: DetailReadOnlyRepository, records: sqlite3.Cursor,
) -> Callable[[sqlite3.Row], dict[str, Any]]:
    """Give each independent database scan its own immutable-input cache."""
    names = tuple(col[0] for col in records.description)
    fields = tuple(repo._JSON_COLUMNS["acquisitions"])
    decoded: dict[tuple, dict] = {}

    def decode(record: sqlite3.Row) -> dict[str, Any]:
        row = dict(zip(names, record))
        raw = tuple(row.pop(field) for field in fields)
        if raw not in decoded:
            decoded[raw] = repo._decode_row("acquisitions", dict(zip(fields, raw)))
        row.update(decoded[raw])
        return row

    return decode


class RouteNames:
    """Bulk bilingual lookup for labels only. An exact spelling never creates a location edge."""

    def __init__(self, repo: DetailReadOnlyRepository, article_for_member: Callable[[str], str | None]) -> None:
        # Only merge rows already bound to the same article, type AND translation. Keep
        # ambiguous translations and unrelated homonyms separate for the detail resolver.
        candidates = defaultdict(dict)
        db = repo._ro_conn()
        for eid, kind, zh, zh_key, en_key in db.execute("""
            SELECT entity_id, entity_type, name_zh, name_zh_normalized, name_en_normalized
            FROM entities WHERE build_id=? ORDER BY entity_id
        """, (repo.build_id,)):
            identity = (article_for_member(eid) or eid, kind, zh)
            for key in {zh_key, en_key}:
                if key:
                    candidates[key][identity] = {"name_zh": zh, "entity_type": kind}
        self._names = {key: list(rows.values()) for key, rows in candidates.items()}
        self._actors: dict[str, set[tuple[str, str]]] = defaultdict(set)
        if db.execute("SELECT 1 FROM sqlite_master WHERE type='table' AND name='aliases'").fetchone():
            for eid, key, zh in db.execute("""
                SELECT a.entity_id, a.normalized_alias, e.name_zh
                FROM aliases a JOIN entities e ON a.build_id=e.build_id AND a.entity_id=e.entity_id
                WHERE a.build_id=? AND a.alias_type IN ('alias', 'evidence_alias')
                  AND e.entity_type IN ('character','npc')
                GROUP BY a.entity_id, a.normalized_alias, e.name_zh HAVING count(DISTINCT a.alias_type)=2
            """, (repo.build_id,)):
                article = article_for_member(eid)
                if article and key and zh:
                    self._actors[key].add((article, zh))

    @staticmethod
    def _key(name: str) -> str:
        return " ".join(normalize("NFKC", name).casefold().split())

    def find_entities_by_name(self, name: str, *, limit: int) -> list[dict[str, str | None]]:
        return self._names.get(self._key(name), [])[:limit]

    def unique_label(self, name: str, kind: str) -> str | None:
        matches = [row for row in self._names.get(self._key(name), ()) if row["entity_type"] == kind]
        return matches[0]["name_zh"] if len(matches) == 1 else None

    def kinds(self, name: str) -> set[str]:
        return {row["entity_type"] for row in self._names.get(self._key(name), ())}

    def actor_label(self, name: str) -> str | None:
        key = self._key(name)
        matches = self._actors.get(key, set())
        return next(iter(matches))[1] if len(matches) == 1 and key not in self._names else None


@dataclass(frozen=True, slots=True)
class PlaceEvidence:
    member: str
    place: str
    relation: Literal["location", "region"]
    method: Literal["chest", "pickup", "unknown"]


def _local_record(record: dict[str, Any]) -> bool:
    uses = record.get("uses")
    return bool(
        record.get("reviewed", True) is True and record.get("revoked", False) is False
        and record.get("withdrawn", False) is False
        and ("uses" not in record or isinstance(uses, list) and "local" in uses
             and all(isinstance(value, str) for value in uses))
        and record.get("dataset") in (None, "eldenring") and record.get("dataset_id") in (None, "eldenring")
        and record.get("game_version") in (None, _VERSION, _BUILD)
    )


def _local_source(ref: Any) -> bool:
    if not isinstance(ref, dict) or not _local_record(ref):
        return False
    license_text, usage = ref.get("license"), ref.get("usage_restrictions")
    return bool(
        ref.get("kind") == "fact" and isinstance(ref.get("source_id"), str)
        and isinstance(license_text, str) and license_text.strip() and isinstance(usage, str) and usage.strip()
    )


def acquisition_evidence(row: dict[str, Any]) -> bool:
    """Only recognize local fact families from the pinned build. A guide cannot attest a route."""
    refs = row.get("source_refs")
    return bool(_local_record(row) and isinstance(refs, (tuple, list)) and refs and all(
        _local_source(ref) and (ref["source_id"] in _SUPPORTING or
                                ref["source_id"] in _LOCAL and ref.get("game_version") is not None)
        for ref in refs
    ) and any(ref["source_id"] in _PRIMARY for ref in refs))


def flat_source_key(refs: Any) -> tuple | None:
    """Keep every field of a flat source set. Nested or typed metadata uses uncached checks."""
    if (not isinstance(refs, (tuple, list)) or not refs
            or not all(isinstance(ref, dict) and all(v is None or type(v) is str for v in ref.values())
                       for ref in refs)):
        return None
    return tuple(tuple(ref.items()) for ref in refs)


def _geography_sources(refs: Any) -> bool:
    return bool(isinstance(refs, list) and refs and all(
        _local_source(ref) and ref["source_id"] in _GEOGRAPHY for ref in refs
    ) and any(ref["source_id"] == "local_original_game_geography" and ref.get("game_version") == _VERSION
              for ref in refs))


def place_evidence(repo: DetailReadOnlyRepository) -> Iterator[PlaceEvidence]:
    """Read only explicit item→place and place→region edges. Positions have no route key."""
    if not vanilla_routes_available(repo):
        return
    # Parse each large section once. Keep images and coordinates inside SQLite.
    records = repo._ro_conn().execute("""
        SELECT json_group_array(json_array(entity_id, json_extract(section_json,
            '$.kind', '$.availability', '$.context.game_version', '$.context.dataset_id',
            '$.source_refs', '$.data.links')))
        FROM entry_enrichments
        WHERE build_id=? AND kind='geography' AND visibility='local_only'
    """, (repo.build_id,)).fetchone()[0]
    for member, raw in json.loads(records):
        if raw is None:
            continue
        kind, availability, version, dataset, refs, links = raw
        if (kind != "geography" or availability not in ("available", "partial")
                or version not in (None, _VERSION) or dataset not in (None, "eldenring")
                or not isinstance(links, list) or not _geography_sources(refs)):
            continue
        for link in links:
            if (not isinstance(link, dict) or not _local_record(link) or link.get("relation") not in ("location", "region")
                    or not isinstance(link.get("entity_id"), str) or not link["entity_id"]):
                continue
            # Same explicit note prefixes as the catalog builder. No free-text classification.
            note = link["note"] if isinstance(link.get("note"), str) else ""
            method = "chest" if note.startswith("宝箱；") else "pickup" if note.startswith("场景宝物；") else "unknown"
            yield PlaceEvidence(member, link["entity_id"], link["relation"], method)
