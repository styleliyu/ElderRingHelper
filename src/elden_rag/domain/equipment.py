"""Numeric constraints shared by search and the equipment read models."""
from __future__ import annotations

from dataclasses import asdict, dataclass
import math
from typing import Any, Mapping

from elden_rag.domain.weapon_scaling import matches_source_selection, requires_source_rows


FIELD_LABELS = {
    "weight": "重量", "fp_cost": "专注值消耗", "stamina_cost": "精力消耗",
    **{f"requirements.{key}": label + "需求" for key, label in (
        ("strength", "力量"), ("dexterity", "灵巧"), ("intelligence", "智力"),
        ("faith", "信仰"), ("arcane", "感应"))},
    **{f"status_buildup.{key}": label + "积累" for key, label in (
        ("bleed", "出血"), ("frost", "冻伤"), ("poison", "中毒"),
        ("scarlet_rot", "猩红腐败"), ("sleep", "催眠"),
        ("madness", "发狂"), ("death_blight", "死诞"))},
}


@dataclass(frozen=True, slots=True)
class NumericPredicate:
    field: str
    operator: str
    value: float
    upper: float | None = None

    def __post_init__(self) -> None:
        if self.field not in FIELD_LABELS or self.operator not in {"gt", "lt", "eq", "between", "not_gt"}:
            raise ValueError("unsupported numeric condition")
        if not math.isfinite(self.value) or (self.upper is not None and not math.isfinite(self.upper)):
            raise ValueError("numeric condition must be finite")
        if self.operator == "between" and (self.upper is None or self.value > self.upper):
            raise ValueError("between requires ordered endpoints")

    def matches(self, row: Mapping[str, Any]) -> bool:
        value: Any = row
        for key in self.field.split("."):
            value = value.get(key) if isinstance(value, Mapping) else None
        if type(value) not in (int, float) or not math.isfinite(value):
            return self.operator == 'not_gt'
        if self.operator == 'not_gt':
            return value <= self.value
        if self.operator == "between":
            return self.value <= value <= self.upper
        return {"gt": value > self.value, "lt": value < self.value, "eq": value == self.value}[self.operator]

    def as_dict(self) -> dict[str, Any]:
        return asdict(self)


def matches_selection(row: Mapping[str, Any], selected: Mapping[str, str | int]) -> bool:
    if requires_source_rows(selected):
        if not matches_source_selection(row, selected):
            return False
        selected = ordinary_selection(selected)
    return all(type(row.get(key)) is type(value) and row[key] == value for key, value in selected.items())


def ordinary_selection(selected: Mapping[str, str | int]) -> dict[str, str | int]:
    return {key: value for key, value in selected.items()
            if not key.startswith("scaling.") and not (key == "upgrade_level" and value == "max")}
