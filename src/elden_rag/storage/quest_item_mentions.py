"""Reviewed item anchors from the four text blocks displayed on each quest step."""
from __future__ import annotations

from collections import defaultdict
from collections.abc import Iterator
from dataclasses import dataclass
from hashlib import sha256
import json
import re
import sqlite3
from threading import Lock
from typing import Any

from elden_rag.domain.entry_detail import QuestMention
from elden_rag.domain.p0 import QuestStage
from elden_rag.storage import quest_places
from elden_rag.storage.detail_repository import DetailReadOnlyRepository
from elden_rag.storage.overlay import file_identity
from elden_rag.storage.quest_item_mentions_review import REVIEWED, Interaction
from elden_rag.storage.quest_rewards import quest_cache_identity

_DETAIL = ("p5-41657e2e69d7897f", "34d2d1756423d4c52c6c918b8a75c91bad50bef8320b3f1fc2ba83aadc5feaed")
_PATHS = tuple(f"{field}_{lang}" for field in quest_places.BODY_FIELDS for lang in ("zh", "en"))
_ITEM_TYPES = {
    "weapon": {"weapon", "shield"}, "protector": {"armor"}, "gem": {"ash_of_war"},
    "accessory": {"talisman"},
    "goods": {"item", "material", "sorcery", "incantation", "consumable", "spirit_ash"},
}


@dataclass(frozen=True, slots=True)
class ItemMentionBinding(quest_places.QuestStageBinding):
    member_type: str
    interactions: tuple[tuple[str, Interaction], ...] = ()

    def interaction_for(self, visible_fields: set[str]) -> Interaction | None:
        actions = {action for field, action in self.interactions if field in visible_fields}
        if not actions:
            return None
        actions.discard("mention")
        return next(iter(actions)) if len(actions) == 1 else "mention"


def _reviewed_build(repo: DetailReadOnlyRepository) -> bool:
    try:
        return bool(
            (repo.build_id, repo.manifest.get("database_sha256")) == _DETAIL
            and repo.public_only is False and repo.manifest.get("profile", "local-full") == "local-full"
            and quest_places.vanilla_quest_places_available(repo)
            and file_identity(repo.database_path) == repo.verified_database_identity
        )
    except (AttributeError, KeyError, OSError, TypeError, ValueError):
        return False


def _targets(stages: set[str]) -> set[str]:
    return {
        anchor.member for sid in stages for block in REVIEWED[sid].values() for anchor in block.anchors
    }


def _reviewed_links(
    stage: QuestStage, members: dict[str, str],
) -> Iterator[tuple[QuestMention, str, Interaction]]:
    for field, block in REVIEWED.get(stage.stage_id, {}).items():
        zh, en = getattr(stage, field + "_zh"), getattr(stage, field + "_en")
        if not zh or not en or sha256((zh + "\0" + en).encode()).hexdigest() != block.digest:
            continue
        evidence = {item.field_path: item.evidence_id for item in stage.field_evidence}
        for anchor in block.anchors:
            if anchor.member not in members:
                continue
            pair = []
            for lang, text, start, end in (
                ("zh", zh, anchor.start_zh, anchor.end_zh),
                ("en", en, anchor.start_en, anchor.end_en),
            ):
                path = f"{field}_{lang}"
                if path not in evidence or not 0 <= start < end <= len(text):
                    break
                link = QuestMention(
                    field_path=path, start=start, end=end, label=text[start:end], entity_id=anchor.member,
                    mapping_status="mapped", evidence_ids=(evidence[path],),
                )
                digest = sha256(text.encode()).hexdigest()
                if not quest_places._matches(link, digest, stage):
                    break
                pair.append((link, digest, anchor.interaction))
            if len(pair) == 2:
                yield from pair


def _item_types(repo: DetailReadOnlyRepository, targets: set[str]) -> dict[str, str]:
    members = {}
    seen = set()
    required = quest_places._LANGUAGES | {quest_places._LOT_SOURCE}
    for key, kind, verification, raw in repo._ro_conn().execute("""
        SELECT entity_id,entity_type,verification_status,source_refs_json FROM entities
        WHERE build_id=? AND entity_id IN (SELECT value FROM json_each(?))
    """, (repo.build_id, json.dumps(sorted(targets)))):
        if key in seen:
            members.pop(key, None)
            continue
        seen.add(key)
        match = re.fullmatch(r"er:([a-z_]+):[0-9]+", key)
        if (not match or len(key) > 192 or kind not in _ITEM_TYPES.get(match[1], ())
                or verification != "verified_by_game_id"):
            continue
        try:
            refs = json.loads(raw)
        except (TypeError, ValueError):
            continue
        if isinstance(refs, list) and len(refs) == len(required) and {quest_places._digest(ref) for ref in refs} == required:
            members[key] = kind
    return members


def with_reviewed_items(
    repo: DetailReadOnlyRepository, current: dict[str, tuple[dict[str, Any], ...]],
) -> dict[str, tuple[dict[str, Any], ...]]:
    """Keep existing spans, including unresolved ones, ahead of supplemental guide links."""
    stages = current.keys() & REVIEWED.keys()
    if not stages or not _reviewed_build(repo):
        return current
    try:
        if not quest_places.quest_places_readable(repo):
            return current
        members = _item_types(repo, _targets(stages))
        merged = current.copy()
        for _, stage, _ in quest_places._verified_stages(repo, sorted(stages), require_item_source=True):
            records = list(current[stage.stage_id])
            for link, digest, _ in _reviewed_links(stage, members):
                if any(row["field_path"] == link.field_path and row["start"] < link.end and link.start < row["end"]
                       for row in records):
                    continue
                records.append({
                    **link.model_dump(mode="json"), "text_sha256": digest, "stage_id": stage.stage_id,
                    "review_status": "reviewed",
                })
            merged[stage.stage_id] = tuple(records)
        return merged if _reviewed_build(repo) else current
    except (KeyError, TypeError, ValueError, sqlite3.Error):
        return current


def _load(repo: DetailReadOnlyRepository) -> dict[str, list[ItemMentionBinding]]:
    if not quest_places.quest_places_readable(repo):
        return {}
    mentions = quest_places._mentions(repo, None, paths=_PATHS)
    ids = {link.entity_id for entries in mentions.values() for link, _ in entries if link.entity_id}
    reviewed = set(REVIEWED) if _reviewed_build(repo) else set()
    ids.update(_targets(reviewed))
    if not ids:
        return {}
    members = _item_types(repo, ids)
    candidates = [sid for sid, entries in mentions.items() if any(link.entity_id in members for link, _ in entries)]
    candidates.extend(sorted(reviewed.difference(candidates)))
    result = defaultdict(list)
    for quest, stage, actors in quest_places._verified_stages(repo, candidates, require_item_source=True):
        grouped = defaultdict(list)
        actions: dict[str, set[tuple[str, Interaction]]] = defaultdict(set)
        for link, digest in mentions.get(stage.stage_id, ()):
            if link.entity_id in members and quest_places._matches(link, digest, stage):
                grouped[link.entity_id].append(link)
        if stage.stage_id in reviewed:
            for link, _, action in _reviewed_links(stage, members):
                if not link.entity_id:
                    continue
                if link not in grouped[link.entity_id]:
                    grouped[link.entity_id].append(link)
                actions[link.entity_id].add((link.field_path.rsplit("_", 1)[0], action))
        for member, links in grouped.items():
            result[member].append(ItemMentionBinding(
                quest, stage, actors, member, tuple(links), members[member], tuple(sorted(actions[member])),
            ))
    return result


class QuestItemMentionIndex:
    """One scan per mounted repository. Forward details remain lazy and keyed by the actual actor."""

    def __init__(self) -> None:
        self._lock = Lock()
        self._identity: tuple | None = None
        self._by_member: dict[str, list[ItemMentionBinding]] = {}

    def _bindings(self, repo: DetailReadOnlyRepository) -> dict[str, list[ItemMentionBinding]]:
        if not quest_places.vanilla_quest_places_available(repo):
            return {}
        identity = (repo, *quest_cache_identity(repo), _reviewed_build(repo))
        with self._lock:
            if self._identity != identity:
                self._by_member = _load(repo)
                self._identity = identity
            return self._by_member

    def lookup(
        self, repo: DetailReadOnlyRepository, members: tuple[str, ...],
    ) -> tuple[ItemMentionBinding, ...]:
        if not members:
            return ()
        by_member = self._bindings(repo)
        return tuple(row for member in members for row in by_member.get(member, ()))

    def text_only(self, repo: DetailReadOnlyRepository) -> tuple[ItemMentionBinding, ...]:
        return tuple(
            row for rows in self._bindings(repo).values() for row in rows
            if not any(reward.entity_id == row.member_id for reward in row.stage.rewards)
        )
