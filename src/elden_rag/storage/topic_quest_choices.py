"""Bulk, local-only quest forks and failures with both endpoints bound to one quest."""
from __future__ import annotations

from collections import defaultdict
from dataclasses import dataclass
import json
import re
import sqlite3
from typing import TypeVar

from elden_rag.domain.p0 import QuestStage, QuestTransition, Questline, SourceRef
from elden_rag.storage.detail_repository import DetailReadOnlyRepository
from elden_rag.storage.map_routes import _local_record
from elden_rag.storage.quest_rewards import _payload, _registered_sources, _supported, vanilla_rewards_available


_COLUMNS = {
    "entities": "build_id entity_id entity_type",
    "sources": "build_id source_id kind path revision captured_at game_version license usage_restrictions dataset",
    "questline_characters": "build_id quest_id character_entity_id visibility",
    "questlines": "build_id quest_id scope visibility character_names_json character_entity_ids_json "
                  "source_refs_json field_evidence_json",
    "quest_stages": "build_id quest_id stage_id display_order visibility script_verification_status "
                    "conditions_json state_changes_json location_names_json location_entity_ids_json "
                    "rewards_json source_refs_json field_evidence_json",
    "quest_transitions": "build_id quest_id transition_id from_stage_id to_stage_id transition_type "
                         "visibility condition_ids_json branch_group source_refs_json field_evidence_json",
    # The target entry's quest section requires its dialogue reader, including for empty dialogue sets.
    "quest_dialogue_links": "build_id stage_id dialogue_link_id source_refs_json field_evidence_json",
}
_Record = TypeVar("_Record", Questline, QuestStage, QuestTransition)

# Frozen uses from config/quest_sources.json and the full mapping in ingest.quest_skeletons.
# New grants or script sources need their own review before this topic can depend on them.
_QUESTPATH = (
    "MIT", "8d48f8d8c7f7d392ed186848e65ee5e7165ee266",
    "只转换声明允许的任务键；保留 MIT 归属和修订版。攻略文本只能形成 guide 证据，不能证明事件旗标、脚本状态或精确说话者。",
)
_GUIDE_USES = {
    "questpath_lang_en": _QUESTPATH,
    "questpath_lang_zh_cn": _QUESTPATH,
    "er_quest_tracker": (
        "MIT", "a9d8542e5ae1625c29469ffe1bd789bb0209b446",
        "只作为 QuestPath 骨架的补充来源；不导入图片、Wiki 链接或运行时 UUID。内容仍是 guide 证据，不能升级为游戏脚本事实。",
    ),
}


def _topic_source(ref: SourceRef) -> bool:
    if ref.game_version is not None:
        return False
    if ref.source_id == "p9_full_mapping":
        return bool(
            ref.license == "project-authored" and re.fullmatch("sha256:[0-9a-f]{64}", ref.revision)
            and ref.usage_restrictions == "人工审阅的全量角色、地点和流程映射；不得提升为游戏脚本证据。"
        )
    return _GUIDE_USES.get(ref.source_id) == (ref.license, ref.revision, ref.usage_restrictions)


@dataclass(frozen=True, slots=True)
class ChoiceBinding:
    quest: Questline
    character_ids: tuple[str, ...]
    source: QuestStage
    transition: QuestTransition
    target: QuestStage


def quest_choices_available(repository: DetailReadOnlyRepository) -> bool:
    if not vanilla_rewards_available(repository):
        return False
    manifest = repository.manifest
    if (not _local_record(manifest) or not _local_record(manifest["options"])
            or not re.fullmatch("[0-9a-f]{64}", str(manifest.get("database_sha256", "")))):
        return False
    try:
        columns = defaultdict(set)
        for table, field in repository._ro_conn().execute("""
            SELECT t.name, c.name FROM sqlite_master t JOIN pragma_table_info(t.name) c
            WHERE t.type='table' AND t.name IN (SELECT value FROM json_each(?))
        """, (json.dumps(list(_COLUMNS)),)):
            columns[table].add(field)
        return all(columns[table].issuperset(fields.split()) for table, fields in _COLUMNS.items())
    except sqlite3.Error:
        return False


def _records(
    repo: DetailReadOnlyRepository, table: str, key: str, rows: sqlite3.Cursor,
    model: type[_Record], registered: set[SourceRef],
) -> dict[str, _Record]:
    validated = {}
    seen = set()
    for row in rows:
        identity = row[key]
        if identity in seen:
            validated.pop(identity, None)
            continue
        seen.add(identity)
        try:
            record = model.model_validate(_payload(repo._decode_row(table, row)))
        except (ValueError, TypeError, KeyError):
            continue
        if (len(identity) > 192 or not registered.issuperset(record.source_refs)
                or not _supported(record.field_evidence, record.source_refs)):
            continue
        if isinstance(record, QuestStage) and not all(
            _supported(item.field_evidence, record.source_refs)
            for item in (*record.conditions, *record.state_changes, *record.rewards)
        ):
            continue
        validated[identity] = record
    return validated


def choice_bindings(repository: DetailReadOnlyRepository) -> tuple[ChoiceBinding, ...]:
    if not quest_choices_available(repository):
        return ()
    db, build = repository._ro_conn(), repository.build_id
    registered = {ref for ref in _registered_sources(repository) if _topic_source(ref)}
    edges = _records(repository, "quest_transitions", "transition_id", db.execute("""
        SELECT * FROM quest_transitions
        WHERE build_id=? AND visibility IN ('public_only','local_only')
          AND transition_type IN ('exclusive','failure') AND from_stage_id<>to_stage_id
        ORDER BY quest_id,from_stage_id,transition_id
    """, (build,)), QuestTransition, registered)
    if not edges:
        return ()
    quest_ids = json.dumps(sorted({edge.quest_id for edge in edges.values()}))
    endpoints = {sid for edge in edges.values() for sid in (edge.from_stage_id, edge.to_stage_id)}
    quests = _records(repository, "questlines", "quest_id", db.execute("""
        SELECT * FROM questlines WHERE build_id=? AND visibility IN ('public_only','local_only')
          AND quest_id IN (SELECT value FROM json_each(?))
    """, (build, quest_ids)), Questline, registered)
    stages = _records(repository, "quest_stages", "stage_id", db.execute("""
        SELECT * FROM quest_stages WHERE build_id=? AND visibility IN ('public_only','local_only')
          AND stage_id IN (SELECT value FROM json_each(?))
    """, (build, json.dumps(sorted(endpoints)))), QuestStage, registered)
    actors = defaultdict(set)
    for quest_id, actor in db.execute("""
        SELECT c.quest_id,c.character_entity_id FROM questline_characters c
        JOIN entities e ON e.build_id=c.build_id AND e.entity_id=c.character_entity_id
        WHERE c.build_id=? AND c.visibility IN ('public_only','local_only') AND e.entity_type='character'
          AND c.quest_id IN (SELECT value FROM json_each(?))
    """, (build, quest_ids)):
        actors[quest_id].add(actor)
    result = []
    for edge in edges.values():
        quest = quests.get(edge.quest_id)
        source, target = stages.get(edge.from_stage_id), stages.get(edge.to_stage_id)
        if (not quest or not source or not target or source.quest_id != quest.quest_id
                or target.quest_id != quest.quest_id
                or not set(edge.condition_ids).issubset(c.condition_id for c in source.conditions)):
            continue
        characters = tuple(actor for actor in quest.character_entity_ids if actor in actors[quest.quest_id])
        if characters:
            result.append(ChoiceBinding(quest, characters, source, edge, target))
    return tuple(result)
