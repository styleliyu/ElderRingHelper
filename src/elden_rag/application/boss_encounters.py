"""Carry exact enemy members through article aggregation, without inventing battles."""
from __future__ import annotations

from collections.abc import Mapping
import re
from typing import TYPE_CHECKING, Any

from elden_rag.domain.detail_mechanics import DETAIL_GAME_VERSION, ENEMY_PROJECTION_VERSION
from elden_rag.domain.entry_detail import EnemyEncounter, EnemySection, EnemyStat, EntryDetail, EntryDetailRequest
from elden_rag.storage.map_routes import vanilla_routes_available
from elden_rag.storage.repository import active_manifest

if TYPE_CHECKING:
    from elden_rag.application.catalog import CatalogService
    from elden_rag.application.entry_detail_service import EntryDetailService
    from elden_rag.storage.enemy_status_flags import EnemyStatusFlagReader


_SOURCES = {
    "NpcParam": ("local_regulation", re.compile(r"[0-9]+")),
    "MSB": ("local_original_game", re.compile(r"m[0-9_]+:[0-9]+:[A-Za-z0-9_-]+")),
    "EMEVD": ("local_original_game", re.compile(r"(?:m[0-9_]+|common_func|common):[0-9]+:[0-9]+")),
}


def encounter_candidate(record: Mapping[str, Any], row: Mapping[str, Any],
                        build_id: str | None) -> EnemyEncounter | None:
    """Only the pinned enemy importer uses this combination of row-level proof types."""
    member, kind = record.get("entity_id"), record.get("detail_kind")
    if (not build_id or record.get("build_id") != build_id or not isinstance(member, str)
            or not re.fullmatch(r"er:npc:[0-9]+", member) or kind not in ("boss", "creature")
            or record.get("game_version") != DETAIL_GAME_VERSION or record.get("visibility") != "local_only"
            or record.get("context") != "pve" or row.get("value_scope") != "npc_base"
            or row.get("cycle") is not None or row.get("multiplayer") is not None):
        return None
    computed = record.get("computed") or {}
    if (computed.get("formula_version") != ENEMY_PROJECTION_VERSION
            or (computed.get("enemy") or {}).get("schema_version") != ENEMY_PROJECTION_VERSION):
        return None
    refs = row.get("source_refs") or ()
    if len(refs) < 3:
        return None
    variant = row.get("variant_id")
    phase = variant == "phase:" + member and kind == "boss" and row.get("phase")
    anchors: dict[str, dict[str, str]] = {k: {} for k in _SOURCES}
    for ref in refs:
        if not isinstance(ref, Mapping):
            return None
        # Phase rows omit the visibility default present in the enclosing typed reference.
        parent_ref = {"visibility": "local_only", **ref} if phase else ref
        if parent_ref.get("visibility") != "local_only" or parent_ref not in (record.get("source_refs") or ()):
            return None
        table, key, rev = ref.get("table"), ref.get("record_id"), ref.get("revision")
        if (table not in _SOURCES or ref.get("source_id") != _SOURCES[table][0]
                or not isinstance(key, str) or not _SOURCES[table][1].fullmatch(key)
                or not isinstance(rev, str) or not re.fullmatch(r"sha256:[0-9a-f]{64}", rev)
                or ref.get("game_version") != DETAIL_GAME_VERSION or ref.get("kind") not in (None, "fact")
                or ref.get("revoked") or ref.get("withdrawn") or ref.get("reviewed") is False
                or anchors[table].setdefault(key, rev) != rev):
            return None
    if not all(anchors.values()):
        return None
    if phase:
        # A redirected health pool may have an owner and a separate body.
        return EnemyEncounter(member_id=member, member_type=kind, game_version=DETAIL_GAME_VERSION,
                              basis="phase_record")
    if len(anchors["NpcParam"]) != 1 or variant != "npc:" + next(iter(anchors["NpcParam"])):
        return None
    encounter = EnemyEncounter(member_id=member, member_type=kind, game_version=DETAIL_GAME_VERSION,
                               basis="healthbar", instance_count=len(anchors["MSB"]))
    # Player-model actors can have equipment or copied form effects absent from NpcParam.
    encounter._equipped_defences_unverified = kind == "creature" and any(
        re.search(r"[:-]c0000_[0-9]+$", key) for key in anchors["MSB"]
    )
    return encounter


def without_encounters(detail: EntryDetail) -> EntryDetail:
    """Remove earlier local annotations while retaining the underlying numeric rows."""
    sections = None
    for index, section in enumerate(detail.sections):
        if not isinstance(section, EnemySection) or not section.data:
            continue
        stats = None
        for position, stat in enumerate(section.data.stats):
            if not (stat.encounter or stat.disabled_statuses or "equipped_defences_unverified" in stat.limitations):
                continue
            if stats is None:
                stats = list(section.data.stats)
            stats[position] = stat.model_copy(update={
                "encounter": None, "disabled_statuses": (),
                "limitations": tuple(k for k in stat.limitations if k != "equipped_defences_unverified"),
            })
        if stats is not None:
            if sections is None:
                sections = list(detail.sections)
            sections[index] = section.model_copy(update={"data": section.data.model_copy(update={"stats": tuple(stats)})})
    return detail if sections is None else detail.model_copy(update={"sections": tuple(sections)})


def _current_vanilla(catalog: CatalogService) -> bool:
    repo = catalog.repository
    return (
        not getattr(catalog, "_closed", False) and not getattr(repo, "_closed", False)
        and catalog.build_id == repo.build_id and active_manifest(repo.manifest, repo.build_id)
        and vanilla_routes_available(repo)
    )


def attach_encounters(
    detail: EntryDetail,
    catalog: CatalogService,
    *,
    status_flags: EnemyStatusFlagReader | None = None,
) -> EntryDetail:
    """Called after request authorization. Resolve names in one bounded batch."""
    detail = without_encounters(detail)
    repo, article = catalog.repository, detail.entry.entity_id
    if (detail.profile != "local-full" or not _current_vanilla(catalog)
            or detail.build_id != catalog.build_id
            or catalog.article_for_member(article) != article):
        return detail
    sections = list(detail.sections)
    for index, section in enumerate(sections):
        if isinstance(section, EnemySection):
            matched = _match_section(section, article, catalog)
            if matched is not section and matched.data:
                stats = _annotate(matched.data.stats, catalog, status_flags)
                sections[index] = matched.model_copy(update={"data": matched.data.model_copy(update={"stats": stats})})
    if (catalog.repository is not repo or detail.build_id != catalog.build_id
            or not _current_vanilla(catalog) or catalog.article_for_member(article) != article):
        return detail
    return detail.model_copy(update={"sections": tuple(sections)})


def _match_section(
    section: EnemySection,
    article: str,
    catalog: CatalogService,
    *,
    entities: Mapping[str, Mapping[str, Any]] | None = None,
) -> EnemySection:
    """Same evidence checks for one detail and a request-scoped resistance list."""
    repo = catalog.repository
    if (section.availability not in ("available", "partial") or not section.data
            or section.context.game_version != DETAIL_GAME_VERSION or section.context.context != "pve"
            or not vanilla_routes_available(repo) or catalog.build_id != repo.build_id
            or catalog.article_for_member(article) != article):
        return section
    stats = list(section.data.stats)
    members = {stat._local_encounter.member_id for stat in stats if stat._local_encounter}
    members.intersection_update(catalog.member_ids.get(article, ()))
    if not members:
        return section
    if entities is None:
        entities = repo.get_entities_many(sorted(members))
    for position, stat in enumerate(stats):
        proof = stat._local_encounter
        if not proof or proof.member_id not in members or catalog.article_for_member(proof.member_id) != article:
            continue
        entity = entities.get(proof.member_id)
        if (not entity or entity.get("entity_id") != proof.member_id or entity.get("build_id") != catalog.build_id
                or entity.get("entity_type") != proof.member_type or entity.get("form_id") not in (None, stat.phase)):
            continue
        encounter = proof.model_copy(update={
            "name_zh": entity.get("name_zh"), "name_en": entity.get("name_en"),
            "is_dlc": bool(entity["is_dlc"]) if entity.get("is_dlc") is not None else None,
        })
        stats[position] = stat.model_copy(update={"encounter": encounter})
    return section.model_copy(update={"data": section.data.model_copy(update={"stats": tuple(stats)})})


def _annotate(
    stats: tuple[EnemyStat, ...], catalog: CatalogService, status_flags: EnemyStatusFlagReader | None,
    *, records: Mapping[str, tuple[dict[str, Any], ...]] | None = None,
) -> tuple[EnemyStat, ...]:
    flags = (status_flags.read_many(catalog.repository, stats, records=records)
             if status_flags is not None else ((),) * len(stats))
    result = []
    for stat, disabled in zip(stats, flags, strict=True):
        proof = stat._local_encounter
        if stat.encounter and proof:
            if disabled:
                stat = stat.model_copy(update={"disabled_statuses": disabled})
            if proof._equipped_defences_unverified and "equipped_defences_unverified" not in stat.limitations:
                stat = stat.model_copy(update={"limitations": (*stat.limitations, "equipped_defences_unverified")})
        result.append(stat)
    return tuple(result)


def resistance_rows(
    reader: EntryDetailService, catalog: CatalogService, member_type: str, status_flags: EnemyStatusFlagReader | None,
) -> list[tuple[str, str, EnemyStat]]:
    """Read the approved vanilla catalog in batches, retaining article and in-article order."""
    repo = catalog.repository
    if (not _current_vanilla(catalog) or reader.search_service.repository is not repo
            or reader.build_id != catalog.build_id):
        return []
    articles = [article for article, kinds in catalog.article_types.items()
                if member_type in kinds and catalog.article_for_member(article) == article]
    entities = repo.get_entities_many(
        key for article in articles for key in (article, *catalog.member_ids.get(article, ()))
    )
    records = repo.detail_records_for_entities(entities)
    owners = []
    stats = []
    for article in articles:
        entry = entities.get(article)
        name = catalog.article_names.get(article)
        if (not name or not name.strip() or not entry or entry.get("entity_id") != article
                or entry.get("build_id") != catalog.build_id
                or entry.get("entity_type") not in ("boss", "creature", "character")
                or not (entry.get("name_zh") or entry.get("name_en"))):
            continue
        # Mirror the detail repository's expansion only for the primary actor.
        # A catalog grouping alone must never lend a phase to another article.
        members = (article,)
        if entry.get("identity_id") and entry.get("identity_primary"):
            members = tuple(
                key for key in catalog.member_ids.get(article, ())
                if (entity := entities.get(key)) and entity.get("identity_id") == entry["identity_id"]
                and entity.get("entity_type") in ("boss", "creature", "character")
            )
        rows = sorted(
            (row for member in members for row in records.get(member, ())
             if isinstance(row, Mapping) and row.get("entity_id") == member
             and all(isinstance(row.get(k), str) for k in ("game_version", "context", "detail_record_id"))),
            key=lambda row: (row["game_version"], row["context"], row["detail_record_id"]),
        )
        section = reader._enemy_section(EntryDetailRequest(
            entity_id=article, game_version=DETAIL_GAME_VERSION, context="pve", include=("enemy",),
        ), records_for_article=rows)
        if not section.data or not any(s._local_encounter for s in section.data.stats):
            continue
        section = _match_section(section, article, catalog, entities=entities)
        for stat in section.data.stats:
            encounter = stat.encounter
            if (encounter and encounter.member_type == member_type
                    and (member_type == "boss" or encounter.basis == "healthbar")
                    and encounter.game_version == DETAIL_GAME_VERSION):
                owners.append((article, name))
                stats.append(stat)
    annotated = _annotate(tuple(stats), catalog, status_flags, records=records)
    if (catalog.repository is not repo or reader.search_service.repository is not repo
            or reader.build_id != catalog.build_id or not _current_vanilla(catalog)):
        return []
    return [(article, name, stat) for (article, name), stat in zip(owners, annotated, strict=True)]
