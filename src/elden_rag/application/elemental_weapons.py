"""Intrinsic elemental attack on visible, standalone vanilla weapons at a chosen reinforcement level."""
from __future__ import annotations

from collections import Counter
from collections.abc import Mapping
import re
from typing import Literal, get_args

from pydantic import Field, StrictFloat, StrictInt

from elden_rag.application.catalog import CatalogService
from elden_rag.application.weapon_effects import UnknownWeaponEntry, _can_read, _local_text, _visible
from elden_rag.application.weapon_matrix import _number
from elden_rag.domain.p0 import StrictModel
from elden_rag.storage.detail_repository import DetailReadOnlyRepository
from elden_rag.storage.map_routes import _local_record
from elden_rag.storage.weapon_effects import _REVISIONS
from elden_rag.storage.weapon_matrix import AFFINITIES, MatrixPoint, MatrixSources, read_matrix_sources, vanilla_matrix_version

ElementField = Literal["magic", "fire", "lightning", "holy"]
ElementLevel = StrictInt | Literal["max"]
_ATTRIBUTES = ("strength", "dexterity", "intelligence", "faith", "arcane")
_WEAPON_ID = r"^er:weapon:[1-9][0-9]{0,9}$"


class ElementalWeapon(StrictModel):
    entity_id: str = Field(pattern=_WEAPON_ID)
    name_zh: str = Field(min_length=1)
    affinity: str
    upgrade_level: StrictInt = Field(ge=0, le=25)
    attack: StrictInt | StrictFloat = Field(gt=0)
    requirements: dict[str, StrictInt] | None
    weight: StrictFloat | None = Field(default=None, ge=0)
    weapon_type: StrictInt | None = Field(default=None, gt=0)


class ElementalWeapons(StrictModel):
    dataset_id: Literal["eldenring"] = "eldenring"
    build_id: str
    game_version: Literal["1.17.1"] = "1.17.1"
    field: ElementField
    level: ElementLevel
    items: tuple[ElementalWeapon, ...]


def _standalone(catalog: CatalogService, member: str) -> bool:
    return (isinstance(member, str) and re.fullmatch(_WEAPON_ID, member) is not None
            and catalog.member_ids.get(member) == (member,) and _visible(catalog, member, "weapon"))


def _attack(point: MatrixPoint, member: str, field: ElementField) -> int | float | None:
    row = point.values
    if (point.member_id != member or point.state != "recorded" or point.affinity not in AFFINITIES
            or type(point.level) is not int or not 0 <= point.level <= 25 or not _local_record(row)
            or row.get("unknown", False) is not False or row.get("entity_id", member) != member
            or row.get("affinity") != point.affinity or row.get("upgrade_level") != point.level
            or row.get("member_id", member) != member or row.get("equipment_type", "weapon") != "weapon"
            or row.get("detail_kind", "weapon") != "weapon" or row.get("context", "shared") != "shared"
            or not point.sources or any(_REVISIONS.get(table) != revision for table, _, revision in point.sources)):
        return None
    omitted = row.get("not_applicable_fields", ())
    if (not isinstance(omitted, (list, tuple)) or not all(isinstance(key, str) for key in omitted)
            or {"affinity", "upgrade_level", "attack_power", f"attack_power.{field}"}.intersection(omitted)):
        return None
    attacks = row.get("attack_power")
    value = attacks.get(field) if isinstance(attacks, Mapping) else None
    return value if _number(value) is not None else None


def _requirements(point: MatrixPoint) -> dict[str, int] | None:
    row = point.values
    omitted = row.get("not_applicable_fields", ())
    values = row.get("requirements")
    if "requirements" in omitted or not isinstance(values, Mapping):
        return None
    result: dict[str, int] = {}
    for key in _ATTRIBUTES:
        value = _number(values.get(key))
        if (f"requirements.{key}" in omitted or value is None or not value.is_integer()
                or value > 99):
            return None
        result[key] = int(value)
    return result


def _maximum(matrix: MatrixSources, member: str, field: ElementField) -> int | None:
    if matrix.partial or not matrix.points:
        return None
    # A missing tier must never turn the last available row into a fully upgraded weapon.
    tracks: dict[str, set[int]] = {}
    for point in matrix.points:
        if _attack(point, member, field) is None:
            return None
        levels = tracks.setdefault(point.affinity, set())
        if point.level in levels:
            return None
        levels.add(point.level)
    top = max(tracks.get("standard", ()), default=-1)
    if top not in (10, 25) or any(levels != set(range(top + 1)) for levels in tracks.values()):
        return None
    return top


def read_elemental_weapons(
    catalog: CatalogService, repository: DetailReadOnlyRepository, *,
    dataset_id: str, field: ElementField, permitted: bool, level: ElementLevel = 0,
) -> ElementalWeapons:
    if (permitted is not True or not _can_read(catalog, repository, dataset_id, permitted)
            or (level != "max" and (type(level) is not int or not 0 <= level <= 25))
            or vanilla_matrix_version(repository) != "1.17.1" or field not in get_args(ElementField)):
        raise UnknownWeaponEntry
    build = repository.build_id
    members = tuple(key for key in catalog.article_types if _standalone(catalog, key))
    entities = repository.get_entities_many(members)
    types = repository.shared_weapon_types(members, "1.17.1")
    items: list[ElementalWeapon] = []
    for member in members:
        entity = entities.get(member)
        if (not entity or not _local_text(entity, member, "weapon", build)
                or entity.get("availability", "available") not in ("available", "partial")
                or entity.get("unknown", False) is not False
                or entity.get("subcategory") in ("arrow", "bolt", "ammo", "shield")
                or entity.get("name_zh") != catalog.article_names.get(member)):
            continue
        # The matrix detects conflicting axes within one article. Different
        # weapons may legitimately have the same affinity and level.
        matrix = read_matrix_sources(repository, (member,))
        if matrix is None or matrix.game_version != "1.17.1":
            continue
        selected = _maximum(matrix, member, field) if level == "max" else level
        if selected is None:
            continue
        counts = Counter(point.affinity for point in matrix.points if point.level == selected)
        for point in matrix.points:
            if point.level != selected or counts[point.affinity] != 1:
                continue
            attack = _attack(point, member, field)
            if attack is not None and attack > 0:
                weight = None if "weight" in point.values.get("not_applicable_fields", ()) else _number(
                    point.values.get("weight")
                )
                items.append(ElementalWeapon(
                    entity_id=member, name_zh=entity["name_zh"], affinity=point.affinity, attack=attack,
                    upgrade_level=selected, requirements=_requirements(point),
                    weight=weight, weapon_type=types.get(member),
                ))

    if (catalog.build_id != build or catalog.repository is not repository or repository.build_id != build
            or any(not _standalone(catalog, item.entity_id) or catalog.article_names[item.entity_id] != item.name_zh
                   for item in items)):
        raise RuntimeError("weapon catalogue changed")
    items.sort(key=lambda item: (-item.attack, item.entity_id, AFFINITIES.index(item.affinity)))
    return ElementalWeapons(build_id=build, field=field, level=level, items=tuple(items))
