"""用当前库同一成员的完整中文名核对连写的称号和姓名。"""
from __future__ import annotations

from dataclasses import replace

from elden_rag.application.described_lookup import _available
from elden_rag.application.search_subjects import explicit_conditions
from elden_rag.domain.alias_keys import alias_text
from elden_rag.domain.search_scope import content_scope_allows
from elden_rag.retrieval.base import SearchRequest, normalize_query
from elden_rag.retrieval.planner import QueryPlan
from elden_rag.retrieval.structured import StructuredRetriever


_VERIFIED = {
    "verified_by_game_id", "verified_by_game_id_and_manual_mapping",
    "verified_source_record_identity", "verified_game_text_identity_without_standalone_npc_id",
}


def titled_character(
    plan: QueryPlan, request: SearchRequest, structured: StructuredRetriever | None,
) -> QueryPlan | None:
    if (not request.automatic_conditions or "question" in request.ignored_conditions
            or not plan.request or len(plan.mention_matches) != 1 or plan.relationship_enabled
            or request.semantic_queries or explicit_conditions(request)
            or not {"known_full_name", "scoped_name_lookup"}.intersection(plan.matched_rules)
            or plan.diagnostics["query_conditions"].get("issues")):
        return None
    repo = getattr(structured, "repository", None)
    read = getattr(repo, "get_entities_many", None)
    metadata = getattr(structured, "entity_metadata", None)
    if (not callable(read) or not callable(metadata) or not getattr(repo, "build_id", None)
            or getattr(repo, "is_mod_guide", False)
            or not request.allow_local_descriptions and not getattr(repo, "public_only", False)):
        return None

    mention, = plan.mention_matches
    spoken = alias_text(mention["text"])
    titles = {}
    for eid in mention["entity_ids"]:
        member = metadata(eid) or {}
        name = member.get("name_zh")
        if (member.get("entity_id") != eid or member.get("build_id", repo.build_id) != repo.build_id
                or member.get("entity_type") not in {"character", "boss", "npc"} or not isinstance(name, str)):
            return None
        formal = alias_text(normalize_query(name))
        # Never pair the title of one form with the personal name of another.
        if (len(formal.title_ranges) != 1 or formal.title_ranges[0][0] != 0
                or formal.title_ranges[0][1] == len(formal.key) or spoken.key != formal.key
                or spoken.titles and spoken.title_ranges != formal.title_ranges):
            return None
        titles[eid] = member
    if not titles:
        return None

    rows = read(tuple(titles))
    eligible = []
    for eid, member in titles.items():
        row = rows.get(eid)
        if (not _available(row) or row.get("build_id") != repo.build_id or row.get("entity_id") != eid
                or row.get("verification_status") not in _VERIFIED
                or any(row.get(k) != member.get(k) for k in
                       ("name_zh", "entity_type", "game_id", "identity_id", "form_id", "is_dlc"))):
            return None
        if (content_scope_allows(row.get("is_dlc"), plan.content_scope)
                and (not request.entity_types or row["entity_type"] in request.entity_types)
                and (plan.request.allowed_entity_ids is None or eid in plan.request.allowed_entity_ids)):
            eligible.append(eid)

    # A shared identity alone does not give the exact channel a spelling or an owner.
    ids = frozenset(eligible)
    names = tuple(dict.fromkeys(titles[eid]["name_zh"] for eid in eligible))
    query = names[0] if len(names) == 1 else mention["text"]
    return replace(
        plan, request=replace(plan.request, query=query, allowed_entity_ids=ids),
        entity_anchor_ids=tuple(eligible), form_anchor_ids=tuple(eid for eid in plan.form_anchor_ids if eid in ids),
        anchor=query, keywords=names, channels=("exact",), coverage_passes=(), fallback=False,
        matched_rules=(*plan.matched_rules, "titled_character"),
    )
