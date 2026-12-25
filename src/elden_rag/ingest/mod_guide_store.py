"""Project a reviewed guide with two sourced texts per entry and no game baseline."""
from __future__ import annotations

from collections import Counter
from hashlib import sha256
from pathlib import Path
import sqlite3
from typing import Any

from elden_rag.domain.dataset import Evidence
from elden_rag.domain.guide import GUIDE_LINK_KINDS
from elden_rag.ingest.knowledge import Writer, encode
from elden_rag.ingest.mod_guide import Guide, GuideManifest, GuideSource, normalized


def _proof(spec: GuideManifest, link: GuideSource) -> Evidence:
    owner = spec.release.identity
    proof = Evidence(owner=owner, source=link.url, revision=link.revision, locator=link.locator,
                     license=spec.license, uses=spec.uses, reviewed=spec.reviewed)
    proof.require(owner)
    proof.require(owner, "display")
    return proof


def _runtime_ref(spec: GuideManifest, eid: str, proof: Evidence) -> dict[str, Any]:
    key = sha256(encode(proof.model_dump()).encode()).hexdigest()
    return dict(dataset=spec.dataset, source_id=f"{spec.dataset}:{key}", kind="fact",
                path=proof.source, url=proof.source, repository_url=None, file=key, table="mod_guide",
                record_ids=[eid], revision=proof.revision, captured_at=spec.captured_at.isoformat(),
                license=proof.license, usage_restrictions="local-full", game_version=None)


def guide_link_rows(guide: Guide) -> list[tuple[str | None, ...]]:
    ids = {entry.slug: f"er:{entry.kind}:{guide.manifest.dataset}-{entry.slug}" for entry in guide.rows}
    return [
        (ids[link.from_slug], ids[link.to_slug], link.kind, ids[link.evidence_slug],
         link.evidence_zh, link.evidence_en, link.qualifier_zh, link.qualifier_en)
        for link in guide.links
    ]


def import_guide(db: sqlite3.Connection, guide: Guide) -> tuple[Writer, dict, dict]:
    spec = guide.manifest
    writer = Writer(db, spec.release)
    db.execute("""CREATE TABLE guide_translations(
        release TEXT NOT NULL, entity TEXT NOT NULL, language TEXT NOT NULL, body TEXT NOT NULL,
        PRIMARY KEY(release,entity,language),
        FOREIGN KEY(release,entity) REFERENCES entities
    ) STRICT""")
    snapshot: dict[str, Any] = dict(entities=[], aliases_by_entity={}, guide_texts={},
                                    default_skill_name_by_weapon={}, stats_rows=[], acquisitions=[],
                                    detail_records=[], wsr_rows=[], recipes=[], recipe_ingredients=[],
                                    drops=[], enrichments=[])
    for row in guide.rows:
        eid = f"er:{row.kind}:{spec.dataset}-{row.slug}"
        proofs = [_proof(spec, link) for link in row.sources]
        entity = dict(entity_id=eid, game_id=None, entity_type=row.kind, subcategory="mod_guide",
                      identity_id=eid, form_id=None, identity_primary=1, is_dlc=None,
                      name_zh=row.zh, name_en=row.en, name_zh_normalized=normalized(row.zh),
                      name_en_normalized=normalized(row.en), description=row.summary_zh,
                      verification_status="reviewed")
        writer.entity(dict(entity, source_refs_json=encode([p.model_dump() for p in proofs])))
        db.executemany("INSERT INTO names VALUES(?,?,?,?,?,?)",
                       ((writer.key, eid, "alias", "und", name, normalized(name)) for name in row.aliases))
        db.execute("INSERT INTO guide_translations VALUES(?,?,?,?)", (writer.key, eid, "en", row.summary_en))
        snapshot["entities"].append(dict(entity, source_refs=[_runtime_ref(spec, eid, p) for p in proofs]))
        snapshot["aliases_by_entity"][eid] = [("alias", name) for name in row.aliases]
        snapshot["guide_texts"][eid] = {"zh-CN": row.summary_zh, "en": row.summary_en}
    counts = dict(entities=len(guide.rows), kinds=dict(Counter(r.kind for r in guide.rows)),
                  sources=sum(len(r.sources) for r in guide.rows))
    if guide.links:
        rows = guide_link_rows(guide)
        ddl = Path(__file__).parents[1] / "storage/guide_links.sql"
        db.execute(ddl.read_text(encoding="utf8").format(owner="release", entity="id", kinds=GUIDE_LINK_KINDS))
        db.execute("CREATE INDEX guide_links_by_target ON guide_links(release,target_id,kind,source_id)")
        db.executemany("INSERT INTO guide_links VALUES(?,?,?,?,?,?,?,?,?)",
                       ((writer.key, *row) for row in rows))
        snapshot.update(guide_links=rows, links_sha256=spec.links_sha256)
        counts.update(guide.link_summary)
    return writer, snapshot, counts
