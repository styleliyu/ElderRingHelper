"""Bidirectional weapon skill bindings from the active detail release only."""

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


@dataclass(frozen=True, slots=True)
class SkillBinding:
    weapon_id: str
    hit: SkillOwnerHit
    replaceable: bool
    replacement_basis: Literal["slot", "infusion_enabled"] = "slot"


_REQUIRED = {
    "entities": {"build_id", "entity_id", "entity_type"},
    "weapon_skill_relations": {
        "build_id", "weapon_entity_id", "skill_entity_id", "binding_kind", "slot_role",
        "is_primary", "is_default", "is_replaceable", "resolution_status",
        "compatibility_category", "gem_entity_ids_json", "source_refs_json",
    },
}


def _has_schema(db: sqlite3.Connection, schema: str, required: dict[str, set[str]]) -> bool:
    for table, columns in required.items():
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


def _has_fact_sources(raw: str) -> bool:
    try:
        refs = json.loads(raw)
    except (TypeError, ValueError):
        return False
    if not isinstance(refs, list) or not refs:
        return False
    for ref in refs:
        if not isinstance(ref, dict):
            return False
        source = ref.get("source_id", ref.get("i"))
        if not isinstance(source, str) or not source.strip() or ref.get("kind", "fact") != "fact":
            return False
        if ref.get("reviewed", True) is not True or ref.get("withdrawn", False) is not False:
            return False
        if "uses" in ref and (not isinstance(ref["uses"], list) or "local" not in ref["uses"]):
            return False
    return True


def _infusible_members(
    db: sqlite3.Connection, schema: str, build: str, members: set[str],
) -> set[str]:
    if not members:
        return set()
    fields = {"build_id", "entity_id", "detail_kind", "computed_json", "source_refs_json"}
    if not _has_schema(db, schema, {"detail_records": fields}):
        return set()
    confirmed, denied = set(), set()
    for member, enabled, refs in db.execute(
        f"""
        SELECT entity_id, CASE WHEN json_valid(computed_json)
            THEN json_type(computed_json, '$.inputs.infusion_enabled') END, source_refs_json
        FROM {schema}.detail_records WHERE build_id=? AND detail_kind IN ('weapon','shield')
        """, (build,),
    ):
        if member in members:
            if enabled == "true" and _has_fact_sources(refs):
                confirmed.add(member)
            else:
                denied.add(member)
    return confirmed - denied


def _groups(
    db: sqlite3.Connection, schema: str, build: str,
) -> tuple[dict[SkillOwnerHit, set[str]], frozenset[str], frozenset[str]]:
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
    parameter_slots: set[str] = set()
    candidates: dict[SkillOwnerHit, set[str]] = defaultdict(set)
    decoded: dict[str, tuple[str, ...]] = {}
    # Read in owner order to reuse the existing weapon index and overlay source pages.
    rows = db.execute(
        f"""
        SELECT weapon_entity_id, skill_entity_id, slot_role, is_replaceable,
               gem_entity_ids_json, source_refs_json, compatibility_category
        FROM {schema}.weapon_skill_relations
        WHERE build_id=? AND resolution_status='resolved'
          AND ((slot_role='default_active' AND binding_kind IN ('built_in','variant')
                AND is_default=1 AND is_primary=1 AND is_replaceable IN (0,1))
            OR (slot_role='compatible_candidate' AND binding_kind='ash_compatible'
                AND is_default=0 AND is_primary=0 AND is_replaceable=1
                AND length(trim(compatibility_category))>0))
        ORDER BY weapon_entity_id
        """, (build,),
    )
    for owner, target, role, replaceable, raw, sources, category in rows:
        weapon = equipment.get(owner)
        skill = ids["skill"].get(target)
        if not weapon or not skill or not _has_fact_sources(sources):
            continue
        if role == "default_active":
            slot = (skill, bool(replaceable))
            if slots.setdefault(weapon, slot) != slot:
                slots[weapon] = None
            if not replaceable and category == "current_parameter_configuration":
                parameter_slots.add(weapon)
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
    # Convergence leaves the slot flag unset. As in entry detail, use the exact
    # member's infusion flag for display only, never to admit an ash candidate.
    infusible = _infusible_members(db, schema, build, parameter_slots)
    return groups, frozenset(swappable), frozenset(infusible)


@dataclass(frozen=True, slots=True)
class SkillOwnerIndex:
    owners: dict[SkillOwnerHit, tuple[str, ...]]
    by_id: dict[str, tuple[SkillOwnerHit, ...]]
    available: frozenset[_BindingMode]
    by_weapon: dict[str, tuple[SkillOwnerHit, ...]]
    swappable: frozenset[str]
    infusible: frozenset[str]

    @classmethod
    def load(cls, db: sqlite3.Connection, build: str, *, overlay: bool) -> SkillOwnerIndex:
        # Qualify both reads so a missing TEMP view can never expose an attached baseline.
        schema = "temp" if overlay else "main"
        if not _has_schema(db, schema, _REQUIRED):
            return cls({}, {}, frozenset(), {}, frozenset(), frozenset())
        groups, swappable, infusible = _groups(db, schema, build)
        by_id: dict[str, list[SkillOwnerHit]] = defaultdict(list)
        by_weapon: dict[str, list[SkillOwnerHit]] = defaultdict(list)
        for hit, weapons in groups.items():
            for weapon in weapons:
                by_weapon[weapon].append(hit)
            by_id[hit.skill_id].append(hit)
            if hit.ash_id:
                by_id[hit.ash_id].append(hit)
        return cls(
            {hit: tuple(sorted(owners)) for hit, owners in groups.items()},
            {key: tuple(hits) for key, hits in by_id.items()},
            frozenset(hit.mode for hit in groups),
            {key: tuple(hits) for key, hits in by_weapon.items()},
            swappable,
            infusible,
        )

    def bindings(
        self, members: set[str], *, incoming: bool, compatible: bool,
    ) -> tuple[SkillBinding, ...] | None:
        mode: _BindingMode = "compatible" if compatible else "default"
        if mode not in self.available:
            return None
        if incoming:
            matches = self.find(members, mode)
            if matches is None:
                return None
        else:
            matches = {member: self.by_weapon.get(member, ()) for member in members}
        return tuple(
            SkillBinding(owner, hit, owner in self.swappable or owner in self.infusible,
                         "infusion_enabled" if owner in self.infusible else "slot")
            for owner, hits in matches.items() for hit in hits if hit.mode == mode
        )

    def ashes_for_weapon(self, weapon_id: str) -> frozenset[str] | None:
        if "compatible" not in self.available:
            return None
        return frozenset(hit.ash_id for hit in self.by_weapon.get(weapon_id, ()) if hit.ash_id)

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
