"""Build-bound editorial links, independent of game skill bindings."""

from __future__ import annotations

from collections import defaultdict
from dataclasses import dataclass
import json
import re
import sqlite3

from elden_rag.domain.guide import (
    GuideLinkKind,
    guide_id,
    guide_link_evidence,
    guide_link_text,
    guide_link_types,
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


def _owned(entity_id: str, refs_json: str, dataset: str) -> bool:
    try:
        refs = json.loads(refs_json)
    except (ValueError, TypeError):
        return False
    return isinstance(refs, list) and bool(refs) and all(
        isinstance(ref, dict) and ref.get("dataset") == dataset and ref.get("table") == "mod_guide"
        and ref.get("record_ids") == [entity_id]
        for ref in refs
    )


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
    if not (_guide_entity(link.source_id, link.source_type, dataset)
            and _guide_entity(link.target_id, link.target_type, dataset)):
        return None
    if not (_owned(link.source_id, source_refs, dataset) and _owned(link.target_id, target_refs, dataset)
            and _owned(link.evidence_id, chunk_refs, dataset)):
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
    if not guide_link_evidence(link.evidence_zh, link.evidence_en, zh, text[len(title) + 2:]):
        return None
    return link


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
        links = tuple(dict.fromkeys(link for row in rows if (link := _verified(row, dataset))))
        groups: dict[str, list[GuideLink]] = defaultdict(list)
        for link in links:
            groups[link.source_id].append(link)
            groups[link.target_id].append(link)
        return cls(links, {key: tuple(items) for key, items in groups.items()})
