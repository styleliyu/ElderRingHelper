"""Read approved quest records independently of the subset containing choices."""
from __future__ import annotations

from collections import Counter, defaultdict
from collections.abc import Iterator
from dataclasses import dataclass

from elden_rag.domain.p0 import QuestStage, QuestTransition, Questline
from elden_rag.storage.detail_repository import DetailReadOnlyRepository
from elden_rag.storage.quest_places import _mapped, _sources
from elden_rag.storage.quest_rewards import _stage_record
from elden_rag.storage.topic_quest_choices import _records, _topic_source


@dataclass(frozen=True, slots=True)
class DirectoryBinding:
    quest: Questline
    members: tuple[str, ...]
    stages: dict[str, QuestStage]
    branches: dict[str, QuestTransition]


def directory_bindings(repository: DetailReadOnlyRepository) -> Iterator[DirectoryBinding]:
    db, build = repository._ro_conn(), repository.build_id
    registered = _sources(repository)
    guides = {ref for ref in registered if _topic_source(ref)}
    quests = _records(repository, "questlines", "quest_id", db.execute("""
        SELECT * FROM questlines WHERE build_id=? AND visibility IN ('public_only','local_only')
        ORDER BY scope,quest_id
    """, (build,)), Questline, guides)
    members = defaultdict(set)
    for quest_id, member in db.execute("""
        SELECT c.quest_id,c.character_entity_id FROM questline_characters c
        JOIN entities e ON e.build_id=c.build_id AND e.entity_id=c.character_entity_id
        WHERE c.build_id=? AND c.visibility IN ('public_only','local_only') AND e.entity_type='character'
    """, (build,)):
        members[quest_id].add(member)
    bindings = {}
    for quest in quests.values():
        actors = tuple(member for member in quest.character_entity_ids if member in members[quest.quest_id])
        if (actors and _mapped(quest, "character_entity_ids", "questpath_lang_en")
                and _mapped(quest, "scope", "questpath_lang_en")):
            bindings[quest.quest_id] = DirectoryBinding(quest, actors, {}, {})

    rows = db.execute("""
        SELECT * FROM quest_stages
        WHERE build_id=? AND visibility IN ('public_only','local_only')
        ORDER BY quest_id,display_order,stage_id
    """, (build,)).fetchall()
    counts = Counter(row["stage_id"] for row in rows)
    for row in rows:
        binding = bindings.get(row["quest_id"])
        if not binding or counts[row["stage_id"]] != 1 or len(row["stage_id"]) > 192:
            continue
        # Acquisition reviews (e.g. Hyetta's last conversation) are bound
        # separately from the guide text. Never use them to attest a title.
        try:
            record = _stage_record(repository, row, registered)
        except (KeyError, TypeError, ValueError):
            continue
        if (record and record.stage.stage_id.startswith(binding.quest.quest_id + ":stage:")
                and _mapped(record.stage, "display_order", "questpath_lang_en")):
            binding.stages[record.stage.stage_id] = record.stage

    edges = _records(repository, "quest_transitions", "transition_id", db.execute("""
        SELECT * FROM quest_transitions WHERE build_id=? AND visibility IN ('public_only','local_only')
          AND transition_type IN ('exclusive','failure') AND from_stage_id<>to_stage_id
    """, (build,)), QuestTransition, guides)
    for edge in edges.values():
        binding = bindings.get(edge.quest_id)
        if not binding or edge.to_stage_id not in binding.stages:
            continue
        source = binding.stages.get(edge.from_stage_id)
        if source and set(edge.condition_ids).issubset(c.condition_id for c in source.conditions):
            binding.branches[edge.transition_id] = edge
    yield from (item for item in bindings.values() if item.stages)
