"""Catalogue filters derived from paired fact headings in the reviewed Mod guides."""
from __future__ import annotations

import re

from elden_rag.application.mod_replacements import replacement_claim
from elden_rag.application.mod_upgrade import verified_attack_row
from elden_rag.domain.mod_items import ModItem


_Label = tuple[str, str]
_ENTITY = re.compile(r"er:([a-z_]+):([a-z0-9]+(?:-[a-z0-9]+)*)")
_ATTACK = re.compile(r"(初阶|强化后)?攻击力 \+([1-9][0-9]*)")
_SHOP_VERSION = ("商店版本", "Inventory version")
_INVENTORY = re.compile(r"(不限量商品|限量商品)( [1-9][0-9]*)?")
_BASE_SLOT = ("原版替换位置", "Replaces in base game")
_DLC_SLOT = ("DLC 替换位置", "Replaces in DLC")
_SLOTS = {
    "weapon": {_BASE_SLOT, _DLC_SLOT, ("初阶替换位置", "Lv1 replaces"), ("装备对应", "Variant")},
    "shield": {_BASE_SLOT},
    "talisman": {_BASE_SLOT, _DLC_SLOT},
    "spirit_ash": {("替换位置", "Replaces")},
    "mechanic": {("替换对象", "Replaces")},
}

_INPUT = ("操作", "Input")
_DEFAULT = ("默认按键", "Default controls")
_COMBO = ("连段", "Combo")
_CLEVER_CONTROLS = {
    "weapon": {
        _INPUT, _COMBO, ("关键操作", "Key input"), ("方向输入", "Direction"),
        ("冲刺连段", "Running chain"), ("点按重击", "Tap heavy"), ("按住重击", "Hold heavy"),
        ("轻击转蓄重", "Light into charged heavy"), ("蓄重变招", "Heavy feint"),
        ("R2 和架势重击", "Heavy or stance heavy"), ("直线投掷", "Straight throw"),
        ("环身投掷", "Sweeping throw"), ("闪现与天罚", "Blink or Judgement"),
        ("快速拔剑", "Quick draw"), ("防御反击", "Guard counter"), ("追击", "Follow-up"),
    },
    "skill": {
        _INPUT, _COMBO, _DEFAULT, ("手柄输入", "Controller sequence"), ("操作顺序", "Sequence"),
        ("方向输入", "Direction"), ("连段引爆", "Combo trigger"), ("R1", "R1"), ("R2", "R2"),
        ("首次 L2", "First L2"), ("再次 L2", "Second L2"), ("松开 L2", "Release L2"),
        ("点按 L1", "Tap L1"), ("长按 L1", "Hold L1"), ("长枪 L2", "Spear L2"),
        ("薙刀长按 L2", "Naginata hold L2"), ("后撤步接居合", "Backstep entry"),
        ("轻击转居合", "Light chain entry"), ("演奏中 R1", "R1 while playing"),
        ("演奏中 R2", "R2 while playing"), ("点按战技", "Tap skill"), ("长按战技", "Hold skill"),
    },
    "ash_of_war": {
        _INPUT, _COMBO, _DEFAULT, ("架势轻击", "Stance + light"), ("架势重击", "Stance + heavy"),
        ("发动与追击", "Activation and follow-up"), ("翻滚转入", "Rolling entry"),
    },
    "mechanic": {
        ("轻击", "Light attack"), ("重击与蓄力", "Heavy and charged attack"),
        ("后撤步、翻滚与冲刺", "Backstep, roll and sprint"), ("跳跃攻击", "Jump attack"),
        ("右手切换", "Right-hand toggle"), ("左手切换", "Left-hand toggle"),
        ("普通防御反击", "Standard guard counter"), ("按键区别", "Guard or skill"),
        ("按住再重击", "Hold and press heavy"), ("按住后选增益", "Hold and pick a buff"),
        ("连段变形", "Mid-combo shift"), ("后撤步变形", "Backstep shift"),
    },
}
_CLEVER_FORMS = {
    "weapon": {
        ("切换方式", "Switch"), ("形制", "Form"), ("形态", "Variants"),
        ("辨认形态", "Identify the form"), ("单手与双手", "One or two hands"),
        ("整包变形", "Pack transition"), ("掷镖后换刀", "From shuriken to sword"),
    },
    "skill": {("切换形态", "Transformation"), ("长枪形态", "Spear form")},
    "class": {("形态", "Forms")},
    "mechanic": {
        ("切换握法", "Grip change"), ("换握即换形", "Grip-dependent forms"),
        ("连段变形", "Mid-combo shift"), ("后撤步变形", "Backstep shift"),
        ("手里剑形态", "Shuriken form"), ("拔刀形态", "Sword form"),
        ("换手限制", "Form restrictions"),
    },
}
_GOLDEN_COMBAT = {
    "boss": {
        ("战斗提示", "Encounter notes"), ("战斗提示", "Combat notes"), ("战斗提示", "Fight notes"),
        ("战斗信息", "Encounter details"), ("战斗信息", "Fight notes"), ("二阶段", "Phase two"),
    },
    "spirit_ash": {("战斗提示", "Encounter")},
    "weapon": {
        ("战斗准备", "Fight preparation"), ("首领阶段", "Fight phases"), ("对战用途", "Combat use"),
    },
    "talisman": {("首领特点", "Boss behavior"), ("首领提示", "Fight note")},
}


def _has_stock(item: ModItem) -> bool:
    versions = [f for f in item.facts if f.label_zh == _SHOP_VERSION[0] or f.label_en == _SHOP_VERSION[1]]
    if len(versions) != 1 or (versions[0].label_zh, versions[0].label_en) != _SHOP_VERSION:
        return False
    version = re.fullmatch(r"重铸 ([0-9]+(?:\.[0-9]+)+) 商店清单。", versions[0].value_zh)
    if not version or versions[0].value_en != f"Reforged {version[1]} shop inventory.":
        return False
    for fact in item.facts:
        if heading := _INVENTORY.fullmatch(fact.label_zh):
            stock = "Unlimited stock" if heading[1] == "不限量商品" else "Limited stock"
            if fact.label_en == stock + (heading[2] or ""):
                return True
    return False


def _has_upgrade(kind: str, slug: str, item: ModItem) -> bool:
    for fact in item.facts:
        match = _ATTACK.fullmatch(fact.label_zh)
        if not match:
            continue
        first = match[1] == "初阶"
        if first and (kind != "weapon" or slug.endswith(("-2", "-max"))):
            continue
        heading = "Lv1 attack" if first else "Attack"
        if fact.label_en != f"{heading} +{match[2]}":
            continue
        # An explicitly zero aggregate can be displayed without inventing per-type attack rows.
        if kind == "weapon" and (fact.value_zh, fact.value_en) == ("全属性 0", "All types 0"):
            level = f" +{match[2]}"
            if sum(
                row.label_zh in {"攻击力" + level, "强化后攻击力" + level, "初阶攻击力" + level}
                or row.label_en in {"Attack" + level, "Lv1 attack" + level}
                for row in item.facts
            ) == 1:
                return True
            continue
        if verified_attack_row(item, match[2], set(), title=slug, explicit_first=first) is not None:
            return True
    return False


def _graceborne_topics(kind: str, labels: set[_Label]) -> set[str]:
    topics = set()
    if (
        kind in {"weapon", "mechanic", "item", "incantation", "creature"} and ("操作", "Controls") in labels
        or kind == "weapon" and ("连招", "Combo") in labels
    ):
        topics.add("controls")
    if (
        kind in {"weapon", "mechanic"} and ("形态", "Forms") in labels
        or kind == "weapon" and {("原形", "Base form"), ("变形", "Transformed")} <= labels
    ):
        topics.add("forms")
    if (
        kind in {"weapon", "creature", "npc", "boss"} and ("打法", "Combat") in labels
        or kind in {"weapon", "incantation", "item", "location"} and ("实战", "In combat") in labels
    ):
        topics.add("combat_tips")
    return topics


def guide_topics(dataset: str, eid: str, item: ModItem) -> frozenset[str]:
    """Report documented topics, without inferring them from summaries, source titles or another guide."""
    match = _ENTITY.fullmatch(eid)
    prefix = dataset + "-"
    if not match or not match[2].startswith(prefix):
        return frozenset()
    kind, slug = match[1], match[2][len(prefix):]
    labels = {(fact.label_zh, fact.label_en) for fact in item.facts}
    topics: set[str] = set()
    if dataset == "reforged-guide":
        if kind == "npc" and _has_stock(item):
            topics.add("shop_stock")
    elif dataset == "onimusha-guide":
        if kind in {"weapon", "shield"} and _has_upgrade(kind, slug, item):
            topics.add("upgrade_attack")
        if not labels.isdisjoint(_SLOTS.get(kind, ())) and replacement_claim(kind, slug, item) is not None:
            topics.add("replacement_slot")
    elif dataset == "clever-guide":
        if not labels.isdisjoint(_CLEVER_CONTROLS.get(kind, ())):
            topics.add("controls")
        if not labels.isdisjoint(_CLEVER_FORMS.get(kind, ())) or (
            kind == "weapon" and {("单手", "One hand"), ("双手共持", "Two hands")} <= labels
        ):
            topics.add("forms")
    elif dataset == "graceborne-guide":
        topics = _graceborne_topics(kind, labels)
    elif dataset == "golden-age-guide":
        if not labels.isdisjoint(_GOLDEN_COMBAT.get(kind, ())):
            topics.add("combat_tips")
    elif dataset == "age-of-night-guide":
        if kind == "boss" and ("战场参照", "Encounter reference") in labels:
            topics.add("encounter_reference")
    return frozenset(topics)
