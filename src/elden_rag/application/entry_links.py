"""One-hop, member-preserving skill links within a single catalog."""
from __future__ import annotations

from collections import defaultdict
from typing import Literal

from elden_rag.application.catalog import CatalogService
from elden_rag.domain.p0 import StrictModel
from elden_rag.retrieval.pagination import filter_hash, paginate
from elden_rag.storage.detail_repository import DetailReadOnlyRepository
from elden_rag.storage.skill_owners import SkillBinding

LinkKind = Literal["built_in", "ash_compatible"]
LinkDirection = Literal["in", "out"]
Availability = Literal["available", "empty", "no_data", "not_applicable"]


class UnknownLinkEntry(LookupError):
    pass


class LinkBinding(StrictModel):
    edge_id: str
    weapon_id: str
    skill_id: str
    ash_id: str | None
    replaceable: bool
    replacement_basis: Literal["slot", "infusion_enabled"]
    weapon_type: int | None
    slot_role: Literal["default_active", "compatible_candidate"]
    source_kind: Literal["equipment_binding"] = "equipment_binding"


class LinkedArticle(StrictModel):
    id: str
    name: str
    name_en: str | None
    entity_type: Literal["weapon", "shield", "skill"]
    weapon_type: int | None
    bindings: tuple[LinkBinding, ...]


class EntryLinks(StrictModel):
    dataset_id: str
    build_id: str
    entity_id: str
    kind: LinkKind
    direction: LinkDirection
    availability: Availability
    total: int = 0
    items: tuple[LinkedArticle, ...] = ()
    next_cursor: str | None = None
    weapon_types: tuple[int, ...] = ()
    ash_ids: tuple[str, ...] = ()


def _article_type(catalog: CatalogService, article: str | None) -> str | None:
    kinds = catalog.article_types.get(article, ()) if article else ()
    return kinds[0] if len(kinds) == 1 else None


def _visible_pair(catalog: CatalogService, row: SkillBinding) -> tuple[str, str] | None:
    weapon = catalog.article_for_member(row.weapon_id)
    skill = catalog.article_for_member(row.hit.skill_id)
    if not weapon or not skill or _article_type(catalog, weapon) not in ("weapon", "shield"):
        return None
    if _article_type(catalog, skill) != "skill":
        return None
    if row.hit.ash_id and _article_type(catalog, catalog.article_for_member(row.hit.ash_id)) != "ash_of_war":
        return None
    return weapon, skill


def _weapon_type(catalog: CatalogService, member: str) -> int | None:
    value = catalog.equipment_hints.get(member, {}).get("weapon_type")
    return value if type(value) is int else None


def _binding(dataset: str, catalog: CatalogService, row: SkillBinding) -> LinkBinding:
    hit = row.hit
    # The endpoints locate the exact fact in this immutable build without publishing raw source records.
    key = filter_hash((dataset, catalog.build_id, hit.mode, row.weapon_id, hit.skill_id, hit.ash_id))
    return LinkBinding(
        edge_id=key, weapon_id=row.weapon_id, skill_id=hit.skill_id,
        ash_id=hit.ash_id, replaceable=row.replaceable, replacement_basis=row.replacement_basis,
        weapon_type=_weapon_type(catalog, row.weapon_id),
        slot_role="default_active" if hit.mode == "default" else "compatible_candidate",
    )


def read_entry_links(
    catalog: CatalogService, repository: DetailReadOnlyRepository, *, dataset_id: str,
    entity_id: str, kind: LinkKind, direction: LinkDirection, limit: int,
    cursor: str | None, weapon_type: int | None, permitted: bool,
) -> EntryLinks:
    center = catalog.article_for_member(entity_id)
    if center is None:
        raise UnknownLinkEntry("unknown entry")
    result = EntryLinks(
        dataset_id=dataset_id, build_id=repository.build_id, entity_id=entity_id,
        kind=kind, direction=direction, availability="no_data",
    )
    if not permitted or catalog.repository is not repository or catalog.build_id != repository.build_id:
        return result
    incoming, compatible = direction == "in", kind == "ash_compatible"
    allowed = {"skill", "ash_of_war"} if compatible else {"skill"}
    center_type = _article_type(catalog, center)
    if center_type not in (allowed if incoming else {"weapon", "shield"}):
        return result.model_copy(update={"availability": "not_applicable"})

    members = set(catalog.member_ids[center]) if center == entity_id else {entity_id}
    rows = repository.skill_bindings(members, incoming=incoming, compatible=compatible)
    if rows is None:
        return result
    groups: dict[str, list[SkillBinding]] = defaultdict(list)
    categories: set[int] = set()
    collect_ashes = incoming and compatible and center_type == "skill"
    ash_ids: set[str] = set()
    for row in rows:
        pair = _visible_pair(catalog, row)
        if pair is None:
            continue
        category = _weapon_type(catalog, row.weapon_id)
        if category is not None:
            categories.add(category)
        if weapon_type is None or weapon_type == category:
            groups[pair[0] if incoming else pair[1]].append(row)
            # Keep exact ash members across all matching equipment, before paging primary articles.
            if collect_ashes and row.hit.ash_id:
                ash_ids.add(row.hit.ash_id)
    page = paginate(
        groups, limit=limit, cursor=cursor, build_id=repository.build_id,
        group="entry-links", key=lambda article: (article,),
        filter_hash_value=filter_hash((
            dataset_id, repository.manifest["database_sha256"], entity_id, kind, direction, weapon_type,
        )),
    )
    items = []
    for article in page.items:
        facts = sorted(groups[article], key=lambda r: (r.weapon_id, r.hit.skill_id, r.hit.ash_id or ""))
        types = {_weapon_type(catalog, row.weapon_id) for row in facts}
        items.append(LinkedArticle(
            id=article, name=catalog.article_names[article], name_en=catalog.article_names_en.get(article),
            entity_type=catalog.article_types[article][0],
            weapon_type=types.pop() if incoming and len(types) == 1 else None,
            bindings=tuple(_binding(dataset_id, catalog, row) for row in facts),
        ))
    return result.model_copy(update={
        "availability": "available" if page.total else "empty", "total": page.total,
        "items": tuple(items), "next_cursor": page.next_cursor, "weapon_types": tuple(sorted(categories)),
        "ash_ids": tuple(sorted(ash_ids)),
    })
