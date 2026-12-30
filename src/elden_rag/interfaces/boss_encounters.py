"""Local-only decoration of the existing entry detail response."""
from __future__ import annotations

from fastapi import Request

from elden_rag.application.boss_encounters import attach_encounters, without_encounters
from elden_rag.domain.entry_detail import EntryDetail
from elden_rag.interfaces.entry_access import GameReaders, _approved_game


def local_enemy_detail(request: Request, detail: EntryDetail) -> EntryDetail:
    if (detail.entry.entity_type in ("boss", "creature", "character")
            and any(section.kind == "enemy" and section.data for section in detail.sections)
            and _approved_game(request.app, request, dataset_id="eldenring")):
        state = request.app.state
        readers = GameReaders.capture(request.app)
        flags = getattr(state, "enemy_status_flags", None)
        enriched = attach_encounters(detail, state.catalog_service, status_flags=flags)
        if getattr(state, "enemy_status_flags", None) is flags and readers.current(request.app, request):
            return enriched
    return without_encounters(detail)
