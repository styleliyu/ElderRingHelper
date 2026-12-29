"""Read explicit quest awards once per approved immutable vanilla detail repository."""
from __future__ import annotations

from collections import Counter, defaultdict
from collections.abc import Mapping
from dataclasses import dataclass
import json
import re
import sqlite3
from threading import Lock
from typing import Any

from elden_rag.domain.p0 import (
    QuestFieldEvidence, QuestRewardRef, QuestStage, QuestTransition, Questline, SourceRef,
)
from elden_rag.storage.detail_repository import DetailReadOnlyRepository
from elden_rag.storage.quest_reward_routes import RewardRoutes, RouteCheck

_GAME_VERSION = "1.17.1"
_GAME_BUILD = "exe 2.7.1.0; Steam build 25080141"
_GUIDES = frozenset({"questpath_lang_en", "questpath_lang_zh_cn", "er_quest_tracker"})
_QUEST_SOURCES = _GUIDES | {
    "p9_full_mapping",
    "local_game_en_text", "local_game_zh_text", "local_regulation", "local_original_game",
}


def vanilla_rewards_available(repo: DetailReadOnlyRepository) -> bool:
    options = repo.manifest.get("options")
    return bool(
        not repo.public_only and not repo.is_mod_guide and not getattr(repo, "_overlay_mode", False)
        and not getattr(repo, "_closed", False) and getattr(repo, "verified_database_identity", None) is not None
        and repo.manifest.get("overlay_base") is None and isinstance(options, Mapping)
        and options.get("detail_game_version") == _GAME_VERSION and options.get("quest_enabled") is True
        and callable(getattr(repo, "_ro_conn", None)) and callable(getattr(repo, "questline_by_id", None))
    )


@dataclass(frozen=True, slots=True)
class RewardBinding:
    quest: Questline
    stage: QuestStage
    character_id: str
    reward: QuestRewardRef
    member_type: str
    review_owner: tuple[str, str] | None
    branches: tuple[QuestTransition, ...]
    checks: tuple[RouteCheck, ...]


def _payload(row: dict[str, Any]) -> dict[str, Any]:
    return {"schema_version": 1, **{k: v for k, v in row.items() if k not in {"build_id", "visibility"}}}


def _allowed(ref: SourceRef, review_owner: str | None) -> bool:
    return (
        ref.kind == "fact" and ref.game_version in (None, _GAME_VERSION, _GAME_BUILD)
        and (not ref.source_id.startswith("local_") or ref.game_version is not None)
        and (ref.source_id not in _GUIDES or ref.license == "MIT")
        and bool(ref.license.strip() and ref.usage_restrictions.strip() and ref.revision.strip() and ref.path.strip())
        and (ref.source_id in _QUEST_SOURCES or (
            review_owner is not None and ref.source_id == f"acquisition_review:{review_owner}"
            and ref.license == "project-authored summary" and ref.usage_restrictions == "guide corroboration"
        ))
    )


def _registered_sources(repo: DetailReadOnlyRepository) -> set[SourceRef]:
    refs = set()
    for row in repo._ro_conn().execute("""
        SELECT source_id,kind,path,revision,captured_at,game_version,license,usage_restrictions
        FROM sources WHERE build_id=? AND kind='fact' AND dataset IS NULL
          AND source_id IN (SELECT value FROM json_each(?))
    """, (repo.build_id, json.dumps(sorted(_QUEST_SOURCES)))):
        try:
            ref = SourceRef.model_validate(dict(row))
        except ValueError:
            continue
        if _allowed(ref, None):
            refs.add(ref)
    return refs


def _supported(
    evidence: tuple[QuestFieldEvidence, ...], refs: tuple[SourceRef, ...], *, review_owner: str | None = None,
) -> bool:
    # The P0 models already require evidence for every supplied field. Unknown
    # verification status is normal for guide steps; an unknown binding is not.
    for item in evidence:
        if item.level == "unknown" and item.field_path != "script_verification_status":
            return False
        for ref in item.source_refs:
            if ref not in refs or not _allowed(ref, review_owner):
                return False
            if item.level == "game_script" and ref.source_id != "local_original_game":
                return False
    return True


def _routes(
    repo: DetailReadOnlyRepository, quest_id: str, stages: dict[str, QuestStage], registered: set[SourceRef],
) -> RewardRoutes:
    rows = repo._ro_conn().execute("""
        SELECT * FROM quest_transitions WHERE build_id=? AND quest_id=?
          AND visibility IN ('public_only','local_only') AND transition_type<>'terminal'
        ORDER BY transition_id
    """, (repo.build_id, quest_id)).fetchall()
    counts = Counter(row["transition_id"] for row in rows)
    edges = []
    for row in rows:
        if counts[row["transition_id"]] != 1:
            continue
        try:
            edge = QuestTransition.model_validate(_payload(repo._decode_row("quest_transitions", row)))
        except (KeyError, ValueError, TypeError):
            continue
        if registered.issuperset(edge.source_refs) and _supported(edge.field_evidence, edge.source_refs):
            edges.append(edge)
    return RewardRoutes(stages, edges)


def _acquisitions(
    db: sqlite3.Connection, build: str, stage: QuestStage, members: set[str],
) -> dict[str, list[tuple[str, str, tuple[SourceRef, ...]]]]:
    anchors = defaultdict(list)
    for row in db.execute("""
        SELECT a.entity_id,a.source_entity_id,a.source_record_id,a.source_refs_json
        FROM acquisitions a
        JOIN questline_characters c ON c.build_id=a.build_id AND c.character_entity_id=a.source_entity_id
        JOIN entities p ON p.build_id=c.build_id AND p.entity_id=c.character_entity_id
        WHERE a.build_id=? AND a.acquisition_type='quest_reward' AND a.earliest_stage=?
          AND a.verification_status IN ('pending_region','verified_item_id_with_derived_region')
          AND length(trim(a.source_record_id))>0
          AND a.entity_id IN (SELECT value FROM json_each(?)) AND c.quest_id=?
          AND p.entity_type='character' AND c.visibility IN ('public_only','local_only')
    """, (build, stage.stage_id, json.dumps(sorted(members)), stage.quest_id)):
        try:
            refs = tuple(SourceRef.model_validate(item) for item in json.loads(row["source_refs_json"]))
        except (ValueError, TypeError):
            continue
        anchors[row["entity_id"]].append((row["source_entity_id"], row["source_record_id"], refs))
    return anchors


def _review_digest(repo: DetailReadOnlyRepository) -> str | None:
    followup = repo.manifest["options"].get("acquisition_followup")
    digest = followup.get("review") if isinstance(followup, Mapping) else None
    return digest if isinstance(digest, str) and re.fullmatch(r"[0-9a-f]{64}", digest) else None


def _review_owner(reward: QuestRewardRef, stage_id: str) -> str | None:
    # The acquisition follow-up recorded an item and its companion under one
    # reviewed source. Both must be explicit rewards of that exact stage.
    refs = {ref for field in reward.field_evidence for ref in field.source_refs}
    if len(refs) != 1 or any(field.level != "guide" for field in reward.field_evidence):
        return None
    ref = next(iter(refs))
    if not ref.source_id.startswith("acquisition_review:er:") or not reward.entity_id:
        return None
    token = stage_id.removeprefix("er:quest:") + ":" + reward.entity_id.removeprefix("er:")
    if reward.reward_ref_id != f"er:quest-reward:{token}":
        return None
    return ref.source_id.removeprefix("acquisition_review:")


@dataclass(frozen=True, slots=True)
class _StageRecord:
    stage: QuestStage
    rewards: tuple[QuestRewardRef, ...]
    owners: dict[str | None, str | None]


def _stage_record(
    repo: DetailReadOnlyRepository, row: sqlite3.Row, registered: set[SourceRef],
) -> _StageRecord | None:
    payload = _payload(repo._decode_row("quest_stages", row))
    # Reward-level acquisition reviews are bound separately from stage sources.
    raw_rewards = payload.pop("rewards")
    if any(item.get("amount") is not None and type(item["amount"]) is not int for item in raw_rewards
           if isinstance(item, dict)):
        return None
    rewards = tuple(QuestRewardRef.model_validate(item) for item in raw_rewards)
    reviewed = _review_digest(repo) is not None
    owners = {r.entity_id: _review_owner(r, payload["stage_id"]) if reviewed else None for r in rewards}
    stage = QuestStage.model_validate({**payload, "rewards": [r for r in rewards if not owners[r.entity_id]]})
    if not registered.issuperset(stage.source_refs) or not all(
        _supported(record.field_evidence, stage.source_refs)
        for record in (stage, *stage.conditions, *stage.state_changes, *stage.rewards)
    ):
        return None
    return _StageRecord(stage, rewards, owners)


def _stage_bindings(
    repo: DetailReadOnlyRepository, quest: Questline, record: _StageRecord, routes: RewardRoutes,
) -> list[RewardBinding]:
    stage, rewards, owners = record.stage, record.rewards, record.owners
    mapped = {r.entity_id: r for r in rewards if r.mapping_status == "mapped" and r.entity_id}
    if not mapped or len(mapped) != sum(r.mapping_status == "mapped" for r in rewards):
        return []
    if len({item.reward_ref_id for item in rewards}) != len(rewards):
        return []
    db = repo._ro_conn()
    member_types = {r[0]: r[1] for r in db.execute("""
        SELECT entity_id,entity_type FROM entities WHERE build_id=? AND entity_id IN (SELECT value FROM json_each(?))
    """, (repo.build_id, json.dumps(sorted(mapped))))}
    anchors = _acquisitions(db, repo.build_id, stage, set(member_types))
    branches = routes.branches(stage.stage_id)
    checks = routes.checks(stage.stage_id)
    result = []
    for member in sorted(member_types):
        reward = mapped[member]
        owner = owners[member]
        if owner:
            if owner not in member_types or owners.get(owner) != owner:
                continue
        elif not _supported(reward.field_evidence, stage.source_refs):
            continue
        # Imported awards carry the exact reward reference in source_record_id.
        # A later acquisition review retains the original acquisition record ID.
        actors = {
            actor for actor, record, refs in anchors.get(owner or member, ())
            if actor in quest.character_entity_ids
            and (owner is not None or record == reward.reward_ref_id)
            and _supported(reward.field_evidence, refs, review_owner=owner)
            and (not owner or _supported(mapped[owner].field_evidence, refs, review_owner=owner))
        }
        if len(actors) == 1:
            primary = (owner, member_types[owner]) if owner and owner != member else None
            result.append(RewardBinding(
                quest, stage, next(iter(actors)), reward, member_types[member], primary, branches, checks,
            ))
    return result


def _load(
    repo: DetailReadOnlyRepository, *, registered: set[SourceRef] | None = None,
) -> dict[str, list[RewardBinding]]:
    if registered is None:
        registered = _registered_sources(repo)
    rows = repo._ro_conn().execute("""
        SELECT * FROM quest_stages WHERE build_id=? AND visibility IN ('public_only','local_only')
          AND quest_id IN (
            SELECT quest_id FROM quest_stages WHERE build_id=? AND visibility IN ('public_only','local_only')
              AND rewards_json <> '[]'
          ) ORDER BY quest_id,display_order,stage_id
    """, (repo.build_id, repo.build_id)).fetchall()
    counts = Counter(row["stage_id"] for row in rows)
    by_quest: dict[str, list[_StageRecord]] = defaultdict(list)
    for row in rows:
        if counts[row["stage_id"]] != 1:
            continue
        try:
            if record := _stage_record(repo, row, registered):
                by_quest[record.stage.quest_id].append(record)
        except (ValueError, TypeError, KeyError):
            continue
    awards = defaultdict(list)
    for quest_id, records in by_quest.items():
        try:
            raw = repo.questline_by_id(quest_id)
            if not raw or raw["visibility"] not in {"public_only", "local_only"} or raw["build_id"] != repo.build_id:
                continue
            quest = Questline.model_validate(_payload(raw))
        except (ValueError, TypeError, KeyError):
            continue
        if (quest.quest_id != quest_id or not registered.issuperset(quest.source_refs)
                or not _supported(quest.field_evidence, quest.source_refs)):
            continue
        routes = _routes(repo, quest_id, {r.stage.stage_id: r.stage for r in records}, registered)
        for record in records:
            if record.rewards:
                for binding in _stage_bindings(repo, quest, record, routes):
                    awards[binding.reward.entity_id].append(binding)
    return awards


def quest_cache_identity(repo: DetailReadOnlyRepository) -> tuple[Any, ...]:
    return (repo.build_id, repo.manifest["database_sha256"], repo.verified_database_identity,
            repo._ro_conn().total_changes, _review_digest(repo))


class QuestRewardIndex:
    """A per-app cache; changing the opened repository invalidates even an identical build ID."""

    def __init__(self) -> None:
        self._lock = Lock()
        self._repository: DetailReadOnlyRepository | None = None
        self._identity: tuple[Any, ...] | None = None
        self._by_member: dict[str, list[RewardBinding]] = {}

    def lookup(self, repo: DetailReadOnlyRepository, members: tuple[str, ...]) -> tuple[RewardBinding, ...]:
        if not vanilla_rewards_available(repo):
            return ()
        identity = quest_cache_identity(repo)
        with self._lock:
            if self._repository is not repo or self._identity != identity:
                self._by_member = _load(repo)
                self._repository, self._identity = repo, identity
            return tuple(row for member in members for row in self._by_member.get(member, ()))
