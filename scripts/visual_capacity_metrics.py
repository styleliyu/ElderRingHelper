"""Read cgroup v2 counters without resetting them. Bytes and microseconds stay integral."""
from __future__ import annotations

from math import ceil
from pathlib import Path
import sys
from typing import Any


def _raw(root: Path, name: str) -> str:
    return (root / name).read_text(encoding="ascii").strip()


def _values(root: Path, name: str, keys: tuple[str, ...]) -> dict[str, int]:
    pairs = dict(row.split() for row in _raw(root, name).splitlines())
    for key in keys:
        if key not in pairs:
            raise ValueError(f"missing {name}/{key}")
    return {key: int(pairs[key]) for key in keys}


def counters(root: Path) -> dict[str, int]:
    sample = {
        "current": int(_raw(root, "memory.current")),
        "peak": int(_raw(root, "memory.peak")),
        "swap": int(_raw(root, "memory.swap.current")),
        **_values(root, "memory.events", ("max", "oom", "oom_kill")),
        **_values(root, "memory.stat", ("anon", "file", "pgmajfault")),
        **_values(root, "cpu.stat", ("usage_usec", "nr_throttled")),
    }
    if (root / "memory.swap.peak").exists():
        sample["swap_peak"] = int(_raw(root, "memory.swap.peak"))
    return sample


def isolated(root: Path, *, interfaces: set[str], pid: int, memory_mib: int = 1200) -> None:
    if interfaces != {"lo"} or pid != 1:
        raise ValueError("start a fresh, network-disabled test container as PID 1")
    quota, period = _raw(root, "cpu.max").split()
    if (int(_raw(root, "memory.max")) != memory_mib << 20
            or int(_raw(root, "memory.swap.max")) != 848 << 20
            or int(period) <= 0 or int(quota) != 2 * int(period)):
        raise ValueError("cgroup limits differ from the requested rehearsal")
    values = counters(root)
    if values["oom"] or values["oom_kill"]:
        raise ValueError("existing cgroup oom events")


def delta(before: dict[str, int], after: dict[str, int]) -> dict[str, int]:
    keys = ("max", "oom", "oom_kill", "pgmajfault", "usage_usec", "nr_throttled")
    increments = {key: after[key] - before[key] for key in keys}
    if min(increments.values()) < 0:
        raise ValueError("inconsistent cgroup counter")
    if increments["oom"] or increments["oom_kill"]:
        raise ValueError("cgroup oom detected")
    return increments


def measures(rows: list[dict[str, Any]]) -> dict[str, Any]:
    """Nearest-rank successful reads. Expected capability denials are not reads or errors."""
    for row in rows:
        if (type(row["ok"]) is not bool or type(row["ms"]) not in (int, float)
                or not 0 <= row["ms"] <= sys.float_info.max
                or type(row["bytes"]) is not int or row["bytes"] < 0):
            raise ValueError("invalid capacity observation")
    denied = sum(row["ok"] and row.get("code") == 503 for row in rows)
    good = sorted(row["ms"] for row in rows if row["ok"] and row.get("code") != 503)
    return {
        "requests": len(rows),
        "errors": len(rows) - len(good) - denied,
        **({"denied": denied} if denied else {}),
        "p50_ms": good[ceil(len(good) * .50) - 1] if good else None,
        "p95_ms": good[ceil(len(good) * .95) - 1] if good else None,
        "bytes": sum(row["bytes"] for row in rows),
    }
