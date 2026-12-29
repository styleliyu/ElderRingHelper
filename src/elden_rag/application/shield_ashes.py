"""Same-build Ash of War choices for shields with a verified replacement slot."""
from __future__ import annotations

from typing import Literal

from elden_rag.application.catalog import CatalogService
from elden_rag.application.weapon_effects import (
    AshOption, UnknownWeaponEntry, _ash_options, _ash_skill_text, _can_read, _local_text, _visible,
)
from elden_rag.domain.p0 import StrictModel
from elden_rag.storage.detail_repository import DetailReadOnlyRepository
from elden_rag.storage.shield_ashes import ShieldAshReader


class ShieldAshes(StrictModel):
    dataset_id: Literal["eldenring"] = "eldenring"
    build_id: str
    entity_id: str
    game_version: Literal["1.17.1"] = "1.17.1"
    context: Literal["shared"] = "shared"
    affinity: str
    upgrade_level: int
    source_revision: str | None = None
    skill_id: str | None = None
    ashes: tuple[AshOption, ...] | None = None


def read_shield_ashes(
    catalog: CatalogService, repository: DetailReadOnlyRepository, reader: ShieldAshReader,
    *, entity_id: str, affinity: str, level: int, dataset_id: str, permitted: bool,
) -> ShieldAshes:
    if (not _can_read(catalog, repository, dataset_id, permitted) or permitted is not True
            or not _visible(catalog, entity_id, "shield") or catalog.member_ids.get(entity_id) != (entity_id,)
            or not _local_text(repository.get_entity(entity_id), entity_id, "shield", repository.build_id)):
        raise UnknownWeaponEntry(entity_id)
    result = ShieldAshes(build_id=repository.build_id, entity_id=entity_id, affinity=affinity, upgrade_level=level)
    point = reader.read_shield(repository, entity_id, affinity, level)
    if point is None:
        return result
    active = f"er:skill:{point.skill_id}"
    if not _ash_skill_text(repository.get_entity(active), active, repository.build_id):
        return result
    ashes = _ash_options(catalog, repository, reader, point)
    if ashes is None or len({item.skill_id for item in ashes}) != len(ashes):
        return result
    return result.model_copy(update={"source_revision": point.revision, "skill_id": active, "ashes": ashes})
