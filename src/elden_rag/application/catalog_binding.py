"""Accept a reviewed reader-only change while retaining exact catalog source and policy bindings."""
from __future__ import annotations

from typing import Any


_PLAYER_V4_RULES = "1244d39846e2e9fb6f869d8f86ed1a77da07524253bd3dc45333a55133602527"
_READER_RULES = "14a87406591407191f2037b0b7079f8a24d56fdcf5f5c8738554473cf1ed763b"


def matches_catalog_binding(stored: object, expected: dict[str, Any]) -> bool:
    if stored == expected:
        return True
    return (
        expected.get("version") == 3
        and expected.get("rules") == _READER_RULES
        and stored == {**expected, "rules": _PLAYER_V4_RULES}
    )
