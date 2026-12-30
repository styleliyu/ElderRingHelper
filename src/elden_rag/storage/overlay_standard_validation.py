"""Compare a staged standard release with the rows exposed by its sparse views."""
from __future__ import annotations

from contextlib import closing
from itertools import zip_longest
import json
import sqlite3
from typing import Any


def mechanical_values(computed: Any) -> Any:
    """Compare inherited parameters separately from release-specific citations."""
    if isinstance(computed, dict):
        return {key: mechanical_values(value) for key, value in computed.items()
                if key not in ("source_refs", "formula_version")}
    if isinstance(computed, list):
        return [mechanical_values(value) for value in computed]
    return computed


def _mechanics_equal(left: tuple, right: tuple) -> bool:
    if left[:5] != right[:5]:
        return False

    def values(raw: str | None, inherited: bool) -> str:
        value = json.loads(raw) if raw is not None else None
        if inherited:
            value = mechanical_values(value)
            # A sparse merge emits an explicit empty list for an absent optional list.
            equipment = value.get("equipment") if isinstance(value, dict) else None
            if isinstance(equipment, dict) and equipment.get("custom_variants") == []:
                del equipment["custom_variants"]
        return json.dumps(value, sort_keys=True, allow_nan=False)

    for index in range(5, 10):
        if left[index] != right[index]:
            inherited = index == 8 and not right[10]
            if values(left[index], inherited) != values(right[index], inherited):
                return False
    return True


def verify_standard_rows(stage: sqlite3.Connection, effective: sqlite3.Connection, release: str) -> None:
    """Check membership, child keys and measurements before publishing an overlay.

    Physical configuration IDs can change when a row is inherited. Resolve
    measurement references in each database and compare their logical slots.
    A left join keeps orphaned measurements visible to the check.
    """
    def compare(table: str, query: str, *, stage_filter: str = "", effective_filter: str = "") -> None:
        # Retained tracebacks keep partially consumed cursors alive. Close both
        # before the writer attempts to remove the failed candidate on Windows.
        with (
            closing(stage.execute(query.format(scope=stage_filter), (release,))) as original,
            closing(effective.execute(query.format(scope=effective_filter), (release,))) as actual,
        ):
            for number, (left, right) in enumerate(zip_longest(original, actual), start=1):
                if left is not None and right is not None:
                    a, b = tuple(left), tuple(right)
                    if a == b or (table == "mechanics" and _mechanics_equal(a, b)):
                        continue
                raise ValueError(f"overlay standard readback mismatch in {table} at row {number}")

    compare(
        "entities", "SELECT id,kind FROM entities WHERE release=? {scope} ORDER BY id",
        stage_filter="AND kind != 'tombstone'",
    )
    compare(
        "names",
        "SELECT entity,role,language,value,normalized FROM names WHERE release=? {scope} "
        "ORDER BY entity,role,language,normalized,value",
        stage_filter=(
            "AND NOT EXISTS (SELECT 1 FROM entities e WHERE e.release=names.release "
            "AND e.id=names.entity AND e.kind='tombstone')"
        ),
    )
    if effective.execute(
        "SELECT 1 FROM configurations WHERE release=? GROUP BY id HAVING count(*) > 1 LIMIT 1", (release,)
    ).fetchone():
        raise ValueError("overlay standard readback has duplicate configurations identifiers")
    compare(
        "configurations",
        "SELECT entity,context,form,affinity,level,weight,fp_cost,stamina_cost FROM configurations "
        "WHERE release=? ORDER BY entity,context,form,affinity,level,weight,fp_cost,stamina_cost",
    )
    compare(
        "measurements",
        "SELECT c.entity,c.context,c.form,c.affinity,c.level,m.category,m.attribute,m.magnitude,m.unit "
        "FROM measurements m LEFT JOIN configurations c ON c.release=m.release AND c.id=m.configuration "
        "WHERE m.release=? ORDER BY c.entity,c.context,c.form,c.affinity,c.level,m.category,m.attribute,m.magnitude,m.unit",
    )
    compare(
        "mechanics",
        "SELECT entity,context,kind,affinity,level,base,multipliers,scaling,computed,effects,{scope} "
        "FROM mechanics m WHERE release=? "
        "ORDER BY entity,context,kind,affinity,level",
        stage_filter="1",
        effective_filter=("EXISTS (SELECT 1 FROM main.ov_mechanics_local l "
                          "WHERE l.release=m.release AND l.id=m.id AND l.entity=m.entity)"),
    )
