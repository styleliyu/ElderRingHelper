from __future__ import annotations

from pathlib import Path

import pytest
from pydantic import ValidationError

from elden_rag.domain.recipes import RecipeIngredient
from elden_rag.ingest.recipes import RecipeImporter
from elden_rag.domain.p0 import Entity


REPO_ROOT = Path(__file__).resolve().parents[3]


def _p0_entities() -> tuple[Entity, ...]:
    path = REPO_ROOT / "data" / "p0" / "entities.jsonl"
    return tuple(
        Entity.model_validate_json(line)
        for line in path.read_text(encoding="utf-8").splitlines()
        if line.strip()
    )


def test_reviewed_recipe_import_has_complete_linkage_and_ammo_supplements() -> None:
    result = RecipeImporter().load(entities=_p0_entities())

    assert result.counts == {
        "recipes": 187,
        "recipe_edges": 458,
        "materials": 108,
        "outputs": 187,
        "existing_outputs": 148,
        "supplemental_ammo": 39,
        "unmapped_unlocks": 181,
        "rejected": 0,
    }
    assert result.manifest.recipe_records == 187
    assert result.manifest.edge_records == 458
    assert result.manifest.material_records == 108
    assert result.manifest.output_records == 187
    assert result.manifest.supplemental_ammo_records == 39

    recipes_by_id = {recipe.recipe_id: recipe for recipe in result.recipes}
    assert len(recipes_by_id) == 187
    assert all(recipe.output_quantity > 0 for recipe in result.recipes)
    assert sum(recipe.unlock_event_flag is not None for recipe in result.recipes) == 181
    assert all(
        recipe.unlock_status == (
            "unmapped" if recipe.unlock_event_flag is not None else "not_required"
        )
        and recipe.unlock_entity_id is None
        for recipe in result.recipes
    )

    assert all(edge.quantity > 0 for edge in result.edges)
    assert all(edge.output_quantity == recipes_by_id[edge.recipe_id].output_quantity for edge in result.edges)
    assert all(edge.relation_type == "crafts_into" for edge in result.edges)
    assert len({material.entity_id for material in result.materials}) == 108

    assert len(result.supplemental_entities) == 39
    assert all(entity.entity_type == "weapon" for entity in result.supplemental_entities)
    assert {entity.subcategory for entity in result.supplemental_entities} == {"arrow", "bolt"}
    assert all(
        entity.entity_id.startswith("er:weapon:")
        and entity.subcategory in {"arrow", "bolt"}
        for entity in result.supplemental_entities
    )
    assert all("ammo" not in entity.entity_type for entity in result.supplemental_entities)


def test_recipe_quantities_are_strictly_positive_and_boolean_is_not_a_quantity() -> None:
    with pytest.raises(ValidationError):
        RecipeIngredient(
            entity_id="er:goods:1",
            game_id="Goods:1",
            material_category_code=4,
            name_en="Material",
            quantity=0,
        )
    with pytest.raises(ValidationError):
        RecipeIngredient(
            entity_id="er:goods:1",
            game_id="Goods:1",
            material_category_code=4,
            name_en="Material",
            quantity=True,
        )
