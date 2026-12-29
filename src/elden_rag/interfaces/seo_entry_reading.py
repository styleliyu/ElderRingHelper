"""Connect public HTML chapters to their reader, catalogue and reading directory."""
from __future__ import annotations

import sqlite3
from typing import NamedTuple

from fastapi import FastAPI

from elden_rag.application.acquisition_presentation import sanitize_acquisition_dict
from elden_rag.application.catalog import CatalogService
from elden_rag.application.entry_chapters import EntryChapter, EntryReading, displayable_record
from elden_rag.application.entry_detail_service import EntryDetailService
from elden_rag.application.quest_labels import _label
from elden_rag.application.topic_collection_model import Chapter, Collection
from elden_rag.domain.entry_detail import CatalogFilterLink, CatalogNavigation
from elden_rag.retrieval.condition_labels import _WEAPONS
from elden_rag.retrieval.condition_targets import ARMOR_TARGETS, WEAPON_TARGETS

from .catalog_navigation import catalog_navigation, guide_navigation
from .public_read import names_only
from .seo_urls import PublicCatalog, listed_article
from .wiki_topics import _reading_collections


class TopicPeer(NamedTuple):
    entity_id: str
    kind: str
    name: str


TopicPassage = tuple[Collection, Chapter, tuple[TopicPeer, ...]]


def chapter_target_titles(
    app: FastAPI | None, edition: PublicCatalog, article: str, build: str | None,
    reading: EntryReading, lang: str,
) -> dict[str, str]:
    """Resolve only the titles of direct, public chapter targets in the same edition."""
    if app is None or not build or edition.dataset_id.endswith("-guide"):
        return {}
    related = reading.data("relationship_summary").get("related_entity_ids")
    candidates = list(related) if isinstance(related, list) else []
    candidates.extend(
        row.get("source_entity_id")
        for row in reading.data("acquisition").get("records", ())[:25]
        if sanitize_acquisition_dict(row)
    )
    targets = dict.fromkeys(eid for eid in candidates if isinstance(eid, str) and eid and eid != article)
    if not targets:
        return {}
    state = app.state
    try:
        catalog = state.catalog_service
        if not isinstance(catalog, CatalogService):
            return {}
        repository = catalog.repository

        def current() -> bool:
            return (
                state.dataset_id == edition.dataset_id and state.catalog_service is catalog
                and any(site is edition for site in state.public_catalogs)
                and catalog.repository is repository and catalog.build_id == repository.build_id == build
                and not getattr(catalog, "_closed", False) and not getattr(repository, "_closed", False)
                and not names_only(catalog, edition.dataset_id)
                and listed_article(catalog, article) == article and edition.can_link(article)
            )

        if not current():
            return {}
        titles = {}
        for target in targets:
            # A folded member may have a different name or a different role.
            if listed_article(catalog, target) != target or not edition.can_link(target):
                continue
            name = catalog.article_names_en.get(target) if lang == "en" else None
            name = _label(name or catalog.article_names.get(target))
            if name and name != target:
                titles[target] = name
        if not current():
            return {}
        return {eid: title for eid, title in titles.items()
                if listed_article(catalog, eid) == eid and edition.can_link(eid)}
    except (AttributeError, LookupError, TypeError, ValueError, OSError, RuntimeError, sqlite3.Error):
        return {}


def interactive_chapter_id(chapter: EntryChapter, *, guide: bool, detail_kind: str | None) -> str | None:
    """Only target sections that the interactive public reader mounts independently."""
    kind, data = chapter.kind, chapter.data
    if chapter.availability not in ("available", "partial"):
        return None
    if kind == "overview":
        if guide:
            return chapter.section_id
        if chapter.availability != "available" or detail_kind not in {
            "weapon", "ammo", "shield", "armor", "talisman", "sorcery", "incantation", "spell",
            "material", "consumable", "item", "ash_of_war", "spirit_ash",
        }:
            return None
    elif kind == "dataset_diff":
        # HTML can retain individual rows even when the app omits the comparison.
        if data.get("paired_dataset_id") != "eldenring":
            return None
    elif kind == "starting_class":
        if type(data.get("level")) not in (int, float):
            return None
    elif kind == "equipment":
        # A compact talisman summary can live in the heading instead of a section.
        if detail_kind == "talisman":
            return None
    elif kind == "acquisition":
        # A static placeholder may remain even when none of the displayed rows are actionable.
        rows = data.get("records")
        if not isinstance(rows, list) or not any(
            isinstance(row, dict) and sanitize_acquisition_dict(row) for row in rows[:25]
        ):
            return None
    elif kind == "mechanic":
        if not any(data.get(key) for key in (
            "summary", "rules", "thresholds", "limitations", "vanilla_comparison", "global_impacts", "related_entities",
        )):
            return None
    elif kind == "skill":
        if chapter.availability != "available":
            return None
    elif kind not in {"weapon", "armor", "spell"}:
        return None
    return chapter.section_id


# Catalogue filters include ammunition and a catalyst outside the search parser's weapon vocabulary.
_EXTRA_WEAPONS = {
    "59": ("双施法触媒", "Dual Catalyst"), "81": ("箭", "Arrow"), "83": ("大箭", "Greatarrow"),
    "85": ("弩箭", "Bolt"), "86": ("弩炮箭", "Greatbolt"),
}
_REGIONS_ZH = {
    **EntryDetailService._REGION_ZH,
    "Ashen Capital": "灰城罗德尔", "Capital Outskirts": "王城外围", "Charo's Hidden Grave": "卡罗隐藏墓地",
    "Flame Peak": "火焰之巅", "Forbidden Lands": "禁域", "Greyoll's Dragonbarrow": "桂奥尔龙墓", "Rauh Base": "劳弗下方",
    "Specimen Storehouse": "物种保藏库", "Stormhill": "风暴山丘",
}
_REGIONS_EN = {
    "Abyssal": "Abyssal Woods", "Altus": "Altus Plateau", "Ancient Ruins": "Ancient Ruins of Rauh",
    "Ashen Capital": "Leyndell, Ashen Capital", "Belurat": "Belurat, Tower Settlement", "Cerulean": "Cerulean Coast",
    "Enir Ilim": "Enir-Ilim", "Ensis": "Castle Ensis", "Farum Azula": "Crumbling Farum Azula",
    "Gravesite": "Gravesite Plain", "Haligtree": "Miquella's Haligtree", "Leyndell": "Leyndell, Royal Capital",
    "Liurnia": "Liurnia of the Lakes", "Mohgwyn": "Mohgwyn Palace", "Raya Lucaria Academy": "Academy of Raya Lucaria",
    "Stormveil": "Stormveil Castle", "Weeping": "Weeping Peninsula", "弃置恶兆的地底": "Subterranean Shunning-Grounds",
}
_FACTIONS_EN = {
    "academy": "Raya Lucaria Academy", "albinauric": "Albinaurics", "ancient_dragon": "Ancient Dragons",
    "black_knife": "Black Knife Assassins", "carian": "Carian Royal Family", "death": "Those Who Live in Death",
    "dragon_communion": "Dragon Communion", "finger": "Two Fingers & Finger Maidens",
    "fire_monks": "Fire Monks & Flame of Ruin", "frenzy": "Frenzied Flame", "godrick": "Stormveil / Godrick",
    "golden_order": "Golden Order", "haligtree": "Miquella's Haligtree", "hornsent": "Hornsent", "jarburg": "Jarburg",
    "limgrave_successors": "Limgrave Heirs", "messmer": "Messmer's Crusade", "miquella": "Followers of Miquella",
    "mohg": "Mohgwyn Dynasty", "nomadic": "Nomadic Merchants", "primeval": "Primeval Sorcerers",
    "ranni": "Ranni's Faction", "redmane": "Redmane Army", "rot": "Scarlet Rot", "roundtable": "Roundtable Hold",
    "trina": "St. Trina's Followers", "volcano": "Volcano Manor",
}
_ITEMS_EN = {
    "consumables": "Consumables", "consumables.healing": "Healing Items", "consumables.buffs": "Buffs & Tonics",
    "consumables.cures": "Status Cures", "consumables.throwing": "Throwables & Pots",
    "consumables.grease": "Weapon Greases", "consumables.perfume": "Perfumes", "reusable": "Reusable Items",
    "reusable.flasks": "Sacred & Physick Flasks", "reusable.observation": "Lanterns & Spyglasses",
    "reusable.special": "Special Reusable Tools", "reusable.transformation": "Transformations", "runes": "Golden Runes",
    "crafting": "Crafting Materials", "crafting.plants": "Plants & Mushrooms", "crafting.animals": "Fauna Materials",
    "crafting.minerals": "Minerals & Crystals", "reinforcement": "Upgrade Materials",
    "reinforcement.smithing": "Smithing Stones", "reinforcement.somber": "Somber Smithing Stones",
    "reinforcement.glovewort": "Glovewort", "growth": "Progression & Upgrades", "growth.flasks": "Golden Seeds & Sacred Tears",
    "growth.shadow": "Scadutree Fragments & Revered Spirit Ash", "growth.slots": "Memory Stones & Talisman Pouches",
    "growth.rebirth": "Respec Items", "tools": "Tools & Containers", "tools.crafting": "Crafting Kit",
    "tools.whetblades": "Whetblades", "tools.tailoring": "Tailoring Tools & Needles", "tools.pots": "Cracked & Ritual Pots",
    "tools.perfume": "Perfume Bottles", "tears": "Crystal Tears", "cookbooks": "Cookbooks", "spellbooks": "Prayerbooks & Scrolls",
    "maps": "Map Fragments", "documents": "Notes & Documents", "documents.letters": "Letters & Messages",
    "documents.intelligence": "Lore & Info Notes", "documents.clues": "Map Clues", "documents.paintings": "Paintings",
    "documents.instructions": "System & Guide Notes", "documents.classes": "Class Guides", "keys": "Key Items",
    "remembrances": "Remembrances", "great_runes": "Great Runes", "bell_bearings": "Bell Bearings",
    "gestures": "Gestures", "multiplayer": "Multiplayer Items", "mounts": "Torrent / Mounts",
    "mounts.whistles": "Steed Whistles", "mounts.variants": "Mount Skins", "mounts.food": "Rowa Raisins",
    "spell_runes": "Spell Runes", "relics": "Relics",
}


def catalog_attribute_label(link: CatalogFilterLink, lang: str) -> str | None:
    """Localize the public filter key without reading additional entry data."""
    facet, value = link.facet, link.value
    if facet in ("regions", "place_regions"):
        if lang == "en":
            return _REGIONS_EN.get(value, value)
        return _label(link.label) or _REGIONS_ZH.get(value, value)
    if facet == "weapon_types":
        if value in _EXTRA_WEAPONS:
            return _EXTRA_WEAPONS[value][lang == "en"]
        if not value.isascii() or not value.isdecimal():
            return None
        code = int(value)
        if lang == "en":
            return _WEAPONS.get(code)
        return next((name for name, codes in WEAPON_TARGETS.items() if codes == (code,)), None)
    if facet == "armor_slots":
        if lang == "en":
            return {"head": "Head", "body": "Chest", "arms": "Arms", "legs": "Legs"}.get(value)
        return next((name for name, slot in ARMOR_TARGETS.items() if slot == value), None)
    if lang == "en" and facet == "subcategories":
        return _ITEMS_EN.get(value.removeprefix("items.")) or _label(link.label)
    if lang == "en" and facet == "factions":
        return _FACTIONS_EN.get(value) or _label(link.label)
    return _label(link.label)


def _topic_peers(catalog: CatalogService, chapter: Chapter, article: str, lang: str) -> tuple[TopicPeer, ...]:
    """Only label the entire visible group, using the same catalogue as the reading list."""
    names = catalog.article_names_en if lang == "en" else catalog.article_names
    kinds = getattr(catalog, "article_types", {})
    peers = []
    for eid in dict.fromkeys(chapter.entries):
        if eid == article:
            continue
        name = _label(names.get(eid))
        types = kinds.get(eid)
        if not name or name == eid or not types:
            return ()
        if len(types) == 1:
            kind = types[0]
        else:
            # Facets cover every member of a folded identity. Only the canonical browse row gives its primary type.
            rows = [row for row in getattr(catalog, "_sorted_rows", ()) if row.get("id") == eid]
            if len(rows) != 1:
                return ()
            row = rows[0]
            kind = row.get("type")
            if (not displayable_record(row) or listed_article(catalog, eid) != eid
                    or row.get("name") != catalog.article_names.get(eid) or kind not in types
                    or row.get("build_id", catalog.build_id) != catalog.build_id
                    or row.get("dataset_id", "eldenring") != "eldenring"):
                return ()
        if not _label(kind):
            return ()
        peers.append(TopicPeer(eid, kind, name))
    return tuple(peers)


def entry_reading_links(
    app: FastAPI, dataset: str, article: str, build: str | None,
    *, edition: PublicCatalog, lang: str,
) -> tuple[CatalogNavigation | None, tuple[TopicPassage, ...]]:
    """A missing or withdrawn reading list leaves the catalogue usable."""
    state = app.state
    try:
        catalog = state.catalog_service
        publications = getattr(state, "public_catalogs", None)
        if (state.dataset_id != dataset or not build
                or not isinstance(catalog, CatalogService) or getattr(catalog, "_closed", False)
                or catalog.repository.build_id != build):
            return None, ()
        if dataset.endswith("-guide"):
            return guide_navigation(state, edition, article, build), ()
        navigation = catalog_navigation(catalog, article, build)
        if not navigation or not _label(navigation.filters[0].value):
            return None, ()
        directory = _reading_collections(app, article=article) if dataset == "eldenring" else None
        passages = ()
        if (directory and directory.dataset_id == dataset and directory.build_id == build
                and any(site is edition for site in publications)):
            passages = tuple(
                (card, chapter, _topic_peers(catalog, chapter, article, lang))
                for card in directory.items for chapter in card.chapters if article in chapter.entries
            )
        if (catalog is not state.catalog_service or publications is not getattr(state, "public_catalogs", None)
                or state.dataset_id != dataset or catalog.build_id != build
                or catalog.repository.build_id != build or getattr(catalog, "_closed", False)
                or listed_article(catalog, article) != article):
            return None, ()
        return navigation, passages
    except (AttributeError, LookupError, TypeError, ValueError, OSError, RuntimeError, sqlite3.Error):
        return None, ()
