"""Bind guide citations to their public articles and recover breaks in visible text."""
from __future__ import annotations

from dataclasses import dataclass
import sqlite3
from typing import Any

from elden_rag.application.entry_chapters import compose_entry, guide_display_text
from elden_rag.application.entry_detail_service import EntryDetailService
from elden_rag.application.guide_paragraphs import split_quotes
from elden_rag.application.mechanic_presentation import player_mechanic_text
from elden_rag.domain.entry_detail import GuideTextLayout
from elden_rag.domain.guide import guide_link_evidence
from elden_rag.domain.mod_items import ModItem
from elden_rag.storage.guide_links import GuideArticle, GuideLink
from elden_rag.storage.overlay import file_identity

from .entry_access import GuideReading
from .public_read import names_only
from .seo_guide_links import displayable_guide_link
from .seo_urls import PublicCatalog, listed_article


def _width(text: str) -> int:
    return len(text.encode("utf-16-le")) // 2


def _article_texts(article: GuideArticle, dataset: str) -> tuple[str, str] | None:
    """Apply the public chapter policy to the two verified guide documents."""
    refs = article.source_refs
    if not refs or any(
        ref.get("dataset") != dataset or ref.get("table") != "mod_guide"
        or ref.get("record_ids") != [article.entity_id] or not ref.get("file")
        or ref.get("source_id") != f"{dataset}:{ref['file']}" or not ref.get("license")
        for ref in refs
    ):
        return None
    description = EntryDetailService._safe_text(article.description)
    if article.entity_type == "mechanic":
        description = player_mechanic_text(description)
    english = EntryDetailService._safe_text(article.english)
    if (not description or description == "[redacted]" or not english
            or not english.startswith(article.name_en + "\n\n") or not english.partition("\n\n")[2].strip()):
        return None
    # Both chunks already match the entity's complete ordered list of guide
    # sources. Use its display restrictions for both languages, never the card.
    entry = dict(entity_id=article.entity_id, entity_type=article.entity_type, subcategory="mod_guide",
                 name_zh=article.name_zh, name_en=article.name_en)
    item = dict(language="en", owner_entity_id=article.entity_id, text=english, source_refs=refs)
    detail = {"entry": entry, "sections": [
        dict(kind="overview", availability="available", data={"description": description}, source_refs=refs),
        dict(kind="evidence", availability="available", data={"items": [item]}, source_refs=refs),
    ]}
    zh, en = (compose_entry(detail, dataset_id=dataset, lang=lang, guide=True).description for lang in ("zh", "en"))
    return (zh, en) if zh and en else None


def _matches_edge(edge: GuideLink, entry: dict[str, Any], link: dict[str, Any]) -> bool:
    source, target = (entry, link) if link["direction"] == "outgoing" else (link, entry)
    return (
        (source["entity_id"], source["entity_type"], source["name_zh"], source["name_en"])
        == (edge.source_id, edge.source_type, edge.source_name_zh, edge.source_name_en)
        and (target["entity_id"], target["entity_type"], target["name_zh"], target["name_en"])
        == (edge.target_id, edge.target_type, edge.target_name_zh, edge.target_name_en)
        and (link["evidence_id"], link["evidence_zh"], link["evidence_en"])
        == (edge.evidence_id, edge.evidence_zh, edge.evidence_en)
        and (link.get("qualifier_zh"), link.get("qualifier_en")) == (edge.qualifier_zh, edge.qualifier_en)
        and link.get("recipe") == (edge.recipe.model_dump(mode="json") if edge.recipe else None)
    )


def _same_sources(detail: dict[str, Any], article: GuideArticle) -> bool:
    overview, = (s for s in detail["sections"] if s["kind"] == "overview")
    keys = ("source_id", "url", "revision", "license", "usage_restrictions")
    return [tuple(ref.get(k) for k in keys) for ref in overview["source_refs"]] == [
        tuple(ref.get(k) for k in keys) for ref in article.source_refs
    ]


def _guide_readers(state: Any, detail: dict[str, Any], edition: PublicCatalog) -> tuple[Any, ...] | None:
    dataset, build = edition.dataset_id, detail["build_id"]
    mounted, = (site for site in state.public_catalogs if site.dataset_id == dataset)
    diagnostics = getattr(state, "detail_diagnostics", None)
    if mounted is not edition or state.dataset_id != dataset or getattr(state, "detail_enabled", True) is not True:
        return None
    if diagnostics is not None and (diagnostics.get("status") != "ready" or diagnostics.get("build_id") != build):
        return None
    catalog, service, facade = state.catalog_service, state.detail_projection_service, state.knowledge_facade
    repository = catalog.repository
    reader = facade._entry_detail_service
    if (catalog._closed or names_only(catalog, dataset) or service.repository is not repository
            or service.serving_dataset_id != dataset or reader.search_service is not service
            or reader.profile != "local-full" or not detail.get("data_version")
            or reader._data_version() != detail["data_version"] or not build
            or not (build == catalog.build_id == repository.build_id == service.build_id)):
        return None
    if (repository._closed or repository.public_only or not repository.is_mod_guide
            or repository.guide_dataset_id != dataset
            or repository.verified_database_identity != file_identity(repository.database_path)
            or repository.manifest["options"]["detail_game_version"] != edition.release):
        return None
    return catalog, repository, service, facade, reader


def _recipe_members(repository: Any, candidates: list[dict[str, Any]]) -> dict[str, dict[str, GuideLink]]:
    # An incoming ingredient also quotes the whole formula. Its source page
    # cannot display that formula if another ingredient has been withdrawn.
    products = {row["evidence_id"] for row in candidates if row["kind"] == "crafting_ingredient"}
    return {
        product: {row.target_id: row for row in repository.guide_links(product)
                  if row.source_id == product and row.kind == "crafting_ingredient"}
        for product in products
    }


def visible_guide_links(
    state: Any, detail: dict[str, Any], edition: PublicCatalog, zh: str, en: str,
) -> list[dict[str, Any]]:
    """Verify both endpoints once per request, independent of who owns the quote."""
    if (state is None or not zh or not en or not edition.is_guide or not edition.release
            or not detail.get("guide_links") or detail.get("profile") != "local-full"):
        return []
    try:
        dataset = edition.dataset_id
        entry = detail["entry"]
        host = entry["entity_id"]
        readers = _guide_readers(state, detail, edition)
        if not readers:
            return []
        catalog, repository, *_ = readers

        def listed(eid: str) -> bool:
            return listed_article(catalog, eid) == eid and edition.can_link(eid)

        if (entry.get("subcategory") != "mod_guide" or entry.get("verification_status") != "reviewed"
                or not listed(host)):
            return []
        edges = {(row.source_id, row.kind, row.target_id): row for row in repository.guide_links(host)}
        candidates = []
        for link in detail["guide_links"]:
            if not displayable_guide_link(link, entry, dataset):
                continue
            other = link["entity_id"]
            source, target = (host, other) if link["direction"] == "outgoing" else (other, host)
            edge = edges.get((source, link["kind"], target))
            if edge and _matches_edge(edge, entry, link) and listed(other):
                candidates.append(link)
        if not candidates:
            return []
        expected = {row["entity_id"]: (row["entity_type"], row["name_zh"], row["name_en"])
                    for row in (entry, *candidates)}
        recipes = _recipe_members(repository, candidates)
        for members in recipes.values():
            for eid, edge in members.items():
                if listed(eid):
                    expected[eid] = (edge.target_type, edge.target_name_zh, edge.target_name_en)
        articles = repository.guide_articles(expected)
        texts = {
            eid: _article_texts(article, dataset) for eid, article in articles.items()
            if article.entity_id == eid and (article.entity_type, article.name_zh, article.name_en) == expected.get(eid)
            and catalog.article_names.get(eid) == article.name_zh and catalog.article_names_en.get(eid) == article.name_en
            and listed(eid)
        }
        if texts.get(host) != (zh, en) or not _same_sources(detail, articles[host]):
            return []
        ingredients = {link["entity_id"] for link in candidates
                       if link["kind"] == "crafting_ingredient" and link["direction"] == "outgoing"}
        complete = {
            product for product, members in recipes.items() if members and all(texts.get(eid) for eid in members)
            and (product != host or members.keys() == ingredients)
        }
        # A layout that would change any local quote falls back to the original
        # paragraph in _parts, so the same witness must survive on both pages.
        links = [
            link for link in candidates if texts.get(link["entity_id"])
            and (link["kind"] != "crafting_ingredient" or link["evidence_id"] in complete)
            and guide_link_evidence(link["evidence_zh"], link["evidence_en"], *texts[link["evidence_id"]],
                                    recipe=link["kind"] == "crafting_ingredient")
        ]
        current = _guide_readers(state, detail, edition)
        return links if current and all(a is b for a, b in zip(readers, current, strict=True)) else []
    except (AttributeError, LookupError, OSError, RuntimeError, TypeError, ValueError, sqlite3.Error):
        return []


@dataclass(frozen=True, slots=True)
class GuideTextParts:
    intro: str
    notes: tuple[str, ...]
    rows: tuple[tuple[str, str], ...]

    def _join(self, suffix: str) -> str:
        return " ".join((self.intro, *self.notes, *(f"{key} {value}{suffix}" for key, value in self.rows)))

    @property
    def source_text(self) -> str:
        """Reinstate only the field terminators added by prepare_mod_collection._search_text."""
        return self._join(".")

    @property
    def body(self) -> str:
        return self._join("")

    def layout(self) -> GuideTextLayout:
        start = _width(self.intro) + 1
        note_ends = []
        for text in self.notes:
            note_ends.append(start + _width(text))
            start = note_ends[-1] + 1
        fields = []
        for label, value in self.rows:
            split = start + _width(label)
            end = split + 1 + _width(value)
            fields.append((start, split, end))
            start = end + 1
        return GuideTextLayout(intro_end=_width(self.intro), note_ends=tuple(note_ends), rows=tuple(fields))


def _parts(
    card: ModItem, entity_id: str, lang: str, body: str, quotes: tuple[str, ...],
) -> GuideTextParts | None:
    intro = card.summary_en if lang == "en" else card.summary_zh
    if not body.startswith(intro + " "):
        return None
    # The guide writer appends a subset of fields as "label value." after the
    # prose. Never fill omitted fields, split on decimal points or guess a label.
    fields = []
    for fact in card.facts:
        label, value = (fact.label_en, fact.value_en) if lang == "en" else (fact.label_zh, fact.value_zh)
        token = guide_display_text(entity_id, f" {label} {value}.")
        if not token:
            continue
        label = token[1:-(len(value) + 2)]
        start = body.find(token, len(intro))
        end = start + len(token)
        if start < 0 or (end < len(body) and body[end] != " ") or body.find(token, end) >= 0:
            continue
        if value in body[:start]:
            return None
        fields.append((start, end, label, value))
    if fields and (fields[-1][1] != len(body) or any(a[1] != b[0] for a, b in zip(fields, fields[1:]))):
        return None
    note = body[len(intro):fields[0][0] if fields else len(body)]
    if note and (not note.strip() or note != " " + note.strip()):
        return None
    notes = split_quotes(note.strip(), quotes)
    if (not fields and not notes) or any(text not in quotes for text in notes):
        return None
    parts = GuideTextParts(intro, notes, tuple((label, value) for _, _, label, value in fields))
    if parts.source_text != body:
        return None
    display = parts.body
    if any(display.count(quote) != body.count(quote) for quote in quotes):
        return None
    return parts


def guide_text_parts(
    state: Any, dataset_id: str, build_id: str, entity_id: str, lang: str, body: str,
    *, quotes: tuple[str, ...] = (),
) -> GuideTextParts | None:
    if not body or lang not in ("zh", "en"):
        return None
    bound = getattr(state, "guide_reading", None)
    if (not isinstance(bound, GuideReading) or bound.dataset != dataset_id or bound.detail_build != build_id
            or getattr(state, "dataset_id", None) != dataset_id or bound.catalog is not state.catalog_service
            or bound.catalog._closed or bound.catalog.build_id != build_id or names_only(bound.catalog, dataset_id)
            or listed_article(bound.catalog, entity_id) != entity_id):
        return None
    card = bound.items.get(entity_id)
    if not card or card is not state.mod_items.get(entity_id):
        return None
    return _parts(card, entity_id, lang, body, quotes)
