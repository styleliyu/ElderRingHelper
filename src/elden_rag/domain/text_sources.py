"""Exact FMG namespaces used by sourced descriptions and their owners."""
from __future__ import annotations

import re

_FAMILIES = {
    "Goods": "goods", "Weapon": "weapon", "Protector": "protector", "Accessory": "accessory",
    "Gem": "gem", "Arts": "skill", "Npc": "npc", "Place": "place",
}
_TABLE = re.compile(
    "(" + "|".join(_FAMILIES) + r")(?:Name|Caption|Info2?|Effect|Dialog)(?:_dlc0[12])?(?:\.fmg)?"
)


def native_text_prefix(table: str) -> str | None:
    family = None
    for part in table.split("+"):
        match = _TABLE.fullmatch(part)
        if not match or (family and family != match[1]):
            return None
        family = match[1]
    return _FAMILIES[family] if family else None
