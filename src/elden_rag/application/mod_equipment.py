"""Read Mod-local equipment rows and the slots of their explicit article members."""
from __future__ import annotations

from collections.abc import Mapping
import math
from typing import Any, Literal

from elden_rag.application.catalog import CatalogService
from elden_rag.domain.p0 import StrictModel
from elden_rag.storage.mod_map_routes import _local

_Row = Mapping[str, Any]
_ELEMENTS = ("physical", "magic", "fire", "lightning", "holy")
_ATTRIBUTES = ("strength", "dexterity", "intelligence", "faith", "arcane")
_FIELDS = {
    "attack_power": _ELEMENTS,
    "guard_absorption": _ELEMENTS,
    "requirements": _ATTRIBUTES,
    "scaling_coefficients": _ATTRIBUTES,
    "status_buildup": ("bleed", "frost", "poison", "scarlet_rot", "sleep", "madness", "death_blight"),
}


class ModEntry(StrictModel):
    entity_id: str
    name: str


class ModAlternative(StrictModel):
    skill: ModEntry
    ash: ModEntry


class ModSlot(StrictModel):
    default: ModEntry
    # A binding to a weapon is not proof that an ash supports any specific affinity.
    alternatives: tuple[ModAlternative, ...]


class ModEquipmentRow(StrictModel):
    affinity: str | None
    upgrade_level: int
    slot_member: str | None
    attack_power: dict[str, float]
    guard_absorption: dict[str, float]
    guard_boost: float | None
    requirements: dict[str, float]
    scaling_coefficients: dict[str, float]
    status_buildup: dict[str, float]


class ModEquipment(StrictModel):
    dataset_id: Literal["convergence", "the-hollow-throne"]
    build_id: str
    game_version: str
    entity_id: str
    equipment_type: Literal["weapon", "shield"]
    context: Literal["shared"] = "shared"
    rows: tuple[ModEquipmentRow, ...]
    slots: dict[str, ModSlot]


def _number(value: Any) -> bool:
    return type(value) in (int, float) and math.isfinite(value)


def _values(row: _Row, field: str) -> dict[str, float]:
    values = row.get(field)
    excluded = row.get("not_applicable_fields") or ()
    if not isinstance(values, Mapping) or field in excluded:
        return {}
    return {
        key: values[key] for key in _FIELDS[field]
        if f"{field}.{key}" not in excluded and _number(values.get(key))
        and (field != "requirements" or values[key] >= 0 and int(values[key]) == values[key])
    }


def _source_member(row: _Row, dataset: str, version: str) -> str | None:
    refs = row.get("source_refs")
    if not refs or any(
        not isinstance(ref, Mapping) or not _local(ref, dataset) or ref.get("kind", "fact") != "fact"
        or ref.get("game_version") != version or not ref.get("revision")
        or ref.get("visibility", "local_only") != "local_only" for ref in refs
    ):
        return None
    sources = [ref for ref in refs if ref.get("table") == "EquipParamWeapon"]
    if len(sources) != 1:
        return None
    source = sources[0]
    ids = source.get("record_ids") or [source.get("record_id")]
    if not isinstance(ids, list) or len(ids) != 1 or not isinstance(ids[0], str) or not ids[0].isdigit():
        return None
    expected = "local_regulation" if dataset == "convergence" else f"{dataset}:EquipParamWeapon:{ids[0]}"
    return "er:weapon:" + ids[0] if source.get("source_id") == expected else None


def _slots(catalog: CatalogService, members: set[str]) -> dict[str, ModSlot]:
    def entry(key: str, expected: str) -> ModEntry | None:
        name = catalog.article_names.get(key)
        if (catalog.article_for_member(key) == key and catalog.article_types.get(key) == [expected]
                and name and name != key):
            return ModEntry(entity_id=key, name=name)
        return None

    defaults = catalog.repository.skill_bindings(members, incoming=False, compatible=False)
    if not defaults:
        return {}
    others = catalog.repository.skill_bindings(members, incoming=False, compatible=True) or ()
    options: dict[str, list[ModAlternative]] = {}
    for binding in others:
        ash = entry(binding.hit.ash_id, "ash_of_war") if binding.hit.ash_id else None
        skill = entry(binding.hit.skill_id, "skill")
        if binding.replaceable and ash and skill:
            options.setdefault(binding.weapon_id, []).append(ModAlternative(skill=skill, ash=ash))
    result = {}
    for binding in defaults:
        if active := entry(binding.hit.skill_id, "skill"):
            choices = options.get(binding.weapon_id, [])
            result[binding.weapon_id] = ModSlot(
                default=active,
                alternatives=tuple(sorted(choices, key=lambda item: (item.skill.name, item.ash.entity_id))),
            )
    return result


def read_mod_equipment(catalog: CatalogService, dataset: str, entity_id: str) -> ModEquipment | None:
    """Follow the article's projection. Only single-affinity projections expand sibling forms."""
    repo = catalog.repository
    if (dataset not in {"convergence", "the-hollow-throne"} or repo.public_only or repo.is_mod_guide
            or repo.build_id != catalog.build_id or catalog.article_for_member(entity_id) != entity_id
            or catalog.article_types.get(entity_id) not in (["weapon"], ["shield"])):
        return None
    version = repo.manifest["options"]["detail_game_version"]
    kind = catalog.article_types[entity_id][0]
    members = set(repo.identity_member_ids(entity_id))
    if not members or entity_id not in members or members != set(catalog.member_ids[entity_id]):
        return None
    entities = repo.get_entities_many(sorted(members))
    identity = entities[entity_id].get("identity_id")
    if len(members) > 1 and not str(identity).startswith(f"er:identity:entry:{dataset}:weapon:"):
        return None
    forms: dict[str, str] = {}
    for key in members:
        entity = entities[key]
        if (entity["entity_type"] != kind or entity.get("identity_id") != identity
                or catalog.article_for_member(key) != entity_id):
            return None
        if len(members) > 1:
            form = entity.get("form_id") or ""
            label = form.removeprefix("affinity:").strip()
            if (not form.startswith("affinity:") or not label or label in forms
                    or (label == "standard") != (key == entity_id)
                    or bool(entity.get("identity_primary")) != (key == entity_id)):
                return None
            forms[label] = key

    records = repo.detail_records_for_entities(sorted(members), game_version=version, context="shared")

    def rows(key: str) -> list[_Row]:
        if len(records[key]) != 1:
            return []
        record = records[key][0]
        computed = record.get("computed") or {}
        projection = computed.get("equipment") or {}
        if (record["entity_id"] != key or record["build_id"] != repo.build_id or record["detail_kind"] != kind
                or record["visibility"] != "local_only" or not _local(record, dataset)
                or record["context"] != "shared" or record["game_version"] != version
                or projection.get("schema_version") != "p10-equipment-v1"
                or (computed.get("inputs") or {}).get("parameter_configuration") != key.rsplit(":", 1)[-1]):
            return []
        return projection.get("rows") or []

    primary = rows(entity_id)
    if not primary:
        return None
    expanded = len({r["affinity"] for r in primary if r.get("affinity") is not None}) <= 1 and bool(forms)
    groups = [(entity_id, "standard" if expanded else None, primary)]
    if expanded:
        groups.extend((key, label, rows(key)) for label, key in forms.items() if key != entity_id)
    seen = set()
    result = []
    for key, label, group in groups:
        for row in group:
            level = row.get("upgrade_level")
            affinity = row["affinity"] if row.get("affinity") is not None else label
            if (type(level) is not int or level < 0 or (affinity, level) in seen
                    or label is not None and label != affinity):
                return None
            seen.add((affinity, level))
            member = _source_member(row, dataset, version)
            if member is None or (member != key and member != forms.get(affinity)):
                continue
            # A merged overlay may cite the article for every row. This suffices
            # for its numbers but cannot identify another member's skill slot.
            slot = member if forms.get(affinity, entity_id if affinity in (None, "standard") else None) == member else None
            boost = row.get("guard_boost")
            result.append(ModEquipmentRow(
                affinity=affinity, upgrade_level=level, slot_member=slot,
                guard_boost=boost if _number(boost) and "guard_boost" not in (row.get("not_applicable_fields") or ()) else None,
                **{field: _values(row, field) for field in _FIELDS},
            ))
    if not result:
        return None
    return ModEquipment(
        dataset_id=dataset, build_id=repo.build_id, game_version=version, entity_id=entity_id,
        equipment_type=kind, rows=tuple(result),
        slots=_slots(catalog, {row.slot_member for row in result if row.slot_member}),
    )
