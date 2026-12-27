"""Read only reviewed stage locations and exact, reviewed links in the next-step text."""
from __future__ import annotations

from collections import defaultdict
from collections.abc import Iterator
from dataclasses import dataclass
from hashlib import sha256
import json
import sqlite3

from elden_rag.domain.entry_detail import QuestMention
from elden_rag.domain.p0 import QuestStage, Questline, SourceRef
from elden_rag.storage.detail_repository import DetailReadOnlyRepository
from elden_rag.storage.map_grace_snapshot import _LANGUAGES, _LOT_SOURCE, _digest
from elden_rag.storage.map_routes import _local_record
from elden_rag.storage.quest_rewards import _QUEST_SOURCES, _allowed, vanilla_rewards_available
from elden_rag.storage.topic_quest_choices import _records, _topic_source, quest_choices_available

BODY_FIELDS = ("next", "warning", "hint", "recap")


@dataclass(frozen=True, slots=True)
class QuestStageBinding:
    quest: Questline
    stage: QuestStage
    character_ids: tuple[str, ...]
    member_id: str
    mentions: tuple[QuestMention, ...]


def vanilla_quest_places_available(repo: DetailReadOnlyRepository) -> bool:
    """The dataset selector and unrelated entry routes must not open a quest cursor."""
    if not vanilla_rewards_available(repo):
        return False
    manifest = repo.manifest
    baseline = manifest.get("rag_baseline")
    return bool(
        manifest.get("schema_version") == 2 and isinstance(baseline, dict)
        and all(_local_record(record) for record in (manifest, manifest["options"], baseline))
        and callable(getattr(repo, "quest_stages_for_quest", None))
        and callable(getattr(repo, "questlines_for_character", None))
    )


def quest_places_readable(repo: DetailReadOnlyRepository) -> bool:
    if not vanilla_quest_places_available(repo):
        return False
    try:
        db = repo._ro_conn()
        if db is None or not quest_choices_available(repo):
            return False
        db.execute("SELECT source_key FROM sources LIMIT 0")
        db.execute("SELECT source_refs_json FROM entities LIMIT 0")
    except sqlite3.Error:
        return False
    return True


def _sources(repo: DetailReadOnlyRepository) -> set[SourceRef]:
    # Six local-only stages include rewards backed by the registered text and
    # regulation records. Those records cannot establish the stage's location.
    registered = set()
    for row in repo._ro_conn().execute("""
        SELECT source_key,source_id,kind,path,revision,captured_at,game_version,license,usage_restrictions
        FROM sources WHERE build_id=? AND dataset IS NULL AND kind='fact'
          AND source_id IN (SELECT value FROM json_each(?))
    """, (repo.build_id, json.dumps(sorted(_QUEST_SOURCES)))):
        record = dict(row)
        key = record.pop("source_key")
        try:
            ref = SourceRef.model_validate(record)
        except ValueError:
            continue
        if (key == _digest(record) and _allowed(ref, None)
                and (_topic_source(ref) or key in _LANGUAGES or key == _LOT_SOURCE)):
            registered.add(ref)
    return registered


def _places(repo: DetailReadOnlyRepository, members: tuple[str, ...]) -> set[str]:
    places = set()
    for member, raw in repo._ro_conn().execute("""
        SELECT entity_id, source_refs_json FROM entities WHERE build_id=? AND entity_type='location'
          AND entity_id IN (SELECT value FROM json_each(?))
    """, (repo.build_id, json.dumps(members))):
        try:
            refs = json.loads(raw)
        except (TypeError, ValueError):
            continue
        if isinstance(refs, list) and {_digest(ref) for ref in refs} == _LANGUAGES:
            places.add(member)
    return places


def _mentions(
    repo: DetailReadOnlyRepository, members: set[str] | None, *, paths: tuple[str, ...] = ("next_zh", "next_en"),
) -> dict[str, list[tuple[QuestMention, str]]]:
    result = defaultdict(list)
    if not repo._table_exists("quest_mentions"):
        return result
    targets = json.dumps(sorted(members)) if members is not None else None
    for row in repo._ro_conn().execute("""
        SELECT stage_id, field_path, start, end, payload_json FROM quest_mentions
        WHERE build_id=? AND visibility IN ('public_only','local_only')
          AND field_path IN (SELECT value FROM json_each(?))
          AND (? IS NULL OR json_extract(CASE WHEN json_valid(payload_json) THEN payload_json END, '$.entity_id')
              IN (SELECT value FROM json_each(?)))
    """, (repo.build_id, json.dumps(paths), targets, targets)):
        try:
            raw = json.loads(row["payload_json"])
            if (not isinstance(raw, dict) or raw.pop("review_status") != "reviewed"
                    or any(raw[key] != row[key] for key in ("stage_id", "field_path", "start", "end"))):
                continue
            stage_id, digest = raw.pop("stage_id"), raw.pop("text_sha256")
            mention = QuestMention.model_validate(raw)
        except (KeyError, TypeError, ValueError):
            continue
        if mention.mapping_status == "mapped" and (members is None or mention.entity_id in members):
            result[stage_id].append((mention, digest))
    return result


def _matches(mention: QuestMention, digest: str, stage: QuestStage) -> bool:
    path = mention.field_path
    text = getattr(stage, path, None)
    language = "questpath_lang_zh_cn" if path.endswith("_zh") else "questpath_lang_en"
    return bool(
        text and text[mention.start:mention.end] == mention.label and sha256(text.encode()).hexdigest() == digest
        and any(field.field_path == path and field.level == "guide" and (field.evidence_id,) == mention.evidence_ids
                and {ref.source_id for ref in field.source_refs} == {language} for field in stage.field_evidence)
    )


def _mapped(record: QuestStage | Questline, path: str, source: str) -> bool:
    return any(
        field.field_path == path and field.level == "reviewed_derivation"
        and {ref.source_id for ref in field.source_refs} == {"p9_full_mapping", source}
        for field in record.field_evidence
    )


def _verified_stages(
    repo: DetailReadOnlyRepository, candidates: list[str], *, require_item_source: bool = False,
) -> Iterator[tuple[Questline, QuestStage, tuple[str, ...]]]:
    db, build = repo._ro_conn(), repo.build_id
    if not candidates:
        return
    registered = _sources(repo)
    needed = _LANGUAGES | {_LOT_SOURCE} if require_item_source else _LANGUAGES
    if not needed.issubset(_digest(ref.model_dump(mode="json")) for ref in registered):
        return
    stages = _records(repo, "quest_stages", "stage_id", db.execute("""
        SELECT * FROM quest_stages WHERE build_id=? AND visibility IN ('public_only','local_only')
          AND stage_id IN (SELECT value FROM json_each(?))
    """, (build, json.dumps(candidates))), QuestStage, registered)
    ids = json.dumps(sorted({stage.quest_id for stage in stages.values()}))
    quests = _records(repo, "questlines", "quest_id", db.execute("""
        SELECT * FROM questlines WHERE build_id=? AND visibility IN ('public_only','local_only')
          AND quest_id IN (SELECT value FROM json_each(?))
    """, (build, ids)), Questline, registered)
    actors = defaultdict(set)
    for quest_id, member in db.execute("""
        SELECT c.quest_id, c.character_entity_id FROM questline_characters c
        JOIN entities e ON e.build_id=c.build_id AND e.entity_id=c.character_entity_id
        WHERE c.build_id=? AND c.visibility IN ('public_only','local_only') AND e.entity_type='character'
          AND c.quest_id IN (SELECT value FROM json_each(?))
    """, (build, ids)):
        actors[quest_id].add(member)
    for stage in stages.values():
        quest = quests.get(stage.quest_id)
        if not quest or not _mapped(quest, "character_entity_ids", "questpath_lang_en"):
            continue
        characters = tuple(member for member in quest.character_entity_ids if member in actors[quest.quest_id])
        if characters:
            yield quest, stage, characters


def quest_place_bindings(
    repo: DetailReadOnlyRepository, members: tuple[str, ...],
) -> tuple[QuestStageBinding, ...]:
    if not members or not vanilla_quest_places_available(repo):
        return ()
    places = _places(repo, members)
    if not places:
        return ()
    db, build = repo._ro_conn(), repo.build_id
    mentions = _mentions(repo, places)
    candidates = [key for key, in db.execute("""
        SELECT stage_id FROM quest_stages WHERE build_id=? AND visibility IN ('public_only','local_only')
          AND (stage_id IN (SELECT value FROM json_each(?)) OR EXISTS (
            SELECT 1 FROM json_each(CASE WHEN json_valid(location_entity_ids_json) THEN location_entity_ids_json END)
            WHERE value IN (SELECT value FROM json_each(?))
          ))
    """, (build, json.dumps(sorted(mentions)), json.dumps(sorted(places))))]
    result = []
    for quest, stage, characters in _verified_stages(repo, candidates):
        direct = places.intersection(stage.location_entity_ids)
        if _mapped(stage, "location_entity_ids", "er_quest_tracker"):
            for place in sorted(direct):
                result.append(QuestStageBinding(quest, stage, characters, place, ()))
        by_place = defaultdict(list)
        for mention, digest in mentions.get(stage.stage_id, ()):
            if mention.entity_id not in direct and _matches(mention, digest, stage):
                by_place[mention.entity_id].append(mention)
        for place, links in by_place.items():
            result.append(QuestStageBinding(quest, stage, characters, place, tuple(links)))
    return tuple(result)
