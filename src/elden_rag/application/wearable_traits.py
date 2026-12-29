"""Single-item effects shown separately from unconditional loadout calculations."""
from __future__ import annotations

from collections.abc import Iterator, Mapping
import math
from typing import TYPE_CHECKING, Literal

from elden_rag.domain.p0 import StrictModel

if TYPE_CHECKING:
    from elden_rag.storage.wearable_effects import WearingSource


class WearableTrait(StrictModel):
    label: str
    condition: str | None = None
    value: float | None = None
    pvp: float | None = None
    unit: Literal["percent", "points", "slots", "text"] = "text"
    cost: bool = False


_Row = Mapping[str, str]
_ELEMENTS = ("Physics", "Magic", "Fire", "Thunder", "Dark")
_ALL_ATTACK = tuple(name.lower() + "AttackRate" for name in _ELEMENTS)
_ALL_CUT = tuple(name + "DamageCutRate" for name in (
    "neutral", "slash", "blow", "thrust", "magic", "fire", "thunder", "dark",
))


def _factor(row: _Row, fields: tuple[str, ...]) -> float:
    value, = {float(row[field]) for field in fields}
    if not math.isfinite(value) or not 0 < value <= 2 or value == 1:
        raise ValueError("missing or ambiguous special effect")
    return round((value - 1) * 100, 4)


def _percent(label: str, value: float, condition: str | None = None, *,
             pvp: float | None = None, cost: bool = False) -> WearableTrait:
    return WearableTrait(label=label, condition=condition, unit="percent", value=value,
                         pvp=pvp if pvp != value else None, cost=cost)


def _by_target(row: _Row, label: str, condition: str | None = None, *,
               elements: tuple[str, ...] = _ELEMENTS, defense: bool = False) -> WearableTrait:
    prefix = "def" if defense else "atk"
    enemy, player = (
        _factor(row, tuple(f"{prefix}{target}DmgCorrectRate_{element}" for element in elements))
        for target in ("Enemy", "Player")
    )
    return _percent(label, enemy, condition, pvp=player)


# The effect ID comes from the verified member. A second check against visible
# wording is required before describing the affected action or spell family.
_ATTACK = {
    312300: ("战技", "战技伤害"), 312310: ("战技", "战技伤害"),
    320900: ("致命一击", "致命一击伤害"),
    321300: ("蓄力攻击", "蓄力攻击伤害"), 321400: ("骑马", "骑马攻击伤害"),
    321500: ("弩箭", "箭与弩箭伤害"), 20380700: ("弩箭", "箭与弩箭伤害"),
    322000: ("防御反击", "防御反击伤害"), 322200: ("调香术", "调香术伤害"),
    330000: ("魔法的威力", "魔法伤害"), 330010: ("魔法的威力", "魔法伤害"),
    330400: ("祷告的威力", "祷告伤害"), 330500: ("祷告的威力", "祷告伤害"),
    330900: ("蓄力使用", "魔法、祷告与战技的蓄力伤害"),
    **dict.fromkeys((6012000, 6012010, 6012020), ("荆棘", "荆棘魔法伤害")),
    6030100: ("稚幼祖灵头部", "稚幼祖灵头部伤害"),
    6053010: ("气场的祷告", "气场祷告伤害"),
    **dict.fromkeys((6057000, 6057010, 6057020, 6057030, 6057100, 6057110, 6057210, 6057310, 6531000),
                    ("熔炉百相", "熔炉百相祷告伤害")),
    # Magic.subCategory 6/7 and 14/15 distinguish the two rates on each crown.
    6058000: ("卢瑟特的起源魔法", "辉石流星、流星雨伤害"),
    6058001: ("卢瑟特的起源魔法", "毁灭流星伤害"),
    6058100: ("亚兹勒的起源魔法", "辉石彗星、帚星伤害"),
    6058101: ("亚兹勒的起源魔法", "彗星亚兹勒伤害"),
    6082000: ("泡泡", "泡泡战技伤害"), 6101000: ("冰冷的魔法", "冰冷魔法伤害"),
    6104000: ("黄金律法", "黄金律法祷告伤害"), 6112000: ("投掷壶", "投掷壶伤害"),
    6502000: ("熊飨", "熊飨祷告伤害"), 6506210: ("指头的魔法", "指头魔法伤害"),
    6507000: ("带角幼子像", "带角幼子像的怨魂与守护灵伤害"),
    6508000: ("跳舞", "舞蹈攻击伤害"),
    6511000: ("血盟", "血盟战技与王朝招式伤害"), 6511010: ("血盟", "血盟战技与王朝招式伤害"),
    6518010: ("梅瑟莫之火", "梅瑟莫之火祷告伤害"), 6518300: ("火焰骑士的战技", "火焰骑士战技伤害"),
    6520000: ("王城古龙信仰", "王城古龙信仰的战技与祷告伤害"),
    6522000: ("梅瑟莫之火", "梅瑟莫之火祷告伤害"), 6522001: ("火焰骑士的战技", "火焰骑士战技伤害"),
    6523000: ("灵魂光环", "灵魂光环伤害"), 6525200: ("风暴", "风暴伤害"),
    6525300: ("神鸟羽毛", "神鸟羽毛伤害"), 6525330: ("踢击", "踢击伤害"),
    6527200: ("米凯拉的光", "米凯拉的光伤害"), 6529000: ("风暴", "风暴伤害"),
    6532000: ("大壶类", "投掷壶与大壶伤害"), 6534000: ("因果", "因果祷告与战技伤害"),
}
_TARGET_ATTACK = {
    321200: ("最后一记", "连续攻击末段伤害"),
    321800: ("跳跃攻击", "跳跃攻击伤害"), 6093010: ("跳跃攻击", "跳跃攻击伤害"),
    6523010: ("跳跃攻击", "跳跃攻击伤害"),
    6500010: ("冲刺攻击", "冲刺及翻滚、后跃后的攻击伤害"),
    20380300: ("踢击", "踢击与踏地伤害"), 20380400: ("双手共持", "双手共持武器攻击伤害"),
    20381100: ("投掷武器", "投掷武器伤害"), 20381300: ("翻滚", "翻滚、后跃后的攻击伤害"),
    20381400: ("冲刺攻击", "冲刺攻击伤害"), 20381700: ("熔岩", "熔岩伤害"),
    20381800: ("风暴", "风暴伤害"),
}
_SCORPIONS = {
    320000: ("魔力", "Magic"), 320100: ("雷", "Thunder"),
    320200: ("火", "Fire"), 320300: ("圣", "Dark"),
}
_MAGIC_SKILLS = {6013000, 6013010, 6013020, 6013030, 6013110}
_THORNS = {6021000, 6021010, 6021020, 6021030, 6021110}


def _attack_traits(key: int, row: _Row, text: str) -> Iterator[WearableTrait]:
    if key in _ATTACK:
        term, label = _ATTACK[key]
        if term in text:
            yield _percent(label, _factor(row, _ALL_ATTACK))
    elif key in _TARGET_ATTACK:
        term, label = _TARGET_ATTACK[key]
        if term in text:
            yield _by_target(row, label)
    elif key in _SCORPIONS:
        element, channel = _SCORPIONS[key]
        if f"{element}属性攻击力" in text:
            yield _by_target(row, f"{element}属性伤害", elements=(channel,))
    elif key in _MAGIC_SKILLS and "辉石魔法的战技" in text:
        yield _percent("辉石战技的魔力伤害", _factor(row, ("magicAttackRate",)))
    elif key in _THORNS and "翻滚接触" in text:
        yield WearableTrait(label="基础物理攻击力", condition="翻滚撞到敌人时", unit="points",
                            value=int(row["physicsAttackPower"]))
    elif key == 321900 and "咆哮与吐息" in text and row["magicSubCategoryChange1"] == "106":
        yield _percent("咆哮伤害", _factor(row, _ALL_ATTACK))
    elif key == 321901 and "咆哮与吐息" in text and row["magicSubCategoryChange1"] == "107":
        yield _by_target(row, "吐息伤害")
    elif key == 320600 and "突刺" in text:
        yield _percent("突刺反击的物理伤害", _factor(row, ("physicsAttackRate",)))
    elif key == 320700 and "敌人防御" in text:
        yield _percent("对方消耗的精力", _factor(row, ("staminaAttackRate",)), "攻击被防御时")
    elif key == 6109000 and "物理攻击力" in text:
        yield _percent("物理攻击力", _factor(row, ("physicsAttackPowerRate",)), cost=True)
    elif key == 6516000 and "增加给予敌人的伤害" in text and "受到的损伤" in text:
        yield _by_target(row, "造成的伤害", "单件")
        yield _percent("受到的伤害", _factor(row, _ALL_CUT), "单件", cost=True)


_FP = {
    360200: ("战技", "artsConsumptionRate"), 6190000: ("战技", "artsConsumptionRate"),
    6190100: ("祷告", "miracleConsumptionRate"), 6190200: ("魔法", "magicConsumptionRate"),
    6058000: ("魔法", "magicConsumptionRate"), 6058100: ("魔法", "magicConsumptionRate"),
}
_RED = {350000, 20371400, 6033010, 6106000, 6191000, 6521000, 6525000, 6525200, 6525300, 6529000}
_BLUE = {350100, 20371500, 6192000}
_LOW_HP_REGEN = {6069000, 6069010, 6069020, 6069030}


def _resource_traits(key: int, row: _Row, text: str) -> Iterator[WearableTrait]:
    if key in _FP and "专注值" in text:
        term, field = _FP[key]
        if term in text:
            amount = _factor(row, (field,))
            yield _percent(term + "消耗的专注值", amount, cost=amount > 0)
    elif key == 330800 and "专注值" in text:
        amount = _factor(row, ("magicConsumptionRate", "miracleConsumptionRate"))
        yield _percent("魔法与祷告消耗的专注值", amount)
    elif key in _RED | _BLUE and "圣杯瓶" in text:
        name, field = ("红露滴", "Hp") if key in _RED else ("蓝露滴", "Mp")
        amount = _factor(row, (f"change{field}EstusFlaskCorrectRate",))
        yield _percent(name + "圣杯瓶恢复量", amount, cost=amount < 0)
        if key == 6033010 and "火属性减伤率" in text:
            # The negative fire negation is already in the armor's own stats.
            yield WearableTrait(label="火属性减伤率降低", cost=True)
    elif key == 311000 and "观察力" in text and row["stateInfo"] == "66":
        points = float(row["itemDropRate"]) * 100
        if points.is_integer() and points > 0:
            yield WearableTrait(label="观察力", unit="points", value=points)
    elif key == 311100 and "卢恩" in text:
        yield _percent("获得的卢恩", _factor(row, ("soulRate",)), "打倒敌人时")
    elif key == 311400 and "记忆空格" in text:
        yield WearableTrait(label="记忆空格", unit="slots", value=int(row["changeMagicSlot"]))
    elif key in (311500, 20370300) and "精力的恢复速度" in text:
        yield WearableTrait(label="精力恢复速度", unit="points", value=int(row["staminaRecoverChangeSpeed"]))
    elif key == 330600 and "有效时间" in text:
        yield _percent("魔法与祷告持续时间", _factor(row, ("extendLifeRate",)))
    elif key == 330700 and "咏唱" in text:
        yield WearableTrait(label="咏唱速度折算的灵巧", unit="points",
                            value=int(row["dexterityCancelSystemOnlyAddDexterity"]))
    elif key in _LOW_HP_REGEN | {350200, 20380000} and "缓慢恢复" in text:
        if key in _LOW_HP_REGEN and ("血量偏低" not in text or row["conditionHp"] != "18"):
            return
        label, field = ("专注值", "Mp") if key == 20380000 else ("血量", "Hp")
        amount, interval = -int(row[f"change{field}Point"]), int(row["motionInterval"])
        if amount > 0 and interval > 0:
            when = "血量降至 18% 以下时" if key in _LOW_HP_REGEN else None
            period = "每秒" if interval == 1 else f"每 {interval} 秒"
            yield WearableTrait(label=f"{period}恢复{label}", value=amount, unit="points", condition=when)


_TRIGGERS = {
    # Child effect id, trigger flag, visible term, player-facing condition.
    321600: (321601, 379, "出血", "周围有人出血后"),
    6068000: (6068001, 379, "出血", "周围有人出血后"),
    321700: (321701, 380, "中毒", "周围有人中毒或腐败后"),
    6201000: (6201001, 380, "中毒", "周围有人中毒或腐败后"),
    6202000: (6202001, 437, "发狂", "自己发狂后"),
    20380600: (20380601, 495, "发狂", "周围有人发狂后"),
    20381600: (20381601, 480, "催眠", "周围有人被催眠后"),
    20380500: (20380501, None, "打倒敌人", "打倒敌人后"),
    20381000: (20381001, None, "灵魂死亡", "自己召唤的灵魂死亡后"),
}
_KILL = "applyIdOnGetSoul"
_CYCLE = "cycleOccurrenceSpEffectId"
_HITS = "accumuOverFireId"


def _child(source: WearingSource, row: _Row, field: str, expected: int) -> _Row:
    ref = row[field]
    child = source.linked_effects[ref]
    if (ref != str(expected) or child["id"] != ref or child["effectTargetSelf"] != "1"
            or child["effectTargetPlayer"] != "1"):
        raise ValueError("unconfirmed triggered effect")
    return child


def _state_row(source: WearingSource, parent: _Row, expected: int) -> _Row:
    child = source.linked_effects[str(expected)]
    if (child["id"] != str(expected) or child["effectTargetSelf"] != "1" or child["effectTargetPlayer"] != "1"
            or parent["stateInfo"] == "0" or child["invocationConditionsStateChange1"] != parent["stateInfo"]
            or child["invocationConditionsStateChange2"] != "0" or child["invocationConditionsStateChange3"] != "0"):
        raise ValueError("unconfirmed equipment state")
    return child


def _critical_trait(source: WearingSource, key: int, row: _Row) -> WearableTrait:
    if key == 20382300:
        start = _state_row(source, row, 20382301)
        boost = _child(source, start, _CYCLE, 20382302)
        duration = int(boost["effectEndurance"])
        if duration <= 0 or boost["effectTargetAttacker"] != "1":
            raise ValueError("unconfirmed critical damage buff")
        return _by_target(boost, "攻击力", f"使出致命一击后 {duration} 秒内")
    trigger, target = (350501, 350502) if key == 350500 else (350601, 350602)
    start = _state_row(source, row, trigger)
    heal = _state_row(source, row, target)
    if start["replaceSpEffectId"] != heal["id"] or heal["effectTargetAttacker"] != "1":
        raise ValueError("unconfirmed critical recovery")
    if key == 350500:
        return _hp_recovery(heal, "使出致命一击时")
    amount = -int(heal["changeMpPoint"])
    if amount <= 0:
        raise ValueError("invalid critical recovery")
    return WearableTrait(label="恢复专注值", unit="points", value=amount, condition="使出致命一击时")


def _stance_trait(source: WearingSource, row: _Row) -> WearableTrait:
    holding = _state_row(source, row, 20382205)
    release = _state_row(source, row, 20382206)
    first = _state_row(source, holding, 20382201)
    repeat = _state_row(source, holding, 20382202)
    active = _state_row(source, holding, 20382203)
    final = _state_row(source, release, 20382204)
    if (first["replaceSpEffectId"] != repeat["id"] or repeat[_CYCLE] != active["id"]
            or active["replaceSpEffectId"] != final["id"]):
        raise ValueError("unconfirmed stance sequence")
    # Both states agree on the multiplier. Neither duration is the wind-up time.
    a, b = (_by_target(r, "攻击力", "维持架式一段时间后") for r in (active, final))
    if a != b:
        raise ValueError("conflicting stance bonuses")
    return a


def _hp_recovery(row: _Row, condition: str) -> WearableTrait:
    points, ratio = -int(row["changeHpPoint"]), -int(row["changeHpRate"])
    if points <= 0 or ratio <= 0:
        raise ValueError("invalid health recovery")
    return WearableTrait(label=f"恢复血量（{points} 点＋血量上限的 {ratio}%）", condition=condition)


def _triggered(source: WearingSource, key: int, row: _Row, text: str) -> Iterator[WearableTrait]:
    if key in _TRIGGERS:
        child_id, trigger, term, condition = _TRIGGERS[key]
        if term not in text or "攻击力" not in text:
            return
        if trigger is not None:
            if row["invocationConditionsStateChange1"] != str(trigger):
                return
            field = _CYCLE
        else:
            field = _KILL if key == 20380500 else "spiritDeathSpEffectId"
        child = _child(source, row, field, child_id)
        seconds = int(child["effectEndurance"])
        if seconds > 0:
            yield _by_target(child, "攻击力", f"{condition} {seconds} 秒内")
    elif key in (350300, 350400) and "恢复血量" in text:
        on_kill = key == 350300
        condition = "打倒敌人" if on_kill else "连续攻击"
        if condition not in text:
            return
        child = _child(source, row, _KILL if on_kill else _HITS, key + 1)
        yield _hp_recovery(child, condition + "时")
    elif key == 361100 and "打倒敌人" in text and "恢复专注值" in text:
        points = -int(_child(source, row, _KILL, 361101)["changeMpPoint"])
        if points > 0:
            yield WearableTrait(label="恢复专注值", condition="打倒敌人时", unit="points", value=points)
    elif key == 20381900 and "咏唱" in text and "受到的损伤" in text:
        child = _child(source, row, _CYCLE, 20381901)
        yield WearableTrait(label="大幅缩短魔法与祷告的咏唱时间")
        yield _percent("受到的伤害", _factor(child, _ALL_CUT), cost=True)


def _consecutive(source: WearingSource, text: str) -> Iterator[WearableTrait]:
    # Thresholds are in accumulator units. Only the first three targets
    # have nonzero duration, and each rate describes its own tier.
    start = {"er:accessory:1250": 312501, "er:accessory:2080": 320800, "er:accessory:2081": 320810}
    first = start.get(source.member_id)
    if not first or "攻击越是连续" not in text or "攻击力" not in text:
        return
    rows = source.effects[-4:]
    if tuple(int(row["id"]) for row in rows) != tuple(range(first, first + 4)):
        return
    for stage, (row, threshold) in enumerate(zip(rows, (17, 30, 45, 60), strict=True), 1):
        target = _child(source, row, _HITS, first + 3 + stage)
        if (int(row["accumuOverVal"]) != threshold or target["stateInfo"] != row["stateInfo"]
                or target["effectEndurance"] != ("1.5" if stage < 4 else "0")):
            raise ValueError("conflicting attack sequence")
        if stage < 4:
            yield _by_target(target, "攻击力", f"连续攻击第 {stage} 档")


def _conditional_damage(key: int, row: _Row, text: str) -> Iterator[WearableTrait]:
    if key in (320400, 340800) and "血量偏低" in text and row["conditionHp"] == "20":
        condition = "血量降至 20% 以下时"
    elif key in (320500, 340900) and "血量全满" in text and row["conditionHpRate"] == "100":
        condition = "满血时"
    elif key in (340600, 20382402) and "致命一击" in text and row["stateInfo"] == "335":
        yield _percent("受到的致命一击伤害", _factor(row, _ALL_CUT))
        return
    else:
        return
    if key in (320400, 320500):
        yield _by_target(row, "攻击力", condition)
    else:
        yield _by_target(row, "受到的伤害", condition, defense=True)


# No constant percentage is implied by state flags, dynamic weight curves,
# or multiple rates whose exact targets cannot be separated in visible text.
_DESCRIPTIVE = {
    321000: ("射程", "增加弓的射程", None), 20380700: ("射程", "增加弓的射程", None),
    321100: ("重量越轻", "装备越轻，物理攻击力越高", None),
    322100: ("投掷壶", "提升投掷壶类道具的威力", None),
    340700: ("翻滚", "强化翻滚闪避", None), 20382404: ("翻滚", "强化翻滚闪避", None),
    341000: ("防御强度", "提升防御强度", None),
    341100: ("头部射击", "减少头部射击伤害与冲击", None),
    6044000: ("头部射击", "减少头部射击伤害与冲击", None),
    350500: ("恢复血量", "恢复血量", "使出致命一击时"),
    350600: ("恢复专注值", "恢复专注值", "使出致命一击时"),
    360000: ("声响", "消除自身声响", None),
    360100: ("蹲下", "隐藏身影", "远离敌人且蹲下时"),
    360400: ("落下", "免受非致命的坠落伤害", None),
    360700: ("卢恩", "保住卢恩", "死亡时"),
    360800: ("勾指主人", "外观变为勾指主人", None),
    360900: ("协助者", "外观变为协助者", None),
    6018010: ("脚步声", "减轻脚步声", None),
    6193010: ("不包含自身", "缓慢恢复附近友方血量，不包括自己", None),
    6518200: ("召唤灵魂", "减少消耗的专注值", "召唤灵魂时"),
    20380100: ("后跃", "强化后跃闪避", None), 20382401: ("后跃", "强化后跃闪避", None),
    20380900: ("防御时", "提升物理以外的减伤率", "防御时"),
    20381200: ("异常状态", "提升对应抵抗力", "再次遭遇同一种异常时"),
    19990: ("精密射击", "强化精密射击", None),
    20382000: ("强韧度", "提升强韧度", "喝露滴圣杯瓶时"),
    19985: ("重量越重", "装备越重，防御力越高", None),
    20382200: ("架式", "强化攻击", "维持架式一段时间后"),
    20382300: ("致命一击", "提升攻击力", "使出致命一击后"),
    20382403: ("头部射击", "减少头部射击伤害", None),
}
_ATTRACT = {360500, 6031000, 6031030, 6031110, 6200000, 6200030, 6200110}


def _descriptive(source: WearingSource, key: int, row: _Row, text: str) -> Iterator[WearableTrait]:
    if key in _DESCRIPTIVE:
        term, label, condition = _DESCRIPTIVE[key]
        if term in text:
            try:
                if key in (321000, 20380700):
                    arrow = row if key == 321000 else _child(source, row, _CYCLE, 20380701)
                    # This is added to the bow's distance correction, not a
                    # percentage of the final range or a distance in metres.
                    if arrow["stateInfo"] == "168" and int(arrow["bowDistRate"]) > 0:
                        yield WearableTrait(label="弓的射程补正", value=int(arrow["bowDistRate"]), unit="points")
                        return
                if key in (350500, 350600, 20382300) and "致命一击" in text:
                    yield _critical_trait(source, key, row)
                    return
                if key == 20382200:
                    yield _stance_trait(source, row)
                    return
                if key == 6518200 and "专注值" in text:
                    effect = _state_row(source, row, 6518201)
                    yield _percent("消耗的专注值", _factor(effect, ("goodsConsumptionRate",)), condition)
                    return
            except (KeyError, ValueError, TypeError, OverflowError):
                # The item's own description still applies without the numerical branch.
                pass
            yield WearableTrait(label=label, condition=condition)
            if key == 360700 and "消失" in text:
                yield WearableTrait(label="护符消失", condition="死亡时", cost=True)
    elif key in _ATTRACT and "容易受敌人攻击" in text:
        yield WearableTrait(label="更容易成为敌人的目标")


def wearable_traits(source: WearingSource, description: str | None) -> tuple[WearableTrait, ...]:
    if not isinstance(description, str) or not description:
        return ()
    text = "".join(description.split())
    result: list[WearableTrait] = []
    try:
        for row in source.effects:
            key = int(row["id"])
            if row["effectEndurance"] != "-1":
                continue
            result.extend(_attack_traits(key, row, text))
            result.extend(_resource_traits(key, row, text))
            result.extend(_conditional_damage(key, row, text))
            result.extend(_triggered(source, key, row, text))
            result.extend(_descriptive(source, key, row, text))
        result.extend(_consecutive(source, text))
    except (KeyError, ValueError, TypeError, OverflowError):
        # Discard an incomplete trait group but keep independently read stats.
        return ()
    return tuple(result)
