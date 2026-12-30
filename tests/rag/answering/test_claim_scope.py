"""A claim may combine facts only within the same applicable scope."""
from __future__ import annotations

import pytest

from elden_rag.answering import AnswerService, FakeProvider, audit_citations, build_evidence_bundle
from elden_rag.domain.answer import Evidence, EvidenceBundle, ProviderOutput


def _fact(key: str, kind: str = "stat", **fields) -> Evidence:
    return Evidence(
        evidence_id=key,
        entity_id="fixture:blade",
        evidence_type=kind,
        structured_fact=fields,
        source_refs=[{"source_id": key, "dataset": "reference"}],
        build_id="fixture",
        game_version="1.1",
        publicly_releasable=True,
    )


def _output(*ids: str, text: str = "Fixture", confidence: str = "supported") -> ProviderOutput:
    return ProviderOutput(
        status="ok", answer=text,
        claims=[{"claim_id": "one", "text": text, "evidence_ids": ids, "confidence": confidence}],
    )


@pytest.mark.parametrize(("axis", "before", "after"), [
    ("form_id", "blade", "hilt"),
    ("affinity", "fire", "lightning"),
    ("upgrade_level", 0, 1),
    ("context", "pve", "pvp"),
    ("unit", "percent", "points"),
])
def test_distinct_configurations_are_not_conflicting_reports_on_one_field(axis, before, after) -> None:
    items = [_fact("a", field="damage", value=5, **{axis: before}),
             _fact("b", field="damage", value=8, **{axis: after})]
    bundle = build_evidence_bundle(items, query="compare")
    assert not bundle.diagnostics["conflicts"]
    assert audit_citations(_output("a"), bundle).passed
    assert audit_citations(_output("b"), bundle).passed
    assert not audit_citations(_output("a", "b", confidence="qualified"), bundle).passed


def test_a_claim_cannot_mix_fields_from_different_configurations_even_when_qualified() -> None:
    first = _fact("a", field="damage", value=8, upgrade_level=0, context="pve")
    second = _fact("b", field="fp_cost", value=1, upgrade_level=1, context="pve")
    bundle = build_evidence_bundle([first, second], query="damage and cost")
    failure = audit_citations(_output("a", "b", confidence="qualified"), bundle)
    assert "mixed_equipment_configuration" in failure.failure_codes
    same = _fact("c", field="fp_cost", value=1, upgrade_level=0, context="pve")
    bundle = build_evidence_bundle([first, same], query="damage and cost")
    assert audit_citations(_output("a", "c"), bundle).passed


def test_location_and_prerequisite_must_belong_to_the_same_route() -> None:
    camp = _fact("a", "acquisition", acquisition_id="camp", location="北营", field="location")
    cave = _fact("b", "acquisition", acquisition_id="cave", prerequisites=["钥匙"], field="prerequisites")
    bundle = build_evidence_bundle([camp, cave], query="获取位置和前置")
    assert not bundle.diagnostics["conflicts"]
    assert audit_citations(_output("a"), bundle).passed
    assert "mixed_acquisition_route" in audit_citations(_output("a", "b"), bundle).failure_codes
    same = _fact("c", "acquisition", acquisition_id="camp", prerequisites=["钥匙"], field="prerequisites")
    assert audit_citations(_output("a", "c"), build_evidence_bundle([camp, same], query="获取")).passed


@pytest.mark.parametrize("confidence", ["supported", "qualified", "uncertain"])
def test_one_claim_cannot_attach_another_items_route_to_an_equipment_stat(confidence: str) -> None:
    stat = _fact("stat", weight=4, context="pve")
    shop = _fact("shop", "acquisition", acquisition_id="s", location="shop")
    cave = _fact("cave", "acquisition", acquisition_id="c", location="cave").model_copy(
        update={"entity_id": "fixture:other"}
    )
    bundle = build_evidence_bundle([stat, shop, cave], query="weight and location")
    mixed = audit_citations(_output("stat", "cave", confidence=confidence), bundle)
    assert "mixed_condition_subject" in mixed.failure_codes
    assert audit_citations(_output("stat", "shop", confidence=confidence), bundle).passed
    comparison = ProviderOutput(
        status="ok", answer="Separate facts.",
        claims=[
            {"claim_id": "blade", "text": "Blade weight 4.", "evidence_ids": ["stat"]},
            {"claim_id": "other", "text": "Another item is in the cave.", "evidence_ids": ["cave"]},
        ],
    )
    assert audit_citations(comparison, bundle).passed


def test_intersecting_owners_do_not_prove_the_stat_and_route_incompatible() -> None:
    stat = _fact("stat", weight=4)
    shop = _fact("shop", "acquisition", acquisition_id="shop", location="market").model_copy(
        update={"entity_id": None, "entity_ids": ("fixture:blade", "fixture:other")}
    )
    bundle = build_evidence_bundle([stat, shop], query="weight and location")
    assert audit_citations(_output("stat", "shop"), bundle).passed


def test_non_equipment_context_does_not_create_a_false_subject_conflict() -> None:
    location = _fact("location", "location", context="village", field="area")
    shop = _fact("shop", "acquisition", acquisition_id="shop", location="village").model_copy(
        update={"entity_id": "fixture:other"}
    )
    bundle = build_evidence_bundle([location, shop], query="where?")
    assert audit_citations(_output("location", "shop"), bundle).passed


@pytest.mark.parametrize("field", ["data_version", "game_version"])
def test_claim_cannot_join_versions_of_the_same_entity(field: str) -> None:
    left = _fact("a", field="damage", value=8).model_copy(update={field: "v1"})
    right = _fact("b", field="weight", value=1).model_copy(update={field: "v2"})
    bundle = build_evidence_bundle([left, right], query="组合")
    assert "mixed_evidence_version" in audit_citations(_output("a", "b"), bundle).failure_codes


def test_explicit_dataset_ids_are_checked_but_multiple_reference_sources_are_valid() -> None:
    left = _fact("a", field="damage", value=8, dataset_id="alpha")
    right = _fact("b", field="weight", value=1, dataset_id="beta")
    bundle = build_evidence_bundle([left, right], query="组合")
    assert "mixed_evidence_dataset" in audit_citations(_output("a", "b"), bundle).failure_codes
    known = bundle.model_copy(update={"diagnostics": {"dataset_id": "alpha"}})
    assert audit_citations(_output("a"), known).passed
    assert not audit_citations(_output("b"), known).passed


def test_missing_conflict_variant_short_circuits_when_only_partial_evidence_fits() -> None:
    bundle = build_evidence_bundle([
        _fact("a", field="damage", value=5),
        _fact("b", field="damage", value=8),
    ], query="which value", max_evidence=1)
    assert bundle.status == "insufficient_evidence"
    assert bundle.diagnostics["insufficient_reason"] == "incomplete_conflict"
    result = AnswerService(FakeProvider()).answer(bundle)
    assert not result.generation_diagnostics["provider_invoked"]
    assert not audit_citations(_output("a"), bundle).passed


def test_equal_copies_of_a_conflict_variant_need_only_one_visible_citation() -> None:
    items = [_fact("a", field="weight", value=1),
             _fact("b", field="weight", value=1),
             _fact("c", field="weight", value=2)]
    bundle = build_evidence_bundle(items, query="which value")
    assert bundle.status == "ready"
    assert bundle.evidence_ids == ("a", "c")
    assert audit_citations(_output("a", "c", confidence="uncertain"), bundle).passed
    assert not audit_citations(_output("a", "c"), bundle).passed


@pytest.mark.parametrize(("value", "claim"), [
    (-2.5, "weight 2.5"), (2.5, "重量 25"), (0, "weight 1"), (12, "重量 1.2"),
])
def test_strict_support_distinguishes_signs_decimals_and_metadata_numbers(value, claim: str) -> None:
    item = _fact("a", field="weight", value=value, stat_id="stat:1")
    bundle = build_evidence_bundle([item], query="what is the weight")
    assert not audit_citations(_output("a", text=claim), bundle, strict_text_support=True).passed
    assert audit_citations(_output("a", text=f"weight {value}"), bundle, strict_text_support=True).passed


def test_duplicate_claim_identifiers_prevent_unambiguous_linking() -> None:
    bundle = build_evidence_bundle([_fact("a", field="weight", value=1)], query="weight")
    output = _output("a")
    duplicate = output.model_copy(update={"claims": output.claims + output.claims})
    assert "duplicate_claim_id" in audit_citations(duplicate, bundle).failure_codes


def test_explicitly_ineligible_bundle_cannot_pass_offline_citation_checks() -> None:
    bundle = EvidenceBundle(bundle_id="x", query="问答", build_id="fixture", status="insufficient_evidence",
                            evidence=(_fact("a", field="weight", value=1),))
    assert "ineligible_bundle" in audit_citations(_output("a"), bundle).failure_codes


def _stat_hit(*items: Evidence, configs: list[dict]) -> dict:
    return {"query": "damage", "build_id": "fixture", "groups": [{"results": [
        {"entity_id": "fixture:blade", "evidence": items, "matching_configurations": configs},
    ]}]}


@pytest.mark.parametrize("change", [
    {"entity_id": "fixture:other"}, {"stat_id": "wrong"}, {"stat_id": None},
    {"context": "pvp"}, {"affinity": "blood"}, {"upgrade_level": 1}, {"form_id": "other"},
])
def test_observed_stat_must_match_selected_configuration(change) -> None:
    fact = dict(stat_id="s", context="pve", upgrade_level=0, affinity="fire", form_id="sword")
    item = _fact("a", field="damage", value=8, **fact)
    source = _stat_hit(item, configs=[{**fact, **change}])
    bundle = build_evidence_bundle(source)
    assert bundle.status == "no_evidence"
    assert bundle.diagnostics["audit"][0]["reason"] == "configuration_mismatch"


@pytest.mark.parametrize("change", [
    {"upgrade_level": False}, {"upgrade_level": 0.0}, {"values": {"weight": 5}},
    {"values": {"requirements": {"strength": 12}}}, {"values": {"status_buildup": {"bleed": False}}},
    {"values": "unknown"}, {"unknown": True},
])
def test_observed_row_must_still_describe_the_measurements_being_cited(change) -> None:
    axes = dict(stat_id="s", context="pve", upgrade_level=0, affinity="fire")
    values = dict(weight=4, requirements={"strength": 10}, status_buildup={"bleed": 0})
    item = _fact("a", **axes, **values)
    row = dict(axes, values=values)
    assert build_evidence_bundle(_stat_hit(item, configs=[row])).status == "ready"
    assert build_evidence_bundle(_stat_hit(item, configs=[{**row, **change}])).status == "no_evidence"


def test_detail_without_stat_id_cannot_attest_ownership_of_stat_evidence() -> None:
    item = _fact("a", field="weight", value=1, context="pve")
    bundle = build_evidence_bundle(_stat_hit(item, configs=[{"context": "pve"}]))
    assert bundle.status == "no_evidence"


def test_selected_variant_configuration_keeps_only_verified_stat_row() -> None:
    match = _fact("a", stat_id="s", field="weight", value=1, context="pve").model_copy(
        update={"entity_id": "fixture:variant"}
    )
    other = _fact("b", stat_id="s2", field="weight", value=2, context="pve")
    configs = [{"stat_id": "s", "entity_id": "fixture:variant", "context": "pve", "affinity": None}]
    bundle = build_evidence_bundle(_stat_hit(match, other, configs=configs))
    assert bundle.status == "ready"
    assert bundle.evidence_ids == ("a",)
    assert bundle.evidence[0].entity_id == "fixture:variant"


def test_malformed_result_cannot_drop_ownership_context_and_retry() -> None:
    item = _fact("a", field="damage", value=8).model_copy(
        update={"entity_id": None, "entity_ids": ("fixture:other",)}
    )
    for value in (item, item.model_dump(mode="python")):
        bundle = build_evidence_bundle(_stat_hit(value, configs=[]))
        assert bundle.status == "no_evidence"
        assert bundle.diagnostics["audit"][0]["reason"] == "invalid_evidence"
