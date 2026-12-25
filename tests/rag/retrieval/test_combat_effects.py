from __future__ import annotations

from pathlib import Path
from types import SimpleNamespace

import pytest

from elden_rag.application import SearchService
from elden_rag.application.search_projection import description_clause_hits
from elden_rag.retrieval import QueryPlanner, SearchRequest
from elden_rag.retrieval.base import Candidate
from elden_rag.retrieval.conditions import parse_conditions
from elden_rag.retrieval.mention import MentionResolver
from elden_rag.storage import ReadOnlyRepository


@pytest.mark.parametrize(("query", "source", "unsupported"), [
    ("提高跳劈伤害的护符", "能强化跳跃攻击。", "能减轻落地伤害。"),
    ("增强蓄力攻击威力的护符", "大幅提高蓄力攻击的攻击力。", "能减少蓄力所需的时间。"),
    ("让处决打得更疼的护符", "能强化致命一击。", "使出致命一击后能提升攻击力。"),
    ("加防御反击伤害的护符", "能强化防御反击。", "能减少防御时的精力消耗。"),
    ("talismans that boost jumping attack damage", "Enhances jump attacks.", "Cannot boost jump attack damage."),
    ("talismans that enhance guard counters", "能强化防御反击。", "不能强化防御反击。"),
    ("talismans that increase critical hit damage", "提升致命一击的威力。", "Boosts power after a critical hit."),
    ("talismans that boost incantation potency", "能大幅提升祷告的威力。", "能提升魔法的威力。"),
    ("talismans that boost the power of sorceries", "Raises potency of sorceries.", "提升祷告的威力。"),
    ("talismans that increase skill damage", "能强化战技的伤害。", "降低战技消耗的专注值。"),
])
def test_bilingual_offensive_purpose_requires_a_positive_owned_description(query, source, unsupported):
    plan = QueryPlanner().plan(query)
    conditions = plan.diagnostics["query_conditions"]
    assert not conditions["issues"]
    assert plan.entity_types == ("talisman",)
    assert conditions["clauses"]
    candidate = SimpleNamespace(entity_id="owner", evidence_ids=("e",))

    def supports(text, *, kind="item_description", owner="owner"):
        rows = {"e": dict(entity_ids=[owner], evidence_type="chunk", text=text, content_type=kind)}
        return description_clause_hits(conditions["clauses"], candidate, rows)

    assert supports(source) == {0}
    assert not supports(source, kind="dialogue")
    assert not supports(source, kind="world_text")
    assert not supports(source, owner="other")
    assert not supports(unsupported)


def test_effect_and_numeric_disjunction_has_a_reversible_shared_interpretation():
    query = "重量低于4，强化跳跃攻击或者强化蓄力攻击的护符"
    result = parse_conditions(query)
    assert not result.issues
    assert [[atom["kind"] for atom in branch] for branch in result.clauses] == [
        ["numeric", "effect"], ["numeric", "effect"],
    ]
    assert len(result.branches) == 2
    removed = parse_conditions(query, ignored=(result.applied[1]["id"],))
    assert "强化跳跃攻击" not in removed.description
    assert not removed.issues


def test_action_mentions_and_plural_weapon_labels_do_not_steal_the_filter():
    parser = QueryPlanner(mention_resolver=MentionResolver(entities={
        "counter": {"entity_id": "counter", "name_zh": "防御反击", "entity_type": "mechanic"},
        "dagger": {"entity_id": "dagger", "name_en": "Dagger", "entity_type": "weapon"},
    }))
    action = parser.plan("强化防御反击的护符")
    assert not action.entity_anchor_ids
    assert action.diagnostics["query_conditions"]["clauses"][0][0]["effect"] == "guard_counter"
    poison = parser.plan("daggers for a poison build")
    assert not poison.entity_anchor_ids
    assert poison.diagnostics["query_conditions"]["weapon_types"] == [1]
    assert parser.plan("防御反击").entity_anchor_ids == ("counter",)
    assert parser.plan("Dagger").entity_anchor_ids == ("dagger",)


def test_a_supplementary_description_cannot_overrule_the_owners_explicit_role():
    candidate = SimpleNamespace(entity_id="owner", evidence_ids=("main", "supplement"))
    source = {"entity_ids": ["owner"], "evidence_type": "chunk", "content_type": "item_description"}
    entity = {"name_zh": "风铃", "name_en": "Chime", "description": "翻滚后能提升防御力。"}
    rows = {"main": dict(source, title="风铃", text=entity["description"]),
            "supplement": dict(source, title="Chime", text="Enhances guard counters.")}
    clauses = parse_conditions("强化防御反击的护符").clauses
    assert not description_clause_hits(clauses, candidate, rows, entity=entity)
    rows["main"]["text"] = entity["description"] = "能使防御反击强化12%。"
    assert description_clause_hits(clauses, candidate, rows, entity=entity) == {0}


def test_charged_spell_bonus_is_not_a_general_spell_damage_bonus():
    clauses = parse_conditions("提升魔法威力的护符").clauses
    candidate = SimpleNamespace(entity_id="owner", evidence_ids=("main",))
    rows = {"main": dict(entity_ids=["owner"], evidence_type="chunk", content_type="item_description",
                         text="能强化魔法、祷告的蓄力使用。")}
    assert not description_clause_hits(clauses, candidate, rows)


@pytest.mark.parametrize("text", ["does not restore HP", "cannot restore health", "从未恢复生命值"])
def test_english_and_chinese_negation_cannot_establish_recovery(text):
    candidate = SimpleNamespace(entity_id="owner", evidence_ids=("e",))
    rows = {"e": dict(entity_ids=["owner"], evidence_type="chunk", text=text, content_type="item_description")}
    clauses = parse_conditions("回血和重量低于4的道具").clauses
    assert not description_clause_hits(clauses, candidate, rows)


def test_p1_fallback_does_not_admit_a_candidate_on_category_or_unrelated_effect(monkeypatch):
    fixture = Path(__file__).resolve().parents[2] / "fixtures/synthetic_release/release-manifest.json"
    with ReadOnlyRepository.open_manifest(fixture) as repo:
        service = SearchService(repo)
        eid = "demo:weapon:ember-blade"
        row, = repo.chunks_for_entity(eid)
        candidate = Candidate(eid, "bm25", ("content",), 1.0, (row["evidence_id"],), repo.build_id)
        monkeypatch.setattr(service.retrievers["bm25"], "retrieve", lambda *args, **kwargs: (candidate,))
        result = service.search(SearchRequest("强化防御反击的武器"))
        assert not result.total and not result.weak_total


@pytest.mark.parametrize(("query", "field", "innate"), [
    ("weapons for a frostbite build", "status_buildup.frost", False),
    ("bleed build weapons", "status_buildup.bleed", False),
    ("weapons with innate blood loss", "status_buildup.bleed", True),
    ("poison build daggers", "status_buildup.poison", False),
    ("中毒流的曲剑", "status_buildup.poison", False),
    ("天生带出血的直剑", "status_buildup.bleed", True),
])
def test_status_build_uses_only_observable_buildup_without_a_power_ranking(query, field, innate):
    parsed = parse_conditions(query)
    assert not parsed.issues and parsed.notices
    ((atom,),) = parsed.branches
    assert (atom.field, atom.operator, atom.value) == (field, "gt", 0)
    assert bool(parsed.equipment) is innate
    if innate:
        assert parsed.equipment == {"affinity": "standard", "upgrade_level": 0}


@pytest.mark.parametrize("query", [
    "自带出血积累不低于四十五的武器", "天生带出血大于44的武器",
    "weapons with innate bleed buildup of at least 45",
])
def test_native_buildup_with_explicit_threshold_checks_the_base_row(query):
    parsed = parse_conditions(query)
    assert not parsed.issues
    assert parsed.equipment == {"affinity": "standard", "upgrade_level": 0}
    ((predicate,),) = parsed.branches
    assert predicate.matches({"status_buildup": {"bleed": 45}})
    assert not predicate.matches({"status_buildup": {"bleed": 44}})


@pytest.mark.parametrize("query", ["weapons without poison buildup", "daggers that do not inflict poison"])
def test_english_absence_requires_an_explicit_zero_not_an_unknown_value(query):
    parsed = parse_conditions(query)
    assert not parsed.issues
    ((predicate,),) = parsed.branches
    assert predicate.matches({"status_buildup": {"poison": 0}})
    assert not predicate.matches({"status_buildup": {"poison": 15}})
    assert not predicate.matches({"status_buildup": {}})


def test_multiple_different_source_requirements_cannot_alias_one_combat_buff():
    parsed = parse_conditions("防御反击和跳跃攻击伤害都能提高的护符")
    assert not parsed.issues
    assert [atom["effect"] for atom in parsed.clauses[0]] == ["guard_counter", "jump"]


def test_innate_buildup_stays_in_conjunctions_without_an_explicit_buildup_threshold():
    result = parse_conditions("weapons with innate bleed and weight under 6")
    assert not result.issues
    assert [atom.field for atom in result.branches[0]] == ["status_buildup.bleed", "weight"]


def test_charge_speed_is_not_an_attack_power_effect():
    parsed = parse_conditions("能强化蓄力攻击速度的护符")
    assert not parsed.clauses
    clauses = parse_conditions("增强蓄力攻击威力的护符").clauses
    candidate = SimpleNamespace(entity_id="owner", evidence_ids=("main",))
    rows = {"main": dict(entity_ids=["owner"], evidence_type="chunk", content_type="item_description",
                         text="能强化蓄力攻击速度。")}
    assert not description_clause_hits(clauses, candidate, rows)
