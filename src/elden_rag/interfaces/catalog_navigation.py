"""Offer the public catalogue's own filters when no description can be shown."""
from __future__ import annotations

from elden_rag.application.catalog import CatalogQuery, CatalogService
from elden_rag.application.entry_chapters import displayable_record
from elden_rag.domain.entry_detail import CatalogFilterLink, CatalogNavigation, CatalogPeer

from .seo_urls import listed_article


_FACETS = ("types", "weapon_types", "armor_slots", "subcategories", "place_regions",
           "factions", "effects", "acquisition_types", "regions")


def catalog_navigation(catalog: CatalogService, article: str, build_id: str) -> CatalogNavigation | None:
    if (not isinstance(catalog, CatalogService) or catalog.build_id != build_id
            or listed_article(catalog, article) != article):
        return None
    facets = catalog.facets_for_query(CatalogQuery(), base_entity_ids=frozenset({article}))
    links: list[CatalogFilterLink] = []
    for facet in _FACETS:
        for option in facets.get(facet, ())[:2]:
            value = option["value"]
            if (option["count"] != 1 or not value or value in ("unknown", "unaffiliated")
                    or (facet == "subcategories" and option.get("label", value) == value)):
                continue
            links.append(CatalogFilterLink(facet=facet, value=value, label=option.get("label")))
            if facet == "types":
                break
    if not links or links[0].facet != "types":
        return None

    # A region and a method may come from different acquisitions. Never turn
    # separate facets into one asserted route or one compound search.
    filters = {"types": [links[0].value]}
    if len(links) > 1:
        filters[links[1].facet] = [links[1].value]
    page = catalog.browse(CatalogQuery(limit=8, **filters))
    if page["build_id"] != build_id:
        return None
    peers: list[CatalogPeer] = []
    seen = {catalog.article_names[article]}
    for item in page["items"]:
        eid = item["id"]
        if (eid == article or not displayable_record(item) or listed_article(catalog, eid) != eid
                or not item["name"] or item["name"] in seen):
            continue
        seen.add(item["name"])
        peers.append(CatalogPeer(id=eid, name=item["name"], name_en=item.get("name_en")))
        if len(peers) == 4:
            break
    return CatalogNavigation(filters=tuple(links[:8]), peers=tuple(peers))
