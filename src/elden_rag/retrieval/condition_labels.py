"""English display labels for resolved conditions, independent of the query wording."""
from __future__ import annotations

from collections.abc import Mapping
from typing import Any, Literal

from elden_rag.domain.equipment import NumericPredicate
from elden_rag.retrieval.acquisition_language import region_names
from elden_rag.retrieval.condition_targets import ConditionTarget


_FIELDS = {
    "weight": "Weight", "fp_cost": "FP cost", "stamina_cost": "Stamina cost",
    **{f"requirements.{name}": f"{name.title()} requirement"
       for name in ("strength", "dexterity", "intelligence", "faith", "arcane")},
    **{f"status_buildup.{key}": f"{name} buildup" for key, name in (
        ("bleed", "Bleed"), ("frost", "Frostbite"), ("poison", "Poison"),
        ("scarlet_rot", "Scarlet Rot"), ("sleep", "Sleep"),
        ("madness", "Madness"), ("death_blight", "Death Blight"),
    )},
}
_COMPARISONS = {"lt": "<", "gt": ">", "eq": "=", "le": "≤", "ge": "≥"}
_TYPES = {
    "weapon": "Weapon", "shield": "Shield", "armor": "Armor", "talisman": "Talisman",
    "sorcery": "Sorcery", "incantation": "Incantation", "spirit_ash": "Spirit Ash",
    "ash_of_war": "Ash of War", "skill": "Skill", "item": "Item", "consumable": "Consumable",
    "material": "Material", "class": "Class",
}
_WEAPONS = {
    1: "Dagger", 3: "Straight Sword", 5: "Greatsword", 7: "Colossal Sword",
    9: "Curved Sword", 11: "Curved Greatsword", 13: "Katana", 14: "Twinblade",
    15: "Thrusting Sword", 16: "Heavy Thrusting Sword", 17: "Axe", 19: "Greataxe",
    21: "Hammer", 23: "Great Hammer", 24: "Flail", 25: "Spear", 28: "Great Spear",
    29: "Halberd", 31: "Reaper", 33: "Unarmed", 35: "Fist", 37: "Claw", 39: "Whip",
    41: "Colossal Weapon", 50: "Light Bow", 51: "Bow", 53: "Greatbow", 55: "Crossbow",
    56: "Ballista", 57: "Glintstone Staff", 61: "Sacred Seal", 65: "Small Shield",
    67: "Medium Shield", 69: "Greatshield", 87: "Torch", 88: "Hand-to-Hand",
    89: "Perfume Bottle", 90: "Thrusting Shield", 91: "Throwing Blade", 92: "Backhand Blade",
    93: "Light Greatsword", 94: "Great Katana", 95: "Beast Claw",
}
_SLOTS = {"head": "Head armor", "body": "Chest armor", "arms": "Arm armor", "legs": "Leg armor"}
_AFFINITIES = frozenset({
    "standard", "heavy", "keen", "quality", "fire", "flame_art", "lightning",
    "sacred", "magic", "cold", "poison", "blood", "occult",
})
_METHODS = {
    "merchant": "Sold by a merchant", "enemy_drop": "Enemy drop", "boss_reward": "Boss reward",
    "chest": "Chest", "pickup": "Pickup", "quest_reward": "Quest reward",
    "remembrance_exchange": "Remembrance exchange",
}
EFFECT_LABELS_EN = {
    "hp": "Restores HP", "fp": "Restores FP", "jump": "Boosts jump attacks",
    "charge": "Boosts charged attacks", "critical": "Boosts critical hits",
    "guard_counter": "Boosts guard counters", "skill": "Boosts skill damage",
    "sorcery": "Boosts sorcery power", "incantation": "Boosts incantation power",
}


def chip(identifier: str, label: str, english: str | None) -> dict[str, str]:
    return {"id": identifier, "label": label, **({"label_en": english} if english else {})}


def target_chip(target: ConditionTarget) -> dict[str, str]:
    if target.weapon_types:
        names = [_WEAPONS.get(code) for code in target.weapon_types]
    elif target.armor_slots:
        names = [_SLOTS.get(slot) for slot in target.armor_slots]
    else:
        names = [_TYPES.get(kind) for kind in target.entity_types]
    # A partial name would silently omit a member of the union.
    english = " or ".join(name for name in names if name) if all(names) else None
    return chip("type", target.label, english)


def _number(value: float) -> str:
    return str(value).removesuffix(".0")


def numeric_label(
    predicate: NumericPredicate, *, bound: Literal["ge", "le"] | None = None,
) -> str | None:
    field = _FIELDS.get(predicate.field)
    if not field:
        return None
    value = _number(predicate.value)
    if predicate.operator == "between" and predicate.upper is not None:
        # A one-sided bound is encoded as a range. Keep the parser's choice
        # so a literal endpoint equal to a sentinel remains visible.
        upper = _number(predicate.upper)
        if bound == "ge":
            return f"{field} ≥ {value}"
        if bound == "le":
            return f"{field} ≤ {upper}"
        return f"{value} ≤ {field} ≤ {upper}"
    if predicate.operator == "not_gt":
        return f"{field} ≤ {value} (unknown allowed)"
    sign = _COMPARISONS.get(predicate.operator)
    return f"{field} {sign} {value}" if sign else None


def _region_name_en(value: str) -> str:
    names = region_names(value)
    if not names:
        return value
    key = names[0]
    # Prefer the full English name over a catalogue abbreviation such as "weeping".
    for alias in names[1:]:
        if alias.isascii() and len(alias) > len(key):
            return alias
    return " ".join(word if word in {"of", "the"} else word.capitalize() for word in key.split())


def qualifier_chip(item: dict[str, str], selected: Mapping[str, Any]) -> dict[str, str]:
    if item.get("label_en"):
        return item
    key = item["id"]
    english = None
    if key == "equipment:level" and type(level := selected.get("upgrade_level")) is int:
        english = f"Upgrade level +{level}"
    elif key == "equipment:affinity" and (affinity := selected.get("affinity")) in _AFFINITIES:
        english = affinity.replace("_", " ").title() + " affinity"
    elif key == "route:price" and isinstance(price := selected.get("price"), Mapping):
        sign = _COMPARISONS.get(price.get("operator"))
        value = price.get("value")
        if sign and type(value) is int:
            english = f"Price {sign} {value} " + ("rune" if value == 1 else "runes")
    elif key == "route:method":
        english = _METHODS.get(selected.get("method"))
    elif key == "route:region" and isinstance(region := selected.get("region"), str) and region:
        english = f"Region “{_region_name_en(region)}”"
    elif key == "route:location" and isinstance(place := selected.get("location"), str) and place:
        english = f"Location contains “{place}”"
    elif key == "route:prerequisite":
        prerequisite = selected.get("prerequisite")
        if prerequisite is True:
            english = "Documented prerequisite"
        elif isinstance(prerequisite, str) and prerequisite:
            english = f"Prerequisite is “{prerequisite}”"
    return {**item, "label_en": english} if english else item
