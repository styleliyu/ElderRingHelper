"""Read Mod-local equipment rows and the slots of their explicit article members."""
from __future__ import annotations

from collections import Counter
from collections.abc import Mapping
import re
from typing import Any, Literal

from elden_rag.application.catalog import CatalogService
from elden_rag.application.entry_detail_service import EntryDetailService
from elden_rag.application.equipment_detail import EquipmentReads
from elden_rag.domain.detail_mechanics import EQUIPMENT_PROJECTION_VERSION
from elden_rag.domain.p0 import StrictModel
from elden_rag.storage.mod_map_routes import _local, mod_routes_available
from elden_rag.storage.repository import active_manifest
from elden_rag.storage.weapon_matrix import weapon_display_allowed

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


def _values(row: _Row, field: str) -> dict[str, float]:
    # EquipmentReads checked finite values, omitted fields and signed scaling.
    values = row.get(field) or {}
    return {
        key: values[key] for key in _FIELDS[field]
        if values.get(key) is not None and (field != "requirements" or int(values[key]) == values[key])
    }


def _article_rows(reads: EquipmentReads, key: str, kind: str) -> list | tuple:
    """Keep the original matrix shape even if one of its coordinates is later suppressed."""
    records = reads.records(key)
    if len(records) != 1:
        return ()
    record = records[0]
    computed, base = record.get("computed"), record.get("base")
    if not isinstance(computed, Mapping) or not isinstance(base, Mapping):
        return ()
    projection, inputs = computed.get("equipment"), computed.get("inputs")
    if (record.get("entity_id") != key or record.get("build_id") != reads.build_id
            or record.get("detail_kind") != kind or record.get("visibility") != "local_only"
            or record.get("game_version") != reads.game_version or record.get("context") != "shared"
            or not isinstance(projection, Mapping) or not isinstance(inputs, Mapping)
            or inputs.get("parameter_configuration") != key.rsplit(":", 1)[-1]
            or projection.get("schema_version") != EQUIPMENT_PROJECTION_VERSION):
        return ()
    for scope in (record, computed, inputs, projection, base, base.get("references", {})):
        if not isinstance(scope, Mapping) or not _local(scope, reads.dataset_id):
            return ()
        if not reads._scope(scope, key, kind, "shared", reads.game_version):
            return ()
        refs = scope.get("source_refs", ())
        if not isinstance(refs, (tuple, list)) or any(
            not isinstance(ref, Mapping) or not _local(ref, reads.dataset_id)
            or not weapon_display_allowed(ref) or ref.get("kind", "fact") != "fact"
            or ref.get("game_version", reads.game_version) != reads.game_version for ref in refs
        ):
            return ()
    points = projection.get("rows")
    return points if isinstance(points, (list, tuple)) else ()


def _source_member(row: _Row, reads: EquipmentReads, kind: str) -> str | None:
    # ParameterBinding has verified one canonical weapon ID, with either paired
    # parameter rows or an exact, inherited overlay reference.
    refs = row["source_refs"]
    weapon = next(ref for ref in refs if ref["table"] == "EquipParamWeapon")
    number = weapon["record_id"] if "record_id" in weapon else weapon["record_ids"][0]
    member = "er:weapon:" + number
    for ref in refs:
        if (not _local(ref, reads.dataset_id) or ref.get("kind", "fact") != "fact"
                or ref.get("game_version") != reads.game_version
                or not reads._scope(ref, member, kind, "shared", reads.game_version)):
            return None
        level, affinity = ref.get("upgrade_level"), ref.get("affinity")
        if level is not None and (type(level) is not int or level != row["upgrade_level"]):
            return None
        if affinity is not None and (not isinstance(affinity, str)
                or reads.affinity_label(affinity) != reads.affinity_label(row.get("affinity") or "standard")):
            return None
    return member


def equipment_release(repo: Any, dataset: str) -> tuple | None:
    """Snapshot a layer of the local Mod release, including its overlay and peer."""
    manifest = repo.manifest
    options = manifest.get("options") or {}
    base = manifest.get("overlay_base") or {}
    peer = manifest.get("rag_baseline") or {}
    if not active_manifest(manifest, repo.build_id):
        return None
    for scope in (manifest, options, options.get("player_repair_v2", {}), peer):
        if not isinstance(scope, Mapping) or not _local(scope, dataset) or not weapon_display_allowed(scope):
            return None
    if not _local(base, "eldenring") or not weapon_display_allowed(base):
        return None
    return (
        repo.build_id, repo.verified_database_identity, manifest.get("database_sha256"),
        manifest.get("manifest_sha256"), options.get("detail_game_version"),
        base.get("build_id"), base.get("database_sha256"), peer.get("build_id"), peer.get("database_sha256"),
    )


def _entity(reads: EquipmentReads, entity: _Row | None, key: str, kind: str, title: str | None = None) -> bool:
    if (entity is None or not reads._member(entity, key, kind) or not _local(entity, reads.dataset_id)
            or entity.get("build_id") != reads.build_id or entity.get("context", "shared") != "shared"
            or not all(_local(ref, reads.dataset_id) for ref in entity.get("source_refs", ()))):
        return False
    if title is not None and (entity.get("name_zh") or entity.get("name_en") or key) != title:
        return False
    family = {"skill": "Arts", "ash_of_war": "Gem"}.get(kind, "Weapon")
    return entity.get("game_id") == f"{family}:{key.rsplit(':', 1)[-1]}"


def _forms(
    catalog: CatalogService, reads: EquipmentReads, keys: list[str], entities: Mapping[str, _Row],
    article: str, kind: str,
) -> dict[str, str] | None:
    if (not isinstance(entities, Mapping) or set(entities) != set(keys)
            or sorted(catalog.member_ids.get(article, ())) != keys or catalog.article_types.get(article) != [kind]):
        return None
    identity = f"er:identity:entry:{reads.dataset_id}:weapon:{article.rsplit(':', 1)[-1]}"
    labels: set[str] = set()
    forms: dict[str, str] = {}
    for key in keys:
        entity = entities[key]
        title = catalog.article_names.get(article) if key == article else None
        if not _entity(reads, entity, key, kind, title) or catalog.article_for_member(key) != article:
            return None
        if len(keys) == 1 and not entity.get("identity_id"):
            return {} if not entity.get("form_id") else None
        form, primary = entity.get("form_id"), entity.get("identity_primary")
        if (entity.get("identity_id") != identity or type(primary) not in (bool, int)
                or primary != (key == article) or not isinstance(form, str) or not form.startswith("affinity:")):
            return None
        label = form.removeprefix("affinity:").strip()
        normalized = reads.affinity_label(label)
        if (not normalized or normalized in labels or (label == "standard") != (key == article)):
            return None
        labels.add(normalized)
        forms[label] = key
    return forms


def _slots(catalog: CatalogService, members: set[str], reads: EquipmentReads) -> dict[str, ModSlot]:
    def entry(key: str, expected: str) -> ModEntry | None:
        name = catalog.article_names.get(key)
        if (catalog.article_for_member(key) == key and catalog.article_types.get(key) == [expected]
                and isinstance(name, str) and name.strip() and name != key
                and _entity(reads, related.get(key), key, expected, name)):
            return ModEntry(entity_id=key, name=name)
        return None

    repo = reads.repository
    defaults = repo.skill_bindings(members, incoming=False, compatible=False) or ()
    counts = Counter(b.weapon_id for b in defaults)
    active = {
        b.weapon_id: b for b in defaults
        if b.weapon_id in members and counts[b.weapon_id] == 1 and b.hit.mode == "default"
        and b.hit.ash_id is None and type(b.replaceable) is bool and b.replacement_basis in ("slot", "infusion_enabled")
    }
    if not active:
        return {}
    # Infusion is a display flag. Only an explicitly swappable slot admits alternatives.
    swappable = {key for key, b in active.items() if b.replaceable and b.replacement_basis == "slot"}
    others = repo.skill_bindings(swappable, incoming=False, compatible=True) if swappable else ()
    choices = [
        b for b in others or () if b.weapon_id in swappable and b.hit.mode == "compatible" and b.hit.ash_id
        and b.replaceable is True and b.replacement_basis == "slot"
    ]
    targets = {b.hit.skill_id for b in active.values()}
    targets.update(key for b in choices for key in (b.hit.skill_id, b.hit.ash_id))
    related = repo.get_entities_many(sorted(targets))
    pairs = Counter((b.weapon_id, b.hit.ash_id) for b in choices)
    options: dict[str, list[ModAlternative]] = {}
    for binding in choices:
        if pairs[binding.weapon_id, binding.hit.ash_id] != 1:
            continue
        ash = entry(binding.hit.ash_id, "ash_of_war")
        skill = entry(binding.hit.skill_id, "skill")
        if ash and skill:
            options.setdefault(binding.weapon_id, []).append(ModAlternative(skill=skill, ash=ash))
    result = {}
    for key, binding in active.items():
        if default := entry(binding.hit.skill_id, "skill"):
            ordered = sorted(options.get(key, ()), key=lambda item: (item.skill.name, item.ash.entity_id))
            result[key] = ModSlot(default=default, alternatives=tuple(ordered))
    return result


def read_mod_equipment(catalog: CatalogService, dataset: str, entity_id: str) -> ModEquipment | None:
    """Follow the article's projection. Only single-affinity projections expand sibling forms."""
    repo = catalog.repository
    if (not mod_routes_available(repo, dataset) or getattr(catalog, "_closed", False)
            or repo.build_id != catalog.build_id or catalog.article_for_member(entity_id) != entity_id
            or catalog.article_types.get(entity_id) not in (["weapon"], ["shield"])):
        return None
    version = repo.manifest["options"]["detail_game_version"]
    kind = catalog.article_types[entity_id][0]
    release = equipment_release(repo, dataset)
    if release is None:
        return None
    ids = tuple(repo.identity_member_ids(entity_id))
    if (entity_id not in ids or not all(isinstance(k, str) and re.fullmatch(r"er:weapon:(0|[1-9][0-9]{0,19})", k)
                                        for k in ids) or len(set(ids)) != len(ids)):
        return None
    keys = sorted(ids)
    reads = EquipmentReads(
        repo, build_id=catalog.build_id, dataset_id=dataset,
        affinity_label=EntryDetailService._affinity_label_zh, game_version=version, context="shared",
    )
    entities = repo.get_entities_many(keys)
    forms = _forms(catalog, reads, keys, entities, entity_id, kind)
    if forms is None:
        return None
    reads.load_variants(keys)

    slots = _slots(catalog, set(keys), reads)
    if _forms(catalog, reads, keys, entities, entity_id, kind) != forms:
        return None
    if not _article_rows(reads, entity_id, kind):
        return None

    # A rejected coordinate in a merged article must never reappear via a sibling.
    label = reads.affinity_label
    expanded = bool(forms) and reads.allows_siblings(entity_id)
    groups = [(entity_id, "standard" if expanded else None)]
    if expanded:
        groups.extend((key, form) for form, key in forms.items()
                      if key != entity_id and _article_rows(reads, key, kind))
    owners = {label(form): key for form, key in forms.items()}
    owners.setdefault(label("standard"), entity_id)
    result = []
    for key, form in groups:
        for row in reads.projected(key, kind, form) or ():
            level, affinity = row.get("upgrade_level"), row.get("affinity")
            if type(level) is not int or not _local(row, dataset):
                continue
            expected = owners.get(label(affinity or "standard"))
            member = _source_member(row, reads, kind)
            if expected is None or member not in (key, expected):
                continue
            # An inherited article citation supports a value but not a sibling slot.
            boost = row.get("guard_boost")
            values = {field: _values(row, field) for field in _FIELDS}
            if boost is None and not any(values.values()):
                continue
            result.append(ModEquipmentRow(
                affinity=affinity, upgrade_level=level, slot_member=member if member == expected else None,
                guard_boost=boost, **values,
            ))
        # Siblings can extend a readable article but cannot stand in for a withdrawn one.
        if key == entity_id and not result:
            return None
    if (catalog.repository is not repo or catalog.build_id != reads.build_id
            or getattr(catalog, "_closed", False) or not mod_routes_available(repo, dataset)
            or release != equipment_release(repo, dataset)):
        return None
    shown = {row.slot_member for row in result}
    return ModEquipment(
        dataset_id=dataset, build_id=repo.build_id, game_version=version, entity_id=entity_id,
        equipment_type=kind, rows=tuple(result),
        slots={key: value for key, value in slots.items() if key in shown},
    )
