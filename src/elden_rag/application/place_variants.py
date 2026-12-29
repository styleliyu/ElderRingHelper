"""Verify local place roles for article navigation and exact title searches."""
from __future__ import annotations

from collections import defaultdict
from itertools import zip_longest
import json
import re
import sqlite3

from elden_rag.application.catalog import CatalogService, _display_name
from elden_rag.application.location_disambiguation import clean_location_name
from elden_rag.domain.entry_detail import EntryDetail, EntryIdentity, PlaceVariant
from elden_rag.storage.detail_repository import DetailReadOnlyRepository
from elden_rag.storage.map_grace_snapshot import _digest
from elden_rag.storage.map_routes import _local_record, vanilla_routes_available


_LABELS = {"region": ("区域", "Area"), "landmark": ("地图地标", "Landmark"), "grace": ("赐福", "Site of Grace")}
_ROLE_WORDS = {word for pair in _LABELS.values() for word in pair} | {"区域分区", "Area Zone"}


def place_role_hint(hint: dict[str, str], role: str) -> dict[str, str]:
    """Label a verified search result without changing the shared catalogue hint."""
    result = dict(hint)
    for lang, label in zip(("zh", "en"), _LABELS.get(role, ())):
        text = result.get(lang) or ""
        if label not in text.split(" · "):
            result[lang] = f"{text} · {label}" if text else label
    return result


def _consistent_hint(hint: dict[str, str], role: str) -> bool:
    # A reference to a nearby grace may follow the role. Region-only hints have no role to check.
    if not isinstance(hint, dict) or not all(isinstance(hint.get(lang, ""), str) for lang in ("zh", "en")):
        return False
    parts = ((hint.get(lang) or "").split(" · ") for lang in ("zh", "en"))
    return all(pair == _LABELS[role] for pair in zip_longest(*parts, fillvalue="")
               if any(word in _ROLE_WORDS for word in pair))


def _roles(repo: DetailReadOnlyRepository, members: tuple[str, ...], name: str) -> dict[str, set[str]]:
    # PlaceName numbers alone do not establish a role. Check the actual text
    # slots and independently match the named warp group for a region.
    numbers = [int(member.rsplit(":", 1)[1]) for member in members]
    records = repo._ro_conn().execute("""
        WITH ids AS (SELECT value FROM json_each(?))
        SELECT entity_key,entity_kind,authoritative_id,name_en,payload_json,source_refs_json,content_hash
        FROM structured_entities WHERE build_id=? AND visibility='local_only' AND (
            (entity_kind='grace' AND (json_extract(payload_json,'$.text_id') IN ids
                                 OR json_extract(payload_json,'$.subcategory_id') IN ids))
            OR (entity_kind='map_point' AND json_extract(payload_json,'$.text_ids[0]') IN ids))
    """, (json.dumps(numbers), repo.build_id))
    roles: dict[str, set[str]] = defaultdict(set)
    for key, kind, rid, label, raw, references, digest in records:
        payload, refs = json.loads(raw), json.loads(references)
        table = "BonfireWarpParam" if kind == "grace" else "WorldMapPointParam"
        ref = refs[0] if isinstance(refs, list) and len(refs) == 1 else None
        if (not isinstance(label, str) or not isinstance(payload, dict) or payload.get("disabled") is not False
                or key != f"er:{kind}:{rid}" or not isinstance(ref, dict) or not _local_record(ref)
                or ref.get("source_id") != "local_regulation" or ref.get("visibility") != "local_only"
                or ref.get("game_version") != repo.manifest["options"]["detail_game_version"]
                or ref.get("table") != table or ref.get("record_id") != rid
                or digest != _digest(dict(entity_key=key, entity_kind=kind, authoritative_id=rid,
                                          name_en=label, payload=payload))):
            continue
        if kind == "grace" and payload.get("is_warp_destination") is True:
            if label.startswith(f"[{name}] "):
                roles[f"er:place:{payload.get('subcategory_id')}"].add("region")
            if label.endswith(f"] {name}"):
                roles[f"er:place:{payload.get('text_id')}"].add("grace")
        elif kind == "map_point" and label.endswith(f" - {name}"):
            roles[f"er:place:{payload['text_ids'][0]}"].add("landmark")
    return roles


def _readable(repo: DetailReadOnlyRepository, member: str) -> bool:
    for section in repo.enrichments_for_entity(member):
        if (isinstance(section, dict) and section.get("kind") == "geography"
                and section.get("availability") in ("available", "partial")):
            data = section.get("data")
            refs = section.get("source_refs")
            return bool(isinstance(data, dict) and (data.get("links") or data.get("map_images") or data.get("map_image"))
                        and refs and all(isinstance(ref, dict) and _local_record(ref) for ref in refs))
    return False


def _local_catalog(catalog: CatalogService) -> bool:
    repo = catalog.repository
    return (not getattr(catalog, "_closed", False) and catalog.build_id == repo.build_id
            and vanilla_routes_available(repo))


def _verified_place(row: dict[str, object], member: str, build: str) -> bool:
    return (row.get("entity_id") == member and row.get("build_id") == build and row.get("entity_type") == "location"
            and row.get("game_id") == "Place:" + member.rsplit(":", 1)[1]
            and row.get("verification_status") == "verified_by_game_id")


def _verified_roles(catalog: CatalogService, current: str, entry: EntryIdentity | None = None) -> dict[str, str]:
    if not _local_catalog(catalog):
        return {}
    repo = catalog.repository
    article = catalog.article_for_member(current)
    members = catalog.member_ids.get(article, ())
    if (not article or article not in members or current not in members or len(members) < 2
            or any(not re.fullmatch(r"er:place:[1-9][0-9]{0,19}", m) or catalog.article_for_member(m) != article
                   for m in members)):
        return {}
    try:
        places = repo.get_entities_many(members)
    except (sqlite3.Error, ValueError, TypeError):
        return {}
    primary = places.get(article)
    if not primary or not primary.get("identity_id") or not primary.get("name_zh") or not primary.get("name_en"):
        return {}
    names = primary["name_zh"], primary["name_en"]
    if entry is not None:
        if (entry.identity_id != primary["identity_id"] or entry.form_id != primary.get("form_id")
                or entry.is_dlc != primary.get("is_dlc") or (entry.name_zh, entry.name_en) != names):
            return {}
    elif (catalog.article_names.get(article), catalog.article_names_en.get(article)) != names:
        return {}
    for member in members:
        place = places.get(member)
        if (not place or not _verified_place(place, member, catalog.build_id)
                or place.get("identity_id") != primary["identity_id"]
                or place.get("form_id") != primary.get("form_id") or place.get("is_dlc") != primary.get("is_dlc")
                or bool(place.get("identity_primary")) != (member == article)
                or (place.get("name_zh"), place.get("name_en")) != names):
            return {}
    selected: dict[str, str] = {}
    try:
        roles = _roles(repo, members, primary["name_en"])
        for member in members:
            if not roles.get(member):
                continue
            if len(roles[member]) != 1:
                return {}
            role = next(iter(roles[member]))
            hint = catalog.article_disambiguation.get(member, {})
            if not _consistent_hint(hint, role):
                return {}
            labels = tuple(str(hint.get(lang, "")).rsplit(" · ", 1)[-1] for lang in ("zh", "en"))
            if role in selected or labels != _LABELS[role] or not _readable(repo, member):
                return {}
            selected[role] = member
    except (sqlite3.Error, ValueError, TypeError):
        return {}
    if len(selected) < 2 or current not in selected.values() or article not in selected.values():
        return {}
    return selected


def _independent_places(catalog: CatalogService, articles: tuple[str, ...], role: str) -> tuple[str, ...]:
    """Check each ungrouped place against its own record, even when titles coincide."""
    if not _local_catalog(catalog):
        return ()
    repo = catalog.repository
    by_name: dict[str, list[str]] = defaultdict(list)
    selected: list[str] = []
    try:
        rows = repo.get_entities_many(articles)
        for article in articles:
            row = rows.get(article)
            if (not row or not _verified_place(row, article, catalog.build_id) or row.get("subcategory") != "place_name"
                    or row.get("identity_id") is not None or row.get("identity_primary") != 0
                    or row.get("form_id") is not None
                    or not all(isinstance(row.get(key), str) and row[key] for key in ("name_zh", "name_en"))
                    or row["name_en"] != catalog.article_names_en.get(article)
                    or clean_location_name(row["name_zh"], row["name_en"]) != catalog.article_names.get(article)):
                continue
            by_name[row["name_en"]].append(article)
        for name, members in by_name.items():
            evidence = _roles(repo, tuple(members), name)
            for member in members:
                if (evidence.get(member) == {role}
                        and _consistent_hint(catalog.article_disambiguation.get(member, {}), role)
                        and _readable(repo, member)):
                    selected.append(member)
    except (sqlite3.Error, ValueError, TypeError):
        return ()
    return tuple(sorted(selected))


def named_place_articles(catalog: CatalogService, name: str) -> tuple[str, ...]:
    """Return only full catalogue title matches. These alone cannot establish a map role."""
    if not isinstance(name, str) or not (key := _display_name(name)):
        return ()
    articles = tuple(sorted(eid for eid in catalog._named_articles([name])
                            if "location" in catalog.article_types.get(eid, ())))
    if not articles:
        return ()
    for article in articles:
        titles = catalog.article_names.get(article), catalog.article_names_en.get(article)
        if (not re.fullmatch(r"er:place:[1-9][0-9]{0,19}", article) or catalog.article_for_member(article) != article
                or not any(_display_name(title or "") == key for title in titles)):
            return ()
    return articles


def verified_place_members(catalog: CatalogService, name: str, role: str) -> tuple[str, ...]:
    """Resolve a complete title only after the caller has approved local vanilla access."""
    if role not in _LABELS or not (articles := named_place_articles(catalog, name)):
        return ()
    if len(articles) == 1 and len(catalog.member_ids.get(articles[0], ())) > 1:
        member = _verified_roles(catalog, articles[0]).get(role)
        return (member,) if member else ()
    # A group competing with a different article cannot be treated as a standalone result.
    if any(tuple(catalog.member_ids.get(article, ())) != (article,) for article in articles):
        return ()
    return _independent_places(catalog, articles, role)


def verified_place_variants(
    catalog: CatalogService, current: str, entry: EntryIdentity | None = None,
) -> tuple[PlaceVariant, ...]:
    """Use the same evidence and ordering for the search card and the article."""
    selected = _verified_roles(catalog, current, entry)
    return tuple(PlaceVariant(entity_id=selected[kind], kind=kind) for kind in _LABELS if kind in selected)


def attach_place_variants(detail: EntryDetail, catalog: CatalogService) -> EntryDetail:
    """Called after local access and the paired vanilla builds have been verified."""
    entry = detail.entry
    if (detail.profile != "local-full" or entry.entity_type != "location" or entry.availability != "available"
            or detail.build_id != catalog.build_id or not entry.identity_id or not entry.name_zh or not entry.name_en):
        return detail
    variants = verified_place_variants(catalog, entry.entity_id, entry)
    if not variants:
        return detail
    return detail.model_copy(update={"place_variants": variants})
