"""Read-only checks against the offline standard store. Return concrete matches, not merged entities."""
import math
import sqlite3
from dataclasses import dataclass
from typing import Literal


@dataclass(frozen=True)
class Bound:
    category: str
    attribute: str
    unit: str
    operator: Literal["=", "<", ">", "<=", ">="]
    value: float


def configurations(db: sqlite3.Connection, release: str, context: str, bounds: tuple[Bound, ...],
                   *, version: str, level: int | None = None, affinity: str | None = None,
                   max_weight: float | None = None) -> list[tuple[str, str]]:
    clauses = ["c.release=?", "c.version=?", "c.context=?"]
    params: list[object] = [release, version, context]
    for sql, value in (("c.level=?", level), ("c.affinity=?", affinity), ("c.weight<=?", max_weight)):
        if value is not None:
            clauses.append(sql)
            params.append(value)
    for b in bounds:
        if b.operator not in ("=", "<", ">", "<=", ">=") or not math.isfinite(b.value):
            raise ValueError("invalid bound")
        clauses.append("EXISTS (SELECT 1 FROM measurements m WHERE m.release=c.release AND m.configuration=c.id "
                       f"AND m.category=? AND m.attribute=? AND m.unit=? AND m.magnitude {b.operator} ?)")
        params.extend((b.category, b.attribute, b.unit, b.value))
    return [(row[0], row[1]) for row in db.execute(
        "SELECT c.entity,c.id FROM configurations c WHERE " + " AND ".join(clauses) + " ORDER BY c.entity,c.id", params)]


def routes(db: sqlite3.Connection, release: str, entity: str, *, method: str,
           prerequisites: tuple[str, ...] = (), price: tuple[str, int] | None = None) -> list[str]:
    clauses = ["r.release=?", "r.entity=?", "r.method=?"]
    params: list[object] = [release, entity, method]
    for prerequisite in prerequisites:
        clauses.append("EXISTS (SELECT 1 FROM conditions c WHERE c.release=r.release AND c.route=r.id "
                       "AND c.kind='prerequisites' AND c.entity=?)")
        params.append(prerequisite)
    if price is not None:
        clauses.append("EXISTS (SELECT 1 FROM conditions c WHERE c.release=r.release AND c.route=r.id "
                       "AND c.kind='requirements' AND c.currency=? AND c.quantity<=?)")
        params.extend(price)
    return [r[0] for r in db.execute("SELECT r.id FROM routes r WHERE " + " AND ".join(clauses) + " ORDER BY r.id", params)]
