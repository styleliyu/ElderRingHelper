"""Build bounded identity groups for exact condition queries without a lexical subject."""
from __future__ import annotations

from collections import defaultdict
from collections.abc import Iterable

from elden_rag.application.acquisition_search import RouteMatches
from elden_rag.application.configuration_search import ConfigurationMatches
from elden_rag.application.search_facets import equipment_projection
from elden_rag.application.skill_search import SkillMatches
from elden_rag.domain.weapon_scaling import ScalingUnavailable
from elden_rag.retrieval.base import Candidate, SearchRequest
from elden_rag.retrieval.equipment_language import CONFIGURATION_EXCLUSION_KEYS, form_affinity
from elden_rag.retrieval.structured import StructuredRetriever
from elden_rag.storage.configuration_exclusions import matching_weapon_rows
from elden_rag.storage.detail_repository import DetailReadOnlyRepository
from elden_rag.storage.weapon_matrix import vanilla_matrix_version


def find_configuration_matches(
    matches: ConfigurationMatches, request: SearchRequest, structured: StructuredRetriever,
) -> None:
    """Use complete vanilla rows for exclusions before the ordinary display cap can hide an alternative."""
    query = matches.query
    if CONFIGURATION_EXCLUSION_KEYS.isdisjoint(query.selected):
        matches.find(request, structured)
        return
    repository = getattr(structured, "repository", None)
    if (request.allow_local_descriptions is not True or getattr(repository, "public_only", None) is not False
            or getattr(matches.detail, "public_only", False) is True):
        raise ScalingUnavailable("public_equipment_unavailable")
    detail = equipment_projection(request, repository, matches.detail)
    if (not isinstance(detail, DetailReadOnlyRepository) or detail is repository or detail.public_only is not False
            or request.entity_types and "weapon" not in request.entity_types
            or getattr(repository, "is_mod_guide", False) or getattr(repository, "_overlay_mode", False)
            or not vanilla_matrix_version(detail) or detail.manifest.get("overlay_base") is not None
            or any(source.get("dataset_id") not in (None, "eldenring") for source in (
                repository.manifest, detail.manifest, detail.manifest["rag_baseline"], detail.manifest["options"],
            ))):
        raise ScalingUnavailable("no_equipment_source")
    owners = {}
    for eid in structured.eligible_entity_ids(request):
        member = structured.entity_metadata(eid)
        if (member.get("entity_type") != "weapon" or member.get("entity_id", eid) != eid
                or member.get("build_id", repository.build_id) != repository.build_id
                or member.get("withdrawn", False) is not False or member.get("revoked", False) is not False
                or member.get("reviewed", True) is not True):
            continue
        form = member.get("form_id")
        affinity = form_affinity(form)
        if isinstance(form, str) and form.startswith("affinity:") and not affinity:
            continue
        owners[eid] = affinity
    rows = matching_weapon_rows(
        detail, owners, selected=query.selected, contexts=query.contexts,
        manual=query.manual, branches=query.branches,
    )
    matches.rows = {eid: query.label_rows(group) for eid, group in rows.items()}


def verify_configuration_members(matches: ConfigurationMatches, owners: Iterable[str]) -> None:
    """Recheck loaded rows, including folded members, before exposing hits or counting facets."""
    query = matches.query
    # Exclusions were checked directly against the complete source rows. The
    # display subset omits source and applicability flags needed for branch proof.
    if not (query.manual or query.branches) or not CONFIGURATION_EXCLUSION_KEYS.isdisjoint(query.selected):
        return
    for eid in owners:
        if not matches.rows.get(eid):
            continue
        verified = []
        for row in matches.rows[eid]:
            # A SQLite comparison can coerce JSON false to zero. Only the
            # original finite scalar can prove a zero requirement or buildup.
            values = row.get("values") or {}
            if not all(predicate.matches(values) for predicate in query.manual):
                continue
            hits = [i for i, branch in enumerate(query.branches)
                    if all(predicate.matches(values) for predicate in branch)]
            if query.branches and not hits:
                continue
            verified.append(dict(row, branches=hits))
        matches.rows[eid] = query.label_rows(tuple(verified))


def condition_candidates(
    structured: StructuredRetriever, *, configurations: ConfigurationMatches | None,
    routes: RouteMatches | None, build_id: str, limit: int, skills: SkillMatches | None = None,
    guide_numeric_ids: frozenset[str] | None = None,
) -> tuple[list[Candidate], int]:
    identities = defaultdict(list)
    if configurations is not None:
        ids = configurations.rows
    elif routes is not None:
        ids = routes.by_owner
    elif skills is not None:
        ids = skills
    elif guide_numeric_ids is not None:
        ids = guide_numeric_ids
    else:
        return [], 0
    for eid in sorted(ids):
        if routes is not None and not routes.by_owner.get(eid):
            continue
        if skills is not None and eid not in skills:
            continue
        if guide_numeric_ids is not None and eid not in guide_numeric_ids:
            continue
        metadata = structured.entity_metadata(eid)
        key = (metadata.get("entity_type"), metadata.get("identity_id") or eid)
        identities[key].append(eid)

    def primary_key(eid: str) -> tuple[bool, str]:
        return not structured.entity_metadata(eid).get("identity_primary"), eid

    selected = [(min(group, key=primary_key), group) for group in list(identities.values())[:limit]]
    include_members = routes is None and skills is None
    if configurations is not None:
        configurations.load_groups(selected, include_members=include_members)
    candidates = []
    for eid, members in selected:
        evidence, fields, reasons = [], [], []
        if skills is not None:
            modes = {hit.mode for hit in skills[eid]}
            guide = any(hit.evidence_id for hit in skills[eid])
            if "ash" in modes:
                fields.append("guide_ash_for_weapon" if guide else "ash_for_weapon")
                reasons.append("指南记载的战灰组合" if guide else "该装备有对应的战灰兼容记录")
            if "default" in modes:
                fields.append("guide_default_skill" if guide else "default_skill")
                reasons.append("指南记载的自带战技" if guide else "自带战技命中")
            if "compatible" in modes:
                fields.append("guide_compatible_ash" if guide else "compatible_ash")
                reasons.append("指南记载的战灰组合" if guide else "有对应的战灰兼容记录")
        if routes is not None:
            evidence.extend(routes.by_owner[eid][:3])
            fields.append("acquisition")
            reasons.append("同一条获取记录满足全部路线条件")
        if guide_numeric_ids is not None:
            fields.append("guide_numeric_conditions")
            reasons.append("同一条图鉴记录的双语数值满足筛选条件")
        if configurations is not None:
            member_rows = configurations.rows
            if not member_rows.get(eid):
                continue
            if stat_id := member_rows[eid][0].get("stat_id"):
                evidence.append(stat_id)
            # With a route constraint, a sibling's configuration is not evidence
            # for the displayed owner's method or price.
            configurations.select_members(eid, members if include_members else (), structured)
            fields.append("numeric_conditions")
            reasons.append("同一有据配置满足本次全部条件")
        candidates.append(Candidate(
            eid, "structured", tuple(fields), 1.0, tuple(evidence), build_id, reasons=tuple(reasons),
            diagnostics={"entity_type": structured.entity_metadata(eid).get("entity_type", "unknown"),
                         "admission_class": "hard_anchor"},
        ))
    return candidates, len(identities)
