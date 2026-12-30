"""Reuse reviewed catalog projections only for the same writer, source and policy."""
from __future__ import annotations

import hashlib
from pathlib import Path
import sqlite3
from typing import Any


_PLAYER_V4_RULES = "1244d39846e2e9fb6f869d8f86ed1a77da07524253bd3dc45333a55133602527"
# Region resolution runs after index construction. Rule exceptions only change the detail projection.
_REGION_READER = "14a87406591407191f2037b0b7079f8a24d56fdcf5f5c8738554473cf1ed763b"
_LAST_MONOLITH = "ba515ff06a6acaa3549122c01a100061e071f2e8d7a80383afcbbcf374d8f368"
# Changing construction or normalization requires rechecking the older rows and metadata.
_WRITER_RULES = "e4959d97fad9d030c7a4209d4578f17be4e99ebdd308e099143ea4c73c293589"
_COMPATIBLE_WRITERS = (_PLAYER_V4_RULES, _REGION_READER, _LAST_MONOLITH)
# A removed place hint also changes entity.names, so it cannot be ignored on read.
_PLACE_RULES = "4a3d51cab0caca216a054acde2aa8c9c32acbcdb36f34deb517f4a69f2c6e8df"
# numeric_sql now rejects non-numeric JSON on read. It did not change the stored rows.
_NUMERIC_READER = "457cbfbe0e66081f1f19cc431294b28e72a4945010b0f001581b3c26db79e94b"
# clean_location_name and its two constants moved unchanged into domain.location_names.
# Both modules now participate in the fingerprint. Stored names and metadata are identical.
_SHARED_LOCATION_RULES = "e786283e3d9f7557b47ba669de386e420b61b2bdff3faeaa47268763c1f94528"

# Only these immutable files were compared with fresh projections. The binding
# inside the file must independently match the selected repository and policy.
_REVIEWED_GAME_CATALOGS = frozenset({
    "5916faf217cec8f4fe555309c86bbd935a0d311e41b34fddad2796c9021ecb99",
    "cfd0fd91c4fe001a3004545f02047f5adb0add554e8f4f1d9ea948d81122101a",
    "821180a7933eebfb8699a69a95e2adcfe670f223dfab5be31cc6d9b806501f38",
})
_HOVEL = "er:place:6815901"


def reviewed_game_catalog(path: Path, stored: object, expected: dict[str, Any]) -> bool:
    if (expected.get("rules") not in (_NUMERIC_READER, _SHARED_LOCATION_RULES)
            or expected.get("public_only") is not False
            or not isinstance(stored, dict) or stored.get("rules") not in (_WRITER_RULES, _PLAYER_V4_RULES)
            or not matches_catalog_binding(stored, {**expected, "rules": _WRITER_RULES})):
        return False
    with path.open("rb") as source:
        return hashlib.file_digest(source, "sha256").hexdigest() in _REVIEWED_GAME_CATALOGS


def correct_place_hint(db: sqlite3.Connection, metadata: dict[str, Any]) -> int:
    """Remove only the two appended search terms, preserving aliases and the original file."""
    hint = metadata["article_disambiguation"][_HOVEL]
    suffix = ("\n" + hint["zh"] + "\n" + hint["en"]).casefold()
    names, = db.execute("SELECT names FROM entity WHERE id=? AND type='location'", (_HOVEL,)).fetchone()
    if (metadata["member_ids"][_HOVEL] != [_HOVEL] or not names.endswith(suffix)
            or len(names) <= len(suffix)):
        raise ValueError("Unexpected place hint in historical catalog")
    del metadata["article_disambiguation"][_HOVEL]
    return len(names) - len(suffix)


def install_place_view(db: sqlite3.Connection, name_length: int) -> None:
    # SQLite views cannot bind parameters. Both the ID and the length are internal.
    db.execute(f"""
        CREATE TEMP VIEW entity AS
        SELECT id, name, type, dlc, CASE WHEN id='{_HOVEL}' THEN substr(names, 1, {name_length:d})
            ELSE names END AS names, scope_flags FROM main.entity
    """)


def guide_only_locations(db: sqlite3.Connection, metadata: dict[str, Any], dataset: str | None) -> bool:
    """The reviewed hint change is confined to game place IDs. Guides can have their own locations."""
    if metadata.get("article_disambiguation") != {}:
        return False
    places = {key for key, kinds in metadata["article_types"].items() if "location" in kinds}
    if places:
        if not isinstance(dataset, str) or not dataset.endswith("-guide"):
            return False
        prefix = f"er:location:{dataset}-"
        if any(not key.startswith(prefix) or len(key) == len(prefix)
               or metadata["article_types"][key] != ["location"] or metadata["member_ids"].get(key) != [key]
               for key in places):
            return False
    return (
        {r[0] for r in db.execute("SELECT id FROM entity WHERE type='location'")} == places
        and set(db.execute("SELECT id, canonical_id FROM member WHERE type='location'")) == {(k, k) for k in places}
    )


def matches_catalog_binding(
    stored: object, expected: dict[str, Any], *, guide_places_verified: bool = False,
) -> bool:
    if not isinstance(stored, dict) or stored.keys() != expected.keys():
        return False
    # JSON booleans, floats and integers can compare equal in Python.
    if any(type(stored[key]) is not type(value) for key, value in expected.items()):
        return False
    if stored == expected:
        return True
    writer = expected.get("rules")
    if expected.get("version") != 3 or {**stored, "rules": writer} != expected:
        return False
    if writer == _SHARED_LOCATION_RULES:
        if stored["rules"] == _NUMERIC_READER:
            return True
        writer = _NUMERIC_READER
    if writer == _NUMERIC_READER and stored["rules"] == _PLACE_RULES:
        return True
    if writer in (_PLACE_RULES, _NUMERIC_READER) and guide_places_verified is True:
        return stored.get("rules") in (*_COMPATIBLE_WRITERS, _WRITER_RULES)
    return writer == _WRITER_RULES and stored.get("rules") in _COMPATIBLE_WRITERS
