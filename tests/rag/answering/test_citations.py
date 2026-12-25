from __future__ import annotations

from pathlib import Path
from typing import Any

import pytest
from jsonschema import Draft202012Validator

from elden_rag.answering import (
    AnswerService,
    BaseAnswerProvider,
    CitationAuditPolicy,
    FakeMode,
    FakeProvider,
    audit_citations,
)
from elden_rag.answering.citations import CitationAuditError, validate_citations
from elden_rag.application import SearchResponse
from elden_rag.application.search_service import EvidenceView, ResultGroup, ResultPreview, ResultView
from elden_rag.domain.answer import Evidence, EvidenceBundle, ModelMetadata, ProviderOutput
from elden_rag.evaluation.answer_metrics import (
    evaluate_answer_case,
    macro_answer_metrics,
)


ROOT = Path(__file__).resolve().parents[3]
ACCEPTANCE_SCHEMA = ROOT / "schemas" / "rag" / "p3-acceptance.schema.json"
ACCEPTANCE_SET = ROOT / "evals" / "p3" / "acceptance.jsonl"


def _evidence(
    evidence_id: str = "evidence:fixture:one",
    *,
    text: str | None = "The fixture is available in the northern camp.",
    entity_id: str = "er:item:fixture",
    strength: str = "direct",
    structured_fact: dict[str, Any] | None = None,
    evidence_kind: str = "original_text",
    public: bool = True,
) -> Evidence:
    return Evidence(
        evidence_id=evidence_id,
        chunk_id=f"chunk:{evidence_id.removeprefix('evidence:')}",
        entity_id=entity_id,
        evidence_type="description" if structured_fact is None else "stat",
        evidence_kind=evidence_kind,
        text=text if structured_fact is None else None,
        structured_fact=structured_fact,
        source_refs=[
            {
                "source_id": f"source:{evidence_id}",
                "path": "D:/private/local/source.jsonl",
            }
        ],
        game_version="1.00",
        data_version="data-fixture-v1",
        build_id="build:fixture",
        strength=strength,
        publicly_releasable=public,
    )


def _bundle(*evidence: Evidence, status: str = "ready") -> EvidenceBundle:
    return EvidenceBundle(
        bundle_id="bundle:fixture",
        query="fixture query",
        build_id="build:fixture",
        status=status,  # type: ignore[arg-type]
        evidence=evidence,
        data_scope="local-full",
    )


def _output(*, evidence_ids: tuple[str, ...], confidence: str = "supported", text: str = "fixture answer") -> ProviderOutput:
    return ProviderOutput(
        status="ok",
        answer=text,
        claims=[
            {
                "claim_id": "claim:fixture",
                "text": text,
                "evidence_ids": list(evidence_ids),
                "confidence": confidence,
            }
        ],
    )


def test_direct_citation_passes_but_semantic_review_is_visible() -> None:
    bundle = _bundle(_evidence())
    result = audit_citations(_output(evidence_ids=bundle.evidence_ids), bundle)

    assert result.passed is True
    assert result.status == "passed"
    assert result.citation_coverage == 1.0
    assert result.review_required is True
    assert result.claims[0].status == "supported"


def test_unknown_citation_fails_and_validate_helper_raises_without_payload() -> None:
    bundle = _bundle(_evidence())
    result = audit_citations(
        _output(evidence_ids=("evidence:outside-bundle",)),
        bundle,
    )

    assert result.passed is False
    assert result.error_category == "forged_citation"
    assert result.unknown_evidence_ids == ("evidence:outside-bundle",)
    try:
        validate_citations(_output(evidence_ids=("evidence:outside-bundle",)), bundle)
    except CitationAuditError as error:
        assert "evidence:outside-bundle" not in str(error)
        assert error.result.error_category == "forged_citation"
    else:  # pragma: no cover - assertion keeps the failure explicit
        raise AssertionError("expected CitationAuditError")


def test_weak_evidence_cannot_be_presented_as_supported() -> None:
    bundle = _bundle(_evidence(strength="inference"))
    supported = audit_citations(_output(evidence_ids=bundle.evidence_ids), bundle)
    qualified = audit_citations(
        _output(evidence_ids=bundle.evidence_ids, confidence="qualified"),
        bundle,
    )

    assert supported.passed is False
    assert "weak_evidence_presented_as_supported" in supported.failure_codes
    assert qualified.passed is True
    assert qualified.claims[0].status == "qualified"


def test_conflict_requires_all_variants_and_a_qualified_claim() -> None:
    first = _evidence(
        "evidence:conflict:a",
        structured_fact={"field": "weight", "value": 10},
        evidence_kind="structured_fact",
    )
    second = _evidence(
        "evidence:conflict:b",
        structured_fact={"field": "weight", "value": 20},
        evidence_kind="structured_fact",
    )
    bundle = _bundle(first, second)

    one_variant = audit_citations(_output(evidence_ids=(first.evidence_id,)), bundle)
    supported_both = audit_citations(
        _output(evidence_ids=bundle.evidence_ids),
        bundle,
    )
    qualified_both = audit_citations(
        _output(evidence_ids=bundle.evidence_ids, confidence="qualified"),
        bundle,
    )

    assert one_variant.passed is False
    assert "conflict_variant_not_covered" in one_variant.failure_codes
    assert supported_both.passed is False
    assert "conflict_presented_as_supported" in supported_both.failure_codes
    assert qualified_both.passed is True


def test_strict_text_rule_rejects_a_changed_structured_value() -> None:
    evidence = _evidence(
        "evidence:stat",
        structured_fact={"field": "weight", "value": 10},
        evidence_kind="structured_fact",
    )
    bundle = _bundle(evidence)
    result = audit_citations(
        _output(
            evidence_ids=(evidence.evidence_id,),
            text="the fixture weight is 99",
        ),
        bundle,
        policy=CitationAuditPolicy(strict_text_support=True),
    )

    assert result.passed is False
    assert "claim_not_supported_by_text" in result.failure_codes


class _UnsupportedProvider(BaseAnswerProvider):
    metadata = ModelMetadata(
        provider_id="unsupported-fixture",
        model_id="fixture-v1",
        protocol_version="p3-provider-v1",
    )

    def generate(self, bundle, *, timeout_seconds=None):
        return {
            "schema_version": 1,
            "status": "ok",
            "answer": "unsupported numeric answer",
            "claims": [
                {
                    "claim_id": "claim:unsupported",
                    "text": "the fixture weight is 99",
                    "evidence_ids": [bundle.evidence_ids[0]],
                    "confidence": "supported",
                }
            ],
        }


def test_citation_audit_failure_also_keeps_a_structured_fallback() -> None:
    evidence = _evidence(
        "evidence:stat",
        structured_fact={"field": "weight", "value": 10},
        evidence_kind="structured_fact",
    )
    response = AnswerService(
        _UnsupportedProvider(),
        citation_policy=CitationAuditPolicy(strict_text_support=True),
    ).answer(_bundle(evidence))

    assert response.status == "provider_error"
    assert response.error is not None
    assert response.error.category == "citation_unsupported"
    assert response.fallback is not None
    assert response.fallback["reason"] == "citation_audit_failed"
    assert response.claims == ()


class _MissingCitationProvider(BaseAnswerProvider):
    metadata = ModelMetadata(
        provider_id="missing-citation-fixture",
        model_id="fixture-v1",
        protocol_version="p3-provider-v1",
    )

    def generate(self, bundle, *, timeout_seconds=None):
        return {
            "schema_version": 1,
            "status": "ok",
            "answer": "uncited answer",
            "claims": [
                {
                    "claim_id": "claim:missing-citation",
                    "text": "uncited claim",
                }
            ],
        }


def test_missing_citation_is_classified_as_a_generation_error() -> None:
    response = AnswerService(_MissingCitationProvider()).answer(_bundle(_evidence()))

    assert response.status == "provider_error"
    assert response.error is not None
    assert response.error.category == "citation_missing"
    assert response.error.stage == "generation"
    assert response.fallback is not None
    assert response.claims == ()


class _TimeoutProvider(BaseAnswerProvider):
    metadata = ModelMetadata(
        provider_id="timeout-fixture",
        model_id="fixture-v1",
        protocol_version="p3-provider-v1",
    )

    def generate(self, bundle, *, timeout_seconds=None):
        raise TimeoutError("provider timeout payload must not escape")


def _search_response_with_private_and_public_evidence() -> SearchResponse:
    return SearchResponse(
        build_id="build:fixture",
        status="ok",
        request={"query": "fixture query"},
        query_plan={"intent": "fixture"},
        total=2,
        group_totals={"item": 2},
        groups=[
            ResultGroup(
                name="item",
                total=2,
                results=[
                    ResultView(
                        group_id="group:private",
                        entity_id="er:item:private",
                        entity_type="item",
                        display_name="Private fixture",
                        score=2,
                        channels=["exact"],
                        matched_fields=["name"],
                        reasons=["fixture"],
                        variants=[],
                        evidence=[
                            EvidenceView(
                                evidence_id="evidence:private",
                                chunk_id="chunk:private",
                                entity_id="er:item:private",
                                evidence_type="description",
                                evidence_kind="original_text",
                                text="private fixture text",
                                source_refs=[
                                    {
                                        "source_id": "source:private",
                                        "path": "D:/private/source.jsonl",
                                    }
                                ],
                                strength="direct",
                                publicly_releasable=False,
                            )
                        ],
                    ),
                    ResultView(
                        group_id="group:public",
                        entity_id="er:item:public",
                        entity_type="item",
                        display_name="Public fixture",
                        score=1,
                        channels=["exact"],
                        matched_fields=["name"],
                        reasons=["fixture"],
                        variants=[],
                        evidence=[
                            EvidenceView(
                                evidence_id="evidence:public",
                                chunk_id="chunk:public",
                                entity_id="er:item:public",
                                evidence_type="description",
                                evidence_kind="original_text",
                                text="public fixture text",
                                source_refs=[{"source_id": "source:public"}],
                                strength="direct",
                                publicly_releasable=True,
                            )
                        ],
                    ),
                ],
            )
        ],
        weak_total=0,
        weak_results=[],
        retrieval_profile="p1",
        backend="p1",
    )


def test_provider_failure_returns_structured_fallback_without_claims() -> None:
    response = AnswerService(_TimeoutProvider()).answer(_bundle(_evidence()))

    assert response.status == "provider_error"
    assert response.error is not None
    assert response.error.stage == "generation"
    assert response.fallback is not None
    assert response.fallback["kind"] == "structured_search"
    assert response.fallback["served_without_generation"] is True
    assert response.claims == ()


def test_remote_fallback_projects_only_allowed_public_evidence() -> None:
    class SearchStub:
        profile = "local-full"

    response = AnswerService(
        FakeProvider(FakeMode.TIMEOUT),
        search_service=SearchStub(),
        remote=True,
    ).answer_from_search_response(_search_response_with_private_and_public_evidence())

    assert response.status == "provider_error"
    assert response.fallback is not None
    payload = response.fallback["response"]
    assert payload["total"] == 1
    assert "private fixture text" not in response.model_dump_json()
    assert "D:/private/source.jsonl" not in response.model_dump_json()
    assert payload["groups"][0]["results"][0]["evidence"][0]["evidence_id"] == "evidence:public"


def test_remote_fallback_does_not_restore_unselected_text_via_a_shared_id_or_preview() -> None:
    source = _search_response_with_private_and_public_evidence()
    private, public = source.groups[0].results
    private.evidence[0].evidence_id = public.evidence[0].evidence_id
    public.preview = ResultPreview(text="unselected excerpt", kind="description", evidence_ids=["hidden"])
    public.source_refs = [{"record_ids": ["unselected metadata"]}]
    response = AnswerService(FakeProvider(FakeMode.TIMEOUT), remote=True).answer_from_search_response(source)
    assert response.status == "provider_error"
    fallback = response.fallback["response"]
    assert fallback["total"] == 1
    serialized = response.model_dump_json()
    assert "public fixture text" in serialized
    assert "private fixture text" not in serialized
    assert "unselected" not in serialized


def test_standalone_public_fallback_cannot_restore_private_rows_or_entities() -> None:
    from elden_rag.answering.fallback import build_structured_fallback

    response = _search_response_with_private_and_public_evidence()
    private, public = response.groups[0].results
    private.evidence[0].evidence_id = public.evidence[0].evidence_id
    public.preview = ResultPreview(text="private preview", kind="context", evidence_ids=["hidden"])
    result = build_structured_fallback(
        response, reason="timeout", public_only=True, allowed_evidence_ids=["evidence:public"],
    )
    assert result["response"]["total"] == 1
    assert "public fixture text" in str(result)
    assert "private" not in str(result)
    empty = build_structured_fallback(
        response, reason="timeout", public_only=True, allowed_evidence_ids=[],
    )
    assert empty["response"]["status"] == "no_results"


def test_weak_result_cannot_authorize_generation_even_with_a_direct_text_match() -> None:
    source = _search_response_with_private_and_public_evidence()
    weak = source.model_copy(update={"groups": [], "weak_results": source.groups[0].results})
    response = AnswerService(FakeProvider()).answer_from_search_response(weak)
    assert response.status == "no_evidence"
    assert not response.generation_diagnostics["provider_invoked"]
    assert {row["reason"] for row in response.retrieval_diagnostics["audit"]} == {"weak_search_match"}


@pytest.mark.parametrize("status", ["no_evidence", "insufficient_evidence", "refused"])
def test_unverified_provider_prose_cannot_escape_in_non_answer_statuses(status) -> None:
    class RefusingProvider(FakeProvider):
        def generate(self, bundle, *, timeout_seconds=None):
            return {
                "status": status, "claims": [], "answer": "unverified claim from provider",
                "refusal_reason": "private provider detail",
            }

    result = AnswerService(RefusingProvider()).answer(_bundle(_evidence()))
    assert result.status == status
    assert result.answer is None
    assert result.generation_diagnostics["refusal_present"]
    assert result.fallback["reason"] == status
    assert "unverified claim" not in result.model_dump_json()
    assert "private provider detail" not in result.model_dump_json()


@pytest.mark.parametrize(("part", "key"), [
    ("request", "dataset_id"), ("plan", "build_id"), ("plan-diagnostics", "dataset_id"),
    ("fact", "dataset_id"), ("fact", "build_id"), ("fact", "game_version"),
    ("weak", "dataset_id"),
])
def test_foreign_response_metadata_or_facts_fail_before_provider_or_fallback(part, key) -> None:
    source = _search_response_with_private_and_public_evidence()
    item = source.groups[0].results[0].evidence[0]
    item.game_version = "active"
    if part == "request":
        source.request[key] = "foreign"
    elif part == "plan":
        source.query_plan[key] = "foreign"
    elif part == "plan-diagnostics":
        source.query_plan.setdefault("diagnostics", {})[key] = "foreign"
    else:
        item.structured_fact = {key: "foreign"}
        if part == "weak":
            source.weak_results.append(source.groups[0].results.pop(0))

    class SelectedSearch:
        serving_dataset_id = "selected"
        build_id = source.build_id

        @staticmethod
        def search(request):
            return source

    service = AnswerService(FakeProvider(), search_service=SelectedSearch())
    result = service.answer("fixture query")
    assert result.status == "retrieval_error"
    assert result.error.category == "retrieval_invalid"
    assert result.retrieval_diagnostics["dataset_id"] == "selected"
    assert not result.generation_diagnostics["provider_invoked"]
    assert result.fallback["response"] is None
    assert "private fixture text" not in result.model_dump_json()
    with pytest.raises(ValueError):
        service.answer_from_search_response(source)


def test_frozen_and_live_retrieval_check_query_and_build_before_model_access() -> None:
    source = _search_response_with_private_and_public_evidence()

    class Service:
        build_id = "build:other"
        serving_dataset_id = "test"

        @staticmethod
        def search(_request):
            return source

    service = AnswerService(FakeProvider(), search_service=Service())
    with pytest.raises(ValueError, match="build"):
        service.answer_from_search_response(source)
    live = service.answer("fixture query")
    assert live.status == "retrieval_error"
    assert not live.generation_diagnostics["provider_invoked"]
    Service.build_id = source.build_id
    with pytest.raises(ValueError, match="query"):
        service.answer_from_search_response(source, query="other question")
    assert service.answer("Fixture QUERY").status == "ok"


@pytest.mark.parametrize(("status", "expected"), [("no_results", "no_evidence"), ("ambiguous", "insufficient_evidence")])
def test_frozen_retrieval_status_has_precedence_over_candidate_rows(status, expected) -> None:
    source = _search_response_with_private_and_public_evidence().model_copy(update={"status": status})
    result = AnswerService(FakeProvider()).answer_from_search_response(source)
    assert result.status == expected
    assert not result.generation_diagnostics["provider_invoked"]
    if status == "no_results":
        assert result.fallback["response"]["groups"] == []


def test_retrieval_failure_is_separate_from_generation_failure() -> None:
    class SearchFailure:
        build_id = "build:fixture"

        def search(self, request):
            raise RuntimeError("database internals must not escape")

    response = AnswerService(
        FakeProvider(),
        search_service=SearchFailure(),
    ).answer("fixture query")

    assert response.status == "retrieval_error"
    assert response.error is not None
    assert response.error.stage == "retrieval"
    assert response.error.category == "retrieval_unavailable"
    assert response.generation_diagnostics["provider_invoked"] is False
    assert response.fallback["response"] is None  # type: ignore[index]


def test_missing_retrieval_service_is_a_safe_retrieval_error() -> None:
    response = AnswerService(FakeProvider()).answer("fixture query")

    assert response.status == "retrieval_error"
    assert response.error is not None
    assert response.error.category == "retrieval_invalid"
    assert response.error.stage == "retrieval"
    assert response.fallback is not None


def test_answer_metrics_track_coverage_and_stage_without_prose_matching() -> None:
    bundle = _bundle(_evidence())
    success = AnswerService(FakeProvider()).answer(bundle)
    case = {
        "case_id": "p3-acceptance-001",
        "expected_status": "ok",
        "expected_error_stage": None,
        "required_evidence_ids": ["evidence:fixture:one"],
        "forbidden_evidence_ids": [],
    }
    row = evaluate_answer_case(case, success, bundle=bundle)
    summary = macro_answer_metrics([row])

    assert row.passed is True
    assert row.citation_coverage == 1.0
    assert row.no_evidence_statements == 0
    assert summary.answer_citation_coverage == 1.0
    assert summary.failed_cases == 0

    serialized_row = evaluate_answer_case(
        {"case_id": "p3-acceptance-001", "expected_status": "ok"},
        success.model_dump(mode="json"),
    )
    assert serialized_row.citation_coverage == 1.0


@pytest.mark.parametrize("change", [
    {"build_id": "other-build"},
    {"query": "another question"},
    {"evidence": [_evidence().model_copy(update={"build_id": "other-build"})]},
    {"evidence": [_evidence(entity_id="er:item:another")]},
    {"evidence": [_evidence().model_copy(update={"chunk_id": "other-chunk"})]},
    {"evidence": [_evidence().model_copy(update={"data_version": "other-version"})]},
    {"evidence": [_evidence(structured_fact={"field": "weight", "value": 15}, evidence_kind="structured_fact")]},
    {"evidence": [_evidence().model_copy(update={
        "source_refs": (_evidence().source_refs[0].model_copy(update={"dataset": "another-mod"}),),
    })]},
])
def test_answer_metrics_reject_mismatched_replays_even_when_citation_ids_match(change: dict[str, Any]) -> None:
    bundle = _bundle(_evidence())
    response = AnswerService(FakeProvider()).answer(bundle)
    replay = {**response.model_dump(mode="json"), **change}
    with pytest.raises(ValueError, match="replay-1"):
        evaluate_answer_case({"case_id": "replay-1"}, replay, bundle=bundle)


def test_p3_acceptance_schema_is_valid_and_has_at_least_sixty_cases() -> None:
    import json

    schema = json.loads(ACCEPTANCE_SCHEMA.read_text(encoding="utf-8"))
    Draft202012Validator.check_schema(schema)
    records = [
        json.loads(line)
        for line in ACCEPTANCE_SET.read_text(encoding="utf-8").splitlines()
        if line.strip()
    ]
    errors = [
        (record["case_id"], list(Draft202012Validator(schema).iter_errors(record)))
        for record in records
    ]

    assert len(records) >= 60
    assert {record["scenario"] for record in records} >= {
        "evidence_sufficient",
        "evidence_insufficient",
        "conflict",
        "ambiguous",
        "no_results",
        "provider_violation",
    }
    assert not [(case_id, error) for case_id, case_errors in errors for error in case_errors]
