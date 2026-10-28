"""Search projection data helpers; no ranking, pagination or service lifecycle."""

from __future__ import annotations

from collections.abc import Callable, Mapping, Sequence
import json
import math
import re
from typing import Any
import unicodedata

from elden_rag.retrieval.query import description_text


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


def _description_texts(candidate: Any, rows: Mapping[str, Mapping[str, Any]], entity=None, *, include_dialogue: bool = True, descriptions_only: bool = False) -> tuple[str, ...]:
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
        texts.append(description_text(text))
    return tuple(texts)


def description_has_subject_support(plan: Any, candidate: Any, rows: Mapping[str, Mapping[str, Any]], *, entity=None) -> bool:
    """A category-only overlap cannot establish an unknown described object.

    This is a conservative admission check for heuristic description routes;
    explicitly resolved names and ordinary semantic detail routes keep their
    existing contracts. A leading semantic match can be a full paraphrase.
    """
    terms = getattr(plan, "diagnostics", {}).get("description_subject_terms", ())
    matched = set()
    required = min(2, len(terms))
    supported_texts = _description_texts(candidate, rows, entity)
    purpose_query = description_text(str(getattr(plan, 'request', None).query if getattr(plan, 'request', None) else plan.normalized_query))
    # An item that mentions a destination or ailment does not necessarily
    # transport the player or cure it. Require the action in its own prose.
    actions = (
        (r'(?:返回|回到|传送).{0,16}赐福', r'(?<!不能)(?<!无法)(?:返回|回到|传送到|传送至)[^。\n，,、；;]{0,24}赐福'),
        (r'解除中毒', r'解除中毒'),
        (r'增加记忆空格', r'增加.{0,6}记忆空格'),
        (r'拟态成.{0,12}物体', r'拟态成|化为.{0,12}物体|变成.{0,12}物体'),
    )
    owned = _description_texts(candidate, rows, entity, include_dialogue=False, descriptions_only=True)
    fall_effect_supported = False
    damage = re.search(r'(?:造成|产生|施加|给予)(火|雷|魔力|圣|物理)(?:属性)?伤害',purpose_query)
    if damage:
        element = re.escape(damage[1])
        english = {'火':'fire','雷':'lightning','魔力':'magic','圣':'holy','物理':'physical'}[damage[1]]
        effect = rf'(?:造成|产生|施加|给予)[^。;；\n]{{0,24}}{element}(?:属性)?伤害|(?:deal|inflict|cause)\w*.{{0,24}}{english} damage'
        if not any(not re.search(r'无法|不能|不会|不造成|不产生|提升|提高|增加|强化|boost|increase',text[max(0,m.start()-12):m.start()])
                   for text in owned for m in re.finditer(effect,text)):
            return False
    if (re.search(r'落下|高处.{0,8}落|高空.{0,8}落', purpose_query)
            and re.search(r'减少|减轻|降低|免除|免疫|不受|防止|避免|死亡|救|保命',purpose_query)):
        fall_texts = tuple(text for text in owned if re.search(r'落下|落地|fall damage|high fall', text))
        # Damage immunity and protection from lethal falls are different
        # capabilities. A limitation in the question must not become a goal.
        prevent_death = r'(?:避免|防止|豁免|免于|免疫)[^。;；\n]{0,24}死亡|(?:不会|不再)[^，,。;；\n]{0,8}死亡'
        def positive_death_claim(text):
            return any(not re.search(r'无法|不能|不会|不(?:能)?可|不代表', text[max(0,m.start()-6):m.start()])
                       for m in re.finditer(prevent_death, text))
        wants_death_protection = positive_death_claim(purpose_query) or bool(re.search(r'死亡.{0,16}(?:救|保命)|(?:救命|保命)',purpose_query))
        if wants_death_protection:
            if not any(positive_death_claim(text) for text in fall_texts):
                return False
            if any(re.search(r'(?:无法|不能|不会|不(?:能)?可)(?:避免|防止|豁免).{0,32}死亡|does not prevent death', text, re.S) for text in fall_texts):
                return False
        elif not any(re.search(r'(?:不受(?:到)?|免(?:于|疫|除)|减少|减轻|降低).{0,20}(?:损伤|伤害)|(?:immune|immunity).{0,16}fall damage', text) for text in fall_texts):
            return False
        fall_effect_supported = True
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
    if re.search(r'(?:举盾|持盾|格挡|挡住|盾挡|防御).{0,24}(?:精力|体力|消耗)', query):
        intros = ('\n\n'.join(text.split('\n\n')[:2]) for text in supported_texts)
        if any(re.search(r'对(?:于)?防御(?:的)?敌人|attacks? against (?:enemies|blockers)', text) for text in intros):
            return False
    # Literal overlap cannot be mandatory for a paraphrase: the semantic
    # channel may find owned prose using completely different words.
    channels = getattr(candidate, 'diagnostics', {}).get('channel_diagnostics', {})
    vectors = channels.get('vector', ()) if isinstance(channels, Mapping) else ()
    if isinstance(vectors, Mapping):
        vectors = (vectors,)
    semantic_leader = any(0 < int(record.get('vector_rank', 10000)) <= 5 for record in vectors)
    subject_characters = {c for term in terms for c in term if '\u3400' <= c <= '\u9fff'} - set('让从远处来到身边前后之时但自一这种某个可以能会是的有关于并且与及不没无对用上中下把所被成和地得了着过')
    shared_characters = {c for c in subject_characters if any(c in text for text in supported_texts)}
    relation_supported = fall_effect_supported or description_relation_matches(plan, candidate, rows, entity=entity) > 0
    return len(matched) >= required or bool(supported_texts and (semantic_leader or (shared_characters and relation_supported)))


def description_matches(plan: Any, candidate: Any, rows: Mapping[str, Mapping[str, Any]], *, entity=None) -> int:
    """Count distinct query terms in validated, entity-owned prose only."""
    terms = getattr(plan, "diagnostics", {}).get("description_match_terms", ())
    if not terms:
        return 0
    texts = _description_texts(candidate, rows, entity)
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
    for candidate in candidates:
        entity = entities.get(candidate.entity_id)
        direct = set(_description_texts(candidate, rows, entity, include_dialogue=False))
        all_texts = set(_description_texts(candidate, rows, entity))
        passages[candidate.entity_id] = tuple(
            (frozenset(term for term in features if term in text), 1.0 if text in direct else 0.25)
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
        (r'拟态成', r'拟态成'),
        (r'抛出|扔出|投掷', r'投掷|射向|抛出|扔出'),
        (r'(?:看见|看到|显示|显现).{0,24}记号', r'(?:看见|看到|显示|显现).{0,24}记号'),
        (r'(?:举盾|持盾|格挡|挡住|盾挡|防御).{0,24}(?:精力|体力|消耗)',
         r'防御强度|防御(?:时|中).{0,12}(?:精力|体力)|guarding ability|guard stamina'),
        (r'(?:响应|回应|接受|收到).{0,12}(?:请求|求救|召唤)',
         r'(?:收到|响应|回应|接受)[\s\S]{0,40}(?:请求|求救|召唤)[\s\S]{0,24}(?:回应|接受)|respond.{0,30}(?:summon|request)'),
        (r'(?:打倒|击败)敌人.{0,16}卢恩.{0,8}(?:变多|增加)|(?:增加|提高).{0,16}(?:打倒|击败)敌人.{0,12}卢恩',
         r'(?:增加|提高)[\s\S]{0,16}(?:打倒|击败)敌人[\s\S]{0,12}卢恩|(?:increase|boost).{0,40}runes.{0,40}(?:defeat|enem)'),
    )
    if re.search(r'武器.{0,8}(?:附|缠绕)|附魔', query) and re.search(r'火|焰', query):
        texts = tuple(text for text in texts if re.search(r'火|焰', text))
    return sum(bool(re.search(wanted, query)) and any(re.search(support, text) for text in texts)
               for wanted, support in relations)


def description_purpose_adjustment(plan: Any, candidate: Any, rows: Mapping[str, Mapping[str, Any]], *, entity=None) -> float:
    """Distinguish an actual tool from instructions about a tool, without hiding either."""
    query = str(getattr(plan, 'normalized_query', ''))
    instruction = str((entity or {}).get('subcategory') or '').startswith('items.documents.instructions')
    supported = _description_texts(candidate, rows, entity, include_dialogue=False)
    if not supported:
        return 0.0
    if re.search(r'怎么用|怎么使用|如何使用|使用方法|使用规则|联机规则|联机机制|操作说明|说明书', query):
        return 0.12 if instruction else 0.0
    if re.search(r'道具|物品|戒指|护符|能|可以|用于|用来|求救|请求|求助', query):
        return -0.12 if instruction else 0.0
    return 0.0


def description_clause_hits(clauses: Sequence[Sequence[Mapping[str, Any]]], candidate: Any,
                            rows: Mapping[str, Mapping[str, Any]], *, entity=None) -> frozenset[int]:
    """Positive purpose requirements need owned evidence; missing prose is unknown."""
    patterns = {
        'hp': r'恢复(?:全部|所有|大量|少量|一定量的|部分)?(?:血量|生命值|生命|hp)|(?:restore|replenish)\w*.{0,16}(?:hp|health)',
        'fp': r'恢复(?:全部|所有|大量|少量|一定量的|部分)?(?:专注值|专注|fp)|(?:restore|replenish)\w*.{0,16}fp',
    }
    texts = _description_texts(candidate, rows, entity, include_dialogue=False)
    texts = tuple(re.sub(r'(不会|不能|无法|没有|不)?恢复(?:全部|所有)?(血量|生命值|生命)(?:、|和|与|及)(专注值|专注)',
                         lambda m: (m[1] or '')+'恢复'+m[2]+'，'+(m[1] or '')+'恢复'+m[3], text) for text in texts)
    def supports(text, effect):
        return any(not re.search(r'不|没有|无法|不能', re.split(r'[，,。;；\n]', text[max(0,m.start()-8):m.start()])[-1])
                   for m in re.finditer(patterns[effect], text))
    return frozenset(i for i, clause in enumerate(clauses)
                     if any(all(supports(text, atom['effect']) for atom in clause if atom['kind']=='effect')
                            for text in texts) or not any(atom['kind']=='effect' for atom in clause))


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

    payload = row.get("payload")
    if isinstance(payload, Mapping):
        return dict(payload)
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
    raw_type = str(row.get("evidence_type") or "")
    value = {
        key: row[key]
        for key in keys_by_type.get(raw_type, ())
        if row.get(key) is not None
    }
    return value or None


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
            if not isinstance(source_ref, Mapping):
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


def public_source_ref(value: Any) -> dict[str, Any]:
    if hasattr(value, "model_dump"):
        value = value.model_dump(mode="json")
    if not isinstance(value, Mapping):
        return {}
    allowed = ("source_id", "url", "revision", "record_ids")
    return {key: value[key] for key in allowed if key in value and value[key] is not None}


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
