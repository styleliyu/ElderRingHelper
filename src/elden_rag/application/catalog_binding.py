"""Reuse reviewed catalog projections only for the same writer, source and policy."""
from __future__ import annotations

from typing import Any


_PLAYER_V4_RULES = "1244d39846e2e9fb6f869d8f86ed1a77da07524253bd3dc45333a55133602527"
# Region resolution runs after index construction. Rule exceptions only change the detail projection.
_REGION_READER = "14a87406591407191f2037b0b7079f8a24d56fdcf5f5c8738554473cf1ed763b"
_LAST_MONOLITH = "ba515ff06a6acaa3549122c01a100061e071f2e8d7a80383afcbbcf374d8f368"
# Changing construction or normalization requires rechecking the older rows and metadata.
_WRITER_RULES = "e4959d97fad9d030c7a4209d4578f17be4e99ebdd308e099143ea4c73c293589"
_COMPATIBLE_WRITERS = (_PLAYER_V4_RULES, _REGION_READER, _LAST_MONOLITH)


def matches_catalog_binding(stored: object, expected: dict[str, Any]) -> bool:
    if not isinstance(stored, dict) or stored.keys() != expected.keys():
        return False
    # JSON booleans, floats and integers can compare equal in Python.
    if any(type(stored[key]) is not type(value) for key, value in expected.items()):
        return False
    if stored == expected:
        return True
    return (
        expected.get("version") == 3
        and expected.get("rules") == _WRITER_RULES
        and stored.get("rules") in _COMPATIBLE_WRITERS
        and {**stored, "rules": _WRITER_RULES} == expected
    )
