"""Backend-independent search results and read-only vector query contract."""
from __future__ import annotations

from collections.abc import Mapping
from dataclasses import dataclass
import math
from typing import Any, Protocol


@dataclass(frozen=True, slots=True)
class VectorHit:
    """One scored point with the payload needed to retrieve linked entities."""

    point_id: str
    score: float
    payload: Mapping[str, Any]

    def __post_init__(self) -> None:
        if not self.point_id:
            raise ValueError("vector hit point_id must not be empty")
        if not math.isfinite(float(self.score)):
            raise ValueError("vector hit score must be finite")
        if not isinstance(self.payload, Mapping):
            raise TypeError("vector hit payload must be a mapping")
        object.__setattr__(self, "score", float(self.score))
        object.__setattr__(self, "payload", dict(self.payload))

    @property
    def chunk_id(self) -> str:
        return str(self.payload.get("chunk_id") or "")

    @property
    def evidence_id(self) -> str:
        return str(self.payload.get("evidence_id") or "")


class VectorQueryStore(Protocol):
    @property
    def build_id(self) -> str: ...

    @property
    def manifest(self) -> Mapping[str, Any]: ...

    @property
    def collection_name(self) -> str: ...

    @property
    def manifest_path(self) -> object: ...

    def close(self) -> None: ...

    def search(
        self,
        query_vector: Any,
        *,
        limit: int,
        entity_types: tuple[str, ...],
        content_scope: str,
        stat_context: str,
        public_only: bool,
        allowed_entity_ids: frozenset[str] | None = None,
    ) -> tuple[VectorHit, ...]:
        """Return deterministic vector hits after payload filtering."""
