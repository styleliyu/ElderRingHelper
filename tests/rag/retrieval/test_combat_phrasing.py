"""Check action predicates against independently phrased, owned descriptions."""
from __future__ import annotations

from types import SimpleNamespace

import pytest

from elden_rag.application.search_projection import description_clause_hits
from elden_rag.retrieval import QueryPlanner
from elden_rag.retrieval.combat_effects import combat_spans, normalize_combat_effects
from elden_rag.retrieval.conditions import parse_conditions
from elden_rag.retrieval.mention import MentionResolver


def _effects(text):
    return [[atom.get("effect") for atom in clause] for clause in parse_conditions(text).clauses]


def _hits(query, *texts, primary=None, kind="item_description", owner="held"):
    parsed = parse_conditions(query)
    assert parsed.clauses and not parsed.issues
    rows = {str(i): dict(evidence_type="chunk", content_type=kind, entity_ids=[owner], text=text, title="Chime")
            for i, text in enumerate(texts)}
    candidate = SimpleNamespace(entity_id="held", evidence_ids=tuple(rows))
    entity = {"name_en": "Chime", "description": primary} if primary else None
    return description_clause_hits(parsed.clauses, candidate, rows, entity=entity)


@pytest.mark.parametrize(("zh", "en", "key"), [
    ("跳斩增伤的护符", "Talismans that make jump attacks deal more damage", "jump"),
    ("提高蓄力重击造成的伤害", "Charged attacks deal increased damage.", "charge"),
    ("增强处决的威力", "Raises the damage dealt by critical hits.", "critical"),
    ("防御反击伤害加成", "A damage boost for guard counters", "guard_counter"),
    ("让武器技能造成更多伤害", "Increases the damage dealt with weapon skills.", "skill"),
    ("魔法的威力更高", "Sorcery damage is increased.", "sorcery"),
    ("祷告造成的伤害更高", "Increases potency of incantations.", "incantation"),
])
def test_each_direction_can_verify_the_other_languages_explicit_boost(zh, en, key):
    assert _effects(zh) == _effects(en) == [[key]]
    assert _hits(zh, en) == _hits(en, zh) == {0}


@pytest.mark.parametrize(("text", "branches"), [
    ("提升跳跃攻击和蓄力攻击伤害的护符", [["jump", "charge"]]),
    ("Strengthens jumping and charged attacks", [["jump", "charge"]]),
    ("提高格挡反击或致命一击的伤害", [["guard_counter"], ["critical"]]),
    ("Boost guard counter or critical hit damage", [["guard_counter"], ["critical"]]),
    ("提升战技、魔法和祷告的伤害", [["skill", "sorcery", "incantation"]]),
    ("Raises the power of skills, sorceries, and incantations.", [["skill", "sorcery", "incantation"]]),
    ("提高跳劈、处决或格挡反击伤害", [["jump"], ["critical"], ["guard_counter"]]),
    ("Boosts sorceries, incantations or skill damage", [["sorcery"], ["incantation"], ["skill"]]),
    ("让跳劈和防御反击更有威力的护符", [["jump", "guard_counter"]]),
    ("Jump attacks and guard counters deal more damage", [["jump", "guard_counter"]]),
    ("战技增伤护符", [["skill"]]),
])
def test_shared_action_verb_preserves_each_choice_and_order(text, branches):
    assert _effects(text) == branches and not parse_conditions(text).issues
    normalized = normalize_combat_effects(text)
    assert normalize_combat_effects(normalized) == normalized


@pytest.mark.parametrize("text", [
    "强化跳跃攻击的命中率", "强化跳跃攻击后获得的卢恩", "强化跳跃攻击的无敌帧数",
    "强化跳跃攻击中的减伤", "强化战技施放速度", "强化魔法、祷告等的蓄力使用",
    "强化致命一击时的恢复量", "强化魔法防御力", "提升魔法伤害减免", "提高战技伤害抗性",
    "强化战技效果持续时间", "强化魔法武器", "使出致命一击后能提升攻击力",
    "Increases critical hit chance", "Boosts skill casting speed", "Raises sorcery damage negation",
    "Increases the probability of a critical hit", "Boosts attack power after landing a jump attack.",
    "Resistance to incantations is increased.", "The chance of critical hits is increased.",
    "The cost of skills is increased.", "Enhances skill FP recovery", "Incoming jump attack damage is increased.",
    "Enhances guard counters and jump attack speed", "Enhances charged sorceries and incantations.",
])
def test_cost_rate_defence_and_followup_effects_are_not_offensive_boosts(text):
    assert not _effects(text)
    assert not combat_spans(text)
    assert not _hits("增强跳劈、蓄力攻击、致命一击、防御反击、战技、魔法或祷告的威力", text)


@pytest.mark.parametrize(("text", "fragment"), [
    ("提高跳劈伤害和致命一击概率", "致命一击概率"),
    ("Increases jump attack damage and critical hit chance.", "critical hit chance"),
])
def test_a_second_unrelated_stat_keeps_the_preceding_explicit_damage_claim_only(text, fragment):
    assert _effects(text) == [["jump"]]
    assert fragment in parse_conditions(text).description
    assert _hits("强化跳跃攻击或强化致命一击的护符", text) == {0}


@pytest.mark.parametrize("text", [
    "不能强化跳跃攻击或强化蓄力攻击", "不会同时强化防御反击和致命一击", "取消强化蓄力攻击的效果",
    "不能实际提升战技攻击力", "不提供战技伤害加成", "跳跃攻击伤害加成无效",
    "Does not boost the damage of jump attacks and guard counters", "I cannot boost charged attacks or critical hits.",
    "Neither enhances jump attacks nor boosts critical hits", "Does not grant a critical hit damage boost",
    "Will not significantly increase skill damage", "Cannot restore health or boost jumping attacks.",
])
def test_leading_negation_also_governs_the_last_action(text):
    assert not _hits("增强跳劈、蓄力攻击、致命一击、防御反击或战技的威力", text)


@pytest.mark.parametrize("text", [
    "能强化跳跃攻击或蓄力攻击。", "Enhances jumping or charged attacks.",
    "Boosts jump attack damage by 5% or increases charged attack damage by 8%.",
    "Enhances jump attacks, or improves the damage of charged attacks.",
])
def test_a_source_alternative_is_not_a_conjunction(text):
    assert not _hits("强化跳劈与蓄力攻击的护符", text)
    assert _hits("强化跳劈或蓄力攻击的护符", text) == {0, 1}
    assert _hits("强化跳劈的护符", text) == {0}


def test_independent_sentences_may_combine_only_within_the_same_owned_passage():
    query = "Boosts jump attacks and guard counters"
    jump, guard = "能提升跳劈伤害。", "能强化防御反击。"
    assert _hits(query, jump + guard) == {0}
    assert _hits(query, "Boosts jumping or charged attacks. Also boosts guard counters.") == {0}
    assert not _hits(query, jump, guard)
    assert not _hits(query, jump + guard, primary="强化跳跃攻击或防御反击。")
    assert not _hits(query, jump + guard, primary="强化跳跃攻击，但不能强化防御反击。")
    assert not _hits(query, jump + guard, owner="someone_else")
    assert not _hits(query, jump + guard, kind="dialogue")
    assert not _hits(query, jump + guard, kind="world_text")


@pytest.mark.parametrize(("source", "index"), [
    ("不会强化跳跃攻击，但能增强格挡反击伤害。", 1),
    ("Boosts jump attacks but does not boost guard counters.", 0),
    ("Does not enhance jump attacks. Enhances guard counters.", 1),
])
def test_contrast_marks_the_end_of_a_negative_clause(source, index):
    assert _hits("Boosts jump attacks or guard counters", source) == {index}
    assert not _hits("Boosts jump attacks and guard counters", source)


@pytest.mark.parametrize(("query", "source", "effects"), [
    ("Talismans that boost guard counters and restore FP", "提高防御反击伤害，并恢复专注值。", ["guard_counter", "fp"]),
    ("强化致命一击并恢复生命的护符", "Raises critical hit damage and restores some HP.", ["critical", "hp"]),
    ("Boosts skill damage and replenishes focus points", "提升战技攻击力，恢复一定量的专注值。", ["skill", "fp"]),
    ("恢复生命值和专注值的道具", "Restores HP and FP.", ["hp", "fp"]),
    ("Items that restore HP and FP", "恢复生命值和专注值。", ["hp", "fp"]),
])
def test_attack_and_recovery_require_every_asserted_action(query, source, effects):
    assert _effects(query) == [effects] and _hits(query, source) == {0}


@pytest.mark.parametrize("text", [
    "Restores HP capacity.", "Restores FP recovery speed.", "Replenishes health regeneration.",
    "Increases maximum FP.", "Reduces FP costs.", "恢复生命值上限。", "恢复专注值的消耗。", "提高回血速度。",
])
def test_resource_cost_limit_and_recovery_speed_do_not_prove_direct_recovery(text):
    assert _effects("强化跳跃攻击，" + text) == [["jump"]]
    assert not _hits("Enhances jump attacks and restores HP", "Enhances jump attacks. " + text)
    assert not _hits("Enhances jump attacks and restores FP", "Enhances jump attacks. " + text)


def test_shared_recovery_and_mixed_sources_do_not_cross_disjunctions():
    assert _effects("Items that restore HP or FP") == [["hp"], ["fp"]]
    assert not _hits("Items that restore HP and FP", "Replenishes HP or FP.")
    assert not _hits("强化跳跃攻击并恢复专注值", "Boosts jump attacks or restores FP.")
    assert not _hits("强化跳跃攻击并恢复专注值", "Boosts jump attacks but does not restore FP.")
    assert not _hits("强化跳跃攻击或恢复生命值", "Does not boost jump attacks or restore HP.")


def test_original_action_spans_keep_a_real_name_and_a_reversible_numeric_filter():
    planner = QueryPlanner(mention_resolver=MentionResolver(entities={
        "counter": {"entity_id": "counter", "name_zh": "防御反击", "entity_type": "mechanic"},
        "jump": {"entity_id": "jump", "name_zh": "跳跃攻击", "entity_type": "mechanic"},
        "name": {"entity_id": "name", "name_zh": "强化跳跃攻击的护符", "entity_type": "talisman"},
    }))
    assert planner.plan("强化跳跃攻击的护符").entity_anchor_ids == ("name",)
    text = "重量低于4，增强防御反击和跳跃攻击的威力的护符"
    assert not planner.plan(text).entity_anchor_ids
    assert [text[a:b] for a, b in combat_spans(text)] == ["增强防御反击和跳跃攻击的威力"]
    parsed = parse_conditions(text)
    assert _effects(text) == [[None, "guard_counter", "jump"]]
    ignored = parse_conditions(text, ignored=(parsed.applied[1]["id"],))
    assert [atom["kind"] for atom in ignored.clauses[0]] == ["numeric", "effect"]
    assert ignored.clauses[0][1]["effect"] == "jump"
