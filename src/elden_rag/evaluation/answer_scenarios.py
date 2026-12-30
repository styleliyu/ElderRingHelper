"""Run bilingual answer-boundary regression fixtures without a model or index."""
from __future__ import annotations

import argparse
from collections import Counter
import hashlib
import json
import math
from pathlib import Path
from time import perf_counter_ns
from typing import Any, Literal

from pydantic import BaseModel, ConfigDict, Field

from elden_rag.answering import AnswerPrompt, AnswerService, EvidenceBundleBuilder
from elden_rag.answering.answer_service import _response_from_generation
from elden_rag.answering.fallback import build_structured_fallback
from elden_rag.answering.provenance import available_search_page, verify_search_scope
from elden_rag.application.search_service import EvidenceView, ResultGroup, ResultView, SearchResponse
from elden_rag.domain.answer import AnswerClaim, AnswerResponse, EvidenceBundle, ModelMetadata
from elden_rag.retrieval.base import SearchRequest, normalize_query

from .answer_metrics import evaluate_answer_case


class _Scenario(BaseModel):
    model_config = ConfigDict(extra="forbid")

    case_id: str = Field(pattern=r"^[a-z0-9-]{1,64}$")
    language: Literal["zh", "en"]
    query: str = Field(min_length=1)
    evidence: list[EvidenceView]
    configurations: list[dict[str, Any]] = Field(default_factory=list)
    retrieval: Literal["ok", "no_results", "ambiguous"] = "ok"
    max_evidence: int = Field(default=24, ge=1)
    strict_text: bool = False
    claim: AnswerClaim | None = None
    expected_status: Literal["ok", "provider_error", "retrieval_error", "no_evidence", "insufficient_evidence"]
    expected_citations: list[str] = Field(default_factory=list)
    expected_error: Literal["citation_unsupported", "forged_citation", "retrieval_invalid"] | None = None
    expected_failure: str | None = None
    expected_gate: str | None = None


def _route_facts(items: list[EvidenceView]) -> dict[str, dict[str, Any]]:
    """Decode only the v0.6.0 pair of separate location and prerequisite observations."""
    if len(items) != 2 or items[0].evidence_id == items[1].evidence_id:
        return {}
    remaining = {"location", "prerequisites"}
    facts = {}
    for item in items:
        fact = item.structured_fact or {}
        field, route = fact.get("field"), fact.get("acquisition_id")
        if (item.evidence_type != "acquisition" or not item.evidence_id.strip()
                or not isinstance(field, str) or field not in remaining
                or set(fact) != {"field", "acquisition_id", field}
                or not isinstance(route, str) or not route.strip()):
            return {}
        remaining.remove(field)
        # The legacy ID names the route. Each fact has a separate citation ID.
        facts[item.evidence_id] = {**fact, "route_id": route, "acquisition_id": item.evidence_id}
    return facts


class _FixtureSearch:
    serving_dataset_id = "synthetic"
    build_id = "synthetic-v060"

    def __init__(self, case: _Scenario):
        evidence = []
        route_facts = _route_facts(case.evidence)
        for item in case.evidence:
            evidence.append(item.model_copy(update={
                "entity_id": item.entity_id if item.entity_id is not None else "synthetic:item",
                "structured_fact": route_facts.get(item.evidence_id, item.structured_fact),
                "source_refs": item.source_refs or [{"source_id": f"source-{item.evidence_id}"}],
            }))
        row = ResultView(
            group_id="fixture", entity_id="synthetic:item", entity_type="item", display_name="Fixture",
            score=1, channels=["fixture"], matched_fields=[], reasons=[], variants=[], evidence=evidence,
            matching_configurations=case.configurations,
        )
        self.response = SearchResponse(
            build_id=self.build_id, status=case.retrieval, request={"query": case.query},
            query_plan={}, total=int(bool(evidence)), group_totals={"item": int(bool(evidence))},
            groups=[ResultGroup(name="item", total=1, results=[row])] if evidence else [],
            weak_total=0, weak_results=[],
        )

    def search(self, request: SearchRequest) -> SearchResponse:
        if normalize_query(request.query) != normalize_query(self.response.request["query"]):
            raise ValueError("unexpected fixture query")
        return self.response


class _RecordedClaim:
    metadata = ModelMetadata(provider_id="fixture", model_id="recorded-claim", protocol_version="p3-provider-v1")

    def __init__(self, claim: AnswerClaim | None):
        self.claim = claim
        self.calls = 0

    def complete_with_prompt(self, bundle: EvidenceBundle, prompt: AnswerPrompt) -> dict[str, Any]:
        self.calls += 1
        if not self.claim or prompt.evidence_ids != bundle.evidence_ids:
            raise ValueError("fixture invoked without a matching evidence bundle")
        return {"status": "ok", "answer": self.claim.text, "claims": [self.claim.model_dump(mode="json")]}


def _recorded_observations(case: _Scenario) -> bool:
    """Recognize the old two-observation format without consulting the claim or expected result."""
    if case.retrieval != "ok" or case.configurations or len(case.evidence) != 2:
        return False
    fields = {"damage", "weight"}
    ids: set[str] = set()
    for item in case.evidence:
        fact = item.structured_fact or {}
        if (item.evidence_type != "stat" or not item.evidence_id.strip()
                or item.model_dump(exclude_defaults=True).keys() - {
                    "evidence_id", "evidence_type", "structured_fact", "game_version",
                }
                or set(fact) != {"field", "value", "context", "upgrade_level", "affinity"}
                or not isinstance(fact["field"], str) or fact["field"] not in fields
                or not all(isinstance(fact[k], str) and fact[k].strip() for k in ("context", "affinity"))
                or type(fact["value"]) not in (int, float) or not math.isfinite(fact["value"])
                or type(fact["upgrade_level"]) is not int or fact["upgrade_level"] < 0):
            return False
        fields.remove(fact["field"])
        ids.add(item.evidence_id)
    return not fields and len(ids) == 2


def _audit_observations(
    search: _FixtureSearch, service: AnswerService, bundle: EvidenceBundle,
) -> AnswerResponse:
    """Replay the recorded claim at generation, without inventing a named search hit or a shared stat_id."""
    verify_search_scope(search.response, search.serving_dataset_id)
    if available_search_page(search.response, public_only=False) != search.response:
        raise ValueError("recorded observations are unavailable")
    scoped = bundle.model_copy(update={
        "diagnostics": {**bundle.diagnostics, "dataset_id": search.serving_dataset_id},
    })
    return _response_from_generation(
        scoped, service.generator.run(scoped), citation_policy=service.citation_policy,
        fallback_for=lambda reason: build_structured_fallback(scoped, reason=reason, bundle=scoped),
    )


def _check_observation_search(live: AnswerResponse, audit: AnswerResponse, calls: int, audit_calls: int) -> bool:
    """A successful replay cannot compensate for a failed or mismatched search."""
    diagnostics = live.retrieval_diagnostics
    if (live.query != audit.query or live.build_id != audit.build_id
            or diagnostics.get("dataset_id") != audit.retrieval_diagnostics.get("dataset_id")):
        return False
    if diagnostics.get("scoped_fallback") is True:
        return (
            live.status == "no_evidence" and not live.evidence and not live.claims
            and not live.answer and not live.error and bool(live.fallback) and not calls
            and not diagnostics.get("citation_targets")
        )
    return (
        calls == audit_calls and live.status == audit.status and live.answer == audit.answer
        and live.evidence == audit.evidence and live.claims == audit.claims
        and live.error == audit.error and bool(live.fallback) == bool(audit.fallback)
        and diagnostics.get("citation_targets") == audit.retrieval_diagnostics.get("citation_targets")
        and live.generation_diagnostics.get("citation_audit") == audit.generation_diagnostics.get("citation_audit")
    )


def _evaluate(case: _Scenario) -> dict[str, Any]:
    search = _FixtureSearch(case)
    provider = _RecordedClaim(case.claim)
    service = AnswerService(
        provider, search_service=search, bundle_builder=EvidenceBundleBuilder(max_evidence=case.max_evidence),
        citation_policy={"strict_text_support": case.strict_text},
    )
    bundle = service.bundle_builder.build(search.response)
    start = perf_counter_ns()
    # The v0.6 observations have no named owner. Keep the search decision visible
    # independently of the recorded claim audit, including when search refuses.
    recorded = _recorded_observations(case)
    search_check = None
    if recorded:
        probe = _RecordedClaim(case.claim)
        live = AnswerService(
            probe, search_service=search, bundle_builder=service.bundle_builder,
            citation_policy=service.citation_policy,
        ).answer(case.query)
        response = _audit_observations(search, service, bundle)
        search_check = {
            "status": live.status, "provider_calls": probe.calls, "evidence_count": len(live.evidence),
            "verified": _check_observation_search(live, response, probe.calls, provider.calls),
        }
    else:
        response = service.answer(case.query)
    elapsed_ms = (perf_counter_ns() - start) / 1_000_000
    evaluated = evaluate_answer_case({
        "case_id": case.case_id, "query": case.query, "expected_status": case.expected_status,
        "expected_dataset_id": search.serving_dataset_id, "expected_build_id": search.build_id,
        "required_evidence_ids": case.expected_citations,
    }, response, bundle=bundle)
    error = response.error.category if response.error else None
    audit = response.generation_diagnostics.get("citation_audit", {})
    codes = audit.get("failure_codes", [])
    diagnostics = response.retrieval_diagnostics
    gate = diagnostics.get("answer_gate", {}).get("reason") or diagnostics.get("insufficient_reason")
    targets = diagnostics.get("citation_targets", {})
    expected_calls = int(case.expected_status in ("ok", "provider_error"))
    passed = (
        evaluated.passed and provider.calls == expected_calls and error == case.expected_error
        and (search_check is None or search_check["verified"])
        and (not case.expected_failure or case.expected_failure in codes)
        and (not case.expected_gate or gate == case.expected_gate)
        and set(targets) == set(case.expected_citations)
        and (response.status == "ok" or (not response.claims and bool(response.fallback)))
    )
    return {
        "case_id": case.case_id, "language": case.language, "passed": passed,
        "stage": "recorded_stat_audit" if recorded else "search",
        **({"search_check": search_check} if search_check else {}),
        "expected_status": case.expected_status, "status": response.status, "provider_calls": provider.calls,
        "error_category": error, "failure_codes": codes, "gate": gate,
        "verified_links": len(targets), "citation_coverage": evaluated.citation_coverage,
        "elapsed_ms": round(elapsed_ms, 4), "response_bytes": len(response.model_dump_json().encode()),
    }


def run_scenarios(path: Path) -> dict[str, Any]:
    data = path.read_bytes()
    cases = [_Scenario.model_validate_json(line) for line in data.splitlines() if line.strip()]
    if not cases or len(cases) != len({case.case_id for case in cases}):
        raise ValueError("scenario IDs must be unique in a nonempty suite")
    rows = [_evaluate(case) for case in cases]
    return {
        "schema_version": 1, "evaluation": "synthetic_answer_regression", "suite_sha256": hashlib.sha256(data).hexdigest(),
        "model_requests": 0, "api_cost": 0, "semantic_accuracy": None,
        "total": len(rows), "failed": sum(not row["passed"] for row in rows),
        "stage_counts": dict(Counter(row["stage"] for row in rows)),
        "search_status_counts": dict(Counter(row.get("search_check", row)["status"] for row in rows)),
        "search_expected_status_matches": sum(
            row.get("search_check", row)["status"] == row["expected_status"] for row in rows
        ),
        "status_counts": dict(Counter(row["status"] for row in rows)), "cases": rows,
    }


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--suite", type=Path, required=True, help="Synthetic scenario JSONL")
    parser.add_argument("--output", type=Path, help="New report file. Defaults to standard output.")
    args = parser.parse_args(argv)
    report = run_scenarios(args.suite)
    if args.output is None:
        print(json.dumps(report, ensure_ascii=False, indent=2))
    else:
        with args.output.open("x", encoding="utf8") as stream:
            json.dump(report, stream, ensure_ascii=False, indent=2)
    return int(report["failed"] > 0)


if __name__ == "__main__":
    raise SystemExit(main())
