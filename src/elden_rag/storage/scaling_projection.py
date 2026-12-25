"""Compact, disposable row data for intrinsic scaling queries. No source pointers are cached."""
from __future__ import annotations

from collections.abc import Mapping, Sequence
from dataclasses import dataclass, field
import json
import sqlite3
from typing import Any

from elden_rag.domain.detail_mechanics import EQUIPMENT_PROJECTION_VERSION
from elden_rag.domain.equipment import NumericPredicate
from elden_rag.domain.equipment_evidence import has_measurements
from elden_rag.domain.weapon_scaling import ATTRIBUTES, ScalingTable, grades_match
from elden_rag.storage.equipment_filtering import DISPLAY_LIMIT, display_configuration
from elden_rag.storage.equipment_sources import iter_equipment_source_rows
from elden_rag.storage.repository import ReadOnlyRepository
from elden_rag.storage.scaling_rows import UpgradeSeries, scaling_scope, weapon_parameters


ATTRS = tuple(sorted(ATTRIBUTES))
CONTEXTS = {"shared": 1, "pve": 2, "pvp": 4}
_AMBIGUOUS, _INCOMPLETE_TRACK = 1, 2
_SeriesKey = tuple[str, str | None]
_Rows = dict[str, tuple[dict[str, Any], ...]]
_GRADES = ",".join(f"g{i} INTEGER" for i in range(len(ATTRS)))
SCHEMA = (
    "CREATE TABLE metadata(binding TEXT NOT NULL,summary TEXT NOT NULL)",
    "CREATE TABLE owners(id INTEGER PRIMARY KEY,entity TEXT NOT NULL UNIQUE,coverage INTEGER NOT NULL,"
    "uncertain INTEGER NOT NULL,interleaved INTEGER NOT NULL)",
    "CREATE TABLE measurements(id INTEGER PRIMARY KEY,payload TEXT NOT NULL)",
    "CREATE TABLE configs(owner INTEGER NOT NULL,position INTEGER NOT NULL,context TEXT NOT NULL,"
    "affinity TEXT,level INTEGER NOT NULL,highest INTEGER NOT NULL,"
    f"{_GRADES},coefficients TEXT NOT NULL,measurement INTEGER NOT NULL,"
    "PRIMARY KEY(owner,position)) WITHOUT ROWID",
)


def encode(value: Any) -> str:
    return json.dumps(value, ensure_ascii=False, separators=(",", ":"), allow_nan=False)


def _ranked(table: ScalingTable, values: Any) -> tuple[tuple[int | None, ...], str]:
    # Retain independent attributes if only part of the coefficient set is known.
    complete = table.project(values, ATTRS)
    ranks, coefficients = [], []
    for attribute in ATTRS:
        fields = complete or table.project(values, (attribute,))
        grade = fields["scaling_grades"][attribute] if fields else None
        ranks.append(table.layout.grades.index(grade) if grade else None)
        coefficients.append(values[attribute] if fields else None)
    return tuple(ranks), encode(coefficients)


@dataclass(slots=True)
class _Owner:
    coverage: int = 0
    uncertain: int = 0
    interleaved: bool = False
    previous: _SeriesKey | None = None
    tracks: dict[_SeriesKey, UpgradeSeries] = field(default_factory=dict)
    rows: dict[tuple[str, str | None, int], tuple[Any, ...] | None] = field(default_factory=dict)

    def add(
        self, context: str, affinity: str | None, level: int | None, row: Mapping[str, Any],
        refs: tuple[dict[str, Any], ...], table: ScalingTable,
    ) -> None:
        self.coverage |= CONTEXTS[context]
        if level is None:
            return
        track = context, affinity
        if track != self.previous and track in self.tracks:
            self.interleaved = True
        self.previous = track
        pair = weapon_parameters(refs)
        self.tracks.setdefault(track, UpgradeSeries()).add(level, refs, pair)
        key = context, affinity, level
        values = display_configuration(context, row, [])["values"]
        if key in self.rows or pair is None or not has_measurements(values):
            self.uncertain |= _AMBIGUOUS
            self.rows[key] = None
            return
        ranks, coefficients = _ranked(table, row.get("scaling_coefficients"))
        for i, rank in enumerate(ranks):
            if rank is None:
                self.uncertain |= 4 << i
        self.rows[key] = (*ranks, coefficients, encode(values))

    def write(self, db: sqlite3.Connection, entity: str, owner: int, totals: dict[str, int]) -> None:
        if any(track.maximum is None for track in self.tracks.values()):
            self.uncertain |= _INCOMPLETE_TRACK
        db.execute("INSERT INTO owners VALUES (?,?,?,?,?)",
                   (owner, entity, self.coverage, self.uncertain, self.interleaved))
        # Measurements usually repeat across all reinforcement levels. Intern
        # them only for this owner, bounding the writer's working set.
        measurements: dict[str, int] = {}
        for position, ((context, affinity, level), fields) in enumerate(self.rows.items()):
            if fields is None:
                continue
            payload = fields[-1]
            if payload not in measurements:
                record = db.execute("INSERT INTO measurements(payload) VALUES (?)", (payload,))
                measurements[payload] = record.lastrowid
            highest = int(level == self.tracks[context, affinity].maximum)
            db.execute("INSERT INTO configs VALUES (?,?,?,?,?,?,?,?,?,?,?,?,?)", (
                owner, position, context, affinity, level, highest, *fields[:-1], measurements[payload],
            ))
            totals["verified_configurations"] += 1
            totals["max_configurations"] += highest


def populate(db: sqlite3.Connection, repository: ReadOnlyRepository, table: ScalingTable) -> dict[str, int]:
    _, ids = scaling_scope(repository, frozenset(), frozenset(CONTEXTS), (), ())
    totals = {"owners": len(ids), "configurations": 0, "verified_configurations": 0, "max_configurations": 0}
    owner = 0
    for batch in repository._batches(tuple(sorted(ids)), size=32):
        data = {eid: _Owner() for eid in batch}
        for key, row, refs in iter_equipment_source_rows(
            repository, batch, tuple(CONTEXTS), required_schema=EQUIPMENT_PROJECTION_VERSION,
        ):
            eid, context, affinity, level = key
            totals["configurations"] += 1
            data[eid].add(context, affinity, level, row, refs, table)
        for eid, value in data.items():
            owner += 1
            value.write(db, eid, owner, totals)
    return totals


def _restrictions(
    table: ScalingTable, terms: Mapping[str, str], ordinary: Mapping[str, str | int],
    contexts: frozenset[str], maximum: bool,
) -> tuple[str, list[Any], int]:
    flags = _AMBIGUOUS | (_INCOMPLETE_TRACK if maximum else 0)
    checks = ["c.context IN (" + ",".join("?" for _ in contexts) + ")"]
    args: list[Any] = sorted(contexts)
    if maximum:
        checks.append("(c.highest=1 OR o.interleaved=1)")
    for name, target in terms.items():
        index = ATTRS.index(name)
        flags |= 4 << index
        op = "<=" if target.startswith(">=") else "="
        checks.append(f"c.g{index}{op}?")
        args.append(table.layout.grades.index(target.removeprefix(">=")))
    for key, value in ordinary.items():
        checks.append("c.affinity=?" if key == "affinity" else "c.level=?")
        args.append(value)
    return " AND ".join(checks), args, flags


def select_rows(
    db: sqlite3.Connection, table: ScalingTable, repository: ReadOnlyRepository, *,
    eligible: frozenset[str], contexts: frozenset[str], terms: Mapping[str, str],
    ordinary: Mapping[str, str | int], maximum: bool, branches: Sequence[Sequence[NumericPredicate]],
    manual: Sequence[NumericPredicate], include_configurations: bool,
) -> _Rows | None:
    """Return None when the source reader must distinguish a miss from unknown evidence."""
    if (not contexts or not contexts <= CONTEXTS.keys() or not ordinary.keys() <= {"affinity", "upgrade_level"}
            or ("affinity" in ordinary and not isinstance(ordinary["affinity"], str))
            or ("upgrade_level" in ordinary and type(ordinary["upgrade_level"]) is not int)):
        return None
    restriction, args, flags = _restrictions(table, terms, ordinary, contexts, maximum)
    coverage = sum(CONTEXTS[context] for context in contexts)
    result: _Rows = {}
    uncertain = False
    for batch in repository._batches(tuple(sorted(eligible))):
        placeholders = ",".join("?" for _ in batch)
        owners = db.execute(
            f"SELECT id,coverage,uncertain FROM owners WHERE entity IN ({placeholders})", batch,
        ).fetchall()
        if len(owners) != len(batch):
            return None
        uncertain |= any(not mask & coverage or problem & flags for _, mask, problem in owners)
        query = f"""
            SELECT o.entity,c.context,c.affinity,c.level,c.highest,c.coefficients,v.payload
            FROM configs c CROSS JOIN owners o ON o.id=c.owner
            CROSS JOIN measurements v ON v.id=c.measurement
            WHERE c.owner IN ({placeholders}) AND {restriction}
            ORDER BY c.owner,c.position
        """
        pending: dict[str, dict[_SeriesKey, dict[str, Any] | None]] = {}
        for eid, context, affinity, level, highest, coefficients, payload in db.execute(
            query, (*(entry[0] for entry in owners), *args),
        ):
            rows = result.get(eid)
            if rows is not None and (not include_configurations or len(rows) >= DISPLAY_LIMIT):
                continue
            values = json.loads(payload)
            if not all(p.matches(values) for p in manual):
                continue
            hits = [i for i, branch in enumerate(branches) if all(p.matches(values) for p in branch)]
            if branches and not hits:
                continue
            display = display_configuration(context, {**values, "affinity": affinity, "upgrade_level": level}, hits)
            if terms:
                raw = dict(zip(ATTRS, json.loads(coefficients), strict=True))
                fields = table.project(raw, tuple(terms))
                if not fields or not grades_match(fields["scaling_grades"], terms, table.layout):
                    return None
                display.update(fields)
            if maximum:
                # The direct reader orders tracks by their first matching
                # configuration even if the highest row occurs much later.
                tracks = pending.setdefault(eid, {})
                tracks.setdefault((context, affinity), None)
                if highest:
                    display["is_max_upgrade"] = True
                    tracks[context, affinity] = display
            else:
                result[eid] = (*(rows or ()), display) if include_configurations else ()
        for eid, tracks in pending.items():
            selected = tuple(value for value in tracks.values() if value is not None)
            if selected:
                result[eid] = selected[:DISPLAY_LIMIT] if include_configurations else ()
    return None if uncertain and not result else result
