"""Strict runtime contracts for the schema-v2 crafting projection.

The importer and SQLite builder use the recipe contracts in
``elden_rag.domain.recipes``.  This module adds the smaller, transport-neutral
response used by REST, MCP and future clients so an adapter never needs to
serialize build-time recipe rows directly.
"""

from __future__ import annotations

from typing import Any, Literal

from pydantic import Field, StrictInt, StrictStr, field_validator, model_validator

from elden_rag.domain.entry_detail import DetailModel, DetailSourceRef
from elden_rag.domain.recipes import *  # noqa: F401,F403
from elden_rag.domain.recipes import __all__ as _RECIPE_EXPORTS


CRAFTING_SCHEMA_VERSION = "crafting-links-v1"
CRAFTING_DEFAULT_LIMIT = 50
CRAFTING_MAX_LIMIT = 200

CraftingDirection = Literal["inputs", "outputs", "both"]
CraftingStatus = Literal[
    "ok", "empty", "restricted_by_profile", "unavailable", "error"
]
RelationshipState = Literal[
    "available", "empty", "restricted", "unavailable", "error"
]


class CraftingRequest(DetailModel):
    """Bounded options for one product/material crafting lookup."""

    entity_id: StrictStr = Field(min_length=1)
    direction: CraftingDirection = "both"
    game_version: StrictStr | None = Field(default=None, min_length=1)
    limit: StrictInt = Field(
        default=CRAFTING_DEFAULT_LIMIT,
        ge=1,
        le=CRAFTING_MAX_LIMIT,
    )
    cursor: StrictStr | None = Field(default=None, min_length=1)

    @field_validator("entity_id", "game_version", "cursor")
    @classmethod
    def normalise_text(cls, value: str | None) -> str | None:
        if value is None:
            return None
        value = value.strip()
        if not value:
            raise ValueError("crafting request text must not be empty")
        return value


class CraftingLink(DetailModel):
    """One material-to-product edge with safe runtime provenance."""

    relation_id: StrictStr = Field(min_length=1)
    recipe_id: StrictStr = Field(min_length=1)
    direction: CraftingDirection
    relation_type: Literal["crafts_into"] = "crafts_into"
    source_entity_id: StrictStr = Field(min_length=1)
    target_entity_id: StrictStr = Field(min_length=1)
    material_entity_id: StrictStr = Field(min_length=1)
    product_entity_id: StrictStr = Field(min_length=1)
    material_game_id: StrictStr | None = Field(default=None, min_length=1)
    product_game_id: StrictStr | None = Field(default=None, min_length=1)
    material_name_zh: str | None = Field(default=None, min_length=1)
    material_name_en: str | None = Field(default=None, min_length=1)
    product_name_zh: str | None = Field(default=None, min_length=1)
    product_name_en: str | None = Field(default=None, min_length=1)
    quantity: StrictInt = Field(gt=0)
    output_quantity: StrictInt = Field(gt=0)
    game_version: StrictStr = Field(min_length=1)
    unlock_event_flag: StrictInt | None = Field(default=None, ge=0)
    unlock_status: RecipeUnlockStatus = "not_required"
    unlock_entity_id: StrictStr | None = Field(default=None, min_length=1)
    source_refs: tuple[DetailSourceRef, ...] = Field(min_length=1)

    @model_validator(mode="after")
    def validate_endpoints(self) -> "CraftingLink":
        if self.source_entity_id != self.material_entity_id:
            raise ValueError("crafting source must be the material entity")
        if self.target_entity_id != self.product_entity_id:
            raise ValueError("crafting target must be the product entity")
        if self.unlock_event_flag is None:
            if self.unlock_status != "not_required" or self.unlock_entity_id is not None:
                raise ValueError("crafting links without an event flag must be not_required")
        elif self.unlock_status == "not_required":
            raise ValueError("crafting links with an event flag cannot be not_required")
        if self.unlock_status == "mapped" and self.unlock_entity_id is None:
            raise ValueError("mapped crafting unlocks require an unlock entity")
        if self.unlock_status != "mapped" and self.unlock_entity_id is not None:
            raise ValueError("only mapped crafting unlocks may have an unlock entity")
        if not any(
            value
            for value in (
                self.material_name_zh,
                self.material_name_en,
                self.product_name_zh,
                self.product_name_en,
            )
        ):
            raise ValueError("crafting links must retain at least one endpoint name")
        return self

    @property
    def source_ref(self) -> DetailSourceRef:
        return self.source_refs[0]

    @property
    def material_id(self) -> str:
        return self.material_entity_id

    @property
    def product_id(self) -> str:
        return self.product_entity_id

    @property
    def is_input(self) -> bool:
        return self.direction == "inputs"

    @property
    def is_output(self) -> bool:
        return self.direction == "outputs"


class CraftingLinks(DetailModel):
    """A build-bound, paginated product/material crafting response."""

    schema_version: Literal[CRAFTING_SCHEMA_VERSION] = CRAFTING_SCHEMA_VERSION
    build_id: StrictStr = Field(min_length=1)
    profile: StrictStr = Field(min_length=1)
    entity_id: StrictStr = Field(min_length=1)
    direction: CraftingDirection
    game_version: StrictStr | None = Field(default=None, min_length=1)
    status: CraftingStatus
    relationship_state: RelationshipState
    links: tuple[CraftingLink, ...] = ()
    total_links: StrictInt = Field(ge=0)
    limit: StrictInt = Field(ge=1, le=CRAFTING_MAX_LIMIT)
    next_cursor: StrictStr | None = Field(default=None, min_length=1)
    is_truncated: bool = False
    note: StrictStr = Field(min_length=1)

    @model_validator(mode="after")
    def validate_page(self) -> "CraftingLinks":
        if self.total_links < len(self.links):
            raise ValueError("total_links cannot be less than returned links")
        if self.is_truncated != (self.next_cursor is not None):
            raise ValueError("crafting truncation must match next_cursor")
        if self.status == "ok" and self.total_links == 0:
            raise ValueError("ok crafting responses need at least one link")
        if self.status != "ok" and self.total_links != 0:
            raise ValueError("empty or restricted crafting responses cannot contain links")
        expected_state = {
            "ok": "available",
            "empty": "empty",
            "restricted_by_profile": "restricted",
            "unavailable": "unavailable",
            "error": "error",
        }[self.status]
        if self.relationship_state != expected_state:
            raise ValueError("crafting status and relationship_state do not agree")
        return self

    @property
    def total(self) -> int:
        """Compatibility spelling shared with the generic pagination API."""

        return self.total_links

    @property
    def items(self) -> tuple[CraftingLink, ...]:
        return self.links

    @property
    def has_more(self) -> bool:
        return self.next_cursor is not None

    def as_dict(self) -> dict[str, Any]:
        return self.model_dump(mode="json")


# The aliases make the contract discoverable to clients that call the
# operation "crafting links" or "recipe links" while keeping one wire shape.
CraftingResponse = CraftingLinks
CraftingLinksResponse = CraftingLinks
RecipeLinks = CraftingLinks
RecipeLinksResponse = CraftingLinks
CraftingLinkResponse = CraftingLink
RecipeLink = CraftingLink


__all__ = [
    *_RECIPE_EXPORTS,
    "CRAFTING_DEFAULT_LIMIT",
    "CRAFTING_MAX_LIMIT",
    "CRAFTING_SCHEMA_VERSION",
    "CraftingDirection",
    "CraftingLink",
    "CraftingLinkResponse",
    "CraftingLinks",
    "CraftingLinksResponse",
    "CraftingRequest",
    "CraftingResponse",
    "CraftingStatus",
    "RecipeLink",
    "RecipeLinks",
    "RecipeLinksResponse",
    "RelationshipState",
]
