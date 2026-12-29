"""Local Elden Ring 1.17.1 only. The caller verifies the build, weapon and item."""

from __future__ import annotations

from typing import Literal

from elden_rag.domain.p0 import StrictModel


class Coating(StrictModel):
    """Elemental attack power or base status buildup, with unmodified duration."""

    field: Literal[
        "fire", "lightning", "holy", "magic", "poison", "bleed", "sleep", "frost", "scarlet_rot"
    ] | None = None
    amount: int | None = None
    seconds: float | None = None
    effect: str | None = None


# EquipParamGoods.refId_default / refId_1 agree on base values and duration.
# Duration comes from the root SpEffectParam.effectEndurance, even for buildup.
_LOCAL_1_17_1 = {
    "er:goods:1400": Coating(field="fire", amount=85, seconds=60),
    "er:goods:1410": Coating(field="lightning", amount=85, seconds=60),
    "er:goods:1420": Coating(field="magic", amount=85, seconds=60),
    "er:goods:1430": Coating(field="holy", amount=85, seconds=60),
    "er:goods:1500": Coating(field="fire", amount=110, seconds=11),
    "er:goods:1510": Coating(field="lightning", amount=110, seconds=11),
    "er:goods:1520": Coating(field="magic", amount=110, seconds=11),
    "er:goods:1530": Coating(field="holy", amount=110, seconds=11),
    "er:goods:2001400": Coating(field="fire", amount=120, seconds=60),
    "er:goods:2001410": Coating(field="lightning", amount=120, seconds=60),
    "er:goods:2001420": Coating(field="magic", amount=120, seconds=60),
    "er:goods:2001430": Coating(field="holy", amount=120, seconds=60),
    "er:goods:2001500": Coating(field="fire", amount=135, seconds=25),
    "er:goods:2001510": Coating(field="lightning", amount=135, seconds=25),
    "er:goods:2001520": Coating(field="magic", amount=135, seconds=25),
    "er:goods:2001530": Coating(field="holy", amount=135, seconds=25),
    "er:goods:2001600": Coating(field="holy", amount=100, seconds=60, effect="命中时可获得少量卢恩"),
    # atkOccurrenceSpEffectId gives base buildup. For 1560 the two hands
    # have different correction flags despite sharing the same base value.
    "er:goods:1440": Coating(field="bleed", amount=30, seconds=60),
    "er:goods:1450": Coating(field="sleep", amount=33, seconds=60),
    "er:goods:1460": Coating(field="poison", amount=63, seconds=60),
    "er:goods:1470": Coating(field="frost", amount=63, seconds=60),
    "er:goods:1490": Coating(field="scarlet_rot", amount=63, seconds=60),
    "er:goods:1540": Coating(field="bleed", amount=38, seconds=15),
    "er:goods:1550": Coating(field="sleep", amount=42, seconds=15),
    "er:goods:1560": Coating(field="poison", amount=80, seconds=15),
    "er:goods:1590": Coating(field="scarlet_rot", amount=80, seconds=11),
    "er:goods:2001450": Coating(field="sleep", amount=28, seconds=60, effect="累积永眠"),
    "er:goods:2001550": Coating(field="sleep", amount=37, seconds=25, effect="累积永眠"),
    # weakDmgRateC/D/E depend on the target.
    "er:goods:1480": Coating(seconds=60, effect="提高对龙的伤害"),
    "er:goods:2001480": Coating(seconds=60, effect="大幅提高对龙的伤害"),
    # Magic.refId1 points to the right-hand effect. Attribute-adjusted power
    # (bAdjustMagicAblity / bAdjustFaithAblity) cannot be added as a flat bonus.
    "er:goods:4460": Coating(seconds=90, effect="附加魔力攻击力"),
    "er:goods:4490": Coating(seconds=60, effect="累积冻伤"),
    "er:goods:4660": Coating(seconds=45, effect="隐藏右手武器"),
    "er:goods:6250": Coating(seconds=7, effect="附加黑焰，命中后短时间内持续削减敌人血量"),
    "er:goods:6320": Coating(seconds=60, effect="附加血焰，命中后继续累积出血"),
    "er:goods:6770": Coating(seconds=90, effect="附加圣攻击力，击败死诞者后阻止其复活"),
    "er:goods:6960": Coating(seconds=90, effect="附加雷攻击力"),
    "er:goods:6970": Coating(seconds=70, effect="附加雷攻击力，提高负重上限，降低雷减伤率"),
    "er:goods:7230": Coating(seconds=60, effect="累积中毒"),
}


def coating_for(key: str) -> Coating | None:
    """Return a reviewed local 1.17.1 coating by exact goods identity."""
    return _LOCAL_1_17_1.get(key)
