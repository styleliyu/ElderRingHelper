"""本机原版首领与其他有血条敌人的抗性，两类分别查询。"""
from __future__ import annotations

from typing import Literal

from fastapi import APIRouter, HTTPException, Request, Response

from elden_rag.application.boss_encounters import resistance_rows
from elden_rag.application.entry_detail_service import EntryDetailService
from elden_rag.domain.entry_detail import DetailModel, EnemyStat
from elden_rag.interfaces.entry_access import GameReaders, _approved_game
from elden_rag.interfaces.public_read import public_read

router = APIRouter()
_PRIVATE = {"Cache-Control": "private, no-store"}
MemberType = Literal["boss", "creature"]


class BossResistanceRow(DetailModel):
    entry_id: str
    name: str
    stat: EnemyStat


class BossResistances(DetailModel):
    dataset_id: Literal["eldenring"] = "eldenring"
    build_id: str
    rows: tuple[BossResistanceRow, ...]


@router.get("/v1/boss-resistances")
def boss_resistances(
    request: Request, response: Response, member_type: MemberType = "boss",
) -> BossResistances:
    state = request.app.state
    if (public_read(request) or not getattr(state, "detail_enabled", False)
            or not _approved_game(request.app, request, dataset_id="eldenring")):
        raise HTTPException(404, "当前资料库没有这项内容", headers=_PRIVATE)
    if len(request.query_params.getlist("member_type")) > 1:
        raise HTTPException(422, "请选择一种敌人分类", headers=_PRIVATE)
    readers = GameReaders.capture(request.app)
    catalog = state.catalog_service
    service = state.detail_projection_service
    build = catalog.build_id
    reader = EntryDetailService(service)
    facade = getattr(state, "knowledge_facade", None)
    flags = getattr(state, "enemy_status_flags", None)
    if (facade is None or getattr(catalog, "_closed", False)
            or reader.build_id != build or reader.profile != "local-full" or reader.is_public_profile
            or build != state.detail_diagnostics.get("build_id")):
        raise HTTPException(503, "抗性资料暂不可用", headers=_PRIVATE)
    response.headers.update(_PRIVATE)
    rows = tuple(
        BossResistanceRow(entry_id=article, name=name, stat=stat)
        for article, name, stat in resistance_rows(reader, catalog, member_type, flags)
    )
    if (state.knowledge_facade is not facade or catalog.build_id != build
            or getattr(state, "enemy_status_flags", None) is not flags
            or not getattr(state, "detail_enabled", False) or getattr(catalog, "_closed", False)
            or catalog.build_id != state.detail_diagnostics.get("build_id")
            or public_read(request) or not readers.current(request.app, request)):
        raise HTTPException(503, "抗性资料暂不可用", headers=_PRIVATE)
    return BossResistances(build_id=build, rows=rows)
