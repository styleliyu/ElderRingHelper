"""Narrow reads for an already authorised, immutable game detail projection."""
from __future__ import annotations

from collections import defaultdict
from collections.abc import Iterator
from functools import lru_cache
import json

from elden_rag.domain.text_sources import native_text_prefix
from elden_rag.storage.detail_repository import DetailReadOnlyRepository

_table_prefix = lru_cache(maxsize=64)(native_text_prefix)


def chapter_rows(repo: DetailReadOnlyRepository) -> Iterator[tuple[str, str, str]]:
    """Same local rows as enrichments_for_entity, without loading unrelated chapters."""
    if repo.public_only or repo.is_mod_guide or not repo._table_exists("entry_enrichments"):
        return
    yield from repo._ro_conn().execute("""
        SELECT entity_id, kind, section_json FROM entry_enrichments
        WHERE build_id=? AND visibility='local_only' AND kind IN ('biography', 'mechanic')
        ORDER BY entity_id, kind
    """, (repo.build_id,))


def guide_lines(repo: DetailReadOnlyRepository) -> dict[str, set[str]]:
    """The overview removes acquisition guide lines before displaying prose."""
    result: dict[str, set[str]] = defaultdict(set)
    for key, encoded in repo._ro_conn().execute(
        "SELECT entity_id, requirements_json FROM acquisitions "
        "WHERE build_id=? AND acquisition_type='author_guide'", (repo.build_id,),
    ):
        for condition in json.loads(encoded):
            if isinstance(condition, dict) and isinstance(line := condition.get("summary_zh"), str):
                result[key].add(line)
    return result


def english_descriptions(repo: DetailReadOnlyRepository, owners: set[str]) -> dict[str, str]:
    """Only take a unique English item description that the article itself owns.

    Raw search text also contains aliases, indirect name hits and other members'
    prose. None of those identifies the description rendered by this article.
    """
    db = repo._ro_conn()
    if not db.execute(
        "SELECT 1 FROM chunks WHERE build_id=? AND language='en' AND content_type='item_description' LIMIT 1",
        (repo.build_id,),
    ).fetchone():
        return {}
    # SearchService.get_entity projects at most 100 chunks. Do not assume that
    # a particular row survived a cut, or pick one of several competing texts.
    truncated = {row[0] for row in db.execute(
        "SELECT entity_id FROM chunk_entities WHERE build_id=? GROUP BY entity_id HAVING count(*)>100",
        (repo.build_id,),
    )}
    # Drive the join from the language index, not every entity's search hits.
    rows = db.execute("""
        SELECT ce.entity_id, c.text, c.sources_json, c.entity_ids_json, c.evidence_id
        FROM chunks c CROSS JOIN chunk_entities ce ON c.build_id=ce.build_id AND c.chunk_id=ce.chunk_id
        WHERE c.build_id=? AND c.language='en' AND c.content_type='item_description'
          AND ce.method IN ('explicit_entry_owner','reviewed_document_anchor')
        GROUP BY ce.entity_id HAVING count(*)=1
    """, (repo.build_id,))
    result = {}
    for owner, text, refs, linked, evidence_id in rows:
        if owner not in owners or owner in truncated or not evidence_id or not text:
            continue
        linked_ids = json.loads(linked)
        if not isinstance(linked_ids, list) or owner not in linked_ids:
            continue
        sources = json.loads(refs)
        if isinstance(sources, list) and sources and all(_owns_native_text(source, owner) for source in sources):
            result[owner] = text
    return result


def _owns_native_text(source: object, owner: str) -> bool:
    if not isinstance(source, dict) or not isinstance(source.get("table"), str):
        return False
    prefix = _table_prefix(source["table"])
    records = source.get("record_ids")
    return bool(
        prefix and isinstance(records, list) and len(records) == 1
        and str(records[0]).isdigit() and owner == f"er:{prefix}:{records[0]}"
    )
