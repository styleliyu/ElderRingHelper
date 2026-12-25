"""Deterministic schema-v2 builder for the typed mechanical detail projection."""

from __future__ import annotations

import hashlib
import json
import os
import shutil
import sqlite3
import tempfile
from collections.abc import Iterable, Mapping
from dataclasses import dataclass, replace
from pathlib import Path
from typing import Any, Literal
import unicodedata

from pydantic import Field

from elden_rag.domain.detail_mechanics import DETAIL_DATABASE_SCHEMA_VERSION
from elden_rag.domain.p0 import SourceRef, StrictModel
from elden_rag.domain.quest_projection import QuestDetailImport, quest_record_visibility
from elden_rag.domain.recipes import Recipe, RecipeEdge
from elden_rag.ingest.character_reviews import CharacterReviewInputError, load_character_reviews
from elden_rag.ingest.entry_enrichment import load_enrichments
from elden_rag.ingest.original_dialogue import read_original_dialogue, read_original_lore
from elden_rag.ingest.detail_mechanics import (
    DetailParamImporter,
)
from elden_rag.ingest.enemies import EnemyParamImporter
from elden_rag.ingest.recipes import RecipeImporter
from elden_rag.ingest.quest_detail import QuestDetailImporter
from elden_rag.ingest.structured_data import StructuredDataImporter
from elden_rag.storage.sqlite_builder import (
    BuildInputError,
    BuildIntegrityError,
    SQLiteBuilder,
    _LoadedAssets,
    _SourceCatalog,
    _artifact_record,
    _canonical,
    _content_input_manifest,
    _file_hash,
    _json,
)


_ROOT = Path(__file__).resolve().parents[3]
_DEFAULT_OUTPUT_ROOT = _ROOT / "artifacts" / "detail-v2"
_DEFAULT_SCHEMA_PATH = Path(__file__).with_name("schema_v2.sql")
_DEFAULT_RECIPES = _ROOT / "data" / "sources" / "detail-structured" / "recipes.jsonl"
_DEFAULT_RECIPE_EDGES = _ROOT / "data" / "sources" / "detail-structured" / "recipe_edges.jsonl"
_DEFAULT_UNLINKED_OUTPUTS = (
    _ROOT / "data" / "sources" / "detail-structured" / "unlinked_recipe_outputs.jsonl"
)
_DEFAULT_RECIPE_SOURCE_MANIFEST = (
    _ROOT / "data" / "sources" / "detail-structured" / "source_manifest.json"
)
DETAIL_QUALITY_SCHEMA_VERSION = "p5-detail-quality-v1"
QUEST_SEARCH_PROJECTION_VERSION = "p4-t2-controlled-v1"


def _quest_search_part(value: Any) -> str:
    return " ".join(unicodedata.normalize("NFKC", str(value or "")).split())


def _quest_search_join(values: Iterable[Any]) -> str:
    return " ".join(
        part
        for value in values
        if (part := _quest_search_part(value))
    )


def _quest_search_source_labels(records: Iterable[Any]) -> tuple[dict[str, str], ...]:
    labels: dict[tuple[str, str, str], dict[str, str]] = {}
    for record in records:
        source_refs = list(getattr(record, "source_refs", ()))
        evidence = list(getattr(record, "field_evidence", ()))
        if hasattr(record, "conditions"):
            evidence.extend(
                item
                for nested in (
                    *getattr(record, "conditions", ()),
                    *getattr(record, "state_changes", ()),
                    *getattr(record, "rewards", ()),
                )
                for item in getattr(nested, "field_evidence", ())
            )
        for item in evidence:
            source_refs.extend(getattr(item, "source_refs", ()))
        for source in source_refs:
            source_id = _quest_search_part(getattr(source, "source_id", ""))
            revision = _quest_search_part(getattr(source, "revision", ""))
            kind = _quest_search_part(getattr(source, "kind", ""))
            if source_id:
                key = (source_id, revision, kind)
                labels[key] = {
                    "source_id": source_id,
                    "revision": revision,
                    "kind": kind,
                }
    return tuple(labels[key] for key in sorted(labels))


def _quest_search_evidence_levels(records: Iterable[Any]) -> tuple[str, ...]:
    levels: set[str] = set()
    for record in records:
        evidence = list(getattr(record, "field_evidence", ()))
        if hasattr(record, "conditions"):
            evidence.extend(
                item
                for nested in (
                    *getattr(record, "conditions", ()),
                    *getattr(record, "state_changes", ()),
                    *getattr(record, "rewards", ()),
                )
                for item in getattr(nested, "field_evidence", ())
            )
        levels.update(
            _quest_search_part(getattr(item, "level", "unknown"))
            for item in evidence
            if _quest_search_part(getattr(item, "level", "unknown"))
        )
    return tuple(sorted(levels))


class DetailDataQualityReport(StrictModel):
    """Deterministic migration-gate evidence for one schema-v2 build."""

    schema_version: Literal["p5-detail-quality-v1"] = DETAIL_QUALITY_SCHEMA_VERSION
    status: Literal["passed"] = "passed"
    build_id: str = Field(pattern=r"^p5-[0-9a-f]{16}$")
    game_version: str = Field(min_length=1)
    counts: dict[str, int]
    table_hashes: dict[str, str] = Field(min_length=1)
    checks: tuple[str, ...] = Field(min_length=1)
    mechanics_goldens: dict[str, Any] = Field(min_length=1)
    crafting: dict[str, int | bool]
    relations: dict[str, int]
    structured_data: dict[str, int] = Field(default_factory=dict)
    quest: dict[str, Any] = Field(default_factory=dict)
    rag_baseline: dict[str, Any]
    public_boundary: dict[str, int]


class DetailSQLiteBuildManifest(StrictModel):
    """Published metadata for one immutable schema-v2 detail build."""

    schema_version: Literal[2] = 2
    build_id: str = Field(pattern=r"^p5-[0-9a-f]{16}$")
    database_path: str = Field(min_length=1)
    database_sha256: str = Field(pattern=r"^[0-9a-f]{64}$")
    manifest_sha256: str = Field(pattern=r"^[0-9a-f]{64}$")
    schema_sql_sha256: str = Field(pattern=r"^[0-9a-f]{64}$")
    quality_report_path: str = Field(min_length=1)
    quality_report_sha256: str = Field(pattern=r"^[0-9a-f]{64}$")
    options: dict[str, Any]
    input_manifest: dict[str, Any]
    detail_input_manifest: dict[str, Any]
    structured_input_manifest: dict[str, Any] | None = None
    recipe_input_manifest: dict[str, Any] | None = None
    quest_input_manifest: dict[str, Any] | None = None
    enemy_input_manifest: dict[str, Any] | None = None
    character_review_input_manifest: dict[str, Any] | None = None
    enrichment_input_manifest: dict[str, Any] | None = None
    source_artifacts: tuple[dict[str, Any], ...]
    counts: dict[str, int]
    table_hashes: dict[str, str] = Field(min_length=1)
    rag_baseline: dict[str, Any]


@dataclass(frozen=True, slots=True)
class DetailSQLiteBuildResult:
    """Paths and metadata returned after a successful v2 publication."""

    build_id: str
    database_path: Path
    build_manifest_path: Path
    quality_report_path: Path
    current_manifest_path: Path
    manifest: DetailSQLiteBuildManifest


class DetailSQLiteBuilder(SQLiteBuilder):
    """Build the existing projection plus allow-listed ``detail_records``.

    The inherited v1 builder remains the default path.  This builder always
    writes a separate schema-v2 directory and therefore cannot replace a v1
    ``current-manifest.json`` by accident.
    """

    def __init__(
        self,
        p0_root: Path | str = _ROOT / "data" / "p0",
        documents_path: Path | str = _ROOT / "data" / "normalized" / "documents.jsonl",
        schema_path: Path | str = _ROOT / "schemas" / "p0.schema.json",
        rag_build_dir: Path | str = _ROOT / "artifacts" / "rag" / "p1-4529453fc01e697b",
        output_root: Path | str | None = None,
        *,
        param_root: Path | str = _ROOT / "data" / "sources" / "eldenring-local-params",
        source_manifest_path: Path | str = _ROOT / "data" / "sources" / "detail-structured" / "source_manifest.json",
        include_pvp: bool = False,
        contexts: tuple[str, ...] = ("shared",),
        verify_param_hash: bool = True,
        include_crafting: bool = False,
        recipes_path: Path | str | None = None,
        recipe_edges_path: Path | str | None = None,
        unlinked_outputs_path: Path | str | None = None,
        recipe_source_manifest_path: Path | str | None = None,
        verify_recipe_hash: bool = True,
        quest_root: Path | str | None = None,
        enemy_source_manifest_path: Path | str | None = None,
        character_audit_root: Path | str | None = None,
        character_classification_path: Path | str | None = None,
        character_relation_path: Path | str | None = None,
        enrichment_path: Path | str | None = None,
        original_dialogue_root: Path | str | None = None,
        original_lore_root: Path | str | None = None,
        schema_sql_path: Path | str | None = None,
        lexical_config_path: Path | str | None = None,
    ) -> None:
        super().__init__(
            p0_root=p0_root,
            documents_path=documents_path,
            schema_path=schema_path,
            rag_build_dir=rag_build_dir,
            output_root=output_root or _DEFAULT_OUTPUT_ROOT,
            include_pvp=include_pvp,
            schema_sql_path=schema_sql_path or _DEFAULT_SCHEMA_PATH,
            lexical_config_path=lexical_config_path,
        )
        self.output_root = Path(output_root).resolve() if output_root else _DEFAULT_OUTPUT_ROOT.resolve()
        self.enrichment_path = Path(enrichment_path).resolve() if enrichment_path else None
        self.original_dialogue_root = Path(original_dialogue_root).resolve() if original_dialogue_root else None
        self.original_lore_root = Path(original_lore_root).resolve() if original_lore_root else None
        self.schema_sql_path = Path(schema_sql_path or _DEFAULT_SCHEMA_PATH).resolve()
        self.detail_importer = DetailParamImporter(
            param_root=param_root,
            source_manifest_path=source_manifest_path,
            contexts=contexts,
            verify_hash=verify_param_hash,
        )
        self.structured_importer = StructuredDataImporter(
            param_root=param_root,
            source_manifest_path=source_manifest_path,
            verify_hash=verify_param_hash,
        )
        self.quest_importer = QuestDetailImporter(quest_root)
        self.enemy_importer = (
            EnemyParamImporter(enemy_source_manifest_path, project_root=_ROOT)
            if enemy_source_manifest_path is not None else None
        )
        review_paths = (character_audit_root, character_classification_path, character_relation_path)
        if any(path is not None for path in review_paths) and not all(
            path is not None for path in review_paths
        ):
            raise ValueError("all three character review inputs must be supplied together")
        self.character_review_paths = (
            tuple(Path(path).resolve() for path in review_paths)
            if all(path is not None for path in review_paths) else None
        )
        self.recipe_importer = None
        if include_crafting or any(
            value is not None
            for value in (
                recipes_path,
                recipe_edges_path,
                unlinked_outputs_path,
                recipe_source_manifest_path,
            )
        ):
            self.recipe_importer = RecipeImporter(
                recipes_path or _DEFAULT_RECIPES,
                recipe_edges_path or _DEFAULT_RECIPE_EDGES,
                unlinked_outputs_path or _DEFAULT_UNLINKED_OUTPUTS,
                recipe_source_manifest_path or _DEFAULT_RECIPE_SOURCE_MANIFEST,
                verify_hash=verify_recipe_hash,
            )

    def build(self) -> DetailSQLiteBuildResult:
        assets = self._load_assets()
        recipe_import = None
        entities = assets.snapshot.entities
        if self.recipe_importer is not None:
            recipe_import = self.recipe_importer.load(entities=entities)
            if recipe_import.rejected:
                first = recipe_import.rejected[0]
                raise BuildInputError(
                    f"recipe import rejected {len(recipe_import.rejected)} records; "
                    f"first={first.record_id}: {first.reason}"
                )
            entities = self._with_supplemental_entities(
                entities,
                recipe_import.supplemental_entities,
            )

        detail_import = self.detail_importer.load(entities=entities)
        if detail_import.rejected:
            first = detail_import.rejected[0]
            raise BuildInputError(
                f"detail Param import rejected {len(detail_import.rejected)} records; "
                f"first={first.entity_id}: {first.reason}"
            )
        structured_import = self.structured_importer.load(entities=entities)
        if self.enemy_importer is not None:
            enemy_records = self.enemy_importer.load(entities)
            detail_import = detail_import.model_copy(update={
                "records": tuple(sorted((*detail_import.records, *enemy_records), key=lambda record: record.record_id)),
                "counts": {**detail_import.counts, "records": len(detail_import.records) + len(enemy_records)},
            })
        quest_import = self.quest_importer.load(
            entities=entities,
            document_ids=(document.id for document in assets.snapshot.documents),
        )
        character_reviews = None
        if self.character_review_paths is not None:
            audit_root, classification_path, relation_path = self.character_review_paths
            try:
                character_reviews = load_character_reviews(
                    audit_root=audit_root,
                    classification_path=classification_path,
                    relation_path=relation_path,
                    entities=entities,
                    existing_relation_ids=(row.relationship_id for row in assets.snapshot.relationships),
                    existing_relation_endpoints={
                        row.relationship_id: (row.source_entity_id, row.target_entity_id)
                        for row in assets.snapshot.relationships
                    },
                )
            except CharacterReviewInputError as exc:
                raise BuildInputError(str(exc)) from exc

        p0_input_manifest = _content_input_manifest(assets.snapshot.report.input_manifest)
        enrichment_rows, enrichment_manifest = ([], None)
        if self.enrichment_path:
            quest_owners = {quest.quest_id: set(quest.character_entity_ids) for quest in quest_import.questlines}
            bound_documents = {document.id: document.text for document in assets.snapshot.documents}
            original_manifest = None
            lore_manifest = None
            if self.original_dialogue_root:
                original, _, _, original_manifest = read_original_dialogue(self.original_dialogue_root)
                bound_documents.update(original)
            if self.original_lore_root:
                lore, _, lore_manifest = read_original_lore(self.original_lore_root)
                bound_documents.update(lore)
            enrichment_rows, enrichment_manifest = load_enrichments(
                self.enrichment_path, {entity.entity_id for entity in entities},
                stages={stage.stage_id for stage in quest_import.quest_stages},
                documents=bound_documents,
                stage_owners={stage.stage_id: quest_owners.get(stage.quest_id, set()) for stage in quest_import.quest_stages},
            )
            if original_manifest is not None:
                enrichment_manifest["original_dialogue_inputs"] = original_manifest
            if lore_manifest is not None:
                enrichment_manifest["original_lore_inputs"] = lore_manifest
        build_id = self._detail_build_id(
            assets.build_id,
            detail_import,
            structured_import,
            recipe_import,
            quest_import,
            p0_input_manifest=p0_input_manifest,
            enemy_input_manifest=self.enemy_importer.input_manifest if self.enemy_importer else None,
            character_review_input_manifest=(
                character_reviews.input_manifest if character_reviews is not None else None
            ),
            schema_sql_sha256=_file_hash(self.schema_sql_path),
            enrichment_input_manifest=enrichment_manifest,
        )
        build_snapshot = replace(assets.snapshot, entities=entities)
        build_assets = replace(assets, snapshot=build_snapshot, build_id=build_id)
        source_catalog = _SourceCatalog(build_id)
        rows = self._prepare_rows(build_assets, source_catalog)
        rows["entry_enrichments"] = [
            (entity_id, build_id, kind, payload, "local_only")
            for entity_id, kind, payload in enrichment_rows
        ]
        source_catalog.add_ref(self._local_source_ref())
        self._register_quest_sources(quest_import, source_catalog)
        if self.recipe_importer is not None:
            source_catalog.add_refs(self.recipe_importer.source_refs)
        self._add_quest_rows(rows, build_id, quest_import)
        rows["sources"] = list(source_catalog.rows.values())
        rows["detail_records"] = [
            self._detail_record_row(build_id, record)
            for record in detail_import.records
        ]
        rows["structured_entities"] = [
            self._structured_entity_row(build_id, record)
            for record in structured_import.entities
        ]
        rows["structured_facts"] = [
            self._structured_fact_row(build_id, record)
            for record in structured_import.facts
        ]
        rows["structured_issues"] = [
            self._structured_issue_row(build_id, record)
            for record in structured_import.issues
        ]
        directory_decisions = {
            row["entity_id"]: row for row in (character_reviews.directory_decisions if character_reviews else ())
        }
        rows["character_directory_reviews"] = [
            (
                decision["entity_id"], build_id, decision["classification"],
                decision["reason"], _json(decision["evidence_ids"]),
                "reviewed" if decision["entity_id"] in directory_decisions else "pending",
                directory_decisions.get(decision["entity_id"], {}).get("result"),
                directory_decisions.get(decision["entity_id"], {}).get("note"),
            )
            for decision in (character_reviews.classifications if character_reviews else ())
        ]
        rows["character_relation_reviews"] = [
            self._character_relation_row(build_id, decision)
            for decision in (character_reviews.relations if character_reviews else ())
        ]
        if recipe_import is not None:
            rows["recipes"] = [
                self._recipe_row(build_id, recipe) for recipe in recipe_import.recipes
            ]
            rows["recipe_ingredients"] = [
                self._recipe_edge_row(build_id, edge) for edge in recipe_import.edges
            ]
        for key in rows:
            rows[key].sort(
                key=lambda row: tuple("" if value is None else str(value) for value in row)
            )

        counts = {name: len(value) for name, value in rows.items()}
        counts["candidate_relations"] = len(assets.candidates)
        counts["p0_documents"] = len(assets.snapshot.documents)
        table_hashes = {
            name: hashlib.sha256(_canonical(value).encode("utf-8")).hexdigest()
            for name, value in sorted(rows.items())
        }
        rag_baseline = self._rag_baseline(assets)
        quality_report = self._quality_report(
            build_id=build_id,
            assets=assets,
            detail_import=detail_import,
            structured_import=structured_import,
            recipe_import=recipe_import,
            quest_import=quest_import,
            counts=counts,
            table_hashes=table_hashes,
            rag_baseline=rag_baseline,
        )
        quality_bytes = (quality_report.model_dump_json(indent=2) + "\n").encode("utf-8")
        quality_report_sha256 = hashlib.sha256(quality_bytes).hexdigest()
        schema_bytes = self.schema_sql_path.read_bytes()
        source_artifacts = (*self._source_artifacts(assets), *quest_import.source_artifacts)
        semantic_payload = {
            "schema_version": DETAIL_DATABASE_SCHEMA_VERSION,
            "build_id": build_id,
            "database_path": f"{build_id}/knowledge.sqlite3",
            "schema_sql_sha256": hashlib.sha256(schema_bytes).hexdigest(),
            "quality_report_path": f"{build_id}/reports/data-quality.json",
            "quality_report_sha256": quality_report_sha256,
            "options": {
                "base_build_id": assets.build_id,
                "include_pvp": self.include_pvp,
                "detail_schema_version": detail_import.manifest.schema_version,
                "detail_whitelist_version": detail_import.manifest.whitelist_version,
                "detail_game_version": detail_import.manifest.game_version,
                "structured_rules_version": structured_import.manifest.rules_version,
                "contexts": list(self.detail_importer.contexts),
                "crafting_enabled": recipe_import is not None,
                "quest_enabled": quest_import.enabled,
                "quest_search_enabled": quest_import.enabled,
                "quest_search_projection_version": QUEST_SEARCH_PROJECTION_VERSION,
                "character_reviews_enabled": character_reviews is not None,
            },
            "input_manifest": p0_input_manifest,
            "detail_input_manifest": detail_import.manifest.model_dump(mode="json"),
            "structured_input_manifest": structured_import.manifest.model_dump(mode="json"),
            "source_artifacts": source_artifacts,
            "counts": counts,
            "table_hashes": table_hashes,
            "rag_baseline": rag_baseline,
        }
        if recipe_import is not None:
            semantic_payload["recipe_input_manifest"] = recipe_import.manifest.model_dump(mode="json")
        if enrichment_manifest is not None:
            semantic_payload["enrichment_input_manifest"] = enrichment_manifest
        if quest_import.enabled:
            semantic_payload["quest_input_manifest"] = quest_import.input_manifest
        if self.enemy_importer is not None:
            semantic_payload["enemy_input_manifest"] = self.enemy_importer.input_manifest
        if character_reviews is not None:
            semantic_payload["character_review_input_manifest"] = character_reviews.input_manifest
        manifest_sha256 = hashlib.sha256(_canonical(semantic_payload).encode("utf-8")).hexdigest()

        self.output_root.mkdir(parents=True, exist_ok=True)
        temp_root: Path | None = Path(
            tempfile.mkdtemp(prefix=f".{build_id}-", dir=self.output_root)
        )
        temporary_db = temp_root / "knowledge.sqlite3"
        try:
            self._build_database(
                temporary_db,
                build_id,
                manifest_sha256,
                semantic_payload,
                rows,
            )
            database_sha256 = _file_hash(temporary_db)
            manifest = DetailSQLiteBuildManifest(
                **semantic_payload,
                database_sha256=database_sha256,
                manifest_sha256=manifest_sha256,
            )
            temporary_manifest = temp_root / "build-manifest.json"
            temporary_manifest.write_text(
                manifest.model_dump_json(indent=2) + "\n",
                encoding="utf-8",
                newline="\n",
            )
            temporary_quality = temp_root / "reports" / "data-quality.json"
            temporary_quality.parent.mkdir(parents=True)
            temporary_quality.write_bytes(quality_bytes)

            build_dir = self._publish_immutable_build(temp_root, build_id)
            temp_root = None
            current_path = activate_detail_build(self.output_root, build_id)
            return DetailSQLiteBuildResult(
                build_id=build_id,
                database_path=build_dir / "knowledge.sqlite3",
                build_manifest_path=build_dir / "build-manifest.json",
                quality_report_path=build_dir / "reports" / "data-quality.json",
                current_manifest_path=current_path,
                manifest=manifest,
            )
        finally:
            if temp_root is not None:
                shutil.rmtree(temp_root, ignore_errors=True)

    @staticmethod
    def _detail_build_id(
        base_build_id: str,
        detail_import: Any,
        structured_import: Any,
        recipe_import: Any | None = None,
        quest_import: QuestDetailImport | None = None,
        *,
        p0_input_manifest: Mapping[str, Any] | None = None,
        enemy_input_manifest: Mapping[str, Any] | None = None,
        character_review_input_manifest: Mapping[str, Any] | None = None,
        schema_sql_sha256: str | None = None,
        enrichment_input_manifest: Mapping[str, Any] | None = None,
    ) -> str:
        seed = {
            "base_build_id": base_build_id,
            "detail_input_manifest": detail_import.manifest.model_dump(mode="json"),
            "records": [record.record_id for record in detail_import.records],
            "structured_input_manifest": structured_import.manifest.model_dump(mode="json"),
            "structured_entities": [
                (record.entity_key, record.content_hash) for record in structured_import.entities
            ],
            "structured_facts": [
                (record.fact_key, record.content_hash) for record in structured_import.facts
            ],
            "structured_issues": [record.issue_key for record in structured_import.issues],
            "p0_input_manifest": p0_input_manifest,
            "schema_sql_sha256": schema_sql_sha256,
        }
        if recipe_import is not None:
            seed["recipe_input_manifest"] = recipe_import.manifest.model_dump(mode="json")
            seed["recipes"] = [recipe.recipe_id for recipe in recipe_import.recipes]
            seed["recipe_edges"] = [edge.relation_id for edge in recipe_import.edges]
        if enemy_input_manifest is not None:
            seed["enemy_input_manifest"] = enemy_input_manifest
        if character_review_input_manifest is not None:
            seed["character_review_input_manifest"] = character_review_input_manifest
        if enrichment_input_manifest is not None:
            seed["enrichment_input_manifest"] = enrichment_input_manifest
        if quest_import is not None:
            seed["quest_input_manifest"] = quest_import.input_manifest
            seed["quest_counts"] = quest_import.counts
            seed["quest_search_projection_version"] = QUEST_SEARCH_PROJECTION_VERSION
        return "p5-" + hashlib.sha256(_canonical(seed).encode("utf-8")).hexdigest()[:16]

    def _rag_baseline(self, assets: _LoadedAssets) -> dict[str, Any]:
        manifest_path = self.rag_build_dir / "build-manifest.json"
        try:
            manifest = json.loads(manifest_path.read_text(encoding="utf-8"))
        except (OSError, UnicodeError, json.JSONDecodeError) as exc:
            raise BuildInputError(f"invalid RAG build manifest: {exc}") from exc
        if not isinstance(manifest, dict) or manifest.get("build_id") != assets.build_id:
            raise BuildInputError("RAG build manifest does not match the selected base build")
        counts = manifest.get("counts")
        if not isinstance(counts, dict):
            raise BuildInputError("RAG build manifest has no counts")
        documents_sha256 = _file_hash(self.documents_path)
        chunks_path = self.rag_build_dir / "chunks.jsonl"
        chunks_sha256 = _file_hash(chunks_path)
        declared_documents = next(
            (
                item
                for item in manifest.get("input_manifest", {}).get("files", ())
                if isinstance(item, dict) and item.get("role") == "documents"
            ),
            None,
        )
        declared_chunks = next(
            (
                item
                for item in manifest.get("source_artifacts", ())
                if isinstance(item, dict)
                and str(item.get("path") or "").endswith("/chunks.jsonl")
            ),
            None,
        )
        if (
            not isinstance(declared_documents, dict)
            or declared_documents.get("sha256") != documents_sha256
            or not isinstance(declared_chunks, dict)
            or declared_chunks.get("sha256") != chunks_sha256
        ):
            raise BuildInputError("RAG documents or chunks differ from the selected base manifest")
        if (
            counts.get("chunks") != len(assets.chunks)
            or counts.get("p0_documents") != len(assets.snapshot.documents)
        ):
            raise BuildInputError("RAG document/chunk counts differ from the selected base manifest")
        return {
            "build_id": assets.build_id,
            "build_manifest_sha256": _file_hash(manifest_path),
            "manifest_sha256": manifest.get("manifest_sha256"),
            "database_sha256": manifest.get("database_sha256"),
            "documents_sha256": documents_sha256,
            "chunks_sha256": chunks_sha256,
            "document_count": len(assets.snapshot.documents),
            "chunk_count": len(assets.chunks),
        }

    @staticmethod
    def _quality_report(
        *,
        build_id: str,
        assets: _LoadedAssets,
        detail_import: Any,
        structured_import: Any,
        recipe_import: Any | None,
        quest_import: QuestDetailImport,
        counts: dict[str, int],
        table_hashes: dict[str, str],
        rag_baseline: dict[str, Any],
    ) -> DetailDataQualityReport:
        records = tuple(detail_import.records)
        shared = {
            record.entity_id: record
            for record in records
            if record.context == "shared"
        }
        try:
            moonveil = shared["er:weapon:9060000"]
            shield = shared["er:weapon:21550000"]
            spell = shared["er:goods:2004300"]
            mechanics_goldens = {
                "moonveil": {
                    "physical_attack": moonveil.base["attack"]["physical"],
                    "magic_attack": moonveil.base["attack"]["magic"],
                    "dexterity_scaling": moonveil.scaling["base_attribute_scaling"]["dexterity"],
                    "computed_status": moonveil.computed["status"],
                    "formula_version": moonveil.computed["formula_version"],
                },
                "dlc_shield": {
                    "detail_kind": shield.detail_kind,
                    "flagged_kind": shield.base["flags"]["detail_kind"],
                },
                "dlc_sorcery": {
                    "detail_kind": spell.detail_kind,
                    "intelligence_requirement": spell.base["requirements"]["intelligence"],
                    "computed_status": spell.computed["status"],
                },
            }
        except (KeyError, TypeError) as exc:
            raise BuildIntegrityError("representative mechanics golden is incomplete") from exc
        expected_goldens = {
            "moonveil": {
                "physical_attack": 73.0,
                "magic_attack": 87.0,
                "dexterity_scaling": 0.5,
                "computed_status": "partial",
                "formula_version": "p5-t2-base-projection-v1",
            },
            "dlc_shield": {"detail_kind": "shield", "flagged_kind": "shield"},
            "dlc_sorcery": {
                "detail_kind": "sorcery",
                "intelligence_requirement": 26.0,
                "computed_status": "unavailable",
            },
        }
        if mechanics_goldens != expected_goldens:
            raise BuildIntegrityError("representative mechanics golden mismatch")

        assertion_counts = {"direct_fact": 0, "plot_inference": 0}
        for relationship in assets.snapshot.relationships:
            assertion_counts[relationship.assertion_type] += 1
            if relationship.assertion_type == "plot_inference" and (
                not relationship.inference_note or not relationship.evidence
            ):
                raise BuildIntegrityError("plot inference relation lacks note or evidence")
        if len(assets.snapshot.relationships) != 22:
            raise BuildIntegrityError("reviewed relation count must equal 22")

        ammo_records = len(
            {record.entity_id for record in records if record.detail_kind == "ammo"}
        )
        crafting: dict[str, int | bool] = {
            "enabled": recipe_import is not None,
            "recipes": 0,
            "recipe_edges": 0,
            "supplemental_ammo": 0,
            "ammo_detail_records": ammo_records,
            "unmapped_unlocks": 0,
        }
        if recipe_import is not None:
            crafting.update(
                {
                    "recipes": len(recipe_import.recipes),
                    "recipe_edges": len(recipe_import.edges),
                    "supplemental_ammo": len(recipe_import.supplemental_entities),
                    "unmapped_unlocks": sum(
                        recipe.unlock_status == "unmapped"
                        for recipe in recipe_import.recipes
                    ),
                }
            )
            expected_crafting = {
                "recipes": 187,
                "recipe_edges": 458,
                "supplemental_ammo": 39,
                "ammo_detail_records": 39,
                "unmapped_unlocks": 181,
            }
            if any(crafting[key] != value for key, value in expected_crafting.items()):
                raise BuildIntegrityError("reviewed crafting migration counts do not match")

        public_boundary = {
            "local_only_detail_records": sum(
                record.visibility == "local_only" for record in records
            ),
            "public_only_detail_records": sum(
                record.visibility == "public_only" for record in records
            ),
            "local_only_recipes": sum(
                recipe.visibility == "local_only"
                for recipe in (() if recipe_import is None else recipe_import.recipes)
            ),
            "public_only_recipes": sum(
                recipe.visibility == "public_only"
                for recipe in (() if recipe_import is None else recipe_import.recipes)
            ),
            "local_only_recipe_edges": sum(
                edge.visibility == "local_only"
                for edge in (() if recipe_import is None else recipe_import.edges)
            ),
            "public_only_recipe_edges": sum(
                edge.visibility == "public_only"
                for edge in (() if recipe_import is None else recipe_import.edges)
            ),
            "local_only_structured_entities": len(structured_import.entities),
            "local_only_structured_facts": len(structured_import.facts),
            "public_only_structured_entities": 0,
            "public_only_structured_facts": 0,
            "local_only_questlines": sum(
                quest_record_visibility(record) == "local_only"
                for record in quest_import.questlines
            ),
            "public_only_questlines": sum(
                quest_record_visibility(record) == "public_only"
                for record in quest_import.questlines
            ),
            "local_only_quest_stages": sum(
                quest_record_visibility(record) == "local_only"
                for record in quest_import.quest_stages
            ),
            "public_only_quest_stages": sum(
                quest_record_visibility(record) == "public_only"
                for record in quest_import.quest_stages
            ),
            "local_only_quest_transitions": sum(
                quest_record_visibility(record) == "local_only"
                for record in quest_import.quest_transitions
            ),
            "public_only_quest_transitions": sum(
                quest_record_visibility(record) == "public_only"
                for record in quest_import.quest_transitions
            ),
            "local_only_quest_dialogue_links": sum(
                quest_record_visibility(record) == "local_only"
                for record in quest_import.quest_dialogue_links
            ),
            "public_only_quest_dialogue_links": sum(
                quest_record_visibility(record) == "public_only"
                for record in quest_import.quest_dialogue_links
            ),
        }
        if any(
            public_boundary[key]
            for key in (
                "public_only_detail_records",
                "public_only_recipes",
                "public_only_recipe_edges",
            )
        ):
            raise BuildIntegrityError("local detail inputs unexpectedly contain public rows")

        issue_counts: dict[str, int] = {}
        for issue in structured_import.issues:
            issue_counts[issue.issue_kind] = issue_counts.get(issue.issue_kind, 0) + 1
        if issue_counts.get("entity_conflict", 0) or issue_counts.get("fact_conflict", 0):
            raise BuildIntegrityError("structured canonical conflicts must be quarantined before publication")
        if issue_counts.get("orphan_reference", 0):
            raise BuildIntegrityError("structured relation endpoints contain orphan references")
        structured_data = {
            **structured_import.counts,
            **{f"issue_{key}": value for key, value in sorted(issue_counts.items())},
        }
        quest_summary = {
            "enabled": quest_import.enabled,
            **quest_import.counts,
            "search_documents": counts.get("quest_search_documents", 0),
            "search_projection_version": QUEST_SEARCH_PROJECTION_VERSION,
            "base_game_questlines": sum(
                item.scope == "base_game" for item in quest_import.questlines
            ),
            "dlc_questlines": sum(
                item.scope == "dlc" for item in quest_import.questlines
            ),
            "stages_with_script_evidence": sum(
                item.script_verification_status in {"partial", "verified", "conflicted"}
                for item in quest_import.quest_stages
            ),
            "unverified_stages": sum(
                item.script_verification_status == "unverified"
                for item in quest_import.quest_stages
            ),
        }

        return DetailDataQualityReport(
            build_id=build_id,
            game_version=detail_import.manifest.game_version,
            counts=counts,
            table_hashes=table_hashes,
            checks=(
                "manifest_inputs_verified",
                "table_rows_sorted_and_hashed",
                "mechanics_goldens_verified",
                "reviewed_relations_verified",
                "crafting_counts_verified" if recipe_import is not None else "crafting_not_requested",
                "rag_baseline_unchanged",
                "local_visibility_boundary_verified",
                "structured_sources_and_relations_verified",
                "structured_canonical_dedup_verified",
                "quest_projection_verified",
                "quest_search_projection_verified",
            ),
            mechanics_goldens=mechanics_goldens,
            crafting=crafting,
            relations={"total": len(assets.snapshot.relationships), **assertion_counts},
            structured_data=structured_data,
            quest=quest_summary,
            rag_baseline=rag_baseline,
            public_boundary=public_boundary,
        )

    def _publish_immutable_build(self, temp_root: Path, build_id: str) -> Path:
        if temp_root.resolve().parent != self.output_root.resolve():
            raise BuildIntegrityError("schema-v2 temporary build is outside output root")
        build_dir = self.output_root / build_id
        relative_files = (
            Path("knowledge.sqlite3"),
            Path("build-manifest.json"),
            Path("reports/data-quality.json"),
        )

        def existing_matches() -> bool:
            return all(
                (build_dir / relative).is_file()
                and _file_hash(build_dir / relative) == _file_hash(temp_root / relative)
                for relative in relative_files
            )

        if build_dir.exists():
            if not build_dir.is_dir() or not existing_matches():
                raise BuildIntegrityError(
                    f"immutable schema-v2 build already exists with different content: {build_id}"
                )
            shutil.rmtree(temp_root)
            return build_dir
        try:
            os.replace(temp_root, build_dir)
        except OSError as exc:
            if build_dir.is_dir() and existing_matches():
                shutil.rmtree(temp_root)
                return build_dir
            raise BuildIntegrityError(f"cannot atomically publish schema-v2 build: {exc}") from exc
        return build_dir

    def _source_artifacts(self, assets: _LoadedAssets) -> tuple[dict[str, Any], ...]:
        paths = [self.detail_importer.source_manifest_path]
        if self.enrichment_path:
            paths.append(self.enrichment_path)
        if self.original_dialogue_root:
            paths.extend(self.original_dialogue_root / name for name in read_original_dialogue(self.original_dialogue_root)[3])
        if self.original_lore_root:
            paths.extend(self.original_lore_root / name for name in read_original_lore(self.original_lore_root)[2])
        paths.extend(self.detail_importer.table_paths)
        paths.extend(self.structured_importer.table_paths)
        if self.enemy_importer is not None:
            paths.extend(self.enemy_importer.source_paths)
        if self.recipe_importer is not None:
            paths.extend(self.recipe_importer.source_paths)
        paths = list(dict.fromkeys(paths))
        return tuple(
            _artifact_record(path, root=_ROOT)
            for path in (*assets.source_paths, *paths)
        )

    def _local_source_ref(self) -> SourceRef:
        raw = self.detail_importer.source_manifest
        source = raw.get("canonical_source") if isinstance(raw, dict) else {}
        source_hash = str(source.get("sha256") or "")
        captured_at = str(raw.get("generated_at") or "2026-01-01")[:10]
        try:
            from datetime import date

            captured = date.fromisoformat(captured_at)
        except ValueError:
            from datetime import date

            captured = date(2026, 1, 1)
        return SourceRef(
            source_id="local_regulation",
            kind="fact",
            path="data/sources/eldenring-local-params",
            revision="sha256:" + source_hash,
            captured_at=captured,
            game_version=self.detail_importer.game_version,
            license="游戏专有内容；参数定义由 WitchyBND/Paramdex 辅助解析",
            usage_restrictions="仅限用户个人学习和本地使用；不得重新分发完整参数或本地记录。",
        )

    @staticmethod
    def _with_supplemental_entities(
        entities: tuple[Any, ...], supplemental: tuple[Any, ...]
    ) -> tuple[Any, ...]:
        existing_ids = {entity.entity_id for entity in entities}
        duplicate_ids = existing_ids.intersection(entity.entity_id for entity in supplemental)
        if duplicate_ids:
            raise BuildInputError(
                "recipe supplements collide with existing entity IDs: "
                + ", ".join(sorted(duplicate_ids)[:5])
            )
        return tuple(
            sorted(
                (*entities, *supplemental),
                key=lambda entity: entity.entity_id,
            )
        )

    @staticmethod
    def _register_quest_sources(
        quest_import: QuestDetailImport,
        sources: _SourceCatalog,
    ) -> None:
        for record in quest_import.all_records:
            sources.add_refs(record.source_refs)
            evidence = list(record.field_evidence)
            if hasattr(record, "conditions"):
                evidence.extend(
                    item
                    for nested in (
                        *record.conditions,
                        *record.state_changes,
                        *record.rewards,
                    )
                    for item in nested.field_evidence
                )
            for item in evidence:
                sources.add_refs(item.source_refs)

    @classmethod
    def _add_quest_rows(
        cls,
        rows: dict[str, list[tuple[Any, ...]]],
        build_id: str,
        quest_import: QuestDetailImport,
    ) -> None:
        rows.update(
            {
                "questlines": [
                    cls._questline_row(build_id, record)
                    for record in quest_import.questlines
                ],
                "questline_characters": [
                    (
                        build_id,
                        record.quest_id,
                        entity_id,
                        display_order,
                        quest_record_visibility(record),
                    )
                    for record in quest_import.questlines
                    for display_order, entity_id in enumerate(record.character_entity_ids)
                ],
                "quest_stages": [
                    cls._quest_stage_row(build_id, record)
                    for record in quest_import.quest_stages
                ],
                "quest_mentions": [
                    (build_id, record.stage_id, record.field_path, record.start, record.end,
                     _json(record.model_dump(mode="json")), quest_record_visibility(next(stage for stage in quest_import.quest_stages if stage.stage_id == record.stage_id)))
                    for record in quest_import.quest_mentions
                ],
                "quest_transitions": [
                    cls._quest_transition_row(build_id, record)
                    for record in quest_import.quest_transitions
                ],
                "quest_dialogue_links": [
                    cls._quest_dialogue_link_row(build_id, record)
                    for record in quest_import.quest_dialogue_links
                ],
                "quest_search_documents": cls._quest_search_document_rows(
                    build_id,
                    quest_import,
                ),
            }
        )

    @staticmethod
    def _questline_row(build_id: str, record: Any) -> tuple[Any, ...]:
        return (
            record.quest_id,
            build_id,
            record.name_zh,
            record.name_en,
            _json(record.character_names),
            _json(record.character_entity_ids),
            record.scope,
            _json(record.source_refs),
            _json(record.field_evidence),
            quest_record_visibility(record),
        )

    @staticmethod
    def _quest_stage_row(build_id: str, record: Any) -> tuple[Any, ...]:
        return (
            record.stage_id,
            build_id,
            record.quest_id,
            record.display_order,
            record.title_zh,
            record.title_en,
            record.recap_zh,
            record.recap_en,
            record.next_zh,
            record.next_en,
            record.hint_zh,
            record.hint_en,
            record.warning_zh,
            record.warning_en,
            _json(record.conditions),
            _json(record.state_changes),
            _json(record.location_names),
            _json(record.location_entity_ids),
            _json(record.rewards),
            record.script_verification_status,
            _json(record.source_refs),
            _json(record.field_evidence),
            quest_record_visibility(record),
        )

    @staticmethod
    def _quest_transition_row(build_id: str, record: Any) -> tuple[Any, ...]:
        return (
            record.transition_id,
            build_id,
            record.quest_id,
            record.from_stage_id,
            record.to_stage_id,
            record.transition_type,
            _json(record.condition_ids),
            record.branch_group,
            record.label_zh,
            record.label_en,
            _json(record.source_refs),
            _json(record.field_evidence),
            quest_record_visibility(record),
        )

    @staticmethod
    def _quest_dialogue_link_row(build_id: str, record: Any) -> tuple[Any, ...]:
        return (
            record.dialogue_link_id,
            build_id,
            record.stage_id,
            record.document_id,
            record.speaker_entity_id,
            record.speaker_attribution,
            _json(record.source_refs),
            _json(record.field_evidence),
            quest_record_visibility(record),
        )

    @classmethod
    def _quest_search_document_rows(
        cls,
        build_id: str,
        quest_import: QuestDetailImport,
    ) -> list[tuple[Any, ...]]:
        """Build one bounded, release-safe document per quest stage/character."""

        quests = {record.quest_id: record for record in quest_import.questlines}
        transitions: dict[str, list[Any]] = {}
        for record in quest_import.quest_transitions:
            transitions.setdefault(record.quest_id, []).append(record)
        rows: list[tuple[Any, ...]] = []
        for quest in quest_import.questlines:
            for entity_id in quest.character_entity_ids:
                rows.append(
                    cls._quest_search_document_row(
                        build_id=build_id,
                        quest=quest,
                        stage=None,
                        character_entity_id=entity_id,
                        transitions=(),
                    )
                )
        for stage in quest_import.quest_stages:
            quest = quests[stage.quest_id]
            stage_transitions = tuple(
                sorted(
                    (
                        transition
                        for transition in transitions.get(stage.quest_id, ())
                        if transition.from_stage_id == stage.stage_id
                    ),
                    key=lambda value: value.transition_id,
                )
            )
            for entity_id in quest.character_entity_ids:
                rows.append(
                    cls._quest_search_document_row(
                        build_id=build_id,
                        quest=quest,
                        stage=stage,
                        character_entity_id=entity_id,
                        transitions=stage_transitions,
                    )
                )
        return rows

    @classmethod
    def _quest_search_document_row(
        cls,
        *,
        build_id: str,
        quest: Any,
        stage: Any | None,
        character_entity_id: str,
        transitions: tuple[Any, ...],
    ) -> tuple[Any, ...]:
        text_zh: list[str] = []
        text_en: list[str] = []
        fields: list[str] = []

        def add(field: str, zh: Any = None, en: Any = None) -> None:
            zh_value = _quest_search_part(zh)
            en_value = _quest_search_part(en)
            if not zh_value and not en_value:
                return
            fields.append(field)
            if zh_value:
                text_zh.append(zh_value)
            if en_value:
                text_en.append(en_value)

        add("questline.name", quest.name_zh, quest.name_en)
        character_text = _quest_search_join(quest.character_names)
        add("questline.character", character_text, character_text)
        records_for_labels: list[Any] = [quest]
        visibility_records: list[Any] = [quest]
        if stage is not None:
            records_for_labels.append(stage)
            visibility_records.append(stage)
            add("quest_stage.title", stage.title_zh, stage.title_en)
            add("quest_stage.recap", stage.recap_zh, stage.recap_en)
            add("quest_stage.next", stage.next_zh, stage.next_en)
            add("quest_stage.hint", stage.hint_zh, stage.hint_en)
            add("quest_stage.warning", stage.warning_zh, stage.warning_en)
            location_text = _quest_search_join(stage.location_names)
            add("quest_stage.location", location_text, location_text)
            for condition in stage.conditions:
                add("quest_stage.condition", condition.summary_zh, condition.summary_en)
            for state_change in stage.state_changes:
                add(
                    "quest_stage.state_change",
                    state_change.summary_zh,
                    state_change.summary_en,
                )
            for reward in stage.rewards:
                add("quest_stage.reward", reward.name_zh, reward.name_en)
        for transition in transitions:
            records_for_labels.append(transition)
            visibility_records.append(transition)
            label_zh = transition.label_zh
            label_en = transition.label_en
            if not label_zh and not label_en:
                branch_labels = {
                    "normal": "后续步骤",
                    "optional": "可选分支",
                    "exclusive": "互斥分支",
                    "failure": "失败分支",
                    "terminal": "终止分支",
                }
                label_zh = branch_labels.get(transition.transition_type)
            add("quest_transition.label", label_zh, label_en)

        visibility = (
            "local_only"
            if any(quest_record_visibility(record) == "local_only" for record in visibility_records)
            else "public_only"
        )
        fields = list(dict.fromkeys(fields))
        text_zh_value = _quest_search_join(text_zh)
        text_en_value = _quest_search_join(text_en)
        search_text = _quest_search_part(f"{text_zh_value} {text_en_value}").casefold()
        stage_id = None if stage is None else stage.stage_id
        search_doc_id = (
            f"{quest.quest_id}:overview:{character_entity_id}"
            if stage_id is None
            else f"{stage_id}:{character_entity_id}"
        )
        return (
            search_doc_id,
            build_id,
            quest.quest_id,
            stage_id,
            character_entity_id,
            quest.scope,
            text_zh_value,
            text_en_value,
            search_text,
            _json(fields),
            _json(_quest_search_evidence_levels(records_for_labels)),
            _json(_quest_search_source_labels(records_for_labels)),
            visibility,
        )

    @staticmethod
    def _detail_record_row(build_id: str, record: Any) -> tuple[Any, ...]:
        payload = record.model_dump(mode="json")
        record_hash = hashlib.sha256(_canonical(payload).encode("utf-8")).hexdigest()
        affinity = record.affinity
        record_key = "|".join(
            (
                record.entity_id,
                record.detail_kind,
                record.game_version,
                record.context,
                "" if record.upgrade_level is None else str(record.upgrade_level),
                "" if affinity is None else affinity,
            )
        )
        return (
            record.record_id,
            build_id,
            record.entity_id,
            record.detail_kind,
            record.game_version,
            record.context,
            record.upgrade_level,
            affinity,
            _json(record.base),
            _json(record.multipliers),
            _json(record.scaling),
            None if record.computed is None else _json(record.computed),
            _json(record.effects),
            _json(record.source_refs),
            record.visibility,
            record_hash,
            record_key,
        )

    @staticmethod
    def _structured_entity_row(build_id: str, record: Any) -> tuple[Any, ...]:
        return (
            record.entity_key,
            build_id,
            record.entity_kind,
            record.authoritative_id,
            record.name_en,
            _json(record.payload),
            _json(record.source_refs),
            record.content_hash,
            "local_only",
        )

    @staticmethod
    def _structured_fact_row(build_id: str, record: Any) -> tuple[Any, ...]:
        return (
            record.fact_key,
            build_id,
            record.fact_type,
            record.source_entity_key,
            record.target_entity_key,
            _json(record.payload),
            _json(record.source_refs),
            record.content_hash,
            "local_only",
        )

    @staticmethod
    def _structured_issue_row(build_id: str, record: Any) -> tuple[Any, ...]:
        return (
            record.issue_key,
            build_id,
            record.issue_kind,
            record.table,
            record.record_id,
            record.field,
            record.referenced_value,
            record.detail,
        )

    @staticmethod
    def _recipe_row(build_id: str, recipe: Recipe) -> tuple[Any, ...]:
        payload = recipe.model_dump(mode="json")
        payload.pop("unlock_hint_en", None)
        recipe_hash = hashlib.sha256(_canonical(payload).encode("utf-8")).hexdigest()
        return (
            recipe.recipe_id,
            build_id,
            recipe.output_entity_id,
            recipe.output_game_id,
            recipe.output_name_zh,
            recipe.output_name_en,
            recipe.output_quantity,
            recipe.game_version,
            recipe.unlock_event_flag,
            recipe.unlock_status,
            recipe.unlock_entity_id,
            _json(recipe.source_refs),
            recipe.visibility,
            recipe_hash,
        )

    @staticmethod
    def _recipe_edge_row(build_id: str, edge: RecipeEdge) -> tuple[Any, ...]:
        payload = edge.model_dump(mode="json")
        edge_hash = hashlib.sha256(_canonical(payload).encode("utf-8")).hexdigest()
        return (
            edge.relation_id,
            build_id,
            edge.recipe_id,
            edge.source_entity_id,
            edge.target_entity_id,
            edge.relation_type,
            edge.quantity,
            edge.output_quantity,
            edge.game_version,
            edge.unlock_event_flag,
            _json(edge.source_refs),
            edge.visibility,
            edge_hash,
        )

    @staticmethod
    def _character_relation_row(build_id: str, decision: Mapping[str, Any]) -> tuple[Any, ...]:
        source_ref = {
            "source_id": f"local-game-text:{Path(decision['source_file']).name}:{decision['source_record_id']}",
            "kind": "fact",
            "path": decision["source_file"],
            "revision": decision["source_text_sha256"],
            "license": "proprietary game text",
            "usage_restrictions": "local-only; no redistribution",
            "record_ids": [decision["source_record_id"]],
        }
        evidence = {
            "document_id": source_ref["source_id"],
            "quote": decision["source_text"],
            "source_table": "FMG",
            "source_record_ids": [decision["source_record_id"]],
            "source_ref": source_ref,
        }
        inferred = decision["assertion_type"] == "plot_inference"
        return (
            decision["relationship_id"], build_id,
            decision["source_entity_id"], decision["target_entity_id"],
            decision["relationship_type"], decision["relationship_category"],
            decision["directionality"], 0.95 if inferred else 1.0,
            decision["certainty"], decision["assertion_type"],
            decision["review_note"] if inferred else None, decision.get("event_name"),
            _json([evidence]), _json([source_ref]), "local_only",
        )

    def _build_database(
        self,
        database_path: Path,
        build_id: str,
        manifest_sha256: str,
        semantic_payload: dict[str, Any],
        rows: dict[str, list[tuple[Any, ...]]],
    ) -> None:
        connection: sqlite3.Connection | None = None
        try:
            connection = sqlite3.connect(database_path)
            connection.execute("PRAGMA foreign_keys = ON")
            connection.execute("PRAGMA journal_mode = DELETE")
            connection.execute("PRAGMA synchronous = FULL")
            connection.executescript(self.schema_sql_path.read_text(encoding="utf-8"))
            connection.execute(
                "INSERT INTO build_manifest(build_id, schema_version, manifest_sha256, manifest_json) VALUES (?, ?, ?, ?)",
                (build_id, DETAIL_DATABASE_SCHEMA_VERSION, manifest_sha256, _canonical(semantic_payload)),
            )
            base_rows = {
                key: value
                for key, value in rows.items()
                if key not in {
                    "detail_records",
                    "recipes",
                    "recipe_ingredients",
                    "structured_entities",
                    "structured_facts",
                    "structured_issues",
                    "questlines",
                    "questline_characters",
                    "quest_stages",
                    "quest_mentions",
                    "quest_transitions",
                    "quest_dialogue_links",
                    "quest_search_documents",
                    "entry_enrichments",
                    "character_directory_reviews",
                    "character_relation_reviews",
                }
            }
            SQLiteBuilder._insert_rows(connection, base_rows)
            if rows.get("entry_enrichments"):
                connection.executemany("INSERT INTO entry_enrichments VALUES (?, ?, ?, ?, ?)", rows["entry_enrichments"])
            if rows["character_directory_reviews"]:
                connection.executemany(
                    "INSERT INTO character_directory_reviews VALUES (?, ?, ?, ?, ?, ?, ?, ?)",
                    rows["character_directory_reviews"],
                )
            if rows["character_relation_reviews"]:
                connection.executemany(
                    "INSERT INTO character_relation_reviews VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)",
                    rows["character_relation_reviews"],
                )
            if rows["detail_records"]:
                connection.executemany(
                    "INSERT INTO detail_records VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)",
                    rows["detail_records"],
                )
            if rows.get("recipes"):
                connection.executemany(
                    "INSERT INTO recipes VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)",
                    rows["recipes"],
                )
            if rows.get("recipe_ingredients"):
                connection.executemany(
                    "INSERT INTO recipe_ingredients VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)",
                    rows["recipe_ingredients"],
                )
            if rows["structured_entities"]:
                connection.executemany(
                    "INSERT INTO structured_entities VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?)",
                    rows["structured_entities"],
                )
            if rows["structured_facts"]:
                connection.executemany(
                    "INSERT INTO structured_facts VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?)",
                    rows["structured_facts"],
                )
            if rows["structured_issues"]:
                connection.executemany(
                    "INSERT INTO structured_issues VALUES (?, ?, ?, ?, ?, ?, ?, ?)",
                    rows["structured_issues"],
                )
            if rows.get("questlines"):
                connection.executemany(
                    "INSERT INTO questlines VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?)",
                    rows["questlines"],
                )
            if rows.get("questline_characters"):
                connection.executemany(
                    "INSERT INTO questline_characters VALUES (?, ?, ?, ?, ?)",
                    rows["questline_characters"],
                )
            if rows.get("quest_stages"):
                connection.executemany(
                    "INSERT INTO quest_stages VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)",
                    rows["quest_stages"],
                )
            if rows.get("quest_transitions"):
                connection.executemany(
                    "INSERT INTO quest_transitions VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)",
                    rows["quest_transitions"],
                )
            if rows.get("quest_mentions"):
                connection.executemany(
                    "INSERT INTO quest_mentions VALUES (?, ?, ?, ?, ?, ?, ?)",
                    rows["quest_mentions"],
                )
            if rows.get("quest_dialogue_links"):
                connection.executemany(
                    "INSERT INTO quest_dialogue_links VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?)",
                    rows["quest_dialogue_links"],
                )
            if rows.get("quest_search_documents"):
                connection.executemany(
                    "INSERT INTO quest_search_documents VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)",
                    rows["quest_search_documents"],
                )
            lexicon = self._lexicon_from_rows(rows["aliases"])
            from elden_rag.storage.fts_builder import build_fts_index

            fts_stats = build_fts_index(
                connection,
                self.lexical_config.selected_candidate,
                lexicon=lexicon,
                index_title=self.lexical_config.index_title,
            )
            if fts_stats.rows != len(rows["chunks"]):
                raise BuildIntegrityError(
                    f"FTS row count mismatch: {fts_stats.rows} != {len(rows['chunks'])}"
                )
            connection.commit()
            if connection.execute("PRAGMA integrity_check").fetchone()[0] != "ok":
                raise BuildIntegrityError("SQLite integrity_check failed")
            foreign = connection.execute("PRAGMA foreign_key_check").fetchall()
            if foreign:
                raise BuildIntegrityError(f"SQLite foreign_key_check failed: {foreign[:3]}")
            for table, expected in rows.items():
                actual = connection.execute(f"SELECT COUNT(*) FROM {table}").fetchone()[0]
                if actual != len(expected):
                    raise BuildIntegrityError(
                        f"row count mismatch for {table}: {actual} != {len(expected)}"
                    )
        except sqlite3.Error as exc:
            raise BuildIntegrityError(f"SQLite v2 build failed: {exc}") from exc
        finally:
            if connection is not None:
                connection.close()

    @staticmethod
    def _lexicon_from_rows(rows: list[tuple[Any, ...]]) -> tuple[str, ...]:
        # The v1 builder uses lexicon_from_aliases(row[3] for row in aliases).
        from elden_rag.domain.tokenization import lexicon_from_aliases

        return lexicon_from_aliases(row[3] for row in rows)


def activate_detail_build(output_root: Path | str, build_id: str) -> Path:
    """Validate and atomically select one already-published schema-v2 build."""

    root = Path(output_root).resolve()
    if (
        not isinstance(build_id, str)
        or not build_id.startswith("p5-")
        or len(build_id) != 19
        or any(char not in "0123456789abcdef" for char in build_id[3:])
    ):
        raise BuildInputError("schema-v2 build_id must match p5- plus 16 lowercase hex digits")
    manifest_path = root / build_id / "build-manifest.json"
    try:
        manifest = DetailSQLiteBuildManifest.model_validate_json(
            manifest_path.read_text(encoding="utf-8")
        )
    except (OSError, UnicodeError, ValueError) as exc:
        raise BuildIntegrityError(f"invalid schema-v2 build manifest: {build_id}") from exc
    if manifest.build_id != build_id:
        raise BuildIntegrityError("schema-v2 build directory and manifest ID differ")
    if (
        manifest.database_path != f"{build_id}/knowledge.sqlite3"
        or manifest.quality_report_path != f"{build_id}/reports/data-quality.json"
    ):
        raise BuildIntegrityError("schema-v2 manifest paths do not match build directory")

    quality_path = (root / manifest.quality_report_path).resolve()
    if not quality_path.is_relative_to(root) or not quality_path.is_file():
        raise BuildIntegrityError("schema-v2 quality report is missing or escapes output root")
    if _file_hash(quality_path) != manifest.quality_report_sha256:
        raise BuildIntegrityError("schema-v2 quality report hash does not match manifest")
    try:
        quality = DetailDataQualityReport.model_validate_json(
            quality_path.read_text(encoding="utf-8")
        )
    except (OSError, UnicodeError, ValueError) as exc:
        raise BuildIntegrityError("schema-v2 quality report is invalid") from exc
    if (
        quality.build_id != build_id
        or quality.counts != manifest.counts
        or quality.table_hashes != manifest.table_hashes
        or quality.rag_baseline != manifest.rag_baseline
    ):
        raise BuildIntegrityError("schema-v2 quality report does not match build manifest")

    from elden_rag.storage.detail_repository import DetailReadOnlyRepository

    with DetailReadOnlyRepository.open_manifest(manifest_path) as repository:
        actual_counts = repository.counts()
        for table, expected in manifest.counts.items():
            if table in actual_counts and actual_counts[table] != expected:
                raise BuildIntegrityError(
                    f"schema-v2 repository count mismatch for {table}: "
                    f"{actual_counts[table]} != {expected}"
                )

    current_payload = {
        "schema_version": DETAIL_DATABASE_SCHEMA_VERSION,
        "active_build_id": build_id,
        "database_path": manifest.database_path,
        "build_manifest_path": f"{build_id}/build-manifest.json",
        "quality_report_path": manifest.quality_report_path,
        "database_sha256": manifest.database_sha256,
        "manifest_sha256": manifest.manifest_sha256,
        "quality_report_sha256": manifest.quality_report_sha256,
        "options": manifest.options,
        "rag_baseline": manifest.rag_baseline,
    }
    root.mkdir(parents=True, exist_ok=True)
    current_path = root / "current-manifest.json"
    current_temp = root / f".current-manifest-{build_id}.tmp"
    try:
        current_temp.write_text(
            _canonical(current_payload) + "\n",
            encoding="utf-8",
            newline="\n",
        )
        os.replace(current_temp, current_path)
    finally:
        current_temp.unlink(missing_ok=True)
    return current_path


def build_detail_sqlite(
    p0_root: Path | str = _ROOT / "data" / "p0",
    documents_path: Path | str = _ROOT / "data" / "normalized" / "documents.jsonl",
    schema_path: Path | str = _ROOT / "schemas" / "p0.schema.json",
    rag_build_dir: Path | str = _ROOT / "artifacts" / "rag" / "p1-4529453fc01e697b",
    output_root: Path | str | None = None,
    **kwargs: Any,
) -> DetailSQLiteBuildResult:
    return DetailSQLiteBuilder(
        p0_root=p0_root,
        documents_path=documents_path,
        schema_path=schema_path,
        rag_build_dir=rag_build_dir,
        output_root=output_root,
        **kwargs,
    ).build()


class CraftingSQLiteBuilder(DetailSQLiteBuilder):
    """Schema-v2 builder with the complete reviewed crafting projection."""

    def __init__(self, *args: Any, **kwargs: Any) -> None:
        kwargs["include_crafting"] = True
        super().__init__(*args, **kwargs)


RecipeSQLiteBuilder = CraftingSQLiteBuilder
CraftingDetailSQLiteBuilder = CraftingSQLiteBuilder


def build_crafting_sqlite(
    p0_root: Path | str = _ROOT / "data" / "p0",
    documents_path: Path | str = _ROOT / "data" / "normalized" / "documents.jsonl",
    schema_path: Path | str = _ROOT / "schemas" / "p0.schema.json",
    rag_build_dir: Path | str = _ROOT / "artifacts" / "rag" / "p1-4529453fc01e697b",
    output_root: Path | str | None = None,
    **kwargs: Any,
) -> DetailSQLiteBuildResult:
    return CraftingSQLiteBuilder(
        p0_root=p0_root,
        documents_path=documents_path,
        schema_path=schema_path,
        rag_build_dir=rag_build_dir,
        output_root=output_root,
        **kwargs,
    ).build()


build_recipe_sqlite = build_crafting_sqlite


__all__ = [
    "DETAIL_QUALITY_SCHEMA_VERSION",
    "DetailDataQualityReport",
    "DetailSQLiteBuildManifest",
    "DetailSQLiteBuildResult",
    "DetailSQLiteBuilder",
    "CraftingDetailSQLiteBuilder",
    "CraftingSQLiteBuilder",
    "RecipeSQLiteBuilder",
    "build_detail_sqlite",
    "build_crafting_sqlite",
    "build_recipe_sqlite",
    "activate_detail_build",
]
