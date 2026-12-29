"""Validate each authored reading list against the live article catalogue."""
from __future__ import annotations

from collections.abc import Callable
import re
from typing import Any

from elden_rag.application.catalog import CatalogService
from elden_rag.application.map_routes import ACQUISITION_PATTERN
from elden_rag.application.quest_labels import _label
from elden_rag.application.topic_collection_model import Chapter, Collection
from elden_rag.config import Profile
from elden_rag.domain.entry_detail import EntryDetail, EntryDetailRequest
from elden_rag.domain.p0 import StrictModel
from elden_rag.storage.map_routes import _local_record, acquisition_evidence


DetailLookup = Callable[[EntryDetailRequest], EntryDetail]


class CollectionRecord(StrictModel):
    acquisition_id: str
    region: str | None
    region_zh: str | None
    acquisition_type: str


class CollectionItem(StrictModel):
    entity_id: str
    records: tuple[CollectionRecord, ...]


def _editorial_order() -> tuple[Collection, ...]:
    try:
        from elden_rag.application.topic_legendaries import LEGENDARIES
        from elden_rag.application.topic_motifs import MOTIFS
        from elden_rag.application.topic_playstyles import PLAYSTYLES
    except ImportError as exc:
        raise RuntimeError("collection source unavailable") from exc

    return (*LEGENDARIES, *MOTIFS, *PLAYSTYLES)


def _labels(*values: str) -> bool:
    return all(type(value) is str and _label(value) and len(value.encode("utf-16-le")) <= 768 for value in values)


def _valid(card: Collection, catalog: CatalogService) -> bool:
    if (type(card) is not Collection or type(card.slug) is not str
            or len(card.slug) > 72 or not re.fullmatch(r"[a-z]+(?:-[a-z0-9]+)*", card.slug)
            or type(card.target) is not int or card.target < 0
            or not _labels(card.title, card.title_en, card.lead, card.lead_en)
            or type(card.chapters) is not tuple or not card.chapters):
        return False
    seen = set()
    for chapter in card.chapters:
        if (type(chapter) is not Chapter or not _labels(chapter.label, chapter.label_en, chapter.blurb, chapter.blurb_en)
                or type(chapter.entries) is not tuple or not chapter.entries):
            return False
        for eid in chapter.entries:
            if (type(eid) is not str or len(eid) > 192 or not re.fullmatch(r"er:[a-z0-9_]+:[A-Za-z0-9][A-Za-z0-9._:-]*", eid)
                    or eid in seen
                    or catalog.article_for_member(eid) != eid or eid not in catalog.member_ids.get(eid, ())):
                return False
            seen.add(eid)
    return not card.target or card.target == len(seen)


def _mentions(card: Collection, article: str) -> bool:
    return (type(card) is Collection and type(card.slug) is str and type(card.chapters) is tuple
            and any(type(part) is Chapter and type(part.entries) is tuple and article in part.entries
                    for part in card.chapters))


def has_collection_candidate(article: str) -> bool:
    """Skip the database identity checks for articles absent from the editorial lists."""
    return any(_mentions(card, article) for card in _editorial_order())


def read_collections(catalog: CatalogService, *, article: str | None = None) -> tuple[Collection, ...]:
    manifest = catalog.repository.manifest
    if (getattr(catalog, "_closed", False)
            or not all(_local_record(record) for record in (manifest, manifest["options"], manifest["rag_baseline"]))):
        raise ValueError("inactive topic catalogue")
    authored = _editorial_order()
    # A slug belongs to the first valid card, even if only a later duplicate mentions this article.
    slugs = None if article is None else {card.slug for card in authored if _mentions(card, article)}
    cards: dict[str, Collection] = {}
    for card in authored:
        if slugs is not None and (
            type(card) is not Collection or type(card.slug) is not str or card.slug not in slugs
        ):
            continue
        if _valid(card, catalog):
            cards.setdefault(card.slug, card)
    return tuple(card for card in cards.values() if article is None or _mentions(card, article))


def read_listed_collections(
    catalog: CatalogService, listed: Callable[[str, dict[str, Any]], bool], *, article: str | None = None,
) -> tuple[Collection, ...]:
    """Check article identities in one batch. A missing chapter member hides the entire list."""
    cards = read_collections(catalog, article=article)
    ids = dict.fromkeys(eid for card in cards for chapter in card.chapters for eid in chapter.entries)
    if not ids:
        return ()
    rows = catalog.repository.get_entities_many(ids)
    visible = {
        eid for eid in ids if (row := rows.get(eid)) is not None
        and row.get("build_id") == catalog.build_id and listed(eid, row)
    }
    return tuple(card for card in cards if all(
        eid in visible for chapter in card.chapters for eid in chapter.entries
    ))


def has_item_routes(card: Collection) -> bool:
    from .topic_motifs import MOTIFS
    from .topic_playstyles import PLAYSTYLES

    return card.target > 0 or card in PLAYSTYLES or card in MOTIFS


def _visible_records(
    detail: EntryDetail, eid: str, build: str, evidence: dict[str, str], *,
    editorial: bool, members: tuple[str, ...], withheld: set[str],
) -> tuple[CollectionRecord, ...]:
    if (detail.build_id != build or detail.profile != Profile.LOCAL_FULL.value or detail.status != "found"
            or detail.entry.entity_id != eid or detail.entry.availability != "available"
            or len(detail.sections) != 1 or detail.sections[0].kind != "acquisition"):
        raise ValueError("unbound collection item")
    section = detail.sections[0]
    if section.data is None and (section.availability == "no_data"
                                 or editorial and section.availability == "not_applicable"):
        return ()
    partial = editorial and section.availability == "partial"
    if (section.availability != "available" and not partial) or not section.data or not section.data.records:
        raise ValueError("unavailable acquisition section")
    records = []
    for row in section.data.records:
        key = row.acquisition_id
        if partial and not key and row.acquisition_type == "unknown":
            continue
        if key in withheld:
            continue
        # The article can also show other forms. Keep direct links bound to the listed form.
        if editorial and key and any(other != eid and key.endswith(":" + other) for other in members):
            continue
        recipe = editorial and row.acquisition_type == "crafting" and re.fullmatch(
            r"p10-crafting:er:recipe:[0-9]+", key or ""
        )
        if (not key or not re.fullmatch(ACQUISITION_PATTERN, key) or not (recipe or key.endswith(":" + eid))
                or not _labels(key, row.acquisition_type) or not re.fullmatch(r"[a-z_]+", row.acquisition_type)
                or evidence.pop(key, None) != row.acquisition_type
                or any(name is not None and not _labels(name) for name in (row.region, row.region_zh))):
            raise ValueError("invalid collection acquisition")
        records.append(CollectionRecord(
            acquisition_id=key, region=row.region, region_zh=row.region_zh, acquisition_type=row.acquisition_type,
        ))
    return tuple(records)


def read_collection_items(
    catalog: CatalogService, card: Collection, lookup: DetailLookup,
) -> tuple[CollectionItem, ...]:
    """Use the exact acquisition section for display. Raw rows only attest ownership and permission."""
    editorial = not card.target and has_item_routes(card)
    repo = catalog.repository
    ids = tuple(eid for chapter in card.chapters for eid in chapter.entries)
    evidence = repo.acquisitions_for_entities(ids)
    items = []
    for eid in ids:
        methods: dict[str, str] = {}
        withheld: set[str] = set()
        for row in evidence[eid]:
            key = row["acquisition_id"]
            if (row["build_id"] != repo.build_id or row["entity_id"] != eid or key in methods or key in withheld
                    or key in getattr(repo, "excluded_acquisition_ids", ())):
                raise ValueError("unbound collection evidence")
            if editorial and row["acquisition_type"] == "unknown" and key.startswith("p10-local-replacement:"):
                withheld.add(key)
                continue
            if not acquisition_evidence(row):
                # A guide or an editorial note can inform the detail page without attesting a route.
                if editorial and (
                    row["acquisition_type"] == "quest_reward"
                    and key.startswith(("er:quest-acquisition:", "p10-placement:unknown:"))
                    or any(isinstance(ref, dict) and ref.get("source_id") == f"acquisition_review:{eid}"
                           for ref in (row.get("source_refs") or ()))
                ):
                    withheld.add(key)
                    continue
                raise ValueError("unapproved collection evidence")
            methods[key] = row["acquisition_type"]
        detail = lookup(EntryDetailRequest(entity_id=eid, include=("acquisition",)))
        records = _visible_records(
            detail, eid, repo.build_id, methods, editorial=editorial,
            members=catalog.member_ids[eid], withheld=withheld,
        )
        items.append(CollectionItem(entity_id=eid, records=records))
    return tuple(items)
