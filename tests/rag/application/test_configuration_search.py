from __future__ import annotations

from functools import partial
from pathlib import Path
from types import SimpleNamespace

import pytest

from elden_rag.application import SearchService
from elden_rag.retrieval import SearchRequest
from elden_rag.retrieval.conditions import NumericPredicate, parse_conditions
from elden_rag.storage import ReadOnlyRepository
from elden_rag.storage.detail_repository import DetailReadOnlyRepository


FIXTURE = Path(__file__).resolve().parents[2] / "fixtures/synthetic_release/release-manifest.json"
WEAPON = "demo:weapon:ember-blade"


def _row(affinity, level, *, weight=4, bleed=45, frost=0):
    return {
        "affinity": affinity, "upgrade_level": level, "weight": weight,
        "status_buildup": {"bleed": bleed, "frost": frost},
    }


def _detail(standard, pvp=()):
    records = tuple({
        "entity_id": WEAPON, "context": context, "detail_kind": "weapon",
        "computed": {"equipment": {"rows": rows}},
    } for context, rows in (("shared", standard), ("pvp", pvp)))

    detail = SimpleNamespace(
        public_only=False, build_id="demo", _overlay_mode=True,
        _connection=SimpleNamespace(execute=lambda *_: [(WEAPON,)]),
        get_entities_many=lambda ids: {},
        prepared_equipment_filtering=False,
        detail_records_for_entities=lambda ids: {WEAPON: records} if WEAPON in ids else {},
    )
    detail.matching_equipment_configurations = partial(
        DetailReadOnlyRepository.matching_equipment_configurations, detail,
    )
    return detail


def test_selected_configuration_must_satisfy_all_bounds_before_display_cap():
    rows = [_row("standard", i) for i in range(14)]
    rows += [_row("blood", 11, weight=7), _row("blood", 12, weight=4, bleed=10),
             _row("cold", 12, weight=4, frost=20), _row("cold", 13, frost=0)]
    with ReadOnlyRepository.open_manifest(FIXTURE) as repo:
        service = SearchService(repo)
        service.quest_projection_repository = _detail(rows, [_row("blood", 12, weight=3, bleed=45)])
        result = service.search(SearchRequest("血质变强化+12，重量小于5并且出血大于30的武器"))
        assert result.total == result.weak_total == 0
        match = service.search(SearchRequest(
            "cold affinity +12 weapons with bleed >= 40",
            numeric_conditions=(NumericPredicate("weight", "lt", 5),),
            condition_branches=((NumericPredicate("status_buildup.frost", "gt", 15),),),
        ))
        assert match.ordered_result_ids == [WEAPON]
        config, = match.groups[0].results[0].matching_configurations
        assert (config["context"], config["affinity"], config["upgrade_level"]) == ("shared", "cold", 12)
        assert config["manual_branches"] == [0]
        assert config["values"]["weight"] == 4
        wrong_level = service.search(SearchRequest("寒冷质变强化+13，冻伤大于15的武器"))
        assert wrong_level.total == 0
        pvp = service.search(SearchRequest("血质变强化+12，重量小于5并且出血大于30的武器", stat_context="pvp"))
        assert pvp.ordered_result_ids == [WEAPON]


@pytest.mark.parametrize("query", [
    "血质变和寒冷质变的武器", "强化+15或强化+20的武器", "回火质变的武器",
    "weapons with unknown affinity and weight <= 10", "强化等级至少12的武器",
])
def test_configuration_conflicts_and_unsupported_dimensions_require_clarification(query):
    assert parse_conditions(query).issues


def test_explicit_configuration_without_numbers_and_cancellation():
    requested = parse_conditions("厚重质变且未强化的武器")
    assert requested.as_dict()["equipment"] == {"affinity": "heavy", "upgrade_level": 0}
    assert {item["id"] for item in requested.applied} >= {"equipment:affinity", "equipment:level"}
    assert parse_conditions("厚重质变且未强化的武器", ignored=("equipment:affinity",)).as_dict()[
        "equipment"
    ] == {"upgrade_level": 0}
    assert not parse_conditions("旧时代的护符+1").applied
    with ReadOnlyRepository.open_manifest(FIXTURE) as repo:
        service = SearchService(repo)
        service.quest_projection_repository = _detail([_row("heavy", 0), _row("heavy", 1)])
        match = service.search(SearchRequest("厚重质变且未强化的武器"))
        assert match.ordered_result_ids == [WEAPON]
        assert len(match.groups[0].results[0].matching_configurations) == 1
        wrong_level = service.search(SearchRequest("厚重质变且强化+2的武器"))
        assert wrong_level.total == 0


@pytest.mark.parametrize("query", [
    "厚重 焰星短刃 +12，重量小于5", "Heavy Emberstar Blade +12 with weight under 5",
])
def test_shorthand_matches_one_named_row_before_limiting_or_folding(query):
    rows = [_row("standard", level) for level in range(20)]
    rows.extend((_row("heavy", 11), _row("heavy", 12, weight=8), _row("keen", 12)))
    with ReadOnlyRepository.open_manifest(FIXTURE) as repo:
        service = SearchService(repo)
        service.quest_projection_repository = _detail(rows, [_row("heavy", 12)])
        missing = service.search(SearchRequest(query))
        assert missing.total == missing.weak_total == 0
        assert "equipment_subjects" in missing.query_conditions
        service.quest_projection_repository = _detail([*rows, _row("heavy", 12)])
        result = service.search(SearchRequest(query, limit=1))
        assert result.ordered_result_ids == [WEAPON]
        config, = result.groups[0].results[0].matching_configurations
        assert (config["affinity"], config["upgrade_level"], config["context"]) == ("heavy", 12, "shared")
        assert config["entity_id"] == WEAPON and config["values"]["weight"] == 4


def test_detail_adapter_cannot_add_out_of_selection_affinities_or_upgrade_levels():
    from elden_rag.application.configuration_search import ConfigurationMatches, ConfigurationQuery

    request = SearchRequest("厚重 大剑 +12")
    query = ConfigurationQuery.from_request(request, parse_conditions(request.query).as_dict())
    rows = [
        dict(row, context="shared", branches=[]) for row in (
            _row("heavy", 11), _row("cold", 12), _row("heavy", 12), _row("heavy", "12"),
        )
    ]
    rows.append(dict(_row("heavy", 12), context="pvp", branches=[]))
    structured = SimpleNamespace(
        eligible_entity_ids=lambda _: frozenset({"main", "variant"}),
        entity_metadata=lambda _: {},
        matching_configurations=lambda *_: {},
    )
    detail = SimpleNamespace(matching_equipment_configurations=lambda **_: (
        {"main": rows[:2], "variant": rows, "foreign": rows}, frozenset({"main", "variant", "foreign"}),
    ))
    matches = ConfigurationMatches(query, detail)
    matches.find(request, structured)
    assert set(matches.rows) == {"variant"}
    row, = matches.rows["variant"]
    assert row["affinity"] == "heavy" and row["upgrade_level"] == 12


@pytest.mark.parametrize("paired", [True, False])
def test_mod_form_proves_only_its_own_null_axis_and_preserves_the_evidence_lookup_key(paired):
    from elden_rag.application.configuration_search import ConfigurationMatches, ConfigurationQuery

    request = SearchRequest("厚重 大剑 +12")
    query = ConfigurationQuery.from_request(request, parse_conditions(request.query).as_dict())
    members = {
        "main": {"form_id": "affinity:standard", "identity_primary": True},
        "variant": {"form_id": "affinity:厚重"},
        "other": {"form_id": "affinity:keen"},
        "unknown": {"form_id": None, "name_zh": "厚重大剑"},
    }
    records = {
        "main": [_row("heavy", 12)],  # An aggregate copy, owned by the variant.
        "variant": [_row(None, 11), _row(None, 12), _row("keen", 12)],
        "other": [_row(None, 12)],
        "unknown": [_row(None, 12)],
    }
    structured = SimpleNamespace(
        repository=SimpleNamespace(public_only=False, build_id="v1", manifest={"database_sha256": "same"}),
        eligible_entity_ids=lambda _: frozenset(members),
        entity_metadata=lambda eid: dict(members[eid], identity_id="family", entity_type="weapon"),
        matching_configurations=lambda *_: {},
    )

    def equipment(*, entity_ids, selected, **kwargs):
        return {
            eid: tuple(dict(row, context="shared", branches=[]) for row in records[eid]
                       if all(row[k] == v for k, v in selected.items()))
            for eid in entity_ids
        }, entity_ids

    detail = SimpleNamespace(
        public_only=False, matching_equipment_configurations=equipment,
        manifest={"rag_baseline": {"build_id": "v1", "database_sha256": "same" if paired else "different"}},
    )
    matches = ConfigurationMatches(query, detail)
    matches.find(request, structured)
    if paired:
        assert set(matches.rows) == {"variant"}
        row, = matches.rows["variant"]
        assert row["affinity"] is None and row["form_affinity"] == "heavy" and row["upgrade_level"] == 12
        assert "form_affinity" not in records["variant"][1]
    else:
        # Even the aggregate copy under the primary is from the wrong release.
        assert not matches.rows


@pytest.mark.parametrize("change", ["build", "database", "manifest", "detail_build", "unbound", "public", "shared"])
def test_upgrade_selection_never_reads_a_foreign_or_private_configuration_projection(change):
    def forbidden(**_):
        pytest.fail("a restricted or mismatched projection must not be consulted")

    with ReadOnlyRepository.open_manifest(FIXTURE) as repo:
        baseline = {"build_id": repo.build_id, "database_sha256": repo.manifest["database_sha256"]}
        manifest = {"active_build_id": "detail", "rag_baseline": baseline}
        if change == "build":
            baseline["build_id"] = "other"
        elif change == "database":
            baseline["database_sha256"] = "unrelated"
        elif change == "manifest":
            baseline["manifest_sha256"] = "stale"
        elif change == "detail_build":
            manifest["active_build_id"] = "previous"
        elif change == "unbound":
            del manifest["rag_baseline"]
        detail = SimpleNamespace(build_id="detail", public_only=change == "public", manifest=manifest,
                                 matching_equipment_configurations=forbidden, get_entities_many=lambda _: {})
        service = SearchService(repo)
        service.quest_projection_repository = detail
        result = service.search(SearchRequest("焰星短刃+12面板", allow_local_descriptions=change != "shared"))
        assert not result.groups and not result.weak_results
        assert result.query_conditions["equipment_subjects"] == ["焰星短刃"]
        if change == "shared":
            assert "公开" in result.query_conditions["issues"][0]
            assert "public" in result.query_conditions["issues_en"][0]
        else:
            assert "+12" in result.query_conditions["notices_en"][-1]


def test_status_build_has_a_measurable_meaning_and_innate_does_not_use_infused_rows():
    parsed = parse_conditions("出血流武器")
    assert parsed.branches == ((NumericPredicate("status_buildup.bleed", "gt", 0),),)
    assert parsed.notices
    assert not parse_conditions("出血流适合的护符").branches
    with ReadOnlyRepository.open_manifest(FIXTURE) as repo:
        service = SearchService(repo)
        service.quest_projection_repository = _detail([
            _row("standard", 0, bleed=0), _row("blood", 0, bleed=35), _row("standard", 2, bleed=15),
        ])
        assert service.search(SearchRequest("自带出血的武器")).total == 0
        service.quest_projection_repository = _detail([_row("standard", 0, bleed=30)])
        assert service.search(SearchRequest("自带出血的武器")).ordered_result_ids == [WEAPON]


@pytest.mark.parametrize("route", [False, True])
def test_deferred_equipment_only_decodes_variants_that_can_appear_on_a_card(route):
    from elden_rag.application.condition_candidates import condition_candidates
    from elden_rag.application.configuration_search import ConfigurationMatches, ConfigurationQuery

    requested = []
    metadata = {
        name: dict(entity_type="weapon", identity_id=name[0], identity_primary=name.endswith("main"))
        for name in ("a-main", "a-alt", "b-main", "b-alt", "c-main", "c-alt")
    }

    def read(*, entity_ids, include_configurations, **_):
        assert include_configurations
        requested.append(entity_ids)
        rows = {
            eid: tuple(dict(branches=[], stat_id=eid, upgrade_level=i) for i in range(8 if eid == "a-main" else 1))
            for eid in sorted(entity_ids)
        }
        return rows, entity_ids

    configs = ConfigurationMatches(
        ConfigurationQuery.from_request(SearchRequest("weapons"), {}),
        SimpleNamespace(matching_equipment_configurations=read),
        rows={name: () for name in metadata}, deferred=set(metadata),
    )
    candidates, total = condition_candidates(
        SimpleNamespace(entity_metadata=metadata.__getitem__), configurations=configs,
        routes=SimpleNamespace(by_owner={name: ("chest",) for name in metadata}) if route else None,
        build_id="demo", limit=2,
    )
    assert total == 3 and [c.entity_id for c in candidates] == ["a-main", "b-main"]
    assert requested == ([{"a-main", "b-main"}] if route else [{"a-main", "b-main"}, {"b-alt"}])
    assert configs.siblings == ({} if route else {"b-main": ("b-alt",)})
    assert {name for name, rows in configs.rows.items() if rows} == set().union(*requested)
