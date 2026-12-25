"""Shared public presentation projector for acquisition & preview text.

Separates internal verification notes (award roots, row numbers, mapping progress,
raw parameter/flag identifiers) from player-actionable acquisition records across
Detail API, Search previews, Evidence summaries, and SSR pages.
"""
from __future__ import annotations

from collections.abc import Mapping
import re
from typing import Any

from elden_rag.domain.acquisition import (
    strip_audit_suffix as strip_audit_suffix,
    is_technical_placeholder as is_technical_placeholder,
    sanitize_public_location as sanitize_public_location,
    sanitize_public_text as sanitize_public_text,
    sanitize_condition_item as sanitize_condition_item,
    sanitize_condition_value as sanitize_condition_value,
    sanitize_acquisition_fields as sanitize_acquisition_fields,
    sanitize_acquisition_dict as sanitize_acquisition_dict,
)


UNCONFIRMED_ACQUISITION_ZH = "暂未确认获取方式。"
UNCONFIRMED_ACQUISITION_EN = "Acquisition method unconfirmed."


def format_condition_texts(value: Any, *, is_en: bool) -> list[str]:
    """Extract clean human-readable strings from requirements/prerequisites for SSR."""
    if value is None:
        return []
    items = value if isinstance(value, (list, tuple)) else [value]
    texts: list[str] = []
    for raw in items:
        item = sanitize_condition_item(raw)
        if item is None:
            continue
        if isinstance(item, str):
            texts.append(item)
            continue
        if isinstance(item, Mapping):
            chosen = (
                item.get("summary_en")
                or item.get("summary")
                or item.get("description")
                or item.get("text")
                or item.get("summary_zh")
                if is_en
                else item.get("summary_zh")
                or item.get("summary")
                or item.get("description")
                or item.get("text")
                or item.get("summary_en")
            )
            if isinstance(chosen, str) and chosen.strip():
                texts.append(chosen.strip())
    return texts


def format_region_and_location(region: str | None, location: str | None) -> str:
    """Join region and location without duplicating leading 'Region :: ' prefixes."""
    reg = region.strip() if isinstance(region, str) and region.strip() else None
    loc = location.strip() if isinstance(location, str) and location.strip() else None
    if reg and loc:
        pattern = re.compile(rf"^{re.escape(reg)}\s*(?:::|·|\||—|–)\s*", re.IGNORECASE)
        stripped = pattern.sub("", loc).strip()
        loc = stripped or None
        if loc and loc.casefold() == reg.casefold():
            loc = None
    return " · ".join(dict.fromkeys(part for part in (reg, loc) if part))


_GRACE_DISTANCE_RE = re.compile(
    r'^距赐福[“"「]([^”"」]+)[”"」]约\s*(\d+(?:\.\d+)?)\s*米(?:（[^）]*）|\([^)]*\))?$'
)


def collapse_grace_distances(raw: str) -> str:
    """Merge repeated distance measurements referencing the same Site of Grace."""
    parts = [strip_audit_suffix(seg) for seg in re.split(r"[；;]\s*", raw)]
    parts = [p for p in parts if p and not is_technical_placeholder(p)]
    if not parts:
        return ""
    grouped: dict[str, list[float]] = {}
    order: list[str] = []
    remainder: list[str] = []
    for part in parts:
        match = _GRACE_DISTANCE_RE.match(part)
        if not match:
            remainder.append(part)
            continue
        grace = match.group(1).strip()
        dist = float(match.group(2))
        if grace not in grouped:
            grouped[grace] = []
            order.append(grace)
        grouped[grace].append(dist)
    if not grouped or remainder:
        return "；".join(dict.fromkeys(parts))
    formatted: list[str] = []
    for grace in sorted(order, key=lambda g: (min(grouped[g]), -len(grouped[g]), g)):
        dists = grouped[grace]
        lo = int(min(dists)) if float(min(dists)).is_integer() else min(dists)
        hi = int(max(dists)) if float(max(dists)).is_integer() else max(dists)
        dist_str = f"约 {lo} 米" if lo == hi else f"约 {lo}–{hi} 米"
        if len(dists) > 1:
            formatted.append(f"赐福「{grace}」附近（{len(dists)} 处，{dist_str}）")
        else:
            formatted.append(f"赐福「{grace}」附近（{dist_str}）")
    return "；".join(formatted)


def needs_location_placeholder(rec: Mapping[str, Any]) -> bool:
    """Partial records omit unknown locations rather than fabricating placeholders."""
    _ = rec
    return False
