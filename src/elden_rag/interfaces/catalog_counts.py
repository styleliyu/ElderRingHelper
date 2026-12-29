"""Counts available to readers of a title-only catalogue."""
from __future__ import annotations

from typing import Any


def public_catalog_counts(summary: dict[str, Any]) -> dict[str, Any]:
    type_counts = dict(summary.get("type_counts", {}))
    return {
        "total": summary["total"],
        "type_counts": type_counts,
        "category_counts": dict(summary.get("category_counts", {})),
        "facets": {"types": [
            {"value": kind, "count": count} for kind, count in sorted(type_counts.items())
        ]},
        "illustrated": 0,
        "numeric_fields": {},
        "category_labels": {},
        "mod_diff_applicable": False,
    }
