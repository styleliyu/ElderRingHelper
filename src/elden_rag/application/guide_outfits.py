"""Build three-piece wearable outfits from reviewed, same-tier armor records."""
from __future__ import annotations

from collections import Counter, defaultdict
from collections.abc import Iterable, Mapping
from itertools import combinations
import re

from elden_rag.domain.mod_items import ModItem
from elden_rag.storage.guide_links import GuideLink


_Pair = tuple[str, str]
_ARMOR = re.compile(r"er:armor:onimusha-guide-([a-z0-9]+(?:-[a-z0-9]+)*)")
_SLOTS = (("身体", "Chest"), ("手部", "Arms"), ("腿部", "Legs"))
_PRICE = re.compile(r"在圆桌厅堂的鬼武者商店购买，单件 ([1-9][0-9]{0,2}(?:,[0-9]{3}){0,2}|[1-9][0-9]{3,8}) 卢恩。")
_VERSION = re.compile(r"鬼武者 ([0-9]+(?:\.[0-9]+)*) · Wiki 资料")
_REVISION = re.compile(r"(?:Wiki ([1-9][0-9]*) · |Consulted )[0-9]{4}-[0-9]{2}-[0-9]{2}")


def _fact(item: ModItem, zh: str, en: str) -> _Pair | None:
    matches = [f for f in item.facts if f.label_zh == zh or f.label_en.casefold() == en.casefold()]
    if len(matches) != 1 or (matches[0].label_zh, matches[0].label_en) != (zh, en):
        return None
    return matches[0].value_zh, matches[0].value_en


def _unit_price(item: ModItem) -> int | None:
    pair = _fact(item, "单件售价", "Unit price")
    if not pair or not (amount := _PRICE.fullmatch(pair[0])):
        return None
    if pair[1] != f"Buy at the Onimusha Shop at Roundtable Hold for {amount[1]} runes per piece.":
        return None
    return int(amount[1].replace(",", ""))


def _equipment_revision(item: ModItem, chest: str) -> str | None:
    # Only the shared equipment article can tie these price rows together. Shop and class pages are incidental.
    if not re.fullmatch(r"[A-Za-z][\w '’-]*", chest) or chest == "Onimusha Shop":
        return None
    url = "https://eronimusha.wiki.gg/wiki/" + chest.replace(" ", "_")
    sources = [s for s in item.sources if s.url == url]
    locator = f"Elden Ring × Onimusha Wiki contributors · {chest} · CC BY-SA 4.0"
    if len(sources) != 1 or sources[0].locator != locator:
        return None
    revision = _REVISION.fullmatch(sources[0].revision)
    if not revision:
        return None
    # A consultation date identifies an article, but makes no claim about its oldid.
    return revision[1] or ""


def _same_tier(zh: list[str], en: list[str]) -> bool:
    tiers = set()
    for name, english in zip(zh, en, strict=True):
        chinese = re.findall(r"[初终一二三四五六七八九十0-9]+阶", name)
        translated = re.findall(r"\b(?:lv\s*[0-9]+|level\s*[0-9]+|max)\b", english, re.I)
        if not chinese and not translated:
            tiers.add("")
        elif (len(chinese) == len(translated) == 1 and name.endswith(chinese[0])
              and english.endswith(" " + translated[0])
              and (chinese[0], translated[0]) in {("初阶", "Lv1"), ("二阶", "Lv2"), ("终阶", "MAX")}):
            tiers.add(chinese[0])
        else:
            return False
    return len(tiers) == 1


def _starting_class(item: ModItem, name: _Pair) -> _Pair | None:
    starter = _fact(item, "开局出身", "Starting class")
    if not starter:
        return None
    zh = re.fullmatch(r"([\u3400-\u9fff]+)开局装备", starter[0])
    en = re.fullmatch(r"([^\W\d_]+(?:[ '-][^\W\d_]+)*) starting equipment", starter[1])
    if not zh or not en or not re.search("[a-zA-Z]", en[1]):
        return None
    if re.search(r"未知|待核实|不明|尚未|或", zh[1]) or re.search(r"\b(?:unknown|unconfirmed|or|and)\b", en[1], re.I):
        return None
    if any(f.label_zh == "开局获取" or f.label_en == "Starting gear" for f in item.facts):
        if _fact(item, "开局获取", "Starting gear") != (
            f"{zh[1]}开局自带{name[0]}。", f"{en[1]} starts with {name[1]}.",
        ):
            return None
    return zh[1], en[1]


def _verified_pair(
    links: list[GuideLink], titles: dict[str, _Pair], matching: _Pair, chest: str,
) -> bool:
    for edge in links:
        if (edge.source_type != "armor" or edge.target_type != "armor" or edge.recipe is not None
                or edge.evidence_id not in (edge.source_id, edge.target_id)
                or (edge.source_name_zh, edge.source_name_en) != titles[edge.source_id]
                or (edge.target_name_zh, edge.target_name_en) != titles[edge.target_id]
                or (edge.evidence_zh, edge.evidence_en) != matching):
            return False
        if edge.qualifier_zh is not None or edge.qualifier_en is not None:
            zh, en = titles[chest]
            if (chest in (edge.source_id, edge.target_id)
                    or edge.qualifier_zh != f"{zh}同套部件，分别占用手部和腿部栏。"
                    or edge.qualifier_en != f"Matching arm and leg pieces from the {en} set."):
                return False
    return bool(links)


def _assemble(
    matching: _Pair, ids: list[str], items: Mapping[str, ModItem], titles: dict[str, _Pair],
    edges: Mapping[frozenset[str], list[GuideLink]],
) -> dict | None:
    zh, en = matching[0].split("、"), matching[1].split(", ")
    if len(ids) != 3 or len(zh) != 3 or len(en) != 3 or not _same_tier(zh, en):
        return None
    by_title = {titles[eid]: eid for eid in ids}
    if set(by_title) != set(zip(zh, en)) or len(by_title) != 3:
        return None
    ordered = [by_title[pair] for pair in zip(zh, en)]
    members = []
    editions: set[str] = set()
    revisions: set[str] = set()
    prices: set[int] = set()
    starters: set[_Pair | None] = set()
    for eid, slot in zip(ordered, _SLOTS, strict=True):
        item = items[eid]
        if _fact(item, "装备部位", "Slot") != slot:
            return None
        version = _fact(item, "适用版本", "Version")
        if not version or not (edition := _VERSION.fullmatch(version[0])):
            return None
        if version[1] != f"Onimusha {edition[1]} · Wiki reference":
            return None
        revision = _equipment_revision(item, en[0])
        price = _unit_price(item)
        if revision is None or price is None:
            return None
        editions.add(edition[1])
        if revision:
            revisions.add(revision)
        prices.add(price)
        starters.add(_starting_class(item, titles[eid]))
        members.append({
            "entity_id": eid, "slot": slot[1].lower(), "name_zh": titles[eid][0],
            "name_en": titles[eid][1], "unit_runes": price,
        })
    if len(editions) != 1 or len(revisions) > 1 or len(prices) != 1:
        return None
    for pair in combinations(ordered, 2):
        if not _verified_pair(edges.get(frozenset(pair), []), titles, matching, ordered[0]):
            return None
    starter = starters.pop() if len(starters) == 1 else None
    return {
        "members": members,
        "starting_class_zh": starter[0] if starter else None,
        "starting_class_en": starter[1] if starter else None,
    }


def guide_outfits(
    dataset: str, items: Mapping[str, ModItem], names: Mapping[str, str],
    english: Mapping[str, str | None], links: Iterable[GuideLink],
) -> dict[str, dict]:
    """Index each complete outfit by its three members. Cross-tier links cannot fill a missing edge."""
    if dataset != "onimusha-guide":
        return {}
    owned = [eid for eid in items if (match := _ARMOR.fullmatch(eid)) and len(match[1]) <= 80]
    zh_count = Counter(names.get(eid) for eid in owned)
    en_count = Counter(english.get(eid) for eid in owned)
    titles: dict[str, _Pair] = {}
    groups: dict[_Pair, list[str]] = defaultdict(list)
    for eid in owned:
        zh, en = names.get(eid), english.get(eid)
        matching = _fact(items[eid], "同套部件", "Matching pieces")
        if not matching or not zh or not en or zh_count[zh] != 1 or en_count[en] != 1:
            continue
        if not re.search(r"[\u3400-\u9fff]", zh) or not re.search("[A-Za-z]", en) or re.search(r"[\u3400-\u9fff]", en):
            continue
        titles[eid] = zh, en
        groups[matching].append(eid)

    edges: dict[frozenset[str], list[GuideLink]] = defaultdict(list)
    for edge in links:
        if edge.kind == "related" and edge.source_id in titles and edge.target_id in titles:
            edges[frozenset((edge.source_id, edge.target_id))].append(edge)
    result: dict[str, dict] = {}
    for matching, ids in groups.items():
        outfit = _assemble(matching, ids, items, titles, edges)
        if outfit:
            result.update(dict.fromkeys(ids, outfit))
    return result
