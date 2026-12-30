"""Same-build Ash of War choices for shields with a verified replacement slot."""
from __future__ import annotations

import re
from typing import Literal

from elden_rag.application.catalog import CatalogService
from elden_rag.application.weapon_effects import (
    AshOption, UnknownWeaponEntry, _WEAPON_ID, _ash_options, _ash_skill_text, _can_read, _listed_text,
    _visible, _visible_skill_member,
)
from elden_rag.domain.p0 import StrictModel
from elden_rag.storage.detail_repository import DetailReadOnlyRepository
from elden_rag.storage.shield_ashes import ShieldAshReader
from elden_rag.storage.weapon_matrix import AFFINITIES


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
    if (not _can_read(catalog, repository, dataset_id, permitted)
            or type(level) is not int or not 0 <= level <= 25 or affinity not in AFFINITIES
            or not isinstance(entity_id, str) or not re.fullmatch(_WEAPON_ID, entity_id)
            or not _visible(catalog, entity_id, "shield") or catalog.member_ids.get(entity_id) != (entity_id,)):
        raise UnknownWeaponEntry(entity_id)
    build = repository.build_id
    name = catalog.article_names[entity_id]
    shield = repository.get_entity(entity_id)

    def shield_current() -> bool:
        return (_can_read(catalog, repository, dataset_id, permitted) and repository.build_id == build
                and catalog.member_ids.get(entity_id) == (entity_id,)
                and catalog.article_names.get(entity_id) == name
                and _listed_text(catalog, shield, entity_id, "shield", build))

    if not shield_current():
        raise UnknownWeaponEntry(entity_id)
    result = ShieldAshes(build_id=build, entity_id=entity_id, affinity=affinity, upgrade_level=level)
    revision = reader.weapon_revision
    point = reader.read_shield(repository, entity_id, affinity, level)
    if (point is None or not point.matches(entity_id, affinity, level, revision)
            or reader.weapon_revision != revision or not shield_current()):
        return result
    active = f"er:skill:{point.skill_id}"
    article = catalog.article_for_member(active)
    if not article or not _visible_skill_member(catalog, active):
        return result
    title = catalog.article_names[article]
    skill = repository.get_entity(active)

    def skill_current() -> bool:
        # A grouped skill can have a different member name. Preserve that exact
        # member and its original article instead of comparing their titles.
        return (skill is not None and catalog.article_for_member(active) == article
                and catalog.article_names.get(article) == title and _ash_skill_text(skill, active, build)
                and (article != active or skill.get("name_zh", title) == title))

    if not skill_current() or not shield_current():
        return result
    ashes = _ash_options(catalog, repository, reader, point)
    # The binding and candidate reads may invalidate either held source.
    if (ashes is None or len({item.skill_id for item in ashes}) != len(ashes)
            or reader.weapon_revision != revision or not shield_current() or not skill_current()):
        return result
    return result.model_copy(update={"source_revision": point.revision, "skill_id": active, "ashes": ashes})
