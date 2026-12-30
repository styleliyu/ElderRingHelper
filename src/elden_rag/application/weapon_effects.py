"""Local weapon actions and the two directions of recorded enchantment conditions."""
from __future__ import annotations

from dataclasses import dataclass, field
import re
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
from elden_rag.storage.weapon_matrix import AFFINITIES, vanilla_matrix_version, weapon_display_allowed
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
_WEAPON_ID = r"^er:weapon:[1-9][0-9]{0,9}$"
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


def _active_item(row: dict[str, Any] | None, key: str, kind: str, build: str) -> bool:
    if not isinstance(row, dict) or not _local_record(row) or not weapon_display_allowed(row):
        return False
    _, family, number = key.split(":")
    return (row.get("build_id") == build and row.get("entity_id") == key and row.get("entity_type") == kind
            and row.get("context", "shared") == "shared"
            and (kind != "weapon" or row.get("subcategory") not in ("shield", "arrow", "bolt", "ammo"))
            and row.get("game_id") == f"{_GAME_TABLES[family]}:{number}")


def _local_text(row: dict[str, Any] | None, key: str, kind: str, build: str) -> bool:
    if row is None or not _active_item(row, key, kind, build):
        return False
    refs = row.get("source_refs")
    return (
        row.get("verification_status") == "verified_by_game_id"
        and isinstance(row.get("description"), str) and row["description"].strip() != ""
        and isinstance(refs, (list, tuple)) and len(refs) == len(_SOURCES)
        and all(_local_source(ref) and ref.get("game_version") == _GAME_BUILD and weapon_display_allowed(ref)
                for ref in refs)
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


def _listed_text(
    catalog: CatalogService, row: dict[str, Any] | None, key: str, kind: str, build: str,
) -> bool:
    return (row is not None and _visible(catalog, key, kind) and _local_text(row, key, kind, build)
            and row.get("name_zh", catalog.article_names[key]) == catalog.article_names[key])


def _standalone(catalog: CatalogService, member: str) -> bool:
    return (isinstance(member, str) and re.fullmatch(_WEAPON_ID, member) is not None
            and catalog.member_ids.get(member) == (member,) and _visible(catalog, member, "weapon"))


def _standalone_weapons(catalog: CatalogService) -> tuple[str, ...]:
    return tuple(key for key, kinds in catalog.article_types.items()
                 if kinds == ["weapon"] and _standalone(catalog, key))


def _can_read(
    catalog: CatalogService, repository: DetailReadOnlyRepository, dataset_id: str, permitted: bool,
) -> bool:
    return (permitted is True and dataset_id == "eldenring" and catalog.repository is repository
            and catalog.build_id == repository.build_id and not getattr(catalog, "_closed", False)
            and vanilla_matrix_version(repository) == "1.17.1")


@dataclass(slots=True)
class _OptionEvidence:
    """Shared only by the candidate affinities of one level in one request."""

    rows: dict[str, dict[str, Any] | None] = field(default_factory=dict)
    combat: bool | None = None

    def entities(self, repo: DetailReadOnlyRepository, keys: tuple[str, ...]) -> dict[str, dict[str, Any] | None]:
        missing = tuple(dict.fromkeys(key for key in keys if key not in self.rows))
        if missing:
            fetched = repo.get_entities_many(missing)
            self.rows.update((key, fetched.get(key)) for key in missing)
        return self.rows

    def ash_current(self, catalog: CatalogService, choice: AshOption, build: str) -> bool:
        ash, skill = choice.id, choice.skill_id
        return (_visible_skill_member(catalog, skill) and catalog.member_ids.get(ash) == (ash,)
                and _listed_text(catalog, self.rows.get(ash), ash, "ash_of_war", build)
                and _ash_skill_text(self.rows.get(skill), skill, build))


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
    evidence: _OptionEvidence | None = None,
) -> tuple[AshOption, ...] | None:
    member = point.member_id
    try:
        active = f"er:skill:{point.skill_id}"
        build = repo.build_id
        kind = "shield" if catalog.article_types.get(member) == ["shield"] else "weapon"

        def current() -> bool:
            return (catalog.repository is repo and catalog.build_id == repo.build_id == build
                    and not getattr(catalog, "_closed", False) and vanilla_matrix_version(repo) == "1.17.1"
                    and catalog.member_ids.get(member) == (member,) and _visible(catalog, member, kind)
                    and _visible_skill_member(catalog, active)
                    and point.matches(member, point.affinity, point.upgrade_level, reader.weapon_revision))

        if not current():
            return None
        pairs = reader.compatible_ashes(repo, point)
        if not isinstance(pairs, tuple) or any(not isinstance(pair, tuple) for pair in pairs):
            return None
        if not pairs:
            return () if current() else None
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

        keys = (*selected, *selected.values())
        evidence = evidence or _OptionEvidence()
        evidence.entities(repo, keys)
        return options if current() and all(evidence.ash_current(catalog, item, build) for item in options) else None
    except (AttributeError, KeyError, OSError, RuntimeError, TypeError, ValueError, sqlite3.Error):
        return None


def _conditions(
    catalog: CatalogService, repo: DetailReadOnlyRepository, reader: WeaponEffectReader,
    point: WeaponEffectPoint, *, evidence: _OptionEvidence | None = None,
) -> WeaponConditions | None:
    """Both callers have checked the point against their requested member, level and affinity."""
    member = point.member_id
    skill = f"er:skill:{point.skill_id}"
    targets = _targets(point)
    spells = {
        key: kind for key, kind in WEAPON_SPELLS.items() if point.spell_scaling is not None
        and ((point.sorcery and kind == "sorcery") or (point.incantation and kind == "incantation"))
    }
    requested = (member, skill, *(targets | spells))
    comparison = evidence is not None
    evidence = evidence or _OptionEvidence()
    rows = evidence.entities(repo, requested)
    weapon = rows.get(member)

    # Missing text can leave independent parameter flags usable. An explicit
    # withdrawal on an existing source invalidates the entire result.
    def active_weapon() -> bool:
        if weapon is None or not _active_item(weapon, member, "weapon", repo.build_id):
            return False
        if (member in catalog.article_names
                and weapon.get("name_zh", catalog.article_names[member]) != catalog.article_names[member]):
            return False
        refs = weapon.get("source_refs", ())
        return isinstance(refs, (list, tuple)) and all(
            isinstance(ref, dict) and _local_record(ref) and weapon_display_allowed(ref) for ref in refs
        )

    if not active_weapon():
        return None
    verified_weapon = _local_text(weapon, member, "weapon", repo.build_id)

    def listed(key: str, kind: str) -> bool:
        return _listed_text(catalog, rows.get(key), key, kind, repo.build_id)

    motion = point.same_motion and verified_weapon
    bindings = repo.skill_bindings({member}, incoming=False, compatible=False)
    slot = bindings[0] if bindings and len(bindings) == 1 else None
    bound = (slot is not None and slot.weapon_id == member and slot.hit.mode == "default"
             and slot.hit.skill_id == skill and slot.hit.ash_id is None and listed(skill, "skill"))
    ashes = None
    if verified_weapon and bound and slot.replaceable is True and slot.replacement_basis == "slot":
        ashes = _ash_options(catalog, repo, reader, point, evidence)
    keys = [key for key, kind in targets.items() if (kind != "talisman" or motion) and listed(key, kind)]
    casting = [key for key, kind in spells.items() if verified_weapon and listed(key, kind)]
    # The level comparison only needs eligible media IDs, never spell costs
    # or power estimates. Keep the visibility and hand checks above.
    costs = read_spell_costs(repo, list(dict.fromkeys(keys + casting))) if verified_weapon and not comparison else {}
    bonuses = reader.spell_bonuses(repo, tuple(costs)) if costs else {}

    def link(key: str) -> EffectLink:
        return EffectLink(
            id=key, name=catalog.article_names[key], name_en=catalog.article_names_en.get(key),
            coating=coating_for(key) if verified_weapon and key in _ENCHANTMENTS else None,
            spell_cost=costs.get(key), spell_bonus=bonuses.get(key),
        )

    combat = False
    if point.two_hand and _visible(catalog, _COMBAT, "mechanic"):
        if evidence.combat is None:
            evidence.combat = _has_combat_rule(repo)
        combat = evidence.combat
    # Optional reads can outlive a catalog or evidence change. Recheck the
    # retained rows without another SQL scan.
    if not active_weapon() or verified_weapon and not _local_text(weapon, member, "weapon", repo.build_id):
        return None
    if bound and not listed(skill, "skill"):
        bound, ashes = False, None
    if ashes is not None and not _visible_skill_member(catalog, skill):
        ashes = None
    if ashes and not comparison and not all(evidence.ash_current(catalog, item, repo.build_id) for item in ashes):
        ashes = None
    keys = [key for key in keys if listed(key, targets[key])]
    casting = [key for key in casting if listed(key, spells[key])]
    if combat and _visible(catalog, _COMBAT, "mechanic"):
        keys.append(_COMBAT)
    return WeaponConditions(
        member_id=member, source_revision=point.revision, can_enchant=point.enhance,
        paired=point.paired, two_hand=point.two_hand, sorcery=point.sorcery, incantation=point.incantation,
        same_motion=motion, skill_id=skill if bound else None, ashes=ashes,
        attack_scaling=point.attack_scaling if verified_weapon else None,
        status_scaling=point.status_scaling if verified_weapon else None,
        spell_scaling=point.spell_scaling if verified_weapon else None,
        casting_spells=tuple(link(key) for key in casting if key in costs and key in bonuses) or None,
        two_hand_eligible=True if verified_weapon and point.two_hand_eligible and _COMBAT in keys else None,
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
    if (entity_id not in members or article not in members or len(set(members)) != len(members)
            or any(catalog.article_for_member(key) != article for key in members)):
        return result
    # A multi-member article can only use a row belonging to the displayed
    # member. Never substitute the default member when identity is ambiguous.
    point = reader.read(repository, members if article == entity_id else (entity_id,), affinity=affinity, level=level)
    if point is None or not point.matches(entity_id, affinity, level, reader.weapon_revision):
        return result
    conditions = _conditions(catalog, repository, reader, point)
    if (conditions is None or not _can_read(catalog, repository, dataset_id, permitted)
            or result.build_id != repository.build_id
            or not _visible(catalog, article, "weapon") or catalog.member_ids.get(article) != members
            or catalog.article_for_member(entity_id) != article):
        return result
    return result.model_copy(update={"availability": "available", "game_version": "1.17.1", "conditions": conditions})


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
    if not _listed_text(catalog, medium, entity_id, kind, result.build_id):
        return result
    medium_name = catalog.article_names[entity_id]

    # The pinned vanilla catalog has one member per weapon. Point only to
    # configurations that can be reopened on the exact same member in W03.
    members = _standalone_weapons(catalog)
    if not members:
        return result
    points = reader.enchantable(repository, members)
    if points is None:
        return result
    visible = set(members)
    groups: dict[str, set[str]] = {}
    seen = set()
    for point in points:
        coordinate = point.member_id, point.affinity
        if (point.member_id not in visible
                or not point.matches(point.member_id, point.affinity, 0, reader.weapon_revision)
                or coordinate in seen):
            return result
        seen.add(coordinate)
        if _accepts(point, hand):
            groups.setdefault(point.member_id, set()).add(point.affinity)

    # A verified parameter cannot vouch for a withdrawn weapon article. Rebind
    # every returned member before computing totals, filter options or cursors.
    weapons = repository.get_entities_many(tuple(groups)) if groups else {}
    categories: dict[str, int | None] = {}
    for member in groups:
        if (not _listed_text(catalog, weapons.get(member), member, "weapon", result.build_id)
                or catalog.member_ids.get(member) != (member,)):
            return result
        value = catalog.equipment_hints.get(member, {}).get("weapon_type")
        categories[member] = value if type(value) is int and 0 <= value <= 255 else None
    if (not _can_read(catalog, repository, dataset_id, permitted) or repository.build_id != result.build_id
            or not _listed_text(catalog, medium, entity_id, kind, result.build_id)
            or catalog.article_names[entity_id] != medium_name or _standalone_weapons(catalog) != members):
        return result
    matches = (member for member, options in groups.items() if (affinity is None or affinity in options)
               and (weapon_type is None or categories[member] == weapon_type))
    page = paginate(
        matches, limit=limit, cursor=cursor, build_id=repository.build_id, group="enchantable-weapons",
        key=lambda member: (len(member), member),
        filter_hash_value=filter_hash((
            dataset_id, repository.manifest["database_sha256"], reader.weapon_revision,
            entity_id, medium_name, hand, affinity, weapon_type, limit,
            tuple((key, categories[key], sorted(groups[key])) for key in sorted(groups)),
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
