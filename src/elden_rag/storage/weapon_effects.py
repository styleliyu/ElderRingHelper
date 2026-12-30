"""Local weapon flags bound to the selected vanilla matrix coordinate."""
from __future__ import annotations

from dataclasses import dataclass, field, replace
import json
from pathlib import Path
import re
import sqlite3
import stat
from threading import Lock
from weakref import ref
from xml.etree import ElementTree as ET

from elden_rag.storage import weapon_ashes, weapon_correction, weapon_spell_power
from elden_rag.storage.detail_repository import DetailReadOnlyRepository
from elden_rag.storage.map_points import _file
from elden_rag.storage.overlay import canonical_json, file_identity, sha256_text
from elden_rag.storage.weapon_matrix import (
    AFFINITIES, MatrixPoint, MatrixSources, iter_weapon_bases, read_matrix_sources,
    matches_weapon_parameter, vanilla_matrix_version,
)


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
    upgrade_level: int = field(kw_only=True)
    # Keep the originally checked coordinate so an edited copy cannot reuse its approval.
    _ash_proof: tuple = field(default=(), repr=False, compare=False)
    attack_scaling: weapon_correction.AttackScaling | None = field(default=None, repr=False, compare=False)
    status_scaling: weapon_correction.StatusScaling | None = field(default=None, repr=False, compare=False)
    two_hand_eligible: bool = False
    spell_scaling: weapon_correction.SpellScaling | None = field(default=None, repr=False, compare=False)

    @staticmethod
    def bound_parameter(
        rows: _Rows, member: str, affinity: str, level: int, sources: tuple[tuple[str, str, str], ...],
    ) -> str | None:
        """Bind a selected point or an ash slot peer to the exact parameter and reinforcement."""
        if any(table not in _REVISIONS or revision != _REVISIONS[table] for table, _, revision in sources):
            return None
        parameters = [key for table, key, _ in sources if table == "EquipParamWeapon"]
        rates = [key for table, key, _ in sources if table == "ReinforceParamWeapon"]
        if len(parameters) != 1 or len(rates) != 1 or not matches_weapon_parameter(member, affinity, parameters[0]):
            return None
        key = parameters[0]
        row = rows.get(key)
        return key if row is not None and rates[0] == str(row["reinforceTypeId"] + level) else None

    def matches(self, member: str, affinity: str, level: int, revision: str) -> bool:
        # The same EquipParamWeapon row can cover all 26 levels. Its ID
        # cannot by itself bind the selected reinforcement or scaling.
        return (type(level) is int and 0 <= level <= 25 and type(self.upgrade_level) is int
                and self.upgrade_level == level and self.affinity == affinity and self.member_id == member
                and self.revision == revision and matches_weapon_parameter(member, affinity, self.parameter_id))


def _mount(repo: DetailReadOnlyRepository) -> tuple:
    db = repo._ro_conn()
    # Another connection can change the WAL without touching the main file
    # or this connection's total_changes. Keep both versions in every cache key.
    return (
        ref(repo), repo.verified_database_identity, id(db), db.total_changes, db.in_transaction,
        db.execute("PRAGMA data_version").fetchone()[0], repo.manifest.get("manifest_sha256"),
        tuple(sorted(_REVISIONS.items())),
    )


def _approved(repo: DetailReadOnlyRepository) -> bool:
    manifest = repo.manifest
    baseline = manifest["rag_baseline"]
    if (repo._closed or vanilla_matrix_version(repo) != _VERSION
            or (repo.build_id, manifest["database_sha256"]) != _DETAIL
            or (baseline["build_id"], baseline["database_sha256"]) != _RAG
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


def weapon_source_stamp(repo: DetailReadOnlyRepository) -> tuple:
    """Bind a shared numeric projection to this approved, read-only connection."""
    if not _approved(repo):
        raise RuntimeError("unapproved weapon source")
    db = repo._ro_conn()
    if db.in_transaction or db.execute("PRAGMA query_only").fetchone()[0] != 1:
        raise RuntimeError("unstable weapon source")
    return repo.build_id, repo.manifest["database_sha256"], _mount(repo)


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
                and all(re.fullmatch(r"er:weapon:[1-9][0-9]{0,9}", member) for member in members))


def _point(
    rows: _Rows, member: str, affinity: str, level: int, sources: tuple[tuple[str, str, str], ...],
) -> WeaponEffectPoint | None:
    key = WeaponEffectPoint.bound_parameter(rows, member, affinity, level, sources)
    if key is None:
        return None
    row = rows[key]
    base = rows.get(member.removeprefix("er:weapon:"), {})
    two_hand = bool(
        row.get("wepType") in weapon_correction.TWO_HAND_MELEE and row.get("wepType") == base.get("wepType")
        and member == f"er:weapon:{row.get('originEquipWep')}"
        and row["bothHandEquipable"] and row["rightHandEquipable"]
        and not (row["isDualBlade"] or row["enableMagic"] or row["enableMiracle"])
    )
    return WeaponEffectPoint(
        member_id=member, parameter_id=key, revision=_REVISIONS["EquipParamWeapon"],
        enhance=bool(row["isEnhance"]), paired=bool(row["isDualBlade"]),
        two_hand=bool(row["bothHandEquipable"]), sorcery=bool(row["enableMagic"]),
        incantation=bool(row["enableMiracle"]), skill_id=row["swordArtsParamId"],
        right_hand=bool(row["rightHandEquipable"]), affinity=affinity, upgrade_level=level,
        two_hand_eligible=two_hand,
        same_motion=all(name in row and row[name] == base.get(name) for name in (*_MOTION, "isDualBlade")),
    )


def _enchantable(
    repository: DetailReadOnlyRepository, members: tuple[str, ...], rows: _Rows,
) -> tuple[WeaponEffectPoint, ...] | None:
    covered = set()
    points = []
    for base in iter_weapon_bases(repository, members, _REVISIONS):
        point = _point(rows, base.member_id, base.affinity, 0, base.sources)
        if point is None:
            return None
        covered.add(base.member_id)
        if point.enhance:
            points.append(point)
    if covered != set(members):
        return None
    return tuple(sorted(points, key=lambda item: (item.member_id, AFFINITIES.index(item.affinity))))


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
            if (point._ash_proof != (mount, files, point)
                    or not point.matches(point.member_id, point.affinity, point.upgrade_level, self.weapon_revision)):
                return None
            transient = repository._ro_conn().in_transaction
            if transient:
                # ROLLBACK TO may have removed a sibling without changing the connection counters.
                shield = getattr(self, "read_shield", None)
                if shield is not None:
                    current = shield(repository, point.member_id, point.affinity, point.upgrade_level)
                else:
                    current = self.read(repository, (point.member_id,), affinity=point.affinity, level=point.upgrade_level)
                if current is None or current._ash_proof != point._ash_proof:
                    return None
            gem_identity = files[0], _identity(self._gem_file)
            with self._lock:
                if mount != self._edges_mount:
                    if not weapon_ashes.verified_edges(repository) or _mount(repository) != mount:
                        return None
                    self._edges_mount = None if transient else mount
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
                mount = _mount(repository)
                snapshot = mount, files, members
                if self._reverse is not None and self._reverse[0] == snapshot:
                    points = self._reverse[1]
                else:
                    self._reverse = None
                    if not _valid_members(members):
                        return None
                    points = _enchantable(repository, members, rows)
                # A hit also spans the parameter lookup and can outlive its permission.
                if (points is None or not _approved(repository) or _mount(repository) != mount
                        or files != tuple(_identity(path) for path in self._files)):
                    self._reverse = None
                    return None
                self._reverse = None if repository._ro_conn().in_transaction else (snapshot, points)
                return points
            except _INVALID:
                self._reverse = None
                return None

    def read_level(
        self, repository: DetailReadOnlyRepository, members: tuple[str, ...], *, level: int,
        affinity: str | None = None,
    ) -> tuple[MatrixSources, dict[str, WeaponEffectPoint]] | None:
        """Bind the matrix and its effects to one read, including each affinity's own +0."""
        try:
            if (not _valid_members(members) or (affinity is not None and affinity not in AFFINITIES)
                    or type(level) is not int or not 0 <= level <= 25 or not _approved(repository)):
                return None
            mount = _mount(repository)
            matrix = read_matrix_sources(repository, members)
            if matrix is None or matrix.game_version != _VERSION:
                return None
            selected = [p for p in matrix.points if p.level == level and p.state == "recorded"
                        and p.member_id in members and (affinity is None or p.affinity == affinity)]
            if not selected:
                return (matrix, {}) if _mount(repository) == mount and _approved(repository) else None
            files, rows = self._table()
            try:
                tables = weapon_correction.read_correction_tables(self._root, self._files[0], _MANIFEST_SHA)
            except (*_INVALID, OverflowError):
                tables = None
            bases = {(p.member_id, p.affinity): p for p in matrix.points if p.level == 0 and p.state == "recorded"}
            results = {}
            slots: dict[str, bool] = {}
            for point in selected:
                result = _point(rows, point.member_id, point.affinity, level, point.sources)
                if result is None:
                    continue
                # The proof covers every affinity of one member at this level.
                if point.member_id not in slots:
                    slots[point.member_id] = weapon_ashes.stable_slot(result, matrix, level, rows)
                if slots[point.member_id]:
                    result = replace(result, _ash_proof=(mount, files, result))
                base = bases.get((point.member_id, point.affinity))
                if tables is not None:
                    result = _with_scaling(result, point, base, rows, tables)
                results[point.affinity] = result
            if (_mount(repository) != mount or not _approved(repository)
                    or files != tuple(_identity(path) for path in self._files)):
                return None
            return matrix, results
        except _INVALID:
            return None

    def read(
        self, repository: DetailReadOnlyRepository, members: tuple[str, ...], *, affinity: str, level: int,
    ) -> WeaponEffectPoint | None:
        if affinity not in AFFINITIES:
            return None
        group = self.read_level(repository, members, level=level, affinity=affinity)
        return group[1].get(affinity) if group is not None else None


def _with_scaling(
    result: WeaponEffectPoint, point: MatrixPoint, base: MatrixPoint | None, rows: _Rows,
    tables: weapon_correction.CorrectionTables,
) -> WeaponEffectPoint:
    try:
        weapon = rows[result.parameter_id]
        baseline = None
        if base is not None and weapon.get("attackElementCorrectId") in weapon_correction.OVERRIDE_RULES:
            original = _point(rows, point.member_id, point.affinity, 0, base.sources)
            if original and original.parameter_id == result.parameter_id:
                baseline = base
        attack, status, casting = weapon_correction.read_scaling(tables, weapon, point, baseline=baseline)
        return replace(result, attack_scaling=attack, status_scaling=status, spell_scaling=casting)
    except (*_INVALID, OverflowError):
        # A missing optional graph must not suppress the verified weapon flags.
        return result
