"""Direct worn effects from the verified local 1.17.1 equipment and effect tables."""
from __future__ import annotations

from collections.abc import Mapping
import math
from typing import TYPE_CHECKING, Literal

from pydantic import Field

from elden_rag.application.wearable_traits import WearableTrait, wearable_traits
from elden_rag.domain.p0 import StrictModel

if TYPE_CHECKING:
    from elden_rag.storage.wearable_effects import WearingSource


class WearableModifiers(StrictModel):
    scope: Literal["passive", "partial", "conditional", "unverified", "none"]
    stats_confirmed: bool = False
    traits: tuple[WearableTrait, ...] = ()
    attributes: dict[str, int] = Field(default_factory=dict)
    resistances: dict[str, int] = Field(default_factory=dict)
    damage_rates_pve: dict[str, float] = Field(default_factory=dict)
    damage_rates_pvp: dict[str, float] = Field(default_factory=dict)
    poise_damage_rate: float | None = None
    equip_load_rate: float | None = None
    hp_rate: float | None = None
    fp_rate: float | None = None
    stamina_rate: float | None = None


_ATTRIBUTES = {
    "vigor": "LifeForce", "mind": "Willpower", "endurance": "Endure", "strength": "Strength",
    "dexterity": "Dexterity", "intelligence": "Magic", "faith": "Faith", "arcane": "Luck",
}
_RESISTS = {
    "poison": "Poison", "scarlet_rot": "Disease", "bleed": "Blood", "frost": "Freeze",
    "sleep": "Sleep", "madness": "Madness", "death_blight": "Curse",
}
_DAMAGE = {
    "physical": ("neutral", "Physics"), "slash": ("slash", "Physics"),
    "strike": ("blow", "Physics"), "pierce": ("thrust", "Physics"),
    "magic": ("magic", "Magic"), "fire": ("fire", "Fire"),
    "lightning": ("thunder", "Thunder"), "holy": ("dark", "Dark"),
}

# These nine members have unresolved combat effects. Only their contribution
# to character attributes, load and resource caps has been independently ruled out.
_STATS_REVIEW = {
    "er:accessory:8190": ("20381900",),
    "er:protector:5160000": ("6516000",),
    "er:protector:5160100": ("6516000",),
    "er:protector:5160200": ("6516000",),
    "er:protector:5160300": ("6516000",),
    "er:protector:970000": ("6097000", "6097001"),
    "er:protector:970100": ("6097010", "6097011"),
    "er:protector:970200": ("6097020", "6097021"),
    "er:protector:970300": ("6097030", "6097031"),
}
_REVIEWED_CYCLES = {"6516000": "6516001", "20381900": "20381901"}
_NEUTRAL_STATS = {
    **{f"add{name}Status": "0" for name in (*_ATTRIBUTES.values(), "Vitality")},
    "equipWeightChangeRate": "1", "allItemWeightChangeRate": "1",
    "maxHpRate": "1", "maxMpRate": "1", "maxStaminaRate": "1",
    "stateInfo": "0", "conditionHp": "-1", "conditionHpRate": "-1",
    "replaceSpEffectId": "-1", "atkOccurrenceSpEffectId": "-1", "accumuOverFireId": "-1",
    "applyIdOnGetSoul": "0", "spiritDeathSpEffectId": "0",
    **{f"invocationConditionsStateChange{i}": "0" for i in range(1, 4)},
}


def _stats_confirmed(source: WearingSource) -> bool:
    expected = _STATS_REVIEW[source.member_id]
    if tuple(row["id"] for row in source.effects) != expected:
        return False
    children = {_REVIEWED_CYCLES[key] for key in expected if key in _REVIEWED_CYCLES}
    if set(source.linked_effects) != children or any(
        source.linked_effects[key]["id"] != key for key in children
    ):
        return False
    # Casting-only dexterity on Beloved Stardust is not addDexterityStatus.
    for row in (*source.effects, *source.linked_effects.values()):
        if (row["cycleOccurrenceSpEffectId"] != _REVIEWED_CYCLES.get(row["id"], "-1")
                or any(row[field] != neutral for field, neutral in _NEUTRAL_STATS.items())):
            return False
    return True


# Reviewed SpEffectParam rows, reached by the item's own refId or resident slots.
# The same fields on a critical hit, guard, HP threshold or cycled effect have
# different semantics. No child effect is traversed here.
_TALISMANS = {
    # Medallions, load limits, seals and heirlooms.
    310000, 310010, 310020, 310100, 310110, 310120, 310200, 310210, 310220,
    310300, 310310, 310320, 310400, 310410, 310420, 310500, 310510, 310600,
    310700, 310800, 310900, 312200, 312210, 312500, 20370000, 20370100, 20370200, 20380200,
    # Resistances and incoming poise damage.
    311600, 311610, 311700, 311710, 311800, 311810, 311900, 311910,
    312000, 312010, 312100, 20370400, 20370500, 20370600, 20370800,
    # Incoming damage penalties and the Primal Glintstone Blade HP penalty.
    320000, 320100, 320200, 320300, 330800, 340700, 360600, 20380100, 20382404,
    # Dragoncrests, drakes and Golden Braid.
    340000, 340010, 340020, 340030, 340100, 340110, 340120, 340200, 340210, 340220,
    340300, 340310, 340320, 340400, 340410, 340420, 340500, 340510, 340520,
    20370900, 20371000, 20371100, 20371200, 20371300,
}
# Four pieces share 6516000. Its stacking behavior is unresolved, so none
# contributes that effect to the calculated total.
_ARMOR = {
    6051000, 6074000, 6074100, 6081010, 6083000, 6083100, 6083200, 6083300,
    6083400, 6087200, 6091000, 6091100, 6096000, 6096100, 6096300, 6099000,
    6100000, 6106000, 6108000, 6108100, 6108200, 6108300, 6108400, 6108500,
    6109000, 6160000, 6175000, 6182000, 6188000, 6189000, 6190000, 6190100,
    6190200, 6191000, 6192000, 6503000, 6503001, 6506000, 6518000, 6518400,
    6521000, 6525000, 6525200, 6525300, 6527200, 6529000, 6530000, 6533000,
    6534010, 6534011, 6534012,
}
# These also affect specific attacks, casting, flasks or dodging. Only the
# independent attribute, resource, resistance and incoming damage terms count.
_PARTIAL = {
    312500, 320000, 320100, 320200, 320300, 330800, 340700, 20380100, 20382404,
    6106000, 6109000, 6190000, 6190100, 6190200, 6191000, 6192000, 6521000,
    6525000, 6525200, 6525300, 6527200, 6529000, 6534010, 6534011, 6534012,
}
_CONDITIONAL = {
    311100, 312300, 312310, 320400, 320500, 320600, 320700, 320800, 320810,
    320900, 321100, 321200, 321300, 321400, 321500, 321600, 321700, 321800,
    321900, 322000, 322100, 322200, 340600, 340800, 340900, 341000, 341100,
    350300, 350400, 350500, 350600, 360100, 360400, 360700, 361100,
    20380300, 20380400, 20380500, 20380600, 20380900, 20381000, 20381100,
    20381200, 20381300, 20381400, 20381600, 20381700, 20381800, 20382000,
    20382200, 20382300, 6021000, 6021010, 6021020, 6021030, 6021110,
    6068000, 6069000, 6069010, 6069020, 6069030, 6093010, 6201000, 6202000,
    6500010, 6508000, 6523010, 6525330,
}


def _rate(row: Mapping[str, str], field: str) -> float:
    value = float(row[field])
    if not math.isfinite(value) or not 0 < value <= 2:
        raise ValueError("invalid worn effect rate")
    return value


def _multiplier(row: Mapping[str, str], field: str) -> float | None:
    value = _rate(row, field)
    return value if value != 1 else None


def _damage_rates(row: Mapping[str, str], attacker: Literal["Enemy", "Player"]) -> dict[str, float]:
    rates = {}
    for key, (cut, channel) in _DAMAGE.items():
        common = _rate(row, cut + "DamageCutRate")
        specific = _rate(row, f"def{attacker}DmgCorrectRate_{channel}")
        if common != 1 and specific != 1:
            raise ValueError("overlapping damage rates")
        if common != 1 or specific != 1:
            rates[key] = common * specific
    return rates


def _passive(effect_id: int, row: Mapping[str, str]) -> WearableModifiers:
    # Crucible feathers also grant dodge frames. The all-crucibles variant
    # keeps its critical-only reduction on a separate, excluded resident row.
    state = {340700: "290", 20380100: "473", 20382404: "290"}.get(effect_id, "0")
    if (row["conditionHp"] != "-1" or row["conditionHpRate"] != "-1" or row["effectEndurance"] != "-1"
            or row["effectTargetSelf"] != "1" or row["effectTargetPlayer"] != "1" or row["stateInfo"] != state):
        return WearableModifiers(scope="unverified")
    stats = {key: int(row[f"add{name}Status"]) for key, name in _ATTRIBUTES.items()}
    resists = {key: int(row[f"change{name}ResistPoint"]) for key, name in _RESISTS.items()}
    return WearableModifiers(
        scope="partial" if effect_id in _PARTIAL else "passive",
        attributes={key: value for key, value in stats.items() if value},
        resistances={key: value for key, value in resists.items() if value},
        damage_rates_pve=_damage_rates(row, "Enemy"),
        damage_rates_pvp=_damage_rates(row, "Player"),
        poise_damage_rate=_multiplier(row, "toughnessDamageCutRate"),
        equip_load_rate=_multiplier(row, "equipWeightChangeRate"),
        hp_rate=_multiplier(row, "maxHpRate"),
        fp_rate=_multiplier(row, "maxMpRate"),
        stamina_rate=_multiplier(row, "maxStaminaRate"),
    )


def wearable_modifiers(source: WearingSource, description: str | None = None) -> WearableModifiers:
    """The source reader has checked the member, table revisions and direct bindings."""
    if source.entity_type == "armor" and source.member_id.startswith("er:protector:"):
        allowed = _ARMOR
        if not source.effects:
            return WearableModifiers(scope="none")
    elif source.entity_type == "talisman" and source.member_id.startswith("er:accessory:"):
        allowed = _TALISMANS
    else:
        return WearableModifiers(scope="unverified")
    try:
        rows = [(int(row["id"]), row) for row in source.effects]
        direct = [(key, row) for key, row in rows if key in allowed]
        if len(direct) > 1 or len({key for key, _ in rows}) != len(rows):
            return WearableModifiers(scope="unverified")
        traits = wearable_traits(source, description)
        if source.member_id in _STATS_REVIEW:
            return WearableModifiers(scope="unverified", stats_confirmed=_stats_confirmed(source), traits=traits)
        if len(direct) == 1:
            modifiers = _passive(*direct[0])
            if modifiers.scope != "unverified" and traits:
                return modifiers.model_copy(update={"traits": traits})
            return modifiers
        if any(key in _CONDITIONAL for key, _ in rows) or any(t.condition for t in traits):
            return WearableModifiers(scope="conditional", traits=traits)
        if traits:
            return WearableModifiers(scope="partial", traits=traits)
    except (KeyError, TypeError, ValueError, OverflowError):
        return WearableModifiers(scope="unverified")
    return WearableModifiers(scope="unverified")
