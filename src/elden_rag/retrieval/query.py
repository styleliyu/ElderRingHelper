"""Deterministic query text normalization and keyword extraction helpers.

This module deliberately does not inspect the database.  It turns user text
into stable lexical pieces so intent rules and the later retrieval layers can
explain exactly what was kept or removed from a query.
"""

from __future__ import annotations

from collections.abc import Iterable, Sequence
import re
import unicodedata

from elden_rag.retrieval.base import normalize_query
from elden_rag.retrieval.condition_language import normalize_effect_text


_SEPARATOR_RE = re.compile(r"[\s,，、;；|/\\]+", re.UNICODE)
_EDGE_PUNCTUATION = "\"'`“”‘’()（）[]【】{}《》<>「」『』:：!?！？。"
_CJK_RE = re.compile(r"[\u3400-\u4dbf\u4e00-\u9fff\uf900-\ufaff\U00020000-\U0002FA1F]")


def description_text(value: str) -> str:
    """Align common player vocabulary in descriptions and supporting text."""
    # In an explicit correction, retrieve the asserted clause. The discarded
    # clause is not positive evidence for the requested object.
    value = re.sub(r"(?:不是|并非)[^，,。；;]*?(?:[，,]\s*)?而是", "", value)
    value = re.sub(r'(?:多带|多装|多记|多装备)(?:上)?(?:几[个种]|更多|一些)?(?:法术|魔法|祷告)', '增加记忆空格', value)
    value = re.sub(r'变成(?:路边|周围|环境中|环境里)(?:的)?(?:某种)?(?:东西|物体)', '拟态成物体', value)
    value = re.sub(r'(?:传回|传送回|回到|返回)(?:去)?(?:赐福点|赐福)', '返回赐福', value)
    if '返回赐福' not in value and re.search(r'(?<!不能)(?<!无法)(?:传送到|传送至|返回|回到)[^。\n，,、；;]{0,16}赐福', value):
        value += ' 返回赐福'
    value = re.sub(r'恢复专注(?!值)', '恢复专注值', value)
    value = normalize_effect_text(value)
    value = re.sub(r'摔下去(?:老是|总是|就)?死', '落下死亡', value)
    value = re.sub(r'(?:摔落|坠落)(?!攻击)|摔下去', '落下', value)
    value = value.replace('摔死', '落下死亡').replace('救不了', '无法避免')
    for phrase, replacement in {
        "生命条": "血量", "回蓝": "恢复专注值", "蓝量": "专注值",
        "回血": "恢复血量", "处决": "致命一击", "慢慢": "缓慢",
        "满格": "全满", "满血": "血量全满", "睡着": "催眠", "一会儿": "暂时", "一阵子": "暂时", "延续": "持续",
        "附近友方": "周围我方人物", "不给自己恢复": "对自身没有恢复效果",
        "睡眠": "催眠", "圣伤": "圣属性伤害", "黑色火球": "黑焰球",
        "减少所受伤害": "减伤", "减轻受到的损伤": "减伤", "减轻受伤": "减伤",
        "防御力会提升": "减伤", "提升防御力": "减伤", "提高防御力": "减伤",
        "增加强韧": "提升强韧", "边走边": "走动", "火焰伤害": "火属性伤害",
        "伪装成": "拟态成", "附火": "附加火属性",
        "杀敌": "打倒敌人", "挣到": "获得", "提高": "提升",
    }.items():
        value = value.replace(phrase, replacement)
    return value


def description_query(value: str) -> str:
    """Focus conversational questions on the requested effect, retaining qualifiers."""
    value = description_text(value)
    # A situation before a comma is context when the following clause asks
    # for a remedy; it is not the type or name of the object being requested.
    parts = re.split(r'[,，;；]', value)
    if len(parts) > 1 and re.search(r'老是|总是|经常|打.*(?:boss|首领|敌人)|战斗时', parts[0], re.I):
        if re.match(r'\s*(?:有啥|有什么|有没有|用什么|用啥|怎么|如何)', parts[-1]):
            value = ' '.join(parts[1:])
    value = re.sub(r'^(?:我记得|我想知道|我想找|请问|想找)(?:有个|有一个)?', '', value)
    value = re.sub(r'^(?:有没有|有什么|有啥|怎么|如何|能不能|可不可以)', '', value)
    return value.strip()


def normalize_user_query(value: str) -> str:
    """Normalize input without changing meaningful query symbols.

    NFKC turns full-width digits and plus signs into their searchable forms,
    while case folding and whitespace normalization keep English and Chinese
    requests deterministic.  Delimiters are converted to spaces for planning;
    the original normalized request is still retained by ``SearchPlan``.
    """

    normalized = normalize_query(value)
    if not normalized:
        return ""
    normalized = _SEPARATOR_RE.sub(" ", normalized)
    return normalized.strip()


def question_text(value: str) -> str:
    """Keep a one-character clause boundary at each normalized separator."""
    normalized = _SEPARATOR_RE.sub(
        lambda m: "," if re.search(r"[,;]", m[0]) else " ", normalize_query(value),
    )
    return normalized.strip(" ,")


def split_query_terms(value: str) -> tuple[str, ...]:
    """Split explicit lexical terms while preserving contiguous entity names."""

    normalized = normalize_user_query(value)
    if not normalized:
        return ()
    terms: list[str] = []
    for raw in normalized.split(" "):
        term = raw.strip(_EDGE_PUNCTUATION).strip()
        if term:
            terms.append(term)
    return tuple(terms)


def contains_cjk(value: str) -> bool:
    """Return whether a term contains at least one CJK character."""

    return bool(_CJK_RE.search(value))


def has_explicit_separator(value: str) -> bool:
    """Return whether the user supplied a separator useful for multi-search."""

    normalized = normalize_query(value)
    return bool(re.search(r"\s|[,，、;；|/\\]", normalized))


def replace_phrases(value: str, phrases: Iterable[str]) -> str:
    """Remove phrases longest-first and return normalized remaining text."""

    result = normalize_user_query(value)
    for phrase in sorted(
        (normalize_user_query(item) for item in phrases if item),
        key=lambda item: (-len(item), item),
    ):
        if phrase:
            result = result.replace(phrase, " ")
    return normalize_user_query(result)


def remove_standalone_terms(
    terms: Sequence[str],
    stopwords: Iterable[str],
) -> tuple[str, ...]:
    """Remove only standalone stopwords, never substrings of entity names."""

    blocked = {normalize_user_query(item) for item in stopwords if item}
    return tuple(term for term in terms if normalize_user_query(term) not in blocked)


def meaningful_terms(
    value: str,
    *,
    stopwords: Iterable[str] = (),
    remove_phrases: Iterable[str] = (),
) -> tuple[str, ...]:
    """Extract deterministic terms after removing explicit intent cues."""

    without_phrases = replace_phrases(value, remove_phrases)
    return remove_standalone_terms(split_query_terms(without_phrases), stopwords)


def looks_like_multi_keyword(
    value: str,
    *,
    stopwords: Iterable[str] = (),
) -> bool:
    """Detect an explicit CJK keyword list without splitting English names.

    ``Black Knife`` is a single searchable entity phrase, whereas ``黑刀
    阴谋之夜`` is an explicit multi-keyword request.  Punctuation separators
    always count; whitespace requires at least two CJK-bearing terms.
    """

    terms = remove_standalone_terms(split_query_terms(value), stopwords)
    if len(terms) < 2:
        return False
    if re.search(r"[,，、;；|/\\]", normalize_query(value)):
        return True
    return sum(contains_cjk(term) for term in terms) >= 2


def clean_relation_terms(value: str, *, stopwords: Iterable[str]) -> tuple[str, ...]:
    """Extract endpoints from a relationship query without guessing a type."""

    # Relationship connectors are safe to remove only after the classifier has
    # established that the query is a relationship request.  This prevents an
    # entity name such as ``黄金树的恩惠`` from being split during exact search.
    text = normalize_user_query(value)
    text = re.sub(r"(?:吗|呢|？|\?)$", "", text)
    text = re.sub(r"(?:是什么关系|什么关系|效忠谁|追随者|追随谁|是谁的孩子|共同参与的?事件|参与了什么关键事件|同一身份|敌对(?:关系)?|配偶(?:关系)?|关系)$", " ", text)
    text = re.sub(r"[和与及跟同、,，]", " ", text)
    return meaningful_terms(text, stopwords=stopwords)


__all__ = [
    "contains_cjk",
    "clean_relation_terms",
    "has_explicit_separator",
    "looks_like_multi_keyword",
    "meaningful_terms",
    "normalize_user_query",
    "remove_standalone_terms",
    "replace_phrases",
    "split_query_terms",
]
