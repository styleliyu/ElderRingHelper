"""Same-level vanilla weapon parameters and conditions, bound by matrix fact ID."""
from __future__ import annotations

from collections import Counter
import re
from typing import Literal

from pydantic import Field

from elden_rag.application.catalog import CatalogService
from elden_rag.application.weapon_effects import (
    AshOption, UnknownWeaponEntry, WeaponEffects, _can_read, _conditions, _ENCHANTMENTS, _listed_text,
    _OptionEvidence, _visible,
)
from elden_rag.application.weapon_matrix import WeaponMatrix, WeaponMatrixRow, _project_matrix
from elden_rag.domain.detail_mechanics import DETAIL_GAME_VERSION
from elden_rag.domain.p0 import StrictModel
from elden_rag.storage.detail_repository import DetailReadOnlyRepository
from elden_rag.storage.weapon_correction import AttackScaling
from elden_rag.storage.weapon_effects import WeaponEffectReader, weapon_source_stamp
from elden_rag.storage.weapon_matrix import AFFINITIES, vanilla_matrix_version

_FACT_ID = r"^matrix:[a-f0-9]{64}$"
_REVISION = r"^sha256:[a-f0-9]{64}$"


class AffinityOption(StrictModel):
    fact_id: str = Field(pattern=_FACT_ID)
    affinity: str
    source_revision: str = Field(pattern=_REVISION)
    attack_scaling: AttackScaling | None
    can_enchant: bool
    two_hand_eligible: Literal[True] | None = Field(default=None, exclude_if=lambda value: value is None)
    ashes: tuple[AshOption, ...] | None
    media: tuple[str, ...]


class AffinityOptions(StrictModel):
    matrix: WeaponMatrix
    options: tuple[AffinityOption, ...]


def _option(
    matrix: WeaponMatrix, row: WeaponMatrixRow, effects: WeaponEffects, revision: str,
) -> AffinityOption | None:
    conditions = effects.conditions
    if (not row.fact_id or not re.fullmatch(_FACT_ID, row.fact_id)
            or effects.availability != "available" or conditions is None
            or effects.dataset_id != matrix.dataset_id or effects.build_id != matrix.build_id
            or effects.entity_id != matrix.entity_id or conditions.member_id != row.member_id
            or effects.game_version != matrix.game_version or effects.context != matrix.context
            or effects.affinity != row.affinity or effects.upgrade_level != row.upgrade_level
            or conditions.source_revision != revision or not re.fullmatch(_REVISION, revision)):
        return None
    # Other links describe talismans and combat rules. A medium must be both reviewed
    # and present on this coordinate, including any hand restrictions applied by the reader.
    media = tuple(dict.fromkeys(
        link.id for link in conditions.links if conditions.can_enchant and link.id in _ENCHANTMENTS
    ))
    return AffinityOption(
        fact_id=row.fact_id, affinity=row.affinity, source_revision=conditions.source_revision,
        can_enchant=conditions.can_enchant, two_hand_eligible=conditions.two_hand_eligible,
        attack_scaling=conditions.attack_scaling, ashes=conditions.ashes, media=media,
    )


def read_affinity_options(
    catalog: CatalogService, repository: DetailReadOnlyRepository, reader: WeaponEffectReader, *,
    dataset_id: str, entity_id: str, level: int, permitted: bool,
) -> AffinityOptions:
    if (permitted is not True or not _can_read(catalog, repository, dataset_id, permitted)
            or vanilla_matrix_version(repository) != DETAIL_GAME_VERSION
            or type(level) is not int or not 0 <= level <= 25
            or not re.fullmatch(r"er:weapon:[1-9][0-9]{0,9}", entity_id)
            or not _visible(catalog, entity_id, "weapon")):
        raise UnknownWeaponEntry
    members = tuple(catalog.member_ids.get(entity_id, ()))
    if (entity_id not in members or len(set(members)) != len(members)
            or any(catalog.article_for_member(member) != entity_id for member in members)):
        raise UnknownWeaponEntry
    stamp = weapon_source_stamp(repository)
    evidence = _OptionEvidence()
    weapon = evidence.entities(repository, (entity_id,)).get(entity_id)
    if not _listed_text(catalog, weapon, entity_id, "weapon", repository.build_id):
        raise UnknownWeaponEntry

    group = reader.read_level(repository, members, level=level)
    if group is None:
        raise UnknownWeaponEntry
    sources, points = group
    matrix = _project_matrix(WeaponMatrix(
        dataset_id=dataset_id, entity_id=entity_id, build_id=repository.build_id,
        availability="no_data", equipment_type="weapon",
    ), sources)
    if (matrix.dataset_id != dataset_id or matrix.entity_id != entity_id or matrix.build_id != repository.build_id
            or matrix.equipment_type != "weapon" or matrix.context != "shared"
            or matrix.game_version != DETAIL_GAME_VERSION or matrix.availability not in ("available", "partial")):
        raise UnknownWeaponEntry

    # Count conflicts before filtering by member or applicability.
    counts = Counter(row.affinity for row in matrix.rows if row.upgrade_level == level)
    facts = Counter(row.fact_id for row in matrix.rows if row.fact_id)
    rows: list[WeaponMatrixRow] = []
    options: list[AffinityOption] = []
    for row in matrix.rows:
        if (type(row) is not WeaponMatrixRow or row.upgrade_level != level or level not in matrix.upgrade_levels
                or row.member_id != entity_id or row.applicability != "recorded"
                or row.affinity not in AFFINITIES or row.affinity not in matrix.affinities
                or counts[row.affinity] != 1 or not row.fact_id or facts[row.fact_id] != 1):
            continue
        point = points.get(row.affinity)
        if point is None or not point.matches(entity_id, row.affinity, level, reader.weapon_revision):
            continue
        effects = WeaponEffects(
            dataset_id=dataset_id, entity_id=entity_id, build_id=matrix.build_id, affinity=row.affinity,
            upgrade_level=level, game_version=DETAIL_GAME_VERSION, availability="available",
            conditions=_conditions(catalog, repository, reader, point, evidence=evidence),
        )
        option = _option(matrix, row, effects, reader.weapon_revision)
        if option is not None:
            rows.append(row)
            options.append(option)

    if weapon_source_stamp(repository) != stamp:
        raise RuntimeError("weapon source changed during comparison")
    media = {key for option in options for key in option.media}
    ashes = {(item.id, item.skill_id): item for option in options for item in option.ashes or ()}
    if (not _can_read(catalog, repository, dataset_id, permitted)
            or not _listed_text(catalog, weapon, entity_id, "weapon", matrix.build_id)
            or any(not _listed_text(catalog, evidence.rows.get(key), key, _ENCHANTMENTS[key][0], matrix.build_id)
                   for key in media)
            or any(not evidence.ash_current(catalog, item, matrix.build_id) for item in ashes.values())
            or catalog.member_ids.get(entity_id) != members
            or any(catalog.article_for_member(member) != entity_id for member in members)):
        raise UnknownWeaponEntry
    availability = matrix.availability
    if not rows:
        availability = "no_data"
    elif len(rows) != len(matrix.affinities) or len(rows) != len(counts):
        availability = "partial"
    selected = matrix.model_copy(update={
        "availability": availability, "upgrade_levels": (level,) if rows else (),
        "affinities": tuple(row.affinity for row in rows), "rows": tuple(rows),
    })
    return AffinityOptions(matrix=selected, options=tuple(options))
