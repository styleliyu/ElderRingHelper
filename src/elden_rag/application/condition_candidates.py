"""Build bounded identity groups for exact condition queries without a lexical subject."""
from __future__ import annotations

from collections import defaultdict

from elden_rag.application.acquisition_search import RouteMatches
from elden_rag.application.configuration_search import ConfigurationMatches
from elden_rag.application.skill_search import SkillMatches
from elden_rag.retrieval.base import Candidate
from elden_rag.retrieval.structured import StructuredRetriever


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
        if skills is not None and eid not in skills:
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
