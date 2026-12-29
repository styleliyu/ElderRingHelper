"""Local QuestPath references to the subject of a different quest, never transitions."""
from __future__ import annotations

from collections import defaultdict
from dataclasses import dataclass
import json
from threading import Lock

from elden_rag.domain.p0 import QuestStage, Questline
from elden_rag.storage import quest_places
from elden_rag.storage.detail_repository import DetailReadOnlyRepository
from elden_rag.storage.quest_rewards import quest_cache_identity

# Reviewed against these exact Chinese fields. Coordinates are Unicode code points
# within the untrimmed field. The token is the stage ID suffix, not its display order.
_BUILD = "p5-41657e2e69d7897f"
_DATABASE = "34d2d1756423d4c52c6c918b8a75c91bad50bef8320b3f1fc2ba83aadc5feaed"
# quest -> (stage token, field, start, end, NPC member number)
_REVIEWED = {
    "blaidd": (
        ("s5", "next_zh", 2, 4, 110600),
        ("s5", "next_zh", 76, 81, 131600),
        ("s99", "next_zh", 11, 13, 110600),
    ),
    "boggart": (
        ("s1", "next_zh", 11, 13, 131300),
        ("s3", "next_zh", 44, 47, 132300),
        ("s4", "next_zh", 10, 13, 132300),
    ),
    "d-hunter": (
        ("s2", "next_zh", 45, 48, 120200),
        ("s4", "next_zh", 7, 9, 132200),
        ("s5", "next_zh", 13, 15, 132200),
        ("s7", "next_zh", 0, 2, 132200),
    ),
    "diallos": (
        ("s6", "next_zh", 41, 43, 122600),
        ("s7", "next_zh", 8, 10, 122600),
        ("s8", "next_zh", 17, 19, 122600),
    ),
    "dryleaf-dane": (
        ("s1", "next_zh", 72, 74, 141800),
        ("s5", "next_zh", 42, 44, 141800),
        ("s6", "next_zh", 10, 12, 141800),
    ),
    "fia": (
        ("s4", "next_zh", 6, 12, 132500),
        ("s6", "next_zh", 30, 32, 110600),
        ("s7", "next_zh", 20, 23, 132500),
        ("s7", "next_zh", 30, 32, 110600),
    ),
    "freyja-ansbach": (
        ("s2", "next_zh", 29, 31, 141500),
        ("s3", "next_zh", 52, 54, 141400),
        ("s10", "warning_zh", 45, 47, 141800),
        ("s15", "next_zh", 3, 5, 141800),
    ),
    "gowry": (
        ("s1", "next_zh", 36, 39, 134800),
        ("s3", "hint_zh", 16, 19, 134800),
        ("s4", "next_zh", 14, 17, 134800),
        ("s5", "next_zh", 8, 11, 134800),
        ("s6", "next_zh", 37, 40, 134800),
        ("s7", "hint_zh", 0, 3, 134800),
        ("s8", "next_zh", 1, 4, 134800),
        ("s9", "next_zh", 0, 3, 134800),
        ("s10", "next_zh", 10, 13, 134800),
        ("s11", "next_zh", 1, 4, 134800),
    ),
    "hornsent": (
        ("s1", "next_zh", 25, 28, 141700),
        ("s3", "next_zh", 20, 24, 140200),
        ("s6", "next_zh", 12, 14, 141800),
        ("s7", "next_zh", 3, 5, 141800),
        ("s8", "next_zh", 71, 73, 141800),
        ("s12", "next_zh", 13, 15, 141800),
    ),
    "hyetta": (
        ("s1", "next_zh", 31, 34, 131000),
        ("s99", "warning_zh", 2, 5, 131000),
    ),
    "irina": (
        ("s1", "warning_zh", 18, 20, 131010),
    ),
    "jar-bairn": (
        ("s2", "next_zh", 43, 47, 122000),
        ("s3", "next_zh", 2, 6, 131400),
        ("s4", "next_zh", 12, 16, 122000),
        ("s4", "next_zh", 36, 40, 131400),
        ("s5", "next_zh", 0, 4, 131400),
        ("s7", "next_zh", 6, 10, 122000),
    ),
    "kenneth-haight": (
        ("s5", "next_zh", 1, 6, 133400),
        ("s99", "warning_zh", 26, 29, 133400),
    ),
    "leda": (
        ("s3", "next_zh", 19, 21, 142500),
        ("s3", "next_zh", 22, 24, 141400),
        ("s5", "next_zh", 21, 23, 141400),
        ("s6", "next_zh", 0, 2, 141400),
        ("s7", "next_zh", 50, 52, 141400),
        ("s8", "next_zh", 52, 54, 141400),
        ("s9", "next_zh", 19, 22, 141600),
        ("s10", "next_zh", 9, 12, 141600),
        ("s11", "next_zh", 12, 15, 141600),
        ("s12", "next_zh", 73, 75, 141400),
        ("s12", "next_zh", 76, 79, 141600),
    ),
    "millicent": (
        ("s1", "warning_zh", 5, 7, 134900),
    ),
    "moore": (
        ("s1", "next_zh", 35, 38, 141600),
        ("s2", "next_zh", 24, 26, 141800),
        ("s7", "next_zh", 35, 37, 141800),
        ("s9", "next_zh", 41, 43, 141800),
    ),
    "nepheli": (
        ("s8", "next_zh", 49, 55, 132100),
    ),
    "patches": (
        ("s5", "next_zh", 50, 52, 131300),
        ("s10", "next_zh", 2, 5, 130000),
        ("s11", "next_zh", 3, 6, 130000),
        ("s13", "next_zh", 28, 31, 130000),
        ("s15", "next_zh", 54, 57, 130000),
        ("s16", "warning_zh", 30, 33, 130000),
    ),
    "ranni": (
        ("s1", "warning_zh", 38, 41, 121600),
        ("s1", "warning_zh", 135, 138, 132500),
        ("s2", "next_zh", 41, 44, 121600),
        ("s3", "next_zh", 8, 11, 121600),
        ("s4", "next_zh", 36, 39, 121600),
        ("s5", "next_zh", 35, 40, 131600),
        ("s5", "warning_zh", 11, 14, 121600),
        ("s6", "next_zh", 29, 34, 131600),
        ("s7", "next_zh", 7, 10, 121600),
        ("s7", "next_zh", 14, 16, 131600),
        ("s9", "next_zh", 16, 19, 121600),
        ("s12", "next_zh", 68, 71, 132500),
        ("s12", "next_zh", 72, 74, 132200),
    ),
    "rogier": (
        ("s4", "next_zh", 6, 8, 132200),
        ("s6", "next_zh", 22, 24, 110600),
        ("s7", "next_zh", 27, 29, 110600),
        ("s8", "next_zh", 18, 20, 110600),
        ("s9", "next_zh", 9, 11, 110600),
        ("s10", "next_zh", 24, 26, 132200),
        ("s10", "next_zh", 27, 29, 110600),
    ),
    "rya": (
        ("s4", "warning_zh", 36, 38, 132200),
        ("s8", "next_zh", 33, 36, 130000),
        ("s12", "next_zh", 1, 4, 130000),
    ),
    "seluvis": (
        ("s1", "next_zh", 61, 66, 133400),
        ("s1", "warning_zh", 8, 10, 110600),
        ("s2", "next_zh", 1, 6, 133400),
        ("s3", "next_zh", 1, 4, 132300),
        ("s8", "warning_zh", 10, 12, 110600),
        ("s11", "next_zh", 22, 24, 110600),
        ("s12", "next_zh", 5, 7, 110600),
        ("s99", "warning_zh", 10, 12, 110600),
        ("s99", "warning_zh", 104, 109, 133400),
    ),
    "tanith": (
        ("s2", "next_zh", 1, 3, 131300),
        ("s6", "warning_zh", 37, 39, 130900),
    ),
    "thiollier": (
        ("s2", "next_zh", 7, 9, 141500),
        ("s3", "warning_zh", 11, 13, 141500),
    ),
}


@dataclass(frozen=True, slots=True)
class CrossingAnchor:
    quest: Questline
    stage: QuestStage
    sources: tuple[str, ...]
    target: Questline
    member_id: str
    alias_owners: frozenset[str]
    field_path: str
    evidence_id: str
    start: int
    end: int
    label: str
    linked: bool


def _alias_owners(
    repo: DetailReadOnlyRepository, labels: set[str],
) -> dict[tuple[str, str], frozenset[str]]:
    # Alternate NPC rows are allowed only within one recorded identity. Check
    # the whole dictionary, including items and actors with no visible quest.
    owners, identities = defaultdict(set), defaultdict(set)
    allowed = set()
    for literal, key, member, kind, alias, identity, category, status in repo._ro_conn().execute("""
        SELECT DISTINCT a.alias, a.normalized_alias, b.entity_id, b.alias_type, b.alias,
                        e.identity_id, e.entity_type, e.verification_status
        FROM aliases a JOIN aliases b ON b.build_id=a.build_id AND b.normalized_alias=a.normalized_alias
        LEFT JOIN entities e ON e.build_id=b.build_id AND e.entity_id=b.entity_id
        WHERE a.build_id=? AND a.alias IN (SELECT value FROM json_each(?))
    """, (repo.build_id, json.dumps(sorted(labels)))):
        owners[literal].add(member)
        identities[literal].add((key, identity or member, category, status))
        if (kind in {"name_zh", "evidence_alias"} and literal == alias and category == "character"
                and status == "verified_by_game_id_and_manual_mapping"):
            allowed.add((member, literal))
    return {(member, label): frozenset(owners[label]) for member, label in allowed if len(identities[label]) == 1}


def _load(repo: DetailReadOnlyRepository) -> dict[str, list[CrossingAnchor]]:
    specs = defaultdict(list)
    for slug, spans in _REVIEWED.items():
        for token, field, start, end, npc in spans:
            specs[f"er:quest:{slug}:stage:{token}"].append((field, start, end, f"er:npc:{npc}"))
    first = [sid for sid, in repo._ro_conn().execute("""
        SELECT stage_id FROM quest_stages WHERE build_id=? AND display_order=1
          AND visibility IN ('local_only','public_only')
    """, (repo.build_id,))]
    stages = {}
    targets = defaultdict(list)
    for quest, stage, actors in quest_places._verified_stages(repo, list(set(first).union(specs))):
        if stage.display_order == 1:
            for actor in actors:
                targets[actor].append(quest)
        if stage.stage_id in specs:
            stages[stage.stage_id] = quest, stage, actors

    labels = {
        (getattr(stage, field) or "")[start:end]
        for sid, (_, stage, _) in stages.items() for field, start, end, _ in specs[sid]
    }
    names = _alias_owners(repo, labels)
    existing = defaultdict(list)
    for sid, path, start, end in repo._ro_conn().execute("""
        SELECT stage_id,field_path,start,end FROM quest_mentions WHERE build_id=?
          AND stage_id IN (SELECT value FROM json_each(?))
    """, (repo.build_id, json.dumps(sorted(stages)))):
        existing[sid, path].append((start, end))
    by_member = defaultdict(list)
    for sid, (quest, stage, actors) in stages.items():
        for field, start, end, member in specs[sid]:
            text = getattr(stage, field) or ""
            label = text[start:end]
            owners = names.get((member, label))
            if (not owners or owners.intersection(actors) or end > len(text)
                    or len(targets[member]) != 1 or targets[member][0].quest_id == quest.quest_id
                    or any(owner != member and targets.get(owner) for owner in owners)):
                continue
            evidence = [item.evidence_id for item in stage.field_evidence
                        if item.field_path == field and item.level == "guide"
                        and {ref.source_id for ref in item.source_refs} == {"questpath_lang_zh_cn"}]
            overlaps = [(a, b) for a, b in existing[sid, field] if a < end and start < b]
            if len(evidence) != 1 or (overlaps and overlaps != [(start, end)]):
                continue
            anchor = CrossingAnchor(
                quest, stage, actors, targets[member][0], member, owners, field, evidence[0],
                start, end, label, bool(overlaps),
            )
            for endpoint in (*actors, member):
                by_member[endpoint].append(anchor)
    return by_member


class QuestCrossingIndex:
    """Cache source validation only. Check both live articles on each request."""

    def __init__(self) -> None:
        self._lock = Lock()
        self._identity: tuple | None = None
        self._rows: dict[str, list[CrossingAnchor]] = {}

    def lookup(self, repo: DetailReadOnlyRepository, member: str) -> tuple[CrossingAnchor, ...]:
        if (repo.build_id != _BUILD or repo.manifest.get("database_sha256") != _DATABASE
                or not quest_places.quest_places_readable(repo) or not repo._table_exists("quest_mentions")):
            return ()
        identity = (repo, *quest_cache_identity(repo))
        with self._lock:
            if self._identity != identity:
                self._rows = _load(repo)
                self._identity = identity
            return tuple(self._rows.get(member, ()))
