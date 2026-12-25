"""Group ranked icons within a single, version-bound player catalogue."""
from __future__ import annotations

from collections.abc import Iterable, Set
from dataclasses import dataclass
from typing import Annotated

from pydantic import Field

from .dataset import Digest, Key
from .p0 import StrictModel


class VisualBuild(StrictModel):
    dataset_id: Annotated[str, Field(pattern=r"^[a-z][a-z0-9-]{0,47}$")]
    rag_build_id: Key
    detail_build_id: Key
    image_manifest_sha256: Digest
    mapping_manifest_sha256: Digest | None = None


class IconBinding(StrictModel):
    build: VisualBuild
    asset_sha256: Digest
    entity_id: Key
    entity_type: Key
    variant: Key | None = None


class IconHit(StrictModel):
    build: VisualBuild
    asset_sha256: Digest
    matched_entity_id: Key | None = None


@dataclass(frozen=True, slots=True)
class IconGroup:
    asset_sha256: str
    entries: tuple[IconBinding, ...]


class IconCatalog:
    """Only verified bindings from the selected release may expand a hit."""

    def __init__(self, build: VisualBuild, bindings: Iterable[IconBinding]) -> None:
        self._build = build
        self._by_asset: dict[str, dict[str, IconBinding]] = {}
        types: dict[str, str] = {}
        for binding in bindings:
            if binding.build != build:
                raise ValueError("image binding belongs to a different release")
            entity = binding.entity_id
            if types.setdefault(entity, binding.entity_type) != binding.entity_type:
                raise ValueError("inconsistent catalogue category")
            entries = self._by_asset.setdefault(binding.asset_sha256, {})
            if entity not in entries or binding.variant is None:
                entries[entity] = binding

    def group_hits(
        self,
        hits: Iterable[IconHit],
        *,
        limit: int,
        entity_types: Set[str] | None = None,
        allowed_ids: Set[str] | None = None,
    ) -> tuple[IconGroup, ...]:
        """Keep rank order. An empty eligibility set means no visible entries."""
        if limit < 1:
            raise ValueError("limit must be positive")
        groups: list[IconGroup] = []
        seen: set[str] = set()
        for hit in hits:
            if hit.build != self._build or hit.asset_sha256 in seen:
                continue
            bound = self._by_asset.get(hit.asset_sha256)
            if not bound:
                continue
            visible = [
                binding for binding in bound.values()
                if (entity_types is None or binding.entity_type in entity_types)
                and (allowed_ids is None or binding.entity_id in allowed_ids)
            ]
            if not visible:
                continue
            if hit.matched_entity_id is not None:
                # A name match on a hidden entry cannot lend its rank to a sibling.
                matched = bound.get(hit.matched_entity_id)
                if matched is None or matched not in visible:
                    continue
                visible.remove(matched)
                visible.insert(0, matched)
            groups.append(IconGroup(hit.asset_sha256, tuple(visible)))
            seen.add(hit.asset_sha256)
            if len(groups) == limit:
                break
        return tuple(groups)
