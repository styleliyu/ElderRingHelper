"""Filter the existing detail projection without reloading full equipment records."""
from __future__ import annotations

from collections.abc import Iterator, Mapping, Sequence
import json
import sqlite3
from typing import Any
import zlib

from elden_rag.domain.equipment import FIELD_LABELS, NumericPredicate, matches_selection
from elden_rag.domain.weapon_scaling import ScalingUnavailable, requires_source_rows


COLUMNS = {field: "n" + str(i) for i, field in enumerate(FIELD_LABELS)}
DISPLAY_LIMIT = 8


def _numeric_clause(predicates: Sequence[NumericPredicate]) -> tuple[str, list[float]]:
    checks, args = [], []
    for predicate in predicates:
        column = COLUMNS[predicate.field]
        if predicate.operator == "between":
            checks.append(f"{column} BETWEEN ? AND ?")
            args.extend([predicate.value, predicate.upper])
        elif predicate.operator == "not_gt":
            checks.append(f"({column} IS NULL OR {column}<=?)")
            args.append(predicate.value)
        else:
            checks.append(column + {"gt": ">", "lt": "<", "eq": "="}[predicate.operator] + "?")
            args.append(predicate.value)
    return "(" + (" AND ".join(checks) or "1") + ")", args


def display_configuration(context: str, values: Mapping[str, Any], hits: list[int]) -> dict[str, Any]:
    return {
        "context": context, "affinity": values.get("affinity"),
        "upgrade_level": values.get("upgrade_level"), "branches": hits,
        "values": {key: values.get(key) for key in (
            "weight", "requirements", "fp_cost", "stamina_cost", "status_buildup",
        )},
    }


def _display_rows(
    conn: sqlite3.Connection, owners: list[str], contexts: str, condition: str, params: list[float | str],
) -> Iterator[tuple[str, str, bytes]]:
    # LIMIT belongs inside each owner's subquery. A window over the overlay
    # materializes its UNION before SQLite can apply the owner restriction.
    row = (
        "SELECT * FROM (SELECT entity_id,context,ordinal,payload FROM equipment "
        "WHERE entity_id=? AND context IN (SELECT value FROM json_each(?)) AND "
        f"{condition} ORDER BY context,ordinal LIMIT {DISPLAY_LIMIT})"
    )
    variable_limit = conn.getlimit(sqlite3.SQLITE_LIMIT_VARIABLE_NUMBER)
    compound_limit = conn.getlimit(sqlite3.SQLITE_LIMIT_COMPOUND_SELECT)
    batch_size = max(1, min(16, compound_limit, variable_limit // (len(params) + 2)))
    for start in range(0, len(owners), batch_size):
        batch = owners[start:start + batch_size]
        sql = " UNION ALL ".join([row] * len(batch)) + " ORDER BY entity_id,context,ordinal"
        args = [value for eid in batch for value in (eid, contexts, *params)]
        for owner, context, _, payload in conn.execute(sql, args):
            yield owner, context, payload


def _can_use_axes(selected: Mapping[str, str | int]) -> bool:
    # SQLite would coerce strings, booleans and floats to numbers in an INTEGER
    # column. Only issue predicates whose types match the payload exactly.
    return (selected.keys() <= {"affinity", "upgrade_level"}
            and ("affinity" not in selected or type(selected["affinity"]) is str)
            and ("upgrade_level" not in selected or (type(selected["upgrade_level"]) is int
                 and -(1 << 63) <= selected["upgrade_level"] < 1 << 63)))


def read_equipment(
    conn: sqlite3.Connection, *, branches: Sequence[Sequence[NumericPredicate]],
    manual: Sequence[NumericPredicate], entity_ids: frozenset[str], contexts: frozenset[str],
    include_configurations: bool, selected: Mapping[str, str | int] | None,
    projected_axes: bool = False,
) -> tuple[dict[str, tuple[dict[str, Any], ...]], frozenset[str]]:
    if requires_source_rows(selected):
        raise ScalingUnavailable("projection_lacks_scaling_sources")
    base, base_args = _numeric_clause(manual)
    alternatives = [_numeric_clause(branch) for branch in branches]
    condition = base + (" AND (" + " OR ".join(c[0] for c in alternatives) + ")" if alternatives else "")
    params: list[float | str] = [*base_args, *(x for _, values in alternatives for x in values)]
    if projected_axes and selected and _can_use_axes(selected):
        for axis in ("affinity", "upgrade_level"):
            if axis in selected:
                condition += f" AND {axis}=?"
                params.append(selected[axis])
        selected = None
    equipment_ids = frozenset(row[0] for row in conn.execute("SELECT entity_id FROM equipment_entities"))
    owners = sorted(entity_ids & equipment_ids)
    if not owners or not contexts:
        return {}, equipment_ids
    contexts_json = json.dumps(sorted(contexts))
    if not include_configurations and not selected:
        # An eligible item can have hundreds of reinforcement levels. The
        # admission pass needs only one qualifying row, even on an overlay.
        sql = ("SELECT i.value FROM json_each(?) i WHERE EXISTS (SELECT 1 FROM equipment "
               "WHERE entity_id=i.value AND context IN (SELECT value FROM json_each(?)) AND "
               f"{condition})")
        args = [json.dumps(owners), contexts_json, *params]
        return {row[0]: () for row in conn.execute(sql, args)}, equipment_ids
    if selected:
        # Affinity and level live inside the compressed payload. Filter these
        # before applying the display limit, including on old projections.
        sql = ("SELECT entity_id,context,payload FROM equipment WHERE " + condition
               + " AND entity_id IN (SELECT value FROM json_each(?))"
               + " AND context IN (SELECT value FROM json_each(?)) ORDER BY entity_id,context,ordinal")
        source = conn.execute(sql, [*params, json.dumps(owners), contexts_json])
    else:
        source = _display_rows(conn, owners, contexts_json, condition, params)
    matches: dict[str, list[dict[str, Any]]] = {}
    for entity_id, context, payload in source:
        rows = matches.get(entity_id)
        if rows is not None and (not include_configurations or len(rows) >= DISPLAY_LIMIT):
            continue
        values = json.loads(zlib.decompress(payload))
        if selected and not matches_selection(values, selected):
            continue
        rows = matches.setdefault(entity_id, [])
        if include_configurations:
            hits = [i for i, branch in enumerate(branches) if all(p.matches(values) for p in branch)]
            rows.append(display_configuration(context, values, hits))
    return {entity_id: tuple(rows) for entity_id, rows in matches.items()}, equipment_ids
