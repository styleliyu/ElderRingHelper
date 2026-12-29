"""Step items for the local quest topic, restricted to the reviewed acquisition and Tracker sources."""
from __future__ import annotations

from elden_rag.storage.detail_repository import DetailReadOnlyRepository
from elden_rag.storage.quest_item_mentions import _item_types
from elden_rag.storage.quest_places import _mapped, _sources, quest_places_readable
from elden_rag.storage.quest_rewards import RewardBinding, _load, _review_owner

_ITEM_SOURCES = {"local_game_en_text", "local_game_zh_text", "local_regulation"}
_TRACKER_MAPPING = _ITEM_SOURCES | {"er_quest_tracker", "p9_full_mapping"}


def _identified(row: RewardBinding, types: dict[str, str]) -> bool:
    reward = row.reward
    if (not reward.entity_id or types.get(reward.entity_id) != row.member_type
            or not _mapped(row.quest, "character_entity_ids", "questpath_lang_en")):
        return False
    # _load has already joined the acquisition to the exact owner, actor and stage.
    owner = _review_owner(reward, row.stage.stage_id)
    if owner:
        if row.review_owner:
            member, kind = row.review_owner
            return owner == member and types.get(member) == kind
        return owner == reward.entity_id
    fields = [f for f in reward.field_evidence if f.field_path in {"entity_id", "mapping_status"}]
    return {f.field_path for f in fields} == {"entity_id", "mapping_status"} and all(
        field.level == "reviewed_derivation" and {ref.source_id for ref in field.source_refs} == _TRACKER_MAPPING
        for field in fields
    )


def quest_item_bindings(repo: DetailReadOnlyRepository) -> tuple[RewardBinding, ...]:
    if not quest_places_readable(repo):
        return ()
    registered = _sources(repo)
    if not _ITEM_SOURCES.issubset(ref.source_id for ref in registered):
        return ()
    # Apply the topic's pinned sources to the entire route, including intervening normal edges.
    by_member = _load(repo, registered=registered)
    types = _item_types(repo, set(by_member))
    return tuple(row for rows in by_member.values() for row in rows if _identified(row, types))
