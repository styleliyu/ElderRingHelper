"""Chinese exclusions must keep their sign and cover the complete field list."""
from __future__ import annotations

import pytest

from elden_rag.domain.equipment import NumericPredicate
from elden_rag.retrieval import QueryPlanner, SearchRequest
from elden_rag.retrieval.conditions import only_condition_target, parse_conditions


@pytest.mark.parametrize("phrase", [
    "不允许有出血", "不可附带出血", "严禁带有出血", "禁止有流血", "不准有出血",
    "不许带出血", "不得附带流血", "拒绝出血", "非出血", "不出血",
])
def test_prohibited_buildup_cannot_turn_into_a_positive_or_a_soft_description(phrase):
    query = f"直剑，重量不超过5，{phrase}"
    expected = parse_conditions("直剑，重量不超过5，不带出血")
    result = parse_conditions(query)
    assert not result.issues and only_condition_target(result.description)
    assert result.branches == expected.branches
    assert result.weapon_types == (3,)
    plan = QueryPlanner().plan(SearchRequest(query))
    assert plan.diagnostics["query_conditions"]["branches"] == expected.as_dict()["branches"]


@pytest.mark.parametrize("phrase", [
    "出血和中毒都为0", "流血和中毒累积均为0", "出血、中毒均是零",
    "出血和中毒为0", "出血及中毒积累为0", "出血累积与中毒累积=0",
    "出血和中毒都为零", "不出血和中毒", "不得附带出血或者中毒", "禁止有出血、中毒",
])
def test_grouped_zero_is_an_explicit_revocable_conjunction(phrase):
    query = f"直剑，重量不超过5，{phrase}"
    parsed = parse_conditions(query)
    weight = NumericPredicate("weight", "between", -1e308, 5)
    bleed = NumericPredicate("status_buildup.bleed", "eq", 0)
    poison = NumericPredicate("status_buildup.poison", "eq", 0)
    assert parsed.branches == ((weight, bleed, poison),)
    assert not parsed.issues and only_condition_target(parsed.description)
    key, = (chip["id"] for chip in parsed.applied if "出血" in chip["label"])
    assert parse_conditions(query, ignored=(key,)).branches == ((weight, poison),)


@pytest.mark.parametrize("phrase", [
    "智力信仰需求均为0", "不要有智力和信仰需求", "智力需求为0且信仰也为0",
    "不需要智力或信仰", "不要智力或者信仰需求", "不能有智力或信仰需求",
])
def test_shared_negative_includes_all_required_attributes_and_preserves_points(phrase):
    parsed = parse_conditions(f"20力15敏的直剑，{phrase}")
    expected = parse_conditions("20力15敏的直剑，不要智信需求")
    assert not parsed.issues and only_condition_target(parsed.description)
    assert parsed.branches == expected.branches
    assert parsed.weapon_types == (3,)


@pytest.mark.parametrize("phrase", [
    "买不到的", "不能从商人处购买", "非火属性", "无雷电伤害", "不允许带有魔力攻击力",
    "禁止有出血抗性", "不允许有出血积累大于10", "不是不允许有出血", "出血和中毒都为0.5",
])
def test_unprovable_or_ambiguous_negatives_never_leave_a_partial_filter(phrase):
    query = f"直剑，重量不超过5，{phrase}"
    assert parse_conditions(query).issues
    assert QueryPlanner().plan(SearchRequest(query)).diagnostics["query_conditions"]["issues"]


def test_negative_is_local_to_its_branch_and_cannot_negate_a_proper_name():
    query = "（禁止有出血或中毒）且（带冻伤或催眠）的直剑"
    parsed = parse_conditions(query)
    assert not parsed.issues
    assert parsed.branches == parse_conditions("（不带出血和中毒）且（有冻伤或催眠）的直剑").branches
    assert len(parsed.branches) == 2 and all(len(branch) == 3 for branch in parsed.branches)
    assert not parse_conditions("无名之王的中毒抗性").branches
    assert not parse_conditions("出血积累为0.5的直剑").branches
    assert parse_conditions("直剑，重量不超过5，禁止有出血", enabled=False).branches == ()


@pytest.mark.parametrize("clause, canonical", [
    ("不超过15点力量", "力量需求不超过15"), ("低于十五点敏捷", "灵巧需求低于15"),
    ("不大于十点智力", "智力需求不超过10"), ("小于8点感应", "感应需求小于8"),
    ("至多 12 点信仰", "信仰需求不超过12"),
])
def test_new_named_field_after_an_explicit_bound_never_inherits_weight(clause, canonical):
    text = "重量不超过5且" + clause + "的直剑"
    result = parse_conditions(text)
    assert not result.issues and only_condition_target(result.description)
    assert result.branches == parse_conditions("重量不超过5且" + canonical + "的直剑").branches
    assert result.branches[0][1].field.startswith("requirements.")
    assert result.weapon_types == (3,)


@pytest.mark.parametrize("clause, canonical", [
    ("智力和信仰都为零", "智力需求等于0且信仰需求等于0"),
    ("力量和智力均为0", "力量需求等于0且智力需求等于0"),
    ("智信都必须为零", "智力需求等于0且信仰需求等于0"),
    ("智力、信仰、感应均为0", "智力需求等于0且信仰需求等于0且感应需求等于0"),
    ("力量灵巧需求都不能大于20", "力量需求不超过20且灵巧需求不超过20"),
    ("力敏均低于20", "力量需求低于20且灵巧需求低于20"),
    ("智力需求必须为0", "智力需求等于0"),
    ("出血和中毒均不高于20", "出血积累不超过20且中毒积累不超过20"),
    ("流血与中毒累积都大于0", "出血积累大于0且中毒积累大于0"),
    ("出血和中毒都要有", "出血积累大于0且中毒积累大于0"),
    ("出血、中毒及冻伤均不为0", "出血积累大于0且中毒积累大于0且冻伤积累大于0"),
    ("出血和中毒至少一个为0", "(出血积累等于0或中毒积累等于0)"),
    ("流血与冻伤至少一项大于20", "(出血积累大于20或冻伤积累大于20)"),
])
def test_shared_bounds_and_at_least_one_scope_are_expanded_before_single_numbers(clause, canonical):
    text = f"直剑，重量小于5且{clause}"
    expected = parse_conditions("直剑，重量小于5且" + canonical)
    result = parse_conditions(text)
    assert expected.branches and not expected.issues
    assert not result.issues and only_condition_target(result.description)
    assert result.branches == expected.branches
    assert all(branch[0].field == "weight" and len(branch) >= 2 for branch in result.branches)
    assert QueryPlanner().plan(SearchRequest(text)).diagnostics["query_conditions"]["branches"] == expected.as_dict()["branches"]


@pytest.mark.parametrize("clause", [
    "出血和中毒至少两个为0", "出血和中毒至少一个", "出血和中毒恰好一个为零",
    "出血和中毒最多一个有", "出血或者中毒均不为0", "不带中毒和出血都大于0", "不要智力和信仰都为0",
])
def test_unsupported_counts_and_conflicting_negations_stop_the_remaining_conditions(clause):
    text = "直剑，重量不超过5且" + clause
    assert parse_conditions(text).issues
    assert QueryPlanner().plan(SearchRequest(text)).diagnostics["query_conditions"]["issues"]


def test_repeated_weight_and_non_weapon_attribute_descriptions_stay_independent():
    original = parse_conditions("直剑，重量不低于3点且不超过5点")
    assert not original.issues and [p.field for p in original.branches[0]] == ["weight", "weight"]
    assert not parse_conditions("智力和信仰均为零的故事").branches
    assert not parse_conditions("提升不超过10点力量的护符").branches
    assert not parse_conditions("直剑，智力和信仰都为零", enabled=False).branches


@pytest.mark.parametrize("clause, canonical", [
    ("重量不超过5且低于20灵巧", "重量不超过5且灵巧需求低于20"),
    ("重量不超过5并且不超过十五力量", "重量不超过5且力量需求不超过15"),
    ("重量低于8且至少15点力量", "重量低于8且力量需求至少15"),
    ("重量不得高于5且不得低于3", "重量不超过5且重量不低于3"),
    ("重量不能低于3而且不能超过6", "重量不低于3且重量不超过6"),
    ("力量需求不许超过20且灵巧不可以超过10", "力量需求不超过20且灵巧需求不超过10"),
    ("出血积累不能低于20", "出血积累不低于20"),
    ("力量和信仰均不能低于8", "力量需求不低于8且信仰需求不低于8"),
    ("力敏都至少12", "力量需求至少12且灵巧需求至少12"),
    ("力量和灵巧至少一项为0", "(力量需求等于0或灵巧需求等于0)"),
    ("力量和信仰至少一个低于10点", "(力量需求低于10或信仰需求低于10)"),
    ("智力、信仰和感应至少一项不超过5", "(智力需求不超过5或信仰需求不超过5或感应需求不超过5)"),
])
def test_repeated_field_and_attribute_counts_keep_the_numeric_owner(clause, canonical):
    text = "直剑，" + clause
    expected = parse_conditions("直剑，" + canonical)
    actual = parse_conditions(text)
    assert expected.branches and not expected.issues
    assert not actual.issues and only_condition_target(actual.description)
    assert actual.branches == expected.branches and actual.weapon_types == (3,)
    assert QueryPlanner().plan(SearchRequest(text)).diagnostics["query_conditions"]["branches"] == expected.as_dict()["branches"]


@pytest.mark.parametrize("extra", [
    "但可以有中毒", "也允许有中毒", "，中毒不限", "，不介意带有中毒",
    "，不一定要有中毒", "，中毒可有可无", "，带不带中毒都行", "，可以带中毒或冻伤",
    "，有中毒也可以", "，有无中毒均可",
])
def test_optional_buildup_cannot_become_a_required_positive_or_negative(extra):
    text = "直剑，重量不超过6且不要出血"
    actual = parse_conditions(text + extra)
    assert not actual.issues and only_condition_target(actual.description)
    assert actual.branches == parse_conditions(text).branches
    assert all("中毒" not in chip["label"] for chip in actual.applied)
    assert actual.branches[0][-1] == NumericPredicate("status_buildup.bleed", "eq", 0)


@pytest.mark.parametrize("clause", [
    "力量和灵巧最多一个为0", "力量和灵巧至少两项为0", "智力信仰恰好一个为0", "智力至少一项为0",
    "力量和智力至少一项", "最好带出血", "尽量不带中毒", "不允许有出血也可以",
])
def test_unsupported_attribute_counts_and_status_preferences_need_clarification(clause):
    assert parse_conditions("直剑，重量小于6且" + clause).issues


@pytest.mark.parametrize("clause", [
    "敏捷和力量最多一个高于10点", "力敏最多1项为0", "力量和信仰至多一种低于15",
    "信仰需求最多一项为0", "力量和灵巧最多十二项为0",
])
def test_unresolved_count_does_not_apply_an_attribute_cap(clause):
    prefix = "直剑，重量小于6"
    actual = parse_conditions(prefix + "且" + clause)
    assert actual.issues
    assert actual.branches == parse_conditions(prefix).branches
    assert all("需求" not in chip["label"] for chip in actual.applied)


def test_zero_alternative_is_revocable_and_does_not_borrow_a_number_from_the_other_branch():
    text = "直剑，重量低于6且力量和灵巧至少一项为零"
    actual = parse_conditions(text)
    assert not actual.issues and len(actual.branches) == 2
    assert all(len(branch) == 2 and branch[0].field == "weight" for branch in actual.branches)
    key, = (chip["id"] for chip in actual.applied if "灵巧" in chip["label"])
    assert parse_conditions(text, ignored=(key,)).branches == parse_conditions("直剑，重量低于6且力量需求等于0").branches
    assert not parse_conditions("增加十五力量的护符").branches
    assert not parse_conditions("智力和感应至少一项为零的故事").branches


@pytest.mark.parametrize("clause, canonical", [
    ("既不带出血也不带中毒", "不带出血且不带中毒"),
    ("既要有出血也要有中毒", "有出血且有中毒"),
    ("不能有出血但是要有中毒", "不带出血且带中毒"),
    ("允许有中毒但不能带出血", "不带出血"),
    ("有出血或中毒都可以", "(有出血或有中毒)"),
    ("出血或中毒均可", "(有出血或有中毒)"),
    ("有出血或中毒就可以", "(有出血或有中毒)"),
])
def test_contrast_and_alternatives_keep_the_mandatory_statuses(clause, canonical):
    parsed = parse_conditions("直剑，" + clause)
    assert not parsed.issues and only_condition_target(parsed.description)
    assert parsed.branches == parse_conditions("直剑，" + canonical).branches


@pytest.mark.parametrize("included", [(), (4,), (5,), (4, 5)])
def test_same_row_alternatives_survive_search_projection_and_offline_replay(monkeypatch, included):
    from pathlib import Path

    from elden_rag.answering import AnswerService, FakeProvider
    from elden_rag.application import SearchService
    from elden_rag.domain.search import SearchResponse
    from elden_rag.storage import ReadOnlyRepository

    owner = "demo:weapon:ember-blade"

    def stat(level, weight, strength, dexterity, bleed, poison=0, context="shared"):
        return dict(entity_id=owner, stat_id=f"stat-{level}", context=context, weight=weight,
                    requirements={"strength": strength, "dexterity": dexterity}, affinity="standard",
                    status_buildup={"bleed": bleed, "poison": poison}, upgrade_level=level,
                    source_refs=[{"source_id": "synthetic"}])

    rows = [stat(0, 3, 12, 15, 0), stat(1, 7, 0, 16, 0), stat(2, 4, 20, 0, 5),
            stat(3, 2, 0, 16, 0, context="pvp")]
    valid = {4: stat(4, 5, 0, 16, 0, poison=15), 5: stat(5, 4, 17, 0, 0)}
    rows.extend(valid[level] for level in included)
    manifest = Path(__file__).resolve().parents[2] / "fixtures/synthetic_release/release-manifest.json"
    with ReadOnlyRepository.open_manifest(manifest) as repository:
        monkeypatch.setattr(repository, "iter_retrieval_stats", lambda: iter(rows))
        monkeypatch.setattr(repository, "entity_ids_with_stats", lambda contexts: {owner})

        def read(keys):
            return {r["stat_id"]: dict(r, evidence_type="stat", build_id=repository.build_id)
                    for r in rows if r["stat_id"] in keys}

        monkeypatch.setattr(repository, "get_evidence_many", read)
        with SearchService(repository) as service:
            page = service.search(SearchRequest("武器，重量低于6且力量和灵巧至少一项为零，不要出血但可以有中毒"))
            assert not page.query_conditions["issues"]
            assert page.status == ("ok" if included else "no_results")
            assert page.total == int(bool(included)) and page.weak_total == 0
            assert page.ordered_result_ids == ([owner] if included else None)
            configs = [c for g in page.groups for hit in g.results for c in hit.matching_configurations]
            assert [(c["upgrade_level"], c["branches"]) for c in configs] == [(i, [i - 4]) for i in included]
            replay = SearchResponse.model_validate_json(page.model_dump_json())
            answer = AnswerService(FakeProvider(), search_service=service).answer_from_search_response(replay)
            assert answer.generation_diagnostics["provider_invoked"] is bool(included)
            assert answer.status == ("ok" if included else "no_evidence")
            cited = {key for claim in answer.claims for key in claim.evidence_ids}
            assert bool(cited) is bool(included) and cited <= {f"stat-{i}" for i in included}
