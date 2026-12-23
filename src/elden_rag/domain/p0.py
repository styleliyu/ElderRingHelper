"""Strict Pydantic contracts for the read-only P0 inputs."""

from __future__ import annotations

from datetime import date
from typing import Any, Literal

from pydantic import BaseModel, ConfigDict, Field, model_validator


EntityType = Literal[
    "npc",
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
    "class",
    "mechanic",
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


QuestEvidenceLevel = Literal[
    "guide",
    "game_script",
    "reviewed_derivation",
    "unknown",
]


class QuestFieldEvidence(StrictModel):
    evidence_id: str = Field(pattern=r"^er:quest-evidence:[a-z0-9][a-z0-9._:-]*$")
    field_path: str = Field(min_length=1)
    level: QuestEvidenceLevel
    source_refs: tuple[SourceRef, ...] = ()
    note: str | None = None

    @model_validator(mode="after")
    def preserve_unknown_boundary(self) -> "QuestFieldEvidence":
        if self.level == "unknown":
            if self.source_refs:
                raise ValueError("unknown evidence cannot cite a source")
        elif not self.source_refs:
            raise ValueError("non-unknown evidence requires at least one source")
        if self.level == "game_script" and any(
            source.kind != "fact" for source in self.source_refs
        ):
            raise ValueError("game-script evidence must use fact sources")
        return self


def _evidence_by_path(
    evidence: tuple[QuestFieldEvidence, ...],
) -> dict[str, QuestFieldEvidence]:
    result: dict[str, QuestFieldEvidence] = {}
    for item in evidence:
        if item.field_path in result:
            raise ValueError(f"duplicate field evidence: {item.field_path}")
        result[item.field_path] = item
    return result


def _require_evidence_paths(
    evidence: tuple[QuestFieldEvidence, ...], required: set[str]
) -> dict[str, QuestFieldEvidence]:
    indexed = _evidence_by_path(evidence)
    missing = sorted(required - set(indexed))
    if missing:
        raise ValueError("missing field evidence: " + ", ".join(missing))
    unexpected = sorted(set(indexed) - required)
    if unexpected:
        raise ValueError("unexpected field evidence: " + ", ".join(unexpected))
    return indexed


def _require_bound_evidence_sources(
    source_refs: tuple[SourceRef, ...], evidence: tuple[QuestFieldEvidence, ...]
) -> None:
    declared = {
        (source.source_id, source.path, source.revision) for source in source_refs
    }
    unbound = sorted(
        {
            (source.source_id, source.path, source.revision)
            for item in evidence
            for source in item.source_refs
            if (source.source_id, source.path, source.revision) not in declared
        }
    )
    if unbound:
        raise ValueError("field evidence cites a source absent from source_refs")


class QuestCondition(StrictModel):
    condition_id: str = Field(pattern=r"^er:quest-condition:[a-z0-9][a-z0-9._:-]*$")
    condition_type: Literal[
        "guide_instruction",
        "event_flag",
        "world_state",
        "item_state",
        "boss_state",
        "dialogue_choice",
        "unknown",
    ]
    summary_zh: str | None = None
    summary_en: str | None = None
    operator: Literal[
        "is_true",
        "is_false",
        "equals",
        "not_equals",
        "greater_or_equal",
        "less_or_equal",
        "unknown",
    ] = "unknown"
    expected_value: str | int | bool | None = None
    internal_ref: str | None = None
    field_evidence: tuple[QuestFieldEvidence, ...] = Field(min_length=1)

    @model_validator(mode="after")
    def require_supported_assertion(self) -> "QuestCondition":
        if not self.summary_zh and not self.summary_en and not self.internal_ref:
            raise ValueError("quest condition requires a summary or internal reference")
        required = {"condition_type"}
        if self.summary_zh:
            required.add("summary_zh")
        if self.summary_en:
            required.add("summary_en")
        if self.internal_ref:
            required.add("internal_ref")
        if self.operator != "unknown":
            required.add("operator")
        if self.expected_value is not None:
            required.add("expected_value")
        indexed = _require_evidence_paths(self.field_evidence, required)
        if self.condition_type not in {"guide_instruction", "unknown"} and not any(
            item.level == "game_script" for item in indexed.values()
        ):
            raise ValueError("concrete trigger conditions require game-script evidence")
        if self.internal_ref and indexed["internal_ref"].level != "game_script":
            raise ValueError("internal trigger references require game-script evidence")
        return self


class QuestStateChange(StrictModel):
    state_change_id: str = Field(pattern=r"^er:quest-state:[a-z0-9][a-z0-9._:-]*$")
    state_type: Literal[
        "event_flag",
        "world_state",
        "item_state",
        "npc_state",
        "quest_state",
        "guide_outcome",
        "unknown",
    ]
    operation: Literal["set", "clear", "increment", "decrement", "assign", "unknown"]
    summary_zh: str | None = None
    summary_en: str | None = None
    resulting_value: str | int | bool | None = None
    internal_ref: str | None = None
    field_evidence: tuple[QuestFieldEvidence, ...] = Field(min_length=1)

    @model_validator(mode="after")
    def require_supported_assertion(self) -> "QuestStateChange":
        if not self.summary_zh and not self.summary_en and not self.internal_ref:
            raise ValueError("quest state change requires a summary or internal reference")
        required = {"state_type", "operation"}
        if self.summary_zh:
            required.add("summary_zh")
        if self.summary_en:
            required.add("summary_en")
        if self.internal_ref:
            required.add("internal_ref")
        if self.resulting_value is not None:
            required.add("resulting_value")
        indexed = _require_evidence_paths(self.field_evidence, required)
        if self.state_type not in {"guide_outcome", "unknown"} and not any(
            item.level == "game_script" for item in indexed.values()
        ):
            raise ValueError("concrete state changes require game-script evidence")
        if self.internal_ref and indexed["internal_ref"].level != "game_script":
            raise ValueError("internal state references require game-script evidence")
        return self


class QuestRewardRef(StrictModel):
    reward_ref_id: str = Field(pattern=r"^er:quest-reward:[a-z0-9][a-z0-9._:-]*$")
    entity_id: str | None = Field(default=None, pattern=r"^er:[^:]+:.+$")
    name_zh: str | None = None
    name_en: str | None = None
    amount: int | None = Field(default=None, ge=1)
    mapping_status: Literal["mapped", "unmapped", "ambiguous"]
    field_evidence: tuple[QuestFieldEvidence, ...] = Field(min_length=1)

    @model_validator(mode="after")
    def preserve_mapping_boundary(self) -> "QuestRewardRef":
        if not self.name_zh and not self.name_en:
            raise ValueError("quest reward requires a source name")
        if self.mapping_status == "mapped" and not self.entity_id:
            raise ValueError("mapped quest rewards require an entity ID")
        if self.mapping_status != "mapped" and self.entity_id:
            raise ValueError("unmapped or ambiguous rewards cannot bind an entity")
        required = {"mapping_status"}
        if self.name_zh:
            required.add("name_zh")
        if self.name_en:
            required.add("name_en")
        if self.entity_id:
            required.add("entity_id")
        if self.amount is not None:
            required.add("amount")
        _require_evidence_paths(self.field_evidence, required)
        return self


class Questline(StrictModel):
    schema_version: Literal[1]
    quest_id: str = Field(pattern=r"^er:quest:[a-z0-9][a-z0-9._-]*$")
    name_zh: str | None = None
    name_en: str | None = None
    character_names: tuple[str, ...] = Field(min_length=1)
    character_entity_ids: tuple[str, ...] = ()
    scope: Literal["base_game", "dlc"]
    source_refs: tuple[SourceRef, ...] = Field(min_length=1)
    field_evidence: tuple[QuestFieldEvidence, ...] = Field(min_length=1)

    @model_validator(mode="after")
    def preserve_quest_identity(self) -> "Questline":
        if not self.name_zh and not self.name_en:
            raise ValueError("questline requires at least one name")
        if len(set(self.character_names)) != len(self.character_names):
            raise ValueError("questline character names must be unique")
        if len(set(self.character_entity_ids)) != len(self.character_entity_ids):
            raise ValueError("questline character entity IDs must be unique")
        required = {"character_names", "scope"}
        if self.name_zh:
            required.add("name_zh")
        if self.name_en:
            required.add("name_en")
        if self.character_entity_ids:
            required.add("character_entity_ids")
        _require_evidence_paths(self.field_evidence, required)
        _require_bound_evidence_sources(self.source_refs, self.field_evidence)
        return self


class QuestStage(StrictModel):
    schema_version: Literal[1]
    stage_id: str = Field(
        pattern=r"^er:quest:[a-z0-9][a-z0-9._-]*:stage:[a-z0-9][a-z0-9._-]*$"
    )
    quest_id: str = Field(pattern=r"^er:quest:[a-z0-9][a-z0-9._-]*$")
    display_order: int = Field(ge=0)
    title_zh: str | None = None
    title_en: str | None = None
    recap_zh: str | None = None
    recap_en: str | None = None
    next_zh: str | None = None
    next_en: str | None = None
    hint_zh: str | None = None
    hint_en: str | None = None
    warning_zh: str | None = None
    warning_en: str | None = None
    conditions: tuple[QuestCondition, ...] = ()
    state_changes: tuple[QuestStateChange, ...] = ()
    location_names: tuple[str, ...] = ()
    location_entity_ids: tuple[str, ...] = ()
    rewards: tuple[QuestRewardRef, ...] = ()
    script_verification_status: Literal["unverified", "partial", "verified", "conflicted"]
    source_refs: tuple[SourceRef, ...] = Field(min_length=1)
    field_evidence: tuple[QuestFieldEvidence, ...] = Field(min_length=1)

    @model_validator(mode="after")
    def preserve_stage_identity_and_evidence(self) -> "QuestStage":
        if not self.stage_id.startswith(self.quest_id + ":stage:"):
            raise ValueError("stage ID must be namespaced by quest ID")
        if not self.title_zh and not self.title_en:
            raise ValueError("quest stage requires at least one title")
        if len(set(self.location_entity_ids)) != len(self.location_entity_ids):
            raise ValueError("quest stage location entity IDs must be unique")
        required: set[str] = {"display_order", "script_verification_status"}
        for field_name in (
            "title_zh",
            "title_en",
            "recap_zh",
            "recap_en",
            "next_zh",
            "next_en",
            "hint_zh",
            "hint_en",
            "warning_zh",
            "warning_en",
        ):
            if getattr(self, field_name):
                required.add(field_name)
        if self.location_names:
            required.add("location_names")
        if self.location_entity_ids:
            required.add("location_entity_ids")
        indexed = _require_evidence_paths(self.field_evidence, required)
        nested_evidence = [
            evidence
            for item in (*self.conditions, *self.state_changes, *self.rewards)
            for evidence in item.field_evidence
        ]
        has_script = any(
            item.level == "game_script" for item in (*indexed.values(), *nested_evidence)
        )
        if self.script_verification_status in {"partial", "verified"} and not has_script:
            raise ValueError("script-verified stages require game-script evidence")
        condition_ids = [item.condition_id for item in self.conditions]
        state_ids = [item.state_change_id for item in self.state_changes]
        reward_ids = [item.reward_ref_id for item in self.rewards]
        for label, values in (
            ("condition", condition_ids),
            ("state change", state_ids),
            ("reward", reward_ids),
        ):
            if len(set(values)) != len(values):
                raise ValueError(f"quest stage {label} IDs must be unique")
        _require_bound_evidence_sources(
            self.source_refs,
            tuple(
                item
                for record in (
                    *self.conditions,
                    *self.state_changes,
                    *self.rewards,
                )
                for item in record.field_evidence
            )
            + self.field_evidence,
        )
        return self


class QuestTransition(StrictModel):
    schema_version: Literal[1]
    transition_id: str = Field(
        pattern=r"^er:quest-transition:[a-z0-9][a-z0-9._:-]*$"
    )
    quest_id: str = Field(pattern=r"^er:quest:[a-z0-9][a-z0-9._-]*$")
    from_stage_id: str = Field(
        pattern=r"^er:quest:[a-z0-9][a-z0-9._-]*:stage:[a-z0-9][a-z0-9._-]*$"
    )
    to_stage_id: str | None = Field(
        default=None,
        pattern=r"^er:quest:[a-z0-9][a-z0-9._-]*:stage:[a-z0-9][a-z0-9._-]*$",
    )
    transition_type: Literal["normal", "optional", "exclusive", "failure", "terminal"]
    condition_ids: tuple[str, ...] = ()
    branch_group: str | None = None
    label_zh: str | None = None
    label_en: str | None = None
    source_refs: tuple[SourceRef, ...] = Field(min_length=1)
    field_evidence: tuple[QuestFieldEvidence, ...] = Field(min_length=1)

    @model_validator(mode="after")
    def preserve_explicit_branch_semantics(self) -> "QuestTransition":
        if self.transition_type == "terminal":
            if self.to_stage_id is not None:
                raise ValueError("terminal transitions cannot have a target stage")
        elif self.to_stage_id is None:
            raise ValueError("non-terminal transitions require a target stage")
        if self.transition_type == "exclusive" and not self.branch_group:
            raise ValueError("exclusive transitions require a branch group")
        if self.transition_type != "exclusive" and self.branch_group:
            raise ValueError("only exclusive transitions may declare a branch group")
        if len(set(self.condition_ids)) != len(self.condition_ids):
            raise ValueError("transition condition IDs must be unique")
        required = {"from_stage_id", "transition_type"}
        if self.to_stage_id:
            required.add("to_stage_id")
        if self.condition_ids:
            required.add("condition_ids")
        if self.branch_group:
            required.add("branch_group")
        if self.label_zh:
            required.add("label_zh")
        if self.label_en:
            required.add("label_en")
        _require_evidence_paths(self.field_evidence, required)
        _require_bound_evidence_sources(self.source_refs, self.field_evidence)
        return self


class QuestDialogueLink(StrictModel):
    schema_version: Literal[1]
    dialogue_link_id: str = Field(
        pattern=r"^er:quest-dialogue:[a-z0-9][a-z0-9._:-]*$"
    )
    stage_id: str = Field(
        pattern=r"^er:quest:[a-z0-9][a-z0-9._-]*:stage:[a-z0-9][a-z0-9._-]*$"
    )
    document_id: str = Field(min_length=1)
    speaker_entity_id: str | None = Field(default=None, pattern=r"^er:[^:]+:.+$")
    speaker_attribution: Literal["script", "manual_review", "unknown"]
    source_refs: tuple[SourceRef, ...] = Field(min_length=1)
    field_evidence: tuple[QuestFieldEvidence, ...] = Field(min_length=1)

    @model_validator(mode="after")
    def preserve_dialogue_attribution_boundary(self) -> "QuestDialogueLink":
        required = {"stage_id", "document_id", "speaker_attribution"}
        if self.speaker_entity_id:
            required.add("speaker_entity_id")
        indexed = _require_evidence_paths(self.field_evidence, required)
        document_level = indexed["document_id"].level
        if document_level not in {"game_script", "reviewed_derivation"}:
            raise ValueError("precise dialogue links require script or reviewed evidence")
        if self.speaker_attribution == "unknown":
            if self.speaker_entity_id is not None:
                raise ValueError("unknown dialogue speakers cannot bind an entity")
        elif self.speaker_entity_id is None:
            raise ValueError("attributed dialogue speakers require an entity")
        if self.speaker_attribution == "script" and indexed["speaker_entity_id"].level != "game_script":
            raise ValueError("script speaker attribution requires game-script evidence")
        if self.speaker_attribution == "manual_review" and indexed["speaker_entity_id"].level != "reviewed_derivation":
            raise ValueError("manual speaker attribution requires reviewed evidence")
        _require_bound_evidence_sources(self.source_refs, self.field_evidence)
        return self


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
    is_dlc: bool | None
    description: str | None
    verification_status: Literal[
        "verified_source_record_identity",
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
        "consort_of",
        "friend_of",
        "companion_of",
        "associated_with",
        "allied_with",
        "family_of",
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
        "consort",
        "friendship",
        "companionship",
        "association",
        "alliance",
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
            "consort_of": "consort",
            "friend_of": "friendship",
            "companion_of": "companionship",
            "associated_with": "association",
            "allied_with": "alliance",
            "family_of": "kinship",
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
    questlines: tuple[Questline, ...] = ()
    quest_stages: tuple[QuestStage, ...] = ()
    quest_transitions: tuple[QuestTransition, ...] = ()
    quest_dialogue_links: tuple[QuestDialogueLink, ...] = ()
    documents: tuple[TextDocument, ...]
