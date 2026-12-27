"""Private provenance ledger. Only direct references become withdrawal dependencies."""
from __future__ import annotations

from collections import Counter
from collections.abc import Iterable
from hashlib import sha256
import json
from pathlib import Path
import re
import sqlite3
from typing import Any

from elden_rag.evaluation.atlas_release import read_object
from elden_rag.storage import DetailReadOnlyRepository, ReadOnlyRepository
from elden_rag.storage.overlay import expand_source_refs_list


def token(*parts: Any) -> str:
    """Opaque local join keys, independent of the full release digests."""
    raw = json.dumps(parts, sort_keys=True, separators=(",", ":"), ensure_ascii=False)
    return sha256(raw.encode()).hexdigest()[:32]


def revision(value: str | None) -> str | None:
    if not value:
        return None
    if re.fullmatch(r"(?:sha256:)?[a-f0-9]{64}|[a-f0-9]{40}|\d{4}-\d\d-\d\d|\d+(?:\.\d+){1,4}", value):
        return value
    return "opaque:" + token(value)


def _license(value: str | None) -> str:
    if value in {"MIT", "local-only", "project-authored", "GPL-3.0-only",
                 "LicenseRef-er-save-manager-source-available"}:
        return value
    return "opaque:" + token(value) if value else "unknown"


def policies(config: Path) -> dict[str, dict]:
    """Record configured restrictions, never grant rights based on a license name."""
    result = {}
    for name, row in read_object(config / "p0_sources.json")["sources"].items():
        if name in {"local_game_zh_text", "local_game_en_text", "local_regulation", "er_archipelago_locations"}:
            result[name] = dict(revision=revision(row["revision"]), license=_license(row["license"]),
                                policy="personal_local_rag_only")
    arch = read_object(config / "github_p0_sources.json")["sources"]["er_archipelago"]
    result["p10_archipelago_vanilla_tables"] = dict(
        revision=revision(arch["revision"]), license=_license(arch["license"]), policy="derived_locations_local_only",
    )
    quest = read_object(config / "quest_sources.json")
    for group in ("import_sources", "reference_only_sources"):
        for name, row in quest[group].items():
            if name not in {"questpath_lang", "er_quest_tracker", "saveforge", "er_save_manager"}:
                continue
            policy = "import_forbidden" if group == "reference_only_sources" else "unknown"
            if group == "import_sources" and row["import_policy"] == "allow_transformed_fields":
                policy = "configured_fields_only"
            permissions = row.get("field_permissions", {})
            result[name] = dict(revision=revision(row["revision"]), license=_license(row["license"]["spdx"]),
                                policy=policy, allowed_fields=len(permissions.get("allow", [])),
                                excluded_fields=len(permissions.get("deny", [])))
    return result


_KNOWN = {
    "elden-ring-msg", "eldenring-local-game", "eldenring-local-game-en", "eldenring-api",
    "local_original_game_geography", "vanilla_verified_marker", "original_game_dialogue", "original_game_lore",
    "project_reviewed_biography", "p0_entity_overrides", "p9_full_mapping", "p10_local_original_game",
    "detail_recipes", "detail_recipe_edges", "convergence_regulation", "convergence", "the-hollow-throne",
    "questpath_lang_en", "questpath_lang_zh_cn", "guide_text", "guide_image", "game_image", "image_mapping",
}


def create_ledger(db: sqlite3.Connection) -> None:
    db.executescript("""
        CREATE TABLE library (
            dataset TEXT PRIMARY KEY, version TEXT, rag_build TEXT, detail_build TEXT,
            source_manifest_purpose TEXT, declared_text_uses TEXT
        ) WITHOUT ROWID;
        CREATE TABLE source (
            dataset TEXT, source_key TEXT, family TEXT, origin_key TEXT, revision TEXT,
            policy TEXT, PRIMARY KEY(dataset, source_key)
        ) WITHOUT ROWID;
        CREATE TABLE dependency (
            dataset TEXT, source_key TEXT, product TEXT, record_key TEXT, article_id TEXT,
            visibility TEXT, license TEXT, restriction_key TEXT, basis TEXT, reference_key TEXT
        );
        CREATE VIEW observations AS
            SELECT s.dataset, l.version, s.source_key, s.family, s.revision, s.policy,
                   CASE WHEN s.family='guide_text' THEN l.source_manifest_purpose END manifest_purpose,
                   CASE WHEN s.family='guide_text' THEN l.declared_text_uses END declared_text_uses,
                   nullif(d.article_id,'') article_id, d.product, d.record_key,
                   d.visibility, d.license, d.restriction_key, d.basis, d.reference_key
            FROM source s JOIN dependency d USING(dataset, source_key) LEFT JOIN library l USING(dataset);
        CREATE VIEW withdrawal_impact AS
            SELECT * FROM observations WHERE basis != 'registration_only';
        CREATE VIEW source_inventory AS
            SELECT dataset, version, source_key, family, revision, policy, product, visibility, license, basis,
                   manifest_purpose, declared_text_uses, restriction_key,
                   CASE WHEN policy IN ('personal_local_rag_only','derived_locations_local_only')
                        THEN 'personal_local_only' WHEN policy='import_forbidden' THEN 'forbidden'
                        ELSE 'unknown' END index_use,
                   CASE WHEN policy='import_forbidden' THEN 'forbidden'
                        WHEN policy IN ('personal_local_rag_only','derived_locations_local_only',
                                        'local_geography_only') OR visibility IN ('local_only','not_releasable')
                             OR license='local-only' OR restriction_key IN ('local-only','local-full') THEN 'restricted'
                        WHEN manifest_purpose='evaluation' THEN 'evaluation_only'
                        WHEN policy='configured_fields_only' THEN 'check_field_and_attribution'
                        ELSE 'unverified' END public_display,
                   'not_assessed' redistribution,
                   count(DISTINCT record_key) records, count(DISTINCT article_id) articles
            FROM observations
            GROUP BY dataset, source_key, product, visibility, license, basis, restriction_key;
    """)


class SourceIndex:
    """A key identifies one origin and revision. An article link requires a real member join."""

    def __init__(self, db: sqlite3.Connection, dataset: str, members: dict[str, str], rules: dict[str, dict]):
        self.db = db
        self.dataset = dataset
        self.members = members
        self.rules = rules
        self.seen: set[str] = set()
        self.sources: Counter[str] = Counter()
        self.scope: Counter[str] = Counter()
        self.missing: Counter[str] = Counter()
        self.unbound: Counter[str] = Counter()
        self.totals: Counter[str] = Counter()

    def _source(self, ref: dict, kind: str | None) -> str | None:
        sid = ref.get("source_id") or ref.get("dataset")
        if not (sid or ref.get("url")):
            return None
        if kind:
            family, origin = kind, ref.get("url") or sid
        elif self.dataset.endswith("-guide") and ref.get("url"):
            family, origin = "guide_text", ref["url"]
        else:
            family = sid if sid in _KNOWN or sid in self.rules else "other"
            if family == "other" and (ref.get("dataset") == self.dataset or
                                      (sid or "").startswith(self.dataset + ":")):
                family = self.dataset
            origin = sid or ref["url"]
        version = revision(ref.get("revision"))
        # Unregistered local identifiers in two datasets do not establish a shared source.
        origin_key = token(self.dataset if family == "other" else family, origin)
        key = token(origin_key, version)
        if key not in self.seen:
            policy = "unknown"
            rule = self.rules.get("questpath_lang" if family.startswith("questpath_lang_") else family)
            if rule:
                policy = rule["policy"]
                if policy != "import_forbidden" and (not version or version != rule["revision"]):
                    policy = "revision_not_matched"
            elif family in {"local_original_game_geography", "vanilla_verified_marker"}:
                policy = "local_geography_only"
            self.db.execute("INSERT INTO source VALUES (?,?,?,?,?,?)",
                            (self.dataset, key, family, origin_key, version, policy))
            self.seen.add(key)
            self.sources[family] += 1
            self.scope[policy] += 1
        return key

    def trace(self, product: str, record_key: str, members: Iterable[str], refs: Iterable[dict],
              visibility: str = "unknown", *, kind: str | None = None) -> int:
        if visibility not in {"public_only", "local_only", "unknown", "not_releasable", "flagged_releasable"}:
            visibility = "unknown"
        self.totals[product] += 1
        articles = {self.members[eid] for eid in members if eid in self.members}
        if not articles:
            self.unbound[product] += 1
        evidence = set()
        for ref in refs:
            if key := self._source(ref, kind):
                restriction = ref.get("usage_restrictions") or None
                if restriction and restriction not in {"local-only", "local-full"}:
                    restriction = "opaque:" + token(restriction)
                evidence.add((key, _license(ref.get("license")), restriction, token(ref)))
        if not evidence:
            self.missing[product] += 1
            return 0
        basis = {"guide_method": "card_context", "guide_link": "evidence_card_context",
                 "source_registry": "registration_only", "geography": "section_context"}.get(product, "direct")
        self.db.executemany("INSERT INTO dependency VALUES (?,?,?,?,?,?,?,?,?,?)", (
            (self.dataset, key, product, record_key, article, visibility, license_id, restriction, basis, reference)
            for key, license_id, restriction, reference in evidence for article in (articles or {""})
        ))
        return len({row[0] for row in evidence})

    def summary(self) -> dict[str, Any]:
        return dict(origins_by_revision=len(self.seen), families=dict(self.sources), policies=dict(self.scope),
                    observed_rows=dict(self.totals), rows_without_source=dict(self.missing),
                    rows_without_catalog_endpoint=dict(self.unbound))


def _refs(repo: ReadOnlyRepository, raw: str) -> list[dict]:
    refs = json.loads(raw) if raw else []
    if refs and "i" in refs[0]:
        if not repo._overlay_source_defaults:
            raise ValueError("missing_overlay_sources")
        return expand_source_refs_list(refs, repo._overlay_source_defaults)
    return refs or []


_CITATIONS = {
    "entities": ("entity_id", "entity_id"),
    "facts": ("fact_id", "entity_id"),
    "stats": ("stat_id", "entity_id"),
    "detail_records": ("detail_record_id", "entity_id"),
    "relations": ("relationship_id", "source_entity_id,target_entity_id"),
    "weapon_skill_relations": ("relation_id", "weapon_entity_id,skill_entity_id"),
    "creature_drop_relations": ("relation_id", "creature_entity_id,item_entity_id"),
    "recipes": ("recipe_id", "output_entity_id,unlock_entity_id"),
    "recipe_ingredients": ("relation_id", "source_entity_id,target_entity_id"),
    "character_relation_reviews": ("relationship_id", "source_entity_id,target_entity_id"),
}
_QUEST_FIELDS = {
    "name_zh", "name_en", "character_names", "character_entity_ids", "scope", "display_order",
    "script_verification_status", "title_zh", "title_en", "recap_zh", "recap_en", "next_zh", "next_en",
    "hint_zh", "hint_en", "warning_zh", "warning_en", "location_names", "location_entity_ids",
    "rewards", "conditions", "state_changes", "from_stage_id", "transition_type", "to_stage_id", "condition_ids",
}


def trace_records(index: SourceIndex, detail: DetailReadOnlyRepository, rag: ReadOnlyRepository) -> None:
    db = detail._connection
    for row in db.execute("""
            SELECT source_key, source_id, dataset, revision, license, usage_restrictions, url
            FROM sources WHERE build_id=?""", (detail.build_id,)):
        index.trace("source_registry", token("source", row[0]), (), [dict(row)])
    for table, (identifier, endpoints) in _CITATIONS.items():
        columns = {x[1] for x in db.execute(f"PRAGMA table_info({table})")}
        visibility = "visibility" if "visibility" in columns else "NULL"
        for row in db.execute(
            f"SELECT {identifier},source_refs_json,{visibility},{endpoints} FROM {table} WHERE build_id=?",
            (detail.build_id,),
        ):
            index.trace(table, token(table, row[0]), row[3:], _refs(detail, row[1]), row[2])
    for table, identifier in (("questlines", "quest_id"), ("quest_stages", "stage_id"),
                              ("quest_transitions", "transition_id")):
        for row in db.execute(
            f"SELECT {identifier},source_refs_json,visibility,field_evidence_json FROM {table} WHERE build_id=?",
            (detail.build_id,),
        ):
            # Stages are separate evidence targets. A mention is not an article dependency.
            index.trace(table, token(table, row[0]), (), _refs(detail, row[1]), row[2])
            for evidence in json.loads(row[3]) or []:
                field = evidence.get("field_path")
                label = field if field in _QUEST_FIELDS else "other"
                index.trace(f"{table}.{label}", token(table, row[0], field), (), evidence.get("source_refs") or [],
                            row[2])
    for row in rag._connection.execute("""
            SELECT chunk_id,entity_ids_json,sources_json,publicly_releasable
            FROM chunks WHERE build_id=?""", (rag.build_id,)):
        index.trace("rag_chunk", token("rag_chunk", row[0]), json.loads(row[1]) or [], _refs(rag, row[2]),
                    "flagged_releasable" if row[3] else "not_releasable")
