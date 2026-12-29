"""Local-only decoration of the existing entry detail response."""
from __future__ import annotations

from fastapi import Request

from elden_rag.application.boss_encounters import attach_encounters
from elden_rag.domain.entry_detail import EntryDetail
from elden_rag.interfaces.entry_access import _approved_game


def local_enemy_detail(request: Request, detail: EntryDetail) -> EntryDetail:
    if (detail.entry.entity_type in ("boss", "creature", "character")
            and any(section.kind == "enemy" and section.data for section in detail.sections)
            and _approved_game(request.app, request, dataset_id="eldenring")):
        state = request.app.state
        catalog = state.catalog_service
        flags = getattr(state, "enemy_status_flags", None)
        enriched = attach_encounters(detail, catalog, status_flags=flags)
        if (state.catalog_service is catalog and getattr(state, "enemy_status_flags", None) is flags
                and _approved_game(request.app, request, dataset_id="eldenring")):
            return enriched
    return detail
