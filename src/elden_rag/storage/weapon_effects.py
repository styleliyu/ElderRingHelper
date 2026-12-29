"""Local weapon flags bound to the selected vanilla matrix coordinate."""
from __future__ import annotations

from collections.abc import Mapping
from dataclasses import dataclass, field, replace
import json
from pathlib import Path
import re
import sqlite3
import stat
from threading import Lock
from typing import Any
from weakref import ref
from xml.etree import ElementTree as ET

from elden_rag.domain.detail_mechanics import EQUIPMENT_PROJECTION_VERSION
from elden_rag.storage import weapon_ashes, weapon_correction, weapon_spell_power
from elden_rag.storage.detail_repository import DetailReadOnlyRepository
from elden_rag.storage.equipment_sources import iter_equipment_source_rows
from elden_rag.storage.map_points import _file
from elden_rag.storage.map_routes import _local_record
from elden_rag.storage.overlay import canonical_json, file_identity, sha256_text
from elden_rag.storage.scaling_rows import UpgradeSeries
from elden_rag.storage.weapon_matrix import AFFINITIES, _parameters, read_matrix_sources, vanilla_matrix_version


_VERSION = "1.17.1"
_DETAIL = ("p5-41657e2e69d7897f", "34d2d1756423d4c52c6c918b8a75c91bad50bef8320b3f1fc2ba83aadc5feaed")
_RAG = ("p1-d2fe4baf7e0b5b1e", "3f5f2275d8f6d828d9befcd9fbf70f7e3b8fc036ddb27e557c6806a27bbd1a74")
_SOURCE_KEY = "e080da39762752d9ec06dc06edb7949d7e8d388c259b5ed8294faca01a220087"
_MANIFEST = "data/sources/detail-structured/source_manifest.json"
_MANIFEST_SHA = "82c2406a4e127f0fef77d263f4cdad38a4530e798bdd1f78ea34bef59b32d193"
_WEAPONS = "data/sources/eldenring-local-params/extracted/EquipParamWeapon.param.xml"
_REVISIONS = {
    "EquipParamWeapon": "sha256:7778ca9fb267a32c4c48ce6a781c43941b68da0d8bb242c38451b64a24d25b6c",
    "ReinforceParamWeapon": "sha256:824f70460be2395837bfa6d768eec32b90df29f5000463dc1211216888d993fc",
    "SpEffectParam": "sha256:132f1e1ef97f79c7ebe7006f7e3aeef6af561f4989b48b6d225c78ffad9a33e6",
}
_BITS = ("isEnhance", "isDualBlade", "bothHandEquipable", "enableMagic", "enableMiracle", "rightHandEquipable")
_FIELDS = {**dict.fromkeys(_BITS, "u8"), "reinforceTypeId": "s16", "swordArtsParamId": "s32"}
_MOTION = {
    "behaviorVariationId": "s32", "wepmotionCategory": "u8", "wepmotionOneHandId": "u8",
    "wepmotionBothHandId": "u8",
}
_OPTIONAL_FIELDS = _MOTION | weapon_ashes.WEAPON_FIELDS | weapon_correction.WEAPON_FIELDS
_INVALID = (AttributeError, KeyError, OSError, RuntimeError, TypeError, ValueError, sqlite3.Error, ET.ParseError)
_Rows = dict[str, dict[str, int]]
_Files = tuple[tuple[int, ...], ...]


@dataclass(frozen=True, slots=True)
class WeaponEffectPoint:
    member_id: str
    parameter_id: str
    revision: str
    enhance: bool
    paired: bool
    two_hand: bool
    sorcery: bool
    incantation: bool
    skill_id: int
    right_hand: bool
    same_motion: bool = False
    affinity: str = "standard"
    # Keep the originally checked coordinate so an edited copy cannot reuse its approval.
    _ash_proof: tuple = field(default=(), repr=False, compare=False)
    attack_scaling: weapon_correction.AttackScaling | None = field(default=None, repr=False, compare=False)
    status_scaling: weapon_correction.StatusScaling | None = field(default=None, repr=False, compare=False)
    two_hand_eligible: bool = False
    spell_scaling: weapon_correction.SpellScaling | None = field(default=None, repr=False, compare=False)


def _mount(repo: DetailReadOnlyRepository) -> tuple:
    return ref(repo), repo.verified_database_identity, repo._ro_conn().total_changes


def _approved(repo: DetailReadOnlyRepository) -> bool:
    manifest = repo.manifest
    baseline = manifest["rag_baseline"]
    if (repo._closed or vanilla_matrix_version(repo) != _VERSION or manifest.get("overlay_base") is not None
            or (repo.build_id, manifest["database_sha256"]) != _DETAIL
            or (baseline["build_id"], baseline["database_sha256"]) != _RAG
            or not all(_local_record(row) for row in (manifest, manifest["options"], baseline))
            or repo.verified_database_identity is None
            or repo.verified_database_identity != file_identity(repo.database_path)):
        return False
    records = repo._ro_conn().execute("""
        SELECT source_key,source_id,kind,path,revision,captured_at,game_version,license,usage_restrictions
        FROM sources WHERE build_id=? AND source_id='local_regulation' AND kind='fact'
          AND game_version=? AND dataset IS NULL LIMIT 2
    """, (repo.build_id, _VERSION)).fetchall()
    if len(records) != 1:
        return False
    source = dict(records[0])
    return source.pop("source_key") == _SOURCE_KEY == sha256_text(canonical_json(source))


def _identity(path: Path) -> tuple[int, ...]:
    # _file checks the complete resolved path and digest on every new identity.
    if path.drive.startswith("\\\\") or ".." in path.parts:
        raise ValueError("invalid weapon source path")
    info = path.lstat()
    if not stat.S_ISREG(info.st_mode):
        raise ValueError("expected a local weapon source")
    return info.st_dev, info.st_ino, info.st_size, info.st_mtime_ns, info.st_ctime_ns


def _index(manifest: Path, weapons: Path) -> _Rows:
    info = json.loads(_file(manifest, _MANIFEST_SHA))
    tables = [t for t in info["tables"] if t["name"] in _REVISIONS]
    if (info["canonical_source"]["regulation_version_code"] != 11711000
            or len(tables) != len(_REVISIONS)
            or {t["name"]: "sha256:" + t["sha256"] for t in tables} != _REVISIONS):
        raise ValueError("unverified weapon snapshot")
    table = next(t for t in tables if t["name"] == "EquipParamWeapon")
    if table["path"] != _WEAPONS or not 0 < table["rows"] <= 4096:
        raise ValueError("invalid weapon table")
    root = ET.fromstring(_file(weapons, table["sha256"]))
    defaults = {}
    optional: dict[str, str | None] = {}
    for field in root.findall("./fields/field"):
        name = field.get("name")
        if name in _OPTIONAL_FIELDS:
            valid = name not in optional and field.get("type") == _OPTIONAL_FIELDS[name]
            optional[name] = field.get("defaultValue") if valid else None
            continue
        if name not in _FIELDS:
            continue
        if name in defaults or field.get("type") != _FIELDS[name]:
            raise ValueError("ambiguous weapon field")
        defaults[name] = field.attrib["defaultValue"]
    if defaults.keys() != _FIELDS.keys():
        raise ValueError("missing weapon fields")

    result = {}
    for row in root.findall("./rows/row"):
        key = row.attrib["id"]
        if key in result or not re.fullmatch("[0-9]{1,10}", key):
            raise ValueError("invalid weapon row")
        values = {name: row.get(name, default) for name, default in defaults.items()}
        if (any(values[name] not in ("0", "1") for name in _BITS)
                or not re.fullmatch("[0-9]{1,10}", values["swordArtsParamId"])
                or not re.fullmatch("[0-9]{1,5}", values["reinforceTypeId"])):
            raise ValueError("invalid weapon flags")
        parsed = {name: int(value) for name, value in values.items()}
        for name, default in optional.items():
            if default is not None and re.fullmatch("[0-9]{1,10}", raw := row.get(name, default)):
                parsed[name] = int(raw)
        result[key] = parsed
    if len(result) != table["rows"]:
        raise ValueError("incomplete weapon table")
    return result


def _valid_members(members: tuple[str, ...]) -> bool:
    return bool(members and isinstance(members, tuple) and len(set(members)) == len(members)
                and all(re.fullmatch(r"er:weapon:[0-9]{1,10}", member) for member in members))


def _point(
    rows: _Rows, member: str, affinity: str, level: int, sources: tuple[tuple[str, str, str], ...],
) -> WeaponEffectPoint | None:
    if any(table not in _REVISIONS or revision != _REVISIONS[table] for table, _, revision in sources):
        return None
    parameters = [key for table, key, _ in sources if table == "EquipParamWeapon"]
    levels = [key for table, key, _ in sources if table == "ReinforceParamWeapon"]
    if len(parameters) != 1 or len(levels) != 1:
        return None
    row = rows.get(parameters[0])
    if row is None or levels[0] != str(row["reinforceTypeId"] + level):
        return None
    base = rows.get(member.removeprefix("er:weapon:"), {})
    two_hand = bool(
        row.get("wepType") in weapon_correction.TWO_HAND_MELEE and row.get("wepType") == base.get("wepType")
        and member == f"er:weapon:{row.get('originEquipWep')}"
        and row["bothHandEquipable"] and row["rightHandEquipable"]
        and not (row["isDualBlade"] or row["enableMagic"] or row["enableMiracle"])
    )
    return WeaponEffectPoint(
        member_id=member, parameter_id=parameters[0], revision=_REVISIONS["EquipParamWeapon"],
        enhance=bool(row["isEnhance"]), paired=bool(row["isDualBlade"]),
        two_hand=bool(row["bothHandEquipable"]), sorcery=bool(row["enableMagic"]),
        incantation=bool(row["enableMiracle"]), skill_id=row["swordArtsParamId"],
        right_hand=bool(row["rightHandEquipable"]), affinity=affinity,
        two_hand_eligible=two_hand,
        same_motion=all(name in row and row[name] == base.get(name) for name in (*_MOTION, "isDualBlade")),
    )


def _enchantable(
    repository: DetailReadOnlyRepository, members: tuple[str, ...], rows: _Rows,
) -> tuple[WeaponEffectPoint, ...] | None:
    def needs_validation(row: Mapping[str, Any]) -> bool:
        # Never admit evidence through this shortcut. A higher level with the
        # pinned parameter pair cannot contradict a verified +0 on that track.
        level = row["upgrade_level"]
        refs = row.get("source_refs")
        if not level or not isinstance(refs, list) or len(refs) < 2:
            return True
        weapon, reinforcement = refs[0], refs[1]
        if (not isinstance(weapon, dict) or not isinstance(reinforcement, dict)
                or weapon.get("table") != "EquipParamWeapon" or reinforcement.get("table") != "ReinforceParamWeapon"
                or weapon.get("revision") != _REVISIONS["EquipParamWeapon"]
                or reinforcement.get("revision") != _REVISIONS["ReinforceParamWeapon"]):
            return True
        parameter = rows.get(weapon.get("record_id"))
        return parameter is None or reinforcement.get("record_id") != str(parameter["reinforceTypeId"] + level)

    tracks: dict[tuple[str, str], UpgradeSeries] = {}
    points: dict[tuple[str, str], WeaponEffectPoint] = {}
    for (member, _, affinity, level), _, refs in iter_equipment_source_rows(
        repository, members, ("shared",), required_schema=EQUIPMENT_PROJECTION_VERSION,
        weapon_only=True, row_filter=needs_validation,
    ):
        if affinity not in AFFINITIES or level is None or level > 25:
            continue
        key = member, affinity
        if key not in tracks:
            tracks[key] = UpgradeSeries()
        if level and not refs:
            continue
        ids = _parameters(member, affinity, refs)
        if ids is None:
            if level == 0:
                return None
            continue
        tracks[key].add(level, refs, ids)
        if level == 0:
            sources = tuple((r["table"], r["record_id"], r["revision"]) for r in refs)
            point = _point(rows, member, affinity, level, sources)
            if point is None:
                return None
            points[key] = point

    if (points.keys() != tracks.keys() or any(not track.valid for track in tracks.values())
            or {owner for owner, _ in points} != set(members)):
        return None
    ordered = sorted(points, key=lambda k: (k[0], AFFINITIES.index(k[1])))
    return tuple(points[key] for key in ordered if points[key].enhance)


class WeaponEffectReader:
    """Share the approved parameter table and one reverse projection within an app."""

    def __init__(self, project_root: Path) -> None:
        self._root = project_root.absolute()
        self._files = (self._root / _MANIFEST, self._root / _WEAPONS)
        self._lock = Lock()
        self._identity: _Files | None = None
        self._rows: _Rows = {}
        self._gem_file = self._root / weapon_ashes.GEM_FILE
        self._gem_identity: _Files | None = None
        self._gems: dict[str, weapon_ashes.Ash] = {}
        self._spell_files = (self._files[0], *(self._root / path for path in weapon_spell_power.FILES.values()))
        self._spell_identity: _Files | None = None
        self._bonuses: dict[str, weapon_spell_power.SpellBonus] = {}
        self._edges_mount: tuple | None = None
        self._reverse_lock = Lock()
        self._reverse: tuple[tuple, tuple[WeaponEffectPoint, ...]] | None = None

    @property
    def weapon_revision(self) -> str:
        return _REVISIONS["EquipParamWeapon"]

    def _table(self) -> tuple[_Files, _Rows]:
        with self._lock:
            current = tuple(_identity(path) for path in self._files)
            if current != self._identity:
                rows = _index(*self._files)
                if current != tuple(_identity(path) for path in self._files):
                    raise ValueError("weapon source changed while loading")
                self._rows, self._identity = rows, current
            return current, self._rows

    def spell_bonuses(
        self, repository: DetailReadOnlyRepository, spells: tuple[str, ...],
    ) -> dict[str, weapon_spell_power.SpellBonus]:
        """Only enrich visible enchantments with a matching Magic cost record."""
        try:
            if not spells or not _approved(repository):
                return {}
            mount = _mount(repository)
            with self._lock:
                files = tuple(_identity(path) for path in self._spell_files)
                if self._spell_identity != files:
                    rows = weapon_spell_power.read_bonuses(self._root, self._files[0], _MANIFEST_SHA)
                    if files != tuple(_identity(path) for path in self._spell_files):
                        return {}
                    self._bonuses, self._spell_identity = rows, files
                result = {key: self._bonuses[key] for key in spells if key in self._bonuses}
            if _mount(repository) == mount and _approved(repository):
                return result
        except _INVALID:
            return {}
        return {}

    def compatible_ashes(
        self, repository: DetailReadOnlyRepository, point: WeaponEffectPoint,
    ) -> tuple[tuple[str, str], ...] | None:
        """Use a point from read(). None means unavailable, () means no eligible alternatives."""
        try:
            if not isinstance(point, WeaponEffectPoint) or not point._ash_proof or not _approved(repository):
                return None
            mount = _mount(repository)
            files, rows = self._table()
            if point._ash_proof != (mount, files, point) or point.revision != self.weapon_revision:
                return None
            gem_identity = files[0], _identity(self._gem_file)
            with self._lock:
                if mount != self._edges_mount:
                    if not weapon_ashes.verified_edges(repository) or _mount(repository) != mount:
                        return None
                    self._edges_mount = mount
                if gem_identity != self._gem_identity:
                    gems = weapon_ashes.read_ashes(self._files[0], _MANIFEST_SHA, self._gem_file)
                    if gem_identity != (_identity(self._files[0]), _identity(self._gem_file)):
                        return None
                    self._gems, self._gem_identity = gems, gem_identity
                gems = self._gems
            restricted = bool(rows[point.parameter_id]["restrictSpecialSwordArt"])
            result = weapon_ashes.select_ashes(repository, point, restricted, gems)
            if (_mount(repository) != mount or not _approved(repository)
                    or files != tuple(_identity(p) for p in self._files)
                    or gem_identity[1] != _identity(self._gem_file)):
                return None
            return result
        except _INVALID:
            return None

    def enchantable(
        self, repository: DetailReadOnlyRepository, members: tuple[str, ...],
    ) -> tuple[WeaponEffectPoint, ...] | None:
        """Read independently addressable members. Empty requires complete +0 evidence."""
        with self._reverse_lock:
            try:
                if not _approved(repository):
                    self._reverse = None
                    return None
                files, rows = self._table()
                db = repository._ro_conn()
                changes = db.total_changes
                snapshot = ref(repository), repository.verified_database_identity, changes, files, members
                if self._reverse is not None and self._reverse[0] == snapshot:
                    return self._reverse[1]
                if not _valid_members(members):
                    return None
                points = _enchantable(repository, members, rows)
                if (points is None or not _approved(repository) or db.total_changes != changes
                        or files != tuple(_identity(path) for path in self._files)):
                    return None
                self._reverse = snapshot, points
                return points
            except _INVALID:
                self._reverse = None
                return None

    def read(
        self, repository: DetailReadOnlyRepository, members: tuple[str, ...], *, affinity: str, level: int,
    ) -> WeaponEffectPoint | None:
        try:
            if (not _valid_members(members) or affinity not in AFFINITIES
                    or type(level) is not int or not 0 <= level <= 25 or not _approved(repository)):
                return None
            mount = _mount(repository)
            matrix = read_matrix_sources(repository, members)
            if matrix is None or matrix.game_version != _VERSION:
                return None
            points = [p for p in matrix.points if p.affinity == affinity and p.level == level]
            if len(points) != 1:
                return None
            point = points[0]
            if point.state != "recorded" or point.member_id not in members:
                return None
            files, rows = self._table()
            result = _point(rows, point.member_id, affinity, level, point.sources)
            if result is None:
                return None
            if weapon_ashes.stable_slot(result, matrix, level, rows):
                result = replace(result, _ash_proof=(mount, files, result))
            try:
                weapon = rows[result.parameter_id]
                baseline = None
                if weapon.get("attackElementCorrectId") in weapon_correction.OVERRIDE_RULES:
                    matches = [p for p in matrix.points if p.affinity == affinity and p.level == 0]
                    if len(matches) == 1 and matches[0].state == "recorded" and matches[0].member_id == point.member_id:
                        original = _point(rows, point.member_id, affinity, 0, matches[0].sources)
                        if original and original.parameter_id == result.parameter_id:
                            baseline = matches[0]
                attack, status, casting = weapon_correction.read_scaling(
                    self._root, self._files[0], _MANIFEST_SHA, weapon, point, baseline=baseline,
                )
            except (*_INVALID, OverflowError):
                # A missing optional graph must not suppress the verified weapon flags.
                attack = status = casting = None
            if (_mount(repository) != mount or not _approved(repository)
                    or files != tuple(_identity(path) for path in self._files)):
                return None
            return replace(result, attack_scaling=attack, status_scaling=status, spell_scaling=casting)
        except _INVALID:
            return None
