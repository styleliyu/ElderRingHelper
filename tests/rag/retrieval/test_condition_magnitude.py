"""Numbers must bind to one complete game-unit expression."""
import pytest

from elden_rag.domain.equipment import NumericPredicate
from elden_rag.retrieval import QueryPlanner, SearchRequest
from elden_rag.retrieval.conditions import parse_conditions


@pytest.mark.parametrize("kwargs", [
    {"condition_branches": ((), (NumericPredicate("weight", "lt", 2),))},
    {"condition_branches": ((NumericPredicate("weight", "lt", 5),),) * 129},
    {"numeric_conditions": (NumericPredicate("weight", "lt", 5),) * 31},
    {"numeric_conditions": (NumericPredicate("weight", "lt", True),)},
    {"numeric_conditions": (NumericPredicate("weight", "lt", 4, 5),)},
    {"numeric_conditions": (NumericPredicate("weight", "lt", 2 ** 64),)},
    {"filters": {"stat_field": "weight", "stat_max": True}},
    {"filters": {"stat_field": "weight", "stat_min": 2 ** 64}},
])
def test_invalid_manual_condition_cannot_silently_expand_the_selection(kwargs):
    with pytest.raises(ValueError):
        SearchRequest("武器", **kwargs)


def test_request_freezes_nested_numeric_conditions_before_a_caller_can_change_them():
    light = NumericPredicate("weight", "lt", 3)
    bounds = [light]
    alternatives = [bounds]
    request = SearchRequest("武器", numeric_conditions=bounds, condition_branches=alternatives)
    bounds.clear()
    alternatives.clear()
    assert request.numeric_conditions == (light,)
    assert request.condition_branches == ((light,),)


@pytest.mark.parametrize("clause", [
    "重量低于5克", "重量小于5 g", "重量小于5公斤", "重量不超过五千克", "重量低于5kg以内",
    "重量不超过4盎司", "重量低于3磅", "重量小于3㎏", "重量大于2米", "重量低于5毫米",
    "重量不超过2两", "重量低于1吨", "重量低于8级", "重量小于5个百分点", "重量大于2×3",
    "力量需求不超过10卢恩", "力量需求低于20级", "重量低于3卢恩", "灵巧需求至多十二万",
    "精力消耗不高于2万", "重量最多五亿", "重量最高5千克且力量要求最多12",
    "重量大于2到4", "重量至少2至4", "力量需求不超过10到15", "重量小于5点.5",
    "重量不超过5点力量", "重量小于3点5", "重量小于2.5.6", "重量等于5e", "重量不超过5e-",
    "重量小于1e999", "重量低于1e-999", "重量不超过9007199254740993", "重量大于0.1234567890123456789",
    "重量至多5千克，力量需求不超过10", "重量低于4.5 mg的武器", "重量至少4.5kg且力量要求低于10",
])
def test_incomplete_number_or_incompatible_unit_cannot_become_a_filter(clause):
    query = "直剑，" + clause
    parsed = parse_conditions(query)
    assert parsed.issues
    assert not (parsed.route or {}).get("price")
    assert QueryPlanner().plan(SearchRequest(query)).diagnostics["query_conditions"]["issues"]


@pytest.mark.parametrize("clause, value", [
    ("重量不超过3.25个单位", 3.25), ("重量不高于五点五", 5.5),
    ("重量不超过3e-2", .03), ("重量最多1e308", 1e308),
    ("重量不超过五个单位", 5), ("重量不超过0", 0),
    ("不允许重量超过5", 5), ("禁止重量高于3", 3), ("不得重量大于4", 4),
])
def test_game_values_and_leading_prohibitions_keep_the_correct_bound(clause, value):
    actual = parse_conditions("直剑，" + clause)
    assert not actual.issues
    assert actual.branches == ((NumericPredicate("weight", "between", -1e308, value),),)


def test_game_units_and_price_with_explicit_owners_can_coexist():
    parsed = parse_conditions("商人售卖的直剑，重量不超过4个单位且售价不超过500卢恩")
    assert not parsed.issues
    assert parsed.branches == ((NumericPredicate("weight", "between", -1e308, 4),),)
    assert parsed.route["price"] == {"operator": "le", "value": 500}


@pytest.mark.parametrize("suffix, expected", [
    ("不希望有出血", "不带出血"), ("不希望附带中毒", "不带中毒"),
    ("没有出血也可以", ""), ("不带中毒也可以", ""), ("不用排除带出血", ""),
    ("不要带出血但不排除带中毒", "不带出血"), ("不带出血但必须有中毒", "不带出血且带中毒"),
])
def test_negated_consent_does_not_reverse_the_requested_buildup(suffix, expected):
    text = "直剑，重量小于6"
    parsed = parse_conditions(text + "，" + suffix)
    assert not parsed.issues
    assert parsed.branches == parse_conditions(text + ("，" + expected if expected else "")).branches


@pytest.mark.parametrize("n", [29, 30, 31, 32])
def test_leaf_budget_is_shared_by_explicit_and_expanded_comparisons(n):
    parsed = parse_conditions("武器，" + "且".join(["重量不超过5"] * n))
    if n <= 30:
        assert not parsed.issues and len(parsed.branches[0]) == n
    else:
        assert parsed.issues and not parsed.branches and not parsed.applied


@pytest.mark.parametrize("n", [7, 8])
def test_branch_expansion_budget_is_not_a_partial_union(n):
    parsed = parse_conditions("直剑，" + "且".join(["(力量低于5或重量低于3)"] * n))
    assert len(parsed.branches) == (128 if n == 7 else 0)
    assert bool(parsed.issues) is (n == 8)


def test_excessive_group_nesting_is_a_clarification_and_never_a_runtime_error():
    parsed = parse_conditions("直剑，" + "(" * 1040 + "重量不超过3" + ")" * 1040)
    assert parsed.issues and not parsed.branches


@pytest.mark.parametrize("clause", [
    "重量不超过2十", "重量不超过4..5", "重量至少五、六", "重量低于1_000", "重量不超过3+4",
    "重量大于五又二分之一", "重量不大于二百五", "重量不大于三十零五", "重量在二三到四五之间",
    "重量介于十百与二千之间", "重量在2到3以外", "重量介于2.5与4之外", "禁止重量不超过5",
    "禁止力量要求不高于15", "等级不低于5卢恩", "售价二百五卢恩", "商人售价三千五卢恩",
])
def test_dangling_digits_ambiguous_units_and_reversed_ranges_require_clarification(clause):
    parsed = parse_conditions("盾牌，" + clause)
    assert parsed.issues
    assert not (parsed.route or {}).get("price")


@pytest.mark.parametrize("literal, value", [
    ("两百零五", 205), ("一百二十三", 123), ("两千零一十", 2010), ("一千零六", 1006),
    ("一千五百二十", 1520), ("十二点三四", 12.34), ("两千三百零四", 2304),
])
def test_complete_chinese_numbers_keep_their_decimal_value(literal, value):
    query = parse_conditions("武器，重量小于" + literal)
    assert not query.issues
    assert query.branches == ((NumericPredicate("weight", "lt", value),),)


@pytest.mark.parametrize("prefix", ["不希望", "严禁", "不想要", "禁止", "不要"])
@pytest.mark.parametrize("verb, bound", [("低于", "不低于"), ("大于", "不超过")])
def test_disallowed_weight_comparison_preserves_the_inclusive_complement(prefix, verb, bound):
    parsed = parse_conditions("法杖，" + prefix + "重量" + verb + "5")
    assert not parsed.issues
    assert parsed.branches == parse_conditions("法杖，重量" + bound + "5").branches


@pytest.mark.parametrize("optional", ["可以不带出血", "允许没有中毒", "可以不附带冻伤", "不要求没有出血"])
def test_consent_to_absence_is_not_a_required_absence(optional):
    query = "直剑，重量小于4"
    actual = parse_conditions(query + "，" + optional)
    assert not actual.issues
    assert actual.branches == parse_conditions(query).branches
