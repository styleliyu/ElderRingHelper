"""Filter the existing detail projection without reloading full equipment records."""
from __future__ import annotations

from collections.abc import Mapping, Sequence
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


def read_equipment(
    conn: sqlite3.Connection, *, branches: Sequence[Sequence[NumericPredicate]],
    manual: Sequence[NumericPredicate], entity_ids: frozenset[str], contexts: frozenset[str],
    include_configurations: bool, selected: Mapping[str, str | int] | None, overlay: bool,
) -> tuple[dict[str, tuple[dict[str, Any], ...]], frozenset[str]]:
    if requires_source_rows(selected):
        raise ScalingUnavailable("projection_lacks_scaling_sources")
    base, base_args = _numeric_clause(manual)
    alternatives = [_numeric_clause(branch) for branch in branches]
    condition = base + (" AND (" + " OR ".join(c[0] for c in alternatives) + ")" if alternatives else "")
    args = [*base_args, *(x for _, values in alternatives for x in values),
            json.dumps(sorted(entity_ids)), json.dumps(sorted(contexts))]
    scope = (condition + " AND entity_id IN (SELECT value FROM json_each(?))"
             " AND context IN (SELECT value FROM json_each(?))")
    equipment_ids = frozenset(row[0] for row in conn.execute("SELECT entity_id FROM equipment_entities"))
    if not entity_ids or not contexts:
        return {}, equipment_ids
    if not include_configurations and not selected:
        sql = "SELECT DISTINCT entity_id FROM equipment WHERE " + scope + " ORDER BY entity_id"
        return {row[0]: () for row in conn.execute(sql, args)}, equipment_ids
    if selected or overlay:
        # Affinity and level live in the compressed payload. Applying a SQL cap first
        # would hide valid configurations. A self-join on the overlay also materializes
        # the entire UNION view, even when only a few entities are requested.
        sql = ("SELECT entity_id,context,payload FROM equipment WHERE " + scope
               + " ORDER BY entity_id,context,ordinal")
    else:
        sql = ("WITH eligible AS (SELECT entity_id,context,ordinal,ROW_NUMBER() OVER "
               "(PARTITION BY entity_id ORDER BY context,ordinal) AS n FROM equipment WHERE " + scope + ") "
               "SELECT e.entity_id,e.context,e.payload FROM eligible x JOIN equipment e ON "
               "e.entity_id=x.entity_id AND e.context=x.context AND e.ordinal=x.ordinal "
               f"WHERE x.n<={DISPLAY_LIMIT} ORDER BY e.entity_id,e.context,e.ordinal")
    matches: dict[str, list[dict[str, Any]]] = {}
    for entity_id, context, payload in conn.execute(sql, args):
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
