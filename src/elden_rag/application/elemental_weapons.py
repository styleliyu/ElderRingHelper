"""Intrinsic elemental attack on visible, standalone vanilla weapons at a chosen reinforcement level."""
from __future__ import annotations

from collections import defaultdict
from collections.abc import Mapping
from concurrent.futures import Future
from dataclasses import dataclass, field
import math
from threading import Lock
from types import MappingProxyType
from typing import Literal, get_args
from weakref import WeakKeyDictionary

from pydantic import Field, StrictFloat, StrictInt

from elden_rag.application.catalog import CatalogService
from elden_rag.application.weapon_effects import (
    UnknownWeaponEntry, _can_read, _local_text, _standalone as _standalone, _standalone_weapons, _WEAPON_ID,
)
from elden_rag.application.weapon_matrix import _number
from elden_rag.domain.p0 import StrictModel
from elden_rag.storage import weapon_effects
from elden_rag.storage.detail_repository import DetailReadOnlyRepository
from elden_rag.storage.weapon_effects import weapon_source_stamp
from elden_rag.storage.weapon_matrix import (
    AFFINITIES, WeaponAttackRows, iter_weapon_attacks,
)

ElementField = Literal["magic", "fire", "lightning", "holy"]
ElementLevel = StrictInt | Literal["max"]
_ATTRIBUTES = ("strength", "dexterity", "intelligence", "faith", "arcane")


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


@dataclass(frozen=True, slots=True)
class _Hit:
    member: str
    affinity: str
    level: int
    attack: int | float
    requirements: tuple[int, ...] | None
    weight: float | None
    weapon_type: int | None


_Index = Mapping[tuple[ElementField, ElementLevel], tuple[_Hit, ...]]
_FIELDS = get_args(ElementField)
_ATTACK_FIELDS = tuple((key, f"attack_power.{key}") for key in _FIELDS)
_REQUIRED_FIELDS = tuple((key, f"requirements.{key}") for key in _ATTRIBUTES)


@dataclass(slots=True)
class _Slot:
    key: tuple
    projection: Future[_Index] = field(default_factory=Future)


# The value contains only immutable numbers and IDs. In particular it must not
# own the repository, the catalogue, names, responses, or their mutable dicts.
_SLOTS: WeakKeyDictionary[DetailReadOnlyRepository, _Slot] = WeakKeyDictionary()
_ENTITY_LOCKS: WeakKeyDictionary[DetailReadOnlyRepository, Lock] = WeakKeyDictionary()
_SLOTS_LOCK = Lock()


def _requirements(row: Mapping) -> tuple[int, ...] | None:
    omitted = row.get("not_applicable_fields", ())
    values = row.get("requirements")
    if "requirements" in omitted or not isinstance(values, Mapping):
        return None
    result = []
    for key, path in _REQUIRED_FIELDS:
        value = values.get(key)
        if (path in omitted or type(value) not in (int, float) or not 0 <= value <= 99
                or (type(value) is float and not value.is_integer())):
            return None
        result.append(int(value))
    return tuple(result)


def _index_member(
    index: dict[tuple[ElementField, ElementLevel], list[_Hit]], matrix: WeaponAttackRows,
) -> bool:
    # The storage reader already verified every coordinate, owner, context,
    # permission and reinforcement series. Missing measurements invalidate max
    # for just that element, including when the missing row would not be a hit.
    complete = set(_FIELDS)
    maxima = []
    reusable = matrix.reusable and matrix.weapon_type is not None
    for row in matrix.rows:
        omitted = row.get("not_applicable_fields", ())
        attacks = row.get("attack_power")
        if not isinstance(attacks, Mapping) or "attack_power" in omitted:
            complete.clear()
            continue
        for element, path in _ATTACK_FIELDS:
            value = attacks.get(element)
            valid = value >= 0 and math.isfinite(value) if type(value) is float else _number(value) is not None
            if not valid or path in omitted:
                complete.discard(element)
                continue
            if value == 0:
                continue
            weight = None if "weight" in omitted else _number(row.get("weight"))
            requirements = _requirements(row)
            reusable &= weight is not None and requirements is not None
            hit = _Hit(matrix.member, row["affinity"], row["upgrade_level"], value, requirements, weight,
                       matrix.weapon_type)
            index[element, hit.level].append(hit)
            if hit.level == matrix.maximum:
                maxima.append((element, hit))
    for element, hit in maxima:
        if element in complete:
            index[element, "max"].append(hit)
    return reusable and len(complete) == len(_FIELDS)


def _build_index(repository: DetailReadOnlyRepository, members: tuple[str, ...]) -> tuple[_Index, bool]:
    index: dict[tuple[ElementField, ElementLevel], list[_Hit]] = defaultdict(list)
    covered = set()
    for matrix in iter_weapon_attacks(repository, members, weapon_effects._REVISIONS):
        if _index_member(index, matrix):
            covered.add(matrix.member)
    projection = MappingProxyType({key: tuple(hits) for key, hits in index.items()})
    return projection, bool(members) and len(covered) == len(members)


def _projection(repository: DetailReadOnlyRepository, members: tuple[str, ...], stamp: tuple) -> _Index:
    # Share a single in-flight pass even for incomplete evidence. Only a
    # complete, unchanged pass can survive for the next request.
    key = stamp, members
    with _SLOTS_LOCK:
        slot = _SLOTS.get(repository)
        if slot is None or slot.key != key:
            slot = _SLOTS[repository] = _Slot(key)
            owner = True
        else:
            owner = False
    if owner:
        keep = False
        try:
            index, complete = _build_index(repository, members)
            if weapon_source_stamp(repository) != stamp:
                raise RuntimeError("weapon source changed during read")
            slot.projection.set_result(index)
            keep = complete
        except BaseException as exc:
            slot.projection.set_exception(exc)
            raise
        finally:
            if not keep:
                with _SLOTS_LOCK:
                    if _SLOTS.get(repository) is slot:
                        del _SLOTS[repository]
    index = slot.projection.result()
    if weapon_source_stamp(repository) != stamp:
        raise RuntimeError("weapon source changed while waiting")
    return index


def read_elemental_weapons(
    catalog: CatalogService, repository: DetailReadOnlyRepository, *,
    dataset_id: str, field: ElementField, permitted: bool, level: ElementLevel = 0,
) -> ElementalWeapons:
    if (not _can_read(catalog, repository, dataset_id, permitted)
            or (level != "max" and (type(level) is not int or not 0 <= level <= 25))
            or field not in _FIELDS):
        raise UnknownWeaponEntry
    stamp = weapon_source_stamp(repository)
    build = repository.build_id
    members = _standalone_weapons(catalog)
    # Vanilla readers share one SQLite connection. Interleaving fetchall()
    # across four callers costs more than four serial, freshly authorised reads.
    with _SLOTS_LOCK:
        read_lock = _ENTITY_LOCKS.setdefault(repository, Lock())
    with read_lock:
        entities = repository.get_entities_many(members)

    def approved_name(member: str) -> str | None:
        entity = entities.get(member)
        if (not entity or not _local_text(entity, member, "weapon", build)
                or entity.get("name_zh") != catalog.article_names.get(member)):
            return None
        return entity["name_zh"]

    names = {member: name for member in members if (name := approved_name(member)) is not None}
    index = _projection(repository, tuple(names), stamp)
    items = [
        ElementalWeapon(
            entity_id=hit.member, name_zh=names[hit.member], affinity=hit.affinity, attack=hit.attack,
            upgrade_level=hit.level, weight=hit.weight, weapon_type=hit.weapon_type,
            requirements=dict(zip(_ATTRIBUTES, hit.requirements, strict=True)) if hit.requirements is not None else None,
        )
        for hit in index.get((field, level), ())
    ]
    items.sort(key=lambda item: (-item.attack, item.entity_id, AFFINITIES.index(item.affinity)))
    result = ElementalWeapons(build_id=build, field=field, level=level, items=tuple(items))
    if (catalog.build_id != build or catalog.repository is not repository or repository.build_id != build
            or getattr(catalog, "_closed", False) or _standalone_weapons(catalog) != members
            or any(approved_name(member) != names.get(member) for member in members)
            or weapon_source_stamp(repository) != stamp):
        raise RuntimeError("weapon catalogue changed")
    return result
