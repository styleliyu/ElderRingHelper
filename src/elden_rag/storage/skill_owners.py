"""Bidirectional weapon skill bindings from the active detail release only."""

from __future__ import annotations

from collections import defaultdict
from collections.abc import Mapping
from dataclasses import dataclass, field, replace
from functools import lru_cache
import json
import os
import sqlite3
from typing import TYPE_CHECKING, Literal

if TYPE_CHECKING:
    from elden_rag.storage.repository import ReadOnlyRepository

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


def _allowed(value: Mapping) -> bool:
    if not isinstance(value, Mapping):
        return False
    uses = value.get("uses")
    return (
        value.get("visibility", "local_only") == "local_only" and value.get("public_only", False) is False
        and value.get("display_allowed", True) is True and value.get("unknown", False) is False
        and value.get("availability", "available") in ("available", "partial")
        and value.get("revoked", False) is False and value.get("withdrawn", False) is False
        and value.get("reviewed", True) is True
        and ("uses" not in value or isinstance(uses, list) and "local" in uses
             and all(isinstance(item, str) for item in uses))
    )


def _snapshot(repo: ReadOnlyRepository) -> tuple | None:
    """Use the connection already protected by the repository lock, including its TEMP views."""
    if repo._closed or repo.public_only or getattr(repo, "is_mod_guide", False):
        return None
    manifest, build = repo.manifest, repo.build_id
    if not build or manifest.get("active_build_id") != build or manifest.get("build_id", build) != build:
        return None
    options = manifest.get("options", {})
    peer = manifest.get("rag_baseline", {})
    base = manifest.get("overlay_base", {})
    if not all(_allowed(scope) for scope in (manifest, options, peer, base)):
        return None
    db = repo._connection
    overlay = getattr(repo, "_overlay_mode", False)
    actual = getattr(repo, "_overlay_base_info", None)
    version = options.get("detail_game_version")
    if version is not None and (not isinstance(version, str) or not version.strip()):
        return None
    if bool(base) != bool(actual):
        return None
    if actual:
        fields = ("build_id", "database_sha256", "release", "baseline_manifest_sha256")
        if not overlay or not _allowed(actual) or any(base.get(key) != actual.get(key) for key in fields):
            return None
        defaults = getattr(repo, "_overlay_source_defaults", None)
        if defaults != actual.get("source_defaults") or defaults is not None and (
            not _allowed(defaults) or defaults.get("kind", "fact") != "fact"
            or (version and defaults.get("game_version", version) != version)
        ):
            return None
    identity = getattr(repo, "verified_database_identity", None)
    path = getattr(repo, "database_path", None)
    versions = ()
    if path is not None:
        if manifest.get("database_sha256") and identity is None:
            return None
        if identity is not None and not actual:
            info = os.stat(path)
            if (info.st_dev, info.st_ino, info.st_size, info.st_mtime_ns) != identity:
                return None
        # An external WAL commit need not update the main file's modification time.
        versions = (db.execute("PRAGMA main.data_version").fetchone()[0],)
    if overlay:
        versions += (db.execute("PRAGMA temp.schema_version").fetchone()[0],)
        if actual:
            if not repo._worker_files_unchanged():
                return None
            versions += (db.execute("PRAGMA base.data_version").fetchone()[0],)
    return (
        db, build, overlay, identity, db.total_changes, db.in_transaction, versions,
        manifest.get("database_sha256"), manifest.get("manifest_sha256"), version,
        peer.get("build_id"), peer.get("database_sha256"), base.get("build_id"), base.get("database_sha256"),
    )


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


def _unique(pairs: list[tuple[str, object]]) -> dict:
    values = dict(pairs)
    if len(pairs) != len(values):
        raise ValueError("ambiguous skill evidence")
    return values


def _invalid_constant(_value: str) -> None:
    raise ValueError("invalid JSON number")


def _decode(raw: str) -> object:
    if not isinstance(raw, str):
        return None
    try:
        return json.loads(raw, object_pairs_hook=_unique, parse_constant=_invalid_constant)
    except (ValueError, RecursionError):
        return None


def _ashes(raw: str, ashes: dict[str, str]) -> tuple[str, ...]:
    values = _decode(raw)
    if not isinstance(values, list):
        return ()
    return tuple(ashes[v] for v in values if isinstance(v, str) and v in ashes)


def _fact_sources(raw: str) -> list[dict] | None:
    return _validated_refs(_decode(raw))


def _validated_refs(refs: object) -> list[dict] | None:
    if not isinstance(refs, list) or not refs:
        return None
    for ref in refs:
        if not isinstance(ref, dict) or not _allowed(ref) or ref.get("kind", "fact") != "fact":
            return None
        source = ref.get("source_id", ref.get("i"))
        if not isinstance(source, str) or not source.strip() or ref.get("i", source) != source:
            return None
        if "revision" in ref and (not isinstance(ref["revision"], str) or not ref["revision"].strip()):
            return None
    return refs


def _has_fact_sources(raw: str) -> bool:
    """Validate standalone relation evidence for link review."""
    return _fact_sources(raw) is not None


def _bound(
    refs: list[dict] | None, build: str, owner: str, skill: str | None = None, gems: tuple[str, ...] = (),
    version: str | None = None,
) -> bool:
    # Shared proof bytes do not imply shared owners. THT groups all gems for a skill,
    # retaining the first gem's citation, while inherited rows can cite the weapon alone.
    if not refs:
        return False
    for ref in refs:
        if (ref.get("build_id", build) != build or ref.get("weapon_entity_id", owner) != owner
                or ref.get("member_id", owner) != owner or ref.get("skill_entity_id", skill) != skill):
            return False
        source = ref.get("source_id") or ref["i"]
        if version and "game_version" in ref:
            # Convergence relation citations use the release without the regulation suffix.
            # Inherited vanilla relation citations can instead describe the executable.
            if source.startswith("convergence:"):
                if ref["game_version"] not in (version, version.partition("/")[0]):
                    return False
            elif (skill is None or source.startswith("the-hollow-throne:")) and ref["game_version"] != version:
                return False
        table = ref.get("table", ref.get("t"))
        record = ref.get("record_id")
        if source.startswith(("convergence:", "the-hollow-throne:")):
            dataset, _, tail = source.partition(":")
            if ref.get("dataset", dataset) != dataset or ref.get("dataset_id", dataset) != dataset:
                return False
            name, _, number = tail.partition(":")
            if name in ("EquipParamWeapon", "SwordArtsParam", "EquipParamGem"):
                if table not in (None, name) or record not in (None, number):
                    return False
                table, record = name, number
        if table not in ("EquipParamWeapon", "SwordArtsParam", "EquipParamGem"):
            continue
        ids = ref.get("record_ids", ref.get("r", [record]))
        if (not isinstance(ids, list) or len(ids) != 1 or not isinstance(ids[0], str)
                or (record is not None and ids != [record]) or ref.get("t", table) != table or ref.get("r", ids) != ids):
            return False
        if table == "EquipParamWeapon" and owner != "er:weapon:" + ids[0]:
            return False
        if table == "SwordArtsParam" and skill != "er:skill:" + ids[0]:
            return False
        if table == "EquipParamGem" and "er:gem:" + ids[0] not in gems:
            return False
    return True


def _infusion(raw: str, sources: str, build: str, owner: str, version: str | None) -> bool:
    computed = _decode(raw)
    if not isinstance(computed, dict):
        return False
    inputs = computed.get("inputs")
    if (not isinstance(inputs, dict) or inputs.get("infusion_enabled") is not True
            or inputs.get("parameter_configuration", owner.rsplit(":", 1)[-1]) != owner.rsplit(":", 1)[-1]):
        return False
    for scope in (computed, inputs):
        if (not _allowed(scope) or scope.get("build_id", build) != build or scope.get("member_id", owner) != owner
                or scope.get("entity_id", owner) != owner or scope.get("context", "shared") != "shared"
                or (version and scope.get("game_version", version) != version)):
            return False
        if "source_refs" in scope:
            refs = _validated_refs(scope["source_refs"])
            if not _bound(refs, build, owner, version=version):
                return False
    return _bound(_fact_sources(sources), build, owner, version=version)


def _infusible_members(
    db: sqlite3.Connection, schema: str, build: str, members: dict[str, str], version: str | None,
) -> set[str]:
    if not members:
        return set()
    fields = {"build_id", "entity_id", "detail_kind", "computed_json", "source_refs_json"}
    columns = {row[1] for row in db.execute(f"PRAGMA {schema}.table_info(detail_records)")}
    if not fields <= columns:
        return set()
    filters = ["build_id=?", "entity_id IN (SELECT value FROM json_each(?))", "detail_kind IN ('weapon','shield')"]
    args = [build, json.dumps(list(members))]
    for name, value in (("game_version", version), ("context", "shared"), ("visibility", "local_only")):
        if name in columns and value:
            filters.append(f"{name}=?")
            args.append(value)
    # Project the inputs and their enclosing policy without copying full matrices to Python.
    confirmed, denied = set(), set()
    for member, kind, raw, refs in db.execute(
        f"""
        SELECT entity_id, detail_kind, CASE WHEN json_valid(computed_json)
            THEN json_remove(computed_json, '$.equipment') END, source_refs_json
        FROM {schema}.detail_records WHERE {" AND ".join(filters)}
        """, args,
    ):
        if members[member] == kind and _infusion(raw, refs, build, member, version):
            confirmed.add(member)
        else:
            denied.add(member)
    return confirmed - denied


def _groups(
    db: sqlite3.Connection, schema: str, build: str, version: str | None,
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
    sources_for = lru_cache(maxsize=128)(_fact_sources)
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
        if not weapon or not skill:
            continue
        if role == "compatible_candidate" and raw not in decoded:
            decoded[raw] = _ashes(raw, ids["ash_of_war"])
        gems = decoded[raw] if role == "compatible_candidate" else ()
        if not _bound(sources_for(sources), build, weapon, skill, gems, version):
            continue
        if role == "default_active":
            slot = (skill, bool(replaceable))
            if slots.setdefault(weapon, slot) != slot:
                slots[weapon] = None
            if not replaceable and category == "current_parameter_configuration":
                parameter_slots.add(weapon)
        else:
            for ash in gems:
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
    kinds = {key: "shield" if key in ids["shield"] else "weapon" for key in parameter_slots if slots[key]}
    infusible = _infusible_members(db, schema, build, kinds, version)
    return groups, frozenset(swappable), frozenset(infusible)


@dataclass(frozen=True, slots=True)
class SkillOwnerIndex:
    owners: dict[SkillOwnerHit, tuple[str, ...]]
    by_id: dict[str, tuple[SkillOwnerHit, ...]]
    available: frozenset[_BindingMode]
    by_weapon: dict[str, tuple[SkillOwnerHit, ...]]
    swappable: frozenset[str]
    infusible: frozenset[str]
    _stamp: tuple | None = field(default=None, repr=False, compare=False)

    @classmethod
    def for_repository(cls, repository: ReadOnlyRepository, previous: SkillOwnerIndex | None) -> SkillOwnerIndex:
        """Reuse only this active release. A failed or interrupted load is never a cached answer."""
        try:
            stamp = _snapshot(repository)
            if stamp is not None:
                # ROLLBACK TO can undo a write without changing total_changes, data_version
                # or in_transaction. Even query_only may have been set after that write.
                reusable = not repository._connection.in_transaction
                if reusable and previous is not None and previous._stamp == stamp:
                    return previous
                version = repository.manifest.get("options", {}).get("detail_game_version")
                index = cls._read(repository._connection, repository.build_id,
                                  getattr(repository, "_overlay_mode", False), version)
                if stamp == _snapshot(repository):
                    return replace(index, _stamp=stamp) if reusable else index
        except (OSError, sqlite3.Error, RuntimeError):
            pass
        return cls({}, {}, frozenset(), {}, frozenset(), frozenset())

    @classmethod
    def load(cls, db: sqlite3.Connection, build: str, *, overlay: bool) -> SkillOwnerIndex:
        return cls._read(db, build, overlay, None)

    @classmethod
    def _read(cls, db: sqlite3.Connection, build: str, overlay: bool, version: str | None) -> SkillOwnerIndex:
        # Qualify both reads so a missing TEMP view can never expose an attached baseline.
        schema = "temp" if overlay else "main"
        if not _has_schema(db, schema, _REQUIRED):
            return cls({}, {}, frozenset(), {}, frozenset(), frozenset())
        groups, swappable, infusible = _groups(db, schema, build, version)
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
            matches = {member: self.by_weapon.get(member, ()) for member in sorted(members)}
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
