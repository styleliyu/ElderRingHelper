"""Adapt the shared, sourced reading chapters to the interactive detail contract."""
from __future__ import annotations

from collections.abc import Callable
import re
from typing import Any

from elden_rag.application.acquisition_presentation import sanitize_acquisition_dict
from elden_rag.application.entry_chapters import EntryReading, compose_entry, entry_displayable
from elden_rag.domain.entry_detail import EntryDetail

from .catalog_navigation import catalog_navigation, guide_navigation
from .guide_text import guide_text_parts, visible_guide_links
from .public_read import GAME_DATASETS
from .seo_urls import PublicCatalog, listed_article


def entry_target_visibility(
    editions: dict[str, PublicCatalog], dataset: str, source: str, visible: Callable[[str], bool],
) -> Callable[[str, str], bool]:
    owner, base = editions.get(dataset), editions.get("eldenring")

    def can_link(key: str, target: str) -> bool:
        if not isinstance(target, str):
            return False
        if key == dataset:
            return visible(target)
        return (key == "eldenring" and owner is not None and base is not None
                and (owner.baseline is None or owner.baseline == base.release)
                and owner.can_link(source) and base.can_link(target))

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


def public_detail(
    state: Any, requested_id: str, response: EntryDetail, *, released: bool = False,
) -> EntryDetail | None:
    """Build a fresh envelope. Never mutate a cached or local detail response."""
    raw = response.model_dump(mode="json")
    dataset, catalog = state.dataset_id, state.catalog_service
    article = listed_article(catalog, requested_id)
    entry = raw["entry"]
    if not article or listed_article(catalog, entry["entity_id"]) != article or not entry_displayable(raw):
        return None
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
    if not zh.description and not en.description and entry["entity_id"] == article:
        if guide and entry.get("subcategory") == "mod_guide":
            navigation = guide_navigation(state, edition, article, response.build_id)
        elif not dataset.endswith("-guide"):
            navigation = catalog_navigation(catalog, article, response.build_id)
    return EntryDetail.model_validate({
        "build_id": response.build_id, "data_version": response.data_version, "profile": response.profile,
        "entry": {**entry, "description": descriptions["zh"] or None, "aliases": []},
        "sections": sections, "links": {
            "self": raw["links"]["self"], "legacy_entity": raw["links"]["legacy_entity"] if released else None,
        }, "guide_links": links,
        "catalog_navigation": navigation, "guide_layout": layouts,
    })
