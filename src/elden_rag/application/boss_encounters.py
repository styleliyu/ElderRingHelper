"""Carry exact enemy members through article aggregation, without inventing battles."""
from __future__ import annotations

from collections.abc import Mapping
import re
from typing import TYPE_CHECKING, Any

from elden_rag.domain.detail_mechanics import DETAIL_GAME_VERSION, ENEMY_PROJECTION_VERSION
from elden_rag.domain.entry_detail import EnemyEncounter, EnemySection, EntryDetail
from elden_rag.storage.map_routes import vanilla_routes_available

if TYPE_CHECKING:
    from elden_rag.application.catalog import CatalogService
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


def attach_encounters(
    detail: EntryDetail,
    catalog: CatalogService,
    *,
    status_flags: EnemyStatusFlagReader | None = None,
) -> EntryDetail:
    """Called after request authorization. Resolve names in one bounded batch."""
    repo, article = catalog.repository, detail.entry.entity_id
    if (detail.profile != "local-full" or not vanilla_routes_available(repo)
            or detail.build_id != catalog.build_id or detail.build_id != repo.build_id
            or catalog.article_for_member(article) != article):
        return detail
    sections = list(detail.sections)
    for index, section in enumerate(sections):
        if isinstance(section, EnemySection):
            sections[index] = attach_enemy_section(section, article, catalog, status_flags=status_flags)
    return detail.model_copy(update={"sections": tuple(sections)})


def attach_enemy_section(
    section: EnemySection,
    article: str,
    catalog: CatalogService,
    *,
    status_flags: EnemyStatusFlagReader | None,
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
        matched = stat.model_copy(update={"encounter": encounter})
        if status_flags is not None:
            disabled = status_flags.read(repo, matched)
            if disabled:
                matched = matched.model_copy(update={"disabled_statuses": disabled})
        if proof._equipped_defences_unverified and "equipped_defences_unverified" not in stat.limitations:
            matched = matched.model_copy(update={
                "limitations": (*stat.limitations, "equipped_defences_unverified"),
            })
        stats[position] = matched
    return section.model_copy(update={"data": section.data.model_copy(update={"stats": tuple(stats)})})
