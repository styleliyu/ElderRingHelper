"""Explicit numeric conditions on one sourced configuration and context."""
from __future__ import annotations

import math
from typing import Any, Literal

from pydantic import BaseModel, ConfigDict, model_validator


STAT_FIELDS = (
    "requirements.strength", "requirements.dexterity", "requirements.intelligence",
    "requirements.faith", "requirements.arcane", "weight", "fp_cost", "stamina_cost",
    "status_buildup.bleed", "status_buildup.frost", "status_buildup.poison",
    "status_buildup.scarlet_rot", "status_buildup.sleep", "status_buildup.madness",
    "status_buildup.death_blight",
)


class NumericCondition(BaseModel):
    model_config = ConfigDict(extra="forbid", allow_inf_nan=False)
    field: str
    operator: Literal["gt", "lt", "eq", "between"]
    value: float
    upper: float | None = None

    @model_validator(mode="after")
    def validate_condition(self) -> "NumericCondition":
        if self.field not in STAT_FIELDS:
            raise ValueError("unsupported numeric field")
        if self.operator == "between":
            if self.upper is None or self.value > self.upper:
                raise ValueError("between requires ordered inclusive endpoints")
        elif self.upper is not None:
            raise ValueError("upper is only valid for between")
        return self


def scalar(row: dict[str, Any], field: str) -> float | None:
    value: Any = row
    for key in field.split("."):
        value = value.get(key) if isinstance(value, dict) else None
    return value if type(value) in (float, int) and math.isfinite(value) else None


def numeric_sql(conditions: list[NumericCondition]) -> tuple[str, list[Any]]:
    checks, args = [], []
    for condition in conditions:
        path = '$."' + condition.field + '"'
        # json_extract maps false to 0 and SQLite orders text above numbers.
        # Neither is evidence for a zero requirement or a numeric lower bound.
        checks.append("json_type(n.payload,?) IN ('integer','real')")
        args.append(path)
        if condition.operator == 'between':
            checks.append('json_extract(n.payload,?) BETWEEN ? AND ?')
            args.extend((path, condition.value, condition.upper))
        else:
            checks.append('json_extract(n.payload,?)' + {'gt': '>', 'lt': '<', 'eq': '='}[condition.operator] + '?')
            args.extend((path, condition.value))
    return ' AND '.join(checks), args
