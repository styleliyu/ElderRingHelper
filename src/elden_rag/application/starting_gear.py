"""Local bilingual starting gear and reverse links to playable vanilla classes."""
from __future__ import annotations

import os
import re
import sqlite3
from typing import Any

from elden_rag.application import mechanic_links as edition
from elden_rag.application.entry_chapters import displayable, entry_displayable
from elden_rag.application.entry_detail_service import EntryDetailService
from elden_rag.config import Profile
from elden_rag.domain.entry_detail import (
    ENTRY_DETAIL_SCHEMA_VERSION, EntryDetail, EntryDetailRequest, StartingClassSection,
)
from elden_rag.storage.overlay import canonical_json, sha256_text


STARTING_GEAR_TYPES = frozenset({"weapon", "shield", "armor", "sorcery", "incantation"})
_CLASSES = tuple(f"er:class:{number}" for number in range(3000, 3010))
_CLASS_PAGES = (*_CLASSES, "er:class:3010", "er:class:3011")
_CLASS_BUILD = "eldenring-2.7.1.0"
_GROUPS = ("starting_equipment", "starting_spells", "starting_items")
_HANDS = {"right_hand", "right_hand_2", "left_hand", "left_hand_2"}
_SPELLS = {f"spell_{i}" for i in range(1, 8)}
_SLOTS = {
    "weapon": ("Weapon", "starting_equipment", _HANDS),
    "shield": ("Weapon", "starting_equipment", _HANDS),
    "ammo": ("Weapon", "starting_equipment", {"ammo"}),
    "armor": ("Protector", "starting_equipment", {"helm", "chest", "gauntlets", "legs"}),
    "sorcery": ("Goods", "starting_spells", _SPELLS),
    "incantation": ("Goods", "starting_spells", _SPELLS),
    "item": ("Goods", "starting_items", {f"item_{i}" for i in range(1, 17)}),
}
_ERRORS = (AttributeError, LookupError, OSError, RuntimeError, TypeError, ValueError, sqlite3.Error)


def _section(sections: list | tuple) -> dict[str, Any] | None:
    matches = [s for s in sections if s.get("kind") == "starting_class"]
    if len(matches) != 1:
        return None
    section = matches[0]
    data, context = section.get("data"), section.get("context")
    if (not displayable(section) or section.get("availability") != "available"
            or not displayable(context) or context.get("game_version") not in (None, _CLASS_BUILD)
            or context.get("context") not in (None, "shared")
            or not displayable(data) or data.get("dataset_id") != "eldenring"):
        return None
    return section


def _index(state: Any) -> dict[str, dict[str, str]]:
    """Cache candidate IDs and chapter fingerprints on this catalogue, never access decisions."""
    catalog = state.catalog_service
    cached = getattr(catalog, "_starting_gear_index", None)
    if cached is not None:
        return cached
    with catalog.lock:
        cached = getattr(catalog, "_starting_gear_index", None)
        if cached is not None:
            return cached
        snapshot = edition._snapshot(state)
        if snapshot is None or snapshot[0] is not catalog:
            return {}
        by_item: dict[str, dict[str, str]] = {}
        for cid in _CLASSES:
            section = _section(catalog.repository.enrichments_for_entity(cid))
            if not section:
                continue
            digest = sha256_text(canonical_json(section))
            for group in ("starting_equipment", "starting_spells"):
                for slot in section["data"][group]:
                    if displayable(slot) and (eid := slot.get("entity_id")):
                        by_item.setdefault(eid, {})[cid] = digest
        catalog._starting_gear_index = by_item
        return by_item


def is_starting_gear_candidate(state: Any, entity_id: str) -> bool:
    """Call only after local access checks to avoid serializing unrelated details."""
    try:
        return (not os.environ.get("ELDEN_RAG_PUBLIC_BASE_URL") and state.dataset_id == "eldenring"
                and entity_id.startswith(("er:weapon:", "er:protector:", "er:goods:"))
                and not getattr(state.catalog_service, "_closed", False)
                and entity_id in _index(state))
    except _ERRORS:
        return False


def _matches(raw: dict[str, Any], row: dict[str, Any], version: str) -> bool:
    entry = raw["entry"]
    return (raw["schema_version"] == ENTRY_DETAIL_SCHEMA_VERSION and raw["profile"] == Profile.LOCAL_FULL.value
            and raw["build_id"] == row["build_id"] and raw["data_version"] == version
            and raw["status"] == "found" and entry_displayable(raw) and entry["availability"] == "available"
            and entry["detail_kind"] == EntryDetailService.classify_entity(row["entity_type"], row["subcategory"])
            and entry["subcategory"] == row["subcategory"] and not row["is_dlc"]
            and row["verification_status"] == "verified_by_game_id"
            and all(entry[key] == row[key] for key in edition._IDENTITY))


def _verified_section(
    raw: dict[str, Any], origin: dict[str, Any], digest: str,
) -> dict[str, Any] | None:
    section = _section(raw["sections"])
    if not section or sha256_text(canonical_json(section)) != digest:
        return None
    cid = origin["entity_id"].removeprefix("er:class:")
    source, = origin["source_refs"]
    ref, = section["source_refs"]
    # The class builder records the executable version. The edition check separately
    # binds the 1.17.1 rules and both immutable databases.
    if (origin["entity_type"] != "class" or origin["game_id"] != f"CharaInit:{cid}"
            or not displayable(source) or not displayable(ref) or ref.get("dataset") not in (None, "eldenring")
            or ref["source_id"] != f"eldenring:CharaInitParam:{cid}" or ref["kind"] != "fact"
            or ref["game_version"] != _CLASS_BUILD or ref["usage_restrictions"] != "local-full"
            or not re.fullmatch(r"sha256:[0-9a-f]{64}", ref["revision"])
            or any(source.get(key) != value for key, value in ref.items())):
        return None

    return section


def _slot_group(section: dict[str, Any], item: dict[str, Any]) -> str | None:
    detail_kind = EntryDetailService.classify_entity(item["entity_type"], item["subcategory"])
    if detail_kind not in _SLOTS or item["is_dlc"] or item["verification_status"] != "verified_by_game_id":
        return None
    family, group, slots = _SLOTS[detail_kind]
    eid = item["entity_id"]
    game_id = item.get("game_id")
    if not game_id or eid != "er:" + game_id.lower() or not game_id.startswith(family + ":"):
        return None
    members = section["data"][group]
    entries = [slot for slot in members if slot.get("entity_id") == eid]
    if not entries or any(not displayable(s) or s["slot"] not in slots or s["name"] != item["name_zh"]
                          for s in entries):
        return None
    used = {s["slot"] for s in entries}
    if any(s["slot"] in used and s.get("entity_id") != eid for s in members):
        return None
    return group


def _still_listed(state: Any, snapshot: tuple, rows: dict, ids: tuple[str, ...]) -> bool:
    catalog, site = snapshot[:2]
    if not all(edition._listed(catalog, site, key, rows[key]) for key in ids):
        return False
    current = edition._snapshot(state)
    return current is not None and all(now is before for now, before in zip(current, snapshot, strict=True))


def attach_starting_gear_names(
    state: Any, detail: EntryDetail, *, requested_id: str | None = None, local_access: bool = False,
) -> EntryDetail:
    """Decorate exact existing slots without changing the cached class or inferring missing IDs."""
    try:
        cid = detail.entry.entity_id
        if (local_access is not True or os.environ.get("ELDEN_RAG_PUBLIC_BASE_URL")
                or cid not in _CLASS_PAGES or (requested_id is not None and requested_id != cid)):
            return detail
        snapshot = edition._snapshot(state)
        if snapshot is None:
            return detail
        catalog, site, _, repo, _ = snapshot
        source = _section(repo.enrichments_for_entity(cid))
        if not source:
            return detail
        ids = tuple(dict.fromkeys(slot["entity_id"] for group in _GROUPS for slot in source["data"][group]
                                  if slot.get("entity_id")))
        rows = repo.get_entities_many((cid, *ids))
        raw = detail.model_dump(mode="json")
        if (not edition._listed(catalog, site, cid, rows[cid])
                or not _matches(raw, rows[cid], "sha256:" + repo.manifest["manifest_sha256"])):
            return detail
        section = _verified_section(raw, rows[cid], sha256_text(canonical_json(source)))
        if not section:
            return detail
        enriched = []
        for eid in ids:
            item = rows.get(eid)
            if not item or not edition._listed(catalog, site, eid, item):
                continue
            name = item.get("name_en")
            group = _slot_group(section, item)
            if not group or not isinstance(name, str) or not name.strip():
                continue
            for slot in section["data"][group]:
                if slot.get("entity_id") == eid:
                    slot["name_en"] = name
            enriched.append(eid)
        if not enriched or not _still_listed(state, snapshot, rows, (cid, *enriched)):
            return detail
        updated = StartingClassSection.model_validate(section)
        sections = tuple(updated if s.kind == "starting_class" else s for s in detail.sections)
        return detail.model_copy(update={"sections": sections})
    except _ERRORS:
        return detail


def starting_gear_links(
    state: Any, raw: dict[str, Any], *, requested_id: str | None = None, local_access: bool = False,
) -> tuple[dict[str, str], ...]:
    """Return only revalidated classes for the exact selected vanilla item."""
    try:
        eid = raw["entry"]["entity_id"]
        if (local_access is not True or (requested_id is not None and requested_id != eid)
                or raw["entry"]["entity_type"] not in STARTING_GEAR_TYPES or not is_starting_gear_candidate(state, eid)):
            return ()
        snapshot = edition._snapshot(state)
        if snapshot is None:
            return ()
        catalog, site, facade, repo, _ = snapshot
        origins = _index(state)[eid]
        version = "sha256:" + repo.manifest["manifest_sha256"]
        rows = repo.get_entities_many((eid, *origins))
        if not edition._listed(catalog, site, eid, rows[eid]) or not _matches(raw, rows[eid], version):
            return ()
        links = []
        for cid, digest in origins.items():
            origin = rows.get(cid)
            if not origin or not edition._listed(catalog, site, cid, origin):
                continue
            request = EntryDetailRequest(entity_id=cid, include=("starting_class",))
            detail = facade.get_entry_detail(request).model_dump(mode="json")
            if not _matches(detail, origin, version):
                continue
            section = _verified_section(detail, origin, digest)
            group = _slot_group(section, rows[eid]) if section else None
            if group and origin["name_zh"] and origin["name_en"]:
                links.append({"entity_id": cid, "entity_type": "class", "kind": group,
                              "name_zh": origin["name_zh"], "name_en": origin["name_en"]})
        ids = (eid, *(x["entity_id"] for x in links))
        return tuple(links) if links and _still_listed(state, snapshot, rows, ids) else ()
    except _ERRORS:
        return ()
