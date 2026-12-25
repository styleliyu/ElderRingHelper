"""Bind an unquoted place only in a route slot and only by a unique catalogue name."""
from __future__ import annotations

import re

from elden_rag.retrieval.base import normalize_query
from elden_rag.retrieval.mention import MentionMatch, MentionResolver
from elden_rag.retrieval.route_frames import ACQUISITION, DIRECTIONS, METHOD, off_topic


_BEFORE = re.compile(r"(?:在|于|\bat\b|\bin\b)\s*$", re.I)
_AFTER = re.compile(
    r"\s*(?:[?,.？。，]|$|(?:里|内|中)?(?:的)?(?:商人|商店|店铺|敌人|小怪|宝箱|"
    r"(?:可以|能够?|可)?(?:买|购|售|出售|拾取|捡|获得|获取|拿到|入手))|"
    r"\b(?:in|at|for|from|with|and|or|sold|available|by|under|over)\b)", re.I,
)


def verified_locations(
    text: str, mentions: tuple[MentionMatch, ...], resolver: MentionResolver,
    excluded: tuple[tuple[int, int], ...],
) -> tuple[MentionMatch, ...]:
    candidates = tuple(
        m for m in mentions
        if len(m.entity_ids) == 1 and m.kind != "ambiguous"
        and _BEFORE.search(text[:m.start]) and _AFTER.match(text[m.end:])
        and not any(left <= m.start and m.end <= right for left, right in excluded)
    )
    if not candidates or off_topic(text) or DIRECTIONS.search(text):
        return ()
    if not (METHOD.search(text) or ACQUISITION.search(text)):
        return ()
    entities = resolver.entities_for_ids(tuple(m.entity_ids[0] for m in candidates))
    return tuple(
        m for m in candidates
        if (entity := entities.get(m.entity_ids[0])) and entity.get("entity_type") == "location"
        and any(text[m.start:m.end] == normalize_query(entity.get(key) or "") for key in ("name_zh", "name_en"))
    )
