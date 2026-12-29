"""Composition service for the additive typed entry-detail contract.

P5-T1 deliberately composes the already published P0 ``EntityResponse``.  It
does not read Param files or add SQLite tables.  Later P5 tasks can replace
individual section builders with schema-v2 projections while keeping this
stable envelope and its routing rules.
"""

from __future__ import annotations

from collections.abc import Iterable, Mapping
from datetime import date, datetime
import json
import logging
import re
import unicodedata
from typing import Any, ClassVar
from urllib.parse import quote

from elden_rag.application.acquisition_clues import geographic_clue
from elden_rag.application.acquisition_presentation import (
    sanitize_acquisition_dict,
    sanitize_acquisition_fields,
    sanitize_public_text,
)
from elden_rag.application.mechanic_presentation import player_mechanic_text, project_mechanic
from elden_rag.application.diff_presentation import project_public_dataset_diff_section
from elden_rag.application.location_disambiguation import (
    build_location_disambiguation,
    clean_location_name,
    load_repository_geography_map,
)
from elden_rag.application.quest_labels import _label as _safe_label
from elden_rag.domain.text_sources import native_text_prefix
from elden_rag.storage.acquisition_labels import localized_clue
from elden_rag.storage.local_repairs import active_repairs, dialogue_grant, npc_drop
from elden_rag.storage.map_routes import acquisition_evidence
from elden_rag.storage.topic_remembrances import is_remembrance_exchange, remembrances_available

logger = logging.getLogger(__name__)

from elden_rag.domain.acquisition import disputed_acquisition_field
from elden_rag.domain.entry_detail import (
    BiographyExcerpt,
    BiographySection,
    DatasetDiffSection,
    DialogueArchiveSection,
    GeographySection,
    ReviewedDialogueSection,
    AcquisitionData,
    AcquisitionRecord,
    AcquisitionSection,
    ArmorData,
    ArmorSection,
    AvailabilityStatus,
    CraftingSection,
    DetailContext,
    DetailDataContext,
    DetailFact,
    DetailKind,
    DetailSectionKind,
    DetailSourceRef,
    DetailStat,
    DropLinkedEntity,
    DropRelationData,
    DropRelationSection,
    EntryDetail,
    EntryDetailLinks,
    EntryDetailRequest,
    EntryDetailSection,
    EntryIdentity,
    EquipmentData,
    EquipmentSection,
    EnemyData,
    EnemyStat,
    EnemySection,
    EvidenceData,
    EvidenceItem,
    EvidenceRelatedEntity,
    EvidenceSection,
    GenericData,
    GenericSection,
    GuideLinkedEntry,
    LocationData,
    LocationSection,
    MaterialData,
    MaterialSection,
    MechanicSection,
    OverviewData,
    OverviewSection,
    QuestConditionData,
    QuestDialogueLinkData,
    QuestEntityLink,
    QuestEvidence,
    QuestlineData,
    QuestlineSection,
    QuestMention,
    QuestRewardData,
    QuestStageData,
    QuestStateChangeData,
    QuestTransitionData,
    RelationshipSummaryData,
    RelationshipSummarySection,
    ReinforcementData,
    ReinforcementVariant,
    SameNameConfiguration,
    RemembranceReward,
    EquipmentHint,
    WeaponAffinities,
    WeaponAffinityVariant,
    SpellData,
    SpellSection,
    SkillData,
    SkillLinkedEntity,
    SkillRecordData,
    SkillReferenceValueData,
    SkillSection,
    StartingClassSection,
    WeaponSkillSlotData,
    WeaponData,
    WeaponSection,
)
from elden_rag.domain.relation_graph import RelationGraph, RelationGraphRequest
from elden_rag.application.boss_encounters import encounter_candidate
from elden_rag.application.relation_graph_service import RelationGraphService, boss_character_relations
from elden_rag.domain.detail_mechanics import EQUIPMENT_PROJECTION_VERSION, ENEMY_PROJECTION_VERSION


class EntryDetailNotFound(LookupError):
    """Raised when the legacy entity projection cannot resolve an entity."""


class EntryDetailService:
    """Build one typed detail response from an existing read-only search service."""

    _VALID_SECTION_KINDS: ClassVar[frozenset[str]] = frozenset(
        {
            "biography",
            "dialogue_archive",
            "geography",
            "dataset_diff",
            "starting_class",
            "mechanic",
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
            "drops",
            "questline",
            "enemy",
        }
    )
    _ITEM_LIKE_TYPES: ClassVar[frozenset[str]] = frozenset(
        {
            "weapon",
            "shield",
            "armor",
            "talisman",
            "sorcery",
            "incantation",
            "ash_of_war",
            "spirit_ash",
            "material",
            "consumable",
            "item",
        }
    )
    _AMMO_SUBCATEGORIES: ClassVar[frozenset[str]] = frozenset(
        {
            "ammo",
            "arrow",
            "arrows",
            "bolt",
            "bolts",
            "great_arrow",
            "great_arrows",
            "great_bolt",
            "great_bolts",
        }
    )
    _UNKNOWN_SUBCATEGORIES: ClassVar[frozenset[str]] = frozenset(
        {
            "unknown",
            "unknown_subtype",
            "unknown_subcategory",
            "unresolved",
            "unresolved_subtype",
            "unresolved_subcategory",
            "mystery",
        }
    )
    _SOURCE_SENSITIVE_KEYS: ClassVar[frozenset[str]] = frozenset(
        {
            "absolute_path",
            "file",
            "local_param_row_id",
            "local_path",
            "path",
            "record_id",
            "record_ids",
            "source_flag_id",
            "source_record_id",
        }
    )
    _WINDOWS_PATH = re.compile(r"(?i)(?<![\w])(?:[a-z]:[\\/]|\\\\)[^\s\"']+")
    _ACQUISITION_OCCURRENCE = re.compile(r"\s*\((\d+)\)\s*$")
    _ACQUISITION_UNCONFIRMED = re.compile(
        r"\s*\(region unconfirmed\)\s*$", re.IGNORECASE
    )
    _AFFINITY_ZH_LABELS: ClassVar[dict[str, str]] = {
        "standard": "普通",
        "heavy": "厚重",
        "keen": "锋利",
        "quality": "优质",
        "fire": "火焰",
        "flame_art": "焰术",
        "lightning": "雷电",
        "sacred": "神圣",
        "magic": "魔力",
        "cold": "寒冷",
        "poison": "毒",
        "blood": "血",
        "occult": "神秘",
    }
    _AFFINITY_ZH_TO_EN_KEY: ClassVar[dict[str, str]] = {
        zh: key for key, zh in _AFFINITY_ZH_LABELS.items()
    }
    _AFFINITY_ORDER: ClassVar[tuple[str, ...]] = (
        "standard", "普通",
        "heavy", "厚重",
        "keen", "锋利",
        "quality", "优质",
        "fire", "火焰",
        "flame_art", "焰术",
        "lightning", "雷电",
        "sacred", "神圣",
        "magic", "魔力",
        "cold", "寒冷",
        "poison", "毒",
        "blood", "血",
        "occult", "神秘",
    )
    _REGION_ZH: ClassVar[dict[str, str]] = {
        "Abyssal": "谷底森林",
        "Ainsel River": "安瑟尔河",
        "Altus": "亚坛高原",
        "Ancient Ruins": "劳弗古遗迹",
        "Belurat": "“塔之镇”贝瑞特",
        "Caelid": "盖利德",
        "Cerulean": "青蓝海岸",
        "Consecrated Snowfield": "化圣雪原",
        "Deeproot Depths": "深根底层",
        "Enir Ilim": "艾尼尔·伊利姆",
        "Ensis": "恩希斯城",
        "Farum Azula": "逐渐崩毁的法姆·亚兹拉",
        "Gravesite": "墓地平原",
        "Haligtree": "米凯拉的圣树",
        "Jagged Peak": "尖刺山",
        "Leyndell": "王城罗德尔",
        "Limgrave": "宁姆格福",
        "Liurnia": "湖之利耶尼亚",
        "Mohgwyn": "蒙格温王朝",
        "Mountaintops of the Giants": "巨人山顶",
        "Mt. Gelmir": "格密尔火山",
        "Rauh Base": "劳弗古遗迹下方",
        "Raya Lucaria Academy": "魔法学院雷亚卢卡利亚",
        "Roundtable Hold": "圆桌厅堂",
        "Scadu Altus": "幽影亚坛",
        "Shadow Keep": "幽影城",
        "Siofra River": "希芙拉河",
        "Stormveil": "史东薇尔城",
        "Weeping": "啜泣半岛",
    }

    def __init__(self, search_service: Any) -> None:
        if search_service is None:
            raise TypeError("EntryDetailService requires a search service")
        self.search_service = search_service
        self._relation_graph_service = RelationGraphService(search_service)
        self._name_zh_cache: dict[tuple[str, tuple[str, ...]], str | None] = {}
        self._location_disambiguation_cache: tuple[dict[str, str], dict[str, dict[str, str]]] | None = None

    def _location_disambiguation(self) -> tuple[dict[str, str], dict[str, dict[str, str]]]:
        if self._location_disambiguation_cache is not None:
            return self._location_disambiguation_cache
        repository = getattr(self.search_service, "repository", None)
        iter_entities = getattr(repository, "iter_entities", None)
        if self.is_public_profile or not callable(iter_entities):
            self._location_disambiguation_cache = ({}, {})
            return self._location_disambiguation_cache
        try:
            entities = list(iter_entities())
            geo_map = load_repository_geography_map(repository)
            self._location_disambiguation_cache = build_location_disambiguation(entities, geo_map)
        except Exception as exc:
            # Never poison the process-wide cache on transient read failures;
            # emit structured, text-free diagnostics and allow subsequent recovery.
            logger.warning(
                "entry_detail stage=location_disambiguation failed "
                "dataset=%s build=%s error_type=%s",
                self.serving_dataset_id or "default",
                self.build_id or "unknown",
                type(exc).__name__,
            )
            return ({}, {})
        return self._location_disambiguation_cache

    @property
    def build_id(self) -> str | None:
        value = getattr(self.search_service, "build_id", None)
        if value is None:
            return None
        text = str(value).strip()
        return text or None

    @property
    def profile(self) -> str:
        value = getattr(self.search_service, "profile", "local-full")
        value = getattr(value, "value", value)
        text = str(value).strip()
        return text or "local-full"

    @property
    def serving_dataset_id(self) -> str | None:
        explicit = getattr(self.search_service, "serving_dataset_id", None)
        if isinstance(explicit, str) and explicit.strip():
            return explicit.strip()
        prefix = str(getattr(self.search_service, "api_prefix", "") or "").strip()
        if prefix.startswith("/datasets/"):
            return prefix.removeprefix("/datasets/").strip("/") or None
        return None

    @property
    def is_public_profile(self) -> bool:
        repository = getattr(self.search_service, "repository", None)
        return bool(
            getattr(repository, "public_only", False)
        )

    @classmethod
    def _affinity_label_zh(cls, raw: str) -> str:
        key = raw.removeprefix("affinity:").strip()
        return cls._AFFINITY_ZH_LABELS.get(key, key)

    @classmethod
    def _affinities_match(cls, requested: str, candidate: str | None) -> bool:
        if candidate is None:
            return False
        req = requested.removeprefix("affinity:").strip()
        cand = candidate.removeprefix("affinity:").strip()
        if req == cand:
            return True
        if cls._AFFINITY_ZH_LABELS.get(req) == cand or cls._AFFINITY_ZH_LABELS.get(cand) == req:
            return True
        req_en = cls._AFFINITY_ZH_TO_EN_KEY.get(req, req)
        cand_en = cls._AFFINITY_ZH_TO_EN_KEY.get(cand, cand)
        return req_en == cand_en

    def _resolve_canonical_weapon_variant(
        self,
        request: EntryDetailRequest,
        entity: Mapping[str, Any],
    ) -> tuple[EntryDetailRequest, Mapping[str, Any]] | None:
        """Resolve a non-primary Mod weapon affinity variant onto its canonical weapon."""
        if self.is_public_profile:
            return None
        identity = str(entity.get("identity_id") or "")
        parts = identity.split(":")
        is_mod_weapon_variant = (
            not entity.get("identity_primary")
            and len(parts) >= 6
            and parts[:3] == ["er", "identity", "entry"]
            and parts[3] != "eldenring"
            and parts[4] == "weapon"
            and str(entity.get("form_id") or "").startswith("affinity:")
        )
        if not is_mod_weapon_variant:
            return None
        repository = getattr(self.search_service, "repository", None)
        id_reader = getattr(repository, "identity_member_ids", None)
        many_reader = getattr(repository, "get_entities_many", None)
        if not callable(id_reader) or not callable(many_reader):
            return None
        members = many_reader(id_reader(str(entity["entity_id"])))
        primary = next((row for row in members.values() if row.get("identity_primary")), None)
        if primary is None or str(primary["entity_id"]) == str(entity["entity_id"]):
            return None
        variant_affinity = str(entity.get("form_id") or "").removeprefix("affinity:").strip()
        canonical_id = str(primary["entity_id"])
        next_req = request.model_copy(
            update={
                "entity_id": canonical_id,
                **({"affinity": variant_affinity} if (request.affinity is None and variant_affinity) else {}),
            }
        )
        canonical_legacy = self.search_service.get_entity(canonical_id)
        canonical_resp = self._as_mapping(canonical_legacy)
        canonical_ent = self._as_mapping(canonical_resp.get("entity")) if canonical_resp is not None else None
        if canonical_resp is None or str(canonical_resp.get("status") or "") != "found" or canonical_ent is None:
            return None
        return next_req, canonical_resp

    def get_detail(
        self,
        request: EntryDetailRequest | Mapping[str, Any] | str,
    ) -> EntryDetail:
        """Return a typed detail or raise a transport-neutral not-found error."""

        normalized = self._coerce_request(request)
        legacy = self.search_service.get_entity(normalized.entity_id)
        response = self._as_mapping(legacy)
        if response is None:
            raise EntryDetailNotFound(normalized.entity_id)
        entity = self._as_mapping(response.get("entity"))
        if str(response.get("status") or "") != "found" or entity is None:
            raise EntryDetailNotFound(normalized.entity_id)
        resolved_variant = self._resolve_canonical_weapon_variant(normalized, entity)
        if resolved_variant is not None:
            normalized, response = resolved_variant
            entity = self._as_mapping(response.get("entity"))  # type: ignore[assignment]
            assert entity is not None
        return self._compose(normalized, response, entity)

    get_entry_detail = get_detail
    compose = get_detail

    def get_relation_graph(
        self,
        request: RelationGraphRequest | Mapping[str, Any] | str,
    ) -> RelationGraph:
        """Return the bounded reviewed relationship graph for one entry."""

        return self._relation_graph_service.get_graph(request)

    get_entry_graph = get_relation_graph
    get_graph = get_relation_graph

    @staticmethod
    def _coerce_request(
        request: EntryDetailRequest | Mapping[str, Any] | str,
    ) -> EntryDetailRequest:
        if isinstance(request, EntryDetailRequest):
            return request
        if isinstance(request, str):
            return EntryDetailRequest(entity_id=request)
        if isinstance(request, Mapping):
            return EntryDetailRequest.model_validate(request)
        model_dump = getattr(request, "model_dump", None)
        if callable(model_dump):
            return EntryDetailRequest.model_validate(model_dump(mode="python"))
        entity_id = getattr(request, "entity_id", None)
        if entity_id is not None:
            return EntryDetailRequest(entity_id=str(entity_id))
        raise TypeError("detail request must contain an entity_id")

    @staticmethod
    def classify_entity(
        entity_type: str | None,
        subcategory: str | None = None,
    ) -> DetailKind:
        """Map P0 categories to stable detail kinds.

        The mapping accepts unknown future values and sends them to the
        generic route.  Ammunition intentionally remains a ``weapon`` entity
        at the P0 level but gets its own detail kind for the later migration.
        """

        normalized_type = str(entity_type or "").strip().casefold()
        normalized_subcategory = str(subcategory or "").strip().casefold()
        if normalized_subcategory in EntryDetailService._UNKNOWN_SUBCATEGORIES:
            return "unknown"
        if normalized_type == "weapon":
            if normalized_subcategory in EntryDetailService._AMMO_SUBCATEGORIES:
                return "ammo"
            return "weapon"
        if normalized_type in {
            "npc",
            "shield",
            "armor",
            "talisman",
            "sorcery",
            "incantation",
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
        }:
            return normalized_type  # type: ignore[return-value]
        return "unknown"

    route_entity = classify_entity
    detail_kind_for_entity = classify_entity

    @classmethod
    def section_kinds_for_entity(
        cls,
        entity_type: str | None,
        subcategory: str | None = None,
    ) -> tuple[DetailSectionKind, ...]:
        """Return the default deterministic section order for an entity."""

        normalized_type = str(entity_type or "").strip().casefold()
        detail_kind = cls.classify_entity(entity_type, subcategory)
        result: list[DetailSectionKind] = ["overview"]
        if detail_kind in {"weapon", "ammo", "shield"}:
            result.append("weapon")
        elif detail_kind == "armor":
            result.append("armor")
        elif detail_kind in {"boss", "creature"}:
            result.append("enemy")
        elif detail_kind in {"sorcery", "incantation"}:
            result.append("spell")
        elif detail_kind in {"talisman", "ash_of_war", "spirit_ash"}:
            result.append("equipment")
        elif detail_kind == "material":
            result.append("material")
        elif detail_kind == "location":
            result.append("location")
        elif detail_kind == "skill":
            result.append("skill")
        elif detail_kind == "unknown":
            result.append("generic")

        if normalized_type in cls._ITEM_LIKE_TYPES and detail_kind != "unknown":
            result.append("acquisition")
        if normalized_type == "character" and detail_kind == "character":
            result.append("relationship_summary")
            result.append("questline")
        # Evidence is part of the stable shell even when its state is no_data.
        result.append("evidence")
        return tuple(result)

    default_section_kinds = section_kinds_for_entity

    def _compose(
        self,
        request: EntryDetailRequest,
        response: Mapping[str, Any],
        entity: Mapping[str, Any],
    ) -> EntryDetail:
        entity_type = self._text(entity.get("entity_type")) or "unknown"
        subcategory = self._text(entity.get("subcategory")) or "unknown"
        detail_kind = self.classify_entity(entity_type, subcategory)
        aliases = self._aliases(response, entity)
        resolved_entity_id = self._safe_text(entity.get("entity_id")) or request.entity_id
        raw_name_zh = self._safe_text(entity.get("name_zh"))
        raw_name_en = self._safe_text(entity.get("name_en"))
        disambiguation_hint: str | None = None
        disambiguation_hint_en: str | None = None
        if entity_type == "location":
            loc_clean_names, loc_hints = self._location_disambiguation()
            raw_name_zh = loc_clean_names.get(resolved_entity_id) or clean_location_name(raw_name_zh, raw_name_en)
            hint_obj = loc_hints.get(resolved_entity_id)
            if hint_obj:
                disambiguation_hint = hint_obj.get("zh") or None
                disambiguation_hint_en = hint_obj.get("en") or None
        description = self._safe_text(entity.get("description"))
        if entity_type == "mechanic":
            description = player_mechanic_text(description)
            raw_name_zh = player_mechanic_text(raw_name_zh)
            aliases = tuple(name for alias in aliases if (name := player_mechanic_text(alias)))
        entry = EntryIdentity(
            entity_id=resolved_entity_id,
            game_id=self._safe_text(entity.get("game_id")),
            entity_type=entity_type,
            subcategory=subcategory,
            detail_kind=detail_kind,
            name_zh=raw_name_zh,
            name_en=raw_name_en,
            disambiguation_hint=disambiguation_hint,
            disambiguation_hint_en=disambiguation_hint_en,
            aliases=aliases,
            identity_id=self._safe_text(entity.get("identity_id")),
            form_id=self._safe_text(entity.get("form_id")),
            identity_primary=self._bool_value(entity.get("identity_primary"), False),
            is_dlc=None if entity.get("is_dlc") is None else self._bool_value(entity.get("is_dlc"), False),
            description=description,
            verification_status=self._safe_text(entity.get("verification_status")),
        )

        stats = self._rows(response.get("stats"))
        reinforcement = self._reinforcement_data(entity)
        if reinforcement is not None and request.upgrade_level is None:
            request = request.model_copy(update={"upgrade_level": reinforcement.selected_level})
        if detail_kind in {"weapon", "ammo", "shield", "armor"}:
            stats = self._equipment_stats(request.entity_id, stats, entity)
        facts = self._rows(response.get("facts"))
        acquisitions = self._rows(response.get("acquisitions"))
        if entry.description and entity_type in self._ITEM_LIKE_TYPES and detail_kind != "unknown":
            guide_lines = {
                condition.get("summary_zh")
                for route in acquisitions if route.get("acquisition_type") == "author_guide"
                for condition in self._rows(route.get("requirements"))
            }
            if guide_lines:
                description = "\n".join(line for line in entry.description.splitlines() if line not in guide_lines)
                entry = entry.model_copy(update={"description": description or None})
        relations = self._rows(response.get("relations"))
        evidence = self._rows(response.get("evidence"))
        entity_rows = [entity]

        overview_sources = self._sources_for_rows([*entity_rows, *facts])
        overview = OverviewSection(
            availability="available",
            context=self._context(request, None, overview_sources),
            data=OverviewData(
                description=entry.description,
                facts=tuple(self._fact(row) for row in facts),
            ),
            source_refs=overview_sources,
        )

        sections_by_kind: dict[str, EntryDetailSection] = {"overview": overview}
        sections_by_kind.update(
            self._specialized_sections(
                request,
                detail_kind,
                entity_type,
                subcategory,
                stats,
                entity,
            )
        )
        is_guide = getattr(self.search_service.repository, "is_mod_guide", False) is True
        skill_section = None if is_guide else self._skill_section(request, entity)
        if skill_section is not None:
            sections_by_kind["skill"] = skill_section
        drop_section = self._drop_relation_section(request, entity)
        if drop_section is not None:
            sections_by_kind["drops"] = drop_section
        if entity_type in self._ITEM_LIKE_TYPES and detail_kind != "unknown":
            sections_by_kind["acquisition"] = self._acquisition_section(
                request,
                acquisitions,
            )
        if entity_type == "character" and detail_kind == "character":
            sections_by_kind["relationship_summary"] = self._relationship_section(
                request,
                entity.get("entity_id") or request.entity_id,
                relations,
            )
            if getattr(self.search_service, "quest_enabled", False):
                sections_by_kind["questline"] = self._questline_section(
                    request,
                    entity.get("entity_id") or request.entity_id,
                )
        sections_by_kind["evidence"] = self._evidence_section(
            request,
            evidence,
            entry,
            response_build_id=self._text(response.get("build_id")),
        )

        default_kinds = list(self.section_kinds_for_entity(entity_type, subcategory))
        if (detail_kind == "boss" and relations and not is_guide and not self.is_public_profile
                and self.profile == "local-full" and response.get("build_id") == entity.get("build_id") == self.build_id
                and (not request.include or "relationship_summary" in request.include)):
            reviews = getattr(self.search_service.repository, "character_directory_reviews", None)
            if callable(reviews):
                people = {row["entity_id"]: row for row in self._rows(response.get("related_entities"))
                          if row.get("entity_id")}
                facts = boss_character_relations(entity, relations, people, reviews())
                if facts:
                    sections_by_kind["relationship_summary"] = self._relationship_section(
                        request, resolved_entity_id, list(facts),
                    )
                    default_kinds.insert(default_kinds.index("evidence"), "relationship_summary")
        if is_guide and "skill" in default_kinds:
            default_kinds.remove("skill")
        if entity_type == 'character' and entity.get('identity_primary') and entity.get('identity_id'):
            enemy = self._enemy_section(request)
            if enemy.availability in {'available', 'partial'}:
                sections_by_kind['enemy'] = enemy
                default_kinds.append('enemy')
        enrichment_reader = getattr(self.search_service.repository, "enrichments_for_entity", None)
        if not self.is_public_profile and callable(enrichment_reader):
            for raw in enrichment_reader(request.entity_id):
                if raw.get("kind") == "reviewed_dialogue":
                    quest = sections_by_kind.get("questline")
                    if isinstance(quest, QuestlineSection) and quest.data:
                        review = ReviewedDialogueSection.model_validate(raw)
                        additions: dict[str, list[QuestDialogueLinkData]] = {}
                        for item in review.stages:
                            additions.setdefault(item.stage_id, []).append(item.dialogue)
                        def merge_dialogues(stage: QuestStageData) -> QuestStageData:
                            added = additions.get(stage.stage_id, ())
                            covered = {line.document_id for dialogue in added for line in (
                                *dialogue.lines, *(line for choice in dialogue.choices for line in choice.response),
                            )}
                            return stage.model_copy(update={"dialogue_links": (
                                *(dialogue for dialogue in stage.dialogue_links if dialogue.document_id not in covered), *added,
                            )})
                        stages = tuple(merge_dialogues(stage) for stage in quest.data.stages)
                        sections_by_kind["questline"] = quest.model_copy(update={
                            "data": quest.data.model_copy(update={"stages": stages}),
                        })
                    continue
                model = {
                    "biography": BiographySection,
                    "geography": GeographySection,
                    "dialogue_archive": DialogueArchiveSection,
                    "dataset_diff": DatasetDiffSection,
                    "starting_class": StartingClassSection,
                    "mechanic": MechanicSection,
                }.get(raw.get("kind"))
                if model is not None:
                    if raw.get("kind") == "dataset_diff":
                        owner = self.serving_dataset_id
                        raw_data = self._as_mapping(raw.get("data"))
                        if not owner or owner == "eldenring":
                            continue
                        if raw_data is not None and (raw_data.get("dataset_id") != owner
                                                     or raw_data.get("paired_dataset_id") != "eldenring"):
                            continue
                    section = model.model_validate(raw)
                    if isinstance(section, MechanicSection) and section.data is not None:
                        section = section.model_copy(update={"data": project_mechanic(section.data)})
                    if isinstance(section, BiographySection):
                        section = self._curate_biography_section(section, entity, evidence)
                    if isinstance(section, DatasetDiffSection):
                        repo_lookup = getattr(self.search_service.repository, "get_entity", None)
                        section = project_public_dataset_diff_section(
                            section,
                            entity_lookup=repo_lookup if callable(repo_lookup) else None,
                            enrichments=enrichment_reader,
                        )
                    sections_by_kind[section.kind] = section
                    default_kinds.insert(1, section.kind)
        acquisition = sections_by_kind.get("acquisition")
        geography = sections_by_kind.get("geography")
        if (isinstance(acquisition, AcquisitionSection) and acquisition.availability == "no_data"
                and isinstance(geography, GeographySection) and entry.entity_id == request.entity_id):
            repository = self.search_service.repository
            clue = geographic_clue(
                dataset=self.serving_dataset_id, build_id=getattr(repository, "build_id", None),
                entry=entry, rows=acquisitions, geography=geography, lookup=getattr(repository, "get_entity", None),
            )
            if clue:
                sections_by_kind["acquisition"], sections_by_kind["geography"] = clue
        archive = sections_by_kind.get("dialogue_archive")
        quest = sections_by_kind.get("questline")
        if isinstance(archive, DialogueArchiveSection) and archive.data:
            stage_additions: dict[str, list[QuestDialogueLinkData]] = {}
            for dialogue in archive.data.conversations:
                if dialogue.guide_stage_id:
                    stage_additions.setdefault(dialogue.guide_stage_id, []).append(dialogue)
            # Guide-reviewed options belong to their actual stage, never a global menu.
            # A missing response remains absent, rather than inventing NPC speech.
            for choice in archive.data.menu_options:
                if choice.guide_stage_id and choice.evidence_status != "unknown" and choice.field_evidence:
                    stage_additions.setdefault(choice.guide_stage_id, []).append(QuestDialogueLinkData(
                        dialogue_link_id=f"choice:{choice.label_document_id}:{choice.guide_stage_id}",
                        document_id=choice.label_document_id or choice.guide_stage_id,
                        speaker_attribution="manual_review", choices=(choice.model_copy(update={"condition": None}) if choice.condition == "选项是否出现取决于当时进度" else choice,),
                        scene_title="交谈选择", field_evidence=choice.field_evidence,
                    ))
            if isinstance(quest, QuestlineSection) and quest.data:
                stages = []
                for stage in quest.data.stages:
                    existing_labels = {c.label for d in stage.dialogue_links for c in d.choices}
                    additions = [d for d in stage_additions.get(stage.stage_id, ()) if not d.choices or any(c.label not in existing_labels for c in d.choices)]
                    stages.append(stage.model_copy(update={"dialogue_links": (*stage.dialogue_links, *additions)}))
                sections_by_kind["questline"] = quest.model_copy(update={"data": quest.data.model_copy(update={"stages": tuple(stages)})})
            contextual = tuple(d for d in archive.data.conversations if d.scene_title and not d.guide_stage_id)
            if contextual:
                sections_by_kind["dialogue_archive"] = archive.model_copy(update={"data": archive.data.model_copy(update={"conversations": contextual, "menu_options": ()})})
            else:
                sections_by_kind.pop("dialogue_archive", None)
                default_kinds = [k for k in default_kinds if k != "dialogue_archive"]
        if "skill" in sections_by_kind and "skill" not in default_kinds:
            insert_at = default_kinds.index("evidence") if "evidence" in default_kinds else len(default_kinds)
            default_kinds.insert(insert_at, "skill")
        if "drops" in sections_by_kind and "drops" not in default_kinds:
            insert_at = default_kinds.index("evidence") if "evidence" in default_kinds else len(default_kinds)
            default_kinds.insert(insert_at, "drops")
        selected_kinds = self._selected_section_kinds(request, default_kinds)
        sections: list[EntryDetailSection] = []
        for kind in selected_kinds:
            if kind == "questline" and not getattr(self.search_service, "quest_enabled", False):
                continue
            section = sections_by_kind.get(kind)
            if section is None:
                if kind == "crafting":
                    section = self._crafting_section(request)
                else:
                    section = self._not_applicable_section(
                        kind,
                        self._context(request, None, ()),
                    )
            sections.append(section)

        if not sections:
            # The request model currently prevents this, but retaining a
            # defensive fallback keeps the outer contract valid if a future
            # include policy is changed.
            sections.append(overview)

        build_id = self._text(response.get("build_id")) or self.build_id
        if not build_id:
            build_id = "unbound-build"
        encoded_id = quote(entry.entity_id, safe="")
        repository = self.search_service.repository
        members = getattr(repository, "crafting_members", None) if getattr(repository, "build_id", None) == build_id else None
        prefix = getattr(self.search_service, "api_prefix", "")
        path = f"{prefix}/v1/entries/{encoded_id}"
        links = EntryDetailLinks(
            self=f"{path}/detail",
            relations=f"{path}/relations",
            crafting=None if isinstance(members, frozenset) and entry.entity_id not in members else f"{path}/crafting",
            legacy_entity=f"{prefix}/v1/entities/{encoded_id}",
        )
        return EntryDetail(
            build_id=build_id,
            data_version=self._data_version(),
            profile=self.profile,
            entry=entry,
            sections=tuple(sections),
            links=links,
            reinforcement=reinforcement,
            weapon_affinities=self._weapon_affinities(entity),
            same_name_configurations=self._same_name_configurations(entity),
            remembrance_rewards=self._remembrance_rewards(request.entity_id, entity),
            guide_links=self._guide_links(entry, build_id),
        )

    def _guide_links(self, entry: EntryIdentity, build_id: str) -> tuple[GuideLinkedEntry, ...]:
        if entry.subcategory != "mod_guide" or self.is_public_profile:
            return ()
        repository = self.search_service.repository
        if not getattr(repository, "is_mod_guide", False) or repository.build_id != build_id:
            return ()
        reader = getattr(repository, "guide_links", None)
        if not callable(reader):
            return ()
        dataset = self.serving_dataset_id
        if dataset and dataset != getattr(repository, "guide_dataset_id", None):
            return ()
        linked = []
        for row in reader(entry.entity_id):
            outgoing = row.source_id == entry.entity_id
            if not outgoing and row.target_id != entry.entity_id:
                continue
            linked.append(GuideLinkedEntry(
                entity_id=row.target_id if outgoing else row.source_id,
                entity_type=row.target_type if outgoing else row.source_type,
                name_zh=self._safe_text(row.target_name_zh if outgoing else row.source_name_zh),
                name_en=self._safe_text(row.target_name_en if outgoing else row.source_name_en),
                direction="outgoing" if outgoing else "incoming",
                kind=row.kind,
                evidence_id=row.evidence_id,
                evidence_zh=self._safe_text(row.evidence_zh),
                evidence_en=self._safe_text(row.evidence_en),
                qualifier_zh=self._safe_text(row.qualifier_zh),
                qualifier_en=self._safe_text(row.qualifier_en),
                recipe=row.recipe,
            ))
        return tuple(linked)

    def _weapon_affinities(self, entity: Mapping[str, Any]) -> WeaponAffinities | None:
        identity = str(entity.get("identity_id") or "")
        parts = identity.split(":")
        is_mod_weapon = (
            len(parts) >= 6
            and parts[:3] == ["er", "identity", "entry"]
            and parts[3] != "eldenring"
            and parts[4] == "weapon"
        )
        if self.is_public_profile or not is_mod_weapon:
            return None
        repository = self.search_service.repository
        members = repository.get_entities_many(repository.identity_member_ids(str(entity["entity_id"])))
        ordered = sorted(members.values(), key=lambda row: (not row.get("identity_primary"), int(row["entity_id"].rsplit(":",1)[1])))
        if len(ordered) < 2 or not ordered[0].get("identity_primary"):
            return None
        records = repository.detail_records_for_entity(ordered[0]["entity_id"])
        enabled = any(row.get("computed", {}).get("inputs", {}).get("infusion_enabled") is True for row in records)
        return WeaponAffinities(canonical_entity_id=ordered[0]["entity_id"],
            note=None if enabled else "基础武器当前不允许质变；以下仅供查看保留的质变配置，不代表游戏中可以获得或使用。",
            variants=tuple(WeaponAffinityVariant(entity_id=row["entity_id"],
                label="普通" if row.get("identity_primary") else self._affinity_label_zh(str(row["form_id"]))) for row in ordered),
            source_refs=self._sources_for_rows(ordered))

    def _remembrance_rewards(
        self, entity_id: str, material: Mapping[str, Any],
    ) -> tuple[RemembranceReward, ...]:
        repository = self.search_service.repository
        reader = getattr(repository, 'remembrance_rewards', None)
        if self.is_public_profile or reader is None:
            return ()
        rows = reader(entity_id)
        rewards = []
        seen = set()
        for row in rows:
            target = repository.get_entity(row['entity_id'])
            if target is None or target['entity_id'] in seen:
                continue
            seen.add(target['entity_id'])
            rewards.append(RemembranceReward(entity_id=target['entity_id'],
                name_zh=target.get('name_zh'), name_en=target.get('name_en'),
                requirements=self._acquisition_requirements(row, material), source_refs=self._sources_for_rows((row,)),
                note='来自法魂交换材料配置。'
                if 'convergence_parameter_configuration' in (row.get('source_tags') or ()) else None))
        return tuple(rewards)

    def _same_name_configurations(self, entity: Mapping[str, Any]) -> tuple[SameNameConfiguration, ...]:
        if (self.is_public_profile or entity.get("entity_type") not in {"weapon", "shield"}
                or not any(
                    str(ref.get("source_id", "")).startswith(("convergence:", "tht:", "the-hollow-throne:"))
                    for ref in entity.get("source_refs", ())
                )):
            return ()
        repository = self.search_service.repository
        reader = getattr(repository, "same_named_entity_ids", None)
        if not callable(reader):
            return ()
        ids = reader(str(entity["entity_id"]))
        if len(ids) < 2:
            return ()
        members = repository.get_entities_many(ids)
        stats = repository.stats_for_entities(ids)
        mechanical = getattr(repository, "detail_records_for_entity", None)
        peers = []
        for key, member in members.items():
            rows = self._equipment_stats(key, list(stats.get(key, ())))
            selected = self._select_stats(EntryDetailRequest(entity_id=key), rows)
            types = {row.get("base", {}).get("categories", {}).get("weapon_type") for row in mechanical(key)} if callable(mechanical) else set()
            types.discard(None)
            stat = self._stat(selected[0]) if selected else None
            peers.append(SameNameConfiguration(entity_id=key, name=member.get("name_zh") or member.get("name_en") or key,
                hint=EquipmentHint(weapon_type=next(iter(types)) if len(types) == 1 else None,
                    weight=stat.weight if stat else None), stat=stat))
        return tuple(peers)

    def _reinforcement_data(self, entity: Mapping[str, Any]) -> ReinforcementData | None:
        identity = str(entity.get("identity_id") or "")
        parts = identity.split(":")
        is_mod_goods = (
            len(parts) >= 6
            and parts[:3] == ["er", "identity", "entry"]
            and parts[3] != "eldenring"
            and parts[4] == "goods"
        )
        if self.is_public_profile or entity.get("entity_type") != "spirit_ash" or not is_mod_goods:
            return None
        repository = self.search_service.repository
        reader = getattr(repository, "identity_member_ids", None)
        if not callable(reader):
            return None
        entity_id = str(entity["entity_id"])
        members = repository.get_entities_many(reader(entity_id))
        stats = repository.stats_for_entities(tuple(members))
        variants, sources, selected = [], [], None
        for key, member in members.items():
            match = re.fullmatch(r"reinforcement:(\d+)", str(member.get("form_id") or ""))
            if not match:
                return None
            level = int(match[1])
            rows = list(stats.get(key, ()))
            if not rows or any(row.get("upgrade_level") != level for row in rows):
                return None
            variants.append(ReinforcementVariant(entity_id=key, upgrade_level=level))
            sources.extend(rows)
            if key == entity_id:
                selected = level
        if len(variants) < 2 or selected is None:
            return None
        variants.sort(key=lambda item: item.upgrade_level)
        return ReinforcementData(canonical_entity_id=variants[0].entity_id, selected_level=selected,
            variants=tuple(variants), source_refs=self._sources_for_rows(sources))

    def _selected_section_kinds(
        self,
        request: EntryDetailRequest,
        default_kinds: tuple[DetailSectionKind, ...],
    ) -> tuple[DetailSectionKind, ...]:
        requested = tuple(request.include)
        if not requested:
            return default_kinds
        unknown = sorted(set(requested) - self._VALID_SECTION_KINDS)
        if unknown:
            raise ValueError(f"unsupported detail sections: {', '.join(unknown)}")
        return tuple(dict.fromkeys(requested))  # type: ignore[return-value]

    def _specialized_sections(
        self,
        request: EntryDetailRequest,
        detail_kind: DetailKind,
        entity_type: str,
        subcategory: str,
        stats: list[dict[str, Any]],
        entity: Mapping[str, Any],
    ) -> dict[str, EntryDetailSection]:
        context = self._context(request, stats[0] if stats else None, ())
        if detail_kind in {"weapon", "ammo", "shield"}:
            return {
                "weapon": self._weapon_section(
                    request, detail_kind, entity_type, stats
                )
            }
        if detail_kind == "armor":
            return {"armor": self._armor_section(request, stats)}
        if detail_kind in {"boss", "creature"}:
            if request.include and "enemy" not in request.include:
                return {}
            return {"enemy": self._enemy_section(request)}
        if detail_kind in {"sorcery", "incantation"}:
            return {
                "spell": self._spell_section(request, detail_kind, stats)
            }
        if detail_kind in {"talisman", "ash_of_war", "spirit_ash"}:
            return {
                "equipment": self._equipment_section(
                    request, detail_kind, stats
                )
            }
        if detail_kind == "material":
            return {
                "material": MaterialSection(
                    availability="available",
                    context=context,
                    data=MaterialData(category=entity_type),
                    source_refs=self._sources_for_rows(
                        stats, fallback_rows=(entity,)
                    ),
                )
            }
        if detail_kind == "location":
            return {
                "location": LocationSection(
                    availability="available",
                    context=context,
                    data=LocationData(
                        description=self._safe_text(entity.get("description"))
                    ),
                    source_refs=self._sources_for_rows(
                        stats, fallback_rows=(entity,)
                    ),
                )
            }
        if detail_kind == "skill":
            return {}
        if detail_kind == "unknown":
            sources = self._sources_for_rows((entity,))
            return {
                "generic": GenericSection(
                    availability="available",
                    context=context,
                    data=GenericData(
                        entity_type=entity_type,
                        subcategory=subcategory,
                    ),
                    source_refs=sources,
                )
            }
        return {}

    def _skill_section(
        self,
        request: EntryDetailRequest,
        entity: Mapping[str, Any],
    ) -> SkillSection | None:
        repository = getattr(self.search_service, "repository", None)
        if repository is None:
            return None
        entity_id = self._safe_text(entity.get("entity_id")) or request.entity_id
        entity_type = self._safe_text(entity.get("entity_type")) or ""
        if entity_type == "skill":
            skill_rows = [dict(entity)]
        elif entity_type in {"weapon", "shield"} and hasattr(repository, "skills_for_weapon"):
            skill_rows = [dict(row) for row in repository.skills_for_weapon(entity_id)]
        else:
            return None
        if not skill_rows:
            return None

        records: list[SkillRecordData] = []
        candidate_records: list[SkillRecordData] = []
        source_rows: list[Mapping[str, Any]] = []
        skill_ids = tuple(
            dict.fromkeys(
                sid
                for skill in skill_rows
                if (sid := self._safe_text(skill.get("skill_entity_id") or skill.get("entity_id")))
            )
        )
        en_descriptions = self._english_descriptions_for_skills(
            repository,
            skill_ids,
            {
                sid: self._safe_text(skill.get("name_en"))
                for skill in skill_rows
                if (sid := self._safe_text(skill.get("skill_entity_id") or skill.get("entity_id")))
            },
        )
        for skill in skill_rows:
            skill_entity_id = self._safe_text(
                skill.get("skill_entity_id") or skill.get("entity_id")
            )
            if not skill_entity_id:
                continue
            weapons = (
                tuple(repository.weapons_for_skill(skill_entity_id))
                if entity_type == "skill" and hasattr(repository, "weapons_for_skill")
                else ()
            )
            references = (
                tuple(
                    repository.skill_references(
                        skill_entity_id,
                        weapon_entity_id=(entity_id if entity_type in {"weapon", "shield"} else None),
                    )
                )
                if self._safe_text(skill.get("slot_role")) != "compatible_candidate"
                and hasattr(repository, "skill_references")
                else ()
            )
            canonical_target = (
                repository.skill_canonical_target(skill, weapons)
                if hasattr(repository, "skill_canonical_target")
                else skill_entity_id
            )
            record = SkillRecordData(
                    entity_id=skill_entity_id,
                    name_zh=self._safe_text(skill.get("name_zh")),
                    name_en=self._safe_text(skill.get("name_en")),
                    description=self._safe_text(skill.get("description")),
                    description_en=en_descriptions.get(skill_entity_id),
                    classification=(
                        self._safe_text(skill.get("subcategory")) if skill.get("subcategory") in {"dedicated", "shared", "unresolved"} else "unresolved"
                    ),
                    binding_kind=self._safe_text(skill.get("binding_kind")),
                    is_primary=self._bool_value(skill.get("is_primary"), entity_type == "skill"),
                    slot_role=(
                        self._safe_text(skill.get("slot_role")) or "default_active"
                    ),
                    is_default=self._bool_value(skill.get("is_default"), True),
                    is_replaceable=self._bool_value(skill.get("is_replaceable"), False),
                    compatibility_category=self._safe_text(
                        skill.get("compatibility_category")
                    ),
                    resolution_status=(
                        self._safe_text(skill.get("resolution_status")) or "resolved"
                    ),
                    canonical_target=canonical_target,
                    linked_weapons=tuple(
                        SkillLinkedEntity(
                            entity_id=str(row["weapon_entity_id"]),
                            name_zh=self._safe_text(row.get("name_zh")),
                            name_en=self._safe_text(row.get("name_en")),
                        )
                        for row in weapons
                    ),
                    reference_values=tuple(
                        SkillReferenceValueData(
                            reference_id=str(row["reference_id"]),
                            action_label=str(row["action_label"]),
                            fp_cost_display=self._safe_text(row.get("fp_cost_display")),
                            poise_display=self._safe_text(row.get("poise_display")),
                            attack_display=self._safe_text(row.get("attack_display")),
                            special_modifier_display=self._safe_text(row.get("special_modifier_display")),
                            stance_damage_display=self._safe_text(row.get("stance_damage_display")),
                            damage_type_display=self._safe_text(row.get("damage_type_display")),
                            notes=self._safe_text(row.get("notes")),
                            game_version=str(row["game_version"]),
                            source_credit=str(row["source_credit"]),
                            verification_status=str(row["verification_status"]),
                        )
                        for row in references
                    ),
                    source_refs=self._sources_for_rows((skill,)),
                )
            if record.slot_role == "compatible_candidate":
                candidate_records.append(record)
            else:
                records.append(record)
            source_rows.extend((skill, *references))
        if not records and not candidate_records:
            return None
        sources = self._sources_for_rows(source_rows, fallback_rows=(entity,))
        active_slot = None
        if entity_type in {"weapon", "shield"}:
            default_skill = records[0] if records else None
            # Convergence stores built_in weapon skill bindings with compatibility_category
            # "current_parameter_configuration" without populating is_replaceable. Verify
            # against EquipParamWeapon infusion_enabled so infusable/ash-swappable weapons
            # never falsely report "default skill cannot be replaced".
            if (
                default_skill is not None
                and not default_skill.is_replaceable
                and default_skill.compatibility_category == "current_parameter_configuration"
                and hasattr(repository, "detail_records_for_entity")
            ):
                weapon_records = repository.detail_records_for_entity(entity_id)
                if any(
                    ((rec.get("computed") or {}).get("inputs") or {}).get("infusion_enabled") is True
                    for rec in weapon_records
                ):
                    default_skill = default_skill.model_copy(update={"is_replaceable": True})
                    records[0] = default_skill
            state = (
                default_skill.resolution_status
                if default_skill is not None
                else "unresolved"
            )
            active_slot = WeaponSkillSlotData(
                state=state,
                default_skill=default_skill,
                active_skill=default_skill,
                is_replaceable=(
                    default_skill.is_replaceable if default_skill is not None else False
                ),
                compatibility_category=(
                    default_skill.compatibility_category
                    if default_skill is not None
                    else None
                ),
                compatible_candidates=tuple(candidate_records),
            )
        return SkillSection(
            availability="available",
            context=self._context(request, None, sources),
            data=SkillData(records=tuple(records), active_slot=active_slot),
            source_refs=sources,
        )

    _MINION_GEAR_TITLE_RE = re.compile(
        r"(?:士兵|骑士|步兵|卫兵|小兵|民兵|精兵|佣兵|流刑).{0,6}(?:头盔|铠甲|臂甲|腿甲|腕套|护手|大盾|盾|剑|直剑|大剑|刺剑|矛|枪|戟|斧|骨灰)"
        r"|(?:^士兵(?:头盔|铠甲|臂甲|腿甲|腕套)$)"
    )
    _MINION_GEAR_BODY_RE = re.compile(
        r"(?:侍奉|并肩作战|追随|效忠|属于|军的).{0,24}(?:士兵|骑士|部下)(?:们)?(?:穿戴|持有|使用|的武器|的防具)",
        re.DOTALL,
    )
    _CORE_LORE_TITLE_RE = re.compile(r"(?:追忆|大卢恩|火种|王斧|义手刀|圣剑|飞翼头盔|肖像|狮子铠)")
    _PLUS_VARIANT_RE = re.compile(r"[＋+]\s*[０-９0-9]+\s*$")

    @classmethod
    def _strip_leading_english_title(cls, body: str, name_en: str | None) -> str:
        trimmed = body.strip()
        if "\n\n" not in trimmed:
            return trimmed
        first, rest = trimmed.split("\n\n", 1)
        rest = rest.strip()
        if not rest:
            return trimmed
        first_norm = first.strip().casefold()
        if name_en and first_norm == name_en.strip().casefold():
            return rest
        return trimmed

    def _english_descriptions_for_skills(
        self,
        repository: Any,
        skill_ids: tuple[str, ...],
        names_en: Mapping[str, str | None],
    ) -> dict[str, str]:
        """Batch-load English descriptions for skills from linked English evidence chunks."""
        if not skill_ids or self.is_public_profile:
            return {}
        reader = getattr(repository, "chunks_for_entities", None)
        if not callable(reader):
            return {}
        try:
            grouped = reader(skill_ids, limit=6)
        except Exception:
            return {}
        result: dict[str, str] = {}
        for sid in skill_ids:
            chunks = grouped.get(sid) or ()
            best_text: str | None = None
            best_rank: tuple[int, int] = (99, 0)
            for chunk in chunks:
                raw_text = self._safe_text(chunk.get("text"))
                if not raw_text:
                    continue
                if re.search(r"[\u3400-\u9fff]", raw_text) or not re.search(r"[A-Za-z]", raw_text):
                    continue
                lang = str(chunk.get("language") or "").lower()
                is_skill_text = 0 if "skill:" in raw_text.lower() or lang.startswith("en") else 1
                cleaned = self._strip_leading_english_title(raw_text, names_en.get(sid))
                rank = (is_skill_text, -len(cleaned))
                if best_text is None or rank < best_rank:
                    best_text = cleaned
                    best_rank = rank
            if best_text:
                result[sid] = best_text
        return result

    @classmethod
    def _is_minion_gear_excerpt(cls, title: str, body: str) -> bool:
        if cls._CORE_LORE_TITLE_RE.search(title):
            return False
        if cls._MINION_GEAR_TITLE_RE.search(title):
            return True
        if cls._MINION_GEAR_BODY_RE.search(body[:120]):
            return True
        return False

    @classmethod
    def _biography_excerpt_score(
        cls,
        title: str,
        body: str,
        core_name: str,
        epithet: str | None,
    ) -> tuple[int, int, str]:
        is_minion = cls._is_minion_gear_excerpt(title, body)
        has_core_in_title = bool(core_name and core_name in title)
        has_epithet_in_title = bool(epithet and len(epithet) >= 2 and epithet in title)
        is_remembrance = "追忆" in title and (
            has_core_in_title or has_epithet_in_title or (core_name and core_name in body)
        )
        is_great_rune = "大卢恩" in title and (
            has_core_in_title or has_epithet_in_title or (core_name and core_name in body)
        )
        is_lost_rune = is_great_rune and "失去恩惠的力量" in body
        if is_remembrance:
            tier = 0
        elif is_great_rune and not is_lost_rune:
            tier = 1
        elif not is_minion and (has_core_in_title or (cls._CORE_LORE_TITLE_RE.search(title) and core_name in body)):
            tier = 2
        elif is_lost_rune:
            tier = 3
        elif not is_minion and core_name and core_name in body and len(body) >= 45:
            tier = 4
        elif not is_minion:
            tier = 5
        else:
            tier = 6
        richness = -min(len(body), 300)
        return (tier, richness, title)

    def _curate_biography_section(
        self,
        section: BiographySection,
        entity: Mapping[str, Any],
        evidence_rows: list[dict[str, Any]],
    ) -> BiographySection:
        """Prefer character-specific core lore (Remembrances, Great Runes, signature gear)
        over generic soldier/knight armor blurbs in biography excerpts."""
        if section.data is None or not section.data.excerpts:
            return section
        name_zh = self._safe_text(entity.get("name_zh")) or ""
        if not name_zh:
            return section
        epithet_match = re.search(r"“([^”]+)”", name_zh)
        epithet = epithet_match.group(1).strip() if epithet_match else None
        core_name = re.sub(r"“[^”]+”", "", name_zh).strip()
        if len(core_name) < 2:
            return section

        existing = list(section.data.excerpts)
        if not any(self._is_minion_gear_excerpt(ex.title, ex.text) for ex in existing):
            return section

        candidates: dict[str, BiographyExcerpt] = {}

        def add_candidate(doc_id: str, title: str, body: str) -> None:
            clean_title = title.strip()
            clean_body = body.strip()
            if not clean_title or not clean_body:
                return
            if self._PLUS_VARIANT_RE.search(clean_title):
                return
            if "制作笔记" in clean_title or clean_title.startswith("说明："):
                return
            if core_name not in clean_body and (not epithet or epithet not in clean_body):
                return
            # Strip short one-line flavor subtitle if description starts with subtitle + \n\n + body.
            parts = [seg.strip() for seg in clean_body.split("\n\n") if seg.strip()]
            if len(parts) >= 2 and len(parts[0]) <= 36 and not parts[0].endswith(("。", "！", "？")):
                clean_body = "\n\n".join(parts[1:])
            key = clean_body[:80]
            if key not in candidates:
                candidates[key] = BiographyExcerpt(
                    document_id=doc_id,
                    title=clean_title,
                    text=clean_body,
                )

        for ex in existing:
            candidates.setdefault(ex.text.strip()[:80], ex)

        # 1. Inspect linked evidence chunks for richer lore excerpts.
        for row in evidence_rows:
            if row.get("evidence_type") not in {None, "chunk"}:
                continue
            if row.get("content_type") != "item_description":
                continue
            raw_text = self._safe_text(row.get("text"))
            if not raw_text or not re.search(r"[\u3400-\u9fff]", raw_text):
                continue
            lines = [seg.strip() for seg in raw_text.split("\n\n") if seg.strip()]
            if len(lines) < 2:
                continue
            item_title = lines[0]
            item_body = "\n\n".join(lines[1:])
            doc_id = self._safe_text(row.get("evidence_id") or row.get("chunk_id")) or f"evidence:{item_title}"
            add_candidate(doc_id, item_title, item_body)

        # 2. Query repository entities whose Chinese name references the character or epithet
        #    (e.g. Remembrances, Great Runes, signature weapons/armor/incantations).
        repository = getattr(self.search_service, "repository", None)
        substring_finder = getattr(repository, "find_entities_by_name_substring", None)
        exact_finder = getattr(repository, "find_entities_by_name", None)
        lore_types = ("item", "weapon", "armor", "talisman", "sorcery", "incantation")
        search_terms = [core_name]
        if epithet and len(epithet) >= 2:
            search_terms.append(epithet)
        for term in search_terms:
            found: Iterable[Any] = ()
            if callable(substring_finder):
                try:
                    found = substring_finder(term, entity_types=lore_types, limit=25)
                except Exception:
                    found = ()
            elif callable(exact_finder):
                try:
                    found = exact_finder(term, limit=15)
                except Exception:
                    found = ()
            for item in found:
                mapped = self._as_mapping(item)
                if mapped is None:
                    continue
                itype = str(mapped.get("entity_type") or "")
                if itype not in lore_types:
                    continue
                ititle = self._safe_text(mapped.get("name_zh")) or ""
                idesc = self._safe_text(mapped.get("description")) or ""
                ieid = self._safe_text(mapped.get("entity_id")) or f"entity:{ititle}"
                if ititle and idesc:
                    add_candidate(ieid, ititle, idesc)

        ranked = sorted(
            candidates.values(),
            key=lambda ex: self._biography_excerpt_score(ex.title, ex.text, core_name, epithet),
        )
        # Deduplicate by title (e.g. restored vs dormant Great Rune) and prefer non-minion core lore.
        non_minion: list[BiographyExcerpt] = []
        seen_titles: set[str] = set()
        for ex in ranked:
            if self._is_minion_gear_excerpt(ex.title, ex.text):
                continue
            if ex.title in seen_titles:
                continue
            seen_titles.add(ex.title)
            non_minion.append(ex)
            if len(non_minion) >= 2:
                break
        chosen = tuple(non_minion) if non_minion else tuple(ranked[:2])
        if not chosen:
            return section
        return section.model_copy(update={"data": section.data.model_copy(update={"excerpts": chosen})})

    def _drop_relation_section(
        self,
        request: EntryDetailRequest,
        entity: Mapping[str, Any],
    ) -> DropRelationSection | None:
        repository = getattr(self.search_service, "repository", None)
        if repository is None:
            return None
        entity_id = self._safe_text(entity.get("entity_id"))
        entity_type = self._safe_text(entity.get("entity_type")) or "unknown"
        if entity_id is None:
            return None
        if entity_type in {"creature", "boss"} and hasattr(
            repository, "drops_for_creature"
        ):
            rows = tuple(repository.drops_for_creature(entity_id))
            direction = "creature_to_items"
            endpoint_field = "item_entity_id"
        elif hasattr(repository, "creatures_for_drop"):
            rows = tuple(repository.creatures_for_drop(entity_id))
            direction = "item_to_creatures"
            endpoint_field = "creature_entity_id"
        else:
            return None
        if not rows:
            return None
        sources = self._sources_for_rows(rows)
        return DropRelationSection(
            availability="available",
            context=self._context(request, None, sources),
            data=DropRelationData(
                direction=direction,
                entities=tuple(
                    DropLinkedEntity(
                        entity_id=str(row[endpoint_field]),
                        entity_type=str(row["entity_type"]),
                        name_zh=self._safe_text(row.get("name_zh")),
                        name_en=self._safe_text(row.get("name_en")),
                    )
                    for row in rows
                ),
            ),
            source_refs=sources,
        )

    def _weapon_section(
        self,
        request: EntryDetailRequest,
        detail_kind: DetailKind,
        entity_type: str,
        stats: list[dict[str, Any]],
    ) -> WeaponSection:
        return self._mechanical_section(
            request,
            stats,
            lambda selected: WeaponData(
                equipment_type="shield" if entity_type == "shield" else "weapon",
                detail_kind=(
                    "shield"
                    if entity_type == "shield"
                    else "ammo"
                    if detail_kind == "ammo"
                    else "weapon"
                ),
                supports_affinity=(
                    any(affinity != "standard" for affinity in self._available_affinities(stats))
                    if any(row.get("projection_version") == EQUIPMENT_PROJECTION_VERSION for row in stats)
                    else bool(self._available_affinities(stats))
                ),
                available_affinities=self._available_affinities(stats),
                available_contexts=self._available_contexts(stats),
                available_upgrade_levels=tuple(sorted({
                    level for row in stats
                    if (level := self._int_value(row, "upgrade_level")) is not None
                })),
                stats=tuple(self._stat(row) for row in selected),
            ),
            WeaponSection,
        )

    def _armor_section(
        self,
        request: EntryDetailRequest,
        stats: list[dict[str, Any]],
    ) -> ArmorSection:
        return self._mechanical_section(
            request,
            stats,
            lambda selected: ArmorData(
                available_contexts=self._available_contexts(stats),
                stats=tuple(self._stat(row) for row in selected)
            ),
            ArmorSection,
        )

    def _spell_section(
        self,
        request: EntryDetailRequest,
        detail_kind: DetailKind,
        stats: list[dict[str, Any]],
    ) -> SpellSection:
        return self._mechanical_section(
            request,
            stats,
            lambda selected: SpellData(
                spell_type=(
                    "sorcery" if detail_kind == "sorcery" else "incantation"
                ),
                available_contexts=self._available_contexts(stats),
                stats=tuple(self._stat(row) for row in selected),
            ),
            SpellSection,
        )

    def _equipment_section(
        self,
        request: EntryDetailRequest,
        detail_kind: DetailKind,
        stats: list[dict[str, Any]],
    ) -> EquipmentSection:
        return self._mechanical_section(
            request,
            stats,
            lambda selected: EquipmentData(
                equipment_type=detail_kind,  # type: ignore[arg-type]
                available_contexts=self._available_contexts(stats),
                stats=tuple(self._stat(row) for row in selected),
            ),
            EquipmentSection,
        )

    def _mechanical_section(
        self,
        request: EntryDetailRequest,
        stats: list[dict[str, Any]],
        data_factory: Any,
        section_type: Any,
    ) -> EntryDetailSection:
        selected = self._select_stats(request, stats)
        if self.is_public_profile:
            return section_type(
                availability="restricted_by_profile",
                context=self._context(request, None, ()),
                data=None,
                source_refs=(),
                reason="structured mechanical data is not in the public profile",
            )
        if not selected:
            availability: AvailabilityStatus = (
                "unsupported_version"
                if stats and request.game_version is not None and not any(
                    row.get("game_version") == request.game_version for row in stats
                )
                else "no_data"
            )
            reason = (
                "requested game version is not available"
                if availability == "unsupported_version"
                else "no P0 numeric detail is available"
            )
            return section_type(
                availability=availability,
                context=self._context(request, None, ()),
                data=None,
                source_refs=(),
                reason=reason,
            )
        sources = self._sources_for_rows(selected)
        return section_type(
            availability="available",
            context=self._context(request, selected[0], sources),
            data=data_factory(selected),
            source_refs=sources,
        )

    def _enemy_section(self, request: EntryDetailRequest) -> EnemySection:
        context = self._context(request, None, ())
        if self.is_public_profile:
            return EnemySection(availability="restricted_by_profile", context=context, reason="enemy data is local-only")
        reader = getattr(self.search_service.repository, "detail_records_for_entity", None)
        if not callable(reader):
            return EnemySection(availability="no_data", context=context, reason="enemy projection is not present in this build")
        records = []
        for value in reader(request.entity_id):
            projection = (value.get("computed") or {}).get("enemy")
            if projection is None:
                continue
            if projection.get("schema_version") != ENEMY_PROJECTION_VERSION:
                raise ValueError("unsupported enemy projection version")
            records.append(value)
        # A shared stat may supplement the same member, never a different form in the article.
        by_member: dict[str, list] = {}
        for record in records:
            by_member.setdefault(record.get("entity_id") or request.entity_id, []).append(record)
        selected = [row for group in by_member.values() for row in self._select_stats(request, group)]
        if not selected:
            version_missing = bool(records and request.game_version and not any(row["game_version"] == request.game_version for row in records))
            return EnemySection(availability="unsupported_version" if version_missing else "no_data", context=context,
                reason="requested enemy conditions are unavailable" if records else "no verified enemy parameter binding")
        stats = []
        for record in selected:
            for row in record["computed"]["enemy"]["rows"]:
                stat = EnemyStat.model_validate({**row, "source_refs": self._source_refs(row), "encounter": None})
                stat._local_encounter = encounter_candidate(record, row, self.build_id)
                stats.append(stat)
        if not stats:
            return EnemySection(availability="no_data", context=context, reason="enemy projection contains no variants")
        phase_order = {'first_elden_lord_phase_1': 0, 'hoarah_loux': 1,
                       'blade_of_miquella': 0, 'goddess_of_rot': 1, 'boss_phase_1': 0, 'boss_phase_2': 1}
        stats.sort(key=lambda row: phase_order.get(row.phase, 2))
        sources = self._sources_for_rows(selected)
        return EnemySection(availability="partial", context=self._context(request, selected[0], sources),
            data=EnemyData(stats=tuple(stats)), source_refs=sources,
            reason="base parameter reference; combat conditions and immunity remain unverified")

    def _equipment_stats(
        self,
        entity_id: str,
        legacy_stats: list[dict[str, Any]],
        entity: Mapping[str, Any] | None = None,
    ) -> list[dict[str, Any]]:
        if self.is_public_profile:
            return legacy_stats
        repository = getattr(self.search_service, "repository", None)
        reader = getattr(repository, "detail_records_for_entity", None)
        if not callable(reader):
            return legacy_stats

        def _extract_rows(records: Iterable[Mapping[str, Any]], forced_affinity: str | None = None) -> tuple[list[dict[str, Any]], bool]:
            extracted: list[dict[str, Any]] = []
            found_projection = False
            for record in records:
                computed = record.get("computed") or {}
                projection = computed.get("equipment")
                if projection is None:
                    continue
                if projection.get("schema_version") != EQUIPMENT_PROJECTION_VERSION:
                    raise ValueError("unsupported equipment projection version")
                found_projection = True
                for row in projection["rows"]:
                    value = dict(row)
                    value.update(
                        game_version=record["game_version"],
                        context=record["context"],
                        projection_version=EQUIPMENT_PROJECTION_VERSION,
                    )
                    if forced_affinity is not None and value.get("affinity") is None:
                        value["affinity"] = forced_affinity
                    # Preserve the existing field meanings for old clients.
                    value["damage_types"] = value.get("attack_power")
                    value["scaling"] = value.get("scaling_coefficients")
                    extracted.append(value)
            return extracted, found_projection

        result, has_projection = _extract_rows(reader(entity_id))

        # Aggregate separate Mod affinity variant entities (e.g. Convergence's 22 custom affinities)
        # onto the canonical weapon so all three datasets share identical in-place switching.
        if entity is not None and has_projection:
            identity = str(entity.get("identity_id") or "")
            parts = identity.split(":")
            is_mod_weapon = (
                len(parts) >= 6
                and parts[:3] == ["er", "identity", "entry"]
                and parts[3] != "eldenring"
                and parts[4] == "weapon"
                and bool(entity.get("identity_primary"))
            )
            distinct_affs = {row.get("affinity") for row in result if row.get("affinity") is not None}
            if is_mod_weapon and len(distinct_affs) <= 1:
                id_reader = getattr(repository, "identity_member_ids", None)
                many_entities = getattr(repository, "get_entities_many", None)
                many_records = getattr(repository, "detail_records_for_entities", None)
                if callable(id_reader) and callable(many_entities) and callable(many_records):
                    member_ids = id_reader(entity_id)
                    if len(member_ids) >= 2:
                        members = many_entities(member_ids)
                        ordered_members = sorted(
                            members.values(),
                            key=lambda row: (
                                not row.get("identity_primary"),
                                int(row["entity_id"].rsplit(":", 1)[1]) if row["entity_id"].rsplit(":", 1)[1].isdigit() else 0,
                            ),
                        )
                        variant_members = [
                            row for row in ordered_members
                            if str(row["entity_id"]) != entity_id
                            and str(row.get("form_id") or "").startswith("affinity:")
                        ]
                        if variant_members:
                            records_by_member = many_records([str(row["entity_id"]) for row in variant_members])
                            variant_rows: list[dict[str, Any]] = []
                            for member in variant_members:
                                m_id = str(member["entity_id"])
                                m_aff = str(member.get("form_id") or "").removeprefix("affinity:").strip()
                                if not m_aff:
                                    continue
                                extracted, m_has = _extract_rows(records_by_member.get(m_id, ()), forced_affinity=m_aff)
                                if m_has:
                                    variant_rows.extend(extracted)
                            if variant_rows:
                                # Tag primary weapon's unlabelled rows as "standard" so affinity selectors align cleanly
                                for row in result:
                                    if row.get("affinity") is None:
                                        row["affinity"] = "standard"
                                result.extend(variant_rows)

        return result if has_projection else legacy_stats

    def project_acquisition(self, row: Mapping[str, Any]) -> AcquisitionRecord | None:
        """Use the same localized, actionable row for details and offline coverage checks."""
        record = self._acquisition(row)
        fields = record.model_dump(mode="python")
        cleaned = sanitize_acquisition_dict(fields)
        merchant = record.acquisition_type == "merchant"
        missing_label = cleaned and cleaned.get("location") and not cleaned.get("location_zh")
        if ((merchant or missing_label) and self.profile == "local-full"
                and self.serving_dataset_id in (None, "eldenring") and not self.is_public_profile):
            plan = active_repairs(getattr(self.search_service, "repository", None))
            if (merchant and plan and cleaned is None and not record.region and not record.location and record.source_refs
                    and plan.merchant_updates.get(record.acquisition_id) == row):
                # Retain the original anchor for a verified menu with no confirmed seller or place.
                cleaned = sanitize_acquisition_fields(fields)
                cleaned["unconfirmed_merchant"] = True
            elif plan and cleaned and missing_label:
                if merchant and (seller := plan.seller_for_label(row)):
                    cleaned["location_zh"] = self._menu_location_zh(seller)
                elif label := localized_clue(plan.location_labels, row):
                    cleaned["location_zh"] = label
        return AcquisitionRecord.model_validate(cleaned) if cleaned is not None else None

    def _acquisition_section(
        self,
        request: EntryDetailRequest,
        rows: list[dict[str, Any]],
    ) -> AcquisitionSection:
        if not rows:
            return AcquisitionSection(
                availability="no_data",
                context=self._context(request, None, ()),
                data=None,
                source_refs=(),
                reason="no acquisition record is available",
            )
        sanitized_records: list[AcquisitionRecord] = []
        kept_rows: list[dict[str, Any]] = []
        for row in rows:
            record = self.project_acquisition(row)
            if record is None:
                continue
            sanitized_records.append(record)
            kept_rows.append(row)
        if not sanitized_records:
            return AcquisitionSection(
                availability="no_data",
                context=self._context(request, None, ()),
                data=None,
                source_refs=(),
                reason="no verified actionable acquisition record is available",
            )
        sources = self._sources_for_rows(kept_rows)
        return AcquisitionSection(
            availability="available",
            context=self._context(request, kept_rows[0], sources),
            data=AcquisitionData(records=tuple(sanitized_records)),
            source_refs=sources,
        )

    def _relationship_section(
        self,
        request: EntryDetailRequest,
        entity_id: Any,
        rows: list[dict[str, Any]],
    ) -> RelationshipSummarySection:
        if not rows:
            return RelationshipSummarySection(
                availability="no_data",
                context=self._context(request, None, ()),
                data=None,
                source_refs=(),
                reason="no reviewed relationship is available",
            )
        related: list[str] = []
        center = str(entity_id)
        for row in rows:
            for key in ("source_entity_id", "target_entity_id"):
                value = self._text(row.get(key))
                if value and value != center and value not in related:
                    related.append(value)
        sources = self._sources_for_rows(rows)
        return RelationshipSummarySection(
            availability="available",
            context=self._context(request, None, sources),
            data=RelationshipSummaryData(
                relation_count=len(rows),
                related_entity_ids=tuple(related),
            ),
            source_refs=sources,
        )

    def _questline_section(
        self,
        request: EntryDetailRequest,
        entity_id: Any,
    ) -> QuestlineSection:
        """Project the bounded quest tables without exposing raw provenance."""

        repository = getattr(self.search_service, "repository", None)
        status_reader = getattr(repository, "questline_status_for_character", None)
        if not callable(status_reader):
            return QuestlineSection(
                availability="unavailable",
                context=self._context(request, None, ()),
                data=None,
                source_refs=(),
                reason="questline projection is not available in this build",
            )

        try:
            status = self._text(status_reader(str(entity_id))) or "error"
        except Exception:
            return QuestlineSection(
                availability="error",
                context=self._context(request, None, ()),
                data=None,
                source_refs=(),
                reason="questline projection could not be read",
            )
        if status in {"unavailable", "empty", "restricted"}:
            reasons = {
                "unavailable": "questline projection is not available in this build",
                "empty": "no questline is associated with this character",
                "restricted": "questline data is restricted by the active profile",
            }
            return QuestlineSection(
                availability=status,  # type: ignore[arg-type]
                context=self._context(request, None, ()),
                data=None,
                source_refs=(),
                reason=reasons[status],
            )
        if status != "available":
            return QuestlineSection(
                availability="error",
                context=self._context(request, None, ()),
                data=None,
                source_refs=(),
                reason="questline projection returned an invalid status",
            )

        reader = getattr(repository, "questlines_for_character", None)
        if not callable(reader):
            reader = getattr(repository, "get_questlines_for_character", None)
        if not callable(reader):
            return QuestlineSection(
                availability="unavailable",
                context=self._context(request, None, ()),
                data=None,
                source_refs=(),
                reason="questline projection does not support character lookup",
            )
        try:
            quest_rows = tuple(reader(str(entity_id)))
            if not quest_rows:
                return QuestlineSection(
                    availability="empty",
                    context=self._context(request, None, ()),
                    data=None,
                    source_refs=(),
                    reason="no questline is associated with this character",
                )
            data, source_rows, partial = self._questline_data(repository, quest_rows)
            sources = self._sources_for_rows(source_rows)
        except Exception:
            return QuestlineSection(
                availability="error",
                context=self._context(request, None, ()),
                data=None,
                source_refs=(),
                reason="questline projection could not be composed",
            )
        return QuestlineSection(
            availability="partial" if partial else "available",
            context=self._context(request, source_rows[0] if source_rows else None, sources),
            data=data,
            source_refs=sources,
            reason="some questline fields are not script-verified" if partial else None,
        )

    def _questline_data(
        self,
        repository: Any,
        quest_rows: tuple[Any, ...],
    ) -> tuple[QuestlineData, list[dict[str, Any]], bool]:
        public_only = self.is_public_profile

        def visible_rows(values: Iterable[Any]) -> list[dict[str, Any]]:
            return [
                row for value in values
                if (row := self._as_mapping(value)) is not None
                and (not public_only or row.get("visibility", "public_only") == "public_only")
            ]

        normalized_quests = visible_rows(quest_rows)
        if not normalized_quests:
            raise ValueError("questline repository returned no mappings")
        stage_reader = getattr(repository, "quest_stages_for_quest", None)
        transition_reader = getattr(repository, "quest_transitions_for_quest", None)
        dialogue_reader = getattr(repository, "quest_dialogue_links_for_quest", None)
        if not all(callable(item) for item in (stage_reader, transition_reader, dialogue_reader)):
            raise ValueError("questline repository is missing nested readers")

        stage_rows: list[dict[str, Any]] = []
        transition_rows: list[dict[str, Any]] = []
        dialogue_rows: list[dict[str, Any]] = []
        for quest in normalized_quests:
            quest_id = self._text(quest.get("quest_id"))
            if not quest_id:
                raise ValueError("questline row has no quest_id")
            visible = [row for row in visible_rows(stage_reader(quest_id)) if row.get("quest_id") == quest_id]
            stage_rows.extend(visible)
            stage_ids = {row["stage_id"] for row in visible if row.get("stage_id")}
            # A visible transition can refer to a hidden step. Filter before
            # collecting evidence or resolving speakers, without joining over gaps.
            for transition in visible_rows(transition_reader(quest_id)):
                if transition.get("quest_id", quest_id) != quest_id or transition.get("from_stage_id") not in stage_ids:
                    continue
                target = transition.get("to_stage_id")
                if target in stage_ids or (target is None and transition.get("transition_type") == "terminal"):
                    transition_rows.append(transition)
            dialogue_rows.extend(
                row for row in visible_rows(dialogue_reader(quest_id))
                if row.get("quest_id", quest_id) == quest_id and row.get("stage_id") in stage_ids
            )

        all_entity_ids: list[str] = []
        mention_reader = getattr(repository, "quest_mentions_for_stage", None)
        mentions_by_stage = {
            str(row["stage_id"]): tuple(mention_reader(str(row["stage_id"])))
            for row in stage_rows
        } if callable(mention_reader) else {}
        if not public_only and mentions_by_stage:
            from elden_rag.storage.quest_item_mentions import with_reviewed_items

            mentions_by_stage = with_reviewed_items(repository, mentions_by_stage)
        for mentions in mentions_by_stage.values():
            all_entity_ids.extend(str(item["entity_id"]) for item in mentions if item.get("entity_id"))
        for quest in normalized_quests:
            all_entity_ids.extend(self._quest_texts(quest, "character_entity_ids"))
        for stage in stage_rows:
            all_entity_ids.extend(self._quest_texts(stage, "location_entity_ids"))
            for reward in self._quest_mappings(stage, "rewards"):
                reward_id = self._text(reward.get("entity_id"))
                if reward_id:
                    all_entity_ids.append(reward_id)
        for dialogue in dialogue_rows:
            speaker_id = self._text(dialogue.get("speaker_entity_id"))
            if speaker_id:
                all_entity_ids.append(speaker_id)
        entity_rows = self._quest_entity_rows(repository, all_entity_ids)

        transitions_by_stage: dict[str, list[dict[str, Any]]] = {}
        for row in transition_rows:
            stage_id = self._text(row.get("from_stage_id"))
            if stage_id:
                transitions_by_stage.setdefault(stage_id, []).append(row)
        dialogues_by_stage: dict[str, list[dict[str, Any]]] = {}
        for row in dialogue_rows:
            stage_id = self._text(row.get("stage_id"))
            if stage_id:
                dialogues_by_stage.setdefault(stage_id, []).append(row)

        stages_by_quest: dict[str, list[dict[str, Any]]] = {}
        for row in stage_rows:
            quest_id = self._text(row.get("quest_id"))
            if quest_id:
                stages_by_quest.setdefault(quest_id, []).append(row)
        stages: list[QuestStageData] = []
        partial = not stage_rows
        for quest in normalized_quests:
            quest_id = self._text(quest.get("quest_id")) or ""
            quest_stages = sorted(
                stages_by_quest.get(quest_id, ()),
                key=lambda row: (
                    self._quest_int(row.get("display_order"), default=0),
                    self._text(row.get("stage_id")) or "",
                ),
            )
            for row in quest_stages:
                stage = self._quest_stage_data(
                    row,
                    entity_rows,
                    dialogues_by_stage.get(self._text(row.get("stage_id")) or "", ()),
                    transitions_by_stage.get(self._text(row.get("stage_id")) or "", ()),
                )
                stage = stage.model_copy(update={"mentions": self._quest_mentions(
                    stage, mentions_by_stage.get(stage.stage_id, ()), entity_rows,
                )})
                stages.append(stage)
                if stage.script_verification_status != "verified":
                    partial = True

        first = normalized_quests[0]
        scope = self._text(first.get("scope"))
        if scope not in {"base_game", "dlc"}:
            raise ValueError("questline row has an invalid scope")
        characters: list[QuestEntityLink] = []
        names = self._quest_texts(first, "character_names")
        for index, entity_id in enumerate(self._quest_texts(first, "character_entity_ids")):
            link = self._quest_entity_link(
                entity_id,
                "character",
                entity_rows,
                fallback_name=names[index] if index < len(names) else None,
            )
            if link is not None:
                characters.append(link)
        data = QuestlineData(
            quest_id=self._text(first.get("quest_id")) or "",
            name_zh=self._safe_text(first.get("name_zh")),
            name_en=self._safe_text(first.get("name_en")),
            scope=scope,  # type: ignore[arg-type]
            characters=tuple(characters),
            stages=tuple(stages),
            field_evidence=self._quest_evidence(first),
        )
        return data, [*normalized_quests, *stage_rows, *transition_rows, *dialogue_rows], partial

    def _quest_stage_data(
        self,
        row: Mapping[str, Any],
        entity_rows: Mapping[str, Mapping[str, Any]],
        dialogue_rows: Iterable[Mapping[str, Any]],
        transition_rows: Iterable[Mapping[str, Any]],
    ) -> QuestStageData:
        stage_id = self._text(row.get("stage_id"))
        if not stage_id:
            raise ValueError("quest stage row has no stage_id")
        location_ids = self._quest_texts(row, "location_entity_ids")
        location_names = self._quest_texts(row, "location_names")
        locations = tuple(
            link
            for index, entity_id in enumerate(location_ids)
            if (
                link := self._quest_entity_link(
                    entity_id,
                    "location",
                    entity_rows,
                    fallback_name=location_names[index] if index < len(location_names) else None,
                )
            )
        )
        status = self._text(row.get("script_verification_status")) or "unverified"
        if status not in {"unverified", "partial", "verified", "conflicted"}:
            status = "unverified"
        return QuestStageData(
            stage_id=stage_id,
            display_order=self._quest_int(row.get("display_order"), default=0),
            title_zh=self._safe_text(row.get("title_zh")),
            title_en=self._safe_text(row.get("title_en")),
            recap_zh=self._quest_original_text(row.get("recap_zh")),
            recap_en=self._quest_original_text(row.get("recap_en")),
            next_zh=self._quest_original_text(row.get("next_zh")),
            next_en=self._quest_original_text(row.get("next_en")),
            hint_zh=self._quest_original_text(row.get("hint_zh")),
            hint_en=self._quest_original_text(row.get("hint_en")),
            warning_zh=self._quest_original_text(row.get("warning_zh")),
            warning_en=self._quest_original_text(row.get("warning_en")),
            script_verification_status=status,  # type: ignore[arg-type]
            conditions=tuple(
                condition
                for value in self._quest_mappings(row, "conditions")
                if (condition := self._quest_condition_data(value)) is not None
            ),
            state_changes=tuple(
                change
                for value in self._quest_mappings(row, "state_changes")
                if (change := self._quest_state_change_data(value)) is not None
            ),
            locations=locations,
            dialogue_links=tuple(
                link
                for value in dialogue_rows
                if (link := self._quest_dialogue_data(value, entity_rows)) is not None
            ),
            rewards=tuple(
                reward
                for value in self._quest_mappings(row, "rewards")
                if (reward := self._quest_reward_data(value, entity_rows)) is not None
            ),
            transitions=tuple(
                transition
                for value in transition_rows
                if (transition := self._quest_transition_data(value)) is not None
            ),
            field_evidence=self._quest_evidence(row),
        )

    def _quest_mentions(
        self,
        stage: QuestStageData,
        records: Iterable[Mapping[str, Any]],
        entity_rows: Mapping[str, Mapping[str, Any]],
    ) -> tuple[QuestMention, ...]:
        import hashlib
        from elden_rag.domain.quest_text import mention_text, stage_evidence

        raw = stage.model_dump(mode="json")
        evidence = stage_evidence(raw)
        result: list[QuestMention] = []
        ends: dict[str, int] = {}
        candidates: list[tuple[QuestMention, Mapping[str, Any]]] = []
        for record in records:
            try:
                mention = QuestMention.model_validate({key: record[key] for key in QuestMention.model_fields if key in record})
            except ValueError:
                continue
            candidates.append((mention, record))
        for mention, record in sorted(candidates, key=lambda item: (item[0].field_path, item[0].start)):
            if any(other is not mention and other.field_path == mention.field_path
                   and other.start < mention.end and mention.start < other.end for other, _ in candidates):
                continue
            text = mention_text(raw, mention.field_path)
            if (text is None or text[mention.start:mention.end] != mention.label
                    or hashlib.sha256(text.encode("utf-8")).hexdigest() != record.get("text_sha256")
                    or record.get("review_status") != "reviewed"
                    or mention.start < ends.get(mention.field_path, 0)
                    or not mention.evidence_ids
                    or any(value not in evidence for value in mention.evidence_ids)):
                continue
            ends[mention.field_path] = mention.end
            if mention.mapping_status == "mapped" and mention.entity_id not in entity_rows:
                continue
            result.append(mention)
        return tuple(result)

    @classmethod
    def _quest_original_text(cls, value: Any) -> str | None:
        if not isinstance(value, str) or not value.strip():
            return None
        return "[redacted]" if cls._WINDOWS_PATH.search(value) else value

    def _quest_condition_data(self, value: Mapping[str, Any]) -> QuestConditionData | None:
        condition_id = self._text(value.get("condition_id"))
        condition_type = self._text(value.get("condition_type"))
        operator = self._text(value.get("operator")) or "unknown"
        if not condition_id or not condition_type:
            return None
        return QuestConditionData(
            condition_id=condition_id,
            condition_type=condition_type,
            summary_zh=self._quest_original_text(value.get("summary_zh")),
            summary_en=self._quest_original_text(value.get("summary_en")),
            operator=operator,
            expected_value=self._safe_value(value.get("expected_value")),
            field_evidence=self._quest_evidence(value),
        )

    def _quest_state_change_data(self, value: Mapping[str, Any]) -> QuestStateChangeData | None:
        state_id = self._text(value.get("state_change_id"))
        state_type = self._text(value.get("state_type"))
        operation = self._text(value.get("operation")) or "unknown"
        if not state_id or not state_type:
            return None
        return QuestStateChangeData(
            state_change_id=state_id,
            state_type=state_type,
            operation=operation,
            summary_zh=self._quest_original_text(value.get("summary_zh")),
            summary_en=self._quest_original_text(value.get("summary_en")),
            resulting_value=self._safe_value(value.get("resulting_value")),
            field_evidence=self._quest_evidence(value),
        )

    def _quest_reward_data(
        self,
        value: Mapping[str, Any],
        entity_rows: Mapping[str, Mapping[str, Any]],
    ) -> QuestRewardData | None:
        reward_id = self._text(value.get("reward_ref_id"))
        mapping_status = self._text(value.get("mapping_status")) or "unmapped"
        if not reward_id or mapping_status not in {"mapped", "unmapped", "ambiguous"}:
            return None
        entity_id = self._text(value.get("entity_id"))
        entity = (
            self._quest_entity_link(entity_id, "reward", entity_rows, fallback_name=self._text(value.get("name_zh")) or self._text(value.get("name_en")))
            if entity_id and mapping_status == "mapped"
            else None
        )
        amount = self._quest_int(value.get("amount"), default=0)
        return QuestRewardData(
            reward_ref_id=reward_id,
            name_zh=self._safe_text(value.get("name_zh")),
            name_en=self._safe_text(value.get("name_en")),
            amount=amount if amount > 0 else None,
            mapping_status=mapping_status,  # type: ignore[arg-type]
            entity=entity,
            field_evidence=self._quest_evidence(value),
        )

    def _quest_dialogue_data(
        self,
        value: Mapping[str, Any],
        entity_rows: Mapping[str, Mapping[str, Any]],
    ) -> QuestDialogueLinkData | None:
        link_id = self._text(value.get("dialogue_link_id"))
        document_id = self._text(value.get("document_id"))
        attribution = self._text(value.get("speaker_attribution")) or "unknown"
        if not link_id or not document_id or attribution not in {"script", "manual_review", "unknown"}:
            return None
        speaker_id = self._text(value.get("speaker_entity_id"))
        speaker = (
            self._quest_entity_link(speaker_id, "character", entity_rows)
            if speaker_id
            else None
        )
        return QuestDialogueLinkData(
            dialogue_link_id=link_id,
            document_id=document_id,
            speaker_attribution=attribution,  # type: ignore[arg-type]
            speaker=speaker,
            field_evidence=self._quest_evidence(value),
        )

    def _quest_transition_data(
        self,
        value: Mapping[str, Any],
    ) -> QuestTransitionData | None:
        transition_id = self._text(value.get("transition_id"))
        from_stage_id = self._text(value.get("from_stage_id"))
        transition_type = self._text(value.get("transition_type"))
        if not transition_id or not from_stage_id or transition_type not in {
            "normal",
            "optional",
            "exclusive",
            "failure",
            "terminal",
        }:
            return None
        return QuestTransitionData(
            transition_id=transition_id,
            from_stage_id=from_stage_id,
            to_stage_id=self._text(value.get("to_stage_id")),
            transition_type=transition_type,  # type: ignore[arg-type]
            condition_ids=tuple(self._quest_texts(value, "condition_ids")),
            branch_group=self._safe_text(value.get("branch_group")),
            label_zh=self._safe_text(value.get("label_zh")),
            label_en=self._safe_text(value.get("label_en")),
            field_evidence=self._quest_evidence(value),
        )

    def _quest_evidence(self, row: Mapping[str, Any]) -> tuple[QuestEvidence, ...]:
        values = self._quest_sequence(row.get("field_evidence"), key="field_evidence")
        result: list[QuestEvidence] = []
        for value in values:
            mapping = self._as_mapping(value)
            if mapping is None:
                continue
            evidence_id = self._text(mapping.get("evidence_id"))
            field_path = self._text(mapping.get("field_path"))
            if not evidence_id or not field_path:
                continue
            level = self._text(mapping.get("level")) or "unknown"
            if level not in {"guide", "game_script", "reviewed_derivation", "unknown"}:
                level = "unknown"
            result.append(
                QuestEvidence(
                    evidence_id=evidence_id,
                    field_path=field_path,
                    level=level,  # type: ignore[arg-type]
                    note=self._safe_text(mapping.get("note")),
                    source_refs=self._source_refs(mapping),
                )
            )
        return tuple(result)

    def _quest_entity_rows(
        self,
        repository: Any,
        entity_ids: Iterable[str],
    ) -> dict[str, dict[str, Any]]:
        ids = tuple(dict.fromkeys(value for value in entity_ids if value))
        if not ids:
            return {}
        get_many = getattr(repository, "get_entities_many", None)
        if callable(get_many):
            values = get_many(ids)
            if isinstance(values, Mapping):
                return {
                    str(key): row
                    for key, value in values.items()
                    if (row := self._as_mapping(value)) is not None
                }
        get_one = getattr(repository, "get_entity", None)
        if not callable(get_one):
            return {}
        result: dict[str, dict[str, Any]] = {}
        for entity_id in ids:
            row = self._as_mapping(get_one(entity_id))
            if row is not None:
                result[entity_id] = row
        return result

    def _quest_entity_link(
        self,
        entity_id: str | None,
        role: str,
        entity_rows: Mapping[str, Mapping[str, Any]],
        *,
        fallback_name: str | None = None,
    ) -> QuestEntityLink | None:
        if not entity_id:
            return None
        entity = entity_rows.get(entity_id)
        if entity is None:
            return None
        name_zh = self._safe_text(entity.get("name_zh")) or fallback_name
        name_en = self._safe_text(entity.get("name_en"))
        if not name_zh and not name_en:
            return None
        return QuestEntityLink(
            entity_id=entity_id,
            role=role,  # type: ignore[arg-type]
            name_zh=name_zh,
            name_en=name_en,
        )

    @classmethod
    def _quest_mappings(cls, row: Mapping[str, Any], key: str) -> tuple[dict[str, Any], ...]:
        return tuple(
            mapping
            for value in cls._quest_sequence(row.get(key), key=key)
            if (mapping := cls._as_mapping(value)) is not None
        )

    @classmethod
    def _quest_texts(cls, row: Mapping[str, Any], key: str) -> tuple[str, ...]:
        return tuple(
            text
            for value in cls._quest_sequence(row.get(key), key=key)
            if (text := cls._text(value)) is not None
        )

    @classmethod
    def _quest_sequence(cls, value: Any, *, key: str) -> tuple[Any, ...]:
        if isinstance(value, str):
            import json

            try:
                value = json.loads(value)
            except json.JSONDecodeError:
                return ()
        if isinstance(value, (list, tuple, set, frozenset)):
            return tuple(value)
        return ()

    @staticmethod
    def _quest_int(value: Any, *, default: int) -> int:
        try:
            return int(value)
        except (TypeError, ValueError):
            return default

    def _guide_evidence_languages(
        self, entry: EntryIdentity, rows: list[dict[str, Any]], response_build_id: str | None,
    ) -> tuple[str, ...]:
        repository = getattr(self.search_service, "repository", None)
        reader = getattr(repository, "guide_evidence_languages", None)
        dataset = getattr(repository, "guide_dataset_id", None)
        if (self.is_public_profile or not dataset or self.serving_dataset_id not in (None, dataset)
                or not response_build_id or response_build_id != self.build_id
                or response_build_id != getattr(repository, "build_id", None) or not callable(reader)):
            return ("unknown",) * len(rows)
        return reader(entry.entity_id, rows)

    def _linked_evidence_rows(
        self, rows: list[dict[str, Any]]
    ) -> Iterable[tuple[Mapping[str, Any], ...]]:
        repository = getattr(self.search_service, "repository", None)
        batch = getattr(repository, "entities_for_chunks", None)
        single = getattr(repository, "entities_for_chunk", None)
        ids = [self._safe_text(row.get("chunk_id")) for row in rows]
        links = {}
        if callable(batch) and len(ids) > 1:
            try:
                links = batch([key for key in ids if key], limit=12)
            except (TypeError, ValueError):
                pass  # A malformed row must not discard the other evidence.
        for key in ids:
            if not key:
                yield ()
                continue
            if key not in links and callable(single):
                try:
                    links[key] = single(key, limit=12)
                except (TypeError, ValueError):
                    links[key] = ()
            yield links.get(key, ())

    def _evidence_section(
        self,
        request: EntryDetailRequest,
        rows: list[dict[str, Any]],
        entry: EntryIdentity,
        *,
        response_build_id: str | None,
    ) -> EvidenceSection:
        if not rows:
            return EvidenceSection(
                availability="no_data",
                context=self._context(request, None, ()),
                data=None,
                source_refs=(),
                reason="no evidence is available",
            )
        languages = (self._guide_evidence_languages(entry, rows, response_build_id)
                     if entry.subcategory == "mod_guide" else (None,) * len(rows))
        items = tuple(
            self._evidence_item(row, entry, guide_language=language, linked=linked)
            for row, language, linked in zip(rows, languages, self._linked_evidence_rows(rows), strict=True)
        )
        # Keep the original row order before display deduplication and sorting.
        sources = () if self.is_public_profile else tuple(dict.fromkeys(
            source for item in items for source in item.source_refs
        ))
        sources = sources or self._sources_for_rows(())
        items = self._deduplicate_evidence_items(items)
        repository = getattr(self.search_service, "repository", None)
        owner_ids = {item.related_entities[0].entity_id for item in items if item.related_entities}
        identities = {}
        if repository is not None and hasattr(repository, "get_entity"):
            for owner_id in owner_ids:
                entity = repository.get_entity(owner_id) or {}
                identity = str(entity.get("identity_id") or "")
                if identity.startswith("er:identity:entry:"):
                    identities[owner_id] = identity
        items = self._merge_display_evidence(items, identities)
        items = tuple(
            sorted(
                items,
                key=lambda item: (
                    0
                    if item.related_entities
                    and item.related_entities[0].entity_id == entry.entity_id
                    and item.related_entities[0].role == "当前词条"
                    else 1,
                    0 if item.language == "zh" else 1,
                    item.title or "",
                    item.evidence_id,
                ),
            )
        )
        return EvidenceSection(
            availability="available",
            context=self._context(request, None, sources),
            data=EvidenceData(items=items),
            source_refs=sources,
        )

    def _crafting_section(self, request: EntryDetailRequest) -> CraftingSection:
        return CraftingSection(
            availability="no_data",
            context=self._context(request, None, ()),
            data=None,
            source_refs=(),
            reason="schema v1 has no crafting projection",
        )

    def _not_applicable_section(
        self,
        kind: str,
        context: DetailContext,
    ) -> EntryDetailSection:
        section_types = {
            "biography": BiographySection,
            "dialogue_archive": DialogueArchiveSection,
            "geography": GeographySection,
            "dataset_diff": DatasetDiffSection,
            "starting_class": StartingClassSection,
            "mechanic": MechanicSection,
            "overview": OverviewSection,
            "acquisition": AcquisitionSection,
            "weapon": WeaponSection,
            "armor": ArmorSection,
            "spell": SpellSection,
            "equipment": EquipmentSection,
            "material": MaterialSection,
            "location": LocationSection,
            "relationship_summary": RelationshipSummarySection,
            "evidence": EvidenceSection,
            "crafting": CraftingSection,
            "generic": GenericSection,
            "skill": SkillSection,
            "drops": DropRelationSection,
        }
        section_type = section_types[kind]
        return section_type(
            availability="not_applicable",
            context=context,
            data=None,
            source_refs=(),
            reason="section does not apply to this entry",
        )

    @classmethod
    def _fact(cls, row: Mapping[str, Any]) -> DetailFact:
        return DetailFact(
            fact_id=cls._safe_text(row.get("fact_id")),
            fact_type=cls._safe_text(row.get("fact_type")),
            theme=cls._safe_text(row.get("theme")),
            subtype=cls._safe_text(row.get("subtype")),
            relation=cls._safe_text(row.get("relation")),
            basis=cls._safe_text(row.get("basis")),
            evidence=cls._safe_text(row.get("evidence")),
            include_in_build=cls._optional_bool(row, "include_in_build"),
        )

    @classmethod
    def _stat(cls, row: Mapping[str, Any]) -> DetailStat:
        return DetailStat(
            game_version=cls._safe_text(row.get("game_version")),
            context=cls._context_value(row.get("context")),
            damage_types=cls._mapping_value(row, "damage_types"),
            requirements=cls._mapping_value(row, "requirements"),
            scaling=cls._mapping_value(row, "scaling"),
            weight=cls._float_value(row, "weight"),
            fp_cost=cls._float_value(row, "fp_cost"),
            stamina_cost=cls._float_value(row, "stamina_cost"),
            status_buildup=cls._mapping_value(row, "status_buildup"),
            upgrade_level=cls._int_value(row, "upgrade_level"),
            affinity=cls._safe_text(row.get("affinity")),
            projection_version=cls._safe_text(row.get("projection_version")),
            attack_power=cls._mapping_value(row, "attack_power"),
            guard_absorption=cls._mapping_value(row, "guard_absorption"),
            guard_boost=cls._float_value(row, "guard_boost"),
            defense=cls._mapping_value(row, "defense"),
            damage_negation=cls._mapping_value(row, "damage_negation"),
            resistances=cls._mapping_value(row, "resistances"),
            poise=cls._float_value(row, "poise"),
            scaling_coefficients=cls._mapping_value(row, "scaling_coefficients"),
            not_applicable_fields=tuple(row.get("not_applicable_fields") or ()),
            source_refs=tuple(
                source for value in row.get("source_refs") or ()
                if (source := cls._source_ref(value)) is not None
            ),
        )

    def _acquisition_place(self, row: Mapping[str, Any]) -> tuple[str | None, str | None]:
        disputed = disputed_acquisition_field(row)
        region = None if disputed == "region" else self._safe_text(row.get("region"))
        location = None if disputed == "location" else self._safe_text(row.get("location"))
        return region, location

    def _acquisition_requirements(
        self, row: Mapping[str, Any], material: Mapping[str, Any] | None = None,
    ) -> dict[str, Any] | tuple[Any, ...] | None:
        costs = self._structured_value(row, "requirements")
        if (row.get("acquisition_type") != "remembrance_exchange" or not isinstance(costs, tuple)
                or self.serving_dataset_id != "eldenring" or self.profile != "local-full" or self.is_public_profile):
            return costs

        repo = self.search_service.repository
        build = self.build_id
        if (not build or row.get("build_id") != build or getattr(repo, "build_id", None) != build
                or not is_remembrance_exchange(row) or not remembrances_available(repo)
                or getattr(repo, "exchange_offers", None) is None):
            return costs

        # The validated row has one material and possibly a separate rune price.
        # Match the complete offer before using a name from the same detail reader.
        cost = next(part for part in costs if "entity_id" in part)
        key = cost["entity_id"]
        if "summary_en" in cost or row not in repo.remembrance_rewards(key):
            return costs
        if material is None:
            material = repo.get_entity(key)
        if (not isinstance(material, Mapping) or material.get("entity_id") != key or material.get("build_id") != build
                or material.get("entity_type") != "consumable" or material.get("subcategory") != "items.remembrances"
                or material.get("verification_status") != "verified_by_game_id"
                or material.get("game_id") != f"Goods:{key.rsplit(':', 1)[1]}"
                or material.get("availability", "available") != "available"
                or material.get("visibility", "local_only") not in ("local_only", "public_only")
                or material.get("display_allowed", True) is not True
                or not acquisition_evidence(dict(material))
                or not any(ref["source_id"] == "local_game_en_text" and ref.get("display_allowed", True) is True
                           for ref in material["source_refs"])):
            return costs
        zh, en = material.get("name_zh"), material.get("name_en")
        name = _safe_label(en) if isinstance(en, str) else None
        if (isinstance(zh, str) and zh and cost.get("summary_zh") == f"交换需要 {zh} × {cost['quantity']}"
                and self._evidence_language(name) == "en"):
            cost["summary_en"] = f"Requires {name} × {cost['quantity']}"
        return costs

    def _acquisition(self, row: Mapping[str, Any]) -> AcquisitionRecord:
        region, location = self._acquisition_place(row)
        return AcquisitionRecord(
            acquisition_id=self._safe_text(row.get("acquisition_id")),
            region=region,
            location=location,
            region_zh=self._region_zh(region),
            location_zh=self._location_zh(location),
            acquisition_type=self._safe_text(row.get("acquisition_type"))
            or "unknown",
            via_dialogue=dialogue_grant(getattr(self.search_service, "repository", None), row),
            via_npc=npc_drop(getattr(self.search_service, "repository", None), row),
            source_entity_id=self._safe_text(
                row.get("source_entity_id") or row.get("source_entity")
            ),
            requirements=self._acquisition_requirements(row),
            prerequisites=self._sequence_value(row, "prerequisites"),
            earliest_stage=self._safe_text(row.get("earliest_stage")),
            is_repeatable=self._optional_bool(row, "is_repeatable"),
            game_version=self._safe_text(row.get("game_version")),
            source_refs=self._sources_for_rows((row,)),
        )

    def _region_zh(self, region: str | None) -> str | None:
        if region is None:
            return None
        return self._REGION_ZH.get(region) or self._lookup_name_zh(
            region, entity_types=("location",)
        )

    def _menu_location_zh(self, name: str) -> str | None:
        # The named seller and the place that hosts it can have different translations.
        seller = self._lookup_name_zh(name, entity_types=("creature",))
        return f"从{seller}处获得" if seller else None

    def _location_zh(self, location: str | None) -> str | None:
        if location is None:
            return None
        detail = location.split(" :: ", 1)[-1]
        if " - " in detail:
            detail = detail.split(" - ", 1)[1]
        elif " :: " in location:
            return None
        unconfirmed = bool(self._ACQUISITION_UNCONFIRMED.search(detail))
        detail = self._ACQUISITION_UNCONFIRMED.sub("", detail).strip()
        match = self._ACQUISITION_OCCURRENCE.search(detail)
        occurrence = match.group(1) if match else None
        detail = self._ACQUISITION_OCCURRENCE.sub("", detail).strip()

        templates = (
            ("dropped by ", "击败{place}后掉落", None),
            ("reward from ", "完成{place}相关内容后获得", None),
            ("near ", "{place}附近", ("location",)),
            ("around ", "{place}周边", ("location",)),
            ("from ", "从{place}处获得", None),
            ("at ", "位于{place}", ("location",)),
        )
        localized: str | None = None
        lowered = detail.casefold()
        for prefix, template, entity_types in templates:
            if lowered.startswith(prefix):
                place = detail[len(prefix):].strip()
                localized_place = self._lookup_acquisition_subject(
                    place, entity_types=entity_types
                )
                if localized_place:
                    localized = template.format(place=localized_place)
                break
        if localized is None:
            localized = self._lookup_name_zh(detail, entity_types=("location",))
        if localized is None:
            return None
        if occurrence:
            localized += f"（第 {occurrence} 处）"
        if unconfirmed:
            localized += "（区域待确认）"
        return localized

    def _lookup_acquisition_subject(
        self,
        value: str,
        *,
        entity_types: tuple[str, ...] | None,
    ) -> str | None:
        separators = (" or ", " and ")
        for separator in separators:
            if separator in value.casefold():
                parts = re.split(separator, value, flags=re.IGNORECASE)
                localized = [
                    self._lookup_name_zh(part.strip(), entity_types=entity_types)
                    for part in parts
                ]
                if all(localized):
                    joiner = "或" if separator.strip() == "or" else "与"
                    return joiner.join(item for item in localized if item)
                return None
        return self._lookup_name_zh(value, entity_types=entity_types)

    def _lookup_name_zh(
        self,
        name_en: str,
        *,
        entity_types: tuple[str, ...] | None = None,
    ) -> str | None:
        normalized_types = tuple(sorted(entity_types or ()))
        key = (" ".join(name_en.split()).casefold(), normalized_types)
        if key in self._name_zh_cache:
            return self._name_zh_cache[key]
        repository = getattr(self.search_service, "repository", None)
        finder = getattr(repository, "find_entities_by_name", None)
        localized: str | None = None
        if callable(finder):
            try:
                candidates = finder(name_en, limit=10)
            except (TypeError, ValueError):
                candidates = ()
            matches: list[Mapping[str, Any]] = []
            for candidate in candidates:
                value = self._as_mapping(candidate)
                if value is None:
                    continue
                if normalized_types and self._text(value.get("entity_type")) not in normalized_types:
                    continue
                matches.append(value)
            # Same-name locations/forms are not interchangeable, even when
            # their translated display names happen to be identical.
            if len(matches) == 1 and len(candidates) < 10:
                name_zh = self._safe_text(matches[0].get("name_zh"))
                if name_zh and name_zh.casefold() != name_en.casefold():
                    localized = name_zh
        self._name_zh_cache[key] = localized
        return localized

    @classmethod
    def _available_contexts(
        cls, rows: Iterable[Mapping[str, Any]]
    ) -> tuple[DetailDataContext, ...]:
        values = {
            context
            for row in rows
            if (context := cls._context_value(row.get("context"))) is not None
        }
        return tuple(value for value in ("shared", "pve", "pvp") if value in values)  # type: ignore[return-value]

    @classmethod
    def _available_affinities(
        cls, rows: Iterable[Mapping[str, Any]]
    ) -> tuple[str, ...]:
        seen: list[str] = []
        for row in rows:
            value = cls._text(row.get("affinity"))
            if value is not None and value not in seen:
                seen.append(value)
        rank = {name: idx for idx, name in enumerate(cls._AFFINITY_ORDER)}
        indexed = list(enumerate(seen))
        indexed.sort(key=lambda pair: (rank.get(pair[1], len(cls._AFFINITY_ORDER)), pair[0]))
        return tuple(val for _, val in indexed)

    def _evidence_item(
        self,
        row: Mapping[str, Any],
        entry: EntryIdentity,
        *,
        guide_language: str | None = None,
        linked: tuple[Mapping[str, Any], ...],
    ) -> EvidenceItem:
        evidence_id = (
            self._safe_text(row.get("evidence_id"))
            or self._safe_text(row.get("chunk_id"))
            or self._safe_text(row.get("fact_id"))
            or self._safe_text(row.get("stat_id"))
            or self._safe_text(row.get("acquisition_id"))
            or "unknown-evidence"
        )
        raw_sources = () if self.is_public_profile else self._source_refs(row)
        text = self._safe_text(row.get("text"))
        related = self._evidence_related_entities(entry, linked)
        owner = self._source_evidence_owner(row) or self._evidence_owner(text, related)
        if owner is not None:
            owner = owner.model_copy(
                update={
                    "role": (
                        "当前词条"
                        if owner.entity_id == entry.entity_id
                        else "证据所属词条"
                    )
                }
            )
            related = (
                owner,
                *(item for item in related if item.entity_id != owner.entity_id),
            )
        else:
            related = tuple(
                item.model_copy(
                    update={
                        "role": (
                            "文本关联词条"
                            if item.entity_id == entry.entity_id
                            else item.role
                        )
                    }
                )
                for item in related
            )
        evidence_type = self._safe_text(row.get("evidence_type")) or "unknown"
        # Mechanic chunks concatenate rules and internal references for indexing.
        mechanic_chunk = (entry.entity_type == "mechanic" and evidence_type == "chunk"
                          and entry.subcategory != "mod_guide")
        if mechanic_chunk:
            lines = (text or "").splitlines()
            text = next(
                (entry.description for line in lines if player_mechanic_text(line) == entry.description),
                None,
            )
        language = guide_language if guide_language is not None else self._evidence_language(text)
        evidence_kind = self._evidence_kind(evidence_type, text, owner, entry, row)
        owner_name = (owner.name_zh or owner.name_en) if owner is not None else None
        entry_name = entry.name_zh or entry.name_en or entry.entity_id
        if evidence_kind == "对话片段":
            title = f"说话者待确认 · 对话片段 · 与{entry_name}相关"
        elif owner_name:
            title = f"{owner_name} · {evidence_kind}"
        else:
            title = f"所属词条待确认 · {evidence_kind}"
        if language == "zh":
            title += "（简体中文）"
        elif language == "en":
            title += "（英文）"
        structured_fact = self._safe_mapping(row.get("structured_fact"))
        if evidence_type == "acquisition" or (structured_fact and "acquisition_id" in structured_fact):
            if text:
                text = sanitize_public_text(text)
            if structured_fact:
                structured_fact = sanitize_acquisition_fields(structured_fact)
        upgrade_level = (structured_fact or {}).get("upgrade_level", row.get("upgrade_level"))
        series_tables = sorted({re.sub(r'_dlc0[12]$', '', part.removesuffix('.fmg'))
                                for source in self._raw_source_mappings(row)
                                if native_text_prefix(str(source.get('table') or ''))
                                for part in str(source['table']).split('+')})
        series_prefixes = {native_text_prefix(table) for table in series_tables}
        series_key = ('bundle:' + next(iter(series_prefixes))) if len(series_tables) > 1 and len(series_prefixes) == 1 else 'text:' + '|'.join(series_tables)
        return EvidenceItem(
            evidence_id=evidence_id,
            evidence_type=evidence_type,
            text=text,
            structured_fact=structured_fact,
            source_refs=raw_sources,
            game_version=self._safe_text(row.get("game_version")),
            strength=self._safe_text(row.get("strength")),
            title=title,
            language=language,
            evidence_kind=evidence_kind,
            related_entities=related,
            source_summary=None if mechanic_chunk else self._evidence_source_summary(
                row,
                evidence_type=evidence_type,
                language=language,
            ),
            context_excerpt=(text[:1200] if text else None),
            variant_labels=self._evidence_variant_labels(text, owner),
            complete_text=self._is_dialogue_row(row),
            owner_entity_id=(
                owner.entity_id if owner is not None
                else self._safe_text(row.get("entity_id")) if evidence_type != "chunk"
                else None
            ),
            series_id=self._safe_text(row.get("series_id")) or (series_key if series_tables else None),
            upgrade_level=upgrade_level if type(upgrade_level) is int else None,
        )

    def _evidence_related_entities(
        self,
        entry: EntryIdentity,
        linked: tuple[Mapping[str, Any], ...],
    ) -> tuple[EvidenceRelatedEntity, ...]:
        current = {
            "entity_id": entry.entity_id,
            "entity_type": entry.entity_type,
            "name_zh": entry.name_zh,
            "name_en": entry.name_en,
        }
        result: list[EvidenceRelatedEntity] = []
        seen: set[str] = set()
        for value in (current, *linked):
            mapped = self._as_mapping(value)
            if mapped is None:
                continue
            entity_id = self._safe_text(mapped.get("entity_id"))
            entity_type = self._safe_text(mapped.get("entity_type"))
            name_zh = self._safe_text(mapped.get("name_zh"))
            name_en = self._safe_text(mapped.get("name_en"))
            if not entity_id or entity_id in seen or not (name_zh or name_en):
                continue
            seen.add(entity_id)
            result.append(
                EvidenceRelatedEntity(
                    entity_id=entity_id,
                    entity_type=entity_type,
                    name_zh=name_zh,
                    name_en=name_en,
                    role="当前词条" if entity_id == entry.entity_id else "关联词条",
                )
            )
        return tuple(result)

    def _source_evidence_owner(self, row: Mapping[str, Any]) -> EvidenceRelatedEntity | None:
        ids = set()
        for source in self._raw_source_mappings(row):
            prefix = native_text_prefix(str(source.get('table') or ''))
            if prefix:
                ids.update(f'er:{prefix}:{key}' for key in source.get('record_ids', ()) if str(key).isdigit())
        repository = getattr(self.search_service, 'repository', None)
        if len(ids) != 1 or repository is None or not hasattr(repository, 'get_entity'):
            return None
        entity = repository.get_entity(next(iter(ids)))
        if entity is None:
            return None
        return EvidenceRelatedEntity(entity_id=entity['entity_id'], entity_type=entity.get('entity_type'),
                                     name_zh=entity.get('name_zh'), name_en=entity.get('name_en'), role='证据所属词条')

    @classmethod
    def _evidence_owner(
        cls,
        text: str | None,
        related: tuple[EvidenceRelatedEntity, ...],
    ) -> EvidenceRelatedEntity | None:
        first_line = next(
            (line.strip() for line in (text or "").splitlines() if line.strip()),
            "",
        )
        first_key = cls._alias_key(first_line)
        if first_key:
            for candidate in related:
                if first_key in {
                    cls._alias_key(candidate.name_zh),
                    cls._alias_key(candidate.name_en),
                }:
                    return candidate
            suffix_matches = sorted(
                (
                    (len(name_key), candidate)
                    for candidate in related
                    for name_key in {
                        cls._alias_key(candidate.name_zh),
                        cls._alias_key(candidate.name_en),
                    }
                    if name_key
                    and (
                        first_key.startswith(name_key)
                        or first_key.endswith(name_key)
                    )
                ),
                key=lambda value: (-value[0], value[1].entity_id),
            )
            if suffix_matches:
                return suffix_matches[0][1]
        return None

    @staticmethod
    def _evidence_language(text: str | None) -> str:
        if not text:
            return "unknown"
        if re.search(r"[\u3400-\u9fff]", text):
            return "zh"
        if re.search(r"[A-Za-z]", text):
            return "en"
        return "unknown"

    def _evidence_source_summary(
        self,
        row: Mapping[str, Any],
        *,
        evidence_type: str,
        language: str,
    ) -> str:
        if self.is_public_profile:
            return "公开发行资料"
        sources = self._raw_source_mappings(row)
        tables = tuple(
            dict.fromkeys(
                value
                for source in sources
                if (value := self._safe_text(source.get("table")))
            )
        )
        record_ids = tuple(
            dict.fromkeys(
                str(record_id)
                for source in sources
                for record_id in (
                    source.get("record_ids")
                    if isinstance(source.get("record_ids"), (list, tuple))
                    else ()
                )
                if str(record_id).strip()
            )
        )
        table_text = " ".join(tables)
        language_label = {
            "zh": "简体中文",
            "en": "英文",
        }.get(language, "未标语言")
        if "mod_guide" in tables:
            return f"Mod 资料整理 · {language_label}"
        if "TalkMsg" in table_text:
            base = f"游戏内{language_label}对话 · 角色台词"
        elif "WeaponName" in table_text:
            base = f"游戏内{language_label}文本 · 武器名称与说明"
        elif "GoodsName" in table_text:
            base = f"游戏内{language_label}文本 · 道具名称与说明"
        elif "AccessoryName" in table_text:
            base = f"游戏内{language_label}文本 · 护符名称与说明"
        elif "ProtectorName" in table_text:
            base = f"游戏内{language_label}文本 · 防具名称与说明"
        elif "MagicName" in table_text:
            base = f"游戏内{language_label}文本 · 法术名称与说明"
        else:
            base = {
                "chunk": f"{language_label}文本资料",
                "fact": "结构化资料",
                "stat": "游戏参数",
                "acquisition": "派生位置事实",
                "relation": "人工审核关系",
            }.get(evidence_type, "知识库证据")
        if not record_ids:
            return base
        if len(record_ids) == 1:
            return f"{base} · 记录 {record_ids[0]}"
        suffix = "条连续记录" if "TalkMsg" in table_text else "条记录"
        return f"{base} · {len(record_ids)} {suffix}"

    @classmethod
    def _evidence_kind(
        cls,
        evidence_type: str,
        text: str | None,
        owner: EvidenceRelatedEntity | None,
        entry: EntryIdentity,
        row: Mapping[str, Any],
    ) -> str:
        if evidence_type == "stat":
            return "数值资料"
        if evidence_type == "acquisition":
            return "获取记录"
        if evidence_type == "relation":
            return "关系依据"
        if evidence_type == "fact":
            return "结构化事实"
        tables = " ".join(
            str(source.get("table") or "")
            for source in cls._raw_source_mappings(row)
        )
        if entry.subcategory == "mod_guide" and evidence_type == "chunk":
            return "Mod 玩法指南"
        if "TalkMsg" in tables:
            return "对话片段"
        if any(marker in tables for marker in ('EquipParam', 'ReinforceParam', 'SpEffectParam', 'NpcParam')) and not any(
            native_text_prefix(str(source.get('table') or '')) for source in cls._raw_source_mappings(row)
        ):
            return '数值资料'
        if owner is not None and owner.entity_type in cls._ITEM_LIKE_TYPES and any(
            native_text_prefix(str(source.get('table') or ''))
            for source in cls._raw_source_mappings(row)
        ):
            return "物品说明"
        if owner is not None and owner.entity_type == 'character' and any(
            native_text_prefix(str(source.get('table') or '')) == 'npc'
            for source in cls._raw_source_mappings(row)
        ):
            return '人物说明'
        if any(
            marker in tables
            for marker in (
                "WeaponName",
                "GoodsName",
                "AccessoryName",
                "ProtectorName",
                "MagicName",
            )
        ):
            return "物品说明"
        first_line = next(
            (line.strip() for line in (text or "").splitlines() if line.strip()),
            "",
        )
        owner_names = (
            {
                cls._alias_key(owner.name_zh),
                cls._alias_key(owner.name_en),
            }
            if owner is not None
            else set()
        )
        if owner is not None and cls._alias_key(first_line) in owner_names:
            if owner.entity_type == "character":
                return "人物说明"
            if owner.entity_type in cls._ITEM_LIKE_TYPES:
                return "物品说明"
            return "游戏内文本"
        if entry.entity_type == "character":
            return "对话片段"
        return "游戏内文本"

    @classmethod
    def _raw_source_mappings(
        cls, row: Mapping[str, Any]
    ) -> tuple[Mapping[str, Any], ...]:
        raw = row.get("source_refs") or row.get("sources") or row.get("source_ref")
        if isinstance(raw, Mapping):
            values: Iterable[Any] = (raw,)
        elif isinstance(raw, (list, tuple)):
            values = raw
        else:
            values = ()
        return tuple(value for item in values if (value := cls._as_mapping(item)) is not None)

    @classmethod
    def _is_dialogue_row(cls, row: Mapping[str, Any]) -> bool:
        return any(
            "TalkMsg" in str(source.get("table") or "")
            for source in cls._raw_source_mappings(row)
        )

    @classmethod
    def _evidence_variant_labels(
        cls,
        text: str | None,
        owner: EvidenceRelatedEntity | None,
    ) -> tuple[str, ...]:
        if not text or owner is None:
            return ()
        first_line = next((line.strip() for line in text.splitlines() if line.strip()), "")
        for name in (owner.name_zh, owner.name_en):
            if not name or first_line == name:
                continue
            if first_line.endswith(name):
                label = first_line[: -len(name)].strip(" ·+-_")
            elif first_line.startswith(name):
                label = first_line[len(name) :].strip(" ·+-_")
            else:
                continue
            if label:
                return (label,)
        return ()

    @classmethod
    def _display_prose_body(cls, item: EvidenceItem, owner: EvidenceRelatedEntity, *, same_source: bool = False) -> str:
        lines = (item.text or '').strip().splitlines()
        names = {name.strip() for name in (owner.name_zh, owner.name_en) if name}
        heading = lines[0].strip() if lines else ''
        proven_heading = heading in names or bool(item.variant_labels) and any(
            re.fullmatch(re.escape(name) + r'\s*[+＋][0-9０-９]+', heading) for name in names)
        if same_source and owner.entity_type in {'weapon', 'shield'}:
            proven_heading |= any(heading == label + name for label in item.variant_labels for name in names)
        if len(lines) > 1 and proven_heading:
            lines = lines[1:]
        return ' '.join(unicodedata.normalize('NFKC', '\n'.join(lines)).split())

    @classmethod
    def _merge_display_evidence(
        cls, items: tuple[EvidenceItem, ...], identities: Mapping[str, str],
    ) -> tuple[EvidenceItem, ...]:
        """Collapse identical prose inside an explicit identity, keeping sources.

        Numeric facts and dialogue retain their full contexts. Only a proven
        owner's exact heading may be removed when comparing prose bodies.
        """
        result: list[EvidenceItem] = []
        indexes: dict[tuple[str, ...], int] = {}
        for item in items:
            owner = item.related_entities[0] if item.related_entities else None
            if (item.complete_text or item.evidence_type != "chunk" or item.structured_fact
                    or item.evidence_kind not in {"物品说明", "人物说明", "游戏内文本"}
                    or owner is None or owner.role not in {"当前词条", "证据所属词条"}):
                result.append(item)
                continue
            body = cls._display_prose_body(item, owner)
            if not body:
                result.append(item)
                continue
            identity = owner.entity_id if owner.entity_type in {'character', 'boss', 'creature', 'npc'} else identities.get(owner.entity_id, owner.entity_id)
            key = (identity, item.language,
                   item.evidence_kind or "", item.game_version or "", body)
            if key not in indexes:
                indexes[key] = len(result); result.append(item); continue
            index = indexes[key]
            current = result[index]
            representative = item if owner.role == '当前词条' and current.related_entities[0].role != '当前词条' else current
            levels = tuple(f"强化 +{value}" for value in (current.upgrade_level, item.upgrade_level) if value is not None)
            result[index] = representative.model_copy(update={
                "source_refs": tuple(dict.fromkeys((*current.source_refs, *item.source_refs))),
                "variant_labels": tuple(dict.fromkeys((*current.variant_labels, *item.variant_labels, *levels))),
                "related_entities": tuple(dict.fromkeys((*representative.related_entities, *current.related_entities, *item.related_entities))),
                "upgrade_level": current.upgrade_level if current.upgrade_level == item.upgrade_level else None,
                "merged_evidence_count": current.merged_evidence_count + item.merged_evidence_count,
            })
        return tuple(result)

    @classmethod
    def _deduplicate_evidence_items(
        cls, items: tuple[EvidenceItem, ...]
    ) -> tuple[EvidenceItem, ...]:
        result: list[EvidenceItem] = []
        indexes: dict[tuple[str, ...], int] = {}
        for item in items:
            key = cls._evidence_dedup_key(item)
            if key is None or key not in indexes:
                if key is not None:
                    indexes[key] = len(result)
                result.append(item)
                continue
            index = indexes[key]
            current = result[index]
            sources = tuple(dict.fromkeys((*current.source_refs, *item.source_refs)))
            labels = tuple(dict.fromkeys((*current.variant_labels, *item.variant_labels)))
            result[index] = current.model_copy(
                update={
                    "source_refs": sources,
                    "variant_labels": labels,
                    "merged_evidence_count": (
                        current.merged_evidence_count + item.merged_evidence_count
                    ),
                }
            )
        return tuple(result)

    @classmethod
    def _evidence_dedup_key(
        cls, item: EvidenceItem
    ) -> tuple[str, ...] | None:
        if item.complete_text or item.evidence_kind not in {"物品说明", "游戏内文本"}:
            return None
        owner = item.related_entities[0] if item.related_entities else None
        if owner is None or owner.role not in {"当前词条", "证据所属词条"}:
            return None
        body_key = cls._display_prose_body(item, owner, same_source=True)
        if not body_key:
            return None
        return (
            item.evidence_kind or "",
            item.language,
            owner.entity_id,
            body_key,
            # Same words from another source or numeric context remain distinct.
            json.dumps([source.model_dump(mode="json") for source in item.source_refs], sort_keys=True, ensure_ascii=False),
            item.evidence_id if not item.source_refs else "",
            item.game_version or "",
            str(item.upgrade_level),
            json.dumps(item.structured_fact, sort_keys=True, ensure_ascii=False),
        )

    def _select_stats(
        self,
        request: EntryDetailRequest,
        rows: Iterable[Mapping[str, Any]],
    ) -> list[dict[str, Any]]:
        selected: list[dict[str, Any]] = []
        for row in rows:
            value = dict(row)
            if request.game_version is not None and self._text(
                value.get("game_version")
            ) != request.game_version:
                continue
            row_context = self._context_value(value.get("context"))
            if request.context in {"pve", "pvp"}:
                if row_context not in {"shared", request.context}:
                    continue
            elif request.context is not None and row_context != request.context:
                continue
            if request.upgrade_level is not None and self._int_value(
                value, "upgrade_level"
            ) != request.upgrade_level:
                continue
            if request.affinity is not None and not self._affinities_match(
                request.affinity,
                self._text(value.get("affinity")),
            ):
                continue
            selected.append(value)
        if request.context in {"pve", "pvp"}:
            shared_by_key = {
                self._stat_variant_key(row): row
                for row in selected
                if self._context_value(row.get("context")) == "shared"
            }
            specific_keys = {
                self._stat_variant_key(row)
                for row in selected
                if self._context_value(row.get("context")) == request.context
            }
            merged: list[dict[str, Any]] = []
            for row in selected:
                key = self._stat_variant_key(row)
                row_context = self._context_value(row.get("context"))
                if row_context == "shared" and key in specific_keys:
                    continue
                base = shared_by_key.get(key) if row_context == request.context else None
                merged.append(self._merge_stat_rows(base, row) if base else row)
            selected = merged
        if any(row.get("projection_version") == EQUIPMENT_PROJECTION_VERSION for row in selected):
            # A default detail renders one intrinsic variant, while all choices
            # remain in the section metadata. Explicit selectors stay strict.
            if request.upgrade_level is None:
                selected = [row for row in selected if row.get("upgrade_level") in (None, 0)]
            if request.affinity is None:
                selected = [row for row in selected if row.get("affinity") in (None, "standard")]
        return selected

    @classmethod
    def _stat_variant_key(cls, row: Mapping[str, Any]) -> tuple[Any, ...]:
        return (
            cls._text(row.get("game_version")),
            cls._int_value(row, "upgrade_level"),
            cls._text(row.get("affinity")),
        )

    @staticmethod
    def _merge_stat_rows(
        shared: Mapping[str, Any], specific: Mapping[str, Any]
    ) -> dict[str, Any]:
        merged = dict(shared)
        for key, value in specific.items():
            if value is not None or key in {
                "context",
                "game_version",
                "upgrade_level",
                "affinity",
            }:
                merged[key] = value
        source_refs: list[Any] = []
        for row in (shared, specific):
            raw_sources = row.get("source_refs")
            if not isinstance(raw_sources, (list, tuple)):
                continue
            for source in raw_sources:
                if source not in source_refs:
                    source_refs.append(source)
        if source_refs:
            merged["source_refs"] = source_refs
        return merged

    def _context(
        self,
        request: EntryDetailRequest,
        row: Mapping[str, Any] | None,
        sources: Iterable[DetailSourceRef],
    ) -> DetailContext:
        row = row or {}
        source_list = tuple(sources)
        game_version = request.game_version
        if game_version is None:
            game_version = self._text(row.get("game_version"))
        if game_version is None:
            game_version = next(
                (
                    source.game_version
                    for source in source_list
                    if source.game_version is not None
                ),
                None,
            )

        context = request.context
        if context is None:
            context = self._context_value(row.get("context"))
        if context is None:
            context = "shared"

        upgrade_level = request.upgrade_level
        if upgrade_level is None and "upgrade_level" in row:
            upgrade_level = self._int_value(row, "upgrade_level")
        affinity = request.affinity
        if affinity is None and "affinity" in row:
            affinity = self._text(row.get("affinity"))
        return DetailContext(
            game_version=game_version,
            context=context,
            upgrade_level=upgrade_level,
            affinity=affinity,
        )

    def _sources_for_rows(
        self,
        rows: Iterable[Mapping[str, Any]],
        *,
        fallback_rows: Iterable[Mapping[str, Any]] | None = None,
    ) -> tuple[DetailSourceRef, ...]:
        if self.is_public_profile:
            return (self._public_release_source(),)
        sources: list[DetailSourceRef] = []
        for row in rows:
            for source in self._source_refs(row):
                if source not in sources:
                    sources.append(source)
        if not sources and fallback_rows is not None:
            for row in fallback_rows:
                for source in self._source_refs(row):
                    if source not in sources:
                        sources.append(source)
        if not sources:
            sources.append(self._build_source())
        return tuple(sources)

    def _source_refs(self, row: Mapping[str, Any]) -> tuple[DetailSourceRef, ...]:
        raw = row.get("source_refs")
        if raw is None:
            raw = row.get("sources")
        if raw is None:
            raw = row.get("source_ref")
        if isinstance(raw, Mapping):
            raw_values: Iterable[Any] = (raw,)
        elif isinstance(raw, (list, tuple, set, frozenset)):
            raw_values = raw
        else:
            raw_values = ()
        sources: list[DetailSourceRef] = []
        for value in raw_values:
            source = self._source_ref(value)
            if source is not None and source not in sources:
                sources.append(source)
        return tuple(sources)

    @classmethod
    def _source_ref(cls, value: Any) -> DetailSourceRef | None:
        value = cls._as_mapping(value)
        if value is None:
            return None
        source_id = cls._safe_text(value.get("source_id"))
        if not source_id and value.get("dataset") and value.get("file"):
            # Chunk provenance uses the original document-source schema, not
            # the P0 source_ref schema. Keep every language/table/record anchor.
            records = value.get("record_ids") or ()
            source_id = ':'.join((str(value['dataset']), str(value['file']),
                                  str(value.get('table') or ''), ','.join(map(str, records))))
        if not source_id:
            return None
        kind = cls._text(value.get("kind"))
        if kind not in {"fact", "opinion"}:
            kind = None
        captured_at = cls._date_value(value.get("captured_at"))
        path = cls._safe_text(value.get("path"))
        payload = {
            "source_id": source_id,
            "kind": kind,
            "revision": cls._safe_text(value.get("revision")),
            "captured_at": captured_at,
            "game_version": cls._safe_text(value.get("game_version")),
            "license": cls._safe_text(value.get("license")),
            "usage_restrictions": cls._safe_text(value.get("usage_restrictions")),
            "url": cls._safe_text(value.get("url"))
            or cls._safe_text(value.get("repository_url"))
            or (path if path and path.startswith("https://") else None),
        }
        return DetailSourceRef.model_validate(payload)

    def _public_release_source(self) -> DetailSourceRef:
        manifest = self._manifest()
        release_id = (
            self._safe_text(manifest.get("release_id"))
            or self._safe_text(manifest.get("catalog_version"))
            or self.build_id
            or "public-fixture"
        )
        return DetailSourceRef(
            source_id=f"release:{release_id}",
            kind="fact",
            revision=release_id,
        )

    def _build_source(self) -> DetailSourceRef:
        build_id = self.build_id or "unbound-build"
        return DetailSourceRef(source_id=f"build:{build_id}", revision=build_id)

    def _data_version(self) -> str | None:
        manifest = self._manifest()
        for key in ("data_version", "catalog_version"):
            value = self._safe_text(manifest.get(key))
            if value:
                return value
        manifest_hash = self._safe_text(manifest.get("manifest_sha256"))
        if manifest_hash:
            return (
                manifest_hash
                if manifest_hash.startswith("sha256:")
                else f"sha256:{manifest_hash}"
            )
        return None

    def _manifest(self) -> dict[str, Any]:
        repository = getattr(self.search_service, "repository", None)
        try:
            value = getattr(repository, "manifest", {})
        except Exception:
            return {}
        return dict(value) if isinstance(value, Mapping) else {}

    @staticmethod
    def _aliases(
        response: Mapping[str, Any], entity: Mapping[str, Any]
    ) -> tuple[str, ...]:
        values: list[str] = []
        excluded = {
            EntryDetailService._alias_key(entity.get("name_zh")),
            EntryDetailService._alias_key(entity.get("name_en")),
        }
        excluded.discard("")
        seen = set(excluded)
        raw_entity_aliases = entity.get("aliases")
        if isinstance(raw_entity_aliases, (list, tuple, set, frozenset)):
            candidates: Iterable[Any] = raw_entity_aliases
        else:
            candidates = ()
        for candidate in candidates:
            text = EntryDetailService._safe_text(candidate)
            key = EntryDetailService._alias_key(text)
            if text and key and key not in seen:
                values.append(text)
                seen.add(key)
        raw_aliases = response.get("aliases")
        if isinstance(raw_aliases, (list, tuple, set, frozenset)):
            for candidate in raw_aliases:
                mapping = EntryDetailService._as_mapping(candidate)
                value = (
                    mapping.get("alias")
                    if mapping is not None
                    else candidate
                )
                text = EntryDetailService._safe_text(value)
                key = EntryDetailService._alias_key(text)
                if text and key and key not in seen:
                    values.append(text)
                    seen.add(key)
        return tuple(values)

    @staticmethod
    def _alias_key(value: Any) -> str:
        if value is None:
            return ""
        normalized = unicodedata.normalize("NFKC", str(value)).casefold()
        return "".join(
            character
            for character in normalized
            if not unicodedata.category(character).startswith(("P", "Z"))
        ).strip()

    @classmethod
    def _safe_mapping(cls, value: Any) -> dict[str, Any] | None:
        mapping = cls._as_mapping(value)
        if mapping is None:
            return None
        return {
            str(key): cls._safe_value(item)
            for key, item in mapping.items()
            if cls._normalised_key(key) not in cls._SOURCE_SENSITIVE_KEYS
        }

    @classmethod
    def _safe_value(cls, value: Any) -> Any:
        if isinstance(value, Mapping):
            return cls._safe_mapping(value)
        if isinstance(value, (list, tuple, set, frozenset)):
            return [cls._safe_value(item) for item in value]
        if isinstance(value, str) and cls._WINDOWS_PATH.search(value):
            return "[redacted]"
        return value

    @classmethod
    def _safe_text(cls, value: Any) -> str | None:
        if value is None:
            return None
        text = str(value).strip()
        if not text:
            return None
        return "[redacted]" if cls._WINDOWS_PATH.search(text) else text

    @classmethod
    def _normalised_key(cls, key: Any) -> str:
        return str(key).casefold().replace("-", "_")

    @staticmethod
    def _as_mapping(value: Any) -> dict[str, Any] | None:
        if isinstance(value, Mapping):
            return dict(value)
        model_dump = getattr(value, "model_dump", None)
        if callable(model_dump):
            dumped = model_dump(mode="python")
            return dict(dumped) if isinstance(dumped, Mapping) else None
        attributes = getattr(value, "__dict__", None)
        if isinstance(attributes, dict):
            return dict(attributes)
        return None

    @classmethod
    def _rows(cls, value: Any) -> list[dict[str, Any]]:
        if not isinstance(value, (list, tuple, set, frozenset)):
            return []
        return [mapping for item in value if (mapping := cls._as_mapping(item)) is not None]

    @staticmethod
    def _text(value: Any) -> str | None:
        if value is None:
            return None
        text = str(value).strip()
        return text or None

    @classmethod
    def _context_value(cls, value: Any) -> DetailDataContext | None:
        text = cls._text(value)
        return text if text in {"shared", "pve", "pvp"} else None  # type: ignore[return-value]

    @staticmethod
    def _bool_value(value: Any, default: bool | None = None) -> bool | None:
        if value is None:
            return default
        return bool(value)

    @classmethod
    def _optional_bool(cls, row: Mapping[str, Any], key: str) -> bool | None:
        return cls._bool_value(row[key]) if key in row and row[key] is not None else None

    @classmethod
    def _int_value(cls, row: Mapping[str, Any], key: str) -> int | None:
        value = row.get(key)
        if value is None:
            return None
        return int(value)

    @classmethod
    def _float_value(cls, row: Mapping[str, Any], key: str) -> float | None:
        value = row.get(key)
        if value is None:
            return None
        return float(value)

    @classmethod
    def _mapping_value(
        cls,
        row: Mapping[str, Any],
        key: str,
    ) -> dict[str, Any] | None:
        return cls._safe_mapping(row.get(key))

    @classmethod
    def _structured_value(
        cls,
        row: Mapping[str, Any],
        key: str,
    ) -> dict[str, Any] | tuple[Any, ...] | None:
        value = row.get(key)
        if isinstance(value, Mapping):
            return cls._safe_mapping(value)
        if isinstance(value, (list, tuple, set, frozenset)):
            return tuple(cls._safe_value(item) for item in value)
        return None

    @classmethod
    def _sequence_value(
        cls,
        row: Mapping[str, Any],
        key: str,
    ) -> tuple[Any, ...] | None:
        value = row.get(key)
        if value is None:
            return None
        if isinstance(value, (list, tuple, set, frozenset)):
            return tuple(cls._safe_value(item) for item in value)
        return (cls._safe_value(value),)

    @classmethod
    def _date_value(cls, value: Any) -> date | None:
        if isinstance(value, datetime):
            return value.date()
        if isinstance(value, date):
            return value
        text = cls._text(value)
        if not text:
            return None
        try:
            return date.fromisoformat(text)
        except ValueError:
            return None


__all__ = ["EntryDetailNotFound", "EntryDetailService"]
