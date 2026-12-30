"""Strict, versioned contracts for typed entry-detail projections.

The P0 entity response is intentionally a loose, backwards-compatible
projection.  This module defines the additive detail contract without
exposing raw parameter rows or transport-specific types.  Every section has
the same availability/context/source envelope, while ``kind`` selects a
closed data model through a discriminated union.
"""

from __future__ import annotations

from datetime import date
from typing import Annotated, Any, Literal, TypeAlias

from pydantic import (
    BaseModel,
    ConfigDict,
    Field,
    PrivateAttr,
    SerializerFunctionWrapHandler,
    StrictInt,
    StrictStr,
    field_validator,
    model_serializer,
    model_validator,
)

from elden_rag.domain.entry_images import EntryImage
from elden_rag.domain.mod_items import GuideOutfit, GuideSmithing, ModItem, ModReplacement, ModRoute
from elden_rag.domain.guide import GUIDE_LINK_TEXT_LIMIT, GuideLinkKind, GuideRecipeQuantities
from elden_rag.domain.p0 import EntityType


ENTRY_DETAIL_SCHEMA_VERSION = "entry-detail-v1"
DETAIL_SCHEMA_VERSION = ENTRY_DETAIL_SCHEMA_VERSION

AvailabilityStatus: TypeAlias = Literal[
    "available",
    "partial",
    "empty",
    "restricted",
    "unavailable",
    "error",
    "no_data",
    "not_applicable",
    "restricted_by_profile",
    "unsupported_version",
]
DetailAvailability: TypeAlias = AvailabilityStatus

DetailDataContext: TypeAlias = Literal["shared", "pve", "pvp"]
DetailContextValue: TypeAlias = DetailDataContext

DetailKind: TypeAlias = Literal[
    "npc",
    "weapon",
    "ammo",
    "shield",
    "armor",
    "talisman",
    "sorcery",
    "incantation",
    "spell",
    "character",
    "creature",
    "boss",
    "material",
    "consumable",
    "item",
    "location",
    "ash_of_war",
    "spirit_ash",
    "skill",
    "class",
    "mechanic",
    "drops",
    "unknown",
]

DetailSectionKind: TypeAlias = Literal[
    "geography",
    "biography",
    "dialogue_archive",
    "dataset_diff",
    "starting_class",
    "overview",
    "acquisition",
    "weapon",
    "armor",
    "spell",
    "equipment",
    "material",
    "location",
    "relationship_summary",
    "evidence",
    "crafting",
    "generic",
    "skill",
    "questline",
    "enemy",
    "mechanic",
    "drops",
]


class DetailModel(BaseModel):
    """Immutable model base for the public typed-detail contract."""

    model_config = ConfigDict(
        extra="forbid",
        frozen=True,
        populate_by_name=True,
    )


class DetailContext(DetailModel):
    """Version and gameplay context attached to every detail section."""

    game_version: str | None = Field(default=None, min_length=1)
    context: DetailDataContext | None = None
    upgrade_level: int | None = Field(default=None, ge=0)
    affinity: str | None = Field(default=None, min_length=1)

    @property
    def data_context(self) -> DetailDataContext | None:
        """Compatibility spelling for callers that distinguish data context."""

        return self.context


class DetailSourceRef(DetailModel):
    """Safe provenance for a section.

    Deliberately absent are local paths, filenames, raw record IDs and full
    parameter identifiers.  Those values belong to build-time audit data,
    not to the typed runtime detail response.
    """

    source_id: str = Field(min_length=1)
    kind: Literal["fact", "opinion"] | None = None
    revision: str | None = Field(default=None, min_length=1)
    captured_at: date | None = None
    game_version: str | None = Field(default=None, min_length=1)
    license: str | None = Field(default=None, min_length=1)
    usage_restrictions: str | None = Field(default=None, min_length=1)
    url: str | None = Field(default=None, min_length=1)


# Short aliases keep the source/context vocabulary discoverable to adapters
# and future schema consumers without duplicating the model.
SourceRef = DetailSourceRef
EntrySourceRef = DetailSourceRef


class EntryDetailRequest(DetailModel):
    """Protocol-neutral options for a typed entry lookup."""

    entity_id: StrictStr = Field(min_length=1)
    game_version: StrictStr | None = Field(default=None, min_length=1)
    context: DetailDataContext | None = None
    upgrade_level: StrictInt | None = Field(default=None, ge=0)
    affinity: StrictStr | None = Field(default=None, min_length=1)
    include: tuple[StrictStr, ...] = Field(default=(), max_length=32)

    @field_validator("entity_id")
    @classmethod
    def require_entity_id(cls, value: str) -> str:
        value = value.strip()
        if not value:
            raise ValueError("entity_id must not be empty")
        return value

    @field_validator("game_version", "affinity")
    @classmethod
    def require_non_empty_optional_text(cls, value: str | None) -> str | None:
        if value is None:
            return None
        value = value.strip()
        if not value:
            raise ValueError("optional detail context text must not be empty")
        return value

    @field_validator("include")
    @classmethod
    def normalise_include(cls, value: tuple[str, ...]) -> tuple[str, ...]:
        result: list[str] = []
        for item in value:
            text = item.strip()
            if not text:
                raise ValueError("include entries must not be empty")
            if text not in result:
                result.append(text)
        return tuple(result)


class EntryIdentity(DetailModel):
    """Stable identity and classification shared by every entry detail."""

    entity_id: str = Field(pattern=r"^er:[^:]+:.+$|^demo:[^:]+:.+$")
    game_id: str | None = None
    entity_type: str = Field(min_length=1)
    subcategory: str = Field(min_length=1)
    detail_kind: DetailKind
    name_zh: str | None = None
    name_en: str | None = None
    disambiguation_hint: str | None = None
    disambiguation_hint_en: str | None = None
    aliases: tuple[str, ...] = ()
    identity_id: str | None = None
    form_id: str | None = None
    identity_primary: bool = False
    is_dlc: bool | None = False
    description: str | None = None
    verification_status: str | None = None
    availability: AvailabilityStatus = "available"

    @model_validator(mode="after")
    def require_a_name(self) -> "EntryIdentity":
        if not self.name_zh and not self.name_en:
            raise ValueError("entry must have at least one non-empty name")
        return self


class EntryDetailLinks(DetailModel):
    """Only advertise readers available to this request."""

    self: str = Field(min_length=1)
    relations: str | None = None
    crafting: str | None = None
    legacy_entity: str | None = Field(default=None, min_length=1)


class DetailFact(DetailModel):
    """A typed, safe projection of one existing P0 fact row."""

    fact_id: str | None = None
    fact_type: str | None = None
    theme: str | None = None
    subtype: str | None = None
    relation: str | None = None
    basis: str | None = None
    evidence: str | None = None
    include_in_build: bool | None = None


class OverviewData(DetailModel):
    description: str | None = None
    facts: tuple[DetailFact, ...] = ()


class DetailStat(DetailModel):
    """The existing P0 numeric projection, without raw row identifiers."""

    game_version: str | None = None
    context: DetailDataContext | None = None
    damage_types: dict[str, Any] | None = None
    requirements: dict[str, Any] | tuple[Any, ...] | None = None
    scaling: dict[str, Any] | None = None
    weight: float | None = None
    fp_cost: float | None = None
    stamina_cost: float | None = None
    status_buildup: dict[str, Any] | None = None
    upgrade_level: int | None = None
    affinity: str | None = None
    projection_version: str | None = None
    attack_power: dict[str, float | None] | None = None
    guard_absorption: dict[str, float | None] | None = None
    guard_boost: float | None = None
    defense: dict[str, float | None] | None = None
    damage_negation: dict[str, float | None] | None = None
    resistances: dict[str, float | None] | None = None
    poise: float | None = None
    scaling_coefficients: dict[str, float | None] | None = None
    not_applicable_fields: tuple[str, ...] = ()
    source_refs: tuple[DetailSourceRef, ...] = ()


class EnemyResistance(DetailModel):
    state: Literal["known", "immune", "unknown"]
    threshold: float | None = Field(default=None, ge=0, allow_inf_nan=False)

    @model_validator(mode="after")
    def validate_threshold(self) -> "EnemyResistance":
        if (self.state == "known") != (self.threshold is not None):
            raise ValueError("only a known resistance carries a numeric threshold")
        return self


class EnemyEncounter(DetailModel):
    """An existing article member with a healthbar-backed base stat projection."""

    member_id: str = Field(pattern=r"^er:npc:[0-9]+$")
    member_type: Literal["boss", "creature"]
    game_version: str = Field(min_length=1)
    basis: Literal["healthbar", "phase_record"]
    instance_count: int | None = Field(default=None, ge=1)
    name_zh: str | None = None
    name_en: str | None = None
    is_dlc: bool | None = None
    _equipped_defences_unverified: bool = PrivateAttr(default=False)


class EnemyStat(DetailModel):
    variant_id: str = Field(min_length=1)
    value_scope: Literal["npc_base"] = "npc_base"
    phase: str | None = None
    cycle: int | None = Field(default=None, ge=0)
    multiplayer: str | None = None
    regions: tuple[str, ...] = ()
    hp: float | None = Field(default=None, ge=0, allow_inf_nan=False)
    hp_shared: bool = False
    stance: float | None = Field(default=None, ge=0, allow_inf_nan=False)
    damage_negation: dict[str, float | None]
    resistances: dict[str, EnemyResistance]
    disabled_statuses: tuple[Literal[
        "poison", "scarlet_rot", "bleed", "frost", "sleep", "madness", "death_blight",
    ], ...] = Field(default=(), exclude_if=lambda value: not value)
    limitations: tuple[str, ...] = ()
    source_refs: tuple[DetailSourceRef, ...] = Field(min_length=1)
    encounter: EnemyEncounter | None = Field(default=None, exclude_if=lambda value: value is None)
    _local_encounter: EnemyEncounter | None = PrivateAttr(default=None)


class EnemyData(DetailModel):
    projection_version: Literal["p10-enemy-v1"] = "p10-enemy-v1"
    stats: tuple[EnemyStat, ...] = Field(min_length=1)


class WeaponData(DetailModel):
    equipment_type: Literal["weapon", "shield"] = "weapon"
    detail_kind: Literal["weapon", "ammo", "shield"] = "weapon"
    supports_affinity: bool = False
    available_affinities: tuple[str, ...] = ()
    available_contexts: tuple[DetailDataContext, ...] = ()
    available_upgrade_levels: tuple[int, ...] = ()
    stats: tuple[DetailStat, ...] = ()

    @property
    def records(self) -> tuple[DetailStat, ...]:
        """Neutral name used by future mechanical projections."""

        return self.stats


class ArmorData(DetailModel):
    equipment_type: Literal["armor"] = "armor"
    armor_slot: Literal["head", "body", "arms", "legs"] | None = Field(default=None, exclude_if=lambda v: v is None)
    available_contexts: tuple[DetailDataContext, ...] = ()
    stats: tuple[DetailStat, ...] = ()

    @property
    def records(self) -> tuple[DetailStat, ...]:
        return self.stats


class SpellData(DetailModel):
    spell_type: Literal["sorcery", "incantation"]
    available_contexts: tuple[DetailDataContext, ...] = ()
    stats: tuple[DetailStat, ...] = ()

    @property
    def records(self) -> tuple[DetailStat, ...]:
        return self.stats


class EquipmentData(DetailModel):
    equipment_type: Literal["talisman", "ash_of_war", "spirit_ash"]
    available_contexts: tuple[DetailDataContext, ...] = ()
    stats: tuple[DetailStat, ...] = ()

    @property
    def records(self) -> tuple[DetailStat, ...]:
        return self.stats


class AcquisitionRecord(DetailModel):
    """A safe acquisition projection with local provenance fields removed."""

    acquisition_id: str | None = None
    region: str | None = None
    location: str | None = None
    region_zh: str | None = None
    location_zh: str | None = None
    acquisition_type: str = Field(min_length=1)
    via_dialogue: bool = Field(default=False, exclude_if=lambda value: not value)
    via_npc: bool = Field(default=False, exclude_if=lambda value: not value)
    unconfirmed_merchant: bool = Field(default=False, exclude_if=lambda value: not value)
    source_entity_id: str | None = None
    requirements: dict[str, Any] | tuple[Any, ...] | None = None
    prerequisites: tuple[Any, ...] | None = None
    earliest_stage: str | None = None
    is_repeatable: bool | None = None
    game_version: str | None = None
    source_refs: tuple[DetailSourceRef, ...] = ()


class AcquisitionData(DetailModel):
    records: tuple[AcquisitionRecord, ...] = ()

    @property
    def acquisitions(self) -> tuple[AcquisitionRecord, ...]:
        return self.records


class MaterialData(DetailModel):
    category: str = Field(min_length=1)


class LocationData(DetailModel):
    description: str | None = None


class RelationshipSummaryData(DetailModel):
    relation_count: int = Field(ge=0)
    related_entity_ids: tuple[str, ...] = ()


class EvidenceRelatedEntity(DetailModel):
    """One stable entry referenced by a user-facing evidence item."""

    entity_id: str = Field(pattern=r"^er:[^:]+:.+$|^demo:[^:]+:.+$")
    entity_type: str | None = Field(default=None, min_length=1)
    name_zh: str | None = None
    name_en: str | None = None
    role: str = Field(min_length=1)

    @model_validator(mode="after")
    def require_a_name(self) -> "EvidenceRelatedEntity":
        if not self.name_zh and not self.name_en:
            raise ValueError("related evidence entity must have a display name")
        return self


class EvidenceItem(DetailModel):
    evidence_id: str = Field(min_length=1)
    evidence_type: str = Field(min_length=1)
    text: str | None = None
    structured_fact: dict[str, Any] | None = None
    source_refs: tuple[DetailSourceRef, ...] = ()
    game_version: str | None = None
    strength: str | None = None
    title: str | None = Field(default=None, min_length=1)
    language: Literal["zh", "en", "unknown"] = "unknown"
    evidence_kind: str | None = Field(default=None, min_length=1)
    related_entities: tuple[EvidenceRelatedEntity, ...] = ()
    source_summary: str | None = Field(default=None, min_length=1)
    context_excerpt: str | None = Field(default=None, min_length=1)
    merged_evidence_count: int = Field(default=1, ge=1)
    variant_labels: tuple[str, ...] = ()
    complete_text: bool = False
    owner_entity_id: str | None = None
    series_id: str | None = None
    upgrade_level: int | None = None


class EvidenceData(DetailModel):
    items: tuple[EvidenceItem, ...] = ()

    @property
    def evidence(self) -> tuple[EvidenceItem, ...]:
        return self.items


class CraftingData(DetailModel):
    """Placeholder data shape reserved for the schema-v2 crafting projection."""

    records: tuple[dict[str, Any], ...] = ()


class SkillReferenceValueData(DetailModel):
    reference_id: str = Field(min_length=1)
    action_label: str = Field(min_length=1)
    fp_cost_display: str | None = None
    poise_display: str | None = None
    attack_display: str | None = None
    special_modifier_display: str | None = None
    stance_damage_display: str | None = None
    damage_type_display: str | None = None
    notes: str | None = None
    game_version: str = Field(min_length=1)
    source_credit: str = Field(min_length=1)
    verification_status: Literal["manually_transcribed"]


class SkillLinkedEntity(DetailModel):
    entity_id: str = Field(pattern=r"^er:[^:]+:.+$")
    name_zh: str | None = None
    name_en: str | None = None


class SkillRecordData(DetailModel):
    entity_id: str = Field(pattern=r"^er:skill:.+$")
    name_zh: str | None = None
    name_en: str | None = None
    description: str | None = None
    description_en: str | None = None
    classification: Literal["dedicated", "shared", "unresolved"]
    binding_kind: Literal["built_in", "ash_compatible", "variant", "unresolved"] | None = None
    is_primary: bool = False
    slot_role: Literal["default_active", "compatible_candidate"] = "default_active"
    is_default: bool = True
    is_replaceable: bool = False
    compatibility_category: str | None = None
    resolution_status: Literal["resolved", "unresolved"] = "resolved"
    canonical_target: str = Field(min_length=1)
    linked_weapons: tuple[SkillLinkedEntity, ...] = ()
    reference_values: tuple[SkillReferenceValueData, ...] = ()
    source_refs: tuple[DetailSourceRef, ...] = ()


class WeaponSkillSlotData(DetailModel):
    capacity: Literal[1] = 1
    state: Literal["resolved", "unresolved"]
    active_source: Literal["default"] = "default"
    default_skill: SkillRecordData | None = None
    active_skill: SkillRecordData | None = None
    is_replaceable: bool
    compatibility_category: str | None = None
    compatible_candidates: tuple[SkillRecordData, ...] = ()

    @model_validator(mode="after")
    def preserve_single_active_skill(self) -> "WeaponSkillSlotData":
        if self.active_skill != self.default_skill:
            raise ValueError("static detail may only expose the default skill as active")
        if not self.is_replaceable and self.compatible_candidates:
            raise ValueError("fixed skill slots cannot expose compatible candidates")
        if any(item.slot_role != "compatible_candidate" for item in self.compatible_candidates):
            raise ValueError("slot candidates must be marked compatible_candidate")
        return self


class SkillData(DetailModel):
    records: tuple[SkillRecordData, ...] = ()
    active_slot: WeaponSkillSlotData | None = None


class DropLinkedEntity(DetailModel):
    entity_id: str = Field(pattern=r"^er:[^:]+:.+$")
    entity_type: str = Field(min_length=1)
    name_zh: str | None = None
    name_en: str | None = None

    @model_validator(mode="after")
    def require_a_name(self) -> "DropLinkedEntity":
        if not self.name_zh and not self.name_en:
            raise ValueError("drop relation entity must have a display name")
        return self


class DropRelationData(DetailModel):
    direction: Literal["creature_to_items", "item_to_creatures"]
    entities: tuple[DropLinkedEntity, ...] = ()


class GenericData(DetailModel):
    entity_type: str = Field(min_length=1)
    subcategory: str = Field(min_length=1)


QuestEvidenceLevel: TypeAlias = Literal[
    "guide",
    "game_script",
    "reviewed_derivation",
    "unknown",
]


class QuestEvidence(DetailModel):
    evidence_id: str = Field(min_length=1)
    field_path: str = Field(min_length=1)
    level: QuestEvidenceLevel
    note: str | None = None
    source_refs: tuple[DetailSourceRef, ...] = ()


class QuestEntityLink(DetailModel):
    entity_id: str = Field(pattern=r"^er:[^:]+:.+$|^demo:[^:]+:.+$")
    role: Literal["character", "location", "reward"]
    name_zh: str | None = None
    name_en: str | None = None

    @model_validator(mode="after")
    def require_a_name(self) -> "QuestEntityLink":
        if not self.name_zh and not self.name_en:
            raise ValueError("quest entity links require a display name")
        return self


class QuestConditionData(DetailModel):
    condition_id: str = Field(min_length=1)
    condition_type: str = Field(min_length=1)
    summary_zh: str | None = None
    summary_en: str | None = None
    operator: str = Field(min_length=1)
    expected_value: Any | None = None
    field_evidence: tuple[QuestEvidence, ...] = ()


class QuestStateChangeData(DetailModel):
    state_change_id: str = Field(min_length=1)
    state_type: str = Field(min_length=1)
    operation: str = Field(min_length=1)
    summary_zh: str | None = None
    summary_en: str | None = None
    resulting_value: Any | None = None
    field_evidence: tuple[QuestEvidence, ...] = ()


class QuestRewardData(DetailModel):
    reward_ref_id: str = Field(min_length=1)
    name_zh: str | None = None
    name_en: str | None = None
    amount: int | None = Field(default=None, ge=1)
    mapping_status: Literal["mapped", "unmapped", "ambiguous"]
    entity: QuestEntityLink | None = None
    field_evidence: tuple[QuestEvidence, ...] = ()


class DialogueLine(DetailModel):
    document_id: str = Field(min_length=1)
    text: str = Field(min_length=1)


class DialogueChoice(DetailModel):
    label: str = Field(min_length=1)
    label_document_id: str | None = None
    guide_stage_id: str | None = None
    field_evidence: tuple[QuestEvidence, ...] = ()
    condition: str | None = None
    response: tuple[DialogueLine, ...] = ()
    effect: str = Field(min_length=1)
    evidence_status: Literal["guide", "game_script", "unknown"] = "guide"


class QuestDialogueLinkData(DetailModel):
    dialogue_link_id: str = Field(min_length=1)
    document_id: str = Field(min_length=1)
    speaker_attribution: Literal["script", "manual_review", "unknown"]
    speaker: QuestEntityLink | None = None
    listener_label: str | None = None
    scene_title: str | None = None
    scene_context: str | None = None
    guide_stage_id: str | None = None
    lines: tuple[DialogueLine, ...] = ()
    choices: tuple[DialogueChoice, ...] = ()
    field_evidence: tuple[QuestEvidence, ...] = ()


class QuestTransitionData(DetailModel):
    transition_id: str = Field(min_length=1)
    from_stage_id: str = Field(min_length=1)
    to_stage_id: str | None = None
    transition_type: Literal["normal", "optional", "exclusive", "failure", "terminal"]
    condition_ids: tuple[str, ...] = ()
    branch_group: str | None = None
    label_zh: str | None = None
    label_en: str | None = None
    field_evidence: tuple[QuestEvidence, ...] = ()


class QuestMention(DetailModel):
    """Reviewed, half-open Unicode code point span in an unchanged quest field."""

    field_path: str = Field(pattern=r"^(?:recap|next|hint|warning)_(?:zh|en)$|^(?:conditions|state_changes)\.\d+\.summary_(?:zh|en)$")
    start: StrictInt = Field(ge=0)
    end: StrictInt = Field(gt=0)
    label: str = Field(min_length=1)
    entity_id: str | None = Field(default=None, pattern=r"^(?:er|demo):[^:]+:.+$")
    mapping_status: Literal["mapped", "unmapped", "ambiguous"]
    evidence_ids: tuple[str, ...] = ()

    @model_validator(mode="after")
    def validate_span(self) -> "QuestMention":
        if self.end <= self.start or self.end - self.start != len(self.label):
            raise ValueError("mention span must match label code point length")
        if self.mapping_status == "mapped":
            if not self.entity_id or not self.evidence_ids:
                raise ValueError("mapped mentions require an entity and evidence")
        elif self.entity_id is not None:
            raise ValueError("unresolved mentions cannot choose an entity")
        return self


class QuestStageData(DetailModel):
    stage_id: str = Field(min_length=1)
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
    script_verification_status: Literal["unverified", "partial", "verified", "conflicted"]
    conditions: tuple[QuestConditionData, ...] = ()
    state_changes: tuple[QuestStateChangeData, ...] = ()
    locations: tuple[QuestEntityLink, ...] = ()
    dialogue_links: tuple[QuestDialogueLinkData, ...] = ()
    rewards: tuple[QuestRewardData, ...] = ()
    transitions: tuple[QuestTransitionData, ...] = ()
    field_evidence: tuple[QuestEvidence, ...] = ()
    mentions: tuple[QuestMention, ...] = ()


class QuestlineData(DetailModel):
    quest_id: str = Field(min_length=1)
    name_zh: str | None = None
    name_en: str | None = None
    scope: Literal["base_game", "dlc"]
    characters: tuple[QuestEntityLink, ...] = ()
    stages: tuple[QuestStageData, ...] = ()
    field_evidence: tuple[QuestEvidence, ...] = ()


class DetailSectionBase(DetailModel):
    """Common envelope for every discriminated detail section."""

    availability: AvailabilityStatus
    context: DetailContext
    source_refs: tuple[DetailSourceRef, ...] = ()
    reason: str | None = Field(default=None, min_length=1)

    @property
    def availability_reason(self) -> str | None:
        return self.reason

    @model_validator(mode="after")
    def validate_availability_contract(self) -> "DetailSectionBase":
        data = getattr(self, "data", None)
        if self.availability in {"available", "partial"}:
            if data is None:
                raise ValueError("data-bearing detail sections require data")
            if not self.source_refs:
                raise ValueError("data-bearing detail sections require source_refs")
        elif data is not None:
            raise ValueError("unavailable detail sections must not contain data")
        return self


class PlaceLink(DetailModel):
    entity_id: str = Field(pattern=r"^er:[^:]+:.+$|^demo:[^:]+:.+$")
    name: str = Field(min_length=1)
    relation: Literal["region", "contains", "item", "location", "quest", "enemy"]
    note: str | None = None


class MapPosition(DetailModel):
    label: str = Field(min_length=1)
    map_id: str = Field(pattern=r"^m\d{2}_\d{2}_\d{2}_\d{2}$")
    x: float = Field(allow_inf_nan=False)
    y: float = Field(allow_inf_nan=False)
    z: float = Field(allow_inf_nan=False)
    role: Literal["entrance", "pickup", "grace", "reference"]
    map_layer: Literal["lands_between", "underground", "realm_of_shadow"] | None = None
    note: str = Field(min_length=1)


class MapImageData(DetailModel):
    data_uri: str = Field(pattern=r"^data:image/(?:png|webp);base64,[A-Za-z0-9+/=]+$", max_length=2_000_000)
    caption: str = Field(min_length=1)
    alt: str = Field(min_length=1)


class GeographyData(DetailModel):
    links: tuple[PlaceLink, ...] = ()
    positions: tuple[MapPosition, ...] = ()
    map_image: MapImageData | None = None
    map_images: tuple[MapImageData, ...] = ()
    coverage_note: str = Field(min_length=1)


class BiographyExcerpt(DetailModel):
    document_id: str = Field(min_length=1)
    title: str = Field(min_length=1)
    text: str = Field(min_length=1)


class BiographyData(DetailModel):
    paragraphs: tuple[str, ...] = ()
    excerpts: tuple[BiographyExcerpt, ...] = ()
    attribution: str = Field(min_length=1)

    @model_validator(mode="after")
    def require_content(self):
        if not self.paragraphs and not self.excerpts:
            raise ValueError("biography needs an introduction or an original excerpt")
        return self


ModDiffStatus: TypeAlias = Literal["unchanged", "modified", "added", "partial"]


class DatasetDiffItem(DetailModel):
    field: str = Field(min_length=1)
    label: str = Field(min_length=1)
    vanilla_value: str | int | float | None = None
    mod_value: str | int | float | None = None
    delta: str | None = None
    unit: str | None = None
    category: Literal[
        "requirement",
        "attack",
        "defense",
        "cost",
        "weight",
        "status",
        "text",
        "acquisition",
        "other",
    ] = "other"


DatasetId = Annotated[str, Field(pattern=r"^[a-z][a-z0-9-]{0,47}$")]
DiffCoverage = Literal["description", "description_and_parameters", "mechanic", "parameters", "text_checked"]


class DatasetDiffData(DetailModel):
    dataset_id: DatasetId
    paired_dataset_id: DatasetId
    paired_entity_id: str | None = None
    paired_name_zh: str | None = None
    paired_name_en: str | None = None
    status: ModDiffStatus
    compared_dimensions: tuple[str, ...] = ()
    diff_items: tuple[DatasetDiffItem, ...] = ()
    coverage_note: str = Field(min_length=1)
    coverage_kind: DiffCoverage | None = None


class DatasetDiffSection(DetailSectionBase):
    kind: Literal["dataset_diff"] = "dataset_diff"
    data: DatasetDiffData | None = None


class StartingClassItemLink(DetailModel):
    slot: str = Field(min_length=1)
    slot_label: str = Field(min_length=1)
    name: str = Field(min_length=1)
    name_en: str | None = Field(default=None, min_length=1, exclude_if=lambda value: value is None)
    entity_id: str | None = None
    quantity: int | None = Field(default=None, ge=1)


class ClassGuideEntityRef(DetailModel):
    name: str = Field(min_length=1)
    entity_id: str = Field(min_length=1)


class ClassGuideItem(DetailModel):
    name: str = Field(min_length=1)
    entity_id: str | None = None
    linked_entities: tuple[ClassGuideEntityRef, ...] = ()
    location_text: str | None = None
    location_entity_id: str | None = None
    note: str | None = None


class ClassArmorSetGroup(DetailModel):
    title: str | None = None
    items: tuple[ClassGuideItem, ...] = Field(min_length=1)


class StartingClassData(DetailModel):
    dataset_id: DatasetId
    level: int = Field(ge=1)
    stats: dict[str, int]
    primary_stats: tuple[str, ...] = ()
    summary: str | None = None
    starting_equipment: tuple[StartingClassItemLink, ...] = ()
    starting_spells: tuple[StartingClassItemLink, ...] = ()
    starting_items: tuple[StartingClassItemLink, ...] = ()
    spell_runes: tuple[ClassGuideItem, ...] = ()
    armor_sets: tuple[ClassArmorSetGroup, ...] = ()
    recommended_weapons: tuple[ClassGuideItem, ...] = ()
    guide_note_ids: tuple[str, ...] = ()


class StartingClassSection(DetailSectionBase):
    kind: Literal["starting_class"] = "starting_class"
    data: StartingClassData | None = None


class MechanicRuleItem(DetailModel):
    title: str = Field(min_length=1)
    description: str = Field(min_length=1)
    trigger: str | None = None
    effect: str | None = None
    exceptions: tuple[Annotated[str, Field(pattern=r"\S")], ...] = ()


class MechanicThresholdRow(DetailModel):
    label: str = Field(min_length=1)
    range_display: str = Field(min_length=1)
    value_display: str | None = None
    note: str | None = None


class MechanicRelatedEntity(DetailModel):
    entity_id: str = Field(min_length=1)
    name_zh: str | None = None
    name_en: str | None = None
    role: str | None = None


class MechanicData(DetailModel):
    dataset_id: DatasetId
    mode: str | None = None
    summary: str | None = None
    applies_to: tuple[str, ...] = ()
    rules: tuple[MechanicRuleItem, ...] = ()
    thresholds: tuple[MechanicThresholdRow, ...] = ()
    limitations: tuple[str, ...] = ()
    vanilla_comparison: str | None = None
    global_impacts: tuple[str, ...] = ()
    related_entities: tuple[MechanicRelatedEntity, ...] = ()
    evidence_level: Literal["game_param", "game_text", "author_manual", "pending"] = "game_param"
    coverage_note: str | None = None


class MechanicSection(DetailSectionBase):
    kind: Literal["mechanic"] = "mechanic"
    data: MechanicData | None = None


class GeographySection(DetailSectionBase):
    kind: Literal["geography"] = "geography"
    data: GeographyData | None = None


class BiographySection(DetailSectionBase):
    kind: Literal["biography"] = "biography"
    data: BiographyData | None = None


class DialogueArchiveData(DetailModel):
    conversations: tuple[QuestDialogueLinkData, ...] = Field(min_length=1)
    menu_options: tuple[DialogueChoice, ...] = ()
    coverage_note: str = Field(min_length=1)


class DialogueArchiveSection(DetailSectionBase):
    kind: Literal["dialogue_archive"] = "dialogue_archive"
    data: DialogueArchiveData | None = None


class ReviewedStageDialogue(DetailModel):
    stage_id: str = Field(min_length=1)
    dialogue: QuestDialogueLinkData


class ReviewedDialogueSection(DetailModel):
    kind: Literal["reviewed_dialogue"] = "reviewed_dialogue"
    stages: tuple[ReviewedStageDialogue, ...] = Field(min_length=1)


class QuestlineSection(DetailSectionBase):
    kind: Literal["questline"] = "questline"
    data: QuestlineData | None = None


class EnemySection(DetailSectionBase):
    kind: Literal["enemy"] = "enemy"
    data: EnemyData | None = None


class OverviewSection(DetailSectionBase):
    kind: Literal["overview"] = "overview"
    data: OverviewData | None = None


class AcquisitionSection(DetailSectionBase):
    kind: Literal["acquisition"] = "acquisition"
    data: AcquisitionData | None = None


class WeaponSection(DetailSectionBase):
    kind: Literal["weapon"] = "weapon"
    data: WeaponData | None = None


class ArmorSection(DetailSectionBase):
    kind: Literal["armor"] = "armor"
    data: ArmorData | None = None


class SpellSection(DetailSectionBase):
    kind: Literal["spell"] = "spell"
    data: SpellData | None = None


class EquipmentSection(DetailSectionBase):
    kind: Literal["equipment"] = "equipment"
    data: EquipmentData | None = None


class MaterialSection(DetailSectionBase):
    kind: Literal["material"] = "material"
    data: MaterialData | None = None


class LocationSection(DetailSectionBase):
    kind: Literal["location"] = "location"
    data: LocationData | None = None


class RelationshipSummarySection(DetailSectionBase):
    kind: Literal["relationship_summary"] = "relationship_summary"
    data: RelationshipSummaryData | None = None


class EvidenceSection(DetailSectionBase):
    kind: Literal["evidence"] = "evidence"
    data: EvidenceData | None = None


class CraftingSection(DetailSectionBase):
    kind: Literal["crafting"] = "crafting"
    data: CraftingData | None = None


class GenericSection(DetailSectionBase):
    kind: Literal["generic"] = "generic"
    data: GenericData | None = None


class SkillSection(DetailSectionBase):
    kind: Literal["skill"] = "skill"
    data: SkillData | None = None


class DropRelationSection(DetailSectionBase):
    kind: Literal["drops"] = "drops"
    data: DropRelationData | None = None


EntryDetailSection: TypeAlias = Annotated[
    OverviewSection
    | GeographySection
    | BiographySection
    | DialogueArchiveSection
    | DatasetDiffSection
    | StartingClassSection
    | MechanicSection
    | AcquisitionSection
    | WeaponSection
    | ArmorSection
    | SpellSection
    | EquipmentSection
    | MaterialSection
    | LocationSection
    | RelationshipSummarySection
    | EvidenceSection
    | CraftingSection
    | GenericSection
    | SkillSection
    | DropRelationSection
    | EnemySection
    | QuestlineSection,
    Field(discriminator="kind"),
]

# Public aliases make the union readable at call sites and leave room for a
# schema-v1-compatible spelling in adapters.
DetailSection = EntryDetailSection
Section = EntryDetailSection
EntrySection = EntryDetailSection
SectionAvailability = AvailabilityStatus
EntryContext = DetailContext
EntrySource = DetailSourceRef


class EquipmentHint(DetailModel):
    weapon_type: int | None = None
    weight: float | None = None


class WeaponAffinityVariant(DetailModel):
    entity_id: str = Field(min_length=1)
    label: str = Field(min_length=1)


class WeaponAffinities(DetailModel):
    canonical_entity_id: str = Field(min_length=1)
    note: str | None = None
    variants: tuple[WeaponAffinityVariant, ...] = Field(min_length=2)
    source_refs: tuple[DetailSourceRef, ...] = Field(min_length=1)


class SameNameConfiguration(DetailModel):
    entity_id: str = Field(min_length=1)
    name: str = Field(min_length=1)
    hint: EquipmentHint
    stat: DetailStat | None = None


class ReinforcementVariant(DetailModel):
    entity_id: str = Field(min_length=1)
    upgrade_level: int = Field(ge=0)


class ReinforcementData(DetailModel):
    canonical_entity_id: str = Field(min_length=1)
    selected_level: int = Field(ge=0)
    variants: tuple[ReinforcementVariant, ...] = Field(min_length=2)
    source_refs: tuple[DetailSourceRef, ...] = Field(min_length=1)

    @model_validator(mode="after")
    def require_ordered_unique_levels(self) -> "ReinforcementData":
        levels = [item.upgrade_level for item in self.variants]
        if levels != list(range(len(levels))) or len({item.entity_id for item in self.variants}) != len(levels):
            raise ValueError("reinforcement variants must be a complete ordered chain")
        if self.canonical_entity_id != self.variants[0].entity_id or self.selected_level not in levels:
            raise ValueError("reinforcement selection is not a member of the chain")
        return self


class RemembranceReward(DetailModel):
    entity_id: str = Field(min_length=1)
    name_zh: str | None = None
    name_en: str | None = None
    requirements: dict[str, Any] | tuple[Any, ...] | None = None
    source_refs: tuple[DetailSourceRef, ...] = ()
    note: str | None = None


class GuideLinkedEntry(DetailModel):
    """A neighbouring article with a quotation from the indicated guide entry."""

    entity_id: str = Field(pattern=r"^er:[^:]+:.+$")
    entity_type: EntityType
    name_zh: str = Field(min_length=1)
    name_en: str = Field(min_length=1)
    direction: Literal["outgoing", "incoming"]
    kind: GuideLinkKind
    source_type: Literal["mod_guide"] = "mod_guide"
    evidence_id: str = Field(pattern=r"^er:[^:]+:.+$")
    evidence_zh: str = Field(min_length=1, max_length=GUIDE_LINK_TEXT_LIMIT)
    evidence_en: str = Field(min_length=1, max_length=GUIDE_LINK_TEXT_LIMIT)
    qualifier_zh: str | None = Field(default=None, min_length=1, max_length=GUIDE_LINK_TEXT_LIMIT)
    qualifier_en: str | None = Field(default=None, min_length=1, max_length=GUIDE_LINK_TEXT_LIMIT)
    recipe: GuideRecipeQuantities | None = Field(default=None, exclude_if=lambda value: value is None)

    @model_validator(mode="after")
    def check_recipe(self) -> GuideLinkedEntry:
        if (self.kind == "crafting_ingredient") != (self.recipe is not None):
            raise ValueError("only ingredient links carry crafting quantities")
        if self.recipe is not None:
            if self.qualifier_zh != f"×{self.recipe.ingredient_quantity}" or self.qualifier_en != self.qualifier_zh:
                raise ValueError("conflicting ingredient quantities")
            if (self.direction == "incoming") != (self.evidence_id == self.entity_id):
                raise ValueError("crafting evidence must identify the product")
        return self


class CatalogFilterLink(DetailModel):
    facet: Literal["types", "weapon_types", "armor_slots", "subcategories", "place_regions",
                   "factions", "effects", "acquisition_types", "regions"]
    value: str
    label: str | None = None


class CatalogPeer(DetailModel):
    id: str
    name: str
    name_en: str | None = None


class CatalogNavigation(DetailModel):
    filters: tuple[CatalogFilterLink, ...] = Field(min_length=1, max_length=8)
    peers: tuple[CatalogPeer, ...] = Field(max_length=4)


class MechanicLink(DetailModel):
    entity_id: str = Field(pattern=r"^er:(?:goods:[1-9][0-9]*|mechanic:[a-z0-9-]+)$")
    entity_type: Literal["material", "item", "consumable", "mechanic"]
    name_zh: str = Field(min_length=1)
    name_en: str = Field(min_length=1)
    rule_language: Literal["zh"]


class StartingGearLink(DetailModel):
    entity_id: str = Field(pattern=r"^er:class:[1-9][0-9]*$")
    entity_type: Literal["class"]
    name_zh: str = Field(min_length=1)
    name_en: str = Field(min_length=1)
    kind: Literal["starting_equipment", "starting_spells"]


class PlaceVariant(DetailModel):
    entity_id: str = Field(pattern=r"^er:place:[1-9][0-9]{0,19}$")
    kind: Literal["region", "landmark", "grace"]


class GuideTextLayout(DetailModel):
    """Rows contain label start, separating space and exclusive value end in UTF-16 units."""

    intro_end: int = Field(gt=0)
    note_ends: tuple[int, ...] = ()
    rows: tuple[tuple[int, int, int], ...]


class EntryDetail(DetailModel):
    """Stable typed detail envelope for one known entity."""

    schema_version: Literal[ENTRY_DETAIL_SCHEMA_VERSION] = ENTRY_DETAIL_SCHEMA_VERSION
    build_id: str = Field(min_length=1)
    data_version: str | None = None
    profile: str = Field(min_length=1)
    status: Literal["found"] = "found"
    entry: EntryIdentity
    sections: tuple[EntryDetailSection, ...] = Field(min_length=1, max_length=32)
    links: EntryDetailLinks
    image: EntryImage | None = None
    mod_item: ModItem | None = None
    mod_stats: dict[str, float] | None = None
    mod_routes: tuple[ModRoute, ...] = ()
    guide_smithing: GuideSmithing | None = None
    guide_outfit: GuideOutfit | None = None
    replacements: tuple[ModReplacement, ...] = ()
    reinforcement: ReinforcementData | None = None
    weapon_affinities: WeaponAffinities | None = None
    same_name_configurations: tuple[SameNameConfiguration, ...] = ()
    remembrance_rewards: tuple[RemembranceReward, ...] = ()
    guide_links: tuple[GuideLinkedEntry, ...] = ()
    guide_layout: dict[Literal["zh", "en"], GuideTextLayout] = Field(
        default_factory=dict, exclude_if=lambda value: not value,
    )
    catalog_navigation: CatalogNavigation | None = None
    mechanic_links: tuple[MechanicLink, ...] = Field(default=(), exclude_if=lambda links: not links)
    starting_gear_links: tuple[StartingGearLink, ...] = Field(default=(), exclude_if=lambda links: not links)
    place_variants: tuple[PlaceVariant, ...] | None = Field(
        default=None, min_length=2, max_length=3, exclude_if=lambda value: value is None,
    )

    @model_serializer(mode="wrap")
    def _omit_empty_guide_links(self, handler: SerializerFunctionWrapHandler):
        data = handler(self)
        if self.catalog_navigation is None:
            data.pop("catalog_navigation", None)
        if not self.guide_links:
            data.pop("guide_links", None)
        if self.mod_item is None:
            data.pop("mod_item", None)
        elif not self.mod_item.acquisition_evidence and isinstance(data.get("mod_item"), dict):
            data["mod_item"].pop("acquisition_evidence", None)
        if self.mod_item is None or not self.mod_stats:
            data.pop("mod_stats", None)
        if self.mod_item is None or not self.mod_routes:
            data.pop("mod_routes", None)
        if self.mod_item is None or self.guide_smithing is None:
            data.pop("guide_smithing", None)
        if self.mod_item is None or self.guide_outfit is None:
            data.pop("guide_outfit", None)
        if not self.replacements:
            data.pop("replacements", None)
        return data


# The design document uses both names in its diagrams; keep the response name
# as an additive alias rather than creating a second wire model.
EntryDetailResponse = EntryDetail
DetailResponse = EntryDetail


__all__ = [
    "AcquisitionData",
    "AcquisitionRecord",
    "AcquisitionSection",
    "ArmorData",
    "ArmorSection",
    "AvailabilityStatus",
    "CraftingData",
    "CraftingSection",
    "DatasetDiffData",
    "DatasetDiffItem",
    "DatasetDiffSection",
    "DETAIL_SCHEMA_VERSION",
    "DetailAvailability",
    "DetailContext",
    "DetailContextValue",
    "DetailDataContext",
    "DetailFact",
    "DetailKind",
    "DetailModel",
    "DetailSection",
    "DetailSectionBase",
    "DetailResponse",
    "DetailSourceRef",
    "DetailStat",
    "DetailSectionKind",
    "ENTRY_DETAIL_SCHEMA_VERSION",
    "EntryDetail",
    "EntryDetailLinks",
    "EntryDetailRequest",
    "EntryDetailResponse",
    "EntryDetailSection",
    "EntrySection",
    "EntryContext",
    "EntryIdentity",
    "EntrySourceRef",
    "EntrySource",
    "EquipmentData",
    "EquipmentSection",
    "EnemyResistance",
    "EnemyEncounter",
    "EnemyStat",
    "EnemyData",
    "EnemySection",
    "EvidenceData",
    "EvidenceItem",
    "EvidenceRelatedEntity",
    "EvidenceSection",
    "GenericData",
    "GenericSection",
    "GuideLinkedEntry",
    "LocationData",
    "LocationSection",
    "MaterialData",
    "MaterialSection",
    "MechanicData",
    "MechanicRelatedEntity",
    "MechanicRuleItem",
    "MechanicSection",
    "MechanicThresholdRow",
    "OverviewData",
    "OverviewSection",
    "PlaceVariant",
    "RelationshipSummaryData",
    "RelationshipSummarySection",
    "QuestConditionData",
    "QuestDialogueLinkData",
    "QuestEntityLink",
    "QuestEvidence",
    "QuestEvidenceLevel",
    "QuestlineData",
    "QuestlineSection",
    "QuestRewardData",
    "QuestStageData",
    "QuestStateChangeData",
    "QuestTransitionData",
    "Section",
    "SectionAvailability",
    "SourceRef",
    "SpellData",
    "SpellSection",
    "StartingClassData",
    "StartingClassItemLink",
    "StartingClassSection",
    "ClassArmorSetGroup",
    "ClassGuideEntityRef",
    "ClassGuideItem",
    "WeaponData",
    "WeaponSection",
]
