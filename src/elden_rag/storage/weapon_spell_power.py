"""Base weapon enchantment values for the pinned local 1.17.1 parameter snapshot."""
from __future__ import annotations

import json
from pathlib import Path
from typing import Literal

from pydantic import Field

from elden_rag.domain.p0 import StrictModel
from elden_rag.storage.map_points import _file
from elden_rag.storage.weapon_correction import _table


class SpellBonus(StrictModel):
    """An adjusted elemental amount or an unadjusted on-hit buildup base."""

    field: Literal["magic", "fire", "lightning", "holy", "frost", "poison"]
    amount: int = Field(strict=True, gt=0)
    attribute: Literal["intelligence", "faith"] | None = Field(default=None, exclude_if=lambda v: v is None)


FILES = {
    "Magic": "data/sources/eldenring-local-params/extracted/Magic.param.xml",
    "SpEffectParam": "data/sources/eldenring-local-params/regulation-bin/SpEffectParam.param.xml",
}
_MAGIC = {"refId1": "s32", "refCategory1": "u8", "isEnchant": "u8", "isShieldEnchant": "u8"}
_POWER = {
    "magic": "magicAttackPower", "fire": "fireAttackPower", "lightning": "thunderAttackPower",
    "holy": "darkAttackPower", "frost": "freezeAttackPower", "poison": "poizonAttackPower",
}
_ADJUST = ("bAdjustMagicAblity", "bAdjustFaithAblity", "bAdjustStrengthAblity", "bAdjustAgilityAblity")
_FLAGS = {
    "intelligence": ("1", "0", "0", "0"),
    "faith": ("0", "1", "0", "0"),
    None: ("0", "0", "0", "0"),
}
_EFFECT = {
    **dict.fromkeys(_POWER.values(), "s32"), **dict.fromkeys(_ADJUST, "u8"), "spCategory": "u16",
    "atkOccurrenceSpEffectId": "s32", "isUseStatusAilmentAtkPowerCorrect": "u8",
}
# Only the right-hand buff from refId1 is relevant. Bloodflame and Black Flame
# apply a separate timed effect on hit; neither is a fixed extra buildup value.
_LINKS = {
    4460: (1446000, None, "magic", "intelligence"),
    4490: (1449000, 1449001, "frost", None),
    6250: (1626000, None, "fire", "faith"),
    6320: (1632000, None, "fire", "faith"),
    6770: (1677000, None, "holy", "faith"),
    6960: (1696000, None, "lightning", "faith"),
    6970: (1697000, None, "lightning", "faith"),
    7230: (1723000, 1723001, "poison", None),
}


def read_bonuses(root: Path, manifest: Path, digest: str) -> dict[str, SpellBonus]:
    snapshot = json.loads(_file(manifest, digest))
    tables = snapshot["tables"]
    if (snapshot["canonical_source"]["regulation_version_code"] != 11711000
            or {t["name"]: t["path"] for t in tables if t["name"] in FILES} != FILES):
        raise ValueError("unverified weapon spell data")
    magic = _table(root, tables, "Magic", _MAGIC, selected=set(_LINKS))
    ids = {i for buff, hit, _, _ in _LINKS.values() for i in (buff, hit) if i is not None}
    effects = _table(root, tables, "SpEffectParam", _EFFECT, selected=ids)
    bonuses = {}
    for spell, (buff, hit, field, attribute) in _LINKS.items():
        source = magic[spell]
        applied = effects[buff]
        if (source["isEnchant"] != "1" or source["isShieldEnchant"] != "0" or source["refCategory1"] != "2"
                or source["refId1"] != str(buff) or applied["spCategory"] != "162"):
            continue
        if tuple(applied[key] for key in _ADJUST) != _FLAGS[attribute]:
            continue
        if hit is not None:
            if (applied["atkOccurrenceSpEffectId"] != str(hit)
                    or effects[hit]["isUseStatusAilmentAtkPowerCorrect"] != "1"
                    or tuple(effects[hit][key] for key in _ADJUST) != _FLAGS[None]):
                continue
            applied = effects[hit]
        key = _POWER[field]
        if any(applied[other] != "0" for other in _POWER.values() if other != key):
            continue
        bonuses[f"er:goods:{spell}"] = SpellBonus(field=field, amount=int(applied[key]), attribute=attribute)
    return bonuses
