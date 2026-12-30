"""Exercise the v0.6.0 fixture adapter through the normal answer and replay gates."""
from __future__ import annotations

from pathlib import Path

import pytest

from elden_rag.answering.provenance import available_search_page
from elden_rag.evaluation.answer_scenarios import _FixtureSearch, _Scenario, _evaluate

pytestmark = pytest.mark.synthetic_contract
SUITE = Path(__file__).parents[3] / "evals/v0.6.0/answer-scenarios.jsonl"


def _read(case_id: str) -> _Scenario:
    for line in SUITE.read_bytes().splitlines():
        case = _Scenario.model_validate_json(line)
        if case.case_id == case_id:
            return case
    raise AssertionError(f"missing fixture {case_id}")


@pytest.mark.parametrize("language", ["zh", "en"])
@pytest.mark.parametrize("relationship", ["same", "mixed"])
def test_route_labels_and_fact_identities_reach_citation_audit(language, relationship):
    case = _read(f"{language}-{relationship}-route")
    original = case.model_dump(mode="json")
    page = _FixtureSearch(case).response
    evidence = page.groups[0].results[0].evidence
    assert [item.evidence_id for item in evidence] == ["a", "b"]
    assert [item.structured_fact["acquisition_id"] for item in evidence] == ["a", "b"]
    assert [item.structured_fact["route_id"] for item in evidence] == [
        "hall", "hall" if relationship == "same" else "garden",
    ]
    for raw, projected in zip(case.evidence, evidence, strict=True):
        assert projected.entity_id == "synthetic:item"
        field = raw.structured_fact["field"]
        assert projected.structured_fact[field] == raw.structured_fact[field]
    result = _evaluate(case)
    assert result["passed"] and result["provider_calls"] == 1
    if relationship == "same":
        assert result["status"] == "ok" and result["verified_links"] == 2
        assert result["citation_coverage"] == 1.0
    else:
        assert result["status"] == "provider_error" and result["error_category"] == "citation_unsupported"
        assert "mixed_acquisition_route" in result["failure_codes"] and result["verified_links"] == 0
    assert case.model_dump(mode="json") == original


@pytest.mark.parametrize("extra", [{"route_id": "hall"}, {"route": "hall"}, {"acquisition_type": "pickup"}])
def test_explicit_record_identity_is_not_rewritten_to_match_a_citation(extra):
    case = _read("zh-same-route")
    item = case.evidence[0]
    item.structured_fact.update(extra, acquisition_id="foreign-record")
    page = _FixtureSearch(case).response
    assert page.groups[0].results[0].evidence[0].structured_fact == item.structured_fact
    approved = available_search_page(page, public_only=False)
    assert not any(e.evidence_id == "a" for e in approved.groups[0].results[0].evidence)


def test_fixture_preserves_an_explicit_entity_and_source():
    case = _read("en-source")
    case.evidence[0].entity_id = "synthetic:other"
    case.evidence[0].source_refs = [{"source_id": "original"}]
    page = _FixtureSearch(case).response
    item, = page.groups[0].results[0].evidence
    assert item.entity_id == "synthetic:other"
    assert item.source_refs == [{"source_id": "original"}]
    assert not available_search_page(page, public_only=False).groups[0].results[0].evidence


@pytest.mark.parametrize("fault", ["single", "duplicate_id", "same_field", "explicit_route", "empty_route"])
def test_only_an_unambiguous_legacy_pair_is_translated(fault):
    case = _read("en-mixed-route")
    first, second = case.evidence
    if fault == "single":
        case.evidence.pop()
    elif fault == "duplicate_id":
        second.evidence_id = first.evidence_id
    elif fault == "same_field":
        second.structured_fact = dict(first.structured_fact)
    elif fault == "explicit_route":
        second.structured_fact["route_id"] = "separate-route"
    else:
        second.structured_fact["acquisition_id"] = " "
    originals = [item.structured_fact.copy() for item in case.evidence]
    evidence = _FixtureSearch(case).response.groups[0].results[0].evidence
    assert [item.structured_fact for item in evidence] == originals


def test_route_conversion_uses_source_fields_independently_of_answers_or_expectations():
    source = _read("en-mixed-route")
    case = _Scenario(
        case_id="renamed", language="en", query=source.query, expected_status="no_evidence",
        evidence=[
            source.evidence[1].model_copy(update={"evidence_id": "prerequisite-proof"}),
            source.evidence[0].model_copy(update={"evidence_id": "place-proof"}),
        ],
    )
    page = _FixtureSearch(case).response
    assert [(item.structured_fact["acquisition_id"], item.structured_fact["route_id"])
            for item in page.groups[0].results[0].evidence] == [
        ("prerequisite-proof", "garden"), ("place-proof", "hall"),
    ]


@pytest.mark.parametrize("language", ["zh", "en"])
@pytest.mark.parametrize("suffix, failure", [
    ("same-setup", None),
    ("mixed-setup", "mixed_equipment_configuration"),
    ("other-version", "mixed_evidence_version"),
])
def test_recorded_observations_audit_the_original_citations_and_keep_search_separate(language, suffix, failure):
    case = _read(f"{language}-{suffix}")
    original = case.model_dump(mode="json")
    result = _evaluate(case)
    assert result["stage"] == "recorded_stat_audit"
    assert result["passed"] and result["provider_calls"] == 1
    if language == "zh":
        # A named lookup cannot infer an owner or a configuration from these observations.
        assert result["search_check"] == {
            "status": "no_evidence", "provider_calls": 0, "evidence_count": 0, "verified": True,
        }
    else:
        assert result["search_check"] == {
            "status": case.expected_status, "provider_calls": 1, "evidence_count": 2, "verified": True,
        }
    if failure:
        assert result["status"] == "provider_error" and result["verified_links"] == 0
        assert failure in result["failure_codes"]
    else:
        assert result["status"] == "ok" and result["verified_links"] == 2
        assert result["citation_coverage"] == 1.0
    assert case.model_dump(mode="json") == original


@pytest.mark.parametrize("change", [
    "single", "duplicate", "repeat_field", "boolean", "unknown", "owner", "source", "stat_id", "dataset", "selection",
])
def test_stat_audit_does_not_reclassify_search_inputs(change):
    from elden_rag.evaluation.answer_scenarios import _recorded_observations

    case = _read("zh-same-setup")
    a, b = case.evidence
    if change == "single":
        case.evidence.pop()
    elif change == "duplicate":
        b.evidence_id = a.evidence_id
    elif change == "repeat_field":
        b.structured_fact["field"] = a.structured_fact["field"]
    elif change == "boolean":
        a.structured_fact["value"] = True
    elif change == "unknown":
        a.structured_fact["field"] = "other"
    elif change == "owner":
        a.entity_id = "synthetic:other"
    elif change == "source":
        a.source_refs = [{"source_id": "explicit"}]
    elif change == "stat_id":
        a.structured_fact["stat_id"] = "another-record"
    elif change == "dataset":
        a.structured_fact["dataset_id"] = "another-library"
    elif change == "selection":
        case.configurations.append({"upgrade_level": 3})
    assert not _recorded_observations(case)


def test_stat_replay_is_independent_of_ids_order_and_expectations():
    case = _read("zh-same-setup")
    case.case_id = "different-id"
    case.evidence.reverse()
    case.expected_citations = ["wrong"]
    original = _evaluate(case)
    assert original["stage"] == "recorded_stat_audit"
    assert not original["passed"] and original["verified_links"] == 2
    case.expected_citations = ["a", "b"]
    case.evidence[0].structured_fact["upgrade_level"] = 9
    changed = _evaluate(case)
    assert not changed["passed"] and changed["verified_links"] == 0
    assert "mixed_equipment_configuration" in changed["failure_codes"]


@pytest.mark.parametrize("lang", ["zh", "en"])
def test_stat_audit_cannot_hide_a_broken_search(monkeypatch, lang):
    from elden_rag.answering import AnswerService

    original = AnswerService.answer

    def corrupted(*args, **kwargs):
        reply = original(*args, **kwargs)
        return reply.model_copy(update={"status": "retrieval_error"})

    monkeypatch.setattr(AnswerService, "answer", corrupted)
    result = _evaluate(_read(f"{lang}-same-setup"))
    assert result["status"] == "ok" and result["verified_links"] == 2
    assert not result["passed"] and not result["search_check"]["verified"]
