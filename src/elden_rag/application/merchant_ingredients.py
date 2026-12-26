"""Identify recipe ingredients with one independently documented, regular retail lot."""
from __future__ import annotations

from collections import Counter, defaultdict
from collections.abc import Iterable, Mapping
from dataclasses import dataclass
import re
from unicodedata import normalize
from urllib.parse import unquote

from elden_rag.domain.guide import GuideIngredient, guide_recipe
from elden_rag.domain.mod_items import ModItem, ModItemFact, ModItemSource
from elden_rag.storage.guide_links import GuideLink


_ENTITY = re.compile(r"er:(item|material|consumable|npc):reforged-guide-([a-z0-9]+(?:-[a-z0-9]+)*)")
_SHOP = "er:npc:reforged-guide-merchant-"
_PAGE = "https://err.fandom.com/wiki/Merchants#"
_INVENTORY = re.compile(r"(不?限量商品)( [1-9][0-9]*)?")
_STOCK = re.compile(
    r"([^×（）]+?)(?: ×([1-9][0-9]{0,8}))?（(?:(单价|每组) )?([1-9][0-9]{0,8}) 卢恩(?:，([^，（）]+))?）"
)
_Pair = tuple[str, str]


def _key(text: str) -> str:
    return re.sub(r"[\s【】\[\]]", "", normalize("NFKC", text).casefold().replace("’", "'").replace("‘", "'"))


def _fact(item: ModItem, zh: str, en: str) -> _Pair | None:
    hits = [f for f in item.facts if f.label_zh == zh or f.label_en.casefold() == en.casefold()]
    if len(hits) != 1 or (hits[0].label_zh, hits[0].label_en) != (zh, en):
        return None
    return hits[0].value_zh, hits[0].value_en


def _inventory(item: ModItem, seller: str) -> tuple[str, ModItemSource] | None:
    pair = _fact(item, "商店版本", "Inventory version")
    version = re.fullmatch(r"重铸 ([0-9]+(?:\.[0-9]+){1,5}) 商店清单。", pair[0]) if pair else None
    if not version or not pair or pair[1] != f"Reforged {version[1]} shop inventory.":
        return None
    # Material cards also cite inventory art. Only the merchant's anchored inventory is a sale source.
    refs = [s for s in item.sources if (s.url.startswith(_PAGE) or s.locator.startswith("ERR Wiki · Merchants · "))
            and (s.url, s.locator) != (_PAGE + "Supply_Pledge_Items", "ERR Wiki · Merchants · Supply Pledge Items")]
    if len(refs) != 1:
        return None
    ref = refs[0]
    if (not ref.url.startswith(_PAGE) or unquote(ref.url[len(_PAGE):]).replace("_", " ") != seller
            or ref.locator != f"ERR Wiki · Merchants · {seller} · inventory {version[1]}"
            or not re.fullmatch(r"[0-9]{4}-[0-9]{2}-[0-9]{2} · r[1-9][0-9]*", ref.revision)):
        return None
    return version[1], ref


@dataclass(frozen=True, slots=True)
class _Lot:
    merchant: str
    names: _Pair
    price: int
    limit: int | None
    regular: bool


def _stock_row(fact: ModItemFact) -> bool:
    return (fact.label_zh.startswith(("限量商品", "不限量商品"))
            or fact.label_en.casefold().startswith(("limited stock", "unlimited stock")))


def _offers(eid: str, shop: ModItem) -> list[_Lot]:
    groups: dict[bool, list[str]] = defaultdict(list)
    rows = []
    for fact in shop.facts:
        if not _stock_row(fact):
            continue
        header = _INVENTORY.fullmatch(fact.label_zh)
        if not header:
            return []
        limited = header[1] == "限量商品"
        part = header[2] or ""
        if fact.label_en != ("Limited stock" if limited else "Unlimited stock") + part:
            return []
        groups[limited].append(part)
        zh, en = fact.value_zh.split("、"), fact.value_en.split(" · ")
        if len(zh) != len(en) or len(zh) > (4 if limited else 3):
            return []
        for original, translated in zip(zh, en):
            match = _STOCK.fullmatch(original)
            if not match or limited != bool(match[2]) or limited != bool(match[3]):
                return []
            name, amount, unit, price, condition = match.groups()
            other = translated.partition(" ×" if limited else " (")[0]
            if name.strip() != name or not other.strip() or other.strip() != other or "×" in other:
                return []
            cap = f" ×{amount}" if limited else ""
            per = (" per set" if unit == "每组" else " each") if limited else ""
            prefix = f"{other}{cap} ({price} runes{per}"
            suffix = translated.removeprefix(prefix)
            if suffix == translated or int(amount or 1) * int(price) > 2**53 - 1:
                return []
            if not (re.fullmatch(r", [^)]+\)", suffix) if condition else suffix == ")"):
                return []
            # Keep every other lot in the collision check, even bundles and conditional stock.
            rows.append(_Lot(eid, (name, other), int(price), int(amount) if amount else None,
                             unit != "每组" and not condition))
    for parts in groups.values():
        if parts != ([""] if len(parts) == 1 else [f" {i + 1}" for i in range(len(parts))]):
            return []
    return rows


def _bound(edge: GuideLink, titles: Mapping[str, _Pair]) -> bool:
    return (edge.source_id != edge.target_id and edge.evidence_id == edge.source_id
            and titles.get(edge.source_id) == (edge.source_name_zh, edge.source_name_en)
            and titles.get(edge.target_id) == (edge.target_name_zh, edge.target_name_en)
            and edge.source_type == edge.source_id.split(":")[1]
            and edge.target_type == edge.target_id.split(":")[1])


def _ingredients(
    rows: list[GuideLink], items: Mapping[str, ModItem], titles: Mapping[str, _Pair],
) -> set[str]:
    if not all(_bound(row, titles) and row.recipe and "npc" not in (row.source_type, row.target_type) for row in rows):
        return set()
    first = rows[0]
    if _fact(items[first.source_id], "制作配方", "Crafting recipe") != (first.evidence_zh, first.evidence_en):
        return set()
    ingredients = [GuideIngredient(
        row.target_id, row.target_name_zh, row.target_name_en, row.evidence_zh, row.evidence_en,
        row.qualifier_zh, row.qualifier_en,
    ) for row in rows]
    try:
        verified = guide_recipe(first.source_name_zh, first.source_name_en, ingredients)
    except ValueError:
        return set()
    if any(row.recipe != verified[row.target_id] for row in rows):
        return set()
    return set(verified)


def _sale(
    edge: GuideLink, lot: _Lot, item: ModItem, titles: Mapping[str, _Pair], source: tuple[str, ModItemSource],
) -> bool:
    if (not lot.regular or edge.target_id != lot.merchant or not _bound(edge, titles)
            or edge.qualifier_zh is not None or edge.qualifier_en is not None or edge.recipe is not None):
        return False
    zh, en = titles[lot.merchant]
    cap_zh = "不限量" if lot.limit is None else f"限购 {lot.limit}"
    cap_en = "unlimited" if lot.limit is None else f"stock {lot.limit}"
    claim = (f"{zh}出售，{cap_zh}，单价 {lot.price} 卢恩。", f"Sold by {en}, {cap_en} at {lot.price} runes each.")
    routes = [(a.evidence_zh, a.evidence_en) for a in item.acquisition_evidence if a.method == "merchant"]
    return (item.acquisition_types.count("merchant") == 1 and routes == [claim]
            and _fact(item, "商店货源", "Shop") == claim == (edge.evidence_zh, edge.evidence_en)
            and _inventory(item, en) == source)


def merchant_ingredients(
    dataset: str, items: Mapping[str, ModItem], names: Mapping[str, str],
    english: Mapping[str, str | None], links: Iterable[GuideLink],
) -> list[dict]:
    """Require an intact fixed recipe and a unique item → merchant witness in the same build."""
    if dataset != "reforged-guide":
        return []
    titles = {}
    for eid in items:
        owner = _ENTITY.fullmatch(eid)
        zh, en = names.get(eid), english.get(eid)
        if owner and len(owner[2]) <= 80 and zh and en:
            titles[eid] = zh, en
    recipes: dict[str, list[GuideLink]] = defaultdict(list)
    sales: dict[str, list[GuideLink]] = defaultdict(list)
    for edge in links:
        if edge.kind == "crafting_ingredient":
            recipes[edge.source_id].append(edge)
        elif edge.kind == "related" and edge.target_id.startswith(_SHOP):
            sales[edge.source_id].append(edge)
        elif edge.kind == "related" and edge.source_id.startswith(_SHOP):
            sales[edge.target_id].append(edge)
    candidates = set()
    for edges in recipes.values():
        if any(row.target_id in sales for row in edges):
            candidates.update(_ingredients(edges, items, titles))
    if not candidates.intersection(sales):
        return []

    rows = []
    sources = {}
    for eid, shop in items.items():
        if not eid.startswith("er:npc:reforged-guide-") or not any(_stock_row(f) for f in shop.facts):
            continue
        if not eid.startswith(_SHOP) or eid not in titles:
            return []
        source = _inventory(shop, titles[eid][1])
        offers = _offers(eid, shop)
        if not source or not offers:
            return []
        rows.extend(offers)
        sources[eid] = source
    if len({(v, s.revision) for v, s in sources.values()}) != 1:
        return []

    counts = [Counter(_key(title) for eid, title in table.items() if eid in items and title)
              for table in (names, english)]

    def unique(eid: str) -> bool:
        zh, en = titles[eid]
        return (counts[0][_key(zh)] == counts[1][_key(en)] == 1
                and bool(re.search(r"[\u3400-\u9fff]", zh) and re.search("[a-zA-Z]", en)))

    result = []
    for eid in sorted(candidates.intersection(sales)):
        zh, en = titles[eid]
        if len(sales[eid]) != 1 or not unique(eid):
            continue
        zkey, ekey = _key(zh), _key(en)
        lots = [lot for lot in rows if _key(lot.names[0]) == zkey or _key(lot.names[1]) == ekey]
        if len(lots) != 1 or lots[0].names != (zh, en):
            continue
        lot = lots[0]
        source = sources[lot.merchant]
        if unique(lot.merchant) and _sale(sales[eid][0], lot, items[eid], titles, source):
            result.append({
                "entity_id": eid, "name_zh": zh, "name_en": en, "merchant_id": lot.merchant,
                "version": source[0], "revision": source[1].revision, "price": lot.price, "limit": lot.limit,
            })
    return result
