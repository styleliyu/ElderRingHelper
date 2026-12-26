"""Explicit requests for one starting loadout or a single shop's inventory."""
from __future__ import annotations

import re
from typing import Literal, NamedTuple
import unicodedata


_KIND = Literal["class", "npc"]
_CLASS = r"哪一?[个种些]?(?:初始|起始|开局|出生)?(?:职业|出身)"
_START = r"(?:一开始|开局|起始|初始|出生时?)"
_EQUIP = r"(?:自带|带有|带上?|配有|拥有|有|携带|拿到?|获得|装备了?|给)"
_SHOP = r"(?:商人|商贩|商店|店铺|店家)"
_BUY = r"(?:购买|购入|买(?:到|齐|下)?)"
_REQUESTS: tuple[tuple[_KIND, re.Pattern[str]], ...] = (
    ("class", re.compile(
        rf"{_CLASS}{_START}?(?:就|能|可以|会)?(?:同时|一起)?{_EQUIP}\s*(.+)"
    )),
    ("class", re.compile(
        rf"{_START}(?:时)?(?:我)?(?:想要?|要|能)?(?:同时|一起|就)?{_EQUIP}\s*(.+?)"
        rf"\s*(?:,\s*(?:该|应该)?(?:选择?|用)|的是|是)\s*{_CLASS}"
    )),
    ("class", re.compile(
        r"(?:which|what) (?:starting |initial )?class (?:starts? (?:out )?with|comes? with|"
        r"begins? with|gets?|has|carries|is equipped with) (.+)"
    )),
    ("npc", re.compile(
        rf"(?:开局|前期|一开始)?(?:我)?(?:想要?|要|能|可以)?(?:找|向|从|在)?"
        rf"(?:哪一?[个位家名]?|同一[个位家名]?|一[个位家名]){_SHOP}(?:那里|那儿|处|手里)?"
        rf"(?:就|能|可以)?(?:同时|一起|都)?(?:出售|售卖|有卖|卖|供应|{_BUY})\s*(.+)"
    )),
    ("npc", re.compile(
        r"(?:which|what) (?:single )?(?:merchant|vendor|trader|shop(?:keeper)?) "
        r"(?:sells?|stocks?|carries|offers|has) (.+)"
    )),
    ("npc", re.compile(
        r"where can i (?:buy|get|purchase) (.+?) (?:from|at) (?:the same|one|a single) "
        r"(?:merchant|vendor|shop(?:keeper)?|trader)"
    )),
)
_TAIL = re.compile(
    r"(?:\s+(?:all )?(?:together|in one place|at once|at the start|early on|right from the start))+?$"
    r"|,\s*(?:谁家|哪家|哪位商人)(?:这([两二三四五六2-6])[样种件把])?(?:全|都)(?:有|卖|出售)$"
)
_EXCLUDE = re.compile(
    r"[/|]|或|不|没有|没卖|除|另一|而非|并非|任[意一选]|分别|之一|还是|二选一|计划|别处|其中一种"
    r"|无法|无货|下架|售罄|缺货|取消|原先|曾经|未(?:列|有|含|出售|上架|实装)|n't\b"
    r"|\b(?:or|either|except|without|not|no|never|instead|another|different|separately|elsewhere|sold by|"
    r"whereas|while|but|removed|planned|previously|formerly|might|may|cannot|sold out|out of stock|used to)\b"
)
_SPLIT = re.compile(r"\s*(?:[,、]\s*(?:\b(?:and|plus)\b)?|以及|[和与及]|\b(?:and|plus)\b)\s*")
_QUOTED = re.compile(r'「[^」]+」|『[^』]+』|《[^》]+》|“[^”]+”|"[^"]+"')
_FRAGMENT = re.compile(r"[。!?！？;；\r\n]+|(?<!\d)\.|\.(?!\d)")
_EVIDENCE = {
    "class": re.compile(
        rf"{_START}(?:就|还|同时)?{_EQUIP}|随身携带|武器和道具|"
        r"(?:初始|初期|开局|起始)(?:武器|装备|配备)(?:清单)?(?:列有|包括|为|是)?|"
        r"\b(?:(?:starts?|begins?|opens?) (?:out )?with|"
        r"(?:starting|starter|initial) (?:gear|kit|loadout|equipment|weapons|arms|outfit)(?: lists| includes)?)\b"
    ),
    "npc": re.compile(
        r"新增商品|商店清单(?:[^。,.]{0,20}?列出)?|上架|出售|售卖|有卖|库存(?:包括|为|有)?|"
        r"\b(?:sells?|stocks|carries|offers|(?:new )?stock(?:(?: in [a-z0-9. ]{1,30})? includes|"
        r" (?:the )?(?:undated )?shop table lists)?|"
        r"(?:shop|weapons) table lists|inventory(?: includes)?)\b"
    ),
}
_NUMBERS = {word: index for index, word in enumerate(
    "one two three four five six seven eight nine ten eleven twelve thirteen fourteen fifteen "
    "sixteen seventeen eighteen nineteen twenty".split(), 1,
)}
_DIGITS = {ch: index for index, ch in enumerate("零一二三四五六七八九")} | {"两": 2}
_CLASSIFIER = r"[支枝根发把柄张件个枚瓶套]"
_COUNT = re.compile(
    rf"(?:(\d{{1,4}}|[一二两三四五六七八九]?十[一二三四五六七八九]?|[一二两三四五六七八九]|多少|几)\s*"
    rf"{_CLASSIFIER}\s*|(\d{{1,4}}|{'|'.join(_NUMBERS)}|how many)\s+)(.+)"
)
_TIMES = re.compile(r"(.+?)\s*[×x]\s*(\d{1,4})")
_GENERIC = frozenset(
    "武器 装备 防具 道具 东西 物品 商品 价格 位置 谁 哪个 开局 商人 职业 出身 "
    "items equipment armor armour weapons gear both either price location".split()
)
_OTHER_QUESTION = re.compile(
    r"哪里|怎么|为何|如何|多少(?:钱|卢恩)|售价|能否|哪个|区别|搭配|比较|适合|"
    r"\b(?:what|when|where|who|why|which|whether|price|cost|better|best|vs|compare|worth)\b"
)


def _normalize(text: str) -> str:
    return " ".join(unicodedata.normalize("NFKC", text).casefold().replace("’", "'").split())


def _parts(text: str) -> list[str]:
    """A conjunction inside a quoted title does not create two items."""
    titles = [title.span() for title in _QUOTED.finditer(text)]
    if not titles:
        return _SPLIT.split(text)
    parts = []
    start = 0
    for separator in _SPLIT.finditer(text):
        if not any(left < separator.start() < right for left, right in titles):
            parts.append(text[start:separator.start()])
            start = separator.end()
    return [*parts, text[start:]]


def _count(text: str) -> int | Literal["?"]:
    if text in {"多少", "几", "how many"}:
        return "?"
    if text.isdecimal():
        return int(text)
    if text in _NUMBERS:
        return _NUMBERS[text]
    if text in _DIGITS:
        return _DIGITS[text]
    tens, _, ones = text.partition("十")
    return _DIGITS.get(tens, 1) * 10 + _DIGITS.get(ones, 0)


class _Item(NamedTuple):
    name: str
    quantity: int | Literal["?"] | None

    def supports(self, wanted: _Item) -> bool:
        counted_plural = (self.quantity is not None and wanted.quantity is not None
                          and (self.name + "s" == wanted.name or wanted.name + "s" == self.name))
        if self.quantity == "?" or (self.name != wanted.name and not counted_plural):
            return False
        if wanted.quantity == "?":
            return self.quantity is not None
        return wanted.quantity is None or self.quantity == wanted.quantity


def _item(text: str, *, evidence: bool = False) -> _Item | None:
    text = re.sub(r"^(?:(?:a|an|the|both) |另有|还有|并有|还带|再加上|以及)+", "", text.strip()).strip()
    if evidence:
        text = re.sub(
            r" (?:for (?:melee|ranged attacks?)|at [\d,]+ each|at [^,]+ shop|with its .+)$", "", text,
        )
    quantity = None
    if match := _COUNT.fullmatch(text):
        text = match[3]
        quantity = _count(match[1] or match[2])
    elif match := _TIMES.fullmatch(text):
        text, quantity = match[1], int(match[2])
    text = text.strip("「」『』《》“”\" ")
    if not 1 <= len(text) <= 64 or text in _GENERIC or quantity == 0:
        return None
    if not text[0].isalpha() or not all(c.isalpha() or c in "' -" for c in text):
        return None
    if len(text) == 1 and text.isascii():
        return None
    return _Item(text, quantity)


class GuideOwner(NamedTuple):
    """A single result category and the inventory entries it must substantiate."""

    kind: _KIND
    items: tuple[_Item, ...]

    @property
    def required(self) -> tuple[str, ...]:
        return tuple(item.name for item in self.items)

    def matches(self, text: str) -> bool:
        """Check a single candidate-owned passage. Never join different lists."""
        for raw in _FRAGMENT.split(text):
            sentence = _normalize(raw)
            if not sentence or len(sentence) > 700 or _EXCLUDE.search(sentence):
                continue
            markers = list(_EVIDENCE[self.kind].finditer(sentence))
            if len(markers) != 1:
                continue
            inventory = sentence[markers[0].end():].lstrip(" :")
            entries = tuple(item for part in _parts(inventory) if (item := _item(part, evidence=True)))
            if all(any(entry.supports(wanted) for entry in entries) for wanted in self.items):
                return True
        return False


def guide_owner(query: str) -> GuideOwner | None:
    """Parse the original query before tokenization removes commas and slashes."""
    if not query or len(query) > 320:
        return None
    text = _normalize(query).removeprefix("请问").strip(" ,!?。.")
    if _EXCLUDE.search(text):
        return None
    for kind, pattern in _REQUESTS:
        if not (match := pattern.fullmatch(text)):
            continue
        inventory = match[1]
        tail = _TAIL.search(inventory)
        if tail:
            inventory = inventory[:tail.start()]
        if _OTHER_QUESTION.search(inventory):
            return None
        parts = _parts(inventory)
        if not 1 <= len(parts) <= 6:
            return None
        if tail and tail[1] and _count(tail[1]) != len(parts):
            return None
        items = tuple(item for part in parts if (item := _item(part)))
        if len(items) != len(parts) or len({item.name for item in items}) != len(parts):
            return None
        if (len(items) == 1 and items[0].quantity is None) or all(
            len(item.name) == 1 and item.quantity is None for item in items
        ):
            return None
        return GuideOwner(kind, items)
    return None
