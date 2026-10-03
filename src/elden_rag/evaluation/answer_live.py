"""Opt-in, bounded answer runs. All payloads stay in ignored local artifacts."""

from __future__ import annotations

from collections import Counter
from datetime import date
from decimal import Decimal
import hashlib
from io import BytesIO
import json
import os
from pathlib import Path
import subprocess
import time
from typing import Literal
from urllib.request import HTTPRedirectHandler, Request, build_opener
from uuid import uuid4

from pydantic import Field, model_validator

from elden_rag.answering.citations import audit_citations
from elden_rag.answering.prompt import PromptBuilder
from elden_rag.answering.providers.base import ProviderError, parse_provider_output
from elden_rag.answering.providers.openai_compatible import (
    MAX_PROVIDER_RESPONSE_BYTES, OpenAICompatibleProvider,
)
from elden_rag.domain.answer import EvidenceBundle
from elden_rag.evaluation.player_coverage import require_ignored, sha256
from elden_rag.evaluation.player_records import DraftModel
from elden_rag.evaluation.trial_records import Identifier, SHA256, Text, _check_sensitive


def digest(value: object) -> str:
    return hashlib.sha256(json.dumps(value, ensure_ascii=False, sort_keys=True,
                                    separators=(",", ":"), allow_nan=False).encode()).hexdigest()


def read_json(path: Path) -> dict:
    return json.loads(path.read_text(encoding="utf-8-sig"))


def save_new(path: Path, value: object) -> None:
    with path.open("x", encoding="utf-8") as stream:
        json.dump(value, stream, ensure_ascii=False, sort_keys=True, indent=2, allow_nan=False)
        stream.write("\n")
        stream.flush()
        os.fsync(stream.fileno())


class LiveCase(DraftModel):
    case_id: Identifier
    session_id: Identifier
    problem_group: Identifier
    split: Literal["dev", "regression"]
    origin: Literal["historical_trial", "engineering_reproduction"]
    expected_behavior: Text
    expectation_review: Literal["pending", "human_confirmed"]
    bundle: EvidenceBundle
    bundle_sha256: SHA256
    remote_use: Literal["not_authorized", "authorized"]
    permission_ref: Text | None
    license_review_ref: Text | None

    @model_validator(mode="after")
    def bind_bundle(self) -> LiveCase:
        if digest(self.bundle.model_dump(mode="json")) != self.bundle_sha256:
            raise ValueError("bundle fingerprint mismatch")
        if self.bundle.data_scope not in {"local-full", "public-demo"}:
            raise ValueError("explicit data scope required")
        if self.bundle.data_scope == "public-demo" and any(
            not item.publicly_releasable for item in self.bundle.evidence
        ):
            raise ValueError("private evidence in public bundle")
        return self


class LivePlan(DraftModel):
    schema_version: Literal[1]
    provider_id: Text
    model_id: Text
    model_revision: Text | None
    base_url: Text
    credential_env: Identifier
    max_requests: int = Field(ge=1, le=10000)
    max_retries: int = Field(ge=0, le=3)
    max_input_tokens: int = Field(ge=1)
    max_output_tokens: int = Field(ge=1, le=32768)
    timeout_seconds: int = Field(ge=1, le=300)
    max_cost: Text
    currency: Text
    input_price_per_million: Text
    output_price_per_million: Text
    price_source: Text
    price_checked_on: Text
    # Vendor-confirmed byte-token bound, framing allowance and output cap semantics.
    token_bound_ref: Text
    input_overhead_tokens: int = Field(ge=0)
    output_limit_field: Literal["max_tokens", "max_completion_tokens"]
    config_sha256: SHA256
    cases: list[LiveCase] = Field(min_length=1)

    @model_validator(mode="after")
    def validate_limits(self) -> LivePlan:
        OpenAICompatibleProvider._endpoint(self.base_url)
        if not self.base_url.startswith("https://"):
            raise ValueError("live endpoint requires HTTPS")
        for name in ("max_cost", "input_price_per_million", "output_price_per_million"):
            value = Decimal(getattr(self, name))
            if not value.is_finite() or value <= 0:
                raise ValueError("positive finite cost and prices required")
        date.fromisoformat(self.price_checked_on)
        if len({case.case_id for case in self.cases}) != len(self.cases):
            raise ValueError("duplicate case IDs")
        groups: dict[tuple[str, str], str] = {}
        for case in self.cases:
            for key in (("session", case.session_id), ("problem", case.problem_group)):
                if key in groups and groups[key] != case.split:
                    raise ValueError("source group crosses splits")
                groups[key] = case.split
        return self

    def request_cost(self, input_tokens: int) -> Decimal:
        return (Decimal(input_tokens) * Decimal(self.input_price_per_million)
                + Decimal(self.max_output_tokens) * Decimal(self.output_price_per_million)) / 1000000


def code_fingerprint(project: Path) -> dict:
    files = {p.relative_to(project).as_posix(): sha256(p)
             for p in sorted((project / "src/elden_rag").rglob("*.py"))}
    return {"revision": subprocess.check_output(
        ["git", "rev-parse", "HEAD"], cwd=project, text=True).strip(),
        "files_sha256": digest(files)}


def prepare(plan: LivePlan, project: Path) -> dict:
    rows = []
    for case in plan.cases:
        prompt = PromptBuilder().build(case.bundle)
        # The plan must cite vendor confirmation of byte-token/framing bounds.
        bound = sum(len(m["content"].encode("utf-8")) for m in prompt.messages) + plan.input_overhead_tokens
        blockers = []
        if case.remote_use != "authorized" or not case.permission_ref or not case.license_review_ref:
            blockers.append("external_use_not_reviewed")
        if case.expectation_review != "human_confirmed":
            blockers.append("expectation_unreviewed")
        if bound > plan.max_input_tokens:
            blockers.append("input_token_limit")
        rows.append({"case_id": case.case_id, "bundle_sha256": case.bundle_sha256,
                     "prompt_sha256": digest(prompt.messages), "input_token_upper_bound": bound,
                     "request_cost_upper_bound": str(plan.request_cost(bound)), "blockers": blockers})
    upper = plan.request_cost(plan.max_input_tokens) * plan.max_requests
    return {"schema_version": 1, "plan_sha256": digest(plan.model_dump(mode="json")),
            "code": code_fingerprint(project), "config_sha256": plan.config_sha256,
            "cases": rows, "maximum_cost_upper_bound": str(upper),
            "spending_cap": plan.max_cost, "currency": plan.currency,
            "budget_may_stop_batch": (upper > Decimal(plan.max_cost)
                                     or plan.max_requests < len(plan.cases) * (plan.max_retries + 1)),
            "ready": not any(r["blockers"] for r in rows),
            "independent_evaluation": "incomplete",
            "reproducibility": "revision_declared_not_verified" if plan.model_revision else "provider_revision_unlocked"}


class _NoRedirect(HTTPRedirectHandler):
    def redirect_request(self, req, fp, code, msg, headers, newurl):
        raise OSError("redirect refused")


class _BoundedTransport:
    def __init__(self, plan: LivePlan, opener=None):
        self.plan = plan
        self.opener = opener or build_opener(_NoRedirect()).open
        self.usage = None
        self.actual_model = None

    def __call__(self, request, *, timeout):
        payload = json.loads(request.data)
        payload[self.plan.output_limit_field] = self.plan.max_output_tokens
        bounded = Request(request.full_url, data=json.dumps(payload).encode(),
                          headers=dict(request.header_items()), method="POST")
        with self.opener(bounded, timeout=timeout) as response:
            raw = response.read(MAX_PROVIDER_RESPONSE_BYTES + 1)
        if len(raw) <= MAX_PROVIDER_RESPONSE_BYTES:
            try:
                envelope = json.loads(raw)
                usage = envelope.get("usage", {})
                counts = {k: usage.get(k) for k in ("prompt_tokens", "completion_tokens")}
                if all(type(v) is int and v >= 0 for v in counts.values()):
                    self.usage = counts
                model = envelope.get("model")
                if isinstance(model, str):
                    _check_sensitive(model)
                    self.actual_model = model[:200]
            except (ValueError, AttributeError, TypeError):
                pass
        return BytesIO(raw)


def run_live(*, plan_path: Path, report_root: Path, run_id: str, project: Path,
             execute: bool = False, resume: bool = False, opener=None) -> dict:
    # Validate everything before credentials are resolved or transport is created.
    import re
    if not re.fullmatch(r"[A-Za-z0-9][A-Za-z0-9_.-]{0,95}", run_id):
        raise ValueError("invalid run ID")
    raw = read_json(plan_path)
    _check_sensitive(raw)
    plan = LivePlan.model_validate(raw)
    prepared = prepare(plan, project)
    if not execute:
        return {**prepared, "mode": "dry_run", "requests": 0}
    if not prepared["ready"]:
        raise ValueError("plan has unresolved review or input limits")
    key = os.environ.get(plan.credential_env)
    if not key:
        raise ValueError("credential environment variable unavailable")
    destination = report_root.resolve() / run_id
    require_ignored(destination / "manifest.json", project)
    manifest = {**prepared, "run_id": run_id, "plan": plan.model_dump(mode="json")}
    if resume:
        if read_json(destination / "manifest.json") != manifest:
            raise ValueError("resume requires identical plan, prompt and code")
    else:
        destination.mkdir(parents=True, exist_ok=False)
        save_new(destination / "manifest.json", manifest)
    lock = destination / "running.lock"
    with lock.open("x", encoding="utf-8") as stream:
        stream.write(str(os.getpid()))
    try:
        attempts = sorted(destination.glob("attempt-*.json"))
        reservations = [read_json(p) for p in attempts]
        used = sum((Decimal(r["reserved_cost"]) for r in reservations), Decimal(0))
        count = len(reservations)
        attempted = {r["case_id"] for r in reservations}
        stopped = any(r.get("status") == "usage_limit_violation"
                      for r in (read_json(p) for p in destination.glob("result-*.json")))
        for case, row in zip(plan.cases, prepared["cases"], strict=True):
            result_path = destination / f"result-{case.case_id}.json"
            if result_path.exists():
                continue
            if case.case_id in attempted:
                last = max(i for i, r in enumerate(reservations, 1) if r["case_id"] == case.case_id)
                saved_response = destination / f"response-{last:06d}.json"
                recovered = (read_json(saved_response) if saved_response.exists() else {
                    "case_id": case.case_id, "status": "interrupted_unknown",
                    "note": "reserved request may have been billed; never replayed"})
                save_new(result_path, recovered)
                stopped = stopped or recovered["status"] == "usage_limit_violation"
                continue
            if stopped:
                save_new(result_path, {"case_id": case.case_id, "status": "budget_stopped"})
                continue
            if not case.bundle.is_generatable:
                save_new(result_path, {"case_id": case.case_id, "status": case.bundle.status})
                continue
            cost = Decimal(row["request_cost_upper_bound"])
            result = {"case_id": case.case_id, "status": "budget_stopped"}
            for retry in range(plan.max_retries + 1):
                if count >= plan.max_requests or used + cost > Decimal(plan.max_cost):
                    break
                count += 1
                used += cost
                save_new(destination / f"attempt-{count:06d}.json", {
                    "case_id": case.case_id, "retry": retry, "reserved_cost": str(cost),
                    "input_token_upper_bound": row["input_token_upper_bound"],
                    "max_output_tokens": plan.max_output_tokens})
                transport = _BoundedTransport(plan, opener)
                provider = OpenAICompatibleProvider(api_key=key, model_id=plan.model_id,
                    base_url=plan.base_url, provider_id=plan.provider_id, opener=transport)
                start = time.perf_counter()
                retryable = False
                try:
                    raw_output = provider.generate(case.bundle, timeout_seconds=plan.timeout_seconds)
                    _check_sensitive(raw_output)
                    output = parse_provider_output(raw_output, bundle=case.bundle)
                    audit = audit_citations(output, case.bundle)
                    result = {"case_id": case.case_id, "status": output.status if audit.passed else "citation_error",
                              "output": output.model_dump(mode="json"), "citation_audit": audit.as_dict(),
                              "answer_sha256": digest(output.model_dump(mode="json")),
                              "bundle_sha256": case.bundle_sha256}
                except ProviderError as error:
                    result = {"case_id": case.case_id, "status": error.code}
                    retryable = error.retryable
                except (ValueError, TypeError):
                    result = {"case_id": case.case_id, "status": "invalid_or_sensitive_output"}
                result.update(elapsed_seconds=time.perf_counter() - start,
                              usage=transport.usage, actual_model=transport.actual_model)
                result["reported_usage_cost_estimate"] = (
                    str((Decimal(transport.usage["prompt_tokens"]) * Decimal(plan.input_price_per_million)
                         + Decimal(transport.usage["completion_tokens"]) * Decimal(plan.output_price_per_million))
                        / 1000000) if transport.usage else None)
                if transport.usage and (transport.usage["prompt_tokens"] > row["input_token_upper_bound"]
                        or transport.usage["completion_tokens"] > plan.max_output_tokens):
                    result["status"] = "usage_limit_violation"
                    stopped, retryable = True, False
                save_new(destination / f"response-{count:06d}.json", result)
                if not retryable:
                    break
            save_new(result_path, result)
        results = [read_json(destination / f"result-{c.case_id}.json") for c in plan.cases]
        statuses = dict(Counter(r["status"] for r in results))
        responses = [read_json(p) for p in sorted(destination.glob("response-*.json"))]
        known_cost = sum((Decimal(r["reported_usage_cost_estimate"]) for r in responses
                          if r.get("reported_usage_cost_estimate") is not None), Decimal(0))
        report = {"schema_version": 1, "run_id": run_id, "mode": "execute", "requests": count,
                "reserved_cost_upper_bound": str(used), "currency": plan.currency,
                "reported_usage_cost_estimate": str(known_cost),
                "unknown_usage_requests": count - sum(r.get("usage") is not None for r in responses),
                "reported_prompt_tokens": sum(r["usage"]["prompt_tokens"] for r in responses if r.get("usage")),
                "reported_completion_tokens": sum(r["usage"]["completion_tokens"] for r in responses if r.get("usage")),
                "statuses": statuses, "case_count": len(results), "unreviewed": statuses.get("ok", 0),
                "independent_evaluation": "incomplete", "semantic_quality": "unreviewed"}
        save_new(destination / f"report-{uuid4().hex}.json", report)
        return report
    finally:
        lock.unlink()
