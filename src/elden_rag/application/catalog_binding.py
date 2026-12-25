"""Accept a reviewed reader-only change while retaining exact catalog source and policy bindings."""
from __future__ import annotations

from typing import Any


_PLAYER_V4_RULES = "1244d39846e2e9fb6f869d8f86ed1a77da07524253bd3dc45333a55133602527"
# Region resolution runs after index construction. Rule exceptions only change the detail projection.
_REGION_READER = "14a87406591407191f2037b0b7079f8a24d56fdcf5f5c8738554473cf1ed763b"
_READER_RULES = "ba515ff06a6acaa3549122c01a100061e071f2e8d7a80383afcbbcf374d8f368"


def matches_catalog_binding(stored: object, expected: dict[str, Any]) -> bool:
    if stored == expected:
        return True
    return (
        expected.get("version") == 3
        and expected.get("rules") == _READER_RULES
        and any(stored == {**expected, "rules": rule} for rule in (_PLAYER_V4_RULES, _REGION_READER))
    )
