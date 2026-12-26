"""Map one reviewed acquisition to an existing catalog region, without joining other facts."""
from __future__ import annotations

import re


_GUIDES = {
    "clever-guide", "graceborne-guide", "onimusha-guide", "reforged-guide",
    "age-of-night-guide", "golden-age-guide", "erte-guide",
}

# Keys are acquisition.region values. Each pair refers to the same place in both
# languages. Named sublocations are included only for unambiguous parent regions.
_PLACES = {
    "Abyssal": (("谷底森林", "abyssal woods"),),
    "Ainsel River": (
        ("安瑟尔河", "ainsel river"), ("腐败湖", "lake of rot"), ("诺克史黛拉", "nokstella"),
    ),
    "Altus": (
        ("亚坛高原", "altus plateau"), ("亚坛坑道", "altus tunnel"),
        ("日荫城", "shaded castle"), ("风车村", "windmill village"),
        ("尊贵者的英雄墓地", "sainted hero's grave"),
    ),
    "Ancient Ruins": (
        ("劳弗古遗迹", "ancient ruins of rauh"), ("劳弗古遗迹", "rauh ancient ruins"),
    ),
    "Ashen Capital": (
        ("灰城", "ashen capital"), ("灰城罗德尔", "ashen leyndell"),
        ("灰城罗德尔", "leyndell, capital of ash"), ("王城化灰后", "leyndell turns to ash"),
    ),
    "Belurat": (("塔之镇贝瑞特", "belurat"),),
    "Caelid": (
        ("盖利德", "caelid"), ("红狮子城", "redmane castle"),
        ("瑟利亚结晶坑道", "sellia crystal tunnel"), ("魔法镇瑟利亚", "sellia, town of sorcery"),
        ("瑟利亚封印监牢", "sellia evergaol"), ("盖尔要塞", "fort gael"),
    ),
    "Capital Outskirts": (("王城外围", "capital outskirts"),),
    "Cerulean": (
        ("青蓝海岸", "cerulean coast"), ("利亚指头遗迹", "finger ruins of rhia"),
        ("石棺大洞", "stone coffin fissure"),
    ),
    "Charo's Hidden Grave": (("卡罗隐藏墓地", "charo's hidden grave"),),
    "Consecrated Snowfield": (
        ("化圣雪原", "consecrated snowfield"), ("耶罗·亚尼斯坑道", "yelough anix tunnel"),
        ("安身洞窟", "cave of the forlorn"),
    ),
    "Deeproot Depths": (("深根底层", "deeproot depths"),),
    "Enir Ilim": (("艾尼尔·伊利姆", "enir-ilim"),),
    "Ensis": (("恩希斯城", "castle ensis"),),
    "Farum Azula": (
        ("逐渐崩毁的法姆·亚兹拉", "crumbling farum azula"),
        ("龙教堂祭坛", "dragon temple altar"), ("龙教堂屋顶", "dragon temple rooftop"),
    ),
    "Forbidden Lands": (("禁域", "forbidden lands"),),
    "Gravesite": (("墓地平原", "gravesite plain"),),
    "Greyoll's Dragonbarrow": (("龙墓", "dragonbarrow"), ("野兽神殿", "bestial sanctum")),
    "Haligtree": (
        ("米凯拉的圣树", "miquella's haligtree"), ("圣树镇", "haligtree town"),
        ("艾布雷菲尔", "elphael"), ("圣树分枝内墙", "elphael inner wall"),
        ("圣树排水通道", "elphael"),
    ),
    "Jagged Peak": (("尖刺山", "jagged peak"),),
    "Leyndell": (("王城罗德尔", "leyndell"), ("王城·恶兆王", "morgott, the omen king in leyndell")),
    "Limgrave": (
        ("宁姆格福", "limgrave"), ("艾雷教堂", "church of elleh"),
        ("艾雷教堂的锻造台", "smithing table at elleh"), ("关卡前方的灯", "gatefront lamp"),
        ("风暴根脚的地下墓地", "stormfoot catacombs"), ("雾林废墟", "mistwood ruins"),
        ("水唤村", "summonwater village"),
    ),
    "Liurnia": (
        ("利耶尼亚", "liurnia"), ("古遗迹断崖", "ruin-strewn precipice"),
        ("白金村", "village of the albinaurics"), ("卡利亚城寨", "caria manor"),
        ("卡利亚城寨下部", "manor lower level"),
        ("卡利亚书斋", "carian study hall"), ("湖旁结晶洞窟", "lakeside crystal cave"),
        ("结缘教堂", "church of vows"), ("菈妮魔法师塔", "ranni's rise"),
        ("绝路地下墓地", "road's end catacombs"), ("复仇者的破屋", "revenger's shack"),
    ),
    "Mohgwyn": (("蒙格温王朝", "mohgwyn dynasty mausoleum"), ("蒙格温王朝", "mohgwyn palace")),
    "Mountaintops of the Giants": (("巨人山顶", "mountaintops"), ("索尔城", "castle sol")),
    "Mt. Gelmir": (
        ("格密尔火山", "mt. gelmir"), ("火山官邸", "volcano manor"),
        ("匠人的破屋", "craftsman's shack"), ("格密尔英雄墓地", "gelmir hero's grave"),
    ),
    "Rauh Base": (
        ("劳弗古遗迹下方", "rauh base"), ("神殿镇废墟", "temple town ruins"),
        ("蝎河地下墓地", "scorpion river catacombs"),
    ),
    "Raya Lucaria Academy": (
        ("魔法学院雷亚卢卡利亚", "raya lucaria academy"),
        ("魔法学院大书库", "raya lucaria grand library"), ("讨论室", "debate parlor"),
    ),
    "Roundtable Hold": (("圆桌厅堂", "roundtable hold"),),
    "Scadu Altus": (
        ("幽影亚坛", "scadu altus"), ("惩罚要塞", "fort of reprimand"),
        ("驱暗地下墓地", "darklight catacombs"), ("波尼监牢", "bonny gaol"),
    ),
    "Shadow Keep": (("幽影城", "shadow keep"),),
    "Siofra River": (
        ("希芙拉河", "siofra river"), ("希芙拉导水桥", "siofra aqueduct"),
        ("诺克隆恩", "nokron"),
    ),
    "Specimen Storehouse": (("保藏库", "specimen storehouse"), ("幽影城保藏库", "storehouse")),
    "Stormhill": (("风暴山丘", "stormhill"),),
    "Stormveil": (("史东薇尔城", "stormveil"), ("史东薇尔断崖", "stormveil cliffside")),
    "Weeping": (("啜泣半岛", "weeping peninsula"), ("摩恩城", "castle morne")),
}

# The method has already been reviewed. Still require its action in both
# languages so a place in a prerequisite, enemy title or example is not reused.
_ACTIONS = {
    "pickup": (
        r"拾取|搜查|搜刮|检查|查看|找|遗体|尸体",
        r"\b(?:loot|pick(?:ed)? (?:it )?up|search|check|inspect|collect|look|find|corpse|body)\b",
    ),
    "chest": (r"宝箱|开箱", r"\bchest\b"),
    "merchant": (r"购买|出售", r"\b(?:buy|purchase|pay|sells|available from)\b"),
    "boss_reward": (r"击败|打倒|挑战|击杀", r"\b(?:defeat|beat|kill|challenge|hunt)\b"),
    "enemy_drop": (r"击败|打倒|击杀|掉落|入侵", r"\b(?:defeat|beat|kill|farm|drop(?:ped)?|invad\w+|invasion)\b"),
    "quest_reward": (r"支线|交谈|对话|领取|任务", r"\b(?:quest|speak|talk|conversation|reward)\b"),
    "remembrance_exchange": (r"追忆.{0,26}(?:兑换|换取)", r"\b(?:trade|exchange|give)\b.*\bremembrance\b"),
    "dragon_communion_exchange": (r"龙心脏兑换", r"\b(?:spend|trade|exchange)\b.*\bdragon hearts?\b"),
}

_MERCHANT_LABELS = {
    ("圆桌厅堂·孪生老妪", "twin maiden husks at roundtable hold"),
    ("桂奥尔龙墓·隐居商人", "isolated merchant in dragonbarrow"),
    ("宁姆格福·海岸洞窟东南方的流浪商人", "nomadic merchant southeast of coastal cave, limgrave"),
    ("宁姆格福·海岸洞窟东南方流浪商人", "nomadic merchant southeast of coastal cave, limgrave"),
}
# Reforged lists the district and the camp before giving directions. Only
# reviewed, single-region headings can disambiguate these travel directions.
_CAMP_HEADINGS = {
    "宁姆格福，南望岗哨": "southward overlook, limgrave",
    "湖之利耶尼亚，钟楼山脚营地": "beneath the belfries, liurnia",
    "湖之利耶尼亚，湖畔前哨": "lakeview advance post, liurnia",
    "湖之利耶尼亚，台地营地": "tableland encampment, liurnia",
    "湖之利耶尼亚，捕盗营地": "thief-taker encampment, liurnia",
    "盖利德，废弃路边营地": "abandoned roadside, caelid",
    "盖利德，盖尔要塞坡道": "fort gael ascent, caelid",
    "盖利德，熏烧岗哨": "smoldering watchpost, caelid",
    "格密尔火山，莱多要塞战场": "laeidd battleground, mt. gelmir",
    "格密尔火山，硫磺攀道": "sulphuric climb, mt. gelmir",
    "巨人山顶，风雪墓地营地": "snowswept graveyard, mountaintops of the giants",
    "圣树分枝艾布雷菲尔，艾布雷菲尔城墙内部营地": "elphael inner wall, elphael",
    "圣树分枝艾布雷菲尔，英雄安息地营地": "heroes' rest, elphael",
}
_VERSION = re.compile(r"(?:alpha|beta|version|v)\s*\d+(?:\.\d+)*", re.I)
# Reject alternative routes and changing or disputed placements before considering any location.
_UNCERTAIN_ZH = re.compile(
    r"或|也可|也能|另有|同时掉落|开局|出身自带|旧版|首发|未确认|不确定|不明确|未定|有出入|"
    r"改名|改称|改由|原先|原房间|原版|改为|替代|取代|移到|限时|铃珠后|铃珠【|除外|例外|持有者|"
    r"除.{1,12}外|仅首个|不同|之间的桥|传送|转交|交给.{0,4}老师|一带寻找|此外|另一个|"
    r"变为灰城|灰城阶段后|王城变|化为灰城|尚未|尚为王城|无法再|另在|则掉落|再次鸣钟|不出售|"
    r"若选择|放的是|击败玛利喀斯前|赐福以[东南西北]|"
    r"售.{1,30}售|购买.{1,30}购买|改至|已改|不在|并非|未证实|尚不清楚|尚无|另一件"
)
_UNCERTAIN_EN = re.compile(
    r"\b(?:or|also|alternatively|instead|except|formerly|renamed|previously|unconfirmed|unknown|"
    r"unclear|elsewhere|starter|starts? with|used to|moved to|not|unverified|bell bearing to|supply pledge|"
    r"alternate|contradict\w*|starts? as|portal|waygate|disappears?|report back|same location as|"
    r"vicinity of|during the later|version comes from|another lies|sells?.{1,65}sells?)\b"
)
_DEPARTURE = re.compile(r"从[^，。]{1,20}(?:往|向|出发|一侧进入|附近)")
# A label can refer to a different catalog region or an area renamed by a mod.
_AMBIGUOUS_PLACES = re.compile(
    r"王城下水道|王城地下|水井|罗德尔地下墓地|利耶尼亚大教堂|鎏金庭院|"
    r"盖利德北部.{0,18}隐居商人|安歇教堂|封印坑道|习战者的?破屋|瑟利亚隐藏洞窟|"
    r"宁姆格福神授塔|亚雷萨副墓地|城外战场|洛德大升降机|迪可达斯大升降机"
)
_NEIGHBOR_ZH = re.compile(r"附近|周围|周边|一带|外侧|外的|以[东西南北]|(?:正|往|的)?[东西南北]{1,2}(?:方|面|边|侧|的|走|前往)")
_NEIGHBOR_EN = re.compile(
    r"\b(?:near|outside|around|beyond|behind|by|toward|past|(?<!in the )(?:north|south|east|west)\w* of) "
    r"(?:the )?$"
)


def _matches(place_zh: str, place_en: str, zh: str, en: str) -> bool:
    if place_zh not in zh or place_en not in en:
        return False
    before, _, after = zh.partition(place_zh)
    if place_zh == "灰城":
        after = after.removeprefix("罗德尔")
    if before.endswith(("往", "离开", "通向", "通往", "靠近")) and not before.endswith("前往"):
        return False
    if _NEIGHBOR_ZH.match(after):
        return False
    if _NEIGHBOR_EN.search(en.partition(place_en)[0]):
        return False
    return True


def reviewed_region(dataset: str, method: str, evidence_zh: str, evidence_en: str) -> str | None:
    """Return the single bilingual acquisition region supported by this one route."""
    if dataset not in _GUIDES or method not in _ACTIONS:
        return None
    zh, en = evidence_zh.strip(), evidence_en.strip().casefold().replace("’", "'")
    action_zh, action_en = _ACTIONS[method]
    named_seller = method == "merchant" and (zh, en) in _MERCHANT_LABELS
    if not named_seller and (not re.search(action_zh, zh) or not re.search(action_en, en)):
        return None
    editions = set(_VERSION.findall(zh.casefold()))
    if editions != set(_VERSION.findall(en)) or len(editions) > 1:
        return None
    if _UNCERTAIN_ZH.search(zh) or _UNCERTAIN_EN.search(en) or _AMBIGUOUS_PLACES.search(zh):
        return None
    if method != "merchant" and (re.search(r"购买|出售", zh) or re.search(r"\b(?:buy|purchase)\b", en)):
        return None
    if method != "pickup" and ("拾取" in zh or re.search(r"\bpick (?:it )?up\b", en)):
        return None
    if method != "chest" and ("宝箱" in zh or "开箱" in zh or re.search(r"\bchest\b(?! piece)", en)):
        return None
    if method != "remembrance_exchange" and ("追忆" in zh or "remembrance" in en):
        if method != "boss_reward" or "获得" not in zh or "for remembrance" not in en:
            return None
        if "兑换" in zh or "换取" in zh or re.search(r"\b(?:trade|exchange)\b", en):
            return None
    if method != "dragon_communion_exchange" and ("龙心脏" in zh or "dragon heart" in en):
        return None
    if ("支线" in zh or "quest" in en) and ("拾取" in zh or "loot" in en or "collect" in en):
        return None
    if "营地宝箱" in zh or "camp chest" in en:
        if not (dataset == "reforged-guide" and method == "chest" and _camp(zh, en)):
            return None
    elif _DEPARTURE.search(zh):
        return None
    return _location(zh, en)


def _camp(zh: str, en: str) -> bool:
    heading = _CAMP_HEADINGS.get(zh.partition("。")[0])
    return bool(
        heading and en.startswith(heading + ". ")
        and zh.endswith("击败红眼首领后开启营地宝箱。")
        and en.endswith("clear the red-eyed leaders and open the camp chest.")
    )


def _location(zh: str, en: str) -> str | None:
    # Only a complete paired title can account for the English word Leyndell.
    # A second occurrence or a separate Chinese royal-city name remains independent.
    ashen_title = en.count("leyndell") == 1 and any(
        "leyndell" in place_en and _matches(place_zh, place_en, zh, en)
        and re.search(rf"\b{re.escape(place_en)}\b", en)
        for place_zh, place_en in _PLACES["Ashen Capital"]
    )
    regions: set[str] = set()
    matches: set[str] = set()
    unmatched_zh: set[str] = set()
    unmatched_en: set[str] = set()
    for region, names in _PLACES.items():
        for place_zh, place_en in names:
            if ashen_title and place_en == "leyndell" and place_zh not in zh:
                continue
            if place_zh in zh or place_en in en:
                regions.add(region)
                if _matches(place_zh, place_en, zh, en):
                    matches.add(region)
                elif place_zh not in zh:
                    unmatched_en.add(place_en)
                elif place_en not in en:
                    unmatched_zh.add(place_zh)
    if unmatched_zh and unmatched_en:
        return None
    if "Ashen Capital" in regions and (
        "royal capital" in en or "王城阶段" in zh or "王城时期" in zh
        or re.search(r"\b(?:before|until) leyndell turns to ash\b", en)
    ):
        return None
    # Distinguish a named sublocation from two destinations.
    if (
        regions == {"Shadow Keep", "Specimen Storehouse"} and matches == regions
        and "幽影城保藏库" in zh
        and ("shadow keep's storehouse" in en or "storehouse, first floor in shadow keep" in en)
    ):
        return "Specimen Storehouse"
    if len(regions) != 1 or not matches:
        return None
    return next(iter(matches))
