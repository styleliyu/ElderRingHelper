"""Reverse weapon skill bindings from the active detail release only."""

from __future__ import annotations

from collections import defaultdict
from dataclasses import dataclass
import json
import sqlite3
from typing import Literal

SkillOwnerMode = Literal["any", "default", "compatible"]
_BindingMode = Literal["default", "compatible"]


@dataclass(frozen=True, slots=True)
class SkillOwnerHit:
    mode: _BindingMode
    skill_id: str
    ash_id: str | None = None


_REQUIRED = {
    "entities": {"build_id", "entity_id", "entity_type"},
    "weapon_skill_relations": {
        "build_id", "weapon_entity_id", "skill_entity_id", "binding_kind", "slot_role",
        "is_primary", "is_default", "is_replaceable", "resolution_status",
        "compatibility_category", "gem_entity_ids_json", "source_refs_json",
    },
}


def _has_schema(db: sqlite3.Connection, schema: str) -> bool:
    for table, columns in _REQUIRED.items():
        try:
            present = {r[1] for r in db.execute(f"PRAGMA {schema}.table_info({table})")}
        except sqlite3.OperationalError as error:
            if str(error).startswith(("no such table:", "no such column:")):
                return False
            raise
        if not columns <= present:
            return False
    return True


def _ashes(raw: str, ashes: dict[str, str]) -> tuple[str, ...]:
    try:
        values = json.loads(raw)
    except (ValueError, TypeError):
        return ()
    if not isinstance(values, list):
        return ()
    return tuple(ashes[v] for v in values if isinstance(v, str) and v in ashes)


def _groups(db: sqlite3.Connection, schema: str, build: str) -> dict[SkillOwnerHit, set[str]]:
    # Keep one copy of each ID. A join to multiple copies of the overlay entity
    # view would expand the same baseline patches for thousands of edges.
    ids: dict[str, dict[str, str]] = defaultdict(dict)
    for key, kind in db.execute(
        f"SELECT entity_id, entity_type FROM {schema}.entities WHERE build_id=? "
        "AND entity_type IN ('weapon','shield','skill','ash_of_war')", (build,),
    ):
        ids[kind][key] = key
    equipment = ids["weapon"] | ids["shield"]
    slots: dict[str, tuple[str, bool] | None] = {}
    candidates: dict[SkillOwnerHit, set[str]] = defaultdict(set)
    decoded: dict[str, tuple[str, ...]] = {}
    # Read in owner order to reuse the existing weapon index and overlay source pages.
    rows = db.execute(
        f"""
        SELECT weapon_entity_id, skill_entity_id, slot_role, is_replaceable, gem_entity_ids_json
        FROM {schema}.weapon_skill_relations
        WHERE build_id=? AND resolution_status='resolved'
          AND CASE WHEN json_valid(source_refs_json) THEN length(trim(coalesce(
              json_extract(source_refs_json,'$[0].source_id'),json_extract(source_refs_json,'$[0].i')
          )))>0 END
          AND ((slot_role='default_active' AND binding_kind IN ('built_in','variant')
                AND is_default=1 AND is_primary=1 AND is_replaceable IN (0,1))
            OR (slot_role='compatible_candidate' AND binding_kind='ash_compatible'
                AND is_default=0 AND is_primary=0 AND is_replaceable=1
                AND length(trim(compatibility_category))>0))
        ORDER BY weapon_entity_id
        """, (build,),
    )
    for owner, target, role, replaceable, raw in rows:
        weapon = equipment.get(owner)
        skill = ids["skill"].get(target)
        if not weapon or not skill:
            continue
        if role == "default_active":
            slot = (skill, bool(replaceable))
            if slots.setdefault(weapon, slot) != slot:
                slots[weapon] = None
        else:
            if raw not in decoded:
                decoded[raw] = _ashes(raw, ids["ash_of_war"])
            for ash in decoded[raw]:
                candidates[SkillOwnerHit("compatible", skill, ash)].add(weapon)

    # Mirror the standard equipment constraints: one default per owner, a
    # replaceable slot for candidates, and a single skill per ash.
    groups: dict[SkillOwnerHit, set[str]] = defaultdict(set)
    swappable: set[str] = set()
    for weapon, slot in slots.items():
        if slot is not None:
            groups[SkillOwnerHit("default", slot[0])].add(weapon)
            if slot[1]:
                swappable.add(weapon)
    ash_skills: dict[str, str | None] = {}
    for hit, owners in candidates.items():
        owners.intersection_update(swappable)
        if owners and hit.ash_id and ash_skills.setdefault(hit.ash_id, hit.skill_id) != hit.skill_id:
            ash_skills[hit.ash_id] = None
    for hit, owners in candidates.items():
        if owners and hit.ash_id and ash_skills[hit.ash_id] == hit.skill_id:
            groups[hit] = owners
    return groups


@dataclass(frozen=True, slots=True)
class SkillOwnerIndex:
    owners: dict[SkillOwnerHit, tuple[str, ...]]
    by_id: dict[str, tuple[SkillOwnerHit, ...]]
    available: frozenset[_BindingMode]

    @classmethod
    def load(cls, db: sqlite3.Connection, build: str, *, overlay: bool) -> SkillOwnerIndex:
        # Qualify both reads so a missing TEMP view can never expose an attached baseline.
        schema = "temp" if overlay else "main"
        if not _has_schema(db, schema):
            return cls({}, {}, frozenset())
        groups = _groups(db, schema, build)
        by_id: dict[str, list[SkillOwnerHit]] = defaultdict(list)
        for hit in groups:
            by_id[hit.skill_id].append(hit)
            if hit.ash_id:
                by_id[hit.ash_id].append(hit)
        return cls(
            {hit: tuple(sorted(owners)) for hit, owners in groups.items()},
            {key: tuple(hits) for key, hits in by_id.items()},
            frozenset(hit.mode for hit in groups),
        )

    def ashes_for_weapon(self, weapon_id: str) -> frozenset[str] | None:
        if "compatible" not in self.available:
            return None
        return frozenset(
            hit.ash_id for hit, owners in self.owners.items() if hit.ash_id and weapon_id in owners
        )

    def find(
        self, ids: set[str], mode: SkillOwnerMode,
    ) -> dict[str, tuple[SkillOwnerHit, ...]] | None:
        modes = set(self.available)
        if mode != "any":
            modes.intersection_update((mode,))
        if all(key.startswith("er:gem:") for key in ids):
            modes.discard("default")
        if not modes:
            return None
        hits = {hit for key in ids for hit in self.by_id.get(key, ()) if hit.mode in modes}
        if len(hits) == 1:
            hit = next(iter(hits))
            return dict.fromkeys(self.owners[hit], (hit,))
        found: dict[str, list[SkillOwnerHit]] = defaultdict(list)
        for hit in sorted(hits, key=lambda h: (h.mode != "default", h.skill_id, h.ash_id or "")):
            for owner in self.owners[hit]:
                found[owner].append(hit)
        return {key: tuple(matches) for key, matches in found.items()}
