"""Reviewed slot exceptions for a single immutable local protector projection."""
from __future__ import annotations

from collections.abc import Mapping
from typing import Any, Literal

from elden_rag.storage.overlay import file_identity


ArmorSlot = Literal["head", "body", "arms", "legs"]
SLOTS: tuple[ArmorSlot, ...] = ("head", "body", "arms", "legs")
_DETAIL = ("p5-41657e2e69d7897f", "34d2d1756423d4c52c6c918b8a75c91bad50bef8320b3f1fc2ba83aadc5feaed")
_PROTECTOR = "sha256:c5574a2df9503fedacbfc10502b08c07958bf93ba0c2db59b590e46a4c42d502"

# All four rows have only headEquip set. The category, model and every equipped
# occurrence in the build's CharaInitParam agree on a different single slot.
# CharaInitParam sha256 a4cf22c713a7352bd394e2ea7aa2943de8f00c9dd1908a41f5c4853ebc39bd79
# equip_Armer: 6229/6710/23220, 6230/6711/23221, 6231/6712. equip_Leg: 6241/6242.
_REVIEWED: dict[str, tuple[ArmorSlot, str]] = {
    "er:protector:1930100": ("body", "48cc52f0cbbd736329dcfd1c72329274d4984695738eaec0005a671345863554"),
    "er:protector:1940100": ("body", "78aa5852b455f0baf02403bb0b2de665574c769b46b108da7d8e773800a1e53e"),
    "er:protector:1941100": ("body", "190d935e85e87bf34cd444b01aa8da66c684b30de2e260d6bdbba895cced0490"),
    "er:protector:2000300": ("legs", "e3a4d9bf9a9b266bd6b3dda4caea543e525f88c370bfcd01a525f026f2af3a62"),
}
EMPTY_ARMOR = frozenset(f"er:protector:{i}" for i in (10000, 10100, 10200, 10300))


def reviewed_armor_build(repo: Any) -> bool:
    try:
        return (
            repo.public_only is False and not repo._closed
            and (repo.build_id, repo.manifest["database_sha256"]) == _DETAIL
            and repo.manifest.get("overlay_base") is None and not repo.is_mod_guide
            and repo.verified_database_identity is not None
            and repo.verified_database_identity == file_identity(repo.database_path)
        )
    except (AttributeError, KeyError, OSError, RuntimeError, TypeError, ValueError):
        return False


def verified_armor_slot(record: Mapping[str, Any]) -> ArmorSlot | None:
    """Caller must first verify the local mount. Do not rewrite the source record."""
    member = record["entity_id"]
    if (member in EMPTY_ARMOR or record["build_id"] != _DETAIL[0] or record["detail_kind"] != "armor"
            or record["visibility"] != "local_only" or record["game_version"] != "1.17.1"
            or record["context"] != "shared" or record["affinity"] is not None or record["upgrade_level"] is not None):
        return None
    ref, = (source for source in record["source_refs"] if source.get("table") == "EquipParamProtector")
    if (ref["source_id"] != "local_regulation" or ref["revision"] != _PROTECTOR
            or ref["visibility"] != "local_only" or ref["game_version"] != record["game_version"]
            or member != "er:protector:" + ref["record_id"]):
        return None
    base = record["base"]
    flags, category = base["slots"], base["categories"]["protector"]
    if (flags.keys() != set(SLOTS) or any(type(value) is not bool for value in flags.values())
            or type(category) is not int or not 0 <= category < len(SLOTS)):
        return None
    enabled = [part for part in SLOTS if flags[part]]
    slot = SLOTS[category]
    if member in _REVIEWED:
        return slot if enabled == ["head"] and _REVIEWED[member] == (slot, record["record_hash"]) else None
    return slot if enabled == [slot] else None


def reviewed_slot_changes(repo: Any) -> dict[str, ArmorSlot | None]:
    """The immutable DB digest pins these rows. Prepared catalogs need no detail read."""
    if not reviewed_armor_build(repo):
        return {}
    # None removes slot membership without removing an encyclopedia title.
    return dict.fromkeys(EMPTY_ARMOR) | {member: slot for member, (slot, _) in _REVIEWED.items()}
