"""Visible armor and talisman effects for one installed vanilla edition."""
from __future__ import annotations

from collections import Counter
from collections.abc import Iterable, Mapping
import math
import re
from typing import Annotated, Any, Literal, TypedDict, get_args

from pydantic import Field, field_validator

from elden_rag.application.catalog import CatalogQuery, CatalogService, _literal_name
from elden_rag.application.weapon_effects import _can_read, _local_text, _visible
from elden_rag.application.wearable_modifiers import (
    _ATTRIBUTES, _DAMAGE, _RESISTS, WearableModifiers, wearable_modifiers,
)
from elden_rag.domain.detail_mechanics import EQUIPMENT_PROJECTION_VERSION, ParamSourceRef
from elden_rag.domain.p0 import StrictModel
from elden_rag.storage.armor_slots import EMPTY_ARMOR, SLOTS, ArmorSlot
from elden_rag.storage.detail_repository import DetailReadOnlyRepository
from elden_rag.storage.weapon_matrix import vanilla_matrix_version
from elden_rag.storage.wearable_effects import WearableBatch, WearableEffectReader, WearingSource

_ID = r"^er:(?:protector|accessory):[1-9][0-9]{0,9}$"
_IDField = Annotated[str, Field(strict=True, pattern=_ID)]
_Kind = Literal["armor", "talisman"]
_GAIN_RATES = {"equip_load_rate", "hp_rate", "fp_rate", "stamina_rate"}
_EFFECTS = {
    *_ATTRIBUTES, *_GAIN_RATES, "poise_damage_rate",
    *(f"resistances.{key}" for key in _RESISTS),
    *(f"damage_rates_{mode}.{key}" for mode in ("pve", "pvp") for key in _DAMAGE),
}
_RESISTANCE_GROUPS = {
    "immunity": ("poison", "scarlet_rot"), "robustness": ("bleed", "frost"),
    "focus": ("sleep", "madness"), "vitality": ("death_blight",),
}
_DEFENSE_SORTS = {
    "poise", *(f"negation.{key}" for key in _DAMAGE),
    *(f"resistance.{key}" for key in _RESISTANCE_GROUPS),
}


class WearableRequest(StrictModel):
    build_id: str = Field(strict=True, pattern=r"^p5-[a-f0-9]{16}$")
    entity_ids: tuple[_IDField, ...] = Field(max_length=32)

    @field_validator("entity_ids")
    @classmethod
    def unique_items(cls, items: tuple[str, ...]) -> tuple[str, ...]:
        if len(items) != len(set(items)):
            raise ValueError("装备编号重复")
        return items


class WearableCatalogRequest(StrictModel):
    build_id: str = Field(strict=True, pattern=r"^p5-[a-f0-9]{16}$")
    effect: str = Field(default="", strict=True, max_length=40)
    sort: str = Field(default="default", strict=True, max_length=40)
    max_weight: float | None = Field(default=None, strict=True, ge=0, le=999, allow_inf_nan=False)
    query: str = Field(default="", strict=True, max_length=200)
    match_traits: bool = Field(default=False, strict=True)
    types: tuple[_Kind, ...] = Field(default=(), max_length=2)
    armor_slots: tuple[ArmorSlot, ...] = Field(default=(), max_length=len(SLOTS))
    offset: int = Field(default=0, strict=True, ge=0, le=1000000)
    limit: int = Field(default=8, strict=True, ge=1, le=32)

    @property
    def trait_query(self) -> str:
        return _literal_name(self.query.strip()) if self.match_traits else ""

    @field_validator("effect")
    @classmethod
    def known_effect(cls, value: str) -> str:
        if value and value not in _EFFECTS:
            raise ValueError("未知的装备效果")
        return value

    @field_validator("sort")
    @classmethod
    def known_sort(cls, value: str) -> str:
        if value not in ("default", "weight") and value not in _DEFENSE_SORTS:
            raise ValueError("未知的装备排序")
        return value


class ConflictingTalisman(StrictModel):
    entity_id: str = Field(pattern=r"^er:accessory:[1-9][0-9]{0,9}$")
    name: str = Field(min_length=1)
    name_en: str | None


class WearableItem(StrictModel):
    entity_id: _IDField
    entity_type: _Kind
    source_revision: str = Field(pattern=r"^sha256:[a-f0-9]{64}$")
    armor_slot: ArmorSlot | None
    conflict_group: int | None = Field(strict=True, gt=0)
    conflicts: tuple[ConflictingTalisman, ...]
    description: str | None
    modifiers: WearableModifiers


class WearableEffects(StrictModel):
    dataset_id: Literal["eldenring"] = "eldenring"
    build_id: str
    game_version: Literal["1.17.1"] = "1.17.1"
    context: Literal["shared"] = "shared"
    items: tuple[WearableItem, ...]
    equip_load_curve: tuple[Annotated[float, Field(gt=0, allow_inf_nan=False)], ...] | None = Field(
        default=None, min_length=99, max_length=99, exclude_if=lambda value: value is None,
    )


def _listed(catalog: CatalogService, key: str, kind: _Kind) -> bool:
    prefix = "er:protector:" if kind == "armor" else "er:accessory:"
    return (isinstance(key, str) and key.startswith(prefix) and re.fullmatch(_ID, key) is not None
            and catalog.member_ids.get(key) == (key,) and _visible(catalog, key, kind))


def _article(
    catalog: CatalogService, key: str, kind: _Kind, entity: dict[str, Any] | None,
) -> bool:
    return (entity is not None and _listed(catalog, key, kind)
            and _local_text(entity, key, kind, catalog.build_id)
            and entity.get("availability", "available") in ("available", "partial")
            and entity.get("form_id") is None and not entity.get("identity_id")
            and catalog.article_names.get(key) == entity.get("name_zh")
            and catalog.article_names_en.get(key) == entity.get("name_en"))


def _conflicts(
    catalog: CatalogService, source: WearingSource, entities: dict[str, dict[str, Any]],
) -> tuple[ConflictingTalisman, ...]:
    if source.entity_type != "talisman" or source.group is None:
        return ()
    return tuple(
        ConflictingTalisman(entity_id=key, name=catalog.article_names[key], name_en=catalog.article_names_en.get(key))
        for key in dict.fromkeys(source.conflict_ids)
        if key != source.member_id and _article(catalog, key, "talisman", entities.get(key))
    )


def _read_sources(
    catalog: CatalogService, repository: DetailReadOnlyRepository, reader: WearableEffectReader,
    body: WearableRequest | WearableCatalogRequest, *, dataset_id: str, permitted: bool,
) -> tuple[WearableBatch, dict[str, dict[str, Any]]]:
    if (permitted is not True or not _can_read(catalog, repository, dataset_id, permitted)
            or body.build_id != repository.build_id or vanilla_matrix_version(repository) != "1.17.1"):
        raise PermissionError("unavailable equipment edition")
    candidates: Iterable[str]
    if isinstance(body, WearableCatalogRequest):
        # The directory's legacy slot flags can disagree with the verified
        # equipment category. Apply slots only to the resolved source below.
        kinds = list(body.types or get_args(_Kind))
        if body.armor_slots or body.sort in _DEFENSE_SORTS:
            kinds = ["armor"] if "armor" in kinds else []
        query = CatalogQuery(query="" if body.trait_query else body.query, name_only=True, types=kinds)
        candidates = catalog.eligible_entity_ids(query) if kinds else ()
    else:
        candidates = body.entity_ids
    keys = tuple(key for key in candidates if key not in EMPTY_ARMOR and _listed(
        catalog, key, "armor" if key.startswith("er:protector:") else "talisman",
    ))
    batch = reader.read(repository, keys)
    if batch is None:
        raise RuntimeError("unavailable equipment parameters")
    # Only the requested members may return effects. Their verified group peers
    # supply navigation labels, never extra items or effect values.
    related = set()
    if isinstance(body, WearableRequest):
        related = {peer for key in keys if (row := batch.items.get(key)) and row.member_id == key
                   for peer in row.conflict_ids if _listed(catalog, peer, "talisman")}
    entities = repository.get_entities_many((*keys, *related))
    sources = {}
    for key in keys:
        source = batch.items.get(key)
        if (source is None or source.member_id != key
                or not _article(catalog, key, source.entity_type, entities.get(key))):
            continue
        if source.entity_type == "armor":
            if source.armor_slot not in SLOTS or source.group is not None:
                continue
        elif source.armor_slot is not None:
            continue
        if isinstance(body, WearableCatalogRequest):
            if body.types and source.entity_type not in body.types:
                continue
            if body.armor_slots and source.armor_slot not in body.armor_slots:
                continue
        sources[key] = source
    if (catalog.repository is not repository or catalog.build_id != body.build_id
            or repository.build_id != body.build_id):
        raise RuntimeError("equipment edition changed")
    return WearableBatch(sources, batch.equip_load_curve), entities


def read_wearable_effects(
    catalog: CatalogService, repository: DetailReadOnlyRepository, reader: WearableEffectReader,
    body: WearableRequest, *, dataset_id: str, permitted: bool,
) -> WearableEffects:
    batch, entities = _read_sources(catalog, repository, reader, body, dataset_id=dataset_id, permitted=permitted)
    items = tuple(
        WearableItem(
            entity_id=key, entity_type=source.entity_type, source_revision=source.source_revision,
            armor_slot=source.armor_slot, conflict_group=source.group, conflicts=_conflicts(catalog, source, entities),
            description=entities[key]["description"], modifiers=wearable_modifiers(source, entities[key]["description"]),
        )
        for key, source in batch.items.items()
    )
    return WearableEffects(build_id=body.build_id, items=items, equip_load_curve=batch.equip_load_curve)


def _benefit(modifiers: WearableModifiers, effect: str) -> float:
    if modifiers.scope not in ("passive", "partial"):
        return 0
    if effect in _ATTRIBUTES:
        return modifiers.attributes.get(effect, 0)
    if effect in _GAIN_RATES:
        return (getattr(modifiers, effect) or 1) - 1
    if effect == "poise_damage_rate":
        return 1 - (modifiers.poise_damage_rate or 1)
    category, _, key = effect.partition(".")
    if category == "resistances":
        return modifiers.resistances.get(key, 0)
    rates = modifiers.damage_rates_pve if category == "damage_rates_pve" else modifiers.damage_rates_pvp
    return 1 - rates.get(key, 1)


class _ArmorDefense(TypedDict):
    negation: dict[str, float]
    resistance: dict[str, int]
    statuses: dict[str, int]
    poise: int


def _number(value: Any) -> bool:
    return type(value) in (float, int) and math.isfinite(value)


def _armor_defense(source: WearingSource) -> _ArmorDefense | None:
    """Use the same intrinsic percentages and points as the armor article, before any passive effects."""
    projection = source.armor_projection
    if (source.entity_type != "armor" or not isinstance(projection, Mapping)
            or projection.get("schema_version") != EQUIPMENT_PROJECTION_VERSION
            or projection.get("custom_variants") != []):
        return None
    try:
        row, = projection["rows"]
        raw, = row["source_refs"]
        ref = ParamSourceRef.model_validate(raw)
        if (ref.source_id != "local_regulation" or ref.table != "EquipParamProtector"
                or ref.game_version != "1.17.1" or ref.revision != source.source_revision
                or "er:protector:" + ref.record_id != source.member_id or raw.get("visibility") != "local_only"
                or row["upgrade_level"] is not None or row["affinity"] is not None
                or not _number(row["weight"]) or row["weight"] != source.weight):
            return None
        omitted = row["not_applicable_fields"]
        if not isinstance(omitted, (list, tuple)) or any(
            not isinstance(key, str) or key.partition(".")[0] in ("weight", "damage_negation", "resistances", "poise")
            for key in omitted
        ):
            return None
        negation = {key: row["damage_negation"][key] for key in _DAMAGE}
        statuses = {key: row["resistances"][key] for key in _RESISTS}
        poise = row["poise"]
        if (any(not _number(value) or value > 100 for value in negation.values())
                or any(not _number(value) or value < 0 or int(value) != value for value in (*statuses.values(), poise))):
            return None
    except (AttributeError, KeyError, TypeError, ValueError, OverflowError):
        return None
    # A few pieces have unequal values for paired statuses. Keep both exact
    # numbers, and leave the corresponding combined rating unranked.
    points = {key: int(value) for key, value in statuses.items()}
    grouped = {
        name: points[first] for name, (first, *others) in _RESISTANCE_GROUPS.items()
        if all(points[key] == points[first] for key in others)
    }
    return {"negation": negation, "resistance": grouped, "statuses": points, "poise": int(poise)}


def _rank(sort: str, weight: float, defense: _ArmorDefense | None, gain: float) -> float | None:
    if sort == "default":
        return gain
    if sort == "weight":
        return -weight
    if defense is None:
        return None
    if sort == "poise":
        return defense["poise"]
    field, _, key = sort.partition(".")
    return defense["negation"].get(key) if field == "negation" else defense["resistance"].get(key)


def read_wearable_catalog(
    catalog: CatalogService, repository: DetailReadOnlyRepository, reader: WearableEffectReader,
    body: WearableCatalogRequest, *, dataset_id: str, permitted: bool,
) -> dict[str, Any]:
    batch, entities = _read_sources(catalog, repository, reader, body, dataset_id=dataset_id, permitted=permitted)
    phrase = body.trait_query
    named = catalog.eligible_entity_ids(CatalogQuery(
        query=body.query, name_only=True, types=list(body.types or get_args(_Kind)),
    )) if phrase and batch.items else frozenset()
    counts: Counter[str] = Counter()
    matches = []
    for key, source in batch.items.items():
        weight = source.weight
        if (weight is None or not _number(weight) or weight < 0
                or (body.max_weight is not None and weight > body.max_weight)):
            continue
        modifiers = wearable_modifiers(source, entities[key]["description"])
        if phrase and key not in named and not any(
            phrase in _literal_name(text)
            for trait in modifiers.traits for text in (trait.label, trait.condition) if text
        ):
            continue
        gain = _benefit(modifiers, body.effect) if body.effect else 0
        if body.effect and gain <= 0:
            continue
        defense = _armor_defense(source)
        score = _rank(body.sort, weight, defense, gain)
        if score is None:
            continue
        if source.armor_slot:
            counts[source.armor_slot] += 1
        matches.append((score, gain, key, modifiers, defense))
    matches.sort(key=lambda match: (-match[0], -match[1], catalog.article_names[match[2]], match[2]))
    items = []
    for _, _, key, modifiers, defense in matches[body.offset:body.offset + body.limit]:
        source = batch.items[key]
        hint = catalog.article_disambiguation.get(key, {})
        items.append({
            "id": key, "name": catalog.article_names[key], "name_en": catalog.article_names_en.get(key),
            "type": source.entity_type, "types": [source.entity_type], "dlc": entities[key].get("is_dlc"),
            "disambiguation_hint": hint.get("zh"), "disambiguation_hint_en": hint.get("en"),
            "armor_slot": source.armor_slot, "weight": source.weight, "defense": defense,
            "modifiers": modifiers.model_dump(mode="json"),
        })
    return {
        "dataset_id": dataset_id, "build_id": body.build_id, "game_version": "1.17.1", "effect": body.effect,
        "sort": body.sort, "max_weight": body.max_weight, "match_traits": body.match_traits,
        "total": len(matches), "offset": body.offset, "limit": body.limit, "items": items,
        "facets": {"armor_slots": [
            {"value": slot, "count": counts[slot]} for slot in SLOTS if counts[slot]
        ]},
    }
