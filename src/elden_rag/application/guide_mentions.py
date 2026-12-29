"""Local guide reading links from paired, visible summaries and prose fields."""
from __future__ import annotations

from collections import Counter, defaultdict
from collections.abc import Iterator, Mapping
from hashlib import sha256
import re
from threading import Lock
from typing import Literal
from unicodedata import category, name

from elden_rag.application.catalog import CatalogService
from elden_rag.application.entry_detail_service import EntryDetailService
from elden_rag.application.reading_mentions import (
    Mention, MentionField, MentionIndex, MentionMatcher, MentionSource, ReadingMentions, UnknownMentionEntry,
    _article_types, _label, _listed, _MAX_LINKS_PER_LANGUAGE,
)
from elden_rag.domain.guide import guide_link_text
from elden_rag.domain.mod_items import ModItem, ModItemFact


def _repeats_table(card: ModItem, text: str, *, zh: bool) -> bool:
    """Mirror repeatsReforgedFacts in guide-profile.ts. Extra prose stays visible."""
    fields = {row.label_zh: row.value_zh if zh else row.value_en for row in reversed(card.facts)}
    if recipes := fields.get("新增或调整配方"):
        if zh:
            return text == f"解锁{recipes}的制作配方。"
        return text == "Unlocks crafting for " + re.sub(r", ([^,]+)$", r" and \1", recipes) + "."
    scaling = fields.get("宿命补正")
    if not scaling:
        return False
    intro = f"宿命质变后的补正为{scaling}。" if zh else f"Fated scaling is {scaling}. "
    effects = []
    separator = "、" if zh else ", "
    if elements := fields.get("宿命属性", "").replace(" · ", separator):
        effects.append(f"{elements}属性" if zh else f"{elements} damage")
    if status := fields.get("宿命异常", "").replace(" · ", separator):
        effects.append(f"可累积{status}" if zh else f"{status} buildup")
    suffix = " · ".join(effects) or fields.get("宿命效果", "").partition(" · ")[0]
    return bool(suffix) and text.lower() == (intro + suffix + ("。" if zh else ".")).lower()


_INPUT = re.compile(r"[LR][12BT]|Triangle|Cross|Circle|[△×○YAB]")
_DATA_PREFIX = re.compile(
    r"(?:编号|等级|版本|数据行|(?:^|[^a-z])(?:ids?|lv|level|version|rank|row|index|param))[\s.#:：=_\[(（-]*$", re.I,
)


def _part_of_word(char: str) -> bool:
    return char == "_" or category(char)[0] in "MN" or "LATIN" in name(char, "")


def _has_controls(text: str) -> bool:
    """guide-inputs.ts decorates controller inputs before prose links are attached."""
    for match in _INPUT.finditer(text):
        key = match.group()
        left, right = text[:match.start()], text[match.end():]
        if ((left and (_part_of_word(left[-1]) or left[-1] in "#@"))
                or (right and _part_of_word(right[0]))
                or _DATA_PREFIX.search(left) or re.search(r"[\w-][.:#_-]$", left, re.ASCII)
                or re.match(r"[-.:#][\w-]", right, re.ASCII) or re.search(r"(?:https?://|er:)\S*$", left, re.I)):
            continue
        if key == "LB" and re.search(r"\b\d+(?:[.,]\d+)?\s*$", left, re.ASCII):
            continue
        if key == "RT" and re.search(r"光追|光线追踪|ray tracing", text, re.I):
            continue
        if re.fullmatch(r"[LR][12BT]", key):
            return True
        if key in ("A", "B"):
            partner = r"(?:×|\bCross)" if key == "A" else r"(?:○|\bCircle)"
            if re.search(partner + r"\s*[/／]\s*$", left, re.ASCII):
                return True
            continue
        if key in ("×", "○", "Cross", "Circle"):
            partner = "A" if key in ("×", "Cross") else "B"
            if re.match(r"\s*[/／]\s*" + partner + r"\b", right, re.ASCII):
                return True
            continue
        if re.search(r"(?:按住|按下|按|松开|\bhold|\bpress|\brelease)\s*$", left, re.I | re.ASCII):
            return True
        if key == "Y":
            if (re.search(r"(?:△|\bTriangle)\s*[/／]\s*$", left, re.ASCII)
                    or re.match(r"\s*(?:[/／]\s*(?:△|Triangle\b)|(?:[+＋]|接|加|and)\s*(?:tap\s+|press\s+)?[LR][BT]\b)",
                                right, re.ASCII)):
                return True
        elif (re.search(r"\bY\s*[/／]\s*$", left, re.ASCII)
              or re.match(r"\s*(?:[/／]\s*Y\b|(?:[+＋]|接|加|再按|and)\s*(?:tap\s+|press\s+)?[LR][12]\b)",
                          right, re.ASCII)):
            return True
    return False


def _visible(dataset: str, card: ModItem, text: str, *, zh: bool) -> bool:
    if (not guide_link_text(text) or text == "[redacted]" or not text.isprintable()
            or EntryDetailService._safe_text(text) != text):
        return False
    if dataset == "reforged-guide":
        return not _repeats_table(card, text, zh=zh)
    return dataset not in ("clever-guide", "graceborne-guide") or not _has_controls(text)


# Only plain prose rows in guide-profile.ts. Other rows can be replaced by
# stock, outfit or upgrade widgets, or describe a different release.
_PROSE_FIELDS = {
    "获取", "获取方式", "获取途径", "获取位置", "获取地点", "位置", "所在位置", "路线", "初阶路线", "宝箱路线",
    "商人位置", "商店", "兑换地点", "兑换方式", "交谈获取", "武器获取", "掉落", "敌人掉落", "宝箱", "出没地点",
    "支线途径", "接近路线", "战斗奖励", "奖励", "其他途径", "开局获取", "开局途径", "开局装备", "已有角色",
    "说明", "效果", "用途", "操作", "玩法", "描述", "用法", "佩戴效果", "战技效果", "搭配", "搭配限制",
    "注意", "打法", "战斗提示", "使用提示", "配方解锁", "开箱条件", "叠加规则", "调配", "另一种用法",
}
_DEDUPLICATED = {"说明", "效果", "用途", "操作", "获取方式", "获取", "玩法", "描述"}
_OTHER_EDITION = re.compile(
    r"原版|旧版|旧攻略|前一版|\b(?:base[- ]game|vanilla|(?:old|previous|earlier) versions?)\b", re.I,
)
# Keep in step with internalGuideText in source-links.ts. Reject the pair if
# either translation of its heading or value would be hidden.
_INTERNAL = re.compile(
    r"[0-9a-f]{16,}|\b(?:sha(?:-?(?:1|224|256|384|512))?|md5|checksum|hash|engus|zhocn|jpnjp)\b"
    r"|\b(?:(?:raw|row|icon|asset|param|item|skill|entity|source|effect|text|model|spirit_ash)[_ -]?)?id[mf]?\b"
    r"|\b(?:EquipParam\w*|\w*ParamId|(?:Weapon|Goods|Gem|Accessory|Protector|Npc|Arts|Magic)"
    r"(?:Name|Caption|Info)(?:_dlc0[12])?|SB_Icon\w*|MENU_\w+)\b"
    r"|\.(?:fmg|tpf|dds|dcx|csv|xml|jsonl?|sqlite3?|bnd|bin|param|layout|xlsx?|tsv|zip|7z|rar|png|jpe?g|webp)\b"
    r"|\b(?:native menu (?:atlas|icon)|local (?:package|item identity)|same-release equipment parameters"
    r"|(?:model|item) review|row\s*#?\d+)\b|er:[a-z_]+:|[a-z]:[\\/]|\\\\|参数表|导出文件|哈希|校验和|骨灰编号",
    re.I | re.ASCII,
)


def _repeats_summary(value: str, summary: str) -> bool:
    sentences = re.split(r"(?<=[。！？])|(?<=[.!?])\s+", summary)
    trimmed = re.sub(r"[。.！!？?]$", "", value)
    return any(re.sub(r"[。.！!？?]$", "", sentence.strip()) == trimmed for sentence in (summary, *sentences))


def _passages(dataset: str, card: ModItem) -> Iterator[tuple[str, str, ModItemFact | None]]:
    zh, en = card.summary_zh.strip(), card.summary_en.strip()
    if _visible(dataset, card, zh, zh=True) and _visible(dataset, card, en, zh=False):
        yield zh, en, None
    headings_zh = Counter(row.label_zh for row in card.facts)
    headings_en = Counter(row.label_en for row in card.facts)
    for row in card.facts:
        if (row.label_zh not in _PROSE_FIELDS or headings_zh[row.label_zh] != 1 or headings_en[row.label_en] != 1
                or not _visible(dataset, card, row.label_en, zh=False)
                or any(_INTERNAL.search(part) or _OTHER_EDITION.search(part)
                       for part in (row.label_en, row.value_zh, row.value_en))
                or not _visible(dataset, card, row.value_zh, zh=True)
                or not _visible(dataset, card, row.value_en, zh=False)):
            continue
        if row.label_zh in _DEDUPLICATED and (
            _repeats_summary(row.value_zh, zh) or _repeats_summary(row.value_en, en)
        ):
            continue
        yield row.value_zh, row.value_en, row


def _field(label: str, value: str) -> MentionField:
    return MentionField(label=label, sha256=sha256(value.encode("utf-8")).hexdigest())


def _part_of_title(text: str, start: int, width: int) -> bool:
    # Avoid "Castle Morne" in "Castle Morne Rampart" and "Smelter Golem" in
    # "the Aged Smelter Golem". A sentence-initial verb alone is not a modifier.
    return bool(re.match(r"\s+[A-Z][a-z]", text[start + width:])
                or re.search(r"\w\s+[A-Z][a-z]+\s+$", text[:start], re.ASCII))


def _confirmed_skill(catalog: CatalogService, source: str, target: str) -> bool:
    # A spell or status effect can share both titles with a weapon skill.
    links = getattr(catalog.repository, "guide_links", None)
    return callable(links) and any(
        link.kind in ("default_skill", "fixed_skill") and link.source_id == source and link.target_id == target
        for link in links(source)
    )


def _passage_links(
    catalog: CatalogService, matcher: MentionMatcher, key: str, types: dict[str, str],
    names: dict[str, tuple[str | None, str | None]], zh: str, en: str, row: ModItemFact | None,
) -> Iterator[tuple[Mention, Mention]]:
    english = {
        target: (literal, start) for target, literal, start in matcher.find(key, en)
        if (english_title := names[target][1]) and english_title.casefold() == literal.casefold()
        and not _part_of_title(en, start, len(literal))
    }
    for target, literal, pos in matcher.find(key, zh):
        if target not in english or literal != names[target][0]:
            continue
        english_literal, start = english[target]
        if literal.casefold() == english_literal.casefold():
            continue
        # A whole-value title may already be rendered as a verified guide link.
        if row and (zh == literal or en == english_literal):
            continue
        if types[target] == "skill" and not _confirmed_skill(catalog, key, target):
            continue
        yield (
            Mention(id=target, text=literal, language="zh", start=len(zh[:pos].encode("utf-16-le")) // 2,
                    field=_field(row.label_zh, zh) if row else None),
            Mention(id=target, text=english_literal, language="en", start=len(en[:start].encode("utf-16-le")) // 2,
                    field=_field(row.label_en, en) if row else None),
        )


def _build(catalog: CatalogService, dataset: str, items: Mapping[str, ModItem]) -> MentionIndex:
    types = _article_types(catalog)
    if (items.keys() != types.keys() or any(not key.rpartition(":")[2].startswith(dataset + "-")
                                            or not isinstance(card, ModItem) for key, card in items.items())):
        return MentionIndex(frozenset(), {}, {}, {})
    names = {
        key: (_label(catalog.article_names[key], key), _label(catalog.article_names_en.get(key), key))
        for key in types
    }
    matcher = MentionMatcher(names)
    outgoing = {}
    incoming: dict[str, set[str]] = defaultdict(set)
    sources = {}
    for key, card in items.items():
        title, title_en = names[key]
        if not title or not title_en:
            continue
        links: list[Mention] = []
        seen: set[str] = set()
        for zh, en, row in _passages(dataset, card):
            passage: list[Mention] = []
            for pair in _passage_links(catalog, matcher, key, types, names, zh, en, row):
                target = pair[0].id
                if target in seen:
                    continue
                seen.add(target)
                passage.extend(pair)
                incoming[target].add(key)
                if len(seen) == _MAX_LINKS_PER_LANGUAGE:
                    break
            links.extend(sorted(passage, key=lambda link: link.start))
            if len(seen) == _MAX_LINKS_PER_LANGUAGE:
                break
        if links:
            outgoing[key] = tuple(links)
            sources[key] = MentionSource(id=key, name=title, name_en=title_en, entity_type=types[key])
    return MentionIndex(frozenset(names), outgoing, dict(incoming), sources)


class GuideMentionsReader:
    """Per-mount index of verified cards. The request checks access before every read."""

    def __init__(self) -> None:
        self._lock = Lock()
        self._catalog: CatalogService | None = None
        self._items: Mapping[str, ModItem] | None = None
        self._binding: tuple | None = None
        self._index: MentionIndex | None = None

    def read(
        self, catalog: CatalogService, *, dataset_id: str, entity_id: str, items: Mapping[str, ModItem],
        digest: str, language: Literal["zh", "en"], limit: int, cursor: str | None,
    ) -> ReadingMentions:
        repo = catalog.repository
        center = catalog.article_for_member(entity_id)
        if center is None:
            raise UnknownMentionEntry("unknown entry")
        result = ReadingMentions(dataset_id=dataset_id, entity_id=entity_id, build_id=repo.build_id)
        if (center != entity_id or center not in items or not _listed(catalog, center)
                or not repo.is_mod_guide or repo.guide_dataset_id != dataset_id or repo.public_only
                or catalog.build_id != repo.build_id or catalog._closed or repo._closed
                or not isinstance(digest, str) or not re.fullmatch(r"[0-9a-f]{64}", digest)):
            return result
        edition = (dataset_id, repo.manifest["database_sha256"], digest)
        binding = (edition, repo.build_id, repo.verified_database_identity, catalog._all_entity_ids)
        with self._lock:
            if (self._index is None or self._catalog is not catalog or self._items is not items
                    or self._binding != binding):
                self._index = _build(catalog, dataset_id, items)
                self._catalog, self._items, self._binding = catalog, items, binding
            index = self._index
        return index.page(catalog, result, limit=limit, cursor=cursor,
                          binding=(*edition, "prose-fields-v1", center, language), language=language)
