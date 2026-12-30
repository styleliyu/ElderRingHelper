"""Adapt the shared, sourced reading chapters to the interactive detail contract."""
from __future__ import annotations

from collections.abc import Callable
import re
from typing import Any

from fastapi import HTTPException

from elden_rag.application.acquisition_presentation import sanitize_acquisition_dict
from elden_rag.application.entry_chapters import EntryReading, compose_entry, entry_displayable
from elden_rag.domain.entry_detail import EntryDetail

from .catalog_navigation import catalog_navigation, guide_navigation
from .entry_access import public_only_state
from .guide_text import guide_text_parts, visible_guide_links
from .public_read import GAME_DATASETS, ReadAccess, is_release_state
from .seo_urls import PublicCatalog, article_membership, listed_article


def base_reference_current(
    editions: dict[str, PublicCatalog], dataset: str, source: str, target: str, *, state: Any = None,
) -> bool:
    """A base-game citation belongs to both original editions and both live members."""
    owner, base = editions.get(dataset), editions.get("eldenring")
    if owner is None or base is None or owner.baseline is not None and owner.baseline != base.release:
        return False
    installed = getattr(state, "public_catalogs", None)
    if installed is not None:
        current = {item.dataset_id: item for item in installed}
        if current.get(dataset) is not owner or current.get("eldenring") is not base:
            return False
    return owner.can_link(source) and base.can_link(target)


def guide_references_current(
    state: Any, edition: PublicCatalog, entry: dict[str, Any], links: list[dict[str, Any]],
) -> bool:
    """Recheck the names and grants behind published quotes without reading articles again."""
    if not any(item is edition for item in getattr(state, "public_catalogs", ())):
        return False
    catalog = getattr(state, "catalog_service", None)
    if catalog is None or getattr(catalog, "public_names_only", False) or state.dataset_id != edition.dataset_id:
        return False

    def listed(eid: str, zh: str, en: str) -> bool:
        return (
            catalog.article_names.get(eid) == zh and catalog.article_names_en.get(eid) == en
            and listed_article(catalog, eid) == eid
            and (edition.entry_visible is None or edition.entry_visible(eid))
        )

    for item in (entry, *links):
        if not listed(item["entity_id"], item["name_zh"], item["name_en"]):
            return False
        # A reverse recipe link quotes the other ingredients as well. They
        # are in the already loaded edge index, not in the displayed links.
        if item.get("kind") == "crafting_ingredient" and item["direction"] == "incoming":
            product = item["entity_id"]
            for edge in catalog.repository.guide_links(product):
                if (edge.source_id == product and edge.kind == "crafting_ingredient"
                        and not listed(edge.target_id, edge.target_name_zh, edge.target_name_en)):
                    return False
    return True


def entry_target_visibility(
    editions: dict[str, PublicCatalog], dataset: str, source: str, visible: Callable[[str], bool],
) -> Callable[[str, str], bool]:
    references: dict[str, bool] = {}

    def can_link(key: str, target: str) -> bool:
        if not isinstance(target, str):
            return False
        if key == dataset:
            return visible(target)
        if key != "eldenring":
            return False
        # Both translations share the initial check. The completed projection
        # independently checks every published base reference before returning.
        if target not in references:
            references[target] = base_reference_current(editions, dataset, source, target)
        return references[target]

    return can_link


def _references(refs: list[dict[str, Any]]) -> list[dict[str, str]]:
    # Detail locators can contain local table names, hashes and document IDs.
    # Give the reader the actual source family, never those private locators.
    families = dict.fromkeys(ref["source_id"].partition(":")[0] for ref in refs)
    return [{"source_id": key} for key in families if re.fullmatch(r"[a-zA-Z0-9_.-]{1,64}", key)]


def _citations(reading: EntryReading, refs: list[dict[str, Any]]) -> list[dict[str, Any]]:
    if reading.guide_sources:
        return [{"source_id": source.url, "url": source.url, "revision": source.revision}
                for source in reading.guide_sources]
    return _references(refs)


def _chapter_data(kind: str, data: dict[str, Any], visible: Callable[[str], bool]) -> dict[str, Any] | None:
    # DatasetDiffData requires a real comparison dataset, even when HTML can still show the numbers.
    if kind == "dataset_diff" and not data.get("paired_dataset_id"):
        return None
    if kind == "relationship_summary":
        ids = [eid for eid in data["related_entity_ids"] if visible(eid)]
        if not ids:
            return None
        data = {"related_entity_ids": ids, "relation_count": len(ids)}
    if kind == "skill":
        # The old active-slot envelope duplicates records and carries independent
        # candidates and transcriptions with no chapter-level display binding.
        data = {"records": [{**row, "linked_weapons": [], "reference_values": []}
                            for row in data["records"]]}
    if kind == "acquisition":
        data = {"records": [clean for row in data["records"] if (clean := sanitize_acquisition_dict(row))]}
    if kind == "starting_class":
        for key in ("starting_equipment", "starting_spells", "starting_items"):
            data[key] = [row for row in data[key] if not row["entity_id"] or visible(row["entity_id"])]
        for key in ("spell_runes", "armor_sets", "recommended_weapons", "guide_note_ids"):
            data.pop(key, None)
    for key in ("stats", "records"):
        if not isinstance(data.get(key), list):
            continue
        rows = []
        for row in data[key]:
            refs = _references(row["source_refs"])
            if refs:
                rows.append({**row, "source_refs": refs})
        if not rows:
            return None
        data[key] = rows
    return data


def restrict_unbound_detail(state: Any, raw: dict[str, Any], *, released: bool | None = None) -> bool:
    """Recheck the reader before displaying a previously materialized public response."""
    if not public_only_state(state):
        return False
    entry = raw["entry"]
    if (released is not False and is_release_state(state, entity_id=entry["entity_id"])
            and raw.get("build_id") == state.catalog_service.build_id):
        return False
    # raw is this request's JSON copy. The facade's cached chapters remain intact.
    entry.update(description=None, aliases=[], disambiguation_hint=None, disambiguation_hint_en=None)
    raw["sections"] = []
    return True


def public_detail(
    state: Any, requested_id: str, response: EntryDetail, *, released: bool = False,
) -> EntryDetail | None:
    """Build a fresh envelope. Never mutate a cached or local detail response."""
    try:
        access = ReadAccess.public_state(state)
    except HTTPException:
        return None
    released = released and access.released
    raw = response.model_dump(mode="json")
    dataset, catalog = state.dataset_id, state.catalog_service
    article = listed_article(catalog, requested_id)
    entry = raw["entry"]
    if not article or listed_article(catalog, entry["entity_id"]) != article or not entry_displayable(raw):
        return None
    restricted = restrict_unbound_detail(state, raw, released=released)
    if restricted:
        released = False
    if dataset in GAME_DATASETS and entry["entity_type"] == "location":
        entry.update(disambiguation_hint=None, disambiguation_hint_en=None)
    editions = {item.dataset_id: item for item in getattr(state, "public_catalogs", ())}
    edition = editions.get(dataset)
    guide = bool(edition and edition.is_guide)

    def visible(eid: str) -> bool:
        return listed_article(catalog, eid) is not None

    target_visible = entry_target_visibility(editions, dataset, entry["entity_id"], visible)
    zh = compose_entry(raw, dataset_id=dataset, lang="zh", guide=guide,
                       target_visible=target_visible, all_configurations=True)
    en = compose_entry(raw, dataset_id=dataset, lang="en", guide=guide, target_visible=target_visible)
    descriptions = {"zh": zh.description, "en": en.description}
    links = []
    layouts = {}
    if guide and zh.description and en.description:
        links = visible_guide_links(state, raw, edition, zh.description, en.description)
        for lang, body in descriptions.items():
            quotes = tuple(link["evidence_" + lang] for link in links if link["evidence_id"] == entry["entity_id"])
            parts = guide_text_parts(state, dataset, response.build_id, entry["entity_id"], lang, body, quotes=quotes)
            if parts:
                descriptions[lang] = parts.body
                layouts[lang] = parts.layout()
    original = {section["kind"]: section for section in raw["sections"]}
    sections = []
    for chapter in zh.chapters:
        kind = chapter.kind
        if chapter.availability == "no_data":
            sections.append({"kind": kind, "availability": "no_data", "context": {}})
            continue
        data = _chapter_data(kind, chapter.data, visible)
        if kind == "overview" and data and "zh" in layouts:
            data = {**data, "description": descriptions["zh"]}
        refs = _citations(zh, original[kind]["source_refs"])
        if data and refs:
            sections.append({"kind": kind, "availability": chapter.availability, "data": data,
                             "context": chapter.context, "source_refs": refs})
    for kind, section in original.items():
        if section["availability"] in ("restricted", "restricted_by_profile") and section["data"] is None:
            sections.append({"kind": kind, "availability": section["availability"], "context": {}})
    if en.description and (refs := _citations(en, original["evidence"]["source_refs"])):
        # The existing English reader consumes localized overviews from this
        # section. Give it only the approved overview and a page-local anchor.
        sections.append({
            "kind": "evidence", "availability": "available", "context": {}, "source_refs": refs,
            "data": {"items": [{
                "evidence_id": "section-overview-en", "evidence_type": "overview",
                "language": "en", "text": descriptions["en"], "owner_entity_id": entry["entity_id"],
                "source_refs": refs,
            }]},
        })
    if not sections:
        sections.append({"kind": "overview", "availability": "restricted_by_profile", "context": {}})
    navigation = None
    if not restricted and not zh.description and not en.description and entry["entity_id"] == article:
        if guide and entry.get("subcategory") == "mod_guide":
            navigation = guide_navigation(state, edition, article, response.build_id)
        elif not dataset.endswith("-guide"):
            navigation = catalog_navigation(catalog, article, response.build_id)
    projected = EntryDetail.model_validate({
        "build_id": response.build_id, "data_version": response.data_version, "profile": response.profile,
        "entry": {**entry, "description": descriptions["zh"] or None, "aliases": []},
        "sections": sections, "links": {
            "self": raw["links"]["self"], "legacy_entity": raw["links"]["legacy_entity"] if released else None,
        }, "guide_links": links,
        "catalog_navigation": navigation, "guide_layout": layouts,
    })
    # ReadAccess below checks live readers. The original membership must also
    # survive a standalone guide renderer losing its optional quote reader.
    if any(article_membership(catalog, eid) != article for eid in {requested_id, entry["entity_id"]}):
        return None
    if links and not guide_references_current(state, edition, entry, links):
        return None
    for section in projected.sections:
        if section.kind == "dataset_diff" and section.data and (target := section.data.paired_entity_id):
            if not base_reference_current(editions, dataset, entry["entity_id"], target, state=state):
                return None
    try:
        access.require_same(ReadAccess.public_state(state))
    except HTTPException:
        return None
    return projected
