"""Separate the question being asked from the query's retrieval channels."""
from __future__ import annotations

from dataclasses import dataclass
import re
from typing import Any, Sequence

from elden_rag.retrieval.mention import MentionMatch
from elden_rag.retrieval.query import question_text
from elden_rag.retrieval.question_language import question_cues


_BREAK = re.compile(
    r"[，,?？;；。!！]+\s*(?:还有|还想知道|再说说|顺便|以及|(?:and|also|plus)\s+)?|"
    r"还有|还想知道|再说说|顺便|以及(?=哪|怎|它|能|需|是)|"
    r"\b(?:and|also|plus)\s+(?=what|which|where|who|why|how|when|do(?:es)?|is|are|can|will|compare)\b"
)
_NAME_REQUEST = re.compile(r"^(?:(?:查[一]?下|帮我|搜(?:索)?|找|看看|请问|这个|名称|名字|词条|给我|的|[.?! ]|"
                           r"show|look up|please|find|search|for|me|the|entry|name|and|both|[、和与及跟])+)$")
_QUERY = re.compile(r"[？?]|什么|啥|哪里|谁|怎么|如何|哪[个位种条把]|能否|吗|多少|\b(?:how|why|who|when|where|what|which|can|does|is|do)\b")


@dataclass(frozen=True, slots=True)
class QuestionPart:
    span: tuple[int, int]
    subjects: tuple[int, ...]
    goals: tuple[str, ...]
    reason: str

    def as_dict(self) -> dict[str, Any]:
        return dict(span=list(self.span), subjects=list(self.subjects), goals=list(self.goals), reason=self.reason)


@dataclass(frozen=True, slots=True)
class QuestionIntent:
    parts: tuple[QuestionPart, ...]

    @property
    def goals(self) -> tuple[str, ...]:
        return tuple(sorted({goal for part in self.parts for goal in part.goals}))

    def as_dict(self) -> dict[str, Any]:
        return dict(goals=list(self.goals), parts=[part.as_dict() for part in self.parts])


# Preserve name boundaries when a conjunction consumes trailing whitespace.
_SUBJECT = "\ufffc"
_SHARED_WEIGHT = re.compile(
    r"(?P<negative>[非不]\s*)?共享(?:数值)?(?=\s*重量)|"
    r"\b(?P<negative_en>un|non(?:\s*[-‐‑]\s*|\s+)|not\s+)?shared(?=\s+weight\b)"
)
_SOURCE_QUESTION = r"(?:怎么|如何|在哪(?:里)?)(?:获得|获取|拿到)"


def mask_shared_weight(text: str) -> str:
    """Leave the weight field and the offsets of removable numeric conditions intact."""
    return _SHARED_WEIGHT.sub(lambda m: " " * len(m[0]), text)


def negated_shared_weight(text: str) -> bool:
    return any(m["negative"] or m["negative_en"] for m in _SHARED_WEIGHT.finditer(text))


def weight_question(text: str) -> bool:
    field = mask_shared_weight(text).strip(" ,:;!。.?")
    return bool(re.fullmatch(r"(?:的\s*)?重量(?:数值)?(?:,?\s*是?多少)?|weight", field))


def weight_followup(query: str, question: QuestionIntent, mention: MentionMatch) -> bool:
    """A carried subject alone cannot distinguish a pronoun from a second, unrecognized title."""
    if len(question.parts) != 2 or any(p.subjects != (0,) for p in question.parts):
        return False
    first, second = question.parts
    # Normalization may replace the original clause separator with a space.
    prefix = query[:mention.start].strip()
    between = query[first.span[1]:second.span[0]].strip()
    if (first.span[0] > mention.start or mention.end > first.span[1] or second.span[1] != len(query)
            or (prefix and not _NAME_REQUEST.fullmatch(prefix)) or (between and not _BREAK.fullmatch(between))
            or not set(question.goals) <= {"detail", "acquisition"}):
        return False
    before = query[mention.end:first.span[1]].strip()
    after = query[second.span[0]:].strip(" ?!.。")
    if weight_question(before):
        return bool(re.fullmatch(
            rf"它的?(?:效果|属性|作用|{_SOURCE_QUESTION})(?:呢|是什么)?|"
            r"(?:how (?:do i |can i |to )?(?:get|obtain)|where (?:do i |can i )?(?:get|find)) it|"
            r"(?:what (?:is|are) )?its (?:effects?|stats?)", after,
        ))
    return (first.goals == ("acquisition",) and after.startswith("它") and weight_question(after[1:])
            and bool(re.fullmatch(_SOURCE_QUESTION, before)))


def _mask(query: str, mentions: Sequence[MentionMatch]) -> str:
    chars = list(query)
    for m in mentions:
        chars[m.start:m.end] = _SUBJECT * (m.end - m.start)
    return "".join(chars)


def _clauses(text: str, mentions: Sequence[MentionMatch]) -> list[tuple[int, int]]:
    """Split requests, leaving coordinated attribute bounds and entity names intact."""
    start = 0
    spans = []
    for marker in _BREAK.finditer(text):
        if len(spans) == 7:
            break
        if not text[marker.end():].strip() and not any(m.start >= marker.end() for m in mentions):
            break
        left = text[start:marker.start()].strip()
        right = text[marker.end():].strip()
        if left and right and (_QUERY.search(left) or _QUERY.search(right) or "clue" in question_cues(left)):
            spans.append((start, marker.start()))
            start = marker.end()
    return [*spans, (start, len(text))]


def _goal(text: str, count: int, constrained: bool) -> tuple[tuple[str, ...], str]:
    cues = question_cues(text)
    if "action" in cues:
        return ("unsupported",), "game_action"
    if "incomplete" in cues:
        return ("clarify",), "missing_value"
    if not count and "reference" in cues:
        return ("clarify",), "missing_context"
    if (not count and "pronoun" in cues and len(text) <= 36 and not cues & {"clue", "feature"}
            and ("domain" not in cues or "relation" in cues or re.search(r"\b(?:he|she|him|her|it)\b", text))):
        return ("clarify",), "missing_subject"
    if count and (not text or _NAME_REQUEST.fullmatch(text)):
        return ("lookup",), "name"
    if count and re.search(r"(?:战技|技能)(?:的)?(?:名字|名称|叫|消耗|怎么|如何)|\b(?:default|innate) skill of\b", text) and not constrained:
        return ("detail",), "named_question"
    if count and not constrained and re.search(
        r"(?:什么|哪些)(?:情况|条件|时机|攻击|敌人)|(?:能|可)?以?用来|"
        r"\bwhat (?:can|do|should) i use (?:it )?for\b|\bhow (?:do i|to) use\b", text,
    ):
        return ("detail",), "named_question"
    if "inverse" in cues:
        return ("filter",), "compatibility"
    bound = {"number", "bound"} <= cues
    if "relation" in cues and not bound:
        return ("relation",), "relation"
    if not count and re.search(r"\b(?:about|lore|stories|describing)\b", text) and "lookup" in cues:
        return ("description",), "descriptive_clue"
    if "lookup" in cues and not bound and (count or "where" not in cues and "clue" not in cues):
        return ("lookup",), "name_request"
    if "where" in cues and not bound:
        return ("acquisition",), "source_question"
    if bound or constrained or ({"list", "feature"} <= cues and not count):
        if "clue" in cues:
            return ("description", "filter"), "constrained_description"
        return ("filter",), "condition"
    if "clue" in cues:
        return ("description",), "descriptive_clue"
    if count:
        if "attribute" in cues or _QUERY.search(text):
            return ("detail",), "named_question"
        return ("lookup",), "named_phrase"
    if "attribute" in cues and re.search(r"几[点格秒]|要多少|花几", text):
        return ("detail",), "property_question"
    if cues & {"domain", "feature"}:
        if "attribute" in cues and "number" not in cues and _QUERY.search(text) and "list" not in cues:
            return ("detail",), "property_question"
        return ("description",), "domain_topic"
    return ("unsupported",), "uncertain"


def analyze_question(
    query: str,
    mentions: Sequence[MentionMatch],
    *,
    constrained: bool = False,
    full_name: bool = False,
    weight_detail: bool = False,
    original: str | None = None,
) -> QuestionIntent:
    """Offsets use the normalized query, and subjects index its resolved mentions."""
    if full_name:
        return QuestionIntent((QuestionPart((0, len(query)), (0,), ("lookup",), "name"),))
    spelling = question_text(original) if original is not None else query
    masked = _mask(spelling if len(spelling) == len(query) else query, mentions)
    spans = _clauses(masked, mentions)
    parts: list[QuestionPart] = []
    previous: tuple[int, ...] = ()
    for start, end in spans:
        indices = tuple(i for i, m in enumerate(mentions) if start <= m.start and m.end <= end)
        fragment = " ".join(masked[start:end].replace(_SUBJECT, " ").split())
        subjects = indices or (previous if len(previous) == 1 else ())
        goals, reason = _goal(fragment, len(subjects), constrained and len(spans) == 1)
        # Bare 重量 names a field only when one resolved title is the entire subject.
        if (reason == "named_phrase" and len(spans) == len(mentions) == 1
                and mentions[0].kind == "entity" and mentions[0].confidence == "high"
                and (weight_detail or weight_question(fragment))):
            goals, reason = ("detail",), "named_question"
        if indices:
            previous = indices
        if parts and not indices and goals == ("lookup",):
            continue
        parts.append(QuestionPart((start, end), subjects, goals, reason))
    if len(parts) > 1:
        if all(not p.subjects for p in parts) and any(p.reason == "missing_subject" for p in parts):
            if all(p.reason in {"missing_subject", "uncertain", "domain_topic", "property_question"} for p in parts):
                return QuestionIntent((QuestionPart((0, len(query)), (), ("clarify",), "missing_subject"),))
        useful = [p for p in parts if p.reason not in {"uncertain", "named_phrase", "name", "domain_topic"}]
        if useful:
            parts = useful
    return QuestionIntent(tuple(parts))
