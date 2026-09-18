"""Strict Pydantic contracts for the read-only P0 inputs."""

from __future__ import annotations

from datetime import date
from typing import Any, Literal

from pydantic import BaseModel, ConfigDict, Field, model_validator


EntityType = Literal[
    "character",
    "creature",
    "boss",
    "weapon",
    "armor",
    "shield",
    "talisman",
    "sorcery",
    "incantation",
    "ash_of_war",
    "spirit_ash",
    "consumable",
    "material",
    "location",
    "item",
    "skill",
]
DataContext = Literal["shared", "pve", "pvp"]


class StrictModel(BaseModel):
    model_config = ConfigDict(extra="forbid", frozen=True)


class SourceRef(StrictModel):
    source_id: str = Field(min_length=1)
    kind: Literal["fact", "opinion"]
    path: str = Field(min_length=1)
    revision: str = Field(min_length=1)
    captured_at: date
    game_version: str | None
    license: str = Field(min_length=1)
    usage_restrictions: str = Field(min_length=1)


class Entity(StrictModel):
    schema_version: Literal[1]
    entity_id: str = Field(pattern=r"^er:[^:]+:.+$")
    game_id: str | None
    entity_type: EntityType
    subcategory: str = Field(min_length=1)
    name_zh: str | None
    name_en: str | None
    aliases: tuple[str, ...]
    identity_id: str | None = None
    form_id: str | None = None
    identity_primary: bool = False
    shared_aliases: tuple[str, ...] = ()
    form_aliases: tuple[str, ...] = ()
    evidence_aliases: tuple[str, ...] = ()
    evidence_document_ids: tuple[str, ...] = ()
    is_dlc: bool
    description: str | None
    verification_status: Literal[
        "verified_by_game_id",
        "verified_by_game_id_and_manual_mapping",
        "verified_game_text_identity_without_standalone_npc_id",
    ]
    source_refs: tuple[SourceRef, ...] = Field(min_length=1)

    @model_validator(mode="after")
    def require_a_name(self) -> Entity:
        if not self.name_zh and not self.name_en:
            raise ValueError("entity must have at least one non-empty name")
        return self


class NumericStat(StrictModel):
    schema_version: Literal[1]
    entity_id: str = Field(pattern=r"^er:[^:]+:.+$")
    game_version: str = Field(min_length=1)
    context: DataContext
    damage_types: dict[str, Any] | None
    requirements: dict[str, Any] | None
    scaling: dict[str, Any] | None
    weight: float | None
    fp_cost: float | None
    stamina_cost: float | None
    status_buildup: dict[str, Any] | None
    upgrade_level: int | None
    affinity: str | None
    source_refs: tuple[SourceRef, ...] = Field(min_length=1)


class WeaponSkillBinding(StrictModel):
    schema_version: Literal[1]
    relation_id: str = Field(min_length=1)
    weapon_entity_id: str = Field(pattern=r"^er:weapon:.+$")
    skill_entity_id: str = Field(pattern=r"^er:skill:.+$")
    binding_kind: Literal["built_in", "ash_compatible", "variant", "unresolved"]
    is_primary: bool
    slot_role: Literal["default_active", "compatible_candidate"] = "default_active"
    is_default: bool = True
    is_replaceable: bool = False
    compatibility_category: str | None = None
    resolution_status: Literal["resolved", "unresolved"] = "resolved"
    gem_entity_ids: tuple[str, ...] = ()
    source_refs: tuple[SourceRef, ...] = Field(min_length=1)

    @model_validator(mode="after")
    def preserve_single_slot_semantics(self) -> "WeaponSkillBinding":
        if self.slot_role == "default_active":
            if not self.is_primary or not self.is_default:
                raise ValueError("default active skill must remain primary and default")
            if self.binding_kind not in {"built_in", "variant", "unresolved"}:
                raise ValueError("default active skill cannot be an ash candidate")
        else:
            if self.is_primary or self.is_default:
                raise ValueError("compatible candidates are not active or default")
            if self.binding_kind != "ash_compatible":
                raise ValueError("compatible candidates require ash_compatible binding")
            if not self.is_replaceable:
                raise ValueError("non-replaceable weapons cannot expose candidates")
        if self.resolution_status == "resolved" and not self.compatibility_category:
            raise ValueError("resolved weapon-skill relations require a category")
        return self


class SkillReferenceValue(StrictModel):
    schema_version: Literal[1]
    reference_id: str = Field(min_length=1)
    skill_entity_id: str = Field(pattern=r"^er:skill:.+$")
    weapon_entity_id: str | None = Field(default=None, pattern=r"^er:weapon:.+$")
    action_label: str = Field(min_length=1)
    fp_cost_display: str | None = None
    poise_display: str | None = None
    attack_display: str | None = None
    special_modifier_display: str | None = None
    stance_damage_display: str | None = None
    damage_type_display: str | None = None
    notes: str | None = None
    game_version: str = Field(min_length=1)
    source_kind: Literal["player_reference"]
    source_credit: str = Field(min_length=1)
    verification_status: Literal["manually_transcribed"]
    source_refs: tuple[SourceRef, ...] = Field(min_length=1)


class CreatureDropRelation(StrictModel):
    schema_version: Literal[1]
    relation_id: str = Field(min_length=1)
    creature_entity_id: str = Field(pattern=r"^er:npc:.+$")
    item_entity_id: str = Field(pattern=r"^er:(?:weapon|protector|accessory|goods|gem):.+$")
    relation: Literal["may_drop"]
    npc_param_ids: tuple[str, ...] = Field(min_length=1)
    item_lot_ids: tuple[str, ...] = Field(min_length=1)
    source_refs: tuple[SourceRef, ...] = Field(min_length=1)


class Acquisition(StrictModel):
    schema_version: Literal[1]
    acquisition_id: str = Field(min_length=1)
    entity_id: str = Field(pattern=r"^er:[^:]+:.+$")
    region: str | None
    location: str | None
    acquisition_type: Literal[
        "pickup",
        "chest",
        "merchant",
        "enemy_drop",
        "boss_reward",
        "remembrance_exchange",
        "quest_reward",
        "crafting",
        "starting_equipment",
        "unknown",
    ]
    source_entity: str | None
    requirements: tuple[Any, ...] | None
    prerequisites: tuple[Any, ...] | None
    earliest_stage: str | None
    is_repeatable: bool | None
    local_param_row_id: str = Field(min_length=1)
    source_flag_id: str | None
    source_record_id: str = Field(min_length=1)
    source_tags: tuple[str, ...]
    verification_status: Literal[
        "pending_region", "verified_item_id_with_derived_region"
    ]
    source_refs: tuple[SourceRef, ...] = Field(min_length=1)


class ThemeTag(StrictModel):
    schema_version: Literal[1]
    tag_id: str = Field(min_length=1)
    entity_id: str = Field(pattern=r"^er:[^:]+:.+$")
    theme: Literal["fire"]
    subtype: Literal["fire", "black_flame", "frenzied_flame", "magma"]
    relation: Literal[
        "actual_fire_damage",
        "fire_ability",
        "fire_boosting_equipment",
        "fire_buff",
        "fire_defense",
        "fire_spell",
        "fire_throwable",
        "flame_skill",
        "lore_or_appearance_only",
    ]
    basis: Literal["structured_mechanism", "game_text", "manual_annotation"]
    evidence: str = Field(min_length=1)
    include_in_build: bool
    source_refs: tuple[SourceRef, ...] = Field(min_length=1)


class RelationshipEvidence(StrictModel):
    document_id: str = Field(min_length=1)
    quote: str = Field(min_length=1)
    source_url: str | None
    source_table: str | None
    source_record_ids: tuple[str, ...]
    source_ref: SourceRef


class CharacterRelationship(StrictModel):
    schema_version: Literal[1]
    relationship_id: str = Field(min_length=1)
    source_entity_id: str = Field(pattern=r"^er:[^:]+:.+$")
    source_entity_name: str = Field(min_length=1)
    relationship_type: Literal[
        "same_identity",
        "child_of",
        "sibling_of",
        "spouse_of",
        "serves",
        "mentor_of",
        "hostile_to",
        "quest_associated_with",
        "key_event_co_participant",
    ]
    relationship_category: Literal[
        "identity",
        "kinship",
        "spouse",
        "allegiance",
        "mentorship",
        "hostility",
        "quest",
        "key_event",
    ]
    target_entity_id: str = Field(pattern=r"^er:[^:]+:.+$")
    target_entity_name: str = Field(min_length=1)
    directionality: Literal["directed", "symmetric"]
    confidence: float = Field(ge=0, le=1)
    certainty: Literal["confirmed", "high"]
    assertion_type: Literal["direct_fact", "plot_inference"]
    inference_note: str | None
    event_name: str | None
    evidence: tuple[RelationshipEvidence, ...] = Field(min_length=1)
    source_refs: tuple[SourceRef, ...] = Field(min_length=1)

    @model_validator(mode="after")
    def preserve_fact_inference_boundary(self) -> CharacterRelationship:
        categories = {
            "same_identity": "identity",
            "child_of": "kinship",
            "sibling_of": "kinship",
            "spouse_of": "spouse",
            "serves": "allegiance",
            "mentor_of": "mentorship",
            "hostile_to": "hostility",
            "quest_associated_with": "quest",
            "key_event_co_participant": "key_event",
        }
        if categories[self.relationship_type] != self.relationship_category:
            raise ValueError("relationship type and category do not agree")
        if self.assertion_type == "direct_fact":
            if self.certainty != "confirmed" or self.inference_note is not None:
                raise ValueError("direct facts must be confirmed and have no inference note")
        elif self.certainty != "high" or not self.inference_note:
            raise ValueError("plot inferences must be high certainty and explain the inference")
        return self


class DocumentSource(StrictModel):
    dataset: str = Field(min_length=1)
    file: str = Field(min_length=1)
    license: str = Field(min_length=1)
    record_ids: tuple[str, ...]
    repository_url: str | None
    revision: str = Field(min_length=1)
    table: str | None
    url: str


class TextDocument(StrictModel):
    schema_version: Literal[1]
    id: str = Field(min_length=1)
    category: str = Field(min_length=1)
    subcategory: str = Field(min_length=1)
    language: str = Field(min_length=1)
    title: str = Field(min_length=1)
    text: str = Field(min_length=1)
    metadata: dict[str, Any]
    source: DocumentSource


class P0DomainContract(StrictModel):
    """JSON-Schema root exposing every supported P0 domain record."""

    entities: tuple[Entity, ...]
    numeric_stats: tuple[NumericStat, ...]
    acquisitions: tuple[Acquisition, ...]
    theme_tags: tuple[ThemeTag, ...]
    relationships: tuple[CharacterRelationship, ...]
    weapon_skill_bindings: tuple[WeaponSkillBinding, ...] = ()
    skill_reference_values: tuple[SkillReferenceValue, ...] = ()
    creature_drop_relations: tuple[CreatureDropRelation, ...] = ()
    documents: tuple[TextDocument, ...]
