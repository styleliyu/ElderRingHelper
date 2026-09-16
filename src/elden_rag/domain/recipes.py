"""Strict contracts for the reviewed schema-v2 crafting projection.

The recipe JSONL files are already reviewed structured data.  These models
keep their stable IDs, positive quantities, explicit unlock state and bounded
provenance without turning an English Paramdex hint into a translated fact.
"""

from __future__ import annotations

from collections.abc import Mapping
from typing import Any, Literal

from pydantic import Field, StrictInt, StrictStr, model_validator

from elden_rag.domain.p0 import Entity, StrictModel


RECIPE_SCHEMA_VERSION = 1
RECIPE_GAME_VERSION = "1.17.1"
RECIPE_RELATION_TYPE = "crafts_into"

RecipeUnlockStatus = Literal["not_required", "unmapped", "mapped"]
RecipeVisibility = Literal["local_only", "public_only"]


class RecipeSourceRef(StrictModel):
    """A source row marker retained for build-time recipe audit.

    This is intentionally not a filesystem reference.  The builder records
    the reviewed input artifact separately, while this compact marker lets a
    recipe or edge point back to the source row that produced it.
    """

    table: StrictStr = Field(min_length=1)
    row_id: StrictStr = Field(min_length=1)
    material_set_id: StrictStr | None = Field(default=None, min_length=1)
    source_id: StrictStr = Field(default="detail-recipes", min_length=1)
    revision: StrictStr = Field(default="unversioned", min_length=1)
    captured_at: StrictStr = Field(default="unknown", min_length=1)
    game_version: StrictStr = Field(default=RECIPE_GAME_VERSION, min_length=1)
    visibility: RecipeVisibility = "local_only"


class RecipeIngredient(StrictModel):
    """One positive material quantity required by a recipe."""

    entity_id: StrictStr = Field(pattern=r"^er:[^:]+:.+$")
    game_id: StrictStr = Field(min_length=1)
    material_category_code: StrictInt = Field(ge=0)
    name_en: StrictStr | None = Field(default=None, min_length=1)
    name_zh: StrictStr | None = Field(default=None, min_length=1)
    quantity: StrictInt = Field(gt=0)

    @model_validator(mode="after")
    def require_a_name(self) -> "RecipeIngredient":
        if not self.name_en and not self.name_zh:
            raise ValueError("recipe ingredients must have a name")
        return self


class Recipe(StrictModel):
    """One aggregate recipe row used for product-to-material lookup."""

    schema_version: Literal[1] = 1
    recipe_id: StrictStr = Field(pattern=r"^er:recipe:.+$")
    output_entity_id: StrictStr = Field(pattern=r"^er:[^:]+:.+$")
    output_game_id: StrictStr = Field(min_length=1)
    output_name_en: StrictStr | None = Field(default=None, min_length=1)
    output_name_zh: StrictStr | None = Field(default=None, min_length=1)
    output_quantity: StrictInt = Field(gt=0)
    ingredients: tuple[RecipeIngredient, ...] = Field(min_length=1)
    game_version: StrictStr = Field(default=RECIPE_GAME_VERSION, min_length=1)
    unlock_event_flag: StrictInt | None = Field(default=None, ge=0)
    unlock_status: RecipeUnlockStatus = "not_required"
    unlock_entity_id: StrictStr | None = Field(default=None, pattern=r"^er:[^:]+:.+$")
    # Retained as an audit hint only.  It is never used as a Chinese note or
    # persisted by the public crafting projection.
    unlock_hint_en: StrictStr | None = Field(default=None, min_length=1)
    visibility: RecipeVisibility = "local_only"
    source_refs: tuple[RecipeSourceRef, ...] = Field(min_length=1)

    @model_validator(mode="before")
    @classmethod
    def derive_unlock_status(cls, value: Any) -> Any:
        if not isinstance(value, Mapping):
            return value
        payload = dict(value)
        if "unlock_status" not in payload:
            payload["unlock_status"] = (
                "unmapped" if payload.get("unlock_event_flag") is not None else "not_required"
            )
        return payload

    @model_validator(mode="after")
    def validate_recipe_contract(self) -> "Recipe":
        if not self.output_name_en and not self.output_name_zh:
            raise ValueError("recipes must have an output name")
        ingredient_ids = tuple(item.entity_id for item in self.ingredients)
        if len(set(ingredient_ids)) != len(ingredient_ids):
            raise ValueError("a recipe must not repeat a material entity")
        if self.unlock_event_flag is None:
            if self.unlock_status != "not_required" or self.unlock_entity_id is not None:
                raise ValueError("recipes without an event flag must be not_required")
        elif self.unlock_status == "not_required":
            raise ValueError("recipes with an event flag cannot be not_required")
        if self.unlock_status == "mapped" and self.unlock_entity_id is None:
            raise ValueError("mapped unlocks require an unlock entity")
        if self.unlock_status != "mapped" and self.unlock_entity_id is not None:
            raise ValueError("only mapped unlocks may have an unlock entity")
        return self


class RecipeEdge(StrictModel):
    """One material-to-product edge with the recipe's output quantity."""

    schema_version: Literal[1] = 1
    relation_id: StrictStr = Field(pattern=r"^er:recipe:.+:ingredient:[1-9][0-9]*$")
    recipe_id: StrictStr = Field(pattern=r"^er:recipe:.+$")
    relation_type: Literal["crafts_into"] = RECIPE_RELATION_TYPE
    source_entity_id: StrictStr = Field(pattern=r"^er:[^:]+:.+$")
    target_entity_id: StrictStr = Field(pattern=r"^er:[^:]+:.+$")
    quantity: StrictInt = Field(gt=0)
    output_quantity: StrictInt = Field(gt=0)
    game_version: StrictStr = Field(default=RECIPE_GAME_VERSION, min_length=1)
    unlock_event_flag: StrictInt | None = Field(default=None, ge=0)
    visibility: RecipeVisibility = "local_only"
    source_refs: tuple[RecipeSourceRef, ...] = Field(min_length=1)

    @property
    def source_ref(self) -> RecipeSourceRef:
        """Compatibility accessor for the singular source in the JSONL edge."""

        return self.source_refs[0]


class RecipeMaterial(StrictModel):
    """A de-duplicated material identity used by reverse lookups."""

    entity_id: StrictStr = Field(pattern=r"^er:[^:]+:.+$")
    game_id: StrictStr = Field(min_length=1)
    material_category_code: StrictInt = Field(ge=0)
    name_en: StrictStr | None = Field(default=None, min_length=1)
    name_zh: StrictStr | None = Field(default=None, min_length=1)
    source_refs: tuple[RecipeSourceRef, ...] = Field(min_length=1)

    @model_validator(mode="after")
    def require_a_name(self) -> "RecipeMaterial":
        if not self.name_en and not self.name_zh:
            raise ValueError("materials must have a name")
        return self


class RecipeAmmoCandidate(StrictModel):
    """A normalized supplement for one of the 39 missing weapon entities."""

    candidate_entity_id: StrictStr = Field(pattern=r"^er:weapon:.+$")
    game_id: StrictStr = Field(pattern=r"^Weapon:.+$")
    name_en: StrictStr = Field(min_length=1)
    name_zh: StrictStr = Field(min_length=1)
    reason: StrictStr = Field(min_length=1)
    recipe_id: StrictStr = Field(pattern=r"^er:recipe:.+$")
    suggested_subcategory: Literal["ammo"] = "ammo"
    detail_subcategory: Literal["arrow", "bolt"]
    source_refs: tuple[RecipeSourceRef, ...] = Field(min_length=1)

    @property
    def entity_id(self) -> str:
        return self.candidate_entity_id


class RecipeImportManifest(StrictModel):
    """Hashes and counts for the three reviewed recipe input files."""

    schema_version: Literal[1] = 1
    game_version: StrictStr = Field(min_length=1)
    source_manifest_sha256: StrictStr = Field(pattern=r"^[0-9a-f]{64}$")
    recipes_sha256: StrictStr = Field(pattern=r"^[0-9a-f]{64}$")
    recipe_edges_sha256: StrictStr = Field(pattern=r"^[0-9a-f]{64}$")
    unlinked_outputs_sha256: StrictStr = Field(pattern=r"^[0-9a-f]{64}$")
    recipe_records: int = Field(ge=0)
    edge_records: int = Field(ge=0)
    material_records: int = Field(ge=0)
    output_records: int = Field(ge=0)
    supplemental_ammo_records: int = Field(ge=0)
    unlock_flag_records: int = Field(ge=0)


class RecipeImportRejection(StrictModel):
    """Bounded record-level diagnostics returned by the importer."""

    record_id: StrictStr = Field(min_length=1)
    reason: StrictStr = Field(min_length=1)


class RecipeImportResult(StrictModel):
    """Normalized recipes, edges, materials and entity supplements."""

    schema_version: Literal[1] = 1
    recipes: tuple[Recipe, ...] = ()
    edges: tuple[RecipeEdge, ...] = ()
    materials: tuple[RecipeMaterial, ...] = ()
    supplemental_entities: tuple[Entity, ...] = ()
    ammo_candidates: tuple[RecipeAmmoCandidate, ...] = ()
    manifest: RecipeImportManifest
    counts: dict[str, int] = Field(default_factory=dict)
    rejected: tuple[RecipeImportRejection, ...] = ()

    @property
    def recipe_edges(self) -> tuple[RecipeEdge, ...]:
        return self.edges

    @property
    def ammo_entities(self) -> tuple[Entity, ...]:
        return self.supplemental_entities


CraftingRecipe = Recipe
CraftingIngredient = RecipeIngredient
CraftingEdge = RecipeEdge
CraftingMaterial = RecipeMaterial


__all__ = [
    "CraftingEdge",
    "CraftingIngredient",
    "CraftingMaterial",
    "CraftingRecipe",
    "RECIPE_GAME_VERSION",
    "RECIPE_RELATION_TYPE",
    "RECIPE_SCHEMA_VERSION",
    "Recipe",
    "RecipeAmmoCandidate",
    "RecipeEdge",
    "RecipeImportManifest",
    "RecipeImportRejection",
    "RecipeImportResult",
    "RecipeIngredient",
    "RecipeMaterial",
    "RecipeSourceRef",
    "RecipeUnlockStatus",
    "RecipeVisibility",
]
