"""Read and validate the optional sources of a schema-v2 detail projection."""

from __future__ import annotations

from datetime import date
from pathlib import Path
from typing import Any

from elden_rag.domain.build_inputs import (
    BuildInputError,
    CharacterReviews,
    DetailProjection,
    P0Snapshot,
)
from elden_rag.domain.p0 import Entity, SourceRef
from elden_rag.domain.quest_projection import QuestDetailImport
from elden_rag.ingest.character_reviews import CharacterReviewInputError, load_character_reviews
from elden_rag.ingest.detail_mechanics import DetailParamImporter
from elden_rag.ingest.enemies import EnemyParamImporter
from elden_rag.ingest.entry_enrichment import load_enrichments
from elden_rag.ingest.original_dialogue import read_original_dialogue, read_original_lore
from elden_rag.ingest.quest_detail import QuestDetailImporter
from elden_rag.ingest.recipes import RecipeImporter
from elden_rag.ingest.structured_data import StructuredDataImporter


_ROOT = Path(__file__).resolve().parents[3]


class DetailInputs:
    """Configure readers per builder and return one validated set of detail records."""

    def __init__(
        self,
        *,
        param_root: Path | str = _ROOT / "data" / "sources" / "eldenring-local-params",
        source_manifest_path: Path | str = _ROOT / "data" / "sources" / "detail-structured" / "source_manifest.json",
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
    ) -> None:
        self.enrichment_path = Path(enrichment_path).resolve() if enrichment_path else None
        self.original_dialogue_root = Path(original_dialogue_root).resolve() if original_dialogue_root else None
        self.original_lore_root = Path(original_lore_root).resolve() if original_lore_root else None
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
        overrides = {
            "recipes_path": recipes_path,
            "recipe_edges_path": recipe_edges_path,
            "unlinked_outputs_path": unlinked_outputs_path,
            "source_manifest_path": recipe_source_manifest_path,
        }
        if include_crafting or any(path is not None for path in overrides.values()):
            self.recipe_importer = RecipeImporter(
                verify_hash=verify_recipe_hash,
                **{key: path for key, path in overrides.items() if path},
            )

    def load(self, snapshot: P0Snapshot) -> tuple[DetailProjection, tuple[Path, ...]]:
        recipe_import = None
        entities = snapshot.entities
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
            merged = (*detail_import.records, *enemy_records)
            detail_import = detail_import.model_copy(update={
                "records": tuple(sorted(merged, key=lambda record: record.record_id)),
                "counts": {**detail_import.counts, "records": len(merged)},
            })
        quest_import = self.quest_importer.load(
            entities=entities,
            document_ids=(document.id for document in snapshot.documents),
        )
        reviews = self._character_reviews(snapshot, entities)
        rows, manifest, extra_paths = self._enrichments(snapshot, entities, quest_import)
        projection = DetailProjection(
            entities=entities,
            detail=detail_import,
            structured=structured_import,
            quests=quest_import,
            contexts=self.detail_importer.contexts,
            recipes=recipe_import,
            recipe_sources=self.recipe_importer.source_refs if self.recipe_importer is not None else (),
            enemy_manifest=self.enemy_importer.input_manifest if self.enemy_importer is not None else None,
            character_reviews=reviews,
            enrichment_rows=rows,
            enrichment_manifest=manifest,
        )
        return projection, self._source_paths(extra_paths)

    def local_source_ref(self) -> SourceRef:
        raw = self.detail_importer.source_manifest
        source = raw["canonical_source"]
        try:
            captured = date.fromisoformat(str(raw.get("generated_at") or "")[:10])
        except ValueError:
            captured = date(2026, 1, 1)
        return SourceRef(
            source_id="local_regulation",
            kind="fact",
            path="data/sources/eldenring-local-params",
            revision="sha256:" + str(source.get("sha256") or ""),
            captured_at=captured,
            game_version=self.detail_importer.game_version,
            license="游戏专有内容；参数定义由 WitchyBND/Paramdex 辅助解析",
            usage_restrictions="仅限用户个人学习和本地使用；不得重新分发完整参数或本地记录。",
        )

    def _character_reviews(
        self, snapshot: P0Snapshot, entities: tuple[Entity, ...],
    ) -> CharacterReviews | None:
        if self.character_review_paths is None:
            return None
        audit_root, classification_path, relation_path = self.character_review_paths
        try:
            return load_character_reviews(
                audit_root=audit_root,
                classification_path=classification_path,
                relation_path=relation_path,
                entities=entities,
                existing_relation_ids=(row.relationship_id for row in snapshot.relationships),
                existing_relation_endpoints={
                    row.relationship_id: (row.source_entity_id, row.target_entity_id)
                    for row in snapshot.relationships
                },
            )
        except CharacterReviewInputError as exc:
            raise BuildInputError(str(exc)) from exc

    def _enrichments(
        self, snapshot: P0Snapshot, entities: tuple[Entity, ...], quests: QuestDetailImport,
    ) -> tuple[tuple[tuple[str, str, str], ...], dict[str, Any] | None, list[Path]]:
        paths = [self.enrichment_path] if self.enrichment_path else []
        documents = {doc.id: doc.text for doc in snapshot.documents} if self.enrichment_path else {}
        originals = {}
        if self.original_dialogue_root:
            dialogue, _, _, manifest = read_original_dialogue(self.original_dialogue_root)
            paths.extend(self.original_dialogue_root / name for name in manifest)
            if self.enrichment_path:
                originals["original_dialogue_inputs"] = manifest
                documents.update(dialogue)
        if self.original_lore_root:
            lore, _, manifest = read_original_lore(self.original_lore_root)
            paths.extend(self.original_lore_root / name for name in manifest)
            if self.enrichment_path:
                originals["original_lore_inputs"] = manifest
                documents.update(lore)
        if self.enrichment_path is None:
            return (), None, paths
        owners = {quest.quest_id: set(quest.character_entity_ids) for quest in quests.questlines}
        rows, enrichment_manifest = load_enrichments(
            self.enrichment_path,
            {entity.entity_id for entity in entities},
            stages={stage.stage_id for stage in quests.quest_stages},
            documents=documents,
            stage_owners={stage.stage_id: owners.get(stage.quest_id, set()) for stage in quests.quest_stages},
        )
        enrichment_manifest.update(originals)
        return tuple(rows), enrichment_manifest, paths

    def _source_paths(self, extra: list[Path]) -> tuple[Path, ...]:
        paths = [self.detail_importer.source_manifest_path, *extra]
        paths.extend(self.detail_importer.table_paths)
        paths.extend(self.structured_importer.table_paths)
        if self.enemy_importer is not None:
            paths.extend(self.enemy_importer.source_paths)
        if self.recipe_importer is not None:
            paths.extend(self.recipe_importer.source_paths)
        return tuple(dict.fromkeys(paths))

    @staticmethod
    def _with_supplemental_entities(
        entities: tuple[Entity, ...], supplemental: tuple[Entity, ...]
    ) -> tuple[Entity, ...]:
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
