"""Join a visible acquisition to its same-edition grace references, never to a target point."""
from __future__ import annotations

from collections import Counter, defaultdict
from collections.abc import Callable
from dataclasses import dataclass
import json
import re
import sqlite3
from typing import Literal

from elden_rag.storage.detail_repository import DetailReadOnlyRepository
from elden_rag.storage.map_grace_snapshot import (
    _DIR, _LANGUAGES, _LOT_SOURCE, _REVISION, _WARP, _SourceDigests, _digest, _registered, measured_references,
)
from elden_rag.storage.map_routes import _local_record, acquisition_evidence, vanilla_routes_available


# Only the exact serialized output of measured_grace_locations / placement_grace_reference.
# Names can themselves contain Chinese quotation marks.
_DISTANCE = re.compile(r"距赐福“([^；;\r\n]{1,160})”约 (0|[1-9][0-9]{0,5}) 米（直线位置参考）")
_UNSAFE = re.compile(r"(?:[/\\<>]|://|(?:token|password|secret|api[_-]?key)\s*[:=])", re.I)
_METHODS = {
    "p10-event": {"chest", "pickup", "enemy_drop"},
    "p10-placement": {"enemy_drop", "unknown", "pickup", "chest"},
    "p10-enemy": {"enemy_drop"},
    "p10-local": {"pickup", "chest", "enemy_drop"},
}


@dataclass(frozen=True, slots=True)
class GraceName:
    entity_id: str | None
    name: str
    name_en: str | None


@dataclass(frozen=True, slots=True)
class GraceEvidence(GraceName):
    source: Literal["nearest_grace", "recorded_location"]
    distances_m: tuple[int, ...]


def _label(value: object) -> bool:
    return bool(isinstance(value, str) and 0 < len(value) <= 160 and value.strip() == value
                and value.isprintable() and not _UNSAFE.search(value))


def _warps(
    db: sqlite3.Connection, build: str, visible_place: Callable[[str], str | None],
) -> tuple[dict[str, GraceName], dict[str, list[GraceName | None]]]:
    """Keep actual Place members. Two warp rows may be merged into one catalog article."""
    candidates = []
    occurrences = Counter()
    for record in db.execute("""
        SELECT s.entity_key,s.authoritative_id,s.name_en,s.payload_json,s.source_refs_json,
               s.content_hash,s.visibility,e.entity_id,e.name_zh,e.name_en,e.source_refs_json
        FROM structured_entities s LEFT JOIN entities e
          ON s.build_id=e.build_id AND e.entity_type='location'
         AND e.entity_id='er:place:' || json_extract(s.payload_json,'$.text_id')
        WHERE s.build_id=? AND s.entity_kind='grace'
    """, (build,)):
        key, rid, label, raw, refs, content_hash, visibility, member, zh, en, texts = record
        payload = json.loads(raw)
        indices = tuple((field, payload.get(field)) for field in ("event_flag_id", "bonfire_entity_id", "text_id"))
        occurrences.update(indices)
        sources = json.loads(refs)
        ref = sources[0] if isinstance(sources, list) and len(sources) == 1 else None
        original = dict(entity_key=key, entity_kind="grace", authoritative_id=rid, name_en=label, payload=payload)
        article_label = visible_place(member) if member else None
        approved = (
            visibility == "local_only" and key == f"er:grace:{rid}" and content_hash == _digest(original)
            and all(type(value) is int and value > 0 for _, value in indices)
            and payload.get("is_warp_destination") is True and payload.get("disabled") is False
            and isinstance(ref, dict) and _local_record(ref) and ref.get("source_id") == "local_regulation"
            and ref.get("game_version") == "1.17.1" and ref.get("revision") == _WARP
            and ref.get("visibility") == "local_only" and ref.get("table") == "BonfireWarpParam"
            and ref.get("record_id") == rid
            and article_label and _label(zh) and _label(en) and {_digest(r) for r in json.loads(texts)} == _LANGUAGES
        )
        # A member may have an explicit area qualifier added after the distance was recorded.
        labels = {zh}
        if article_label and zh and zh.startswith(article_label + "（") and zh.endswith("）"):
            labels.add(article_label)
        candidates.append((GraceName(member, zh, en), labels, indices, approved))
    by_member: dict[str, GraceName] = {}
    by_text: dict[str, list[GraceName | None]] = defaultdict(list)
    for place, labels, indices, approved in candidates:
        valid = approved and all(occurrences[index] == 1 for index in indices)
        if valid and place.entity_id:
            by_member[place.entity_id] = place
        # Count unavailable homonyms as well, so removing one never promotes the other.
        for name in labels:
            if _label(name):
                by_text[name].append(place if valid else None)
    return by_member, by_text


def _recorded(row: dict, registered: set[str], source_keys: _SourceDigests) -> dict[str, set[int]]:
    """Only reverse the original persisted measurement, not a translated hint or a place name."""
    raw = row.get("location")
    key = row["acquisition_id"]
    family = key.partition(":")[0]
    if (not raw or len(raw) > 4096 or row.get("acquisition_type") not in _METHODS.get(family, ())
            or not key.endswith(":" + row["entity_id"]) or row.get("verification_status") != "pending_region"):
        return {}
    refs = row["source_refs"]
    keys = source_keys(refs)
    if not keys <= registered or not _LANGUAGES <= keys or _LOT_SOURCE not in keys:
        return {}
    tables = {ref["path"] for ref in refs if ref["source_id"] == "p10_archipelago_vanilla_tables"
              and ref.get("revision") == _REVISION}
    positioned = any(ref["source_id"] == "p10_local_original_game" for ref in refs)
    nearest = _DIR + "nearest_grace.tsv" in tables and _DIR + "flag_lots.tsv" in tables
    merchant = _DIR + "merchant_shops.tsv" in tables and row["acquisition_type"] == "enemy_drop"
    if _DIR + "item_grace_coords.tsv" not in tables or not (positioned or nearest or merchant):
        return {}
    references: dict[str, set[int]] = defaultdict(set)
    for token in raw.split("；"):
        match = _DISTANCE.fullmatch(token)
        if not match or not _label(match[1]):
            return {}
        references[match[1]].add(int(match[2]))
    return references


def _resolve(row: dict, registered: set[str], by_member: dict[str, GraceName],
             by_text: dict[str, list[GraceName | None]], measured: tuple[str, int] | None,
             source_keys: _SourceDigests) -> tuple[GraceEvidence, ...]:
    recorded = _recorded(row, registered, source_keys)
    if measured:
        member, meters = measured
        place = by_member.get(member)
        if not recorded and str(row.get("location") or "").startswith("距赐福"):
            return ()
        if place and (not recorded or (len(recorded) == 1 and any(
            place in by_text.get(name, ()) and values == {meters} for name, values in recorded.items()
        ))):
            return (GraceEvidence(member, place.name, place.name_en, "nearest_grace", (meters,)),)
    grouped: dict[GraceName, set[int]] = defaultdict(set)
    for name, distances in recorded.items():
        choices = by_text.get(name, ())
        if not choices or not any(choices):
            continue
        if len(choices) == 1 and choices[0] is not None:
            place = choices[0]
        else:
            english = {choice.name_en for choice in choices if choice}
            place = GraceName(None, name, next(iter(english)) if len(english) == 1 else None)
        grouped[place].update(distances)
    return tuple(sorted((
        GraceEvidence(place.entity_id, place.name, place.name_en, "recorded_location", tuple(sorted(distances)))
        for place, distances in grouped.items()
    ), key=lambda ref: (ref.distances_m[0], ref.name, ref.entity_id or "")))


def grace_evidence(repo: DetailReadOnlyRepository, rows: list[dict],
                   visible_place: Callable[[str], str | None]) -> dict[str, tuple[GraceEvidence, ...]]:
    if (not rows or not vanilla_routes_available(repo) or getattr(repo, "verified_database_identity", None) is None
            or not all(_local_record(record) for record in (
                repo.manifest, repo.manifest["options"], repo.manifest["options"]["entry_content"],
            ))):
        return {}
    db = repo._ro_conn()
    try:
        registered = _registered(db, repo.build_id)
        if not registered:
            return {}
        by_member, by_text = _warps(db, repo.build_id, visible_place)
        measured = measured_references(repo, rows)
        source_keys = _SourceDigests()
        found = {}
        for row in rows:
            if row.get("build_id") != repo.build_id or not acquisition_evidence(row):
                continue
            key = row["acquisition_id"]
            refs = _resolve(row, registered, by_member, by_text, measured.get(key), source_keys)
            if refs:
                found[key] = refs
        return found
    except (AttributeError, IndexError, KeyError, TypeError, ValueError, sqlite3.Error):
        # Optional grace data must never suppress the underlying visible acquisition.
        return {}
