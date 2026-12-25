"""Bound large overlay comparisons to a batch of entities, preserving source order."""
from __future__ import annotations

from collections import defaultdict
from collections.abc import Iterable, Iterator, Mapping, Sequence
import json
import sqlite3
from typing import Any, TypeVar


_Row = dict[str, Any]
_Details = dict[tuple[str, str], _Row]
_Groups = dict[str, list[_Row]]
_T = TypeVar("_T")
_ENTITY_BATCH = 32
_ID_BATCH = 512


def _batches(values: Sequence[_T], size: int) -> Iterator[Sequence[_T]]:
    for start in range(0, len(values), size):
        yield values[start:start + size]


def _marks(values: Sequence[Any]) -> str:
    return ",".join("?" for _ in values)


def _base_details(
    db: sqlite3.Connection, build_id: str, ids: Sequence[str],
) -> dict[str, _Details]:
    result: dict[str, _Details] = defaultdict(dict)
    for batch in _batches(ids, _ID_BATCH):
        rows = {
            str(r["detail_record_id"]): r
            for r in db.execute(
                f"SELECT * FROM detail_records WHERE build_id=? AND detail_record_id IN ({_marks(batch)})",
                (build_id, *batch),
            )
        }
        # The legacy scan kept the last record per (entity, context, kind).
        for record_id in batch:
            r = rows.pop(record_id)
            eid = str(r["entity_id"])
            key = (str(r["context"]), str(r["detail_kind"]))
            result[eid][key] = {
                "detail_record_id": record_id,
                "entity_id": eid,
                "detail_kind": key[1],
                "context": key[0],
                "upgrade_level": r["upgrade_level"],
                "affinity": r["affinity"],
                "base": json.loads(r["base_json"]),
                "multipliers": json.loads(r["multipliers_json"]),
                "scaling": json.loads(r["scaling_json"]),
                "computed": json.loads(r["computed_json"]) if r["computed_json"] else None,
                "effects": json.loads(r["effects_json"]),
            }
    return result


def runtime_detail_groups(
    db: sqlite3.Connection,
    build_id: str,
    entities: Sequence[_Row],
    review: Mapping[str, _Row],
    records: Iterable[_Row],
) -> Iterator[tuple[_Row, _Details, _Details]]:
    """Walk projected records in entity order. Remapped base IDs need not be monotone."""
    record_ids: dict[str, list[str]] = defaultdict(list)
    for row in db.execute("SELECT entity_id, detail_record_id FROM detail_records WHERE build_id=?", (build_id,)):
        record_ids[str(row["entity_id"])].append(str(row["detail_record_id"]))
    remaining = set(record_ids)
    stream = iter(records)
    record = next(stream, None)
    for batch in _batches(entities, _ENTITY_BATCH):
        original_ids = [(review.get(ent["entity_id"]) or {}).get("original_entity_id") for ent in batch]
        ids = [rid for eid in dict.fromkeys(original_ids) for rid in record_ids.get(eid, ())]
        base = _base_details(db, build_id, ids)
        remaining.difference_update(original_ids)
        for ent, orig_eid in zip(batch, original_ids, strict=True):
            local: _Details = {}
            while record is not None and record["entity_id"] == ent["entity_id"]:
                local[record["context"], record["detail_kind"]] = record
                record = next(stream, None)
            yield ent, local, base.get(orig_eid, {})
        del base
    if record is not None:
        raise ValueError("detail record outside projected entity order")
    # The original full scan also rejected malformed JSON on removed or unmapped records.
    for batch in _batches(sorted(remaining), _ENTITY_BATCH):
        _base_details(db, build_id, [rid for eid in batch for rid in record_ids[eid]])


def _member_batches(
    plans: Mapping[str, _Row], inheritable: set[str],
) -> Iterator[tuple[Sequence[str], dict[str, str]]]:
    live = sorted(eid for eid, plan in plans.items() if plan["storage_mode"] != "tombstone")
    for batch in _batches(live, _ENTITY_BATCH):
        yield batch, {eid: str(plans[eid]["base_entity_id"]) for eid in batch if eid in inheritable}


def _equipment_rows(
    db: sqlite3.Connection, release: str, ids: Sequence[str], *, mechanics: bool,
) -> _Groups:
    rows: _Groups = defaultdict(list)
    if not ids:
        return rows
    if mechanics:
        sql = f"SELECT * FROM mechanics WHERE release=? AND entity IN ({_marks(ids)}) ORDER BY entity, id"
    else:
        sql = (
            f"SELECT * FROM configurations WHERE release=? AND entity IN ({_marks(ids)}) "
            "ORDER BY entity, context, COALESCE(affinity,''), COALESCE(level,-1), id"
        )
    for row in db.execute(sql, (release, *ids)):
        rows[str(row["entity"])].append(dict(row))
    return rows


def _measurements(db: sqlite3.Connection, release: str, configs: _Groups) -> _Groups:
    ids = [row["id"] for rows in configs.values() for row in rows]
    measurements: _Groups = defaultdict(list)
    for batch in _batches(ids, _ID_BATCH):
        for row in db.execute(
            "SELECT configuration, category, attribute, magnitude, unit FROM measurements "
            f"WHERE release=? AND configuration IN ({_marks(batch)}) ORDER BY configuration, category, attribute",
            (release, *batch),
        ):
            measurements[str(row["configuration"])].append(dict(row))
    return measurements


def configuration_groups(
    base: sqlite3.Connection, mod: sqlite3.Connection, base_key: str, mod_key: str,
    plans: Mapping[str, _Row], inheritable: set[str],
) -> Iterator[tuple[str, list[_Row], list[_Row], _Groups, _Groups]]:
    for ids, mapping in _member_batches(plans, inheritable):
        originals = _equipment_rows(base, base_key, list(mapping.values()), mechanics=False)
        current = _equipment_rows(mod, mod_key, ids, mechanics=False)
        old_meas = _measurements(base, base_key, originals)
        new_meas = _measurements(mod, mod_key, current)
        for eid in ids:
            previous = originals.get(mapping[eid], []) if eid in mapping else []
            selected = current.get(eid, [])
            yield (
                eid, previous, selected,
                {r["id"]: old_meas.get(r["id"], []) for r in previous},
                {r["id"]: new_meas.get(r["id"], []) for r in selected},
            )
        del old_meas, new_meas


def mechanics_groups(
    base: sqlite3.Connection, mod: sqlite3.Connection, base_key: str, mod_key: str,
    plans: Mapping[str, _Row], inheritable: set[str],
) -> Iterator[tuple[str, str | None, list[_Row], list[_Row]]]:
    for ids, mapping in _member_batches(plans, inheritable):
        originals = _equipment_rows(base, base_key, list(mapping.values()), mechanics=True)
        current = _equipment_rows(mod, mod_key, ids, mechanics=True)
        for eid in ids:
            previous = originals.get(mapping[eid], []) if eid in mapping else []
            yield eid, mapping.get(eid), previous, current.get(eid, [])
        del originals, current
