"""Conservative visual vocabulary for the multilingual icon text encoder."""
from __future__ import annotations

import re


_COLOURS = {
    "白": "white", "灰": "gray", "银": "silver", "金": "golden", "黄": "yellow",
    "橙": "orange", "橘": "orange", "红": "red", "绯": "crimson", "粉": "pink",
    "紫": "purple", "蓝": "blue", "青": "cyan", "绿": "green", "棕": "brown",
    "褐": "brown", "黑": "black", "米": "beige", "铜": "bronze",
}
_SHAPES = {
    "圆形": "round", "圆圈": "circle", "半圆": "semicircle", "圆环": "ring",
    "弯曲": "curved", "弯成": "curved", "尖刺": "spikes", "细刺": "spikes",
    "波浪": "wavy", "三角": "triangular", "菱形": "diamond shaped", "方形": "square",
    "长柄": "long handle", "细长": "slender", "螺旋": "spiral", "锯齿": "jagged",
    "花纹": "ornament", "裂纹": "cracked", "条纹": "striped", "交叉": "crossed",
    "发光": "glowing", "光晕": "halo", "光束": "beams of light", "透明": "transparent",
    "燃烧": "burning", "火焰": "flames", "冰霜": "frost", "闪电": "lightning",
    "旋风": "whirlwind", "旋涡": "vortex", "漩涡": "vortex", "烟雾": "smoke",
    "皮革": "leather", "木制": "wooden", "水晶": "crystal", "宝石": "gemstone",
    "金属": "metal", "铁制": "iron", "青铜": "bronze", "羽毛": "feathers",
    "翅膀": "wings", "尖角": "horns", "骷髅": "skull", "放射": "radiating",
}
_OBJECTS = {
    "圆盾": "round shield", "盾": "shield", "大剑": "greatsword", "剑": "sword",
    "匕首": "dagger", "刀刃": "blade", "镰刀": "scythe", "刀": "blade",
    "枪尖": "spear tip", "长枪": "spear", "长矛": "spear", "斧": "axe",
    "长弓": "longbow", "弓箭": "bow and arrow", "箭头": "arrowhead", "锤": "hammer",
    "法杖": "staff", "棍": "rod", "锁链": "chain", "链子": "chain", "头盔": "helmet",
    "帽子": "hat", "兜帽": "hood", "面具": "mask", "铠甲": "armor", "护甲": "armor",
    "护膝": "knee armor", "手套": "glove", "臂甲": "gauntlet", "长袍": "robe",
    "披风": "cape", "斗篷": "cloak", "裙": "skirt", "靴": "boots", "鞋": "shoes",
    "裤": "trousers", "护符": "talisman", "吊坠": "pendant", "戒指": "ring",
    "卷轴": "scroll", "书本": "book", "信纸": "parchment", "地图": "map",
    "罐子": "jar", "瓶": "bottle", "碎片": "shard", "球": "orb",
    "人影": "silhouette of a person", "人形": "human figure", "兽脸": "animal face",
    "眼睛": "eye", "树叶": "leaf", "树枝": "branch", "花朵": "flower",
    "太阳": "sun", "月亮": "moon", "星星": "stars", "羽翼": "wings",
}
_TERMS = {**_OBJECTS, **_SHAPES, **{k + "色": v for k, v in _COLOURS.items()}}
_FEATURES = re.compile("|".join(sorted(_TERMS, key=len, reverse=True)))
_FILLERS = re.compile(r"一[个只把根块张件双条]|的|[，、。]")


def appearance_prompt(query: str) -> str:
    """Keep unrecognized subjects intact instead of replacing them with a colour alone."""
    if not re.search("[一-鿿]", query):
        return query
    words = _FEATURES.findall(query)
    if not any(w in _OBJECTS for w in words):
        return query
    if len(query) > 10:
        return _FILLERS.sub(" ", query).strip()
    if len(words) < 2:
        return query
    terms = " ".join(dict.fromkeys(_TERMS[w] for w in words))
    return query + " " + terms
