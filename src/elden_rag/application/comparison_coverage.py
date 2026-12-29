"""Explain a limited comparison without leaking audit notes, source rows or inferred stats."""
from __future__ import annotations

from collections.abc import Mapping
from typing import Any

from elden_rag.domain.entry_detail import DatasetDiffItem, DiffCoverage


_SUMMARY: dict[DiffCoverage, tuple[str, str]] = {
    "description": (
        "词条说明与原版不同，尚无可对照的数值。",
        "The description differs from the base game. No stat comparison is available.",
    ),
    "description_and_parameters": (
        "说明和参数均有改动，尚无逐项数值对照。",
        "The description and parameters changed. Individual stat changes are unavailable.",
    ),
    "parameters": (
        "参数与原版不同，尚无逐项数值对照。",
        "The parameters changed. Individual stat changes are unavailable.",
    ),
    "mechanic": (
        "机制规则与原版不同，尚无可对照的数值。",
        "The mechanic differs from the base game. No stat comparison is available.",
    ),
    "text_checked": (
        "目前只对照了文本，数值和机制是否有变化尚未核实。",
        "Only the text has been compared. Changes to stats and mechanics are unconfirmed.",
    ),
}
_PARAMETER_TABLES = frozenset({
    "EquipParamWeapon", "EquipParamGoods", "EquipParamGem", "EquipParamAccessory", "Magic",
    "Bullet", "SpEffectParam", "SwordArtsParam", "NpcParam", "AtkParam_Pc",
})


def coverage_text(kind: str | None, *, is_en: bool = False) -> str | None:
    if kind not in _SUMMARY:
        return None
    return _SUMMARY[kind][int(is_en)]


def _field(item: object) -> str:
    if isinstance(item, DatasetDiffItem):
        return item.field
    if isinstance(item, Mapping) and isinstance(item.get("field"), str):
        return item["field"]
    return ""


def _parameter(field: str) -> bool:
    if field in ("refId", "compatible_ashes", "guardBaseRepel"):
        return True
    return field.partition("#")[0].partition(".")[0] in _PARAMETER_TABLES


def coverage_kind(
    status: str, dimensions: Any, items: Any, previous: Any, *, visible: bool,
) -> DiffCoverage | None:
    if visible or status not in {"modified", "partial"}:
        return None
    if not isinstance(items, (tuple, list)) or not isinstance(dimensions, (tuple, list)):
        return None
    if not items and not dimensions and isinstance(previous, str) and previous in _SUMMARY:
        return previous if (status == "partial") == (previous == "text_checked") else None
    if status == "partial":
        return "text_checked" if not items and tuple(dimensions) == ("text",) else None
    if not items:
        return "mechanic" if tuple(dimensions) == ("mechanic_declaration",) else None
    fields = {_field(item) for item in items}
    if fields == {"description"}:
        return "description"
    if not all(_parameter(field) for field in fields - {"description"}):
        return None
    return "description_and_parameters" if "description" in fields else "parameters"
