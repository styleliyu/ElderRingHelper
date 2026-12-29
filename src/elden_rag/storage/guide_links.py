"""Build-bound editorial links, independent of game skill bindings."""

from __future__ import annotations

from collections import Counter, defaultdict
from collections.abc import Iterator, Mapping, Sequence
from dataclasses import dataclass, replace
from hashlib import sha256
import json
import re
import sqlite3
from typing import Any

from elden_rag.domain.guide import (
    GuideIngredient,
    GuideLinkKind,
    GuideRecipeQuantities,
    guide_id,
    guide_link_evidence,
    guide_link_text,
    guide_link_types,
    guide_recipe,
)


@dataclass(frozen=True, slots=True)
class GuideLink:
    source_id: str
    target_id: str
    kind: GuideLinkKind
    evidence_id: str
    evidence_zh: str
    evidence_en: str
    qualifier_zh: str | None
    qualifier_en: str | None
    source_name_zh: str
    source_name_en: str
    source_type: str
    target_name_zh: str
    target_name_en: str
    target_type: str
    recipe: GuideRecipeQuantities | None = None


def guide_dataset_id(manifest: object) -> str | None:
    if not isinstance(manifest, dict) or manifest.get("chunk_version") != "mod-guide-v1":
        return None
    dataset = manifest.get("dataset_id")
    if not isinstance(dataset, str):
        return None
    try:
        return guide_id(dataset)
    except ValueError:
        return None


def _guide_entity(entity_id: str, kind: str, dataset: str) -> bool:
    prefix = f"er:{kind}:{dataset}-"
    if not isinstance(entity_id, str) or not entity_id.startswith(prefix):
        return False
    slug = entity_id[len(prefix):]
    return len(slug) <= 80 and re.fullmatch(r"[a-z0-9]+(?:-[a-z0-9]+)*", slug) is not None


def _owned_refs(entity_id: str, refs_json: str, dataset: str) -> list[dict[str, Any]]:
    try:
        refs = json.loads(refs_json)
    except (ValueError, TypeError):
        return []
    if isinstance(refs, list) and all(
        isinstance(ref, dict) and ref.get("dataset") == dataset and ref.get("table") == "mod_guide"
        and ref.get("record_ids") == [entity_id]
        for ref in refs
    ):
        return refs
    return []


# Only the public citation check requires a matching release registration.
# Keep the language reader independent of whether a document may be published.
_REGISTERED = """
    AND e.verification_status = 'reviewed'
    AND (SELECT count(*) FROM main.chunk_entities AS bound
         WHERE bound.build_id = e.build_id AND bound.entity_id = e.entity_id) = 2
    AND NOT EXISTS (SELECT 1 FROM main.facts AS f WHERE f.build_id = e.build_id AND f.entity_id = e.entity_id)
    AND NOT EXISTS (SELECT 1 FROM main.acquisitions AS a WHERE a.build_id = e.build_id AND a.entity_id = e.entity_id)
    AND NOT EXISTS (
        SELECT 1 FROM json_each(CASE WHEN json_valid(e.source_refs_json) THEN e.source_refs_json ELSE '[]' END) AS r
        WHERE r.type <> 'object' OR NOT EXISTS (
            SELECT 1 FROM main.sources AS s
            WHERE s.build_id = e.build_id AND s.source_id = json_extract(r.value, '$.source_id')
              AND s.path = json_extract(r.value, '$.path') AND s.revision = json_extract(r.value, '$.revision')
              AND s.table_name = 'mod_guide' AND s.url = json_extract(r.value, '$.url')
              AND s.record_ids_json = json_extract(r.value, '$.record_ids')
              AND s.dataset = ? AND s.game_version = ? AND s.file = json_extract(r.value, '$.file')
              AND s.license = json_extract(r.value, '$.license')
              AND s.kind = json_extract(r.value, '$.kind') AND s.captured_at IS json_extract(r.value, '$.captured_at')
              AND s.usage_restrictions = json_extract(r.value, '$.usage_restrictions')
        )
    )
"""


def _verified_chunks(
    db: sqlite3.Connection, build_id: str, dataset: str, entity_ids: Sequence[str],
    *, release: str | None = None,
) -> Iterator[tuple[sqlite3.Row, list[dict[str, Any]], list[dict[str, Any]]]]:
    if not entity_ids:
        return
    placeholders = ",".join("?" for _ in entity_ids)
    registration = (dataset, release) if release else ()
    rows = db.execute(f"""
        SELECT ce.entity_id, c.chunk_id, c.evidence_id, c.language, c.title, c.text, c.content_hash,
               c.document_ids_json, c.entity_ids_json, c.sources_json, e.source_refs_json,
               e.entity_type, e.name_zh, e.name_en {", e.description" if release else ""}
        FROM main.chunk_entities AS ce
        JOIN main.chunks AS c ON c.build_id = ce.build_id AND c.chunk_id = ce.chunk_id
        JOIN main.entities AS e ON e.build_id = ce.build_id AND e.entity_id = ce.entity_id
        WHERE ce.build_id = ? AND ce.entity_id IN ({placeholders}) AND ce.method = 'direct'
          AND ce.matched_value = c.title AND e.subcategory = 'mod_guide'
          AND c.rule_version = 'mod-guide-v1' AND c.language IN ('zh-CN', 'en')
          AND c.content_type = 'item_description' AND c.evidence_strength = 'direct'
          AND NOT EXISTS (
              SELECT 1 FROM main.chunk_entities other
              WHERE other.build_id = ce.build_id AND other.chunk_id = ce.chunk_id AND other.entity_id <> ce.entity_id
          )
          {_REGISTERED if release else ""}
    """, (build_id, *entity_ids, *registration)).fetchall()
    counts = Counter((row["entity_id"], row["language"]) for row in rows)
    for row in rows:
        entity_id, lang = row["entity_id"], row["language"]
        if counts[entity_id, lang] != 1:
            continue
        title = row["name_en" if lang == "en" else "name_zh"]
        text = row["text"]
        sources = _owned_refs(entity_id, row["sources_json"], dataset)
        refs = _owned_refs(entity_id, row["source_refs_json"], dataset)
        if (not _guide_entity(entity_id, row["entity_type"], dataset) or not sources or not refs
                or not title or title != row["title"] or not isinstance(text, str)
                or not text.startswith(title + "\n\n")):
            continue
        # The guide writer includes the language-specific document ID in the
        # content hash, so changing a language column alone cannot rebind text.
        document = f"{dataset}:entry:{entity_id}:{lang}"
        digest = sha256(f"{document}|{text}".encode("utf-8")).hexdigest()
        try:
            if (json.loads(row["document_ids_json"]) != [document]
                    or json.loads(row["entity_ids_json"]) != [entity_id]
                    or row["content_hash"] != "sha256:" + digest
                    or row["chunk_id"] != "chunk:" + digest[:32]
                    or row["evidence_id"] != "evidence:" + digest[:32]):
                continue
        except (ValueError, TypeError):
            continue
        fields = ("dataset", "file", "license", "record_ids", "repository_url", "revision", "table", "url")
        if sources != [{key: ref.get(key) for key in fields} for ref in refs]:
            continue
        yield row, sources, refs


def guide_evidence_languages(
    db: sqlite3.Connection, build_id: str, dataset: str, entity_id: str,
    evidence: Sequence[Mapping[str, Any]],
) -> tuple[str, ...]:
    """Bind projected guide evidence to its original language in one article-scoped read."""
    result = ["unknown"] * len(evidence)
    for row, sources, _ in _verified_chunks(db, build_id, dataset, (entity_id,)):
        for index, item in enumerate(evidence):
            if (item.get("evidence_type") == "chunk" and item.get("entity_id") == entity_id
                    and item.get("chunk_id") == row["chunk_id"] and item.get("evidence_id") == row["evidence_id"]
                    and item.get("text") == row["text"] and item.get("source_refs") == sources):
                result[index] = "en" if row["language"] == "en" else "zh"
    return tuple(result)


@dataclass(frozen=True, slots=True)
class GuideArticle:
    """Bound guide texts for checking a citation, before public display restrictions."""

    entity_id: str
    entity_type: str
    name_zh: str
    name_en: str
    description: str
    english: str
    source_refs: list[dict[str, Any]]


def guide_articles(
    db: sqlite3.Connection, build_id: str, dataset: str, release: str, entity_ids: Sequence[str],
) -> dict[str, GuideArticle]:
    """A guide has exactly one direct document per language, both owned by this entry."""
    if not release:
        return {}
    chinese = set()
    english = {}
    for row, _, refs in _verified_chunks(db, build_id, dataset, entity_ids, release=release):
        eid = row["entity_id"]
        if row["language"] == "zh-CN":
            if row["description"] and row["text"] == row["name_zh"] + "\n\n" + row["description"]:
                chinese.add(eid)
        elif row["text"].partition("\n\n")[2].strip():
            english[eid] = GuideArticle(
                eid, row["entity_type"], row["name_zh"], row["name_en"], row["description"], row["text"], refs,
            )
    return {eid: article for eid, article in english.items() if eid in chinese}


_QUERY = """
    SELECT l.source_id, l.target_id, l.kind, l.evidence_id,
           l.evidence_zh, l.evidence_en, l.qualifier_zh, l.qualifier_en,
           s.name_zh, s.name_en, s.entity_type, t.name_zh, t.name_en, t.entity_type,
           s.source_refs_json, t.source_refs_json, c.sources_json,
           CASE WHEN l.evidence_id = l.source_id THEN s.description ELSE t.description END,
           c.text
    FROM main.guide_links AS l
    JOIN main.entities AS s ON s.build_id = l.build_id AND s.entity_id = l.source_id
    JOIN main.entities AS t ON t.build_id = l.build_id AND t.entity_id = l.target_id
    JOIN main.chunk_entities AS ce ON ce.build_id = l.build_id AND ce.entity_id = l.evidence_id
    JOIN main.chunks AS c ON c.build_id = ce.build_id AND c.chunk_id = ce.chunk_id
    WHERE l.build_id = ? AND s.subcategory = 'mod_guide' AND t.subcategory = 'mod_guide'
      AND l.source_id <> l.target_id AND l.evidence_id IN (l.source_id, l.target_id)
      AND ce.method = 'direct' AND c.language = 'en' AND c.rule_version = 'mod-guide-v1'
    ORDER BY l.source_id, l.kind, l.target_id, l.evidence_id
"""


def _verified(row: sqlite3.Row, dataset: str) -> GuideLink | None:
    *values, source_refs, target_refs, chunk_refs, zh, text = row
    link = GuideLink(*values)
    if not guide_link_types(link.kind, link.source_type, link.target_type):
        return None
    if link.kind == "crafting_ingredient" and link.evidence_id != link.source_id:
        return None
    if not (_guide_entity(link.source_id, link.source_type, dataset)
            and _guide_entity(link.target_id, link.target_type, dataset)):
        return None
    if not (_owned_refs(link.source_id, source_refs, dataset) and _owned_refs(link.target_id, target_refs, dataset)
            and _owned_refs(link.evidence_id, chunk_refs, dataset)):
        return None
    if not all(guide_link_text(s) for s in (
        link.source_name_zh, link.source_name_en, link.target_name_zh, link.target_name_en,
    )):
        return None
    if link.qualifier_zh is not None or link.qualifier_en is not None:
        if not (guide_link_text(link.qualifier_zh) and guide_link_text(link.qualifier_en)):
            return None
    title = link.source_name_en if link.evidence_id == link.source_id else link.target_name_en
    if not isinstance(text, str) or not text.startswith(title + "\n\n"):
        return None
    if not guide_link_evidence(link.evidence_zh, link.evidence_en, zh, text[len(title) + 2:],
                               recipe=link.kind == "crafting_ingredient"):
        return None
    return link


def _complete_recipes(db: sqlite3.Connection, build_id: str, rows: list[GuideLink]) -> tuple[GuideLink, ...]:
    grouped: dict[str, list[GuideLink]] = defaultdict(list)
    for row in rows:
        if row.kind == "crafting_ingredient":
            grouped[row.source_id].append(row)
    if not grouped:
        return tuple(dict.fromkeys(rows))
    # Count before joins so an orphan, wrong owner, or invalid witness cannot
    # leave a smaller, apparently valid set of ingredients on either endpoint.
    counts = dict(db.execute(
        "SELECT source_id, count(*) FROM main.guide_links "
        "WHERE build_id = ? AND kind = 'crafting_ingredient' GROUP BY source_id", (build_id,),
    ))
    recipes: dict[str, tuple[GuideLink, ...]] = {}
    for source, links in grouped.items():
        if counts.get(source) != len(links):
            continue
        first = links[0]
        ingredients = [
            GuideIngredient(link.target_id, link.target_name_zh, link.target_name_en,
                            link.evidence_zh, link.evidence_en, link.qualifier_zh, link.qualifier_en)
            for link in links
        ]
        try:
            quantities = guide_recipe(first.source_name_zh, first.source_name_en, ingredients)
        except ValueError:
            continue
        targets = {link.target_id: link for link in links}
        recipes[source] = tuple(replace(targets[key], recipe=amounts) for key, amounts in quantities.items())
    ordered = []
    for row in rows:
        if row.kind == "crafting_ingredient":
            ordered.extend(recipes.pop(row.source_id, ()))
        else:
            ordered.append(row)
    return tuple(dict.fromkeys(ordered))


@dataclass(frozen=True, slots=True)
class GuideLinkIndex:
    links: tuple[GuideLink, ...]
    by_entity: dict[str, tuple[GuideLink, ...]]

    @classmethod
    def load(cls, db: sqlite3.Connection, build_id: str, dataset: str) -> GuideLinkIndex:
        # An attached baseline or a temporary view must never supply a guide link.
        tables = db.execute(
            "SELECT count(*) FROM main.sqlite_master WHERE type = 'table' "
            "AND name IN ('guide_links', 'entities', 'chunk_entities', 'chunks')"
        ).fetchone()[0]
        if tables != 4:
            return cls((), {})
        try:
            rows = db.execute(_QUERY, (build_id,))
        except sqlite3.OperationalError as error:
            if str(error).startswith("no such column:"):
                return cls((), {})
            raise
        links = _complete_recipes(db, build_id, [link for row in rows if (link := _verified(row, dataset))])
        groups: dict[str, list[GuideLink]] = defaultdict(list)
        for link in links:
            groups[link.source_id].append(link)
            groups[link.target_id].append(link)
        return cls(links, {key: tuple(items) for key, items in groups.items()})
