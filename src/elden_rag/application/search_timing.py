"""Opt-in search timings, independent of retrieval and response projection."""

from __future__ import annotations

import time
from typing import Any


_TOP_LEVEL_TIMING_STAGES = (
    "planning",
    "configuration_filtering",
    "p1_retrieval",
    "vector",
    "fusion",
    "evidence_hydration",
    "folding_and_pagination",
    "response_projection",
)


class SearchTiming:
    """Low-overhead, opt-in timing recorder for the P2.4 protocol."""

    def __init__(self, enabled: bool) -> None:
        self.enabled = bool(enabled)
        self._started = time.perf_counter() if self.enabled else None
        self._top: dict[str, float] = {}
        self._sub: dict[str, dict[str, float]] = {}

    def begin(self) -> float | None:
        return time.perf_counter() if self.enabled else None

    def end(self, name: str, started: float | None) -> None:
        if not self.enabled or started is None:
            return
        self._top[name] = max(0.0, (time.perf_counter() - started) * 1000.0)

    def end_sub(
        self,
        parent: str,
        name: str,
        started: float | None,
        *,
        accumulate: bool = False,
    ) -> None:
        if not self.enabled or started is None:
            return
        value = max(0.0, (time.perf_counter() - started) * 1000.0)
        values = self._sub.setdefault(parent, {})
        values[name] = values.get(name, 0.0) + value if accumulate else value

    def set_sub(self, parent: str, name: str, value: float | int | None) -> None:
        if not self.enabled:
            return
        self._sub.setdefault(parent, {})[name] = max(0.0, float(value or 0.0))

    def ensure_sub(self, parent: str, name: str) -> None:
        if self.enabled:
            self._sub.setdefault(parent, {}).setdefault(name, 0.0)

    def diagnostics(self) -> dict[str, Any]:
        if not self.enabled or self._started is None:
            return {}
        total = max(0.0, (time.perf_counter() - self._started) * 1000.0)
        top = {
            name: max(0.0, float(self._top.get(name, 0.0)))
            for name in _TOP_LEVEL_TIMING_STAGES
        }
        accounted = sum(top.values())
        unattributed = total - accounted
        ratio = abs(unattributed) / total if total > 0.0 else 0.0
        return {
            "stage_timing_version": "p2_4-stage-timing-v1",
            "stage_timing_enabled": True,
            "stage_timings_ms": {
                **top,
                "total": total,
                "unattributed_ms": unattributed,
            },
            "substage_timings_ms": {
                parent: {
                    name: max(0.0, float(value))
                    for name, value in sorted(values.items())
                }
                for parent, values in sorted(self._sub.items())
            },
            "timing_integrity": {
                "top_level_sum_ms": accounted,
                "unattributed_ms": unattributed,
                "unattributed_ratio": ratio,
                "within_total_5_percent": ratio <= 0.05,
            },
        }
