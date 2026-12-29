"""Explainable query planning for the P1 retrieval channels.

The planner only creates a request and an ordered coverage plan.  It does not
execute retrievers, merge candidates, fold entities, or paginate results; those
responsibilities belong to later P1 tasks.
"""

from __future__ import annotations

from collections.abc import Mapping, Sequence
from dataclasses import dataclass, field, replace
import re
import math
from typing import Any

from elden_rag.domain.equipment import NumericPredicate
from elden_rag.domain.search_scope import allowed_stat_contexts
from elden_rag.retrieval.base import SearchRequest, StructuredFilters, content_scope_allows
from elden_rag.retrieval.base import normalize_query
from elden_rag.retrieval.acquisition_language import route_conflict, route_qualifier_spans
from elden_rag.retrieval.route_locations import verified_locations
from elden_rag.retrieval.combat_effects import combat_spans
from elden_rag.retrieval.equipment_language import equipment_spans, guide_upgrade_shorthand
from elden_rag.retrieval.conditions import parse_conditions, only_condition_target
from elden_rag.retrieval.condition_subjects import (
    ambiguous_weight_subject, condition_subjects, framed_classes, title_remainder, weapon_context, weight_title,
)
from elden_rag.retrieval.condition_targets import explicit_class_spans
from elden_rag.retrieval.condition_vocabulary import plural_class_spans
from elden_rag.retrieval.condition_language import requested_attack_boost, requested_effects
from elden_rag.retrieval.description_target import effect_with_context, obtain_subject
from elden_rag.retrieval.guide_text import chinese_question, english_clues, guide_target, preferred_kind
from elden_rag.retrieval.intent import (
    IntentClassifier,
    IntentDecision,
    QueryIntent,
    QueryRules,
    load_query_rules,
)
from elden_rag.retrieval.mention import MentionMatch, MentionResolver
from elden_rag.retrieval.question_intent import (
    QuestionIntent, QuestionPart, analyze_question, mask_shared_weight, negated_shared_weight, weight_followup,
    weight_question,
)
from elden_rag.retrieval.scope_language import ScopeTerms, scope_terms
from elden_rag.retrieval.skill_question import SkillQuestion, skill_question
from elden_rag.retrieval.tokenization import LexicalCandidate
from elden_rag.retrieval.query import (
    clean_relation_terms,
    description_text,
    description_query,
    meaningful_terms,
    normalize_user_query,
    remove_standalone_terms,
    replace_phrases,
    split_query_terms,
)


_CLEANUP_TERMS = ("类", "专用", "造成", "提升", "会", "能", "可")
_DESCRIPTION_GENERIC = (
    "法术", "装备", "道具", "物品", "材料", "碎片", "饰品", "招式", "首领", "生物",
    "名字", "名称", "属于", "是什么", "叫什么", "叫啥", "哪一种", "是哪种", "哪种",
    "哪把", "哪个", "哪块", "哪颗", "哪枚", "哪件", "哪套", "哪面", "哪张", "什么",
    "应该", "想要", "要带", "想", "挂", "的", "是", "能", "会", "可以", "了", "这种", "一个", "一种",
    "那种", "不存在", "存在", "有关", "相关", "回到", "丢掉", "身上", "远处", "身边",
    "让我", "用来", "之后", "之前", "从", "在", "给", "与", "既", "又", "时", "后", "用", "重新",
)
_SUBJECT_TOKENIZER = LexicalCandidate("description-subject-v1", "description subject", "bigram")
_DESCRIPTION_TARGET_TYPES = {
    "护符": ("talisman",), "秘宝": ("talisman",), "大盾": ("shield",), "盾牌": ("shield",),
    "骨灰": ("spirit_ash",), "祷告": ("incantation",), "魔法": ("sorcery",),
    "露滴": ("item", "consumable"), "料理": ("consumable",),
    "战灰": ("ash_of_war",), "战技": ("skill",),
    "傀儡": ("spirit_ash",), "灵魂": ("spirit_ash",), "追忆": ("item", "consumable"),
    "职业": ("class",), "饰品": ("talisman",), "武器": ("weapon",), "防具": ("armor",),
}
_CN_DIGITS = {"零": 0, "〇": 0, "一": 1, "二": 2, "两": 2, "三": 3, "四": 4, "五": 5, "六": 6, "七": 7, "八": 8, "九": 9}
_DESCRIPTION_CLAUSE_CUES = re.compile(
    r"(?:发光|发亮|发出|发射|附魔|提升|提高|增强|强化|增加|减少|减轻|降低|延长|缩短|恢复|回复|治愈|解除|消除|抵抗|免疫|防止|避免|造成|施加|触发|消耗|分担|分摊|召唤|变成|拟态|返回|传送|掉落|获取|使用|装备|穿戴|举盾|格挡|挡住|翻滚|后跃|跳跃|攻击|打击|投掷|扔出|抛出|吃下|喝下|打倒|击败|命中|受伤|蓄力|连击|增伤|减伤|回血|回蓝|扣血|掉血|出血|流血|冻伤|中毒|腐败|催眠|睡眠|发狂|癫火|死诞|咒死|失衡|强韧|负重|射程|威力|伤害|速度|上限|周围|附近|所有|一定|暂时|持续|缓慢|完全|不能|不会|无法|没有|不要|可以|能够|应该|想要|红色|蓝色|绿色|紫色|金色|银色|白色|黑色|黄色|灰色|青色|破旧|裂开|沾着|带着|隐身|隐形|教授|寻找|修习|收藏|寄宿|有关|相关|适合|靠近|面朝|跨越|调配|二段跳|记忆空格)"
    r"|[能会可让使把给用带挂在为从向被由靠每更很最不无哪什谁怎吗呢\d]"
)
_QUESTION_CLASSIFIER_CUES = re.compile(
    r"哪(?:一)?(?:个|块|颗|枚|把|件|套|面|张|本|根|条|只|位|支|副|双|座|处)"
    r"|应该(?:带|挂|用|装|选|拿|配)"
    r"|想(?:提高|提升|增强|增加|强化|减少|减轻|降低|恢复|回复|让|找|要|知道|查)"
)


def _described_obtain_types(subject: str) -> tuple[str, ...]:
    if not subject or ("的" not in subject and "," not in subject):
        return ()
    first, separator, _ = subject.partition(",")
    if separator and first.endswith(tuple(_DESCRIPTION_TARGET_TYPES)):
        return ()
    noun = next((name for name in _DESCRIPTION_TARGET_TYPES if subject.endswith(name)), "")
    if not noun:
        return ()
    clues = subject.removesuffix(noun)
    if not (_DESCRIPTION_CLAUSE_CUES.search(clues) or re.search(r"外形|形状|造型", clues)):
        return ()
    return _DESCRIPTION_TARGET_TYPES[noun]


def _parse_cn_number(text: str) -> int | None:
    if text.isdigit():
        return int(text)
    if not text:
        return None
    if "百" in text:
        left, _, rest = text.partition("百")
        hundreds = _CN_DIGITS.get(left, 1) if left else 1
        tail = _parse_cn_number(rest.lstrip("零〇")) if rest.lstrip("零〇") else 0
        return None if tail is None else hundreds * 100 + tail
    if "十" in text:
        left, _, right = text.partition("十")
        tens = _CN_DIGITS.get(left) if left else 1
        ones = _CN_DIGITS.get(right) if right else 0
        if tens is None or ones is None:
            return None
        return tens * 10 + ones
    if len(text) == 1 and text in _CN_DIGITS:
        return _CN_DIGITS[text]
    return None


def _description_numbers(query: str) -> str:
    def replace_percent(match: re.Match[str]) -> str:
        raw = match.group(1)
        if re.fullmatch(r"\d+(?:\.\d+)?", raw):
            return f"{raw}%"
        parsed = _parse_cn_number(raw)
        return f"{parsed}%" if parsed is not None else match.group(0)

    def replace_unit(match: re.Match[str]) -> str:
        value, unit = match.groups()
        number = _parse_cn_number(value)
        if number is None:
            return match.group(0)
        factor = 60 if unit == "分钟" else 10 if unit == "成" else 1
        return f"{number * factor}{'%' if unit in {'成', '个百分点'} else '秒' if unit == '分钟' else unit}"

    query = re.sub(r"百分之(\d+(?:\.\d+)?|[零〇一二两三四五六七八九十百]+)", replace_percent, query)
    query = re.sub(r"([一二两三四五六七八九]?十[一二两三四五六七八九]?|[一二两三四五六七八九])(个百分点|分钟|成|秒|点)", replace_unit, query)
    return re.sub(r"(?<!\d)(\d+(?:\.\d+)?)分钟", lambda m: f"{float(m[1])*60:g}秒", query)
_FILTER_FIELDS = (
    "theme",
    "subtype",
    "relation",
    "region",
    "location",
    "acquisition_type",
    "stat_field",
    "stat_min",
    "stat_max",
)


def _first_match(query: str, table: Mapping[str, Sequence[str]]) -> str | None:
    matches: list[tuple[int, str]] = []
    for canonical, terms in table.items():
        for term in terms:
            normalized = normalize_user_query(term)
            if normalized and normalized in query:
                matches.append((len(normalized), canonical))
    if not matches:
        return None
    return max(matches, key=lambda item: (item[0], item[1]))[1]


def _all_matches(query: str, table: Mapping[str, Sequence[str]]) -> tuple[str, ...]:
    found = {
        canonical
        for canonical, terms in table.items()
        if any(normalize_user_query(term) in query for term in terms if term)
    }
    return tuple(sorted(found))


def _requires_weight(request: SearchRequest, branches: tuple[tuple[NumericPredicate, ...], ...]) -> bool:
    manual = request.filters
    if manual.stat_field == "weight" and (manual.stat_min is not None or manual.stat_max is not None):
        return True
    if any(p.field == "weight" for p in request.numeric_conditions):
        return True
    return any(group and all(any(p.field == "weight" for p in branch) for branch in group)
               for group in (branches, request.condition_branches))


def _merge_filters(
    explicit: StructuredFilters,
    parsed: StructuredFilters,
) -> StructuredFilters:
    values = {
        field: getattr(explicit, field) if getattr(explicit, field) is not None else getattr(parsed, field)
        for field in _FILTER_FIELDS
    }
    if explicit.stat_field is not None and explicit.stat_field != parsed.stat_field:
        values["stat_min"], values["stat_max"] = explicit.stat_min, explicit.stat_max
    return StructuredFilters(**values)


def _stat_context(explicit: str | None, spoken: str | None) -> tuple[str, bool]:
    """Intersect the default shared/PvE view with a narrower explicit selection."""
    if explicit in (None, "any"):
        return spoken or "any", False
    if spoken in (None, "any", explicit):
        return explicit, False
    manual = allowed_stat_contexts(explicit)
    automatic = allowed_stat_contexts(spoken)
    if automatic <= manual:
        return spoken, False
    return explicit, manual.isdisjoint(automatic)


def _replace_cleanup_terms(value: str) -> str:
    text = value
    for term in _CLEANUP_TERMS:
        text = text.replace(term, " ")
    # A possessive connector left after removing a suffix is not an entity
    # anchor; internal ``的`` remains untouched in names such as ``黄金树的恩惠``.
    text = re.sub(r"(^|\s)的", " ", text)
    text = re.sub(r"^的", "", text)
    text = re.sub(r"的$", "", text)
    return normalize_user_query(text)


@dataclass(frozen=True, slots=True)
class CoveragePass:
    """One ordered lexical pass in a multi-keyword retrieval plan."""

    terms: tuple[str, ...]
    query: str
    require_all_terms: bool
    matched_term_count: int
    label: str

    @property
    def coverage_ratio(self) -> float:
        return self.matched_term_count / len(self.terms) if self.terms else 0.0


@dataclass(frozen=True, slots=True)
class QueryPlan:
    """Immutable, JSON-friendly interpretation of one user query."""

    schema_version: int
    rules_version: str
    original_query: str
    normalized_query: str
    intent: QueryIntent
    request: SearchRequest | None
    keywords: tuple[str, ...]
    anchor: str | None
    filters: StructuredFilters
    content_scope: str
    stat_context: str
    entity_types: tuple[str, ...]
    channels: tuple[str, ...]
    coverage_passes: tuple[CoveragePass, ...]
    relationship_enabled: bool
    ambiguous_terms: tuple[str, ...] = ()
    matched_rules: tuple[str, ...] = ()
    reasons: tuple[str, ...] = ()
    fallback: bool = False
    diagnostics: Mapping[str, Any] = field(default_factory=dict)
    # These are internal planner facts exposed only as JSON diagnostics and
    # consumed by the P2.2 admission/folding path.  They do not alter the
    # public SearchRequest or SearchResponse shape.
    entity_anchor_ids: tuple[str, ...] = ()
    identity_anchor_ids: tuple[str, ...] = ()
    form_anchor_ids: tuple[str, ...] = ()
    anchor_confidence: str = "none"
    mention_matches: tuple[Mapping[str, Any], ...] = ()
    anchor_reasons: tuple[str, ...] = ()
    question: QuestionIntent | None = None
    skill: SkillQuestion | None = None

    @property
    def intent_name(self) -> str:
        return self.intent.value

    @property
    def status(self) -> str:
        if self.intent is QueryIntent.EMPTY:
            return "empty"
        if self.is_ambiguous:
            return "ambiguous"
        if self.fallback:
            return "fallback"
        return "ready"

    @property
    def is_ambiguous(self) -> bool:
        return self.intent is QueryIntent.AMBIGUOUS or bool(self.diagnostics.get('query_conditions', {}).get('issues'))

    @property
    def is_empty(self) -> bool:
        return self.intent is QueryIntent.EMPTY

    @property
    def retrieval_channels(self) -> tuple[str, ...]:
        return self.channels

    @property
    def coverage(self) -> tuple[CoveragePass, ...]:
        return self.coverage_passes

    @property
    def structured_filters(self) -> StructuredFilters:
        return self.filters

    def as_dict(self) -> dict[str, Any]:
        """Serialize planning diagnostics without serializing a repository."""

        return {
            "schema_version": self.schema_version,
            "rules_version": self.rules_version,
            "original_query": self.original_query,
            "normalized_query": self.normalized_query,
            "intent": self.intent.value,
            "status": self.status,
            "keywords": list(self.keywords),
            "anchor": self.anchor,
            "entity_types": list(self.entity_types),
            "content_scope": self.content_scope,
            "stat_context": self.stat_context,
            "filters": dict(self.filters.values()),
            "channels": list(self.channels),
            "relationship_enabled": self.relationship_enabled,
            "ambiguous_terms": list(self.ambiguous_terms),
            "matched_rules": list(self.matched_rules),
            "reasons": list(self.reasons),
            "fallback": self.fallback,
            "entity_anchor_ids": list(self.entity_anchor_ids),
            "identity_anchor_ids": list(self.identity_anchor_ids),
            "form_anchor_ids": list(self.form_anchor_ids),
            "anchor_confidence": self.anchor_confidence,
            "mention_matches": [dict(value) for value in self.mention_matches],
            "anchor_reasons": list(self.anchor_reasons),
            "coverage_passes": [
                {
                    "terms": list(step.terms),
                    "query": step.query,
                    "require_all_terms": step.require_all_terms,
                    "matched_term_count": step.matched_term_count,
                    "label": step.label,
                }
                for step in self.coverage_passes
            ],
            "diagnostics": dict(self.diagnostics),
        }


def _repeated_targets(
    text: str, mentions: tuple[MentionMatch, ...], kept: tuple[MentionMatch, ...],
    excluded: tuple[tuple[int, int], ...],
) -> tuple[MentionMatch, ...]:
    """An alias first seen in a quoted requirement may also name the reward."""
    targets = list(kept)
    occupied = [*excluded, *((m.start, m.end) for m in kept)]
    for mention in mentions:
        if mention in kept:
            continue
        alias = mention.normalized_text
        start = text.find(alias, mention.end)
        while start >= 0:
            end = start + len(alias)
            if not any(start < right and end > left for left, right in occupied):
                targets.append(replace(mention, text=text[start:end], start=start, end=end))
                occupied.append((start, end))
                break
            start = text.find(alias, end)
    return tuple(sorted(targets, key=lambda m: m.start))


def _condition_context(
    original: str, normalized: str, mentions: tuple[MentionMatch, ...], locations: tuple[MentionMatch, ...] = (),
) -> str:
    """Map name spans back across the punctuation gaps collapsed by normalize_user_query."""
    text = normalize_query(original)
    if not mentions and not locations:
        return text
    if text == normalized:
        positions = range(len(text))
    else:
        positions = []
        cursor = 0
        for char in normalized:
            if not char.isspace():
                cursor = text.index(char, cursor) + 1
            positions.append(cursor - 1)
    # Feed verified place names through the same literal slot as quoted locations.
    spans = sorted((*mentions, *locations), key=lambda m: m.start) if locations else mentions
    for mention in reversed(spans):
        start = positions[mention.start]
        end = positions[mention.end - 1] + 1
        replacement = f"「{text[start:end]}」" if mention in locations else " "
        text = text[:start] + replacement + text[end:]
    return text


class QueryPlanner:
    """Build a deterministic :class:`QueryPlan` from text or SearchRequest."""

    _CHANNELS_BY_INTENT = {
        QueryIntent.EXACT_ENTITY: ("exact", "bm25"),
        QueryIntent.ACQUISITION: ("exact", "structured", "bm25"),
        QueryIntent.THEME: ("exact", "structured", "bm25"),
        QueryIntent.STRUCTURED_FILTER: ("exact", "structured", "bm25"),
        QueryIntent.LOCATION: ("exact", "structured", "bm25"),
        QueryIntent.RELATIONSHIP: ("exact", "structured", "bm25"),
        QueryIntent.MULTI_KEYWORD: ("exact", "structured", "bm25"),
        QueryIntent.AMBIGUOUS: ("exact", "bm25"),
        QueryIntent.GENERIC: ("exact", "bm25"),
        QueryIntent.EMPTY: (),
        QueryIntent.ENTITY_DETAIL: ("exact", "structured", "bm25"),
    }

    def __init__(
        self,
        rules: QueryRules | None = None,
        *,
        mention_resolver: MentionResolver | None = None,
        guide_text: bool = False,
    ) -> None:
        self.rules = rules or load_query_rules()
        self.classifier = IntentClassifier(self.rules)
        self.mention_resolver = mention_resolver
        self.guide_text = guide_text

    def plan(
        self,
        request: SearchRequest | str,
        *,
        entity_types: Sequence[str] | str | None = None,
        content_scope: str | None = None,
        stat_context: str | None = None,
        limit: int | None = None,
        filters: StructuredFilters | Mapping[str, Any] | None = None,
    ) -> QueryPlan:
        """Interpret a request while keeping explicit caller fields authoritative."""

        if isinstance(request, SearchRequest):
            if any(value is not None for value in (entity_types, content_scope, stat_context, limit, filters)):
                raise TypeError("planning options cannot accompany a SearchRequest")
            original = request.query
            normalized = normalize_user_query(request.query)
            explicit_types = request.entity_types
            explicit_scope = request.content_scope
            explicit_context = request.stat_context
            explicit_filters = request.filters
            if explicit_filters._named_shared_weight:
                explicit_filters = replace(explicit_filters, _named_shared_weight=False)
            request_limit = request.limit
        elif isinstance(request, str):
            original = request
            normalized = normalize_user_query(request)
            if isinstance(entity_types, str):
                explicit_types = (entity_types,)
            elif entity_types is None:
                explicit_types = ()
            else:
                explicit_types = tuple(entity_types)
            explicit_scope = content_scope
            explicit_context = stat_context
            explicit_filters = (
                StructuredFilters.from_mapping(filters)
                if isinstance(filters, Mapping)
                else (filters or StructuredFilters())
            )
            request_limit = limit if limit is not None else 20
        else:
            raise TypeError("request must be SearchRequest or string")

        if not normalized:
            return self._empty_plan(original)

        automatic = not isinstance(request, SearchRequest) or request.automatic_conditions
        allow_local = not isinstance(request, SearchRequest) or request.allow_local_descriptions
        manual_numeric = bool(
            explicit_filters.stat_min is not None or explicit_filters.stat_max is not None
            or isinstance(request, SearchRequest) and (request.numeric_conditions or request.condition_branches)
        )
        resolution = (
            self.mention_resolver.resolve(normalized)
            if self.mention_resolver is not None
            else None
        )
        weapon_names = ()
        locations = ()
        title = resolution
        if automatic and not self.guide_text and self.mention_resolver is not None and resolution is not None:
            title = weight_title(resolution, self.mention_resolver)
        changed_title = title is not resolution
        resolution = title or resolution
        if resolution is not None:
            retracted = tuple(m.span() for m in re.finditer(r'(?:不是|并非).*?而是', normalized))
            qualifiers = ()
            if resolution.mentions and automatic and self.mention_resolver is not None:
                qualifiers = route_qualifier_spans(normalized) + equipment_spans(normalized) + combat_spans(normalized)
                locations = verified_locations(
                    normalized, resolution.mentions, self.mention_resolver, (*retracted, *qualifiers),
                )
                qualifiers += tuple((m.start, m.end) for m in locations)
                if qualifiers or manual_numeric or re.search(r"\d", normalized):
                    qualifiers += plural_class_spans(normalized) + explicit_class_spans(normalized)
                    qualifiers += framed_classes(normalized, resolution.mentions)
            kept = tuple(
                m for m in resolution.mentions
                if not any(m.start < end and m.end > start for start, end in retracted)
                and (m.normalized_text == normalized
                     or not any(start <= m.start and m.end <= end for start, end in qualifiers))
            )
            if kept != resolution.mentions:
                kept = _repeated_targets(normalized, resolution.mentions, kept, (*retracted, *qualifiers))
                resolution = replace(resolution, mentions=kept,
                    entity_anchor_ids=tuple(dict.fromkeys(eid for m in kept for eid in m.entity_ids)),
                    identity_anchor_ids=tuple(dict.fromkeys(eid for m in kept for eid in m.identity_ids)),
                    form_anchor_ids=tuple(dict.fromkeys(eid for m in kept for eid in m.form_ids)),
                    confidence='high' if kept else 'none', reasons=tuple(m.reason for m in kept))
            if self.mention_resolver is not None and automatic:
                resolution, weapon_names = weapon_context(resolution, self.mention_resolver)
        mentions = resolution.mentions if resolution is not None else ()
        # Proper names are not filter instructions (for example 腐败 in a
        # boss name). Parse only the surrounding question for inferred fields.
        context = normalized
        for mention in reversed(mentions):
            context = context[:mention.start] + " " + context[mention.end:]
        context = normalize_user_query(context)
        full_name = any(match.start == 0 and match.end == len(normalized) for match in mentions)
        raw_conditions = _condition_context(original, normalized, mentions, locations)
        masked = mask_shared_weight(raw_conditions) if automatic and not self.guide_text else raw_conditions
        shared_weight = masked != raw_conditions
        spoken = scope_terms(masked, self.rules.table("content_scope")) if automatic else ScopeTerms(raw_conditions)
        ignored = request.ignored_conditions if isinstance(request, SearchRequest) else ()
        guide_hint = None
        if (self.guide_text and automatic and not full_name and not explicit_filters.values()
                and not manual_numeric and "type" not in ignored and "question" not in ignored):
            candidate = guide_target(normalized, original=original)
            if candidate and (not explicit_types or candidate.kind in explicit_types):
                guide_hint = candidate
        # In an inventory question the named equipment describes the seller or
        # starting class. Words inside the list cannot be equipment filters.
        inventory = guide_hint is not None and guide_hint.kind in {"class", "npc"}
        conditions = parse_conditions(
            guide_upgrade_shorthand(spoken.text) if self.guide_text and automatic and not mentions else spoken.text,
            enabled=not full_name and automatic and not inventory,
            ignored=ignored,
            manual_numeric=manual_numeric,
            target_supplied=bool(explicit_types or mentions),
            named_weapon=bool(weapon_names),
        )
        classification_question = bool(mentions and re.search(
            r"分类|类别|类型|种类|属于哪类|哪一类", context,
        ) and re.search(r"依据|什么|哪|是否|[?？]", context)
            and not re.search(r"有哪些|有什么|列出|所有|推荐", context))
        parsed_filters, parsed_context = self._parse_structured(mask_shared_weight(context) if shared_weight else context)
        conflicting_context = shared_weight and "context" not in ignored and (
            parsed_context in {"pvp", "pve"} or negated_shared_weight(raw_conditions)
        )
        if shared_weight and not conflicting_context:
            parsed_context = "shared"
        scope_words = spoken.words
        if "scope" in ignored:
            spoken = ScopeTerms(spoken.text)
        parsed_scope = spoken.scope
        if not automatic or "context" in ignored:
            parsed_context = None
        applied = list(conditions.applied)
        if parsed_scope:
            applied.append({"id": "scope", "label": "DLC" if parsed_scope == "dlc" else "本体",
                            "label_en": "DLC" if parsed_scope == "dlc" else "Base game"})
        if parsed_context and parsed_context != 'any':
            zh, en = {
                "shared": ("通用", "Shared"), "default_pve": ("默认 PvE", "Default PvE"),
                "pve": ("PvE", "PvE"), "pvp": ("PvP", "PvP"),
            }.get(parsed_context, (parsed_context, parsed_context))
            applied.append({"id": "context", "label": zh, "label_en": en})
        conditions = replace(conditions, applied=tuple(applied))
        if conditions.has_condition_syntax:
            parsed_filters = StructuredFilters(**{**dict(parsed_filters.values()), 'stat_min': None, 'stat_max': None})
        combined_filters = _merge_filters(explicit_filters, parsed_filters)
        inferred_types = () if classification_question else self._infer_entity_types(context)
        final_types = tuple(sorted(set(explicit_types) or set(inferred_types)))
        final_scope = (parsed_scope if explicit_scope in (None, 'all') else explicit_scope) or 'all'
        final_context, context_conflict = _stat_context(explicit_context, parsed_context)
        allowed_ids = request.allowed_entity_ids if isinstance(request, SearchRequest) else None
        scoped_name = None
        scoped_count = 0
        affix_lookup = False
        if not mentions and scope_words and self.mention_resolver is not None:
            # A short alias is eligible for exact lookup after isolating an
            # explicit scope affix. It stays suppressed inside ordinary prose.
            scopes = '|'.join(re.escape(word) for word in scope_words)
            scoped = re.fullmatch(rf'(.+?)\s*\(\s*(?:{scopes})\s*\)', normalized)
            prefixed = re.fullmatch(rf'(?:仅限|仅|只看)?(?:{scopes})(?:的|\s+)(.+)', normalized)
            if name := scoped or prefixed:
                resolved = self.mention_resolver.resolve(name[1].strip())
                if len(resolved.mentions) == 1 and resolved.mentions[0].normalized_text == name[1].strip():
                    match = resolved.mentions[0]
                    offset = name.start(1) + len(name[1]) - len(name[1].lstrip())
                    mentions = (replace(match, start=match.start + offset, end=match.end + offset),)
                    resolution = replace(resolved, query=normalized, mentions=mentions)
                    affix_lookup = True
        qualifier = re.sub(r'^(?:仅限|仅|只看)|的$', '', context.strip(' ()?？。')).strip()
        if (len(mentions) == 1 and not explicit_filters.values()
                and (affix_lookup or qualifier in scope_words or full_name and final_scope != 'all')):
            mention = mentions[0]
            matches = self.mention_resolver.entities_for_ids(mention.entity_ids)
            if len(matches) == len(mention.entity_ids):
                scoped_name = mention.normalized_text
                eligible = frozenset(eid for eid, entity in matches.items()
                                     if content_scope_allows(entity.get('is_dlc'), final_scope)
                                     and (not explicit_types or entity.get('entity_type') in explicit_types))
                allowed_ids = eligible if allowed_ids is None else allowed_ids & eligible
                scoped_count = len({(matches[eid].get('identity_id') or eid, matches[eid].get('form_id'))
                                    for eid in allowed_ids})

        decision = self.classifier.classify(
            normalized,
            entity_types=final_types,
            # Only caller-provided filters force an intent.  Inferred theme or
            # stat fields must not turn a bare entity such as ``火焰壶`` into a
            # structured query; they are diagnostics for the selected route.
            filters=explicit_filters,
        )
        if decision.intent is QueryIntent.EMPTY:
            return self._empty_plan(original, normalized=normalized, decision=decision)

        if scoped_name:
            combined_filters = explicit_filters
            decision = IntentDecision(
                QueryIntent.AMBIGUOUS if scoped_count > 1 else QueryIntent.EXACT_ENTITY,
                normalized, ("scoped_name_lookup",), ("explicit content scope filters alias matches",),
                ambiguous_terms=(scoped_name,) if scoped_count > 1 else (),
            )
        elif not explicit_filters.values() and (full_name or classification_question):
            combined_filters = explicit_filters
            if decision.intent is not QueryIntent.AMBIGUOUS:
                decision = IntentDecision(
                    QueryIntent.EXACT_ENTITY if full_name else QueryIntent.ENTITY_DETAIL,
                    normalized,
                    ("known_full_name" if full_name else "classification_question",),
                    ("known name lookup" if full_name else "classification is the requested answer, not a result filter",),
                )

        # A type word inside a sentence describes context as often as the
        # requested object. Only metadata-free lexical inference is softened;
        # caller-provided filters and types remain authoritative.
        guide_sentence = self.guide_text and not (full_name or scoped_name)
        clues = english_clues(normalized) if guide_sentence else ()
        context_target = (guide_hint if guide_sentence and not conditions.has_condition_syntax
                          and not conditions.entity_types else None)
        descriptive = bool(clues) or (not scoped_name and self._is_description(normalized, decision, resolution))
        guide_question = guide_sentence and not mentions and chinese_question(normalized)
        if guide_question or context_target:
            descriptive = True
        if not full_name and self.mention_resolver is not None and (
            re.search(r'有关|相关|用来|用于|抵抗|释放|恢复|轻一点|死亡|黑焰', normalized)
            or requested_effects(description_text(normalized))
            or requested_attack_boost(normalized)
        ):
            descriptive = True
        if conditions.has_condition_syntax:
            # Explicit comparisons constrain rows; the remaining sentence still
            # supplies the semantic query, independent of the legacy intent.
            descriptive = True
        obtain_types = ()
        if (automatic and not self.guide_text and resolution is not None and not mentions and not locations
                and not explicit_types and not explicit_filters.values() and not manual_numeric
                and not ignored and allowed_ids is None and final_scope == "all" and final_context == "any"
                and not conditions.has_condition_syntax and not conditions.disjunction and not conditions.entity_types
                and not conditions.applied and not conditions.issues
                and (descriptive or decision.intent in (QueryIntent.ENTITY_DETAIL, QueryIntent.ACQUISITION))
                and not (isinstance(request, SearchRequest) and (
                    request.manual_weapon_types or request.manual_armor_slots or request.catalog_regions
                    or request.catalog_acquisition_types or request.require_all_terms or request.semantic_queries
                ))):
            subject = obtain_subject(original)
            obtain_types = _described_obtain_types(subject)
            # Without a name or a target class, the effect and context describe
            # the same object. A trailing acquisition cue must not hide them.
            if (decision.intent is QueryIntent.ACQUISITION and not obtain_types
                    and not parsed_filters.region and effect_with_context(subject)):
                descriptive = True
        if descriptive and not explicit_filters.values():
            if not explicit_types:
                final_types = ()
            combined_filters = explicit_filters
            guide_prose = guide_question and decision.intent in {QueryIntent.LOCATION, QueryIntent.RELATIONSHIP}
            if clues or guide_prose or context_target or decision.intent in {
                QueryIntent.EXACT_ENTITY, QueryIntent.ACQUISITION, QueryIntent.STRUCTURED_FILTER,
                QueryIntent.MULTI_KEYWORD, QueryIntent.GENERIC,
            }:
                decision = IntentDecision(
                    QueryIntent.ENTITY_DETAIL, normalized,
                    (*decision.matched_rules, "descriptive_context"),
                    (*decision.reasons, "descriptive context uses content retrieval rather than a literal name or acquisition lookup"),
                )

        retrieval_query = scoped_name or normalized
        if descriptive:
            retrieval_query = normalize_user_query(description_query(original))
            retrieval_query = _description_numbers(retrieval_query)
            target = re.search(r"(护符|秘宝|大盾|盾牌|骨灰|祷告|魔法|露滴|料理|战灰|战技|傀儡|灵魂|追忆)(?:是什么|是哪(?:一)?(?:种|件|个|把|面|颗|张|套|本|枚)|叫什么|叫啥)?[?？]?$", normalized)
            if not target:
                target = re.search(r"的[^的 ]{0,8}(战灰|傀儡)(?: |$)", normalized)
            if target and not explicit_types:
                final_types = _DESCRIPTION_TARGET_TYPES[target[1]]
            if context_target:
                final_types = (context_target.kind,)
        if conditions.entity_types:
            final_types = tuple(sorted(set(explicit_types) & set(conditions.entity_types))) if explicit_types else conditions.entity_types
        elif obtain_types and decision.intent in (QueryIntent.ENTITY_DETAIL, QueryIntent.ACQUISITION):
            # A trailing acquisition question can hide the final result noun.
            # Recover it only in unconstrained prose, without adding a filter chip.
            final_types = obtain_types
        # A compact alias covering part of a keyword query can name a different
        # item. Pass all matching formal names to the normal sourced route check
        # before choosing the subject, without widening a form or scope filter.
        regional = None
        if (automatic and not self.guide_text and not full_name and not scoped_name
                and not conditions.has_condition_syntax and not conditions.route and not manual_numeric
                and not conditions.applied and "route:region" not in ignored and not explicit_filters.relation
                and (decision.intent in (QueryIntent.MULTI_KEYWORD, QueryIntent.EXACT_ENTITY)
                     or "explicit_acquisition_filter" in decision.matched_rules
                     or decision.intent is QueryIntent.ENTITY_DETAIL and normalized.count(" ") == 1)
                and self.mention_resolver is not None and resolution is not None and not resolution.form_anchor_ids
                and " " in normalized):
            regional = self.mention_resolver.regional_title(SearchRequest(
                normalized, entity_types=final_types, content_scope=final_scope, allowed_entity_ids=allowed_ids,
                filters=explicit_filters, allow_local_descriptions=allow_local,
            ))
        if regional:
            retrieval_query = " ".join(regional.terms)
            descriptive = False
            conditions = replace(conditions, description=retrieval_query)
            if regional.label:
                conditions = replace(conditions, route={"region": regional.region},
                                     applied=({"id": "route:region", "label": regional.label},))
            allowed_ids = regional.ids
            combined_filters = explicit_filters
            decision = IntentDecision(QueryIntent.MULTI_KEYWORD, normalized, ("regional_title",),
                                      ("separate name terms qualified by one acquisition region",))
            resolution, mentions = None, ()
        condition_issues = list(conditions.issues)
        if conditions.route:
            conflict = route_conflict(
                conditions.route, region=explicit_filters.region, method=explicit_filters.acquisition_type,
                catalog_regions=request.catalog_regions if isinstance(request, SearchRequest) else (),
                catalog_methods=request.catalog_acquisition_types if isinstance(request, SearchRequest) else (),
            )
            if conflict:
                condition_issues.append(conflict)
        supported = not isinstance(request, SearchRequest) or request.supports_content_scope
        scope_issue = spoken.issue(explicit_scope, supported=supported)
        if scope_issue:
            condition_issues.append(scope_issue[0])
        weight_bound = bool(conditions.branches or manual_numeric)
        check_owner = ("equipment:subject" if weight_bound else "question") not in ignored
        if conflicting_context:
            condition_issues.append("请只指定共享、PvE、PvP 中的一种数值语境。")
        if context_conflict:
            condition_issues.append('输入中的数值语境与手动选择冲突，请调整其中一项。')
        if conditions.entity_types and explicit_types and not final_types:
            condition_issues.append("输入中的类别与手动选择的类别冲突，请调整其中一项。")
        if conditions.has_condition_syntax:
            combined_filters = explicit_filters
            # Keep names and the relation-bearing residual phrase intact.
            retrieval_query = _description_numbers(description_text(conditions.description))
            for mention in mentions:
                retrieval_query = retrieval_query + ' ' + mention.normalized_text
            retrieval_query = normalize_user_query(retrieval_query) or normalized
        if not automatic:
            combined_filters = explicit_filters
            if not explicit_types:
                final_types = ()
        if isinstance(request, SearchRequest) and 'type' in request.ignored_conditions:
            final_types = explicit_types
        if conditions.disjunction and conditions.branches and not condition_issues:
            descriptive = True
        if ((conditions.branches or conditions.equipment or conditions.route or (manual_numeric and conditions.entity_types))
                and only_condition_target(conditions.description) and not mentions):
            decision = IntentDecision(QueryIntent.STRUCTURED_FILTER, normalized, decision.matched_rules, decision.reasons)
        purpose_queries = tuple(' '.join(dict.fromkeys(
            {'hp': '恢复血量', 'fp': '恢复专注值'}.get(atom['effect'], atom['label'])
            for atom in clause if atom['kind']=='effect')) for clause in conditions.clauses)
        semantic_queries = tuple(dict.fromkeys(
            [part for part in purpose_queries if part] + [part.strip() for part in
             re.split(r'躲开|避免|以便|因此|却|但是|但|同时|并且|之后', retrieval_query)[:4 if conditions.clauses else 2]
             if len(part.strip()) >= 4 and part.strip() != retrieval_query]
        ))[:4 if conditions.clauses else 2]
        planned_request = SearchRequest(
            retrieval_query,
            entity_types=final_types,
            content_scope=final_scope,
            stat_context=final_context,
            limit=request_limit,
            require_all_terms=False,
            filters=combined_filters,
            limit_per_group=(request.limit_per_group if isinstance(request, SearchRequest) else 10),
            cursor=(request.cursor if isinstance(request, SearchRequest) else None),
            allowed_entity_ids=allowed_ids,
            numeric_conditions=(request.numeric_conditions if isinstance(request, SearchRequest) else ()),
            condition_branches=(request.condition_branches if isinstance(request, SearchRequest) else ()),
            automatic_conditions=automatic,
            allow_local_descriptions=allow_local,
            ignored_conditions=(request.ignored_conditions if isinstance(request, SearchRequest) else ()),
            supports_content_scope=supported,
            scope_binding=(request.scope_binding if isinstance(request, SearchRequest) else None),
            retain_results=(request.retain_results if isinstance(request, SearchRequest) else False),
            manual_weapon_types=(request.manual_weapon_types if isinstance(request, SearchRequest) else ()),
            manual_armor_slots=(request.manual_armor_slots if isinstance(request, SearchRequest) else ()),
            catalog_regions=(request.catalog_regions if isinstance(request, SearchRequest) else ()),
            catalog_acquisition_types=(request.catalog_acquisition_types if isinstance(request, SearchRequest) else ()),
            semantic_queries=semantic_queries if descriptive else (),
        )
        keywords, anchor = self._keywords_and_anchor(retrieval_query, decision, combined_filters)
        if regional:
            keywords, anchor = regional.terms, retrieval_query
        elif scoped_name:
            keywords, anchor = (scoped_name,), scoped_name
        elif full_name and not explicit_filters.values():
            keywords, anchor = (normalized,), normalized
        elif classification_question and not explicit_filters.values():
            keywords = tuple(dict.fromkeys(match.normalized_text for match in mentions))
            anchor = " ".join(keywords)
        coverage = self._coverage_plan(retrieval_query, decision.intent, keywords)
        if descriptive and not classification_question:
            # Do not discard relational words or split a description into
            # independent OR passes after extracting its explicit conditions.
            keywords = split_query_terms(retrieval_query)
            coverage = (CoveragePass(keywords, retrieval_query, False, len(keywords), "description"),)
        relationship_enabled = decision.intent is QueryIntent.RELATIONSHIP or explicit_filters.relation is not None
        channels = self._CHANNELS_BY_INTENT[decision.intent]
        if descriptive and decision.intent is QueryIntent.ENTITY_DETAIL and not explicit_filters.values():
            channels = ("exact", "bm25")
        partial_english_name = bool(
            decision.intent is QueryIntent.EXACT_ENTITY and mentions and not full_name and not conditions.route
            and re.search(r"[a-z]", normalized) and not re.search(r"[\u3400-\u9fff]", normalized)
        )
        diagnostics = {
            "config_path": str(self.rules.path),
            "config_sha256": self.rules.sha256,
            "query_normalization": "nfkc_casefold_space_v1",
            "coverage_strategy": "all_terms_then_partial_terms" if decision.intent is QueryIntent.MULTI_KEYWORD else "single_pass",
            "explicit_filter_fields": tuple(
                field_name for field_name, value in explicit_filters.values() if value is not None
            ),
            "explicit_entity_types": bool(explicit_types),
            "descriptive_context": descriptive,
            "classification_question": classification_question,
            "partial_english_name": partial_english_name,
            "description_rewrites": retrieval_query if retrieval_query != normalized else None,
            "query_conditions": {**conditions.as_dict(), "issues": condition_issues},
        }
        # Descriptive and numeric routes can clear combined_filters. Retain only the
        # relation inferred outside proper names for the shared catalogue's scope check.
        if (automatic and not allow_local and parsed_filters.relation
                and not (full_name or scoped_name or classification_question or self.guide_text)):
            diagnostics["inferred_theme"] = (parsed_filters.theme, parsed_filters.relation)
        question = None
        if scope_issue and condition_issues == [scope_issue[0]]:
            diagnostics["query_conditions"]["issues_en"] = [scope_issue[1]]
        skill = None
        if resolution is not None:
            diagnostics["mention_resolution"] = resolution.as_dict()
            manual_weight = automatic and not self.guide_text and explicit_filters.stat_field == "weight"
            weight_tail = (title_remainder(conditions.description)
                           if changed_title or shared_weight or manual_weight else "")
            detail_weight = bool(weight_tail) and weight_question(weight_tail)
            question = analyze_question(
                normalized, mentions, original=original, full_name=bool(full_name or scoped_name),
                weight_detail=detail_weight,
                constrained=bool(conditions.branches or conditions.equipment or conditions.route or conditions.clauses),
            )
            if (not full_name and not scoped_name and self.mention_resolver is not None
                    and (self.guide_text or planned_request.automatic_conditions)
                    and "question" not in planned_request.ignored_conditions
                    and "clarify" not in question.goals
                    and not any(part.reason == "game_action" for part in question.parts)):
                skill = skill_question(normalized, mentions, conditions, self.mention_resolver,
                                       ignore_type="type" in planned_request.ignored_conditions)
                if skill is not None:
                    diagnostics["skill_binding"] = {
                        "mode": skill.mode, "name": skill.name, "return_ashes": skill.return_ashes,
                        "skill_ids": list(skill.skill_ids), "owner_ids": list(skill.owner_ids),
                        "issue": skill.issue,
                    }
                    if not (len(question.parts) > 1 and "filter" in question.goals):
                        indices = tuple(range(len(mentions)))
                        part = QuestionPart((0, len(normalized)), indices, ("filter",), "skill_binding")
                        question = QuestionIntent((part,))
            diagnostics["intent_analysis"] = question.as_dict()
            single = len(mentions) == 1 and mentions[0].kind == "entity"
            followup = (shared_weight and single and not weight_bound
                        and weight_followup(normalized, question, mentions[0]))
            if changed_title and check_owner and (title is None or weight_tail and not (detail_weight or followup)):
                condition_issues.append("请用完整名称指定要核对重量的护符或装备。")
            # Manual filters bypass ordinary question focusing. Keep the owner restriction reversible there too.
            named_weight = (single and check_owner and (detail_weight or followup) and not weight_bound
                            and not conditions.has_condition_syntax and not condition_issues and skill is None)
            catalog_bound = isinstance(request, SearchRequest) and request.allowed_entity_ids is not None
            if (named_weight and not catalog_bound
                    and (planned_request.catalog_regions or planned_request.catalog_acquisition_types)):
                condition_issues.append("无法核实所选地区或获取方式的范围，请调整筛选条件。")
                diagnostics["query_conditions"]["issues_en"] = [
                    "Cannot verify the selected region or acquisition method. Adjust the filters."
                ]
            elif named_weight:
                owner = frozenset(mentions[0].entity_ids)
                if planned_request.allowed_entity_ids is not None:
                    owner &= planned_request.allowed_entity_ids
                planned_request = replace(planned_request, allowed_entity_ids=owner)
                diagnostics["named_weight_subject"] = mentions[0].normalized_text
                if detail_weight:
                    diagnostics["query_conditions"]["description"] = "weight" if weight_tail.isascii() else "重量"
            weight_relation = relationship_enabled and check_owner and (
                shared_weight or (explicit_filters.relation is not None
                                  and any(p.field == "weight" for branch in conditions.branches for p in branch))
            )
            verify_weight = (shared_weight or weight_relation) and check_owner and not named_weight
            if (self.mention_resolver is not None and skill is None and not condition_issues
                    and (not relationship_enabled or weight_relation)):
                subjects = condition_subjects(
                    resolution, self.mention_resolver, conditions, planned_request,
                    weapon_names=weapon_names, manual_numeric=manual_numeric,
                    catalog_bound=verify_weight and catalog_bound,
                )
                if subjects.issue:
                    condition_issues.append(subjects.issue)
                    if subjects.issue_en:
                        diagnostics["query_conditions"]["issues_en"] = [subjects.issue_en]
                elif verify_weight and not conditions.route and ambiguous_weight_subject(
                    resolution, subjects, conditions.description, bounded=weight_bound,
                ):
                    condition_issues.append("请明确要核对重量的装备，不同的重量条件请分别查询。")
                elif (weight_relation and not named_weight and not subjects.matches
                      and (mentions or weight_bound and not only_condition_target(conditions.description))):
                    condition_issues.append("请用完整装备名称核对重量和关系，或分别查询。")
                    diagnostics["query_conditions"]["issues_en"] = [
                        "Give the complete equipment name to check its weight and relation, or search separately."
                    ]
                else:
                    diagnostics.update(subjects.diagnostics())
            # Ordinary theme searches and withdrawn subjects do not require a weight record.
            if (final_context == "shared" and not self.guide_text and check_owner and not condition_issues
                    and (named_weight or diagnostics.get("condition_subject_ids"))
                    and (explicit_filters.theme or explicit_filters.subtype
                         and explicit_filters.subtype not in self.rules.table("entity_types"))
                    and (named_weight or _requires_weight(planned_request, conditions.branches))):
                combined_filters = replace(combined_filters, _named_shared_weight=True)
                planned_request = replace(planned_request, filters=combined_filters)
        if descriptive:
            categories = tuple(term for terms in self.rules.table("entity_types").values() for term in terms)
            terms = tuple(
                term for term in _SUBJECT_TOKENIZER.query_terms(
                    replace_phrases(retrieval_query, (*categories, *_DESCRIPTION_GENERIC)),
                ) if len(term) > 1
            )
            if guide_sentence:
                diagnostics["guide_description"] = True
                if context_target:
                    diagnostics["guide_target"] = context_target._asdict()
                if kind := preferred_kind(normalized):
                    diagnostics["guide_preferred_kind"] = kind
            if clues:
                terms = clues
                diagnostics["guide_english_clues"] = clues
            diagnostics["description_match_terms"] = terms
            if not mentions:
                diagnostics["description_subject_terms"] = terms
        return QueryPlan(
            schema_version=1,
            rules_version=self.rules.config_version,
            original_query=original,
            normalized_query=normalized,
            intent=decision.intent,
            request=planned_request,
            keywords=keywords,
            anchor=anchor,
            filters=combined_filters,
            content_scope=final_scope,
            stat_context=final_context,
            entity_types=final_types,
            channels=channels,
            coverage_passes=coverage,
            relationship_enabled=relationship_enabled,
            ambiguous_terms=decision.ambiguous_terms,
            matched_rules=decision.matched_rules,
            reasons=decision.reasons,
            fallback=decision.fallback,
            diagnostics=diagnostics,
            question=question, skill=skill,
            entity_anchor_ids=resolution.entity_anchor_ids if resolution is not None and not partial_english_name else (),
            identity_anchor_ids=resolution.identity_anchor_ids if resolution is not None and not partial_english_name else (),
            form_anchor_ids=resolution.form_anchor_ids if resolution is not None and not partial_english_name else (),
            anchor_confidence=resolution.confidence if resolution is not None and not partial_english_name else "none",
            mention_matches=(
                tuple(mention.as_dict() for mention in resolution.mentions)
                if resolution is not None
                else ()
            ),
            anchor_reasons=((*resolution.reasons, "a partial English name is not a complete identifier")
                            if partial_english_name else resolution.reasons) if resolution is not None else (),
        )

    def _is_description(self, query: str, decision: IntentDecision, resolution: Any) -> bool:
        if self.mention_resolver is None:
            return False
        mentions = resolution.mentions if resolution is not None else ()
        if any(match.start == 0 and match.end == len(query) for match in mentions):
            return False
        question_text = re.sub(r'(?<![a-z0-9])(?:boss|pvp|pve|dlc|hp|fp)(?![a-z0-9])', '', query, flags=re.I)
        if re.search(r'怎么|如何|有啥|有没有|用啥|用什么|叫啥', question_text) and not re.search(r'[a-z]', question_text):
            if not re.search(r'小于|大于|不超过|至少|[<>≤≥]', query):
                return True
        if decision.intent in {QueryIntent.MULTI_KEYWORD, QueryIntent.STRUCTURED_FILTER} and re.search(
            r"小于|大于|低于|高于|不超过|至少|至多|[<>≤≥]", query,
        ):
            return False
        english_question = bool(re.match(r"^(?:what|which|who|where|how|why|describe|tell me|show me)\b", query))
        if decision.intent is QueryIntent.EXACT_ENTITY and mentions and (
            english_question or (not re.search(r"[a-z0-9]", query) and (len(mentions) > 1 or self._infer_entity_types(query)))
        ):
            return True
        # A CJK relative clause has descriptive syntax; it is not evidence of
        # a result type. Keep mixed-script identifiers and unanchored bare
        # possessive noun phrases (such as "雪鸮远征军的战盔" or
        # "风铃雪原的蒸汽机票") on the literal exact/fuzzy name route rather
        # than falling into broad prose search.
        has_de_phrase = bool(re.search(r"[\u3400-\u9fff]{2,}的[\u3400-\u9fff]+", query))
        unanchored_possessive_noun = bool(
            has_de_phrase
            and not mentions
            and re.fullmatch(r"[\u3400-\u9fff]{2,8}的[\u3400-\u9fff]{1,8}", query)
            and not _DESCRIPTION_CLAUSE_CUES.search(query)
            and not requested_effects(description_text(query))
            and not requested_attack_boost(query)
        )
        relative_clause = has_de_phrase and not unanchored_possessive_noun
        if decision.intent is QueryIntent.STRUCTURED_FILTER:
            if re.search(r'(?:有哪些|有什么|列出|所有).*(?:类型|类别|分类)', query):
                return False
            # A resource/stat word inside an effect description is not a
            # request for that numeric field: "消耗专注值…的道具是什么".
            identification = re.search(
                r"的([^的，,。!?！？]{1,16}?)(?:叫什么|是什么|是哪(?:一)?(?:种|个|件|把|项))[?？]?$", query,
            )
            if not identification:
                # An effect with a named target category is still a description;
                # actual numeric comparisons continue through structured filters.
                if re.search(r"小于|大于|低于|高于|不超过|至少|至多|[<>≤≥]", query):
                    return False
                properties = (*self.rules.terms_for("stat"), *(
                    term for terms in self.rules.table("stat_fields").values() for term in terms
                ))
                if relative_clause:
                    target = re.split(r'的', query)[-1].strip('?？。 ')
                    target = re.sub(r'(?:是)?(?:多少|什么)$', '', target)
                    if target and not any(target.endswith(normalize_user_query(term)) for term in properties):
                        return True
                noun = re.search(r"(?:后|时|能|会|让).*的([^的，,。!?！？]{1,16})$", query)
                return bool((noun and not any(noun[1].endswith(normalize_user_query(term)) for term in properties))
                            or re.search(r"(?:后|时|能|会|让).*(?:护符|盾牌|大盾|武器|道具|祷告|魔法|骨灰)$", query))
            target = identification[1]
            properties = (*self.rules.terms_for("stat"), *(
                term for terms in self.rules.table("stat_fields").values() for term in terms
            ))
            return not any(target.endswith(normalize_user_query(term)) for term in properties)
        # Interrogatives, personal/reflexive pronouns and sentence terminators
        # also establish clause syntax without recognizing a particular name.
        effect_clause = bool(
            re.search(
                r"(?:能|能够|可以|会|想)(?:消除|造成|恢复|回复|制造|发出|增加|提升|提高|增强|强化|增伤|减伤|延长|缩短|减少|减轻|降低|避免|防止|免疫|抵挡|格挡|分担|分摊|召唤|变成|返回)",
                query,
            )
        )
        clause = (
            relative_clause
            or effect_clause
            or bool(_QUESTION_CLASSIFIER_CUES.search(query))
            or bool(re.search(r"什么|怎样|为何|自己|我们|你们|他们|她们|不要|[。！？]|[吗呢][?？]?$", query))
            or bool(re.search(r"(?:不是|并非).+而是", query))
        )
        if not clause or re.search(r"[a-z]", query):
            return False
        if decision.intent is QueryIntent.ACQUISITION:
            if mentions:
                context = query
                for match in reversed(mentions):
                    context = context[:match.start] + " " + context[match.end:]
                # The cue after a known name is still a question, even when
                # the name itself contains 的 or the question has a suffix.
                if any(cue in context for cue in self.rules.terms_for("acquisition")):
                    return False
            # An acquisition cue at an edge asks for an acquisition target;
            # the same word in the body can be part of a biography.
            return not any(query.startswith(cue) or query.endswith(cue) for cue in self.rules.terms_for("acquisition"))
        return decision.intent in {QueryIntent.EXACT_ENTITY, QueryIntent.MULTI_KEYWORD, QueryIntent.ENTITY_DETAIL}

    def _empty_plan(
        self,
        original: str,
        *,
        normalized: str = "",
        decision: IntentDecision | None = None,
    ) -> QueryPlan:
        decision = decision or IntentDecision(QueryIntent.EMPTY, normalized, ("empty",), ("query is empty",))
        empty_filters = StructuredFilters()
        return QueryPlan(
            schema_version=1,
            rules_version=self.rules.config_version,
            original_query=original,
            normalized_query=normalized,
            intent=QueryIntent.EMPTY,
            request=None,
            keywords=(),
            anchor=None,
            filters=empty_filters,
            content_scope="all",
            stat_context="any",
            entity_types=(),
            channels=(),
            coverage_passes=(),
            relationship_enabled=False,
            matched_rules=decision.matched_rules,
            reasons=decision.reasons,
            fallback=False,
            diagnostics={"config_path": str(self.rules.path), "config_sha256": self.rules.sha256},
        )

    def status_is_theme_name(self, plan: QueryPlan) -> bool:
        """The same word can denote a family or a buildup statistic."""
        theme, field = plan.filters.theme, plan.filters.stat_field
        if (plan.intent is not QueryIntent.THEME or not theme or not field or not field.startswith("status_buildup.")
                or re.search(r"积累|累积|数值|参数|多少|[0-9<>≤≥]", plan.normalized_query)):
            return False
        labels = self.rules.table("stat_fields").get(field, ())
        for word in self.rules.table("themes").get(theme, ()):
            if word in labels:
                remaining = re.sub(re.escape(word) + r"(?=类|主题|系列)", "", plan.normalized_query)
                if remaining != plan.normalized_query and not any(label in remaining for label in labels):
                    return True
        return False

    def _parse_structured(self, query: str) -> tuple[StructuredFilters, str | None]:
        stat_field = _first_match(query, self.rules.table("stat_fields"))
        lower = upper = None
        if stat_field and stat_field != "requirements":
            labels = self.rules.table("stat_fields")[stat_field]
            field_names = "|".join(re.escape(normalize_user_query(label)) for label in sorted(labels, key=len, reverse=True))
            comparison = re.search(r"(?:" + field_names + r")\s*(不超过|不低于|不小于|不高于|不大于|至少|至多|小于|低于|大于|高于|<=|>=|≤|≥|<|>)\s*(\d+(?:\.\d+)?)", query)
            if comparison:
                operator, text = comparison.groups(); number = float(text)
                if math.isfinite(number):
                    if operator in {"小于", "低于", "<"}: upper = math.nextafter(number, -math.inf)
                    elif operator in {"不超过", "不高于", "不大于", "至多", "<=", "≤"}: upper = number
                    elif operator in {"大于", "高于", ">"}: lower = math.nextafter(number, math.inf)
                    else: lower = number
        theme = _first_match(query, self.rules.table("themes"))
        relation = _first_match(query, self.rules.table("theme_relations"))
        types = self._infer_entity_types(query)
        subtype = types[0] if types and any(term in query for term in ("类", "类型", "哪类", "哪一类")) else None
        region = next((term for term in self.rules.regions if term in query), None)
        parsed = StructuredFilters(
            theme=theme,
            subtype=subtype,
            relation=relation,
            region=region,
            stat_field=stat_field,
            stat_min=lower,
            stat_max=upper,
        )
        context = _first_match(query, self.rules.table("stat_context"))
        return parsed, context

    def _infer_entity_types(self, query: str) -> tuple[str, ...]:
        return _all_matches(query, self.rules.table("entity_types"))

    def _keywords_and_anchor(
        self,
        query: str,
        decision: IntentDecision,
        filters: StructuredFilters,
    ) -> tuple[tuple[str, ...], str | None]:
        if decision.intent is QueryIntent.RELATIONSHIP:
            terms = clean_relation_terms(query, stopwords=self.rules.stopwords)
            return terms, " / ".join(terms) if terms else None
        if decision.intent is QueryIntent.MULTI_KEYWORD:
            terms = remove_standalone_terms(split_query_terms(query), self.rules.stopwords)
            return terms, " ".join(terms) if terms else None

        removal = list(self.rules.terms_for("acquisition"))
        removal.extend(self.rules.terms_for("relationship"))
        removal.extend(self.rules.terms_for("stat"))
        removal.extend(self.rules.terms_for("theme"))
        removal.extend(self.rules.terms_for("type"))
        removal.extend(term for _, terms in self.rules.table("theme_relations").items() for term in terms)
        removal.extend(term for _, terms in self.rules.table("stat_fields").items() for term in terms)
        # Type words are often part of an acquisition target's proper name
        # (for example ``双头剑护符在哪里``).  Remove them only for queries whose
        # intent is actually a type/theme filter, never from an item anchor.
        if decision.intent in {QueryIntent.STRUCTURED_FILTER, QueryIntent.THEME}:
            removal.extend(
                term
                for _, terms in self.rules.table("entity_types").items()
                for term in terms
            )
        removal.extend(term for _, terms in self.rules.table("content_scope").items() for term in terms)
        removal.extend(term for _, terms in self.rules.table("stat_context").items() for term in terms)
        removal.extend(self.rules.terms_for("detail"))
        anchor_text = _replace_cleanup_terms(replace_phrases(query, removal))
        terms = meaningful_terms(anchor_text, stopwords=self.rules.stopwords)
        if decision.intent is QueryIntent.EXACT_ENTITY and anchor_text:
            return (anchor_text,), anchor_text
        if not terms and decision.intent is QueryIntent.EXACT_ENTITY:
            terms = split_query_terms(query)
        anchor = " ".join(terms) if terms else None
        return terms, anchor

    @staticmethod
    def _coverage_plan(
        query: str,
        intent: QueryIntent,
        keywords: tuple[str, ...],
    ) -> tuple[CoveragePass, ...]:
        if not keywords:
            return () if intent is QueryIntent.EMPTY else (CoveragePass((query,), query, False, 0, "full_query"),)
        if intent is not QueryIntent.MULTI_KEYWORD or len(keywords) < 2:
            text = " ".join(keywords)
            return (CoveragePass(keywords, text, False, len(keywords), "full_query"),)

        return (
            CoveragePass(keywords, " ".join(keywords), True, len(keywords), "all_terms"),
            # One OR-style fallback lets the fusion layer rank partial term
            # coverage without an exponential query for every subset.
            CoveragePass(keywords, " ".join(keywords), False, 1, "partial_terms"),
        )


def plan_query(
    request: SearchRequest | str,
    *,
    rules: QueryRules | None = None,
    entity_types: Sequence[str] | str | None = None,
    content_scope: str | None = None,
    stat_context: str | None = None,
    limit: int | None = None,
    filters: StructuredFilters | Mapping[str, Any] | None = None,
) -> QueryPlan:
    """Convenience wrapper around :class:`QueryPlanner`."""

    return QueryPlanner(rules).plan(
        request,
        entity_types=entity_types,
        content_scope=content_scope,
        stat_context=stat_context,
        limit=limit,
        filters=filters,
    )


def parse_structured_filters(
    query: str,
    *,
    rules: QueryRules | None = None,
) -> StructuredFilters:
    """Return only the structured portion of a query interpretation.

    Scope and stat-context are represented on :class:`QueryPlan`; this helper
    is intentionally limited to the existing ``StructuredFilters`` contract.
    """

    normalized = normalize_user_query(query)
    return QueryPlanner(rules)._parse_structured(normalized)[0]


parse_filters = parse_structured_filters


# ``parse_query`` is kept as a readable public alias for callers that do not
# need to distinguish planning from execution.
parse_query = plan_query


__all__ = [
    "CoveragePass",
    "QueryPlan",
    "QueryPlanner",
    "parse_filters",
    "parse_query",
    "parse_structured_filters",
    "plan_query",
]
