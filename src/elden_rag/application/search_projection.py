"""Search projection data helpers; no ranking, pagination or service lifecycle."""

from __future__ import annotations

from collections.abc import Callable, Mapping, Sequence
from functools import lru_cache
import json
import math
import re
from typing import Any
import unicodedata

from elden_rag.domain.acquisition import disputed_acquisition_field
from elden_rag.domain.search import public_source_ref
from elden_rag.retrieval.guide_owner import guide_owner
from elden_rag.retrieval.guide_text import GuideQuery, english_hits, has_guide_terms, supports_chinese, supports_english
from elden_rag.retrieval.query import description_text
from elden_rag.retrieval.condition_language import (
    RECOVERY_SOURCE_PATTERNS, expand_shared_recovery, requested_attack_boost, requested_effects, supports_effects,
)
from elden_rag.retrieval.combat_effects import COMBAT_PATTERNS, supports_effect_group
from elden_rag.retrieval.base import available_record, content_scope_allows, current_record


_TERRAIN = (
    ("湖沼", "沼泽", "湿地", "泥沼"), ("湖泊", "湖"), ("河流", "河川", "河"),
    ("海岸", "海湾", "海"), ("山谷", "峡谷", "谷"),
)
_TERRAIN_WORDS = "|".join(sorted({word for group in _TERRAIN for word in group}, key=lambda word: (-len(word), word)))
_DIRECTION = r"[东西][南北]|[南北][东西]|[东南西北]"
_PLACE_SIDE = re.compile(
    rf"的?(?P<qualifier>[\u3400-\u9fff]{{0,12}}?)\s*(?:的\s*)?(?P<terrain>{_TERRAIN_WORDS})"
    rf"\s*(?:的|[（(])?\s*(?P<direction>{_DIRECTION})(?:岸|侧|边|面|端|方)[）)]?"
    r"(?:的)?(?:水边|水岸)?(?:对应)?(?:的)?(?:地点(?:记录)?|赐福)?"
    r"(?:是哪里|是哪处|在哪(?:里)?|叫什么)?[?？。]?"
)
_PLACE_QUALIFIER_TERMS = {
    "腐败": ("腐败", "scarlet rot"),
    "猩红腐败": ("猩红腐败", "scarlet rot"),
    "猩红": ("猩红", "scarlet"),
    "有毒": ("有毒", "毒", "poison"),
    "毒": ("毒", "poison"),
    "泥泞": ("泥泞", "muddy"),
    "被腐败侵蚀的": ("腐败", "scarlet rot"),
}


def _location_title_words(value: str) -> tuple[str, ...]:
    words = re.findall(r"[a-z0-9]+|[\u3400-\u9fff]+", value.casefold())
    return tuple(sorted(word for word in words if word not in {"of", "the"}))


def _has_place_qualifier(repository: Any, parents: Sequence[Mapping[str, Any]], qualifier: str) -> bool:
    """Require an attributed location description for this exact parent feature."""
    find = getattr(repository, "search_chunks_fts", None)
    descriptors = _PLACE_QUALIFIER_TERMS.get(qualifier)
    if not callable(find) or not descriptors or len(parents) != 1:
        return False
    parent = parents[0]
    eid = parent.get("entity_id")
    build = getattr(repository, "build_id", None)
    words = _location_title_words(str(parent.get("name_en") or ""))
    if not build or not eid or len(words) < 2 or not all(word.isascii() for word in words):
        return False
    query = " AND ".join(f'"{word}"' for word in words)
    for chunk in find(query, limit=48):
        if (chunk.get("content_type") != "location" or chunk.get("build_id") != build
                or chunk.get("entity_ids") not in ([eid], (eid,)) or chunk.get("evidence_kind") != "original_text"
                or chunk.get("evidence_strength") != "direct" or not chunk.get("evidence_id")
                or chunk.get("withdrawn") or chunk.get("revoked") or chunk.get("reviewed") is False
                or _location_title_words(str(chunk.get("title") or "")) != words):
            continue
        text = str(chunk.get("text") or "").casefold()
        if not re.search(r"没有|无|不|并非|免疫|消除|解除|抵抗|\b(?:no|not|never|without|immune|cures?)\b", text):
            if any(term in text for term in descriptors):
                return True
    return False


def directional_place_lookup(plan: Any, repository: Any) -> tuple[str, str] | None:
    """Resolve a directional place using a container or a corroborated landmark."""
    enrichments = getattr(repository, "enrichments_for_entity", None)
    if not callable(enrichments):
        return None
    region = plan.mention_matches[0] if plan.mention_matches else None
    names_match = region is not None and region["span"][0] == 0
    end = region["span"][1] if names_match else 2
    regional = _PLACE_SIDE.fullmatch(plan.normalized_query[end:].strip())
    # A partial mention can end inside a terrain word. Parse the full
    # description before treating that mention as a region constraint.
    direction = regional or _PLACE_SIDE.fullmatch(plan.normalized_query)
    if direction is None:
        return None
    if regional and names_match:
        region_ids = region["entity_ids"]
    elif regional:
        # The mention resolver intentionally skips short names in prose.
        # Here the directional tail is already recognized, so verify the
        # leading short name against exact aliases before reading geography.
        aliases = getattr(repository, "find_alias_matches", None)
        region_ids = tuple(dict.fromkeys(row["entity_id"] for row in aliases(
            plan.normalized_query[:end], limit=50))) if callable(aliases) else ()
    else:
        region_ids = ()
    if not region_ids:
        direction = _PLACE_SIDE.fullmatch(plan.normalized_query)
        if direction is None:
            return None

    def geography(eid):
        return (link for section in enrichments(eid) if section.get("kind") == "geography"
                for link in (section.get("data") or {}).get("links", ()))

    if region_ids:
        child_ids = {link["entity_id"] for eid in region_ids for link in geography(eid)
                     if link.get("relation") == "contains" and link.get("entity_id")}
        children = tuple({**row, "entity_id": eid}
                         for eid, row in repository.get_entities_many(sorted(child_ids)).items())
    else:
        read = getattr(repository, "iter_catalog_entities", None)
        if not callable(read):
            return None
        children = tuple(row for row in read() if row.get("entity_type") == "location")
    terrains = next(group for group in _TERRAIN if direction["terrain"] in group)
    title_side = re.compile(rf"[（(]?(?P<direction>{_DIRECTION})(?:岸|侧|边|面|端|方)[）)]?$")
    matched = []
    allowed = plan.request.allowed_entity_ids
    for child in children:
        eid = child.get("entity_id")
        if not eid or (allowed is not None and eid not in allowed):
            continue
        name = child.get("name_zh") or ""
        if child.get("entity_type") != "location" or not content_scope_allows(child.get("is_dlc"), plan.content_scope):
            continue
        side = title_side.search(name)
        if not side or side["direction"] != direction["direction"]:
            continue
        stem = name[:side.start()]
        if not any(stem.endswith(value) for value in terrains):
            continue
        qualifier = direction["qualifier"]
        recognized = not qualifier or any(stem == qualifier + terrain for terrain in terrains)
        if not recognized and qualifier in _PLACE_QUALIFIER_TERMS:
            # A parent feature may share the official name stem even when
            # the directional site belongs directly to the larger region.
            parents = [peer for peer in children if peer.get("name_zh") == stem
                       and peer.get("entity_type") == "location" and peer.get("is_dlc") == child.get("is_dlc")]
            recognized = _has_place_qualifier(repository, parents, qualifier)
        if recognized:
            matched.append((eid, name))
    return matched[0] if len(matched) == 1 else None


def hydration_failures(repository: Any, hydration: Any, candidates: Sequence[Any]) -> dict[str, str]:
    """Report unavailable evidence separately from candidates dropped by admission."""
    failed = {eid: reason for eid, reason in hydration.rejected.items()
              if reason in {"unknown_entity", "missing_required_relation_evidence"}}
    candidates_to_check = {
        item.entity_id: set(item.evidence_ids) - hydration.evidence_rows_by_id.keys()
        for item in candidates if item.entity_id in hydration.rejected
    }
    unverified = set().union(*candidates_to_check.values())
    if unverified:
        read = getattr(repository, "get_evidence_many", None)
        available = read(sorted(unverified)) if callable(read) else {
            eid: row for eid in unverified if (row := repository.get_evidence(eid)) is not None
        }
        for entity_id, ids in candidates_to_check.items():
            if ids - available.keys():
                failed.setdefault(entity_id, "missing_referenced_evidence")
    return failed


def evidence_supports_entity(row: Mapping[str, Any], entity_id: str) -> bool:
    raw_type = str(row.get("evidence_type") or "")
    if raw_type == "chunk":
        return entity_id in {str(value) for value in row.get("entity_ids") or ()}
    if raw_type in {"relation", "relationship"}:
        return entity_id in {
            str(row.get("source_entity_id") or ""),
            str(row.get("target_entity_id") or ""),
        }
    return str(row.get("entity_id") or "") == entity_id


def live_member_evidence(repository: Any, row: Mapping[str, Any], key: str, owner: str) -> bool:
    """Keep an unredacted proof on the member and lookup key that supplied it."""
    if not evidence_supports_entity(row, owner) or not current_record(repository, row, owner):
        return False
    kind = row.get("evidence_type")
    if kind == "chunk":
        return key in (row.get("evidence_id"), row.get("chunk_id"))
    field = {"fact": "fact_id", "stat": "stat_id", "acquisition": "acquisition_id",
             "relation": "relationship_id", "relationship": "relationship_id"}.get(kind)
    payload = row.get("payload")
    if isinstance(payload, Mapping) and not current_record(repository, payload, owner):
        return False
    return row.get("evidence_id", key) == key and (not field or row.get(field, key) == key)


@lru_cache(maxsize=2048)
def _normalized_passage(text: str) -> str:
    return description_text(text)


def _description_texts(
    candidate: Any, rows: Mapping[str, Mapping[str, Any]], entity=None, *,
    include_dialogue: bool = True, descriptions_only: bool = False, preserve_english: bool = False,
) -> tuple[str, ...]:
    texts = []
    names = {unicodedata.normalize('NFKC', str((entity or {}).get(key) or '')).casefold() for key in ('name_zh', 'name_en')} - {''}
    for evidence_id in candidate.evidence_ids:
        row = rows.get(evidence_id, {})
        if row.get('evidence_type') != 'chunk' or not evidence_supports_entity(row, candidate.entity_id):
            continue
        if row.get('content_type') not in {None, 'item_description', 'dialogue', 'world_text', 'location'}:
            continue
        if descriptions_only and row.get('content_type') != 'item_description':
            continue
        if not include_dialogue and row.get('content_type') == 'dialogue':
            continue
        text = unicodedata.normalize('NFKC', str(row.get('text') or '')).casefold()
        if row.get('content_type') == 'item_description' and names:
            title = unicodedata.normalize('NFKC', str(row.get('title') or '')).casefold()
            own_description = unicodedata.normalize('NFKC', str((entity or {}).get('description') or '')).casefold()
            if title not in names and not (own_description and own_description in text):
                continue
        # Effect normalization rewrites English phrases into Chinese. English
        # guide clues and their numeric qualifiers need the original wording.
        if not preserve_english:
            text = _normalized_passage(text) if len(text) <= 2048 else description_text(text)
        texts.append(text)
    return tuple(texts)


def prepare_guide_query(plan: Any) -> GuideQuery:
    query = unicodedata.normalize("NFKC", getattr(plan, "original_query", "")).casefold()
    return GuideQuery.prepare(query, plan.diagnostics.get("guide_english_clues") or ())


def description_has_subject_support(
    plan: Any, candidate: Any, rows: Mapping[str, Mapping[str, Any]], *, entity=None,
    guide_query: GuideQuery | None = None,
) -> bool:
    """A category-only overlap cannot establish an unknown described object.

    This is a conservative admission check for heuristic description routes;
    explicitly resolved names and ordinary semantic detail routes keep their
    existing contracts. A leading semantic match can be a full paraphrase.
    """
    if getattr(plan, "diagnostics", {}).get("guide_description"):
        target = plan.diagnostics.get("guide_target")
        if (not target and not plan.diagnostics.get("guide_contextual_mention")
                and (candidate.entity_id in plan.entity_anchor_ids or candidate.entity_id in plan.identity_anchor_ids)):
            return True
        subject = guide_query or prepare_guide_query(plan)
        clues = plan.diagnostics.get("guide_english_clues")
        supported_texts = subject.level_evidence(
            _description_texts(candidate, rows, entity, preserve_english=bool(clues or target)),
        )
        if target:
            owner = guide_owner(subject.query)
            if owner is not None and owner.kind == target["kind"]:
                return any(owner.matches(text) for text in supported_texts)
            supported_texts = tuple(text for text in supported_texts if has_guide_terms(text, target["required"]))
            if target["kind"] == "class":
                return any(subject.requirements.matches(text) for text in supported_texts)
        if clues:
            return any(supports_english(clues, text, requirements=subject.requirements, forms=subject.forms)
                       for text in supported_texts)
        channels = candidate.diagnostics.get("channel_diagnostics", {})
        semantic = channels.get("vector", ())
        vectors = (semantic,) if isinstance(semantic, Mapping) else semantic
        similarity = max((float(v["vector_score"]) for v in vectors if v.get("vector_score") is not None),
                         default=None)
        clues = plan.diagnostics.get("description_match_terms", ())
        return any(supports_chinese(clues, text, semantic=similarity, query=subject.query,
                                    requirements=subject.requirements, concepts=subject.concepts)
                   for text in supported_texts)
    terms = getattr(plan, "diagnostics", {}).get("description_subject_terms", ())
    matched = set()
    required = min(2, len(terms))
    supported_texts = _description_texts(candidate, rows, entity)
    purpose_query = description_text(str(getattr(plan, 'request', None).query if getattr(plan, 'request', None) else plan.normalized_query))
    # An item that mentions a destination or ailment does not necessarily
    # transport the player or cure it. Require the action in its own prose.
    actions = (
        (r'(?:返回|回到|传送).{0,16}赐福', r'(?<!不能)(?<!无法)(?:返回|回到|传送到|传送至)[^。\n，,、；;]{0,24}赐福'),
        (r'增加记忆空格', r'增加.{0,6}记忆空格'),
        (r'拟态成.{0,12}物体', r'拟态成|化为.{0,12}物体|变成.{0,12}物体'),
    )
    owned = _description_texts(candidate, rows, entity, include_dialogue=False, descriptions_only=True)
    explicit_effects = requested_effects(purpose_query)
    if explicit_effects and not supports_effects(purpose_query, owned):
        return False
    element = requested_attack_boost(purpose_query)
    if element:
        boost = rf'(?:提升|提高|增加|强化)[^。！？；;\n]{{0,22}}{element}(?:属性)?攻击力'
        facts = tuple(
            str((structured_fact_for_evidence(row) or {}).get("evidence") or "")
            for evidence_id in candidate.evidence_ids
            if (row := rows.get(evidence_id, {})).get("fact_type") == "theme_tag"
            and evidence_supports_entity(row, candidate.entity_id)
        )
        if not any(re.search(r'(?<!无法)(?<!不能)(?<!不会)(?<!不)' + boost, text) for text in (*owned, *facts)):
            return False
    damage = re.search(r'(?:造成|产生|施加|给予)(火|雷|魔力|圣|物理)(?:属性)?伤害',purpose_query)
    if damage:
        element = re.escape(damage[1])
        english = {'火':'fire','雷':'lightning','魔力':'magic','圣':'holy','物理':'physical'}[damage[1]]
        effect = rf'(?:造成|产生|施加|给予)[^。;；\n]{{0,24}}{element}(?:属性)?伤害|(?:deal|inflict|cause)\w*.{{0,24}}{english} damage'
        if not any(not re.search(r'无法|不能|不会|不造成|不产生|提升|提高|增加|强化|boost|increase',text[max(0,m.start()-12):m.start()])
                   for text in owned for m in re.finditer(effect,text)):
            return False
    for wanted, support in actions:
        if re.search(wanted, purpose_query) and not any(re.search(support, text) for text in owned):
            return False
    if not terms or str(getattr(plan, "intent_name", "")) != "entity_detail":
        return True
    for text in supported_texts:
        matched.update(term for term in terms if term in text)
    # A requested summon must identify the summoned subject, rather than
    # borrowing unrelated shared conditions such as "血量全满" from a talisman.
    query = str(getattr(plan, "normalized_query", ""))
    for match in re.finditer(r"召唤([^的，,。；;!?！？]{2,16})", query):
        subject = match[1]
        tokens = [subject[i:i+2] for i in range(len(subject)-1)]
        if not any(token in text for text in supported_texts for token in tokens):
            return False
    for match in re.finditer(r'(?:抵抗|释放)([^的，,。；;!?！？ ]{2,12})', query):
        subject = match[1]
        if not any(subject[i:i+2] in text for i in range(len(subject)-1) for text in supported_texts):
            return False
    # Reducing the cost of blocking is the opposite role from attacking an
    # enemy who blocks. Shared "防御/精力" terms cannot establish that effect.
    if (
        "增加防御敌人精力消耗" not in explicit_effects
        and re.search(r'(?:举盾|持盾|格挡|挡住|盾挡|防御).{0,24}(?:精力|体力|消耗)', query)
    ):
        intros = ('\n\n'.join(text.split('\n\n')[:2]) for text in supported_texts)
        if any(re.search(r'对(?:于)?防御(?:的)?敌人|当敌人防御.{0,12}增加.{0,8}精力|attacks? against (?:enemies|blockers)', text) for text in intros):
            return False
    # Literal overlap cannot be mandatory for a paraphrase: the semantic
    # channel may find owned prose using completely different words, provided
    # the semantic similarity clears the noise floor when score metadata exists.
    channels = getattr(candidate, 'diagnostics', {}).get('channel_diagnostics', {})
    vectors = channels.get('vector', ()) if isinstance(channels, Mapping) else ()
    if isinstance(vectors, Mapping):
        vectors = (vectors,)
    semantic_leader = any(
        0 < int(record.get('vector_rank', 10000)) <= 5
        and (record.get('vector_score') is None or float(record['vector_score']) >= 0.56)
        for record in vectors
    )
    subject_characters = {c for term in terms for c in term if '\u3400' <= c <= '\u9fff'} - set('让从远处来到身边前后之时但自一这种某个可以能会是的有关于并且与及不没无对用上中下把所被成和地得了着过')
    shared_characters = {c for c in subject_characters if any(c in text for text in supported_texts)}
    relation_supported = bool(explicit_effects) or description_relation_matches(plan, candidate, rows, entity=entity) > 0
    return len(matched) >= required or bool(supported_texts and (semantic_leader or (shared_characters and relation_supported)))


def description_matches(plan: Any, candidate: Any, rows: Mapping[str, Mapping[str, Any]], *, entity=None) -> int:
    """Count distinct query terms in validated, entity-owned prose only."""
    terms = getattr(plan, "diagnostics", {}).get("description_match_terms", ())
    if not terms:
        return 0
    english = bool(plan.diagnostics.get("guide_english_clues"))
    texts = _description_texts(candidate, rows, entity, preserve_english=english)
    if english:
        return max((len(english_hits(terms, text)) for text in texts), default=0)
    return sum(any(term in text for text in texts) for term in terms)


def description_coverage_scores(
    plan: Any, candidates: Sequence[Any], rows: Mapping[str, Mapping[str, Any]], *, entities: Mapping[str, Any],
) -> dict[str, float]:
    """Rank distinctive clues within owned passages, without pooling prose.

    Query bigrams keep phrase evidence stronger than individual characters.
    The character contribution covers Chinese word-boundary changes
    such as an adjective between a colour and the described object. Repeated
    configurations do not make a clue artificially common. Dialogue remains
    available, with less weight than a description of the object itself.
    """
    terms = tuple(getattr(plan, 'diagnostics', {}).get('description_match_terms', ()))
    if not terms:
        return {}
    features = dict.fromkeys(terms, 1.0)
    stop = set('的了着过是为有能会可让从到于以而与及在对用把将被给这那一个种些们自身后时下上中来去不没无其所和地得更还很也就都再要吗呢啊吧')
    for term in terms:
        for character in term:
            if '\u3400' <= character <= '\u9fff' and character not in stop:
                features.setdefault(character, 1.0)
    passages = {}

    english = bool(plan.diagnostics.get("guide_english_clues"))

    def hits(text: str) -> frozenset[str]:
        if english:
            return english_hits(terms, text)
        return frozenset(term for term in features if term in text)

    for candidate in candidates:
        entity = entities.get(candidate.entity_id)
        direct = set(_description_texts(candidate, rows, entity, include_dialogue=False, preserve_english=english))
        all_texts = set(_description_texts(candidate, rows, entity, preserve_english=english))
        passages[candidate.entity_id] = tuple(
            (hits(text), 1.0 if text in direct else 0.25)
            for text in all_texts
        )
    documents = {frozenset(term for matched, _ in texts for term in matched) for texts in passages.values()}
    weights = {
        term: weight * math.log(1 + len(documents) / (1 + sum(term in doc for doc in documents)))
        for term, weight in features.items()
    }
    scores = {
        entity_id: max((factor * sum(weights[term] for term in sorted(matched)) for matched, factor in texts), default=0.0)
        for entity_id, texts in passages.items()
    }
    maximum = max(scores.values(), default=0.0) or 1.0
    return {entity_id: score / maximum for entity_id, score in scores.items()}


def description_relation_matches(plan: Any, candidate: Any, rows: Mapping[str, Mapping[str, Any]], *, entity=None) -> int:
    """Reward an explicitly requested effect relation in owned introductory prose."""
    query = description_text(str(getattr(plan, 'request', None).query if getattr(plan, 'request', None) else plan.normalized_query))
    texts = tuple('\n\n'.join(text.split('\n\n')[:2]) for text in _description_texts(candidate, rows, entity))
    relations = (
        (r'武器.{0,8}(?:附|缠绕)|附魔', r'武器.{0,8}(?:附|缠绕)|附魔'),
        (r'抵抗|减轻受到|防御|减伤', r'减轻|减伤|抵抗|防御|防护'),
        (r'翻滚.{0,6}(?:后|之后).*(?:攻击|威力|伤害)', r'(?:翻滚|后跃).{0,20}(?:攻击|威力|伤害)'),
        (r'恢复专注值', r'恢复专注值'),
        (r'恢复血量', r'恢复血量'),
        (r'提升精力恢复速度', r'提升精力恢复速度'),
        (r'增加防御敌人精力消耗', r'增加防御敌人精力消耗|当敌人防御.{0,12}增加.{0,8}精力|对(?:于)?防御(?:的)?敌人'),
        (r'拟态成', r'拟态成'),
        (r'抛出|扔出|投掷', r'投掷|射向|抛出|扔出'),
        (r'(?:看见|看到|显示|显现).{0,24}记号', r'(?:看见|看到|显示|显现).{0,24}记号'),
        (r'(?:举盾|持盾|格挡|挡住|盾挡|防御).{0,24}(?:精力|体力|消耗)',
         r'防御强度|防御(?:时|中).{0,12}(?:精力|体力)|guarding ability|guard stamina'),
        (r'(?:响应|回应|接受|收到).{0,12}(?:请求|求救|召唤)',
         r'(?:收到|响应|回应|接受)[\s\S]{0,40}(?:请求|求救|召唤)[\s\S]{0,24}(?:回应|接受)|respond.{0,30}(?:summon|request)'),
        (r'(?:打倒|击败)敌人.{0,16}卢恩.{0,8}(?:变多|增加)|(?:增加|提高).{0,16}(?:打倒|击败)敌人.{0,12}卢恩',
         r'(?:增加|提高)[\s\S]{0,16}(?:打倒|击败)敌人[\s\S]{0,12}卢恩|(?:increase|boost).{0,40}runes.{0,40}(?:defeat|enem)'),
        (r'(?:提升|提高|增强|强化|增伤)[^，,。；;\n]{0,12}(?:伤害|威力|攻击力)',
         r'(?:提升|提高|增强|强化)[^，,。；;\n]{0,12}(?:威力|伤害|攻击力)|(?:raises?|boosts?|enhances?).{0,24}(?:potency|damage|attack)'),
    )
    if re.search(r'武器.{0,8}(?:附|缠绕)|附魔', query) and re.search(r'火|焰', query):
        texts = tuple(text for text in texts if re.search(r'火|焰', text))
    return sum(bool(re.search(wanted, query)) and any(re.search(support, text) for text in texts)
               for wanted, support in relations)


def description_purpose_adjustment(plan: Any, candidate: Any, rows: Mapping[str, Mapping[str, Any]], *, entity=None) -> float:
    """Distinguish an actual tool from instructions about a tool, without hiding either."""
    query = str(getattr(plan, 'normalized_query', ''))
    instruction = str((entity or {}).get('subcategory') or '').startswith('items.documents.instructions')
    if not instruction or not _description_texts(candidate, rows, entity, include_dialogue=False):
        return 0.0
    if re.search(r'怎么用|怎么使用|如何使用|使用方法|使用规则|联机规则|联机机制|操作说明|说明书', query):
        return 0.12
    if re.search(r'道具|物品|戒指|护符|能|可以|用于|用来|求救|请求|求助', query):
        return -0.12
    return 0.0


def description_clause_hits(clauses: Sequence[Sequence[Mapping[str, Any]]], candidate: Any,
                            rows: Mapping[str, Mapping[str, Any]], *, entity=None) -> frozenset[int]:
    """Positive purpose requirements need owned evidence; missing prose is unknown."""
    combat = any(atom.get("effect") in COMBAT_PATTERNS for clause in clauses for atom in clause)
    texts = _description_texts(candidate, rows, entity, include_dialogue=False, descriptions_only=combat)
    primary = (entity or {}).get("description")
    primary = description_text(primary.casefold()) if primary and combat else ""
    texts = tuple(re.sub(r'(不会|不能|无法|没有|不)?恢复(?:全部|所有)?(血量|生命值|生命)(?:、|和|与|及)(专注值|专注)',
                         lambda m: (m[1] or '')+'恢复'+m[2]+'，'+(m[1] or '')+'恢复'+m[3],
                         expand_shared_recovery(text)) for text in texts)
    def satisfies(clause):
        effects = [atom["effect"] for atom in clause if atom["kind"] == "effect"]
        if not effects:
            return True
        if primary and not supports_effect_group(
            primary, [key for key in effects if key in COMBAT_PATTERNS], RECOVERY_SOURCE_PATTERNS,
        ):
            return False
        return any(supports_effect_group(text, effects, RECOVERY_SOURCE_PATTERNS) for text in texts)
    return frozenset(i for i, clause in enumerate(clauses) if satisfies(clause))


def _name_match_records(candidate: Any) -> tuple[Mapping[str, Any], ...]:
    channels = candidate.diagnostics.get("channel_diagnostics", {})
    records = channels.get("exact", ()) if isinstance(channels, Mapping) else ()
    if isinstance(records, Mapping):
        records = (records,)
    if not isinstance(records, (tuple, list)):
        return ()
    return tuple(record for record in records if isinstance(record, Mapping))


def is_fuzzy_name_match(candidate: Any) -> bool:
    records = _name_match_records(candidate)
    return bool(records) and all(record.get("hit_channel") == "fuzzy" for record in records)


def is_credible_name_correction(candidate: Any, config: Any) -> bool:
    """Only bounded, complete alias-typo matches can be name suggestions."""
    if config is None or not config.enabled or not is_fuzzy_name_match(candidate):
        return False
    for record in _name_match_records(candidate):
        distance, similarity = record.get("edit_distance"), record.get("similarity")
        if (type(distance) is int and 1 <= distance <= config.max_edit_distance
                and type(similarity) in (int, float) and math.isfinite(similarity)
                and config.min_similarity <= similarity <= 1
                and record.get("fuzzy_candidate_truncated") is False):
            return True
    return False


def structured_fact_for_evidence(row: Mapping[str, Any]) -> dict[str, Any] | None:
    """Project structured rows so answer Bundles cannot lose their facts."""

    raw_type = str(row.get("evidence_type") or "")
    payload = row.get("payload")
    if isinstance(payload, Mapping):
        fact = dict(payload)
        if raw_type == "acquisition" and (field := disputed_acquisition_field({**row, **fact})):
            fact.pop(field, None)
            fact.pop(field + "_zh", None)
        return fact
    keys_by_type = {
        "fact": (
            "fact_id",
            "fact_type",
            "theme",
            "subtype",
            "relation",
            "basis",
            "evidence",
            "include_in_build",
        ),
        "acquisition": (
            "acquisition_id",
            "region",
            "location",
            "acquisition_type",
            "source_entity_id",
            "requirements",
            "prerequisites",
            "earliest_stage",
            "is_repeatable",
        ),
        "stat": (
            "stat_id",
            "game_version",
            "context",
            "damage_types",
            "requirements",
            "scaling",
            "weight",
            "fp_cost",
            "stamina_cost",
            "status_buildup",
            "upgrade_level",
            "affinity",
        ),
        "relation": (
            "relationship_id",
            "source_entity_id",
            "target_entity_id",
            "relationship_type",
            "relationship_category",
            "directionality",
            "confidence",
            "certainty",
            "assertion_type",
            "inference_note",
            "event_name",
            "evidence",
        ),
    }
    value = {
        key: row[key]
        for key in keys_by_type.get(raw_type, ())
        if row.get(key) is not None
    }
    if raw_type == "acquisition" and (field := disputed_acquisition_field(row)):
        value.pop(field, None)
    return value or None


def local_place_sources(repository: Any, group: Any, entity: Mapping[str, Any] | None) -> list[dict[str, str]]:
    """Credit a game-ID verified place title. A title supplies no descriptive passage."""
    manifest = getattr(repository, "manifest", None)
    if (group.entity_type != "location" or not entity or getattr(repository, "public_only", None) is not False
            or getattr(repository, "_closed", False) or not isinstance(manifest, Mapping)
            or not entity.get("build_id") or entity["build_id"] != getattr(repository, "build_id", None)
            or manifest.get("active_build_id") != entity["build_id"]
            or manifest.get("build_id", entity["build_id"]) != entity["build_id"]
            or entity.get("entity_id") != group.entity_id or entity.get("entity_type") != "location"
            or entity.get("verification_status") != "verified_by_game_id" or not entity.get("game_id")
            or group.display_name not in (entity.get("name_zh"), entity.get("name_en"))):
        return []
    result = []
    for ref in entity.get("source_refs") or ():
        if (not isinstance(ref, Mapping) or ref.get("kind") != "fact"
                or ref.get("source_id") not in ("local_game_zh_text", "local_game_en_text")
                or not isinstance(ref.get("revision"), str) or not ref["revision"].strip()
                or any(row.get("withdrawn", False) is not False or row.get("revoked", False) is not False
                       or row.get("availability", "available") != "available"
                       or "uses" in row and (not isinstance(row["uses"], (tuple, list)) or "local" not in row["uses"])
                       for row in (manifest, entity, ref))):
            continue
        source = {key: ref[key] for key in ("source_id", "kind", "revision")}
        if source not in result:
            result.append(source)
    return result


def quest_source_refs(candidate: Any) -> tuple[dict[str, Any], ...]:
    """Extract only path-free quest source labels from fused diagnostics."""

    values: list[Any] = []
    diagnostics = getattr(candidate, "diagnostics", {})
    channel_diagnostics = (
        diagnostics.get("channel_diagnostics", {})
        if isinstance(diagnostics, Mapping)
        else {}
    )
    if isinstance(channel_diagnostics, Mapping):
        structured = channel_diagnostics.get("structured", ())
        values.extend(structured if isinstance(structured, list) else [structured])
    if isinstance(diagnostics, Mapping) and diagnostics.get("quest_projection"):
        values.append(diagnostics)
    result: dict[str, dict[str, Any]] = {}
    for item in values:
        if not isinstance(item, Mapping) or not item.get("quest_projection"):
            continue
        for source_ref in item.get("quest_source_refs") or ():
            if not isinstance(source_ref, Mapping) or not available_record(source_ref):
                continue
            source_id = str(source_ref.get("source_id") or "")
            if not source_id:
                continue
            safe_ref = {
                "source_id": source_id,
                "revision": str(source_ref.get("revision") or ""),
                "kind": str(source_ref.get("kind") or "fact"),
            }
            key = json.dumps(safe_ref, ensure_ascii=False, sort_keys=True)
            result[key] = safe_ref
    return tuple(result[key] for key in sorted(result))


def public_relation(
    relation: Mapping[str, Any],
    *,
    source_ref_projector: Callable[[Any], dict[str, Any]] = public_source_ref,
) -> dict[str, Any]:
    value = dict(relation)
    value["source_refs"] = [
        source_ref_projector(item) for item in relation.get("source_refs", [])
    ]
    value["evidence"] = [
        {
            key: item[key]
            for key in ("document_id", "source_record_ids", "source_url")
            if key in item and item[key] is not None
        }
        for item in relation.get("evidence", [])
        if isinstance(item, Mapping)
    ]
    return value


def public_detail_row(
    row: Mapping[str, Any],
    *,
    drop: tuple[str, ...] = (),
    source_ref_projector: Callable[[Any], dict[str, Any]] = public_source_ref,
) -> dict[str, Any]:
    """Remove local-only provenance fields from public detail payloads."""

    value = {
        key: item
        for key, item in row.items()
        if key != "build_id" and key not in drop
    }
    if "source_refs" in value:
        value["source_refs"] = [
            source_ref_projector(item)
            for item in value.get("source_refs", [])
            if isinstance(item, Mapping)
        ]
    return value


def projection_evidence_map(
    repository: Any,
    evidence_ids: tuple[str, ...],
    *,
    hydration: Any | None,
    reuse_hydrated_evidence: bool,
) -> tuple[dict[str, Mapping[str, Any]], dict[str, Any]]:
    """Resolve projection rows, reusing only this request's hydration map."""

    requested = tuple(dict.fromkeys(str(value) for value in evidence_ids if str(value)))
    evidence_map: dict[str, Mapping[str, Any]] = {}
    reused_ids: set[str] = set()
    if hydration is not None and reuse_hydrated_evidence:
        hydrated_rows = getattr(hydration, "evidence_rows_by_id", {})
        if isinstance(hydrated_rows, Mapping):
            for evidence_id in requested:
                row = hydrated_rows.get(evidence_id)
                if isinstance(row, Mapping):
                    evidence_map[evidence_id] = row
                    reused_ids.add(evidence_id)

    repository_ids = tuple(value for value in requested if value not in reused_ids)
    repository_batch_calls = 0
    repository_single_calls = 0
    if repository_ids:
        get_many = getattr(repository, "get_evidence_many", None)
        if callable(get_many):
            loaded = get_many(repository_ids)
            repository_batch_calls = 1
            if isinstance(loaded, Mapping):
                evidence_map.update(
                    {
                        str(key): value
                        for key, value in loaded.items()
                        if isinstance(value, Mapping)
                    }
                )
        else:
            get_one = getattr(repository, "get_evidence", None)
            if callable(get_one):
                for evidence_id in repository_ids:
                    value = get_one(evidence_id)
                    repository_single_calls += 1
                    if isinstance(value, Mapping):
                        evidence_map[evidence_id] = value

    return evidence_map, {
        "requested_count": len(requested),
        "reused_count": len(reused_ids),
        "repository_read_count": len(repository_ids),
        "repository_batch_calls": repository_batch_calls,
        "repository_single_calls": repository_single_calls,
        "missing_count": sum(value not in evidence_map for value in requested),
        "reuse_enabled": bool(hydration is not None and reuse_hydrated_evidence),
    }
