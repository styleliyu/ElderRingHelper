"""Bound name, alias and equipment series cues for visual search."""
from __future__ import annotations

from collections import Counter
from collections.abc import Iterable
from dataclasses import dataclass
import re
import unicodedata


def _normalized(value: str) -> str:
    return unicodedata.normalize("NFKC", value).casefold().strip().replace("’", "'")


_DESCRIPTORS = frozenset(
    "red green blue gold golden silver white black dark yellow orange brown grey gray purple pink "
    "small large long short thin round square metal steel iron wooden leather stone "
    "one two three four five pair double single bright glowing curved straight blade shield "
    "out over below above with inside around across from knight armor blade sword helm set "
    "黄金 白银 金属 皮革 石质 木制 圆形 方形 长柄 大盾 大剑 长剑 短剑".split()
)


_REQUEST = re.compile(
    r"^(?:(?:请|帮我|我想|给我|怎么|想要|能不能)?(?:找一下|找找|找|搜一下|搜|看看|查查|查|看下|要)"
    r"|(?:show me|find|look(?:ing)? for|i want|please|the|that|this|an?)\s+)+"
)
_EQUIPMENT = re.compile(
    r"剑|杖|刀|盾|戟|枪|斧|弓|箭|鞭|盔|甲|靴|袍|衣|裤|帽|爪|铠|手套|法术|祷告|骨灰|战灰|护符|护手|头巾|套装"
)


def _family_cue(query: str, term: str) -> bool:
    if term in _DESCRIPTORS or term.endswith("色"):
        return False
    if term.isascii():
        return bool(re.search(r"(?:^|\b(?:from|of) (?:the )?)" + re.escape(term) + r"\b", query))
    if not query.startswith(term):
        return False
    tail = query[len(term):]
    return not tail or tail.startswith(("的", "那", "这", "系列", "套装")) or bool(_EQUIPMENT.search(tail))


def _terms(value: str) -> set[str]:
    result = set()
    for word in re.findall(r"[a-z0-9]+|[一-鿿]+", value):
        if word.isascii():
            if len(word) >= 3:
                result.add(word)
        else:
            for length in range(2, min(9, len(word)) + 1):
                result.update(word[i:i + length] for i in range(len(word) - length + 1))
    return result


@dataclass(frozen=True, slots=True)
class NameMatch:
    asset: str
    entity_id: str
    exact: bool
    family: bool


class IconNames:
    def __init__(self, records: Iterable[tuple[str, str, str, tuple[str, ...]]]) -> None:
        self._entries = []
        self._index: dict[str, set[int]] = {}
        self._exact: dict[str, set[int]] = {}
        for asset, entity_id, name, aliases in records:
            index = len(self._entries)
            names = tuple(dict.fromkeys(_normalized(term) for term in (name, *aliases)))
            self._entries.append((asset, entity_id, names))
            for term in names:
                self._exact.setdefault(term, set()).add(index)
                for part in _terms(term):
                    self._index.setdefault(part, set()).add(index)

    def search(self, query: str, allowed: frozenset[str]) -> list[NameMatch]:
        query = _normalized(query)
        if not allowed:
            return []
        weights: Counter[int] = Counter()
        direct = self._exact.get(query)
        if not direct:
            query = _REQUEST.sub("", query).strip()
        exact = direct or self._exact.get(query, set())
        for i in exact:
            if self._entries[i][1] in allowed:
                weights[i] = 1000 if self._entries[i][2][0] == query else 100
        all_terms = _terms(query)
        terms = {t for t in all_terms if 0 < len(self._index.get(t, ())) < 150}
        prefix: set[int] = set()
        for term in sorted(terms, key=lambda t: (-len(t), t)):
            rows = self._index[term]
            if _family_cue(query, term):
                starts = {
                    i for i in rows if self._entries[i][1] in allowed
                    and any(n.startswith(term) for n in self._entries[i][2])
                }
                if len({self._entries[i][1] for i in starts}) >= 2:
                    prefix.update(starts)
            if any(term != other and term in other for other in terms):
                continue
            for i in rows:
                if self._entries[i][1] in allowed:
                    weights[i] += min(6, len(term))
        # A common gear word can disambiguate an existing series but cannot create one.
        qualifiers = all_terms - terms
        for i in prefix:
            weights[i] += sum(min(6, len(t)) for t in qualifiers if i in self._index.get(t, ()))
            if not any("(" in name for name in self._entries[i][2]):
                weights[i] += 1
        found: dict[str, NameMatch] = {}
        for i in sorted(weights, key=lambda i: (-weights[i], i)):
            asset, entity_id, _ = self._entries[i]
            if entity_id in allowed:
                found.setdefault(asset, NameMatch(asset, entity_id, i in exact, i in prefix))
        return list(found.values())
