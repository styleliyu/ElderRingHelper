"""Counterexamples to treating citation presence as proof of the prose."""
from __future__ import annotations

import pytest

from elden_rag.answering import AnswerService, FakeProvider, audit_citations, build_evidence_bundle
from elden_rag.domain.answer import Evidence, EvidenceBundle, ProviderOutput


def _fact(key: str, field: str, value: int | float, **extra) -> Evidence:
    return Evidence(
        evidence_id=key, entity_id="sample", evidence_type="stat", build_id="fixture",
        structured_fact={"field": field, "value": value, **extra},
        source_refs=[{"source_id": "ref:" + key}], publicly_releasable=True,
    )


def _output(
    text: str, *ids: str, answer: str | None = None, confidence: str = "supported",
) -> ProviderOutput:
    return ProviderOutput(
        status="ok", answer=answer or text,
        claims=[{"claim_id": "one", "text": text, "evidence_ids": ids, "confidence": confidence}],
    )


def _strict(payload: ProviderOutput, *items: Evidence):
    return audit_citations(payload, build_evidence_bundle(items, query="details"), strict_text_support=True)


@pytest.mark.parametrize("field,claim,answer", [
    ("重量", "重量是 4.5。", "重量是 45。"),
    ("cost", "Cost is 4.5.", "Cost: −4.5."),
])
def test_provider_cannot_replace_a_verified_amount_in_its_final_answer(field, claim, answer) -> None:
    class Provider(FakeProvider):
        def generate(self, bundle: EvidenceBundle, *, timeout_seconds=None):
            return _output(claim, "a", answer=answer).model_dump()

    bundle = build_evidence_bundle([_fact("a", field, 4.5)], query="value")
    response = AnswerService(Provider(), citation_policy={"strict_text_support": True}).answer(bundle)
    assert response.status == "provider_error"
    assert response.error.category == "citation_unsupported"
    assert response.answer is None and not response.claims and response.fallback
    assert answer not in response.model_dump_json()
    audit = response.generation_diagnostics["citation_audit"]
    assert "answer_not_supported_by_claims" in audit["failure_codes"]


@pytest.mark.parametrize("field,text", [
    ("重量", "两条记录对重量的说法分别为 3 和 6。"),
    ("weight", "Reported weights conflict: 3 versus 6."),
])
def test_a_qualified_claim_can_present_both_values_without_merging_sources(field, text) -> None:
    items = [_fact("a", field, 3), _fact("b", field, 6)]
    result = _strict(_output(text, "a", "b", confidence="qualified"), *items)
    assert result.passed and result.review_required
    assert _strict(_output(text, "a", confidence="qualified"), *items).passed is False
    fabricated = _output(text.replace("6", "8"), "a", "b", confidence="qualified")
    assert not _strict(fabricated, *items).passed


def test_joint_claim_checks_each_named_field_and_not_just_the_set_of_numbers() -> None:
    items = [_fact("a", "cost", 4), _fact("b", "weight", 8)]
    valid = _output("Cost 4, weight 8.", "a", "b")
    swapped = _output("Cost 8, weight 4.", "a", "b")
    assert _strict(valid, *items).passed
    assert not _strict(swapped, *items).passed
    assert not _strict(valid.model_copy(update={"answer": swapped.answer}), *items).passed


def test_strict_support_excludes_record_numbers_and_digits_in_schema_keys() -> None:
    item = _fact("a", "weight", 8, record_ids=["row:9"], release="10", field11=True)
    assert _strict(_output("weight 8", "a"), item).passed
    for amount in (9, 10, 11):
        assert not _strict(_output(f"weight {amount}", "a"), item).passed


def test_metadata_or_another_property_does_not_attest_the_requested_value() -> None:
    item = _fact("a", "weight", 8, upgrade_level=12)
    assert not _strict(_output("Weight is 12.", "a"), item).passed
    assert _strict(_output("At +12, weight is 8.", "a"), item).passed


def test_normalized_decimal_thousands_and_list_markup_do_not_introduce_numbers() -> None:
    item = _fact("a", "cost", 1200)
    result = _strict(_output("Cost: 1,200.", "a", answer="1. Cost: １２００.００."), item)
    assert result.passed


def test_a_matching_article_alone_does_not_support_an_unrelated_statement() -> None:
    item = Evidence(
        evidence_id="a", entity_id="sample", evidence_type="description", build_id="fixture",
        text="The village is tranquil.", source_refs=[{"source_id": "fixture"}], publicly_releasable=True,
    )
    assert not _strict(_output("The weapon is cursed.", "a"), item).passed
    assert _strict(_output("A tranquil village.", "a"), item).passed


def test_structural_support_is_always_distinguished_from_semantic_review() -> None:
    bundle = build_evidence_bundle([_fact("a", "weight", 8)], query="weight")
    audit = audit_citations(_output("The artifact is light.", "a"), bundle)
    assert audit.passed
    assert audit.review_required


@pytest.mark.parametrize("field,correct,wrong", [
    ("weight", "Weight is -3.5.", "Weight is 3.5."),
    ("重量", "重量：−3.50。", "重量为 35。"),
    ("cost", "cost = -3.5", "cost: -3"),
])
def test_default_checks_direct_contradictions_in_both_claim_and_answer(field, correct, wrong) -> None:
    bundle = build_evidence_bundle([_fact("a", field, -3.5)], query="value")
    assert audit_citations(_output(correct, "a"), bundle).passed
    claim = audit_citations(_output(wrong, "a", answer=correct), bundle)
    answer = audit_citations(_output(correct, "a", answer=wrong), bundle)
    assert "claim_contradicts_stat_value" in claim.failure_codes
    assert "answer_contradicts_stat_value" in answer.failure_codes


@pytest.mark.parametrize("text,extra", [
    ("Cost is 7.", {}),
    ("Weight is 7 or less.", {}),
    ("At +2 weight is 7.", {"upgrade_level": 3}),
    ("Weight is 7%", {}),
    ("Weight is 7.", {"unit": "kg"}),
    ("Weight is 7.", {"scale": 0.1}),
    ("Weight is 7,000.", {}),
    ("Weight is 7.", {"text_unit": "grams"}),
    ("Weight is 7².", {}),
])
def test_ambiguous_or_converted_amounts_require_review_without_automatic_blocking(text, extra) -> None:
    bundle = build_evidence_bundle([_fact("a", "weight", 70, **extra)], query="value")
    result = audit_citations(_output(text, "a"), bundle)
    assert result.passed and result.review_required


@pytest.mark.parametrize("axis,low,high", [
    ("unit", "grams", "kg"),
    ("upgrade_level", 1, 12),
    ("affinity", "fire", "ice"),
])
def test_multiple_configurations_in_separate_claims_do_not_create_a_single_assertion(axis, low, high) -> None:
    items = [_fact("a", "weight", 8, **{axis: low}), _fact("b", "weight", 9, **{axis: high})]
    bundle = build_evidence_bundle(items, query="compare")
    output = ProviderOutput(
        status="ok", answer="Weight is 9.",
        claims=[
            {"claim_id": "first", "text": "Weight is 8.", "evidence_ids": ["a"]},
            {"claim_id": "second", "text": "Weight is 9.", "evidence_ids": ["b"]},
        ],
    )
    result = audit_citations(output, bundle)
    assert result.passed and result.review_required


@pytest.mark.parametrize("field,label", [
    ("weight", "重量"),
    ("weight", "Weight"),
    ("fp_cost", "专注值消耗"),
    ("stamina_cost", "Stamina cost"),
])
def test_literal_value_matches_a_projected_numeric_property_in_either_language(field, label) -> None:
    row = {"context": "pve", "upgrade_level": 7, "stat_id": "s", "requirements": {"strength": 7}, field: 4}
    item = _fact("a", field, 4).model_copy(update={"structured_fact": row})
    bundle = build_evidence_bundle([item], query="amount")
    valid = _output(f"{label}: 4", "a")
    invalid = _output(f"{label}: 7", "a")
    assert audit_citations(valid, bundle).passed
    assert _strict(valid, item).passed
    assert not audit_citations(invalid, bundle).passed
    assert not _strict(invalid, item).passed


def test_bilingual_support_for_field_value_records_is_limited_to_the_actual_property() -> None:
    item = _fact("a", "weight", 4)
    assert _strict(_output("重量为 4。", "a"), item).passed
    assert not _strict(_output("精力消耗为 4。", "a"), item).passed


@pytest.mark.parametrize("extra", [{"unit": "kg"}, {"weight": None}, {"scale": 100}, {"value": 7}])
def test_unfamiliar_projected_stat_shapes_do_not_imply_a_contradiction(extra) -> None:
    item = _fact("a", "weight", 4).model_copy(update={"structured_fact": {"weight": 4, **extra}})
    bundle = build_evidence_bundle([item], query="weight")
    assert audit_citations(_output("Weight: 7", "a"), bundle).passed
