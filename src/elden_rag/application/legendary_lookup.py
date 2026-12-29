"""Resolve positive questions about innate fire attack on base-game legendary armaments."""
from __future__ import annotations

from collections.abc import Callable, Mapping
from dataclasses import replace
import re
import sqlite3
from typing import Any

from elden_rag.application.described_lookup import bound_geography, local_original
from elden_rag.application.search_subjects import question_notice
from elden_rag.application.topic_collection_model import Chapter, Collection
from elden_rag.domain.equipment import FIELD_LABELS
from elden_rag.retrieval.base import SearchRequest, StructuredFilters
from elden_rag.retrieval.condition_labels import chip, target_chip
from elden_rag.retrieval.condition_targets import ConditionTarget, WEAPON_TARGETS, _CLASS_JOIN, condition_target
from elden_rag.retrieval.intent import QueryIntent
from elden_rag.retrieval.planner import QueryPlan
from elden_rag.retrieval.structured import StructuredRetriever
from elden_rag.storage import RepositoryVersionError
from elden_rag.storage.map_routes import _local_record, _local_source


LEGENDARY_ARMAMENT_RULE = "legendary_armament_base_fire"
_FIRE = StructuredFilters(theme="fire", relation="actual_fire_damage")
_DENIED = re.compile(r"(?:非|不(?:是|属于|算是?))\s*[「『“]?\s*传说中的武器")
_SWORDS = tuple(sorted({code for name, codes in WEAPON_TARGETS.items() if name.endswith("剑") for code in codes}))
_CLASS = "|".join(map(re.escape, ("武器", "剑类", "剑", *WEAPON_TARGETS)))
_NOUN = rf"(?:传奇|传说(?:中)?)的?((?:{_CLASS})(?:{_CLASS_JOIN}(?:{_CLASS}))*)"
_ASK = r"哪(?:[一几]?[件把种柄]|些)"
_ATTACK = r"(?:基础|普通)?攻击(?:确实|本身|真的)?(?:有|带有|附带|具有|自带)"
_INNATE = rf"(?:(?:{_ATTACK}|(?:本身|天生)?自带)(?:基础)?|(?:有|带有|具有)基础)"
_DAMAGE = rf"{_INNATE}火焰?(?:属性(?:伤害|攻击力?)?|伤害?|攻击力)"
_QUESTION = re.compile(
    rf"(?:请问,?)?(?:有?{_ASK})?"
    rf"(?:{_NOUN}(?:的|(?:[中里],?|,)(?:有?{_ASK})?)?{_DAMAGE}|{_DAMAGE}的{_NOUN})(?:有{_ASK})?[?。]?"
)


def _target(query: str) -> ConditionTarget | None:
    match = _QUESTION.fullmatch(query.replace(" ", ""))
    if not match:
        return None
    name = match[1] or match[2]
    if name in {"剑", "剑类"}:
        return ConditionTarget("剑类", ("weapon",), _SWORDS)
    if name != "武器" and name not in WEAPON_TARGETS:
        return ConditionTarget(issue="请分别查询不同类别的传说武器。")
    target = condition_target(name, filtered=True, disjunction=False)
    return target if target.entity_types == ("weapon",) else None


def _active(row: Any) -> bool:
    return isinstance(row, Mapping) and row.get("availability", "available") == "available" and _local_record(row)


def _revision(row: Mapping[str, Any], source: str) -> str | None:
    refs = row.get("source_refs")
    if not isinstance(refs, (list, tuple)) or not all(
        _local_source(ref) and ref.get("availability", "available") == "available" for ref in refs
    ):
        return None
    matching = [ref for ref in refs if ref["source_id"] == source]
    if len(matching) != 1 or not matching[0].get("game_version"):
        return None
    value = matching[0].get("revision")
    if isinstance(value, str) and re.fullmatch(r"(?:sha256:)?[0-9a-f]{64}", value):
        return value.removeprefix("sha256:")
    return None


def _bound(repo: Any, detail: Any) -> bool:
    if not bound_geography(repo, detail):
        return False
    manifest = detail.manifest
    options, baseline = manifest["options"], manifest["rag_baseline"]
    content = options.get("entry_content")
    if not all(_active(row) for row in (repo.manifest, manifest, options, baseline, content)):
        return False
    digests = (content.get("enrichments"), baseline["database_sha256"])
    return (content.get("version") == "entry-content-build-v1"
            and all(isinstance(d, str) and re.fullmatch(r"[0-9a-f]{64}", d) for d in digests)
            and all(isinstance(getattr(layer, "build_id", None), str) and layer.build_id.strip()
                    and layer.manifest.get("active_build_id", layer.build_id) == layer.build_id
                    for layer in (repo, detail)))


def _collection(repo: Any, detail: Any) -> frozenset[str] | None:
    # The editorial list is optional on other mounts and must agree with both active readers.
    from elden_rag.application.topic_legendaries import LEGENDARIES

    if not isinstance(LEGENDARIES, tuple):
        return None
    cards = [c for c in LEGENDARIES if isinstance(c, Collection) and c.slug == "legendary-armaments"]
    if len(cards) != 1:
        return None
    card, = cards
    if (type(card.target) is not int or card.target <= 0 or not isinstance(card.chapters, tuple)
            or not all(isinstance(c, Chapter) and isinstance(c.entries, tuple) and c.entries for c in card.chapters)):
        return None
    entries = [eid for chapter in card.chapters for eid in chapter.entries]
    if not all(isinstance(eid, str) and eid.strip() for eid in entries):
        return None
    pool = frozenset(entries)
    if len(entries) != len(pool) or len(pool) != card.target:
        return None
    members = repo.get_entities_many(pool)
    details = detail.get_entities_many(pool)
    if not isinstance(members, Mapping) or not isinstance(details, Mapping):
        return None
    for eid in pool:
        for rows, build in ((members, repo.build_id), (details, detail.build_id)):
            row = rows.get(eid)
            if not (_active(row) and row.get("entity_id") == eid and row.get("build_id") == build
                    and row.get("entity_type") == "weapon"
                    and type(row.get("is_dlc")) in (int, bool) and not row["is_dlc"]
                    and row.get("verification_status") == "verified_by_game_id"
                    and isinstance(row.get("description"), str) and "传说中的武器" in row["description"]
                    and not _DENIED.search(row["description"])):
                return None
        game_id = members[eid].get("game_id")
        revision = _revision(members[eid], "local_game_zh_text")
        if (not isinstance(game_id, str) or not game_id.strip() or game_id != details[eid].get("game_id")
                or members[eid]["description"] != details[eid]["description"]
                or not revision or revision != _revision(details[eid], "local_game_zh_text")):
            return None
    return pool


def _base_fire(eid: str, build: str, stats: Any) -> tuple[int, str] | None:
    if not isinstance(stats, (tuple, list)):
        return None
    base = [row for row in stats if isinstance(row, Mapping) and row.get("context") == "shared"
            and type(row.get("upgrade_level")) is int and row["upgrade_level"] == 0
            and "affinity" in row and row["affinity"] is None]
    if len(base) != 1:
        return None
    row, = base
    damage = row.get("damage_types")
    if (not _active(row) or row.get("entity_id") != eid or row.get("build_id") != build
            or not isinstance(damage, Mapping)):
        return None
    # Elemental damage is sparse. A missing key is never evidence of a positive attack.
    value = damage.get("fire", 0)
    revision = _revision(row, "local_regulation")
    if type(value) is not int or value < 0 or not revision:
        return None
    return value, revision


def _matches_tag(
    eid: str, build: str, facts: Any, projected: tuple[Mapping[str, Any], ...], value: int, revision: str,
) -> bool:
    if not isinstance(facts, (tuple, list)) or not isinstance(projected, tuple) or len(projected) != 1:
        return False
    tags = [row for row in facts if isinstance(row, Mapping) and row.get("fact_type") == "theme_tag"
            and row.get("include_in_build") and row.get("theme") == _FIRE.theme
            and row.get("relation") == _FIRE.relation]
    if len(tags) != 1:
        return False
    tag, = tags
    indexed, = projected
    payload = tag.get("payload")
    # The index can also match aliases or a subtype. Its actual citation must be the verified live tag.
    fields = ("entity_id", "theme", "subtype", "relation", "basis", "evidence")
    return bool(
        _active(tag) and tag.get("entity_id") == eid and tag.get("build_id") == build
        and type(tag["include_in_build"]) is int and tag["include_in_build"] == 1 and tag.get("subtype") == _FIRE.theme
        and tag.get("basis") == "structured_mechanism" and tag.get("evidence") == f"attackBaseFire={value}"
        and _active(indexed) and indexed.get("build_id", build) == build
        and all(indexed.get(k) == tag.get(k) for k in ("fact_id", "fact_type", "include_in_build", *fields))
        and _active(payload) and payload.get("include_in_build") is True
        and isinstance(tag.get("fact_id"), str) and tag["fact_id"].strip() and payload.get("tag_id") == tag["fact_id"]
        and all(payload.get(k) == tag[k] for k in fields)
        and revision == _revision(tag, "local_regulation") == _revision(payload, "local_regulation")
    )


def _verified_ids(
    scoped: SearchRequest, original_ids: frozenset[str] | None, structured: StructuredRetriever, detail: Any,
) -> frozenset[str] | None:
    repo = structured.repository
    if not all(callable(getattr(reader, name, None)) for reader, name in (
        (repo, "get_entities_many"), (detail, "get_entities_many"), (repo, "stats_for_entities"),
        (repo, "facts_for_entities"), (structured, "eligible_theme_entities"), (structured, "matching_theme_facts"),
    )):
        return None
    pool = _collection(repo, detail)
    if pool is None:
        return None
    for bound in (original_ids, scoped.allowed_entity_ids):
        if bound is not None:
            pool &= bound
    if not pool or scoped.content_scope == "dlc":
        return frozenset()
    ids = structured.eligible_theme_entities(replace(scoped, allowed_entity_ids=pool), _FIRE)
    if not isinstance(ids, frozenset) or not ids <= pool:
        return None
    # A missing tag on a positive base row is incomplete evidence, not an empty match.
    stats, facts = repo.stats_for_entities(pool), repo.facts_for_entities(ids)
    if not isinstance(stats, Mapping) or not isinstance(facts, Mapping):
        return None
    for eid in pool:
        base = _base_fire(eid, repo.build_id, stats.get(eid))
        if base is None or (base[0] > 0) != (eid in ids):
            return None
        if eid in ids:
            projected = structured.matching_theme_facts(scoped, eid)
            if not _matches_tag(eid, repo.build_id, facts.get(eid), projected, *base):
                return None
    return ids


def _unverified(plan: QueryPlan) -> QueryPlan:
    return question_notice(plan, "unsupported", message="当前资料或筛选范围无法同时核实传说武器和基础火攻击力。",
                           message_en="Cannot verify both legendary status and base fire attack in this scope.")


def _with_fire(filters: StructuredFilters) -> StructuredFilters | None:
    """Keep manual ranges for the existing configuration and numeric passes."""
    if (filters.theme not in (None, _FIRE.theme) or filters.subtype not in (None, _FIRE.theme)
            or filters.relation not in (None, _FIRE.relation)
            or filters.region or filters.location or filters.acquisition_type):
        return None
    bounded = filters.stat_min is not None or filters.stat_max is not None
    if (bounded and filters.stat_field not in FIELD_LABELS) or (not bounded and filters.stat_field is not None):
        return None
    return replace(filters, theme=_FIRE.theme, relation=_FIRE.relation)


def _condition(target: ConditionTarget, conditions: dict[str, Any]) -> dict[str, str] | None:
    zh, en = "本篇传说武器专题", "Base game Legendary Armaments collection"
    if target.label == "剑类":
        zh += " · 剑类"
        en += " · Sword types"
        conditions.update(
            interpretation=f"剑类包括中文类别名以「剑」结尾的 {len(_SWORDS)} 类武器，含短剑和双头剑，不含刀和大刀。",
            interpretation_en=(
                f"The {len(_SWORDS)} sword types have Chinese names ending in the word for “sword”. "
                "They include daggers and twinblades and exclude katanas and great katanas."
            ),
        )
    elif target.weapon_types:
        translated = target_chip(target).get("label_en")
        if not translated:
            return None
        zh += " · " + target.label
        en += " · " + translated
    return chip("question", zh + " · 基础火攻击力 > 0", en + " · Base fire attack > 0")


def legendary_target(request: SearchRequest) -> ConditionTarget | None:
    if (not request.allow_original_topics or not request.allow_local_descriptions or not request.automatic_conditions
            or request.ignored_conditions or request.semantic_queries or request.require_all_terms
            or request.verified_place is not None):
        return None
    return _target(request.query)


def focus_legendary_armaments(
    plan: QueryPlan, request: SearchRequest, structured: StructuredRetriever | None, detail: Any,
    weapon_scope: Callable[[QueryPlan, dict[str, Any], SearchRequest, Any], QueryPlan],
) -> QueryPlan:
    if (plan.request is None or plan.mention_matches or plan.skill or plan.is_ambiguous
            or plan.diagnostics.get("question_stopped") or plan.diagnostics.get("focused_question")
            or structured is None):
        return plan
    target = legendary_target(request)
    if not target or not local_original(getattr(structured, "repository", None)):
        return plan
    conditions = dict(plan.diagnostics["query_conditions"])
    if conditions.get("question") or any(c.get("id") != "type" for c in conditions.get("applied", ())):
        return plan
    if target.issue:
        return question_notice(plan, "clarify", message=target.issue,
                               message_en="Choose one weapon category for the legendary armament filter.")
    manual = request.manual_weapon_types
    if ((request.entity_types and "weapon" not in request.entity_types) or request.manual_armor_slots
            or target.weapon_types and manual and set(target.weapon_types).isdisjoint(manual)):
        return question_notice(plan, "clarify", message="输入中的武器类型与手动选择冲突，请调整其中一项。",
                               message_en="The weapon type conflicts with your filters. Adjust one of them.")
    filters = _with_fire(request.filters)
    if (filters is None or request.stat_context not in {"any", "shared", "default_pve"}
            or (request.catalog_regions or request.catalog_acquisition_types) and request.allowed_entity_ids is None
            or any(conditions.get(k) for k in ("route", "branches", "equipment", "clauses", "preferences"))):
        return _unverified(plan)
    conditions["weapon_types"] = list(target.weapon_types or manual)
    try:
        if not _bound(structured.repository, detail):
            return _unverified(plan)
        # Validate the entire collection's identities, but only require stats and tags inside the type intersection.
        typed = weapon_scope(plan, conditions, request, detail)
        if conditions.get("issues") or typed.request is None:
            return _unverified(plan)
        scoped = replace(typed.request, entity_types=("weapon",), filters=filters)
        ids = _verified_ids(scoped, request.allowed_entity_ids, structured, detail)
    except (ImportError, RepositoryVersionError, OSError, sqlite3.Error, ValueError):
        return _unverified(plan)
    if ids is None:
        return _unverified(plan)

    label = _condition(target, conditions)
    if label is None:
        return _unverified(plan)
    if request.content_scope == "dlc":
        conditions["notices"] = [*conditions.get("notices", ()), "已保留 DLC 筛选。传说武器专题只收录本篇武器。"]
        conditions["notices_en"] = [*conditions.get("notices_en", ()),
                                    "The DLC filter is still active. This collection covers only base game armaments."]
    conditions.update(applied=[label], entity_types=["weapon"])
    return replace(
        plan, request=replace(scoped, allowed_entity_ids=ids), filters=filters, intent=QueryIntent.THEME,
        entity_types=scoped.entity_types, channels=("structured",), coverage_passes=(), fallback=False,
        relationship_enabled=False, matched_rules=(*plan.matched_rules, LEGENDARY_ARMAMENT_RULE),
        diagnostics={**plan.diagnostics, "query_conditions": conditions, "descriptive_context": False},
    )
