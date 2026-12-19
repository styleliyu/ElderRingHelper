"""Additional probes, kept separate from the six historical controls."""
from .performance import QUERIES

COMMON = {
    "boss": "神兽舞狮", "npc": "魔女菈妮", "place": "史东薇尔城", "skill": "猎犬步法",
    "spirit": "仿身泪滴的骨灰", "spell": "黑夜彗星", "incantation": "龙焰", "shield": "献斗突刺盾",
    "item": "发狂苔药", "armor": "离群魔法师靴子", "homonym": "黄金树立誓",
    "short_npc": "菈妮", "short_boss": "拉塔恩", "mistype": "黑夜慧星",
    "colloquial": "有没有吃下去一阵子耐力回得更快的肉", "effect": "自己举盾省精力",
    "filter": "重量低于2并且重量高于12的盾牌", "english": "Black Knife",
}
SPECIFIC = {
    "eldenring": {"weapon": "尸山血海", "accessory": "大槌护符", "class": "重装骑士",
                  "english_armor": "Veteran's Armor", "en_typo": "Black Kife",
                  "purpose": "戴上就能加信仰的护符叫啥", "negative": "翡翠鲸歌指环"},
    "convergence": {"weapon": "彼岸灯火剑", "accessory": "祖灵秘宝", "class": "腐败侍仆",
                    "english_armor": "Crimson Hood", "en_typo": "Fire Serpnt",
                    "purpose": "调进灵药里，短时间放技能不用花专注的是哪颗露滴", "negative": "雪鸮远征军的战盔"},
}


def probes(name: str, expanded: bool = False) -> dict[str, str]:
    return {**COMMON, **SPECIFIC[name]} if expanded else QUERIES
