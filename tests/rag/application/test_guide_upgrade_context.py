"""A carried upgrade can be a clue to a known save issue, not a requested build."""
from __future__ import annotations

from dataclasses import replace
from pathlib import Path

import pytest

from elden_rag.application.guide_conditions import guide_search_request
from elden_rag.application.search_service import SearchService
from elden_rag.domain.equipment import NumericPredicate
from elden_rag.retrieval.base import SearchRequest, StructuredFilters
from elden_rag.retrieval.guide_evidence import GuideRequirements
from elden_rag.storage import ReadOnlyRepository


pytestmark = pytest.mark.synthetic_contract
_SCOPE = {"base": ("原版", "本体"), "dlc": ("dlc",)}
_PROBLEM = "原版存档里的 +17 武器带进模组后伤害异常，强化上限是多少？"


@pytest.mark.parametrize("query", [
    _PROBLEM,
    "把本体的＋１２武器带进 Mod 后输出不正常，怎么排查？",
    "旧档里的 +9 武器平砍伤害过高怎么办？",
    "继承原版的 +15 武器后伤害失真，有什么风险？",
    "The +17 weapon in my vanilla save hits absurdly hard. What's the upgrade cap?",
    "My +6 weapon does too much damage after I transferred it to this mod.",
    "Why are normal hits unusually strong with a +23 weapon from an old save?",
    "Is it safe to import a +11 weapon into the mod?",
])
def test_guide_save_troubleshooting_keeps_the_original_number_and_all_manual_limits(query):
    request = SearchRequest(
        query, supports_content_scope=False, entity_types=("mechanic",),
        allowed_entity_ids=frozenset({"rule-1"}), scope_binding="selected cards", require_all_terms=True,
    )
    for typed in (True, False):
        planned = guide_search_request(request, scope_table=_SCOPE, has_numeric_facts=typed)
        assert planned == replace(request, automatic_conditions=False)
        evidence = GuideRequirements.parse(planned.query)
        assert evidence.matches(planned.query)
        assert not evidence.matches("The mod limits carried weapons to +1.")


@pytest.mark.parametrize("query", [
    "+17 武器", "强化+17的刀", "武器强化+17且重量小于4", "强化+17且力气需求不超过16的武器",
    "原版存档里的 +17 武器伤害是多少？", "原版存档中的 +17 武器的实际数据是多少？",
    "旧档的 +17 武器伤害异常，攻击力是多少？", "旧档的 +17 武器输出异常，重量小于4的有哪些？",
    "旧档的 +17 武器输出异常，只看本体的强化上限", "旧档的 +17 武器输出异常，非DLC的有哪些？",
    "厚重质变 +17 武器从原版存档带进模组有兼容问题吗？", "旧存档的 +17 和 +9 武器伤害异常",
    "List the +17 weapons from an old save with unusually high damage.",
    "Does my +17 weapon from a vanilla save hit too hard? How much damage does it do?",
    "My +17 weapon from an old save seems broken. What is its attack rating?",
    "My +17 weapon from my old save seems broken. What are the stat requirements?",
    "The +17 weapon from my old save does too much damage. DLC-only weapons.",
    "What is the upgrade cap for a +17 weapon with a fire infusion from my old save?",
    "Which +17 weapons have unusual stats?", "A +17 weapon does too much damage.",
])
def test_unrelated_problem_wording_never_relaxes_a_filter_or_changes_a_stat_question(query):
    request = SearchRequest(query, supports_content_scope=False)
    assert guide_search_request(request, scope_table=_SCOPE, has_numeric_facts=True) is request


@pytest.mark.parametrize("options", [
    {"automatic_conditions": False}, {"content_scope": "base"}, {"stat_context": "pvp"},
    {"filters": StructuredFilters(stat_field="weight", stat_max=7)},
    {"numeric_conditions": (NumericPredicate("weight", "lt", 7),)},
    {"condition_branches": ((NumericPredicate("weight", "lt", 7),),)},
    {"manual_weapon_types": (3,)}, {"manual_armor_slots": ("head",)},
])
def test_explicit_user_conditions_are_never_replaced_by_the_prose_fallback(options):
    request = SearchRequest(_PROBLEM, **options)
    assert guide_search_request(request, scope_table=_SCOPE) is request


def test_equipment_queries_still_report_a_missing_per_level_table():
    fixture = Path(__file__).resolve().parents[2] / "fixtures/synthetic_release/release-manifest.json"
    with ReadOnlyRepository.open_manifest(fixture) as repo:
        repo.is_mod_guide = True
        with SearchService(repo) as guide:
            for query in (
                "厚重 大剑 +12", "Heavy Greatswords +12", "厚重 打刀 +12", "Heavy Claymore +12",
                "厚重质变 打刀 +12", "Claymore at +12 Heavy",
                "焰星短刃强化+17的攻击力是多少？", "强化+17且重量低于4的武器",
                "My +17 weapon from an old save seems broken. What is its attack rating?",
            ):
                result = guide.search(SearchRequest(query))
                assert result.status == "ambiguous"
                assert not result.groups and not result.weak_results
                assert "no verified upgrade data" in result.query_conditions["issues_en"][0]


@pytest.mark.parametrize("query", [
    "Heavy talisman +1", "厚重 护符 +2", "Heavy Claymore +5 strength", "火焰骑士大剑 +12",
    "Heavy attacks +15", "火焰 伤害 +12",
])
def test_guide_prose_and_unverified_compound_titles_do_not_gain_implicit_affinities(query):
    from elden_rag.retrieval.equipment_language import guide_upgrade_shorthand

    assert guide_upgrade_shorthand(query) == query
