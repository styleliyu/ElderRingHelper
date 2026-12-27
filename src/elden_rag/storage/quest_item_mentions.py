"""Reviewed item anchors from the four text blocks displayed on each quest step."""
from __future__ import annotations

from collections import defaultdict
from dataclasses import dataclass
import json
import re
from threading import Lock

from elden_rag.storage import quest_places
from elden_rag.storage.detail_repository import DetailReadOnlyRepository
from elden_rag.storage.quest_rewards import quest_cache_identity

_PATHS = tuple(f"{field}_{lang}" for field in quest_places.BODY_FIELDS for lang in ("zh", "en"))
_ITEM_TYPES = {
    "weapon": {"weapon", "shield"}, "protector": {"armor"}, "gem": {"ash_of_war"},
    "accessory": {"talisman"},
    "goods": {"item", "material", "sorcery", "incantation", "consumable", "spirit_ash"},
}


@dataclass(frozen=True, slots=True)
class ItemMentionBinding(quest_places.QuestStageBinding):
    member_type: str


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


def _load(repo: DetailReadOnlyRepository) -> dict[str, list[ItemMentionBinding]]:
    if not quest_places.quest_places_readable(repo):
        return {}
    mentions = quest_places._mentions(repo, None, paths=_PATHS)
    ids = {link.entity_id for entries in mentions.values() for link, _ in entries if link.entity_id}
    if not ids:
        return {}
    members = _item_types(repo, ids)
    candidates = [sid for sid, entries in mentions.items() if any(link.entity_id in members for link, _ in entries)]
    result = defaultdict(list)
    for quest, stage, actors in quest_places._verified_stages(repo, candidates, require_item_source=True):
        grouped = defaultdict(list)
        for link, digest in mentions[stage.stage_id]:
            if link.entity_id in members and quest_places._matches(link, digest, stage):
                grouped[link.entity_id].append(link)
        for member, links in grouped.items():
            result[member].append(ItemMentionBinding(quest, stage, actors, member, tuple(links), members[member]))
    return result


class QuestItemMentionIndex:
    """One scan per mounted repository. Forward details remain lazy and keyed by the actual actor."""

    def __init__(self) -> None:
        self._lock = Lock()
        self._identity: tuple | None = None
        self._by_member: dict[str, list[ItemMentionBinding]] = {}

    def lookup(
        self, repo: DetailReadOnlyRepository, members: tuple[str, ...],
    ) -> tuple[ItemMentionBinding, ...]:
        if not members or not quest_places.vanilla_quest_places_available(repo):
            return ()
        identity = (repo, *quest_cache_identity(repo))
        with self._lock:
            if self._identity != identity:
                self._by_member = _load(repo)
                self._identity = identity
            return tuple(row for member in members for row in self._by_member.get(member, ()))
