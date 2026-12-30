"""Local vanilla smithing materials and smith fees for a selected upgrade interval."""
from __future__ import annotations

from collections import Counter
from typing import Literal

from elden_rag.application.catalog import CatalogService
from elden_rag.application.weapon_effects import UnknownWeaponEntry, _can_read, _listed_text, _visible
from elden_rag.domain.p0 import StrictModel
from elden_rag.storage.detail_repository import DetailReadOnlyRepository
from elden_rag.storage.weapon_matrix import AFFINITIES, vanilla_matrix_version
from elden_rag.storage.weapon_smithing import WeaponSmithingReader


class SmithingMaterial(StrictModel):
    id: str
    name: str
    quantity: int


class SmithingStep(StrictModel):
    level: int
    material_id: str
    quantity: int
    runes: int | None


class WeaponSmithing(StrictModel):
    dataset_id: str
    build_id: str
    entity_id: str
    equipment_type: Literal["weapon", "shield"] | None = None
    context: Literal["shared"] = "shared"
    game_version: Literal["1.17.1"] | None = None
    affinity: str
    from_level: int
    to_level: int | None
    max_level: int | None = None
    availability: Literal["available", "no_data", "not_applicable", "invalid_range"] = "no_data"
    track: Literal["regular", "somber"] | None = None
    materials: tuple[SmithingMaterial, ...] = ()
    runes: int | None = None
    steps: tuple[SmithingStep, ...] = ()


_TRACKS = {"items.reinforcement.smithing": "regular", "items.reinforcement.somber": "somber"}


def read_weapon_smithing(
    catalog: CatalogService, repository: DetailReadOnlyRepository, reader: WeaponSmithingReader, *,
    dataset_id: str, entity_id: str, from_level: int, to_level: int | None = None,
    affinity: str = "standard", permitted: bool,
) -> WeaponSmithing:
    """Count only steps above the starting level, including the requested target."""
    result = WeaponSmithing(
        dataset_id=dataset_id, build_id=repository.build_id, entity_id=entity_id,
        affinity=affinity, from_level=from_level, to_level=to_level,
    )
    if (permitted is not True or not _can_read(catalog, repository, dataset_id, permitted)
            or vanilla_matrix_version(repository) != "1.17.1" or affinity not in AFFINITIES):
        return result
    article = catalog.article_for_member(entity_id)
    if not article:
        raise UnknownWeaponEntry
    types = catalog.article_types.get(article)
    if types not in (["weapon"], ["shield"]):
        return result.model_copy(update={"availability": "not_applicable"})
    kind = "shield" if types == ["shield"] else "weapon"
    if (article != entity_id or catalog.member_ids.get(article) != (entity_id,)
            or not _visible(catalog, article, kind)):
        return result
    result = result.model_copy(update={"equipment_type": kind})
    costs = reader.read(repository, entity_id, affinity=affinity, shield=kind == "shield")
    if costs is None or any(
        type(cost.level) is not int or cost.level != step or type(cost.quantity) is not int or cost.quantity <= 0
        for step, cost in enumerate(costs, 1)
    ):
        return result
    material_ids = tuple(dict.fromkeys(cost.material_id for cost in costs))
    rows = repository.get_entities_many((entity_id, *material_ids))
    if (not _can_read(catalog, repository, dataset_id, permitted) or repository.build_id != result.build_id
            or catalog.member_ids.get(article) != (entity_id,)
            or not _listed_text(catalog, rows.get(entity_id), entity_id, kind, result.build_id)):
        return result
    if not costs:
        return result.model_copy(update={"availability": "not_applicable", "max_level": 0, "game_version": "1.17.1"})

    tracks = set()
    for key in material_ids:
        if (catalog.member_ids.get(key) != (key,)
                or not _listed_text(catalog, rows.get(key), key, "material", result.build_id)):
            return result
        tracks.add(_TRACKS.get(rows[key].get("subcategory")))
    if len(tracks) != 1 or None in tracks:
        return result
    maximum = costs[-1].level
    if maximum != (25 if "regular" in tracks else 10):
        return result
    target = maximum if to_level is None else to_level
    result = result.model_copy(update={
        "game_version": "1.17.1", "max_level": maximum, "to_level": target, "track": tracks.pop(),
    })
    if type(from_level) is not int or type(target) is not int or not 0 <= from_level <= target <= maximum:
        return result.model_copy(update={"availability": "invalid_range"})

    counts: Counter[str] = Counter()
    steps = []
    runes: int | None = 0
    for cost in costs[from_level:target]:
        counts[cost.material_id] += cost.quantity
        # Missing or malformed fees do not invalidate independent material counts.
        fee = cost.runes if type(cost.runes) is int and cost.runes > 0 else None
        runes = runes + fee if runes is not None and fee is not None else None
        steps.append(SmithingStep(
            level=cost.level, material_id=cost.material_id, quantity=cost.quantity, runes=fee,
        ))
    materials = tuple(
        SmithingMaterial(id=key, name=catalog.article_names[key], quantity=quantity)
        for key, quantity in counts.items()
    )
    return result.model_copy(update={
        "availability": "available", "materials": materials, "runes": runes, "steps": tuple(steps),
    })
