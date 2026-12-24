"""Bounded random exploration of the active, readable entity catalogue."""

from collections.abc import Callable
from secrets import choice
import sqlite3
from typing import Any, Literal

from pydantic import BaseModel, ConfigDict, Field

from elden_rag.domain.p0 import EntityType
from elden_rag.storage import RepositoryVersionError


class RandomEntryRequest(BaseModel):
    model_config = ConfigDict(extra="forbid")

    entity_type: EntityType | None = None
    scope: Literal["all", "base", "dlc"] = "all"
    exclude_entity_id: str | None = Field(default=None, min_length=1, max_length=256)


class RandomEntryResponse(BaseModel):
    status: Literal["found", "empty"]
    entity_id: str | None
    build_id: str
    requested_scope: Literal["all", "base", "dlc"] | None = None
    effective_scope: Literal["all", "base", "dlc"] | None = None
    scope_adjusted: bool = False
    scope_adjusted_reason: str | None = None


class RandomEntryService:
    def __init__(
        self,
        repository: Any,
        *,
        public_only: bool = False,
        choose: Callable[[tuple[str, ...]], str] = choice,
    ) -> None:
        self.repository = repository
        self.public_only = public_only
        self.choose = choose

    def select(self, request: RandomEntryRequest) -> RandomEntryResponse:
        build_id = self.repository.build_id
        try:
            candidates = self.repository.random_entry_candidates(
                entity_type=request.entity_type,
                scope=request.scope,
                exclude_entity_id=request.exclude_entity_id,
                public_only=self.public_only,
            )
            selected = self.choose(candidates) if candidates else None
            # One selection and one check, never retry against a different build.
            if selected is not None and self.repository.get_entity(selected) is None:
                raise RepositoryVersionError("random entry is no longer available; retry")
        except sqlite3.Error:
            raise RepositoryVersionError("random entry catalogue is unavailable; retry") from None
        if self.repository.build_id != build_id:
            raise RepositoryVersionError("random entry build changed; retry")
        return RandomEntryResponse(
            status="found" if selected else "empty",
            entity_id=selected,
            build_id=build_id,
        )
