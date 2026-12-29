"""A negative status list is evaluated on a single documented equipment row."""
from pathlib import Path

import pytest

from elden_rag.application import SearchService
from elden_rag.domain.equipment import NumericPredicate
from elden_rag.retrieval import QueryPlanner, SearchRequest
from elden_rag.retrieval.conditions import conditions_conflict, only_condition_target, parse_conditions
from elden_rag.storage import ReadOnlyRepository, configuration_exclusions
from elden_rag.storage.detail_repository import DetailReadOnlyRepository


_MANIFEST = Path(__file__).resolve().parents[2] / "fixtures/synthetic_release/release-manifest.json"
_WEAPON = "demo:weapon:ember-blade"
_ZERO = dict.fromkeys(("bleed", "frost", "poison", "scarlet_rot", "sleep", "madness", "death_blight"), 0)


def _status(name: str, op: str = "eq") -> NumericPredicate:
    return NumericPredicate("status_buildup." + name, op, 0)


@pytest.mark.parametrize(("query", "op"), [
    ("不带任何异常积累的武器", "eq"),
    ("没有异常状态累积的直剑", "eq"),
    ("不要带任何异常积累的武器", "eq"),
    ("排除异常积累的武器", "eq"),
    ("异常积累为零的盾牌", "eq"),
    ("Which daggers have no status buildup?", "eq"),
    ("Weapons without any status effect build-up", "eq"),
    ("排除已知带有异常积累的武器", "not_gt"),
    ("weapons excluding known status buildup", "not_gt"),
    ("shields without any known status buildup", "not_gt"),
])
def test_absence_covers_every_status_and_exclusion_explicitly_allows_unknown(query, op):
    plan = QueryPlanner().plan(query)
    parsed = parse_conditions(query)
    assert not parsed.issues and only_condition_target(parsed.description)
    assert plan.intent_name == "structured_filter"
    assert parsed.branches == (tuple(_status(key, op) for key in _ZERO),)
    assert len({chip["id"] for chip in parsed.applied if chip["id"].startswith("condition:")}) == 7
    assert len(parsed.notices) == len(parsed.notices_en) == int(op == "not_gt")
    for key, predicate in zip(_ZERO, parsed.branches[0], strict=True):
        assert predicate.matches({"status_buildup": _ZERO})
        assert not predicate.matches({"status_buildup": {**_ZERO, key: 1}})
        for missing in ({}, {key: None}, {key: False}, {key: float("nan")}):
            assert predicate.matches({"status_buildup": missing}) is (op == "not_gt")


@pytest.mark.parametrize(("query", "names", "op"), [
    ("刀不能附带出血、中毒和冻伤", ("bleed", "poison", "frost"), "eq"),
    ("不带流血或冰冻的直剑", ("bleed", "frost"), "eq"),
    ("盾牌，无睡眠也无癫狂积累", ("sleep", "madness"), "eq"),
    ("不带出血和不带中毒积累的刀", ("bleed", "poison"), "eq"),
    ("Daggers without bleed or poison buildup", ("bleed", "poison"), "eq"),
    ("Weapons with neither scarlet rot nor sleep", ("scarlet_rot", "sleep"), "eq"),
    ("without poison or scarlet rot", ("poison", "scarlet_rot"), "eq"),
    ("Shields that don't have any frostbite buildup", ("frost",), "eq"),
    ("不要带中毒、猩红腐败和死诞的弩", ("poison", "scarlet_rot", "death_blight"), "eq"),
    ("排除已知带中毒、猩红腐败和死诞的弩", ("poison", "scarlet_rot", "death_blight"), "not_gt"),
    ("武器，排除已知带出血的", ("bleed",), "not_gt"),
    ("排除已知有中毒和冻伤", ("poison", "frost"), "not_gt"),
    ("Daggers excluding known sleep, madness, or death blight", ("sleep", "madness", "death_blight"), "not_gt"),
])
def test_one_negative_scopes_a_list_but_keeps_its_unknown_policy(query, names, op):
    parsed = parse_conditions(query)
    assert not parsed.issues and only_condition_target(parsed.description)
    assert parsed.branches == (tuple(_status(name, op) for name in names),)
    assert not parsed.disjunction and bool(parsed.notices) is (op == "not_gt")


def test_known_only_exclusion_does_not_relax_another_status_and_can_be_revoked():
    query = "不要带出血且排除已知带冻伤的直剑"
    parsed = parse_conditions(query)
    assert not parsed.issues and parsed.notices
    assert parsed.branches == ((_status("bleed"), _status("frost", "not_gt")),)
    assert parsed.applied[0]["label"] == "确认不带出血积累"
    assert parsed.applied[1]["label"] == "排除已知带有冻伤积累"
    strict = parse_conditions(query, ignored=(parsed.applied[1]["id"],))
    assert not strict.issues and not strict.notices
    assert strict.branches == ((_status("bleed"),),)
    loose = parse_conditions(query, ignored=(parsed.applied[0]["id"],))
    assert not loose.issues and loose.notices
    assert loose.branches == ((_status("frost", "not_gt"),),)


@pytest.mark.parametrize(("phrase", "levels"), [
    ("不要出血", [3]), ("排除出血", [3]), ("排除已知出血", [0, 3]),
])
def test_known_only_status_can_keep_an_unmeasured_tier_after_excluding_levels(monkeypatch, phrase, levels):
    owner = "er:weapon:1000000"
    parsed = parse_conditions(f"直剑，排除强化+1，{phrase}")
    assert not parsed.issues and parsed.equipment == {"excluded_upgrade_level": 1}

    def source_rows(*args, **kwargs):
        for level, status in enumerate((None, {"bleed": 0}, {"bleed": 8}, {"bleed": 0}, None)):
            row = {"affinity": "standard", "upgrade_level": level, "weight": 3, "status_buildup": status}
            if level == 4:
                row["not_applicable_fields"] = ["status_buildup.bleed"]
            parameters = (("EquipParamWeapon", 1000000), ("ReinforceParamWeapon", level), ("SpEffectParam", 2))
            refs = tuple(
                {"source_id": "local_regulation", "visibility": "local_only", "revision": "test",
                 "table": table, "record_id": str(record)}
                for table, record in parameters
            )
            yield (owner, "shared", "standard", level), row, refs

    monkeypatch.setattr(configuration_exclusions, "iter_equipment_source_rows", source_rows)
    rows = configuration_exclusions.matching_weapon_rows(
        object.__new__(DetailReadOnlyRepository), {owner: None}, selected=parsed.equipment,
        contexts=frozenset({"shared"}), manual=(), branches=parsed.branches,
    )
    assert [row["upgrade_level"] for row in rows[owner]] == levels


@pytest.mark.parametrize("query", [
    "无中毒或无出血的武器", "Weapons without poison or without blood loss",
])
def test_a_repeated_negative_with_or_is_a_choice(query):
    assert parse_conditions(query).branches == ((_status("poison"),), (_status("bleed"),))


def test_grouped_exclusion_and_individual_revocation_preserve_other_branch():
    query = "Weapons with no status buildup or a weight under 4"
    result = parse_conditions(query)
    assert not result.issues and not result.choices
    assert result.branches == (tuple(_status(key) for key in _ZERO), (NumericPredicate("weight", "lt", 4),))
    chip = next(item for item in result.applied if item["label_en"].startswith("Frostbite"))
    revised = parse_conditions(query, ignored=(chip["id"],))
    assert not revised.issues
    assert revised.branches == (tuple(_status(key) for key in _ZERO if key != "frost"), result.branches[1])
    assert parse_conditions(query, enabled=False).description == query
    assert not parse_conditions(query, enabled=False).branches


@pytest.mark.parametrize(("query", "atoms"), [
    ("有出血但不带冻伤的直剑", (_status("bleed", "gt"), _status("frost"))),
    ("出血积累为0且带中毒的武器", (_status("bleed"), _status("poison", "gt"))),
    ("请问有没有出血的武器？", (_status("bleed", "gt"),)),
    ("有无出血积累的武器？", (_status("bleed", "gt"),)),
    ("Weapons with bleed but no frost or poison", (_status("bleed", "gt"), _status("frost"), _status("poison"))),
    ("Weapons that cause frostbite but do not cause blood loss", (_status("frost", "gt"), _status("bleed"))),
    ("Weapons with zero poison buildup", (_status("poison"),)),
    ("Shields with bleed buildup of 0", (_status("bleed"),)),
])
def test_positive_and_negative_wording_stays_measurable(query, atoms):
    parsed = parse_conditions(query)
    assert not parsed.issues and only_condition_target(parsed.description)
    assert parsed.branches == (atoms,)
    assert not parsed.equipment


def test_positive_alternatives_can_share_a_negative_requirement():
    parsed = parse_conditions("Weapons with poison or scarlet rot, but no blood loss")
    assert not parsed.issues and only_condition_target(parsed.description)
    assert parsed.branches == tuple((_status(key, "gt"), _status("bleed")) for key in ("poison", "scarlet_rot"))


@pytest.mark.parametrize("query", ["weapons with no innate bleed", "不自带流血的武器"])
def test_absent_native_effect_uses_the_unupgraded_standard_configuration(query):
    result = parse_conditions(query)
    assert not result.issues
    assert result.branches == ((_status("bleed"),),)
    assert result.equipment == {"affinity": "standard", "upgrade_level": 0}


@pytest.mark.parametrize(("query", "description"), [
    ("蓝色刀身的武器，不带中毒或流血", "蓝色刀身"),
    ("Weapons with a blue blade and no poison or bleed buildup", "blue blade"),
])
def test_a_description_is_retained_alongside_a_negative_list(query, description):
    plan = QueryPlanner().plan(query)
    assert description in plan.request.query
    assert not plan.request.query.endswith("和")
    conditions = plan.diagnostics["query_conditions"]
    assert conditions["branches"] == [[_status("poison").as_dict(), _status("bleed").as_dict()]]
    assert not conditions["issues"]


@pytest.mark.parametrize("query", [
    "武器，有出血积累但不要带出血", "无异常积累且中毒积累大于0的武器",
    "Weapons with bleed but no bleed buildup",
])
def test_explicit_contradictions_are_not_simplified_away(query):
    parsed = parse_conditions(query)
    assert conditions_conflict((), parsed.branches)
    assert not conditions_conflict((), (*parsed.branches, (_status("frost", "gt"),)))


@pytest.mark.parametrize("query", [
    "武器，不带出血和毒", "不带出血或未知状态积累的武器", "武器，中毒积累未知",
    "无异常积累，除了中毒的武器", "weapons with unknown sleep buildup", "weapons with no bleed buildup > 12",
    "daggers with neither poison", "weapons without poison and curse buildup", "weapons with neither sleep and bleed",
    "武器，排除出血积累大于10", "weapons without bleed or poison resistance",
])
def test_unsupported_exceptions_or_incomplete_lists_require_clarification(query):
    assert parse_conditions(query).issues


@pytest.mark.parametrize("query", [
    "能免疫中毒的盾牌", "治疗中毒的道具", "有中毒抗性的盾牌", "武器上的出血图案",
    "weapons with frost damage", "weapons with bleed resistance", "weapons with poison affinity",
    "a weapon with a story about scarlet rot", "bleed buildup on a weapon",
])
def test_damage_resistance_and_description_are_not_buildup_requests(query):
    assert not parse_conditions(query).branches


def test_expansion_never_truncates_an_oversized_request_to_the_first_conditions():
    query = "且".join(["无异常积累"] * 5) + "的武器"
    result = parse_conditions(query)
    assert result.issues and not result.branches and result.description == query


def test_status_evidence_cannot_be_combined_across_rows_or_stat_contexts(monkeypatch):
    def row(key, weight, statuses, context="shared"):
        return {"stat_id": key, "entity_id": _WEAPON, "weight": weight,
                "context": context, "status_buildup": statuses}

    stats = [
        row("mixed", 3, dict(_ZERO, bleed=16, frost=5)),
        row("poison", 5, dict(_ZERO, poison=20)),
        row("partial", 2, {"bleed": 16, "frost": 0}),
        row("complete", 9, _ZERO),
        row("different-context", 1, _ZERO, "pvp"),
    ]
    with ReadOnlyRepository.open_manifest(_MANIFEST) as repo:
        monkeypatch.setattr(repo, "iter_retrieval_stats", lambda: iter(stats))
        monkeypatch.setattr(repo, "entity_ids_with_stats", lambda contexts: {_WEAPON})
        service = SearchService(repo)
        for request in (
            SearchRequest("不带任何异常积累的武器", numeric_conditions=(NumericPredicate("weight", "lt", 4),)),
            SearchRequest("weapons with bleed but no frost or poison"),
        ):
            rejected = service.search(request)
            assert rejected.total == rejected.weak_total == 0 and not rejected.query_conditions["issues"]
        for query, expected_id in (
            ("无异常积累的武器", "complete"),
            ("weapons with bleed excluding poison and frost", "partial"),
            ("武器，有中毒积累但没有流血或冻伤积累", "poison"),
        ):
            found = service.search(SearchRequest(query))
            assert found.ordered_result_ids == [_WEAPON]
            config, = found.groups[0].results[0].matching_configurations
            assert config["stat_id"] == expected_id and config["context"] == "shared"
            assert bool(found.query_conditions["notices"]) is (expected_id == "partial")
        conflict = service.search(SearchRequest("无异常积累的武器", numeric_conditions=(_status("sleep", "gt"),)))
        assert conflict.total == 0 and conflict.query_conditions["issues"]
