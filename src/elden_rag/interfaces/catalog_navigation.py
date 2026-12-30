"""Offer the public catalogue's own filters when no description can be shown."""
from __future__ import annotations

from collections.abc import Callable
from typing import Any

from elden_rag.application.catalog import CatalogQuery, CatalogService
from elden_rag.application.entry_chapters import displayable_record
from elden_rag.application.quest_labels import _label
from elden_rag.application.search_facets import _shared_catalog, _title_category, search_facets
from elden_rag.domain.entry_detail import CatalogFilterLink, CatalogNavigation, CatalogPeer
from elden_rag.domain.item_categories import ITEM_CATEGORY_LABELS
from elden_rag.storage import RepositoryVersionError

from .public_read import names_only
from .seo_urls import PublicCatalog, listed_article


_FACETS = ("types", "weapon_types", "armor_slots", "subcategories", "place_regions",
           "factions", "effects", "acquisition_types", "regions")
_ITEM_TYPES = {"item", "material", "consumable"}
_ITEM_SUBCATEGORIES = {f"items.{key}" for key in ITEM_CATEGORY_LABELS if key != "unresolved"}
_MAX_FILTERS = 8


def _titles(name: str, name_en: str | None) -> tuple[str, str]:
    zh = name.strip().casefold()
    return zh, (name_en or "").strip().casefold() or zh


def catalog_navigation(catalog: CatalogService, article: str, build_id: str) -> CatalogNavigation | None:
    if not isinstance(catalog, CatalogService):
        return None
    try:
        return _catalog_navigation(catalog, article, build_id)
    except (RepositoryVersionError, OSError, ValueError):
        # A withdrawn projection must not leave old filter links on the entry.
        return None


def _catalog_navigation(catalog: CatalogService, article: str, build_id: str) -> CatalogNavigation | None:
    repository = getattr(catalog, "repository", None)
    shared = _shared_catalog(catalog, public=True, repository=None)

    def current() -> bool:
        return (catalog.build_id == build_id and getattr(catalog, "repository", None) is repository
                and getattr(repository, "build_id", build_id) == build_id
                and _shared_catalog(catalog, public=True, repository=None) == shared
                and not getattr(catalog, "_closed", False) and listed_article(catalog, article) == article)

    if not current():
        return None
    if (repository is None or getattr(repository, "is_mod_guide", False) is True
            or names_only(catalog, getattr(repository, "guide_dataset_id", None))):
        navigation = _title_navigation(catalog, article)
        return navigation if current() else None
    owner = frozenset({article})
    facets = search_facets(catalog, CatalogQuery(), base_entity_ids=owner, strong_entity_ids=owner, public=True)
    links: list[CatalogFilterLink] = []
    alternate_factions: list[CatalogFilterLink] = []
    for facet in _FACETS:
        # Only the item tree can retain a subcategory when the search form is submitted.
        if facet == "subcategories" and (not links or links[0].value not in _ITEM_TYPES):
            continue
        group: list[CatalogFilterLink] = []
        # Bound faction probes to the navigation budget, including the required type tag.
        limit = _MAX_FILTERS - 1 if facet == "factions" else 2
        for option in facets.get(facet, ()):
            value = option["value"]
            if option["count"] != 1 or not value or value in ("unknown", "unaffiliated", "unresolved"):
                continue
            if facet == "subcategories" and (
                value not in _ITEM_SUBCATEGORIES or not option.get("label") or option["label"] == value
            ):
                continue
            group.append(CatalogFilterLink(facet=facet, value=value, label=option.get("label")))
            if facet == "types" or len(group) == limit:
                break
        if facet == "factions":
            alternate_factions = group[1:]
        links.extend(group[:2])
    if not links or links[0].facet != "types":
        return None

    kind = links[0].value
    primary = links[1] if len(links) > 1 else None
    peers = _peers(catalog, article, kind, primary, shared=shared)
    if not peers and primary and primary.facet == "factions":
        for alternate in alternate_factions:
            if not current():
                return None
            peers = _peers(catalog, article, kind, alternate, shared=shared)
            if peers:
                links[1:3] = [alternate, primary]
                break
    if not current():
        return None
    return CatalogNavigation(filters=tuple(links[:_MAX_FILTERS]), peers=peers)


def guide_navigation(
    state: Any, edition: PublicCatalog, article: str, build_id: str,
) -> CatalogNavigation | None:
    """Only the guide's public type and titles may supply neighbours, never its local traits or routes."""
    catalog = state.catalog_service

    def current() -> bool:
        return (isinstance(catalog, CatalogService) and catalog is state.catalog_service
                and edition.is_guide and edition.dataset_id == state.dataset_id
                and any(site is edition for site in state.public_catalogs)
                and not getattr(catalog, "_closed", False) and catalog.build_id == build_id
                and not getattr(catalog.repository, "_closed", False) and catalog.repository.build_id == build_id
                and getattr(catalog.repository, "is_mod_guide", False)
                and getattr(catalog.repository, "guide_dataset_id", None) == edition.dataset_id
                and listed_article(catalog, article) == article and edition.can_link(article))

    if not current():
        return None
    navigation = _title_navigation(catalog, article, edition)
    if not navigation or not current() or any(
        listed_article(catalog, p.id) != p.id or not edition.can_link(p.id) for p in navigation.peers
    ):
        return None
    return navigation


def _title_navigation(
    catalog: CatalogService, article: str, edition: PublicCatalog | None = None,
) -> CatalogNavigation | None:
    types = getattr(catalog, "article_types", {}).get(article)
    if not types or not _label(types[0]):
        return None
    kind = types[0]

    def same_type(item: dict[str, Any]) -> bool:
        eid = item["id"]
        return (item.get("type", kind) == kind and kind in catalog.article_types.get(eid, ())
                and (edition is None or edition.can_link(eid))
                and item.get("name") == catalog.article_names.get(eid)
                and item.get("name_en") == catalog.article_names_en.get(eid))

    peers = _peers(catalog, article, kind, None, eligible=same_type)
    return CatalogNavigation(filters=(CatalogFilterLink(facet="types", value=kind),), peers=peers)


def _peers(
    catalog: CatalogService, article: str, kind: str, attribute: CatalogFilterLink | None,
    *, eligible: Callable[[dict[str, Any]], bool] | None = None, shared: bool = False,
) -> tuple[CatalogPeer, ...]:
    # A region and a method may come from different acquisitions. Never turn
    # separate facets into one asserted route or one compound search.
    filters = {"types": [kind]}
    if attribute:
        filters[attribute.facet] = [attribute.value]
    category = None
    if shared and attribute and attribute.facet == "subcategories":
        # nearby_articles would otherwise consult a description-derived index
        # even when the source entry's own category was proved by its title.
        category = attribute.value
        del filters["subcategories"]
    peers: list[CatalogPeer] = []
    ids = {article}
    zh, en = _titles(catalog.article_names[article], catalog.article_names_en.get(article))
    names, english = {zh}, {en}
    for item in catalog.nearby_articles(article, CatalogQuery(**filters)):
        eid = item["id"]
        if eid in ids or not displayable_record(item) or listed_article(catalog, eid) != eid:
            continue
        if category is not None:
            value = _title_category(catalog, eid)
            if (not value or not (value == category or value.startswith(category + "."))
                    or item.get("name") != catalog.article_names.get(eid)):
                continue
        if eligible and not eligible(item):
            continue
        zh, en = _titles(item.get("name") or "", item.get("name_en"))
        if not zh or zh in names or en in english:
            continue
        ids.add(eid)
        names.add(zh)
        english.add(en)
        peers.append(CatalogPeer(id=eid, name=item["name"], name_en=item.get("name_en")))
        if len(peers) == 4:
            break
    return tuple(peers)
