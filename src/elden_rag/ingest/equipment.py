"""Versioned equipment values from already validated, allow-listed Param rows.

These are intrinsic equipment values, without player scaling bonuses, buffs,
target defence, motion values or PvP effect modifiers. Raw layers remain intact.
"""

from __future__ import annotations

from collections.abc import Callable, Mapping
from typing import Any

from elden_rag.domain.detail_mechanics import EQUIPMENT_PROJECTION_VERSION, ParamSourceRef


AFFINITIES = (
    "standard", "heavy", "keen", "quality", "fire", "flame_art", "lightning",
    "sacred", "magic", "cold", "poison", "blood", "occult",
)
ATTACK_FIELDS = dict(zip(
    ("physical", "magic", "fire", "lightning", "holy"),
    ("Physics", "Magic", "Fire", "Thunder", "Dark"), strict=True,
))
ATTRIBUTE_FIELDS = dict(zip(
    ("strength", "dexterity", "intelligence", "faith", "arcane"),
    ("Strength", "Agility", "Magic", "Faith", "Luck"), strict=True,
))
STATUS_FIELDS = {
    "poison": "poizonAttackPower", "scarlet_rot": "diseaseAttackPower",
    "bleed": "bloodAttackPower", "frost": "freezeAttackPower",
    "sleep": "sleepAttackPower", "madness": "madnessAttackPower",
    "death_blight": "curseAttackPower",
}
ARMOR_CUT_FIELDS = {
    "physical": "neutral", "slash": "slash", "strike": "blow", "pierce": "thrust",
    "magic": "magic", "fire": "fire", "lightning": "thunder", "holy": "dark",
}
RESISTANCE_FIELDS = {
    "poison": "Poison", "scarlet_rot": "Disease", "bleed": "Blood",
    "death_blight": "Curse", "frost": "Freeze", "sleep": "Sleep", "madness": "Madness",
}


def _number(values: Mapping[str, Any], field: str) -> float | None:
    value = values.get(field)
    return float(value) if isinstance(value, (int, float)) and not isinstance(value, bool) else None


def _multiply(left: float | None, right: float | None) -> float | None:
    return None if left is None or right is None else left * right


def _sources(refs: list[ParamSourceRef]) -> list[dict[str, Any]]:
    unique = {(ref.table, ref.record_id): ref for ref in refs}
    return [unique[key].model_dump(mode="json") for key in sorted(unique)]


def project_equipment(
    row: Any,
    kind: str,
    tables: Mapping[str, Any],
    source_ref: Callable[[str, str], ParamSourceRef],
    *,
    include_affinities: bool = True,
) -> dict[str, Any]:
    """Keep complete, separately sourced variant rows inside the existing JSON."""
    if kind == "armor":
        values = row.values
        cuts = {
            key: None if (rate := _number(values, prefix + "DamageCutRate")) is None
            else round((1 - rate) * 100, 1)
            for key, prefix in ARMOR_CUT_FIELDS.items()
        }
        poise = _number(values, "toughnessCorrectRate")
        return {
            "schema_version": EQUIPMENT_PROJECTION_VERSION,
            "rows": [{
                "upgrade_level": None, "affinity": None,
                "weight": _number(values, "weight"),
                "defense": {
                    key: _number(values, "defense" + suffix)
                    for key, suffix in {**ATTACK_FIELDS, "slash": "Slash", "strike": "Blow", "pierce": "Thrust"}.items()
                },
                "damage_negation": cuts,
                "resistances": {key: _number(values, "resist" + suffix) for key, suffix in RESISTANCE_FIELDS.items()},
                "poise": None if poise is None else round(poise * 1000),
                "not_applicable_fields": ["attack_power", "requirements", "scaling_coefficients", "status_buildup", "guard_absorption", "guard_boost", "upgrade_level", "affinity"],
                "source_refs": _sources([source_ref("EquipParamProtector", row.record_id)]),
            }],
            "custom_variants": [],
        }

    weapon_id = int(row.record_id)
    values = row.values
    # The two vanilla flags gate affinities. Existing dummy variant rows on
    # unique weapons must never become selectable just because their IDs exist.
    can_infuse = kind != "ammo" and values.get("gemMountType") in (1, 2) and values.get("disableGemAttr") == 0
    candidates = [("standard" if kind != "ammo" and include_affinities else None, row)]
    if can_infuse and include_affinities:
        for index, affinity in enumerate(AFFINITIES[1:], start=1):
            variant = tables["EquipParamWeapon"].rows.get(str(weapon_id + index * 100))
            if variant is not None:
                candidates.append((affinity, variant))
    rows = []
    for affinity, variant in candidates:
        base = variant.values
        reinforce_id = base.get("reinforceTypeId")
        if not isinstance(reinforce_id, int):
            continue
        for level in range(26 if kind != "ammo" else 1):
            reinforcement = tables["ReinforceParamWeapon"].rows.get(str(reinforce_id + level))
            if reinforcement is None:
                break
            rates = reinforcement.values
            refs = [source_ref("EquipParamWeapon", variant.record_id), source_ref("ReinforceParamWeapon", reinforcement.record_id)]
            status = dict.fromkeys(STATUS_FIELDS, 0.0)
            missing_effect = False
            for slot in range(3):
                effect_id = base.get(f"spEffectBehaviorId{slot}")
                if effect_id in (-1, 0):
                    continue
                offset = rates.get(f"spEffectId{slot + 1}")
                if not isinstance(effect_id, int) or not isinstance(offset, int):
                    missing_effect = True
                    continue
                effect = tables["SpEffectParam"].rows.get(str(effect_id + offset))
                if effect is None:
                    missing_effect = True
                    continue
                refs.append(source_ref("SpEffectParam", effect.record_id))
                for key, field in STATUS_FIELDS.items():
                    amount = _number(effect.values, field)
                    status[key] = None if amount is None or status[key] is None else status[key] + amount
            if missing_effect:
                status = dict.fromkeys(status)
            guard_prefixes = {"physical": ("phys", "physics"), "magic": ("mag", "magic"), "fire": ("fire", "fire"), "lightning": ("thun", "thunder"), "holy": ("dark", "dark")}
            rows.append({
                "upgrade_level": None if kind == "ammo" else level,
                "affinity": affinity,
                "weight": _number(base, "weight"),
                "attack_power": {key: _multiply(_number(base, "attackBase" + suffix), _number(rates, suffix.lower() + "AtkRate")) for key, suffix in ATTACK_FIELDS.items()},
                "requirements": {key: _number(base, "proper" + suffix) for key, suffix in ATTRIBUTE_FIELDS.items()},
                "scaling_coefficients": {key: _multiply(_number(base, "correct" + suffix), _number(rates, "correct" + suffix + "Rate")) / 100 if _multiply(_number(base, "correct" + suffix), _number(rates, "correct" + suffix + "Rate")) is not None else None for key, suffix in ATTRIBUTE_FIELDS.items()},
                "guard_absorption": {key: _multiply(_number(base, prefix + "GuardCutRate"), _number(rates, rate_prefix + "GuardCutRate")) for key, (prefix, rate_prefix) in guard_prefixes.items()},
                "guard_boost": _multiply(_number(base, "staminaGuardDef"), _number(rates, "staminaGuardDefRate")),
                "status_buildup": status,
                "not_applicable_fields": ["defense", "damage_negation", "resistances", "poise"],
                "source_refs": _sources(refs),
            })
    custom_variants = []
    for custom in tables["EquipParamCustomWeapon"].rows.values():
        if custom.values.get("baseWepId") != weapon_id:
            continue
        level = custom.values.get("reinforceLv")
        custom_variants.append({
            "variant_id": custom.record_id, "gem_id": custom.values.get("gemId"),
            "upgrade_level": level, "affinity": "standard",
            "mapped": any(value["upgrade_level"] == level and value["affinity"] == "standard" for value in rows),
            "source_refs": _sources([source_ref("EquipParamCustomWeapon", custom.record_id)]),
        })
    return {"schema_version": EQUIPMENT_PROJECTION_VERSION, "rows": rows, "custom_variants": sorted(custom_variants, key=lambda value: value["variant_id"])}
