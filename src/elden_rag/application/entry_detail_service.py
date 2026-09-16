"""Composition service for the additive typed entry-detail contract.

P5-T1 deliberately composes the already published P0 ``EntityResponse``.  It
does not read Param files or add SQLite tables.  Later P5 tasks can replace
individual section builders with schema-v2 projections while keeping this
stable envelope and its routing rules.
"""

from __future__ import annotations

from collections.abc import Iterable, Mapping
from datetime import date, datetime
import re
from typing import Any, ClassVar
from urllib.parse import quote

from elden_rag.domain.entry_detail import (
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
    EntryDetail,
    EntryDetailLinks,
    EntryDetailRequest,
    EntryDetailSection,
    EntryIdentity,
    EquipmentData,
    EquipmentSection,
    EvidenceData,
    EvidenceItem,
    EvidenceSection,
    GenericData,
    GenericSection,
    LocationData,
    LocationSection,
    MaterialData,
    MaterialSection,
    OverviewData,
    OverviewSection,
    RelationshipSummaryData,
    RelationshipSummarySection,
    SpellData,
    SpellSection,
    WeaponData,
    WeaponSection,
)
from elden_rag.domain.relation_graph import RelationGraph, RelationGraphRequest
from elden_rag.application.relation_graph_service import RelationGraphService


class EntryDetailNotFound(LookupError):
    """Raised when the legacy entity projection cannot resolve an entity."""


class EntryDetailService:
    """Build one typed detail response from an existing read-only search service."""

    _VALID_SECTION_KINDS: ClassVar[frozenset[str]] = frozenset(
        {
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

    def __init__(self, search_service: Any) -> None:
        if search_service is None:
            raise TypeError("EntryDetailService requires a search service")
        self.search_service = search_service
        self._relation_graph_service = RelationGraphService(search_service)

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
    def is_public_profile(self) -> bool:
        repository = getattr(self.search_service, "repository", None)
        return self.profile == "public-demo" or bool(
            getattr(repository, "public_only", False)
        )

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
        elif detail_kind in {"sorcery", "incantation"}:
            result.append("spell")
        elif detail_kind in {"talisman", "ash_of_war", "spirit_ash"}:
            result.append("equipment")
        elif detail_kind == "material":
            result.append("material")
        elif detail_kind == "location":
            result.append("location")
        elif detail_kind == "unknown":
            result.append("generic")

        if normalized_type in cls._ITEM_LIKE_TYPES and detail_kind != "unknown":
            result.append("acquisition")
        if normalized_type == "character" and detail_kind == "character":
            result.append("relationship_summary")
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
        entry = EntryIdentity(
            entity_id=self._safe_text(entity.get("entity_id")) or request.entity_id,
            game_id=self._safe_text(entity.get("game_id")),
            entity_type=entity_type,
            subcategory=subcategory,
            detail_kind=detail_kind,
            name_zh=self._safe_text(entity.get("name_zh")),
            name_en=self._safe_text(entity.get("name_en")),
            aliases=aliases,
            identity_id=self._safe_text(entity.get("identity_id")),
            form_id=self._safe_text(entity.get("form_id")),
            identity_primary=self._bool_value(entity.get("identity_primary"), False),
            is_dlc=self._bool_value(entity.get("is_dlc"), False),
            description=self._safe_text(entity.get("description")),
            verification_status=self._safe_text(entity.get("verification_status")),
        )

        stats = self._rows(response.get("stats"))
        facts = self._rows(response.get("facts"))
        acquisitions = self._rows(response.get("acquisitions"))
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
        sections_by_kind["evidence"] = self._evidence_section(request, evidence)

        default_kinds = self.section_kinds_for_entity(entity_type, subcategory)
        selected_kinds = self._selected_section_kinds(request, default_kinds)
        sections: list[EntryDetailSection] = []
        for kind in selected_kinds:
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
        links = EntryDetailLinks(
            self=f"/v1/entries/{encoded_id}/detail",
            relations=f"/v1/entries/{encoded_id}/relations",
            crafting=f"/v1/entries/{encoded_id}/crafting",
            legacy_entity=f"/v1/entities/{encoded_id}",
        )
        return EntryDetail(
            build_id=build_id,
            data_version=self._data_version(),
            profile=self.profile,
            entry=entry,
            sections=tuple(sections),
            links=links,
        )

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
                if stats and request.game_version is not None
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
        sources = self._sources_for_rows(rows)
        return AcquisitionSection(
            availability="available",
            context=self._context(request, rows[0], sources),
            data=AcquisitionData(
                records=tuple(self._acquisition(row) for row in rows)
            ),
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

    def _evidence_section(
        self,
        request: EntryDetailRequest,
        rows: list[dict[str, Any]],
    ) -> EvidenceSection:
        if not rows:
            return EvidenceSection(
                availability="no_data",
                context=self._context(request, None, ()),
                data=None,
                source_refs=(),
                reason="no evidence is available",
            )
        items = tuple(self._evidence_item(row) for row in rows)
        sources = self._sources_for_rows(rows)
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
        )

    @classmethod
    def _acquisition(cls, row: Mapping[str, Any]) -> AcquisitionRecord:
        return AcquisitionRecord(
            acquisition_id=cls._safe_text(row.get("acquisition_id")),
            region=cls._safe_text(row.get("region")),
            location=cls._safe_text(row.get("location")),
            acquisition_type=cls._safe_text(row.get("acquisition_type"))
            or "unknown",
            source_entity_id=cls._safe_text(
                row.get("source_entity_id") or row.get("source_entity")
            ),
            requirements=cls._structured_value(row, "requirements"),
            prerequisites=cls._sequence_value(row, "prerequisites"),
            earliest_stage=cls._safe_text(row.get("earliest_stage")),
            is_repeatable=cls._optional_bool(row, "is_repeatable"),
        )

    def _evidence_item(self, row: Mapping[str, Any]) -> EvidenceItem:
        evidence_id = (
            self._safe_text(row.get("evidence_id"))
            or self._safe_text(row.get("chunk_id"))
            or self._safe_text(row.get("fact_id"))
            or self._safe_text(row.get("stat_id"))
            or self._safe_text(row.get("acquisition_id"))
            or "unknown-evidence"
        )
        raw_sources = () if self.is_public_profile else self._source_refs(row)
        return EvidenceItem(
            evidence_id=evidence_id,
            evidence_type=self._safe_text(row.get("evidence_type")) or "unknown",
            text=self._safe_text(row.get("text")),
            structured_fact=self._safe_mapping(row.get("structured_fact")),
            source_refs=raw_sources,
            game_version=self._safe_text(row.get("game_version")),
            strength=self._safe_text(row.get("strength")),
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
            if request.context is not None and self._context_value(
                value.get("context")
            ) != request.context:
                continue
            if request.upgrade_level is not None and self._int_value(
                value, "upgrade_level"
            ) != request.upgrade_level:
                continue
            if request.affinity is not None and self._text(
                value.get("affinity")
            ) != request.affinity:
                continue
            selected.append(value)
        return selected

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
        if not source_id:
            return None
        kind = cls._text(value.get("kind"))
        if kind not in {"fact", "opinion"}:
            kind = None
        captured_at = cls._date_value(value.get("captured_at"))
        payload = {
            "source_id": source_id,
            "kind": kind,
            "revision": cls._safe_text(value.get("revision")),
            "captured_at": captured_at,
            "game_version": cls._safe_text(value.get("game_version")),
            "license": cls._safe_text(value.get("license")),
            "usage_restrictions": cls._safe_text(value.get("usage_restrictions")),
            "url": cls._safe_text(value.get("url"))
            or cls._safe_text(value.get("repository_url")),
        }
        return DetailSourceRef.model_validate(payload)

    def _public_release_source(self) -> DetailSourceRef:
        manifest = self._manifest()
        release_id = (
            self._safe_text(manifest.get("release_id"))
            or self._safe_text(manifest.get("catalog_version"))
            or self.build_id
            or "public-demo"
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
        raw_entity_aliases = entity.get("aliases")
        if isinstance(raw_entity_aliases, (list, tuple, set, frozenset)):
            candidates: Iterable[Any] = raw_entity_aliases
        else:
            candidates = ()
        for candidate in candidates:
            text = EntryDetailService._safe_text(candidate)
            if text and text not in values:
                values.append(text)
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
                if text and text not in values:
                    values.append(text)
        return tuple(values)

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
