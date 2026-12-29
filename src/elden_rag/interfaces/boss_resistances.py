"""本机原版首领与其他有血条敌人的抗性，两类分别查询。"""
from __future__ import annotations

from typing import Literal

from fastapi import APIRouter, HTTPException, Request, Response

from elden_rag.application.boss_encounters import attach_enemy_section
from elden_rag.application.entry_detail_service import EntryDetailService
from elden_rag.domain.detail_mechanics import DETAIL_GAME_VERSION
from elden_rag.domain.entry_detail import (
    DetailModel, EnemyStat, EntryDetailRequest,
)
from elden_rag.interfaces.entry_access import _approved_game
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
    catalog = state.catalog_service
    service = state.detail_projection_service
    search = state.search_service
    repo = catalog.repository
    build = catalog.build_id
    reader = EntryDetailService(service)
    facade = getattr(state, "knowledge_facade", None)
    flags = getattr(state, "enemy_status_flags", None)
    if (facade is None or getattr(catalog, "_closed", False)
            or reader.build_id != build or reader.profile != "local-full" or reader.is_public_profile
            or build != state.detail_diagnostics.get("build_id")):
        raise HTTPException(503, "抗性资料暂不可用", headers=_PRIVATE)
    response.headers.update(_PRIVATE)
    rows: list[BossResistanceRow] = []
    # Keep character-owned boss phases. A per-article detail lookup would also
    # fetch biographies, quests, drops and other unrelated chapters.
    articles = [article for article, kinds in catalog.article_types.items()
                if member_type in kinds and catalog.article_for_member(article) == article]
    entities = repo.get_entities_many(key for article in articles for key in (article, *catalog.member_ids.get(article, ())))
    for article in articles:
        entry = entities.get(article)
        name = catalog.article_names.get(article)
        if (not name or not name.strip() or not entry or entry.get("entity_id") != article
                or entry.get("build_id") != build or entry.get("entity_type") not in ("boss", "creature", "character")
                or not (entry.get("name_zh") or entry.get("name_en"))):
            continue
        section = reader._enemy_section(EntryDetailRequest(
            entity_id=article, game_version=DETAIL_GAME_VERSION, context="pve", include=("enemy",),
        ))
        if not section.data or not any(s._local_encounter for s in section.data.stats):
            continue
        section = attach_enemy_section(section, article, catalog, status_flags=flags, entities=entities)
        for stat in section.data.stats:
            encounter = stat.encounter
            if (encounter and encounter.member_type == member_type
                    and (member_type == "boss" or encounter.basis == "healthbar")
                    and encounter.game_version == DETAIL_GAME_VERSION):
                rows.append(BossResistanceRow(entry_id=article, name=name, stat=stat))
    if (state.catalog_service is not catalog or state.knowledge_facade is not facade
            or state.detail_projection_service is not service or state.search_service is not search
            or catalog.repository is not repo or catalog.build_id != build
            or getattr(state, "enemy_status_flags", None) is not flags
            or not getattr(state, "detail_enabled", False) or getattr(catalog, "_closed", False)
            or catalog.build_id != state.detail_diagnostics.get("build_id")
            or public_read(request) or not _approved_game(request.app, request, dataset_id="eldenring")):
        raise HTTPException(503, "抗性资料暂不可用", headers=_PRIVATE)
    return BossResistances(build_id=build, rows=tuple(rows))
