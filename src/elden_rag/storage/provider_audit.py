"""Private, offline inputs for reviewing missing vanilla acquisition owners."""
from __future__ import annotations

from dataclasses import dataclass
import hashlib
import json
from typing import Callable

from elden_rag.domain.p0 import SourceRef
from elden_rag.storage import DetailReadOnlyRepository, ReadOnlyRepository
from elden_rag.storage.map_routes import acquisition_evidence
from elden_rag.storage.provided_items import _sources, vanilla_provided_items_available


def digest(value: object) -> str:
    data = json.dumps(value, ensure_ascii=False, allow_nan=False, sort_keys=True, separators=(",", ":"))
    return hashlib.sha256(data.encode("utf-8")).hexdigest()


def pinned_manifest(detail: DetailReadOnlyRepository, rag: ReadOnlyRepository, pins: dict) -> dict:
    if not vanilla_provided_items_available(detail):
        raise ValueError("vanilla local detail required")
    for repo, role in ((detail, "detail"), (rag, "rag")):
        if repo.verified_database_identity is None or [repo.build_id, repo.manifest["database_sha256"]] != pins[role]:
            raise ValueError("unverified release pair")
    raw, = detail._ro_conn().execute(
        "SELECT manifest_json FROM build_manifest WHERE build_id=?", (detail.build_id,)
    ).fetchone()
    manifest = json.loads(raw)
    baseline = manifest["rag_baseline"]
    if (manifest["build_id"] != detail.build_id or manifest["options"] != detail.manifest["options"]
            or [baseline["build_id"], baseline["database_sha256"]] != pins["rag"]):
        raise ValueError("detail baseline mismatch")
    return manifest


@dataclass(frozen=True)
class ReviewData:
    acquisitions: dict[str, dict]
    articles: dict[str, str]
    actors: dict[str, tuple[str, str]]
    variants: dict[tuple[str, str], set[tuple[str, str, str, str]]]
    unregistered: dict[str, list[str]]

    def entry(self, row: dict, *gaps: str) -> dict:
        key = row["acquisition_id"]
        missing = list(gaps)
        if key in self.unregistered:
            missing.append("source_registration")
        if row["entity_id"] not in self.articles:
            missing.append("visible_item")
        return {
            "acquisition_id": key, "method": row["acquisition_type"],
            "member_id": row["entity_id"], "article_id": self.articles.get(row["entity_id"]),
            "source_record_id": row["source_record_id"], "local_param_row_id": row["local_param_row_id"],
            "source_flag_id": row["source_flag_id"], "acquisition_sha256": digest(row),
            "unregistered_source_ids": self.unregistered.get(key, []),
            "provider_id": None, "status": "needs_review", "missing_evidence": missing,
        }


def read_review_data(repo: DetailReadOnlyRepository, article_for_member: Callable[[str], str | None],
                     *, regulation: str, game: str, revision: str, snapshot_sha: str) -> ReviewData:
    """Keep the raw denominator, including invisible members and incomplete source registration."""
    db, build = repo._ro_conn(), repo.build_id
    registered = _sources(db, build)
    acquisitions, unregistered = {}, {}
    for raw in db.execute("""
        SELECT * FROM acquisitions WHERE build_id=?
          AND acquisition_type IN ('merchant','boss_reward','remembrance_exchange')
          ORDER BY acquisition_type,acquisition_id
    """, (build,)):
        row = repo._decode_row("acquisitions", raw)
        key = row["acquisition_id"]
        if key in acquisitions or row["source_entity_id"] or not acquisition_evidence(row):
            raise ValueError("acquisition scope changed")
        refs = [SourceRef.model_validate(ref) for ref in row["source_refs"]]
        if any(ref.source_id == "local_original_game" and ref.revision != "sha256:" + snapshot_sha
               for ref in refs):
            raise ValueError("game snapshot mismatch")
        if {(ref.game_version, ref.revision) for ref in refs if ref.source_id == "local_regulation"} != {
            (game, "sha256:" + regulation)
        } or any(ref.revision != revision for ref in refs if ref.source_id in (
            "p10_archipelago_vanilla_tables", "er_archipelago_locations"
        )):
            raise ValueError("acquisition revision mismatch")
        missing = sorted({ref.source_id for ref in refs if ref not in registered})
        if missing:
            unregistered[key] = missing
        acquisitions[key] = row

    articles, actors = {}, {}
    for member, kind, role in db.execute("""
        SELECT e.entity_id,e.entity_type,c.classification FROM entities e
        LEFT JOIN character_directory_reviews c ON c.build_id=e.build_id AND c.entity_id=e.entity_id
        WHERE e.build_id=? ORDER BY e.entity_id
    """, (build,)):
        if article := article_for_member(member):
            articles[member] = article
        if kind in ("character", "npc", "creature", "boss"):
            actors[member] = (kind, role)

    version = repo.manifest["options"]["detail_game_version"]
    variants = {}
    for member, kind, computed in db.execute("""
        SELECT entity_id,detail_kind,computed_json FROM detail_records
        WHERE build_id=? AND game_version=? AND detail_kind IN ('creature','boss')
          AND context='pve' AND visibility='local_only'
    """, (build, version)):
        if actors[member][0] != kind:
            raise ValueError("variant kind mismatch")
        for variant in json.loads(computed)["enemy"]["rows"]:
            variant_key = (member, variant["variant_id"])
            if variant_key in variants:
                raise ValueError("ambiguous variant")
            variants[variant_key] = {
                (r["source_id"], r["table"], r["record_id"], r["revision"])
                for r in variant["source_refs"] if r["game_version"] == version
            }
    if not acquisitions or not variants:
        raise ValueError("missing review inputs")
    return ReviewData(acquisitions, articles, actors, variants, unregistered)
