"""Content and stat visibility shared by search and index projections."""
from __future__ import annotations

from typing import Literal


ContentScope = Literal["all", "base", "dlc"]
StatContext = Literal["any", "default_pve", "shared", "pve", "pvp"]


def content_scope_allows(is_dlc: bool | int | None, scope: ContentScope) -> bool:
    if scope == "all" or is_dlc is None:
        return scope == "all" or is_dlc is not None
    return bool(is_dlc) == (scope == "dlc")


def allowed_stat_contexts(context: StatContext) -> frozenset[str]:
    if context in {"any", "default_pve"}:
        return frozenset({"shared", "pve"})
    return frozenset({context})
