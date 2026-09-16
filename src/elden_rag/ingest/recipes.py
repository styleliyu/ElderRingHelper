"""Validated import of the reviewed schema-v2 recipe projection."""

from __future__ import annotations

from collections import OrderedDict
from collections.abc import Iterable, Mapping
from datetime import date
import hashlib
import json
from pathlib import Path
from typing import Any, Literal

from pydantic import Field, StrictInt, StrictStr, ValidationError

from elden_rag.domain.p0 import Entity, SourceRef, StrictModel
from elden_rag.domain.recipes import (
    RECIPE_GAME_VERSION,
    Recipe,
    RecipeAmmoCandidate,
    RecipeEdge,
    RecipeImportManifest,
    RecipeImportRejection,
    RecipeImportResult,
    RecipeMaterial,
    RecipeSourceRef,
)


_ROOT = Path(__file__).resolve().parents[3]
_DEFAULT_RECIPES = _ROOT / "data" / "sources" / "detail-structured" / "recipes.jsonl"
_DEFAULT_EDGES = _ROOT / "data" / "sources" / "detail-structured" / "recipe_edges.jsonl"
_DEFAULT_UNLINKED = (
    _ROOT / "data" / "sources" / "detail-structured" / "unlinked_recipe_outputs.jsonl"
)
_DEFAULT_SOURCE_MANIFEST = (
    _ROOT / "data" / "sources" / "detail-structured" / "source_manifest.json"
)
_RECIPE_OUTPUT_KEYS = ("recipes.jsonl", "recipe_edges.jsonl", "unlinked_recipe_outputs.jsonl")
_SOURCE_LICENSE = "用户本地结构化详情数据；仅限本地使用，不重新分发完整参数或本地记录。"
_SOURCE_RESTRICTIONS = "仅限本地详情构建与审计；不得把本地参数或内部记录标识发布到 public-demo。"


class RecipeImportError(ValueError):
    """Raised when a recipe input manifest or cross-file invariant is invalid."""


class _RawRecipeEdge(StrictModel):
    schema_version: Literal[1]
    quantity: StrictInt = Field(gt=0)
    recipe_id: StrictStr = Field(pattern=r"^er:recipe:.+$")
    relation_id: StrictStr = Field(pattern=r"^er:recipe:.+:ingredient:[1-9][0-9]*$")
    relation_type: Literal["crafts_into"]
    source_entity_id: StrictStr = Field(pattern=r"^er:[^:]+:.+$")
    target_entity_id: StrictStr = Field(pattern=r"^er:[^:]+:.+$")
    source_ref: RecipeSourceRef
    unlock_event_flag: StrictInt | None = Field(default=None, ge=0)


class _RawAmmoCandidate(StrictModel):
    schema_version: Literal[1]
    candidate_entity_id: StrictStr = Field(pattern=r"^er:weapon:.+$")
    game_id: StrictStr = Field(pattern=r"^Weapon:.+$")
    name_en: StrictStr = Field(min_length=1)
    name_zh: StrictStr = Field(min_length=1)
    reason: StrictStr = Field(min_length=1)
    recipe_id: StrictStr = Field(pattern=r"^er:recipe:.+$")
    suggested_subcategory: Literal["ammo"]


class RecipeImporter:
    """Load recipe aggregates and edges with deterministic cross-file checks.

    The importer accepts an optional P0 entity sequence.  When supplied it
    verifies that all 108 materials and all existing outputs are connected;
    the 39 rows in ``unlinked_recipe_outputs.jsonl`` become supplemental
    ``weapon`` entities with ``arrow``/``bolt`` subcategories.
    """

    def __init__(
        self,
        recipes_path: Path | str = _DEFAULT_RECIPES,
        recipe_edges_path: Path | str = _DEFAULT_EDGES,
        unlinked_outputs_path: Path | str = _DEFAULT_UNLINKED,
        source_manifest_path: Path | str = _DEFAULT_SOURCE_MANIFEST,
        *,
        game_version: str = RECIPE_GAME_VERSION,
        verify_hash: bool = True,
    ) -> None:
        self.recipes_path = Path(recipes_path).resolve()
        self.recipe_edges_path = Path(recipe_edges_path).resolve()
        self.unlinked_outputs_path = Path(unlinked_outputs_path).resolve()
        self.source_manifest_path = Path(source_manifest_path).resolve()
        self.game_version = str(game_version).strip()
        if self.game_version != RECIPE_GAME_VERSION:
            raise ValueError(f"recipe importer only supports game version {RECIPE_GAME_VERSION}")
        self.verify_hash = bool(verify_hash)
        self._raw_manifest: dict[str, Any] | None = None
        self._file_hashes: dict[str, str] = {}
        self._captured_at = "unknown"

    @property
    def source_manifest(self) -> dict[str, Any]:
        if self._raw_manifest is None:
            self._load_input_manifest()
        return dict(self._raw_manifest or {})

    @property
    def source_paths(self) -> tuple[Path, ...]:
        return (
            self.recipes_path,
            self.recipe_edges_path,
            self.unlinked_outputs_path,
            self.source_manifest_path,
        )

    @property
    def input_manifest(self) -> RecipeImportManifest:
        if not self._file_hashes:
            self._load_input_manifest()
        return RecipeImportManifest(
            game_version=self.game_version,
            source_manifest_sha256=_sha256(self.source_manifest_path),
            recipes_sha256=self._file_hashes["recipes.jsonl"],
            recipe_edges_sha256=self._file_hashes["recipe_edges.jsonl"],
            unlinked_outputs_sha256=self._file_hashes["unlinked_recipe_outputs.jsonl"],
            recipe_records=self._declared_records("recipes.jsonl"),
            edge_records=self._declared_records("recipe_edges.jsonl"),
            material_records=0,
            output_records=0,
            supplemental_ammo_records=self._declared_records("unlinked_recipe_outputs.jsonl"),
            unlock_flag_records=0,
        )

    @property
    def source_refs(self) -> tuple[SourceRef, ...]:
        """Return safe, repo-relative provenance rows for source-catalog insertion."""

        if not self._file_hashes:
            self._load_input_manifest()
        return tuple(
            self._source_ref(name, self._file_hashes[name])
            for name in _RECIPE_OUTPUT_KEYS
        )

    def load(
        self,
        entities: Iterable[Entity | Mapping[str, Any]] | None = None,
    ) -> RecipeImportResult:
        self._load_input_manifest()
        existing_ids = self._entity_ids(entities)
        rejected: list[RecipeImportRejection] = []

        recipes: list[Recipe] = []
        recipe_ids: set[str] = set()
        output_ids: set[str] = set()
        for line, payload in self._read_jsonl(self.recipes_path, "recipes.jsonl"):
            try:
                enriched = dict(payload)
                enriched["game_version"] = self.game_version
                enriched["source_refs"] = self._recipe_source_refs(
                    payload.get("source_refs"), "recipes.jsonl"
                )
                recipe = Recipe.model_validate(enriched)
                if recipe.recipe_id in recipe_ids:
                    raise RecipeImportError("duplicate recipe_id")
                if recipe.output_entity_id in output_ids:
                    raise RecipeImportError("duplicate recipe output entity")
                recipe_ids.add(recipe.recipe_id)
                output_ids.add(recipe.output_entity_id)
                recipes.append(recipe)
            except (ValidationError, RecipeImportError, TypeError, ValueError) as exc:
                rejected.append(
                    RecipeImportRejection(
                        record_id=str(payload.get("recipe_id") or f"line:{line}"),
                        reason=f"recipes.jsonl:{line}: {exc}",
                    )
                )

        recipes_by_id = {recipe.recipe_id: recipe for recipe in recipes}
        edges: list[RecipeEdge] = []
        edge_ids: set[str] = set()
        edge_keys: set[tuple[str, str]] = set()
        for line, payload in self._read_jsonl(self.recipe_edges_path, "recipe_edges.jsonl"):
            try:
                raw = _RawRecipeEdge.model_validate(payload)
                if raw.relation_id in edge_ids:
                    raise RecipeImportError("duplicate relation_id")
                recipe = recipes_by_id.get(raw.recipe_id)
                if recipe is None:
                    raise RecipeImportError("edge references an unknown recipe")
                if raw.target_entity_id != recipe.output_entity_id:
                    raise RecipeImportError("edge target does not match recipe output")
                if raw.unlock_event_flag != recipe.unlock_event_flag:
                    raise RecipeImportError("edge unlock flag does not match recipe")
                key = (raw.recipe_id, raw.source_entity_id)
                if key in edge_keys:
                    raise RecipeImportError("recipe repeats a material edge")
                edge = RecipeEdge(
                    relation_id=raw.relation_id,
                    recipe_id=raw.recipe_id,
                    relation_type=raw.relation_type,
                    source_entity_id=raw.source_entity_id,
                    target_entity_id=raw.target_entity_id,
                    quantity=raw.quantity,
                    output_quantity=recipe.output_quantity,
                    game_version=self.game_version,
                    unlock_event_flag=raw.unlock_event_flag,
                    source_refs=(
                        self._edge_source_ref(raw.source_ref, "recipe_edges.jsonl"),
                    ),
                )
                edge_ids.add(edge.relation_id)
                edge_keys.add(key)
                edges.append(edge)
            except (ValidationError, RecipeImportError, TypeError, ValueError) as exc:
                rejected.append(
                    RecipeImportRejection(
                        record_id=str(payload.get("relation_id") or f"line:{line}"),
                        reason=f"recipe_edges.jsonl:{line}: {exc}",
                    )
                )

        edges_by_recipe: dict[str, list[RecipeEdge]] = {}
        for edge in edges:
            edges_by_recipe.setdefault(edge.recipe_id, []).append(edge)
        valid_recipes: list[Recipe] = []
        valid_recipe_ids: set[str] = set()
        for recipe in sorted(recipes, key=lambda item: item.recipe_id):
            actual = edges_by_recipe.get(recipe.recipe_id, [])
            expected = {
                (ingredient.entity_id, recipe.output_entity_id, ingredient.quantity)
                for ingredient in recipe.ingredients
            }
            observed = {
                (edge.source_entity_id, edge.target_entity_id, edge.quantity)
                for edge in actual
            }
            if expected != observed or len(actual) != len(recipe.ingredients):
                rejected.append(
                    RecipeImportRejection(
                        record_id=recipe.recipe_id,
                        reason="recipe ingredients and recipe_edges.jsonl are not a mirror",
                    )
                )
                continue
            valid_recipes.append(recipe)
            valid_recipe_ids.add(recipe.recipe_id)
        recipes = valid_recipes
        edges = [edge for edge in edges if edge.recipe_id in valid_recipe_ids]
        output_ids = {recipe.output_entity_id for recipe in recipes}

        candidates: list[RecipeAmmoCandidate] = []
        candidate_ids: set[str] = set()
        for line, payload in self._read_jsonl(
            self.unlinked_outputs_path, "unlinked_recipe_outputs.jsonl"
        ):
            try:
                raw = _RawAmmoCandidate.model_validate(payload)
                if raw.candidate_entity_id in candidate_ids:
                    raise RecipeImportError("duplicate candidate entity")
                if raw.candidate_entity_id in existing_ids:
                    raise RecipeImportError("candidate is already present in the P0 entity catalog")
                if raw.candidate_entity_id not in output_ids:
                    raise RecipeImportError("candidate is not a recipe output")
                recipe = next(
                    recipe
                    for recipe in recipes
                    if recipe.recipe_id == raw.recipe_id
                )
                if recipe.output_entity_id != raw.candidate_entity_id:
                    raise RecipeImportError("candidate recipe does not produce the candidate entity")
                detail_subcategory = _ammo_subcategory(raw.name_en)
                source_ref = self._recipe_source_ref_for_candidate(raw.candidate_entity_id)
                candidate = RecipeAmmoCandidate(
                    candidate_entity_id=raw.candidate_entity_id,
                    game_id=raw.game_id,
                    name_en=raw.name_en,
                    name_zh=raw.name_zh,
                    reason=raw.reason,
                    recipe_id=raw.recipe_id,
                    suggested_subcategory=raw.suggested_subcategory,
                    detail_subcategory=detail_subcategory,
                    source_refs=(source_ref,),
                )
                candidate_ids.add(candidate.candidate_entity_id)
                candidates.append(candidate)
            except (ValidationError, RecipeImportError, TypeError, ValueError, StopIteration) as exc:
                rejected.append(
                    RecipeImportRejection(
                        record_id=str(payload.get("candidate_entity_id") or f"line:{line}"),
                        reason=f"unlinked_recipe_outputs.jsonl:{line}: {exc}",
                    )
                )

        if existing_ids:
            missing_materials = sorted(
                {
                    ingredient.entity_id
                    for recipe in recipes
                    for ingredient in recipe.ingredients
                    if ingredient.entity_id not in existing_ids
                }
            )
            if missing_materials:
                rejected.append(
                    RecipeImportRejection(
                        record_id="entity-catalog",
                        reason="recipe materials missing from P0 entities: " + ", ".join(missing_materials[:5]),
                    )
                )
            missing_outputs = sorted(output_ids - existing_ids - candidate_ids)
            if missing_outputs:
                rejected.append(
                    RecipeImportRejection(
                        record_id="entity-catalog",
                        reason="recipe outputs missing from P0 and candidate catalogs: "
                        + ", ".join(missing_outputs[:5]),
                    )
                )

        materials = self._materials(recipes)
        supplements = tuple(
            self._supplemental_entity(candidate) for candidate in sorted(candidates, key=lambda item: item.entity_id)
        )
        recipes = sorted(recipes, key=lambda item: item.recipe_id)
        edges = sorted(edges, key=lambda item: item.relation_id)
        candidates = sorted(candidates, key=lambda item: item.entity_id)
        manifest_seed = self.input_manifest
        manifest = manifest_seed.model_copy(
            update={
                "material_records": len(materials),
                "output_records": len(output_ids),
                "supplemental_ammo_records": len(supplements),
                "unlock_flag_records": sum(
                    recipe.unlock_event_flag is not None for recipe in recipes
                ),
            }
        )
        counts = {
            "recipes": len(recipes),
            "recipe_edges": len(edges),
            "materials": len(materials),
            "outputs": len(output_ids),
            "existing_outputs": len(output_ids - candidate_ids),
            "supplemental_ammo": len(supplements),
            "unmapped_unlocks": sum(
                recipe.unlock_status == "unmapped" for recipe in recipes
            ),
            "rejected": len(rejected),
        }
        return RecipeImportResult(
            recipes=tuple(recipes),
            edges=tuple(edges),
            materials=tuple(materials),
            supplemental_entities=supplements,
            ammo_candidates=tuple(candidates),
            manifest=manifest,
            counts=counts,
            rejected=tuple(sorted(rejected, key=lambda item: (item.record_id, item.reason))),
        )

    import_records = load
    load_records = load

    def _load_input_manifest(self) -> None:
        try:
            raw = json.loads(self.source_manifest_path.read_text(encoding="utf-8"))
        except (OSError, UnicodeError, json.JSONDecodeError) as exc:
            raise RecipeImportError(f"invalid recipe source manifest: {exc}") from exc
        if not isinstance(raw, dict) or raw.get("schema_version") != 1:
            raise RecipeImportError("recipe source manifest must use schema_version=1")
        canonical = raw.get("canonical_source")
        canonical_hash = str(canonical.get("sha256") or "").lower() if isinstance(canonical, dict) else ""
        if len(canonical_hash) != 64:
            raise RecipeImportError("invalid canonical source hash")
        try:
            regulation_code = int(canonical.get("regulation_version_code", 0)) if isinstance(canonical, dict) else 0
        except (TypeError, ValueError):
            regulation_code = 0
        if regulation_code != 11711000:
            raise RecipeImportError("recipe source manifest is not regulation 1.17.1")
        outputs = raw.get("outputs")
        if not isinstance(outputs, dict):
            raise RecipeImportError("recipe source manifest has no outputs")
        paths = {
            "recipes.jsonl": self.recipes_path,
            "recipe_edges.jsonl": self.recipe_edges_path,
            "unlinked_recipe_outputs.jsonl": self.unlinked_outputs_path,
        }
        hashes: dict[str, str] = {}
        for name, path in paths.items():
            descriptor = outputs.get(name)
            if not isinstance(descriptor, dict):
                raise RecipeImportError(f"recipe source manifest has no descriptor for {name}")
            expected_hash = str(descriptor.get("sha256") or "").lower()
            expected_records = descriptor.get("records")
            if len(expected_hash) != 64:
                raise RecipeImportError(f"invalid source hash for {name}")
            if type(expected_records) is not int or expected_records < 0:
                raise RecipeImportError(f"invalid source record count for {name}")
            if not path.is_file():
                raise RecipeImportError(f"missing recipe input: {path}")
            actual_hash = _sha256(path)
            if self.verify_hash and actual_hash != expected_hash:
                raise RecipeImportError(f"hash mismatch for {name}")
            actual_records = sum(1 for line in path.read_text(encoding="utf-8").splitlines() if line.strip())
            if actual_records != expected_records:
                raise RecipeImportError(
                    f"row count mismatch for {name}: {actual_records} != {expected_records}"
                )
            hashes[name] = actual_hash
        self._raw_manifest = raw
        self._file_hashes = hashes
        self._captured_at = str(raw.get("generated_at") or "unknown")[:10]

    def _declared_records(self, name: str) -> int:
        outputs = self.source_manifest.get("outputs", {})
        descriptor = outputs.get(name, {}) if isinstance(outputs, dict) else {}
        return int(descriptor.get("records", 0))

    @staticmethod
    def _entity_ids(
        entities: Iterable[Entity | Mapping[str, Any]] | None,
    ) -> set[str]:
        if entities is None:
            return set()
        result: set[str] = set()
        for entity in entities:
            value = entity.get("entity_id") if isinstance(entity, Mapping) else entity.entity_id
            if value:
                result.add(str(value))
        return result

    def _read_jsonl(self, path: Path, role: str) -> tuple[tuple[int, dict[str, Any]], ...]:
        try:
            lines = path.read_text(encoding="utf-8").splitlines()
        except (OSError, UnicodeError) as exc:
            raise RecipeImportError(f"cannot read {role}: {exc}") from exc
        result: list[tuple[int, dict[str, Any]]] = []
        for line_number, line in enumerate(lines, 1):
            if not line.strip():
                continue
            try:
                payload = json.loads(line)
            except json.JSONDecodeError as exc:
                raise RecipeImportError(f"invalid JSON in {role}:{line_number}: {exc}") from exc
            if not isinstance(payload, dict):
                raise RecipeImportError(f"record in {role}:{line_number} must be an object")
            result.append((line_number, payload))
        return tuple(result)

    def _recipe_source_refs(self, value: Any, artifact: str) -> tuple[RecipeSourceRef, ...]:
        if not isinstance(value, (list, tuple)):
            raise RecipeImportError("source_refs must be a non-empty array")
        result: list[RecipeSourceRef] = []
        for item in value:
            if not isinstance(item, Mapping):
                raise RecipeImportError("source_refs entries must be objects")
            payload = dict(item)
            payload.update(
                {
                    "source_id": "detail-recipes",
                    "revision": "sha256:" + self._file_hashes[artifact],
                    "captured_at": self._captured_at,
                    "game_version": self.game_version,
                }
            )
            result.append(RecipeSourceRef.model_validate(payload))
        return tuple(result)

    def _edge_source_ref(self, value: RecipeSourceRef, artifact: str) -> RecipeSourceRef:
        return RecipeSourceRef(
            table=value.table,
            row_id=value.row_id,
            material_set_id=value.material_set_id,
            source_id="detail-recipes",
            revision="sha256:" + self._file_hashes[artifact],
            captured_at=self._captured_at,
            game_version=self.game_version,
        )

    def _recipe_source_ref_for_candidate(self, entity_id: str) -> RecipeSourceRef:
        return RecipeSourceRef(
            table="unlinked_recipe_outputs",
            row_id=entity_id,
            source_id="detail-recipes",
            revision="sha256:" + self._file_hashes["unlinked_recipe_outputs.jsonl"],
            captured_at=self._captured_at,
            game_version=self.game_version,
        )

    def _source_ref(self, name: str, digest: str) -> SourceRef:
        source_id = {
            "recipes.jsonl": "detail_recipes",
            "recipe_edges.jsonl": "detail_recipe_edges",
            "unlinked_recipe_outputs.jsonl": "detail_recipe_ammo_candidates",
        }[name]
        return SourceRef(
            source_id=source_id,
            kind="fact",
            path="data/sources/detail-structured/" + name,
            revision="sha256:" + digest,
            captured_at=_as_date(self._captured_at),
            game_version=self.game_version,
            license=_SOURCE_LICENSE,
            usage_restrictions=_SOURCE_RESTRICTIONS,
        )

    def _materials(self, recipes: Iterable[Recipe]) -> tuple[RecipeMaterial, ...]:
        material_map: OrderedDict[str, RecipeMaterial] = OrderedDict()
        refs_by_id: dict[str, list[RecipeSourceRef]] = {}
        for recipe in recipes:
            for ingredient in recipe.ingredients:
                refs_by_id.setdefault(ingredient.entity_id, []).extend(recipe.source_refs)
                previous = material_map.get(ingredient.entity_id)
                if previous is not None:
                    if (
                        previous.game_id != ingredient.game_id
                        or previous.material_category_code != ingredient.material_category_code
                        or previous.name_en != ingredient.name_en
                        or previous.name_zh != ingredient.name_zh
                    ):
                        raise RecipeImportError(
                            f"material identity fields conflict for {ingredient.entity_id}"
                        )
                    continue
                material_map[ingredient.entity_id] = RecipeMaterial(
                    entity_id=ingredient.entity_id,
                    game_id=ingredient.game_id,
                    material_category_code=ingredient.material_category_code,
                    name_en=ingredient.name_en,
                    name_zh=ingredient.name_zh,
                    source_refs=recipe.source_refs,
                )
        result: list[RecipeMaterial] = []
        for entity_id, material in material_map.items():
            unique_refs = _unique_source_refs(refs_by_id[entity_id])
            result.append(material.model_copy(update={"source_refs": unique_refs}))
        return tuple(sorted(result, key=lambda item: item.entity_id))

    def _supplemental_entity(self, candidate: RecipeAmmoCandidate) -> Entity:
        source = self._source_ref(
            "unlinked_recipe_outputs.jsonl",
            self._file_hashes["unlinked_recipe_outputs.jsonl"],
        )
        return Entity(
            schema_version=1,
            entity_id=candidate.entity_id,
            game_id=candidate.game_id,
            entity_type="weapon",
            subcategory=candidate.detail_subcategory,
            name_zh=candidate.name_zh,
            name_en=candidate.name_en,
            aliases=(),
            identity_id=None,
            form_id=None,
            identity_primary=False,
            shared_aliases=(),
            form_aliases=(),
            evidence_aliases=(),
            evidence_document_ids=(),
            is_dlc=False,
            description=None,
            verification_status="verified_by_game_id",
            source_refs=(source,),
        )


def _ammo_subcategory(name_en: str) -> Literal["arrow", "bolt"]:
    value = name_en.casefold()
    has_arrow = "arrow" in value
    has_bolt = "bolt" in value
    if has_arrow == has_bolt:
        raise RecipeImportError("ammo name must identify exactly one arrow/bolt subclass")
    return "arrow" if has_arrow else "bolt"


def _unique_source_refs(values: Iterable[RecipeSourceRef]) -> tuple[RecipeSourceRef, ...]:
    result: list[RecipeSourceRef] = []
    seen: set[str] = set()
    for value in values:
        key = value.model_dump_json()
        if key not in seen:
            result.append(value)
            seen.add(key)
    return tuple(result)


def _as_date(value: str) -> date:
    try:
        return date.fromisoformat(value)
    except ValueError:
        return date(2026, 1, 1)


def _sha256(path: Path) -> str:
    digest = hashlib.sha256()
    with path.open("rb") as handle:
        for block in iter(lambda: handle.read(1024 * 1024), b""):
            digest.update(block)
    return digest.hexdigest()


RecipeManifestImporter = RecipeImporter
CraftingImporter = RecipeImporter


def load_recipes(
    recipes_path: Path | str = _DEFAULT_RECIPES,
    recipe_edges_path: Path | str = _DEFAULT_EDGES,
    unlinked_outputs_path: Path | str = _DEFAULT_UNLINKED,
    source_manifest_path: Path | str = _DEFAULT_SOURCE_MANIFEST,
    *,
    entities: Iterable[Entity | Mapping[str, Any]] | None = None,
    **kwargs: Any,
) -> RecipeImportResult:
    """Convenience wrapper around :class:`RecipeImporter`."""

    return RecipeImporter(
        recipes_path,
        recipe_edges_path,
        unlinked_outputs_path,
        source_manifest_path,
        **kwargs,
    ).load(entities=entities)


__all__ = [
    "CraftingImporter",
    "RecipeImportError",
    "RecipeImporter",
    "RecipeManifestImporter",
    "load_recipes",
]
