"""Conservative display forms for bilingual scroll titles in the name-only catalog."""
from __future__ import annotations

from collections.abc import Callable, Iterable, Mapping
from functools import lru_cache
import re
import unicodedata

AliasLookup = Callable[[str], Iterable[Mapping[str, object]]]
_GUIDE_ITEM = re.compile(r"er:item:[a-z][a-z0-9-]*-guide-([a-z0-9]+(?:-[a-z0-9]+)*)")
_BREAK = re.compile(r"[\x00-\x1f\x7f\u2028\u2029]")
_ZH_TITLE = re.compile(r"卷轴 *: *(.+)")
_EN_TITLE = re.compile(r"scroll *: *(.+)")


def _key(text: str) -> str:
    raw = unicodedata.normalize("NFKC", text).strip().casefold().replace("’", "'")
    return re.sub(" *: *", ":", raw)


@lru_cache(maxsize=256)
def _needle(text: str) -> str:
    if _BREAK.search(text):
        return ""
    value = _key(text)
    if value.startswith("《") and value.endswith("》"):
        value = value[1:-1].strip()
    return value


@lru_cache(maxsize=512)
def _forms(zh: str, en: str) -> frozenset[str]:
    z = _ZH_TITLE.fullmatch(zh)
    e = _EN_TITLE.fullmatch(en)
    short_zh, short_en = z[1] if z else zh, e[1] if e else en
    titles = {zh, en, short_zh, short_en}
    for first, second in ((short_zh, short_en), (short_en, short_zh), (zh, en), (en, zh)):
        titles.update((first + " " + second, first + " / " + second, first + "/" + second))
    if zh.endswith("卷轴") and en.endswith(" scroll"):
        short_zh = zh.removesuffix("卷轴").removesuffix("的")
        short_en = en.removesuffix(" scroll").removesuffix("'s")
    if len(short_zh) < 2 or len(short_en) < 3:
        return frozenset()
    for title in (short_zh, short_en):
        titles.update((
            "卷轴:" + title, "卷轴 " + title, title + " 卷轴",
            "scroll:" + title, "scroll " + title, title + " scroll",
        ))
    titles.update(("卷轴" + short_zh, short_zh + "卷轴"))
    if short_zh.endswith("手记") and short_en.startswith("notes on "):
        subject = short_zh.removesuffix("手记")
        if len(subject) >= 2:
            titles.update(("手记:" + subject, "手记 " + subject))
    return frozenset(titles)


def matches_guide_title(
    entity_id: str,
    name_zh: str,
    name_en: str | None,
    query: str,
    aliases_for_entity: AliasLookup | None = None,
) -> bool:
    """Require one article's complete titles. Never join fragments across names or aliases."""
    if not entity_id.startswith("er:item:") or not name_zh or not name_en:
        return False
    owner = _GUIDE_ITEM.fullmatch(entity_id)
    if not owner:
        return False
    zh, en = _key(name_zh), _key(name_en)
    named = bool(_EN_TITLE.fullmatch(en) or (zh.endswith("卷轴") and en.endswith(" scroll")))
    if not named and (not owner[1].startswith("scroll-") or not callable(aliases_for_entity)):
        return False
    if _needle(query) not in _forms(zh, en):
        return False
    if named:
        return True
    # An internal slug alone cannot certify a title whose display names both omit the item type.
    if aliases_for_entity is None:
        return False
    for row in aliases_for_entity(entity_id):
        if row.get("entity_id", entity_id) != entity_id or row.get("alias_type") != "alias":
            continue
        value = row.get("alias") or row.get("alias_text")
        if isinstance(value, str) and _needle(value) in {"卷轴:" + zh, "scroll:" + en}:
            return True
    return False
