"""Verified vanilla weapon and shield coordinates in the mounted detail build."""
from __future__ import annotations

from collections.abc import Iterable, Iterator, Mapping
from dataclasses import dataclass, field
from itertools import groupby
import json
from operator import itemgetter
import re
from sqlite3 import Row
from typing import Any, Literal

from elden_rag.domain.detail_mechanics import EQUIPMENT_PROJECTION_VERSION
from elden_rag.domain.weapon_scaling import ScalingTable, ScalingUnavailable, scaling_layout
from elden_rag.storage.equipment_sources import _key, _references
from elden_rag.storage.map_routes import _local_record
from elden_rag.storage.overlay import canonical_json
from elden_rag.storage.repository import ReadOnlyRepository
from elden_rag.storage.scaling_rows import UpgradeSeries, read_scaling_table


# These are the vanilla EquipParamWeapon offsets. They verify existing row
# pointers only. They never generate a variant or confer infusion eligibility.
AFFINITIES = (
    "standard", "heavy", "keen", "quality", "fire", "flame_art", "lightning",
    "sacred", "magic", "cold", "poison", "blood", "occult",
)
_OFFSETS = {name: index * 100 for index, name in enumerate(AFFINITIES)}
_OWNER = re.compile(r"er:weapon:([1-9][0-9]{0,19})")
_Refs = tuple[dict[str, Any], ...]
_Coordinate = tuple[str, str, int]


@dataclass(frozen=True, slots=True)
class MatrixPoint:
    member_id: str
    affinity: str
    level: int
    state: Literal["recorded", "ambiguous"]
    values: Mapping[str, Any]
    sources: tuple[tuple[str, str, str], ...]


@dataclass(frozen=True, slots=True)
class MatrixSources:
    game_version: str
    table: ScalingTable | None
    points: tuple[MatrixPoint, ...]
    partial: bool


def weapon_display_allowed(row: Mapping[str, Any]) -> bool:
    """Honor explicit denials on a release, a local row or its supporting evidence."""
    return (row.get("visibility", "local_only") == "local_only" and row.get("public_only", False) is False
            and row.get("display_allowed", True) is True and row.get("unknown", False) is False
            and row.get("availability", "available") in ("available", "partial"))


def weapon_manifest_active(manifest: Mapping[str, Any]) -> bool:
    """Apply explicit local-use and withdrawal flags to either side of the release pair."""
    return manifest.get("overlay_base") is None and all(
        isinstance(scope, Mapping) and _local_record(scope) and weapon_display_allowed(scope)
        for scope in (manifest, manifest.get("options", {}), manifest.get("rag_baseline", {}))
    )


def vanilla_matrix_version(repository: ReadOnlyRepository) -> str | None:
    if (repository.public_only or getattr(repository, "is_mod_guide", False)
            or getattr(repository, "_overlay_mode", False) or getattr(repository, "_closed", False)):
        return None
    manifest = repository.manifest
    options = manifest.get("options")
    if not isinstance(options, Mapping) or not weapon_manifest_active(manifest):
        return None
    version = options.get("detail_game_version")
    try:
        if isinstance(version, str) and scaling_layout(version).dataset == "eldenring":
            return version
    except ScalingUnavailable:
        return None
    return None


def matches_weapon_parameter(member: str, affinity: str, parameter_id: str) -> bool:
    owner = _OWNER.fullmatch(member)
    return (owner is not None and affinity in _OFFSETS
            and parameter_id == str(int(owner[1]) + _OFFSETS[affinity]))


def _parameters(member: str, affinity: str, refs: _Refs) -> tuple[str, int, str, str] | None:
    if not 2 <= len(refs) <= 5:
        return None
    # ParamSourceRef already checked every reference's schema and version.
    # Bind the pair in one pass, including when the rows arrive out of order.
    weapon = rate = None
    for ref in refs:
        record = ref["record_id"]
        if (ref["source_id"] != "local_regulation" or ref.get("visibility") != "local_only"
                or len(record) > 20 or not record.isascii() or not record.isdecimal()
                or len(record) > 1 and record[0] == "0"):
            return None
        table = ref["table"]
        if table == "EquipParamWeapon" and weapon is None:
            weapon = ref
        elif table == "ReinforceParamWeapon" and rate is None:
            rate = ref
        elif table != "SpEffectParam":
            return None
    if weapon is None or rate is None or not matches_weapon_parameter(member, affinity, weapon["record_id"]):
        return None
    # The ingest projection emits one reference per (table, record_id).
    if len(refs) > 3 and len({(ref["table"], ref["record_id"]) for ref in refs}) != len(refs):
        return None
    return weapon["record_id"], int(rate["record_id"]), weapon["revision"], rate["revision"]


def _local_configuration(row: dict[str, Any], member: str, kind: str) -> bool:
    omitted = row.get("not_applicable_fields", ())
    return (
        _local_record(row) and weapon_display_allowed(row) and row.get("member_id", member) == member
        and row.get("detail_kind", kind) == kind and row.get("equipment_type", kind) == kind
        and isinstance(omitted, (tuple, list))
        and all(isinstance(key, str) for key in omitted)
        and "affinity" not in omitted and "upgrade_level" not in omitted
    )


def _unique_keys(pairs: list[tuple[str, Any]]) -> dict[str, Any]:
    result = dict(pairs)
    if len(result) != len(pairs):
        raise ValueError("ambiguous weapon evidence")
    return result


def _invalid_constant(_value: str) -> None:
    raise ValueError("invalid JSON number")


def _document(raw: str, *, display_only: bool = False) -> dict[str, Any] | None:
    if not isinstance(raw, str):
        return None
    try:
        # Only the sparse display can turn a non-finite measurement into
        # an unknown field. Never trust that document for a derived result.
        data = json.loads(raw, object_pairs_hook=_unique_keys, parse_constant=None if display_only else _invalid_constant)
    except (ValueError, RecursionError):
        return None
    return data if isinstance(data, dict) else None


def _scope(scope: Any, member: str, kind: str, version: str, build: str) -> bool:
    if not isinstance(scope, dict) or "_ov_patch" in scope or not _local_configuration(scope, member, kind):
        return False
    axes = {"affinity": None, "upgrade_level": None, **scope}
    return _key(member, "shared", axes, version, build) == (member, "shared", None, None)


def _weapon_rows(
    raw: str, member: str, kind: str, version: str, build: str, *, display_only: bool = False,
) -> list[dict[str, Any]]:
    """Require unambiguous original evidence, including the enclosing scopes."""
    computed = _document(raw, display_only=display_only)
    equipment = computed.get("equipment") if computed else None
    if not isinstance(equipment, dict) or equipment.get("schema_version") != EQUIPMENT_PROJECTION_VERSION:
        return []
    for scope in (computed, equipment):
        if not _scope(scope, member, kind, version, build):
            return []
    rows = equipment.get("rows")
    return rows if isinstance(rows, list) else []


def _known_shape(tracks: dict[tuple[str, str], UpgradeSeries]) -> bool:
    if len({member for member, _ in tracks}) != 1:
        return False
    maxima = {affinity: track.maximum for (_, affinity), track in tracks.items()}
    if maxima.keys() == {"standard"}:
        return maxima["standard"] in (10, 25)
    return maxima.keys() == _OFFSETS.keys() and all(level == 25 for level in maxima.values())


@dataclass(slots=True)
class _Matrix:
    """One article. Coordinates conflict across its members, never across articles."""

    kind: str
    points: dict[_Coordinate, MatrixPoint] = field(default_factory=dict)
    tracks: dict[tuple[str, str], UpgradeSeries] = field(default_factory=dict)
    seen: set[tuple[str, int]] = field(default_factory=set)
    conflicts: set[tuple[str, int]] = field(default_factory=set)
    partial: bool = False

    def add(
        self, member: str, affinity: str | None, level: int | None, row: dict[str, Any], refs: _Refs,
    ) -> None:
        if affinity not in _OFFSETS or level is None or level > 25:
            self.partial = True
            return
        coordinate = (affinity, level)
        if coordinate in self.seen:
            self.conflicts.add(coordinate)
            self.partial = True
        self.seen.add(coordinate)
        if not _local_configuration(row, member, self.kind):
            self.partial = True
            return
        parameters = _parameters(member, affinity, refs)
        if parameters is None:
            self.partial = True
            return
        key = (member, affinity, level)
        group = member, affinity
        track = self.tracks.get(group)
        if track is None:
            track = self.tracks[group] = UpgradeSeries()
        if track.levels & (1 << level):
            # A conflicting duplicate must not choose a track by insertion order.
            if track.base != (parameters[0], parameters[1] - level, *parameters[2:]):
                track.valid = False
            return
        track.add(level, refs, parameters)
        sources = tuple(sorted((ref["table"], ref["record_id"], ref["revision"]) for ref in refs))
        self.points[key] = MatrixPoint(*key, "recorded", row, sources)

    def finish(self, version: str, table: ScalingTable | None) -> MatrixSources | None:
        if not self.points:
            return None
        # A gap preserves isolated levels. A conflicting series has no safe values.
        order = sorted(self.points, key=lambda k: (_OFFSETS[k[1]], k[2], k[0]))
        for key in order:
            if key[1:] in self.conflicts or not self.tracks[key[:2]].valid:
                self.points[key] = MatrixPoint(*key, "ambiguous", {}, ())
                self.partial = True
        partial = self.partial or table is None or not _known_shape(self.tracks)
        return MatrixSources(version, table, tuple(self.points[key] for key in order), partial)


def _scaling_table(repository: ReadOnlyRepository) -> ScalingTable | None:
    try:
        return read_scaling_table(repository)
    except ScalingUnavailable:
        return None


def read_matrix_sources(
    repository: ReadOnlyRepository, members: tuple[str, ...], *, shield: bool = False, display_only: bool = False,
) -> MatrixSources | None:
    version = vanilla_matrix_version(repository)
    if not version or not members or repository._normalise_id_batch(members) != members:
        return None
    matrix = _Matrix("shield" if shield else "weapon")
    found = 0
    for member, records in _records(repository, members, version, matrix.kind):
        if not records:
            return None
        found += 1
        _add_records(matrix, member, records, version, repository.build_id, display_only=display_only)
    if shield and found != len(members):
        return None
    return matrix.finish(version, _scaling_table(repository)) if matrix.points else None


def _add_records(
    matrix: _Matrix, member: str, records: Iterable[_Record], version: str, build: str, *, display_only: bool = False,
) -> None:
    checked: dict[tuple[str, str], dict[str, Any]] = {}
    for record in records:
        rows = _weapon_rows(record.raw, member, matrix.kind, version, build, display_only=display_only)
        _collect(matrix, member, rows, record.affinity, record.level, version, build, checked, record.rate_count)
        standard = matrix.tracks.get((member, "standard"))
        if standard and record.origin is not None and record.affinity in (None, "standard"):
            if not standard.base or standard.base[1] != record.origin:
                standard.valid = False
            if record.rate_count is not None and standard.levels != (1 << record.rate_count) - 1:
                matrix.partial = True


def iter_weapon_bases(
    repository: ReadOnlyRepository, members: tuple[str, ...], revisions: Mapping[str, str],
) -> Iterator[MatrixPoint]:
    """Read independent +0 points in one pass. Never cache an ambiguous reverse list."""
    version = vanilla_matrix_version(repository)
    if not version or not members or repository._normalise_id_batch(members) != members:
        return
    pattern = None
    build = repository.build_id
    for member, records in _records(repository, members, version, "weapon"):
        matrix = _Matrix("weapon")
        compact = _compact_member(records, member, pattern, version, build, bases_only=True)
        if compact is None:
            _add_records(matrix, member, records, version, build)
        else:
            _collect(matrix, member, compact[0], None, None, version, build, {})
        if (matrix.partial or not matrix.tracks or any(not t.valid or not t.levels & 1 for t in matrix.tracks.values())
                or any(revisions.get(name) != rev for point in matrix.points.values() for name, _, rev in point.sources)):
            raise ValueError("unverified weapon base")
        if pattern is None:
            pattern = _attack_pattern([point.values for point in matrix.points.values()])
        for owner, affinity in matrix.tracks:
            yield matrix.points[owner, affinity, 0]


def _checked_refs(
    row: dict[str, Any], version: str, verified: dict[tuple[str, str], dict[str, Any]],
) -> _Refs:
    # Reuse a validation only for an exactly matching set of string
    # fields. A new revision, missing field or extra key needs a fresh check.
    refs = row.get("source_refs")
    if not isinstance(refs, list) or not 2 <= len(refs) <= 5:
        return ()
    for ref in refs:
        if not isinstance(ref, dict):
            return ()
        table, record = ref.get("table"), ref.get("record_id")
        if not isinstance(table, str) or not isinstance(record, str):
            return ()
        key = table, record
        if verified.get(key) != ref:
            if not _references({"source_refs": [ref]}, version):
                return ()
            if len(verified) < 8192:
                verified[key] = ref.copy()
    return tuple(refs)


@dataclass(frozen=True, slots=True)
class _Record:
    affinity: str | None
    level: int | None
    raw: str
    weapon_type: int | None
    origin: int | None
    rate_count: int | None


def _bind_record(row: Row, kind: str, version: str, build: str) -> _Record | None:
    """Bind the standard track to the independently recorded vanilla reinforcement IDs."""
    member, affinity, level, raw, base_raw, rates_raw = row
    if not isinstance(raw, str) or (level is not None and type(level) is not int):
        return None
    base = _document(base_raw) if base_raw is not None else {}
    if base is None or not _scope(base, member, kind, version, build):
        return None
    categories = base.get("categories", {})
    refs = base.get("references", {})
    for scope in (categories, refs, base.get("flags", {})):
        if not _scope(scope, member, kind, version, build):
            return None
    value = categories.get("weapon_type")
    weapon_type = value if type(value) is int and 0 < value < 2**63 else None
    origin = refs.get("reinforce_type_id")
    if "reinforce_type_id" in refs and (type(origin) is not int or not 0 <= origin < 10**20):
        return None
    count = None
    if rates_raw is not None:
        rates = _document(rates_raw)
        if origin is None or rates is None or not _scope(rates, member, kind, version, build):
            return None
        series = rates.get("reinforcement")
        if not isinstance(series, list) or len(series) > 26:
            return None
        for index, item in enumerate(series):
            if (not _scope(item, member, kind, version, build)
                    or type(item.get("level")) is not int or item["level"] != index
                    or item.get("source_row_id") != str(origin + index)):
                return None
        count = len(series)
    return _Record(affinity, level, raw, weapon_type, origin, count)


def _records(
    repository: ReadOnlyRepository, members: tuple[str, ...], version: str, kind: str,
) -> Iterator[tuple[str, tuple[_Record, ...]]]:
    # Keep one article at a time. A legacy missing column is distinct from
    # a NULL or damaged value in a release that carries independent evidence.
    db = repository._ro_conn()
    build = repository.build_id
    columns = {row[1] for row in db.execute("PRAGMA main.table_info(detail_records)")}
    base = "COALESCE(base_json,'')" if "base_json" in columns else "NULL"
    rates = "COALESCE(multipliers_json,'')" if "multipliers_json" in columns else "NULL"
    for batch in repository._batches(members):
        placeholders = ",".join("?" for _ in batch)
        records = db.execute(
            # One snapshot for both the kind check and the data. A competing
            # local kind invalidates the member, even if the desired row exists.
            f"""SELECT entity_id, affinity, upgrade_level, CASE WHEN detail_kind=? THEN computed_json END,
                       {base}, {rates} FROM main.detail_records
                WHERE build_id=? AND game_version=? AND context='shared' AND visibility='local_only'
                  AND detail_kind IN ('weapon','shield','ammo') AND entity_id IN ({placeholders}) ORDER BY entity_id""",
            (kind, build, version, *batch),
        )
        for member, group in groupby(records, key=itemgetter(0)):
            bound = []
            for row in group:
                record = _bind_record(row, kind, version, build)
                if record is None:
                    bound.clear()
                    break
                bound.append(record)
            yield member, tuple(bound)


def _collect(
    matrix: _Matrix, member: str, rows: list[dict[str, Any]], outer_affinity: str | None,
    outer_level: int | None, version: str, build: str, verified: dict[tuple[str, str], dict[str, Any]],
    rate_count: int | None = None,
) -> None:
    if not rows:
        matrix.partial = True
    for row in rows:
        key = _key(member, "shared", row, version, build) if isinstance(row, dict) else None
        if key is None:
            matrix.partial = True
            continue
        affinity, tier = key[2:]
        # +0 has independent base evidence. Higher standard levels cannot
        # outlive their source series. Infusions have their own rate tables.
        if rate_count is not None and affinity == "standard" and tier and tier >= rate_count:
            matrix.partial = True
            continue
        bound = ((outer_affinity is None or outer_affinity == affinity)
                 and (outer_level is None or outer_level == tier))
        refs = _checked_refs(row, version, verified) if bound else ()
        matrix.add(member, affinity, tier, row, refs)


@dataclass(frozen=True, slots=True)
class WeaponAttackRows:
    """One independent article. A fixed level can remain readable without a proven maximum."""

    member: str
    rows: list[Mapping[str, Any]]
    weapon_type: int | None
    maximum: int | None
    reusable: bool


# Only the canonical numeric subset of the v1 projection can take this
# path. Match the entire row including unused fields. Everything else goes
# through the original JSON decoder and the general evidence checks below.
_ELEMENTS = ("fire", "holy", "lightning", "magic")
_STATS = ("arcane", "dexterity", "faith", "intelligence", "strength")
_STATUS = ("bleed", "death_blight", "frost", "madness", "poison", "scarlet_rot", "sleep")
_DECIMAL = r"(?:0|[1-9][0-9]{0,7})\.[0-9]{1,20}"


def _numeric_object(names: tuple[str, ...], *, capture: bool = False) -> str:
    fields = [
        f'"{name}":' + (f"(?P<{name}>{_DECIMAL})" if capture else _DECIMAL)
        for name in names
    ]
    return r"\{" + ",".join(fields) + r"\}"


def _attack_pattern(rows: list[Mapping[str, Any]]) -> re.Pattern[str] | None:
    """Use literal source metadata from an already validated track on this mount."""
    samples = {ref["table"]: ref for row in rows for ref in row["source_refs"]}
    patterns = {}
    for table, group in (("EquipParamWeapon", "weapon"), ("ReinforceParamWeapon", "rate"),
                         ("SpEffectParam", "effect1"), ("SpEffectParam", "effect2"), ("SpEffectParam", "effect3")):
        if table not in samples:
            return None
        raw = canonical_json(samples[table])
        if len(raw) > 1024 or "\\" in raw:
            return None
        # Only record_id may differ. Even captured_at, extractor and revision
        # must match the verified reference. Changes force full decoding.
        marker = '"record_id":"'
        before, _, after = raw.partition(marker)
        number = rf"(?P<{group}>0|[1-9][0-9]{{0,19}})"
        patterns[group] = re.escape(before + marker) + number + re.escape(after[after.index('"'):])
    damage = (*_ELEMENTS, "physical")
    refs = (patterns["weapon"] + "," + patterns["rate"] + "(?:," + patterns["effect1"]
            + "(?:," + patterns["effect2"] + "(?:," + patterns["effect3"] + ")?)?)?")
    return re.compile(
        r'\{"affinity":"(?P<affinity>[a-z_]{1,16})","attack_power":' + _numeric_object(damage, capture=True)
        + ',"guard_absorption":' + _numeric_object(damage) + ',"guard_boost":' + _DECIMAL
        + r',"not_applicable_fields":\["defense","damage_negation","resistances","poise"\]'
        + ',"requirements":' + _numeric_object(_STATS, capture=True)
        + ',"scaling_coefficients":' + _numeric_object(_STATS)
        + r',"source_refs":\[' + refs + r'\],"status_buildup":' + _numeric_object(_STATUS)
        + r',"upgrade_level":(?P<level>0|[1-9][0-9]?),"weight":(?P<weight>' + _DECIMAL + r')\}'
    )


def _compact_member(
    records: tuple[_Record, ...], member: str, pattern: re.Pattern[str] | None, version: str, build: str, *,
    bases_only: bool = False,
) -> tuple[list[dict[str, Any]], int] | None:
    if pattern is None or len(records) != 1:
        return None
    record = records[0]
    if record.affinity is not None or record.level is not None:
        return None
    result = _canonical_attacks(
        record.raw, member, pattern, version, build, bases_only=bases_only, origin=record.origin,
    )
    if result and record.rate_count is not None and result[1] != record.rate_count:
        return None
    return result


def _canonical_attacks(
    raw: str, member: str, pattern: re.Pattern[str], version: str, build: str, *, bases_only: bool,
    origin: int | None = None,
) -> tuple[list[dict[str, Any]], int] | None:
    """Validate all rows before returning positive attacks or the complete +0 rows."""
    if not isinstance(raw, str):
        return None
    opening = ',"rows":['
    start = raw.find(opening) + len(opening)
    end = raw.rfind('],"schema_version":')
    marker = "__weapon_rows__"
    owner_match = _OWNER.fullmatch(member)
    if owner_match is None or start < len(opening) or end <= start or "\\" in raw or marker in raw:
        return None
    envelope = raw[:start] + '{"' + marker + '":1}' + raw[end:]
    if _weapon_rows(envelope, member, "weapon", version, build) != [{marker: 1}]:
        return None
    # The normal decoder must find the unique marker at equipment.rows. No
    # escaped strings or duplicate section elsewhere can move the parsed span.
    owner = int(owner_match[1])
    result = []
    count = first = 0
    while start < end:
        match = pattern.match(raw, start, end)
        if match is None or count >= len(AFFINITIES) * 26:
            return None
        affinity = match["affinity"]
        level = int(match["level"])
        if (level != count % 26 or affinity != AFFINITIES[count // 26]
                or match["weapon"] != str(owner + _OFFSETS[affinity])):
            return None
        if match["effect2"] is not None and (
            match["effect1"] == match["effect2"] or match["effect3"] in (match["effect1"], match["effect2"])
        ):
            return None
        rate = int(match["rate"])
        if count == 0 and origin is not None and rate != origin:
            return None
        if level == 0:
            first = rate
        elif rate != first + level:
            return None
        if bases_only:
            if level == 0:
                result.append(json.loads(match[0]))
        else:
            attacks = {key: float(match[key]) for key in _ELEMENTS}
            if any(attacks.values()):
                result.append({
                    "affinity": affinity, "upgrade_level": level, "attack_power": attacks,
                    "weight": float(match["weight"]), "requirements": {key: float(match[key]) for key in _STATS},
                })
        count += 1
        start = match.end()
        if start != end:
            if raw[start] != "," or start + 1 == end:
                return None
            start += 1
    if count not in (1, 11, 26, len(AFFINITIES) * 26):
        return None
    return result, min(count, 26)


def iter_weapon_attacks(
    repository: ReadOnlyRepository, members: tuple[str, ...], revisions: Mapping[str, str],
) -> Iterator[WeaponAttackRows]:
    """Stream standalone weapons. Share the grade table and exact reference validation for this pass."""
    version = vanilla_matrix_version(repository)
    if not version or not members or repository._normalise_id_batch(members) != members:
        return
    table = _scaling_table(repository)
    pattern = None
    build = repository.build_id
    for member, records in _records(repository, members, version, "weapon"):
        bases = [row for row in records if row.affinity is None and row.level is None]
        weapon_type = bases[0].weapon_type if len(bases) == 1 else None
        rate_count = bases[0].rate_count if len(bases) == 1 else None
        compact = _compact_member(records, member, pattern, version, build)
        if compact is not None:
            valid, levels = compact
        else:
            matrix = _Matrix("weapon")
            _add_records(matrix, member, records, version, build)
            result = matrix.finish(version, table)
            if result is None:
                continue
            valid = [
                point.values for point in result.points
                if point.state == "recorded" and point.member_id == member and point.sources
                and all(revisions.get(name) == revision for name, _, revision in point.sources)
            ]
            levels = 0
            if len(valid) == len(result.points):
                if not result.partial:
                    levels = 1 + max(row["upgrade_level"] for row in valid)
                elif (len(records) == len(bases) == 1 and not matrix.partial and len(valid) == 1
                      and valid[0]["affinity"] == "standard" and valid[0]["upgrade_level"] == 0):
                    levels = 1
        # Fixed levels remain usable on incomplete tracks. A lone +0 is
        # never a maximum and cannot certify its own completeness.
        complete = table is not None and levels > 0 and (
            rate_count == levels or rate_count is None and levels > 1
        )
        if pattern is None and complete:
            pattern = _attack_pattern(valid)
        maximum = levels - 1 if complete and levels > 1 else None
        yield WeaponAttackRows(member, valid, weapon_type, maximum, complete)
