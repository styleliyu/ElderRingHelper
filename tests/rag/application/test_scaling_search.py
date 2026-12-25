from __future__ import annotations

from pathlib import Path
from types import SimpleNamespace

import pytest

from elden_rag.application import SearchService
from elden_rag.domain.weapon_scaling import ScalingUnavailable
from elden_rag.retrieval import SearchRequest
from elden_rag.retrieval.structured import StructuredRetriever
from elden_rag.storage import ReadOnlyRepository


FIXTURE = Path(__file__).resolve().parents[2] / "fixtures/synthetic_release/release-manifest.json"
WEAPON = "demo:weapon:ember-blade"


def _row():
    return {
        "context": "shared", "upgrade_level": 25, "affinity": "heavy", "is_max_upgrade": True,
        "branches": [0], "values": {"weight": 4.0},
        "scaling_source_id": "er:mechanic:vanilla-weapon-scaling", "scaling_revision": "sha256:" + "a" * 64,
        "scaling_grades": {"faith": "S"}, "scaling_coefficients": {"faith": 1.75},
        "scaling_thresholds": {"faith": {"record_id": "100", "minimum": 175, "exclusive_upper": None}},
    }


@pytest.mark.parametrize("query", [
    "满强化信仰补正S且重量小于5的武器",
    "weapons with S faith scaling at max upgrade and weight < 5",
])
def test_scaling_uses_source_rows_before_ranking(query, monkeypatch):
    def unexpected(*args, **kwargs):
        pytest.fail("aggregated stats do not establish a scaling grade")

    def verified(**kwargs):
        assert WEAPON in kwargs["entity_ids"]
        assert kwargs["selected"] == {"upgrade_level": "max", "scaling.faith": "S"}
        assert kwargs["include_configurations"] is True
        assert kwargs["branches"][0][0].field == "weight"
        return {WEAPON: (_row(),), "other": (_row(),)}, frozenset({WEAPON})

    monkeypatch.setattr(StructuredRetriever, "matching_configurations", unexpected)
    with ReadOnlyRepository.open_manifest(FIXTURE) as repo:
        service = SearchService(repo)
        service.quest_projection_repository = SimpleNamespace(
            matching_equipment_configurations=verified, get_entities_many=lambda _: {},
        )
        result = service.search(SearchRequest(query))
        assert result.ordered_result_ids == [WEAPON]
        shown, = result.groups[0].results[0].matching_configurations
        assert shown["scaling_grades"] == {"faith": "S"}
        assert shown["is_max_upgrade"]
        assert shown["values"]["weight"] == 4
        assert shown["branches"] == [0]


@pytest.mark.parametrize(("code", "phrase"), [
    (None, "no verified upgrade data"),
    ("unsupported_scaling_grade", "grade is absent"),
    ("no_unique_scaling_table", "could not be verified"),
    ("unverified_equipment_rows", "lacks verified"),
])
def test_uncertain_configuration_does_not_fall_through_to_text_or_expose_internal_errors(code, phrase):
    def unavailable(**kwargs):
        raise ScalingUnavailable(code)

    with ReadOnlyRepository.open_manifest(FIXTURE) as repo:
        service = SearchService(repo)
        if code:
            service.quest_projection_repository = SimpleNamespace(matching_equipment_configurations=unavailable)
        result = service.search(SearchRequest("信仰补正S的武器"))
        assert result.status == "ambiguous" and not result.groups and not result.weak_results
        assert phrase in result.query_conditions["issues_en"][0]
        assert result.query_conditions["issues"] == result.query_plan["diagnostics"]["query_conditions"]["issues"]
        assert not code or code not in result.model_dump_json()


@pytest.mark.parametrize("invalid", [
    {"scaling_thresholds": None}, {"is_max_upgrade": False}, {"scaling_grades": {}},
])
def test_unsubstantiated_scaling_rows_are_not_shown(invalid):
    def unverified(**kwargs):
        return {WEAPON: (_row() | invalid,)}, frozenset({WEAPON})

    with ReadOnlyRepository.open_manifest(FIXTURE) as repo:
        service = SearchService(repo)
        service.quest_projection_repository = SimpleNamespace(matching_equipment_configurations=unverified)
        result = service.search(SearchRequest("满强化信仰补正S的武器"))
        assert not result.groups and not result.weak_results


@pytest.mark.parametrize("query", ["信仰补正S的武器", "weapons with S faith scaling at max upgrade"])
def test_guide_grade_queries_explain_missing_data_and_allow_text_retry(query):
    with ReadOnlyRepository.open_manifest(FIXTURE) as repo:
        repo.is_mod_guide = True
        service = SearchService(repo)
        result = service.search(SearchRequest(query))
        assert result.status == "ambiguous" and not result.groups and not result.weak_results
        assert result.query_conditions["equipment"]["scaling.faith"] == "S"
        assert "no verified upgrade data" in result.query_conditions["issues_en"][0]
        retry = service.search(SearchRequest(query, automatic_conditions=False))
        assert not retry.query_conditions.get("issues")
        assert not retry.query_conditions.get("equipment")
