"""Local weapon actions and the two directions of recorded enchantment conditions."""
from __future__ import annotations

import sqlite3
from typing import Any, Literal

from pydantic import Field

from elden_rag.application.catalog import CatalogService
from elden_rag.application.weapon_coatings import Coating, coating_for
from elden_rag.domain.entry_detail import MechanicSection
from elden_rag.domain.p0 import StrictModel
from elden_rag.retrieval.pagination import filter_hash, paginate
from elden_rag.storage.detail_repository import DetailReadOnlyRepository
from elden_rag.storage.map_routes import _local_record, _local_source
from elden_rag.storage.overlay import canonical_json, sha256_text
from elden_rag.storage.weapon_correction import AttackScaling, SpellScaling, StatusScaling
from elden_rag.storage.weapon_effects import WeaponEffectPoint, WeaponEffectReader
from elden_rag.storage.weapon_matrix import AFFINITIES, vanilla_matrix_version
from elden_rag.storage.weapon_spell_conditions import WEAPON_SPELLS, SpellCost, read_spell_costs
from elden_rag.storage.weapon_spell_power import SpellBonus


class UnknownWeaponEntry(LookupError):
    pass


class EffectLink(StrictModel):
    id: str
    name: str
    name_en: str | None
    coating: Coating | None = None
    spell_cost: SpellCost | None = Field(default=None, exclude_if=lambda value: value is None)
    spell_bonus: SpellBonus | None = Field(default=None, exclude_if=lambda value: value is None)


class AshOption(StrictModel):
    id: str = Field(strict=True, pattern=r"^er:gem:[1-9][0-9]{0,9}$")
    skill_id: str = Field(strict=True, pattern=r"^er:skill:[1-9][0-9]{0,9}$")


class WeaponConditions(StrictModel):
    member_id: str
    source_revision: str
    can_enchant: bool
    paired: bool
    two_hand: bool
    sorcery: bool
    incantation: bool
    same_motion: bool
    skill_id: str | None
    links: tuple[EffectLink, ...]
    ashes: tuple[AshOption, ...] | None = None
    attack_scaling: AttackScaling | None = None
    status_scaling: StatusScaling | None = Field(default=None, exclude_if=lambda value: value is None)
    spell_scaling: SpellScaling | None = Field(default=None, exclude_if=lambda value: value is None)
    casting_spells: tuple[EffectLink, ...] | None = Field(default=None, exclude_if=lambda value: value is None)
    two_hand_eligible: Literal[True] | None = Field(default=None, exclude_if=lambda value: value is None)


class WeaponEffects(StrictModel):
    dataset_id: str
    build_id: str
    entity_id: str
    context: Literal["shared"] = "shared"
    game_version: Literal["1.17.1"] | None = None
    affinity: str
    upgrade_level: int
    availability: Literal["available", "no_data", "not_applicable"] = "no_data"
    conditions: WeaponConditions | None = None


class EnchantableWeapon(StrictModel):
    entity_id: str
    member_id: str
    entity_type: Literal["weapon"] = "weapon"
    name: str
    name_en: str | None
    weapon_type: int | None
    affinities: tuple[str, ...]


class EnchantableWeapons(StrictModel):
    dataset_id: str
    build_id: str
    entity_id: str
    context: Literal["shared"] = "shared"
    upgrade_level: Literal[0] = 0
    game_version: Literal["1.17.1"] | None = None
    hand: Literal["right", "unspecified"] | None = None
    source_revision: str | None = None
    availability: Literal["available", "empty", "no_data", "not_applicable"] = "no_data"
    total: int = 0
    affinities: tuple[str, ...] = ()
    weapon_types: tuple[int, ...] = ()
    items: tuple[EnchantableWeapon, ...] = ()
    next_cursor: str | None = None


# 同版逐项核过武器涂抹说明。庆典油脂归入卢恩，坚盾油脂归入油脂，不能按分类或号段推断。
_ENCHANTMENTS = {
    f"er:goods:{number}": ("consumable", "unspecified")
    for number in (
        1400, 1410, 1420, 1430, 1440, 1450, 1460, 1470, 1480, 1490,
        1500, 1510, 1520, 1530, 1540, 1550, 1560, 1590,
        2001400, 2001410, 2001420, 2001430, 2001450, 2001480, 2001600,
        2001500, 2001510, 2001520, 2001530, 2001550,
    )
} | {key: (kind, "right") for key, kind in WEAPON_SPELLS.items()}
_COMBAT = "er:mechanic:vanilla-two-hand-and-combat"
_TUTORIAL = "vanilla:TutorialBody:201100,301160,302400,302410,302490"
_GAME_BUILD = "exe 2.7.1.0; Steam build 25080141"
_GAME_TABLES = {
    "goods": "Goods", "accessory": "Accessory", "protector": "Protector",
    "weapon": "Weapon", "skill": "SwordArts", "gem": "Gem",
}
_SOURCES = {
    "local_game_zh_text": "sha256:f1e4a3ec1c410f5095eb44ec422f47325074b069f60b10eb7fff469ba3dce9bc",
    "local_game_en_text": "sha256:9e8ce62da854a7f6aef51da5e37c0e9bb26d7a40d88898b7076ce7081d209d96",
    "local_regulation": "sha256:766521f9508de3a3532df61c45a1c2d93340f1ff7ed8306ab20df761712ca2ab",
}
# Reviewed matches between an attack named by a weapon and the scope of one
# talisman. This does not establish a multiplier for the skill or its projectiles.
_ATTACK_LINKS = {
    "er:weapon:12500000": "er:accessory:8110",
    "er:weapon:14500000": "er:accessory:8110",
    "er:weapon:16500000": "er:accessory:8110",
    "er:weapon:63500000": "er:accessory:8110",
    "er:weapon:64510000": "er:accessory:8110",
    "er:weapon:12520000": "er:accessory:2200",
    "er:weapon:8030000": "er:accessory:2180",
    "er:weapon:17510000": "er:accessory:2130",
    "er:weapon:17500000": "er:accessory:8140",
}
_TWO_HAND_EXAMPLES = frozenset({
    "er:weapon:3000000", "er:weapon:4000000", "er:weapon:9000000", "er:weapon:9060000",
    "er:weapon:3090000", "er:weapon:2140000",
})


def _local_text(row: dict[str, Any] | None, key: str, kind: str, build: str) -> bool:
    if not isinstance(row, dict):
        return False
    refs = row.get("source_refs")
    _, family, number = key.split(":")
    return (
        _local_record(row) and row.get("build_id") == build
        and row.get("entity_id") == key and row.get("entity_type") == kind
        and row.get("verification_status") == "verified_by_game_id"
        and row.get("game_id") == f"{_GAME_TABLES[family]}:{number}"
        and isinstance(row.get("description"), str) and row["description"].strip() != ""
        and isinstance(refs, (list, tuple)) and len(refs) == len(_SOURCES)
        and all(_local_source(ref) and ref.get("game_version") == _GAME_BUILD for ref in refs)
        and {ref.get("source_id"): ref.get("revision") for ref in refs} == _SOURCES
    )


def _has_combat_rule(repository: DetailReadOnlyRepository) -> bool:
    rows = [row for row in repository.enrichments_for_entity(_COMBAT) if row.get("kind") == "mechanic"]
    if len(rows) != 1:
        return False
    try:
        section = MechanicSection.model_validate(rows[0])
    except ValueError:
        return False
    data = section.data
    return (section.availability == "available" and section.context.game_version == "1.17.1"
            and section.context.context == "shared" and data is not None and data.dataset_id == "eldenring"
            and data.mode == "standard" and data.evidence_level == "game_text" and len(data.rules) == 5
            and any(ref.source_id == _TUTORIAL and ref.kind == "fact" and ref.usage_restrictions == "local-full"
                    and ref.revision == ref.game_version == "1.17.1" for ref in section.source_refs))


def _accepts(point: WeaponEffectPoint, hand: str) -> bool:
    return point.enhance and (hand == "unspecified" or hand == "right" and point.right_hand)


def _targets(point: WeaponEffectPoint) -> dict[str, str]:
    targets = {key: kind for key, (kind, hand) in _ENCHANTMENTS.items()
               if _accepts(point, hand)}
    if point.same_motion:
        accessory = _ATTACK_LINKS.get(point.member_id)
        if accessory:
            targets[accessory] = "talisman"
        elif point.member_id in _TWO_HAND_EXAMPLES and point.two_hand and not point.paired:
            targets["er:accessory:8040"] = "talisman"
    return targets


def _visible(catalog: CatalogService, key: str, kind: str) -> bool:
    name = catalog.article_names.get(key)
    return (catalog.article_for_member(key) == key and catalog.article_types.get(key) == [kind]
            and (key not in _ENCHANTMENTS or catalog.member_ids.get(key) == (key,))
            and isinstance(name, str) and bool(name.strip()))


def _can_read(
    catalog: CatalogService, repository: DetailReadOnlyRepository, dataset_id: str, permitted: bool,
) -> bool:
    return (permitted and dataset_id == "eldenring" and catalog.repository is repository
            and catalog.build_id == repository.build_id)


def _visible_skill_member(catalog: CatalogService, skill: str) -> bool:
    article = catalog.article_for_member(skill)
    if not article or not _visible(catalog, article, "skill"):
        return False
    members = catalog.member_ids.get(article, ())
    return (article in members and skill in members and len(members) == len(set(members))
            and all(catalog.article_for_member(key) == article for key in members))


def _ash_skill_text(row: dict[str, Any] | None, skill: str, build: str) -> bool:
    # No Skill is both a shield default and an installable Ash. Its additional
    # ArtsName record is pinned in full, including its local-use restrictions.
    if skill != "er:skill:10" or not isinstance(row, dict):
        return _local_text(row, skill, "skill", build)
    refs = row.get("source_refs")
    if not isinstance(refs, (list, tuple)) or len(refs) != 4:
        return False
    extra = refs[-1]
    return (
        isinstance(extra, dict) and extra.get("source_id") == "original-ui-en:ArtsName:10:0"
        and _local_source(extra) and sha256_text(canonical_json(extra))
        == "fe894ef1d901f920c149606fcc51e23f7545bc9513039c7c84bcc7c8cb6e52d3"
        and _local_text({**row, "source_refs": refs[:3]}, skill, "skill", build)
    )


def _ash_options(
    catalog: CatalogService, repo: DetailReadOnlyRepository, reader: WeaponEffectReader, point: WeaponEffectPoint,
) -> tuple[AshOption, ...] | None:
    member = point.member_id
    try:
        active = f"er:skill:{point.skill_id}"
        if (catalog.member_ids.get(member) != (member,) or vanilla_matrix_version(repo) != "1.17.1"
                or not _visible_skill_member(catalog, active)):
            return None
        pairs = reader.compatible_ashes(repo, point)
        if not isinstance(pairs, tuple) or any(not isinstance(pair, tuple) for pair in pairs):
            return None
        if not pairs:
            return ()
        options = tuple(AshOption(id=ash, skill_id=skill) for ash, skill in pairs)
        selected = dict(pairs)
        if len(selected) != len(options) or active in selected.values():
            return None

        # 绑定含其他质变的战灰，只核对本次选出的原始成员，不能按战技主条合并。
        bindings = repo.skill_bindings({member}, incoming=False, compatible=True)
        seen = set()
        for row in bindings or ():
            ash = row.hit.ash_id
            if ash not in selected:
                continue
            if (ash in seen or row.weapon_id != member or row.hit.mode != "compatible"
                    or row.replaceable is not True or row.replacement_basis != "slot"
                    or row.hit.skill_id != selected[ash]):
                return None
            seen.add(ash)
        if seen != selected.keys():
            return None

        rows = repo.get_entities_many((*selected, *selected.values()))
        for ash, skill in pairs:
            if (not _visible_skill_member(catalog, skill)
                    or not _visible(catalog, ash, "ash_of_war") or catalog.member_ids.get(ash) != (ash,)
                    or not _local_text(rows.get(ash), ash, "ash_of_war", repo.build_id)
                    or not _ash_skill_text(rows.get(skill), skill, repo.build_id)):
                return None
        return options
    except (AttributeError, KeyError, OSError, RuntimeError, TypeError, ValueError, sqlite3.Error):
        return None


def _conditions(
    catalog: CatalogService, repo: DetailReadOnlyRepository, reader: WeaponEffectReader,
    point: WeaponEffectPoint, affinity: str,
) -> WeaponConditions:
    member = point.member_id
    skill = f"er:skill:{point.skill_id}"
    targets = _targets(point)
    spells = {
        key: kind for key, kind in WEAPON_SPELLS.items() if point.spell_scaling is not None
        and ((point.sorcery and kind == "sorcery") or (point.incantation and kind == "incantation"))
    }
    rows = repo.get_entities_many((member, skill, *(targets | spells)))
    verified_weapon = _local_text(rows.get(member), member, "weapon", repo.build_id)
    motion = point.same_motion and verified_weapon
    bindings = repo.skill_bindings({member}, incoming=False, compatible=False)
    slot = bindings[0] if bindings and len(bindings) == 1 else None
    bound = (slot is not None and slot.weapon_id == member and slot.hit.mode == "default"
             and slot.hit.skill_id == skill and slot.hit.ash_id is None and _visible(catalog, skill, "skill")
             and _local_text(rows.get(skill), skill, "skill", repo.build_id))
    ashes = None
    if (verified_weapon and point.affinity == affinity and bound
            and slot.replaceable is True and slot.replacement_basis == "slot"):
        ashes = _ash_options(catalog, repo, reader, point)
    keys = [key for key, kind in targets.items() if (kind != "talisman" or motion)
            and _visible(catalog, key, kind) and _local_text(rows.get(key), key, kind, repo.build_id)]
    verified_point = verified_weapon and point.affinity == affinity
    casting = [key for key, kind in spells.items() if verified_point
               and _visible(catalog, key, kind) and _local_text(rows.get(key), key, kind, repo.build_id)]
    costs = read_spell_costs(repo, list(dict.fromkeys(keys + casting))) if verified_point else {}
    bonuses = reader.spell_bonuses(repo, tuple(costs)) if costs else {}

    def link(key: str) -> EffectLink:
        return EffectLink(
            id=key, name=catalog.article_names[key], name_en=catalog.article_names_en.get(key),
            coating=coating_for(key) if verified_weapon and key in _ENCHANTMENTS else None,
            spell_cost=costs.get(key), spell_bonus=bonuses.get(key),
        )

    if point.two_hand and _visible(catalog, _COMBAT, "mechanic") and _has_combat_rule(repo):
        keys.append(_COMBAT)
    return WeaponConditions(
        member_id=member, source_revision=point.revision, can_enchant=point.enhance,
        paired=point.paired, two_hand=point.two_hand, sorcery=point.sorcery, incantation=point.incantation,
        same_motion=motion, skill_id=skill if bound else None, ashes=ashes,
        attack_scaling=point.attack_scaling if verified_point else None,
        status_scaling=point.status_scaling if verified_point else None,
        spell_scaling=point.spell_scaling if verified_point else None,
        casting_spells=tuple(link(key) for key in casting if key in costs and key in bonuses) or None,
        two_hand_eligible=True if verified_point and point.two_hand_eligible and _COMBAT in keys else None,
        links=tuple(link(key) for key in keys),
    )


def read_weapon_effects(
    catalog: CatalogService, repository: DetailReadOnlyRepository, reader: WeaponEffectReader, *,
    dataset_id: str, entity_id: str, affinity: str, level: int, permitted: bool,
) -> WeaponEffects:
    result = WeaponEffects(dataset_id=dataset_id, build_id=repository.build_id, entity_id=entity_id,
                           affinity=affinity, upgrade_level=level)
    if not _can_read(catalog, repository, dataset_id, permitted):
        return result
    article = catalog.article_for_member(entity_id)
    if not article:
        raise UnknownWeaponEntry
    if not _visible(catalog, article, "weapon"):
        return result.model_copy(update={"availability": "not_applicable"})
    members = catalog.member_ids.get(article, ())
    if entity_id not in members or any(catalog.article_for_member(key) != article for key in members):
        return result
    # A multi-member article can only use a row belonging to the displayed
    # member. Never substitute the default member when identity is ambiguous.
    point = reader.read(repository, members if article == entity_id else (entity_id,), affinity=affinity, level=level)
    if point is None or point.member_id != entity_id or point.revision != reader.weapon_revision:
        return result
    return result.model_copy(update={
        "availability": "available", "game_version": "1.17.1",
        "conditions": _conditions(catalog, repository, reader, point, affinity),
    })


def read_enchantable_weapons(
    catalog: CatalogService, repository: DetailReadOnlyRepository, reader: WeaponEffectReader, *,
    dataset_id: str, entity_id: str, affinity: str | None, weapon_type: int | None, limit: int,
    cursor: str | None, permitted: bool,
) -> EnchantableWeapons:
    result = EnchantableWeapons(dataset_id=dataset_id, build_id=repository.build_id, entity_id=entity_id)
    if not _can_read(catalog, repository, dataset_id, permitted):
        return result
    if catalog.article_for_member(entity_id) is None:
        raise UnknownWeaponEntry
    if entity_id not in _ENCHANTMENTS:
        return result.model_copy(update={"availability": "not_applicable"})
    kind, hand = _ENCHANTMENTS[entity_id]
    if not _visible(catalog, entity_id, kind):
        return result
    medium = repository.get_entities_many((entity_id,)).get(entity_id)
    if not _local_text(medium, entity_id, kind, repository.build_id):
        return result

    # The pinned vanilla catalog has one member per weapon. Point only to
    # configurations that can be reopened on the exact same member in W03.
    members = tuple(key for key, kinds in catalog.article_types.items()
                    if kinds == ["weapon"] and catalog.member_ids.get(key) == (key,)
                    and _visible(catalog, key, "weapon"))
    if not members:
        return result
    points = reader.enchantable(repository, members)
    if points is None:
        return result
    visible = set(members)
    groups: dict[str, set[str]] = {}
    for point in points:
        if (point.member_id not in visible or point.revision != reader.weapon_revision
                or point.affinity not in AFFINITIES):
            return result
        if _accepts(point, hand):
            groups.setdefault(point.member_id, set()).add(point.affinity)

    categories: dict[str, int | None] = {}
    for member in groups:
        value = catalog.equipment_hints.get(member, {}).get("weapon_type")
        categories[member] = value if type(value) is int and 0 <= value <= 255 else None
    matches = (member for member, options in groups.items() if (affinity is None or affinity in options)
               and (weapon_type is None or categories[member] == weapon_type))
    page = paginate(
        matches, limit=limit, cursor=cursor, build_id=repository.build_id, group="enchantable-weapons",
        key=lambda member: (len(member), member),
        filter_hash_value=filter_hash((
            dataset_id, repository.manifest["database_sha256"], reader.weapon_revision,
            entity_id, hand, affinity, weapon_type, limit,
        )),
    )
    items = tuple(EnchantableWeapon(
        entity_id=member, member_id=member, name=catalog.article_names[member],
        name_en=catalog.article_names_en.get(member), weapon_type=categories[member],
        affinities=(affinity,) if affinity else tuple(a for a in AFFINITIES if a in groups[member]),
    ) for member in page.items)
    options = {a for values in groups.values() for a in values}
    return result.model_copy(update={
        "availability": "available" if page.total else "empty", "game_version": "1.17.1",
        "hand": hand, "source_revision": reader.weapon_revision, "total": page.total,
        "affinities": tuple(a for a in AFFINITIES if a in options),
        "weapon_types": tuple(sorted({v for v in categories.values() if v is not None})),
        "items": items, "next_cursor": page.next_cursor,
    })
