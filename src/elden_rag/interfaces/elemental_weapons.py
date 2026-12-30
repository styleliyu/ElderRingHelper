"""Local-only elemental weapon lookup on the active vanilla release."""
from __future__ import annotations

import re
import sqlite3

from fastapi import FastAPI, HTTPException, Request, Response

from elden_rag.application.elemental_weapons import ElementField, ElementalWeapons, read_elemental_weapons
from elden_rag.application.weapon_effects import UnknownWeaponEntry
from elden_rag.interfaces.weapon_matrix import weapon_snapshot
from elden_rag.storage.weapon_effects import _approved

_UNAVAILABLE = "属性武器资料暂不可用"
_HIDDEN = "当前资料库没有这项内容"


def _snapshot(request: Request, response: Response) -> tuple:
    snapshot = weapon_snapshot(request, response, unavailable=_UNAVAILABLE)
    if not _approved(snapshot[1]):
        raise HTTPException(503, _UNAVAILABLE)
    return snapshot


def install_elemental_weapons(app: FastAPI) -> None:
    @app.get("/v1/elemental-weapons", response_model=ElementalWeapons)
    def elemental_weapons(
        request: Request, response: Response, field: ElementField, level: str = "0",
    ) -> ElementalWeapons:
        response.headers["Cache-Control"] = "private, no-store"
        params = request.query_params
        if (set(params) - {"field", "level"} or len(params.multi_items()) != len(params)
                or not re.fullmatch(r"max|[0-9]|1[0-9]|2[0-5]", level)):
            raise HTTPException(422, "无效的攻击属性或强化等级")
        try:
            snapshot = _snapshot(request, response)
            catalog, repository, *_ = snapshot
            result = read_elemental_weapons(
                catalog, repository, dataset_id="eldenring", field=field, permitted=True,
                level="max" if level == "max" else int(level),
            )
            if snapshot != _snapshot(request, response) or result.build_id != snapshot[3]:
                raise HTTPException(503, _UNAVAILABLE)
            return result
        except UnknownWeaponEntry as exc:
            raise HTTPException(404, _HIDDEN) from exc
        except (AttributeError, LookupError, OSError, RuntimeError, TypeError, ValueError, sqlite3.Error) as exc:
            raise HTTPException(503, _UNAVAILABLE) from exc
