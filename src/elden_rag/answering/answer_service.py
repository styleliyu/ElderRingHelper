"""Application service connecting retrieval, Evidence Bundles and providers."""

from __future__ import annotations

from collections.abc import Callable, Mapping
from dataclasses import dataclass
import math
import time
from typing import Any, Protocol

from elden_rag.domain.search import SearchResponse
from elden_rag.domain.answer import (
    AnswerRequest,
    AnswerResponse,
    EvidenceBundle,
    EvidenceSourceRef,
    Evidence,
    ModelMetadata,
    ProviderOutput,
    SearchRequestRef,
)
from elden_rag.retrieval import SearchRequest, StructuredFilters
from elden_rag.retrieval.base import current_reader, current_record, normalize_query
from elden_rag.retrieval.pagination import CursorError, CursorMismatch

from .acquisition_gate import acquisition_page
from .bundle import BundleDataScope, EvidenceBundleBuilder
from .citations import CitationAuditPolicy, audit_citations
from .condition_gate import ConditionProof, condition_proof
from .fallback import build_structured_fallback
from .generator import AnswerGenerator, GenerationConfig, GenerationResult
from .provenance import (
    available_search_page, citation_targets, live_owners, live_search_proof, verify_external_chunk, verify_search_scope,
)
from .providers.base import (
    ProviderConfigurationError,
    ProviderError,
)


class SearchServiceLike(Protocol):
    """The small read-only retrieval surface needed by ``AnswerService``."""

    build_id: str

    def search(self, request: SearchRequest) -> SearchResponse:
        ...


class AnswerServiceConfigurationError(ValueError):
    """Raised when a query answer has no configured retrieval service."""


ANSWER_RUNTIME_VERSION = "p3-answer-runtime-v1"
MAX_RETRIES = 3
MAX_RETRY_BACKOFF_SECONDS = 5.0


@dataclass(frozen=True, slots=True)
class _PreparedAnswerInput:
    bundle: EvidenceBundle
    retrieval_response: SearchResponse | None = None


def _coerce_request(
    request: AnswerRequest | EvidenceBundle | SearchRequest | Mapping[str, Any] | str,
) -> AnswerRequest:
    if isinstance(request, AnswerRequest):
        return request
    if isinstance(request, EvidenceBundle):
        return AnswerRequest(evidence_bundle=request)
    if isinstance(request, SearchRequest):
        return AnswerRequest(search_request=request)
    if isinstance(request, str):
        return AnswerRequest(query=request)
    if isinstance(request, Mapping):
        return AnswerRequest.model_validate(request)
    raise TypeError(
        "answer request must be AnswerRequest, EvidenceBundle, SearchRequest, a mapping, or a string"
    )


def _search_request(reference: SearchRequestRef) -> SearchRequest:
    return SearchRequest(
        query=reference.query,
        entity_types=reference.entity_types,
        content_scope=reference.content_scope,
        stat_context=reference.stat_context,
        limit=reference.limit,
        limit_per_group=reference.limit_per_group,
        require_all_terms=reference.require_all_terms,
        filters=StructuredFilters.from_mapping(reference.filters),
        cursor=reference.cursor,
    )


def _profile_value(service: Any) -> str | None:
    value = getattr(service, "profile", None)
    if value is None:
        return None
    text = str(getattr(value, "value", value)).strip()
    return text or None


def _scrub_bundle_sources(
    bundle: EvidenceBundle,
    *,
    public_boundary: bool,
) -> EvidenceBundle:
    """Remove local file/path fields before a public or remote response."""

    if not public_boundary or not bundle.evidence:
        return bundle
    scrubbed: list[Evidence] = []
    for evidence in bundle.evidence:
        refs: list[EvidenceSourceRef] = []
        for source in evidence.source_refs:
            updates = {"file": None, "path": None}
            safe = source.model_copy(update=updates)
            if not any(
                (
                    safe.source_id,
                    safe.dataset,
                    safe.record_ids,
                    safe.repository_url,
                    safe.url,
                )
            ):
                safe = safe.model_copy(
                    update={"source_id": f"redacted:{evidence.evidence_id}"}
                )
            refs.append(safe)
        scrubbed.append(evidence.model_copy(update={"source_refs": tuple(refs)}))
    return bundle.model_copy(update={"evidence": tuple(scrubbed)})


def _confidence_for_output(output: ProviderOutput) -> str:
    if output.status == "refused":
        return "refused"
    if output.status != "ok":
        return "uncertain"
    levels = {claim.confidence for claim in output.claims}
    if "uncertain" in levels:
        return "uncertain"
    if "qualified" in levels:
        return "qualified"
    return "supported"


def _response_from_generation(
    bundle: EvidenceBundle,
    result: GenerationResult,
    *,
    fallback_for: Callable[[str], dict[str, Any]],
    citation_policy: CitationAuditPolicy | None = None,
) -> AnswerResponse:
    output = result.output
    generation_diagnostics = dict(result.diagnostics)
    generation_diagnostics.setdefault("provider_status", output.status)
    if output.refusal_reason is not None:
        generation_diagnostics["refusal_present"] = True
    audit = audit_citations(output, bundle, policy=citation_policy)
    generation_diagnostics["citation_audit"] = audit.as_dict()
    if output.status == "ok" and not audit.passed:
        generation_diagnostics["provider_status"] = "rejected_by_citation_audit"
        generation_diagnostics["citation_audit_failed"] = True
        return AnswerResponse(
            build_id=bundle.build_id,
            query=bundle.query,
            status="provider_error",
            answer=None,
            evidence=bundle.evidence,
            claims=(),
            confidence="uncertain",
            retrieval_diagnostics=dict(bundle.diagnostics),
            generation_diagnostics=generation_diagnostics,
            model=result.model,
            error={
                "category": audit.error_category,
                "message": audit.error_message,
                "retryable": False,
                "stage": "generation",
            },
            fallback=fallback_for("citation_audit_failed"),
        )
    if output.status != "ok":
        generation_diagnostics["structured_fallback"] = True
    visible_fallback = fallback_for(output.status) if output.status != "ok" else None
    retrieval_diagnostics = dict(bundle.diagnostics)
    dataset_id = retrieval_diagnostics.get("dataset_id")
    if dataset_id and output.status == "ok":
        retrieval_diagnostics["citation_targets"] = citation_targets(bundle, dataset_id, audit.cited_evidence_ids)
    return AnswerResponse(
        build_id=bundle.build_id,
        query=bundle.query,
        status=output.status,
        answer=output.answer if output.status == "ok" else None,
        evidence=bundle.evidence,
        claims=output.claims if output.status == "ok" else (),
        confidence=_confidence_for_output(output),
        retrieval_diagnostics=retrieval_diagnostics,
        generation_diagnostics=generation_diagnostics,
        model=result.model,
        error=None,
        fallback=visible_fallback,
    )


def _model_metadata(generator: AnswerGenerator) -> ModelMetadata | None:
    return generator.metadata


class AnswerService:
    """Build a bundle when needed, then invoke one replaceable generator.

    Retrieval and generation remain separate: a provider is never given a
    search service, and an existing bundle is consumed as-is.  Provider output
    is audited locally before it can become a factual answer; failures retain
    a structured-search projection instead of inventing a natural-language
    fallback.
    """

    service_version = "p3-answer-service-v1"

    def __init__(
        self,
        provider: Any | None = None,
        *,
        search_service: SearchServiceLike | None = None,
        bundle_builder: EvidenceBundleBuilder | None = None,
        generator: AnswerGenerator | None = None,
        generation_config: GenerationConfig | None = None,
        providers: Mapping[str, Any] | None = None,
        citation_policy: CitationAuditPolicy | Mapping[str, Any] | None = None,
        remote: bool = False,
        allow_proprietary_text: bool = False,
    ) -> None:
        if generator is not None and (provider is not None or generation_config is not None):
            raise ValueError("generator cannot be combined with provider or generation_config")
        if type(remote) is not bool or type(allow_proprietary_text) is not bool:
            raise TypeError("remote and allow_proprietary_text must be booleans")
        self.search_service = search_service
        self.remote = remote
        self.allow_proprietary_text = allow_proprietary_text
        self.bundle_builder = bundle_builder or EvidenceBundleBuilder(
            remote=remote,
            allow_proprietary_text=allow_proprietary_text,
        )
        self.generator = generator or AnswerGenerator(
            provider,
            config=generation_config,
        )
        if citation_policy is None:
            self.citation_policy = CitationAuditPolicy()
        elif isinstance(citation_policy, CitationAuditPolicy):
            self.citation_policy = citation_policy
        elif isinstance(citation_policy, Mapping):
            self.citation_policy = CitationAuditPolicy.from_mapping(citation_policy)
        else:
            raise TypeError("citation_policy must be CitationAuditPolicy or a mapping")
        self.providers = dict(providers or {})
        if any(not str(key).strip() for key in self.providers):
            raise ValueError("provider registry keys must be non-empty")

    @property
    def provider(self) -> Any | None:
        return self.generator.provider

    @property
    def public_only(self) -> bool:
        repository = getattr(self.search_service, "repository", None)
        return bool(getattr(repository, "public_only", False)) or self.bundle_builder.selector.public_only

    @property
    def metadata(self) -> ModelMetadata | None:
        return _model_metadata(self.generator)

    def _prepare_existing_bundle(self, bundle: EvidenceBundle) -> EvidenceBundle:
        """Re-apply ownership and remote/public boundaries before model access."""
        selected = getattr(self.search_service, "serving_dataset_id", None)
        if selected is not None:
            repository = self.search_service.repository
            if (bundle.build_id != repository.build_id or bundle.diagnostics.get("dataset_id", selected) != selected
                    or not current_reader(repository)):
                raise ValueError("evidence bundle belongs to another selected dataset/build")
            for item in bundle.evidence:
                row = repository.get_chunk(item.chunk_id) if item.chunk_id else None
                verify_external_chunk(item, row, bundle.build_id)
                owners = item.entity_ids or (item.entity_id,)
                if not all(current_record(repository, row, owner) for owner in owners):
                    raise ValueError("external evidence source ownership mismatch")
            if (not live_owners(repository, bundle.evidence) or not current_reader(repository)
                    or self.search_service.repository is not repository
                    or self.search_service.serving_dataset_id != selected):
                raise ValueError("evidence bundle no longer belongs to the selected dataset/build")
        public_scope = self.public_only
        if not self.remote and not public_scope and not self.bundle_builder.selector.requires_reselection(bundle):
            return bundle
        filtered = self.bundle_builder.build(
            bundle,
            query=bundle.query,
            build_id=bundle.build_id,
            retrieval_profile=bundle.retrieval_profile,
            data_scope=bundle.data_scope,
            bundle_id=bundle.bundle_id,
            public_only=True if public_scope else None,
            remote=True if self.remote else None,
            allow_proprietary_text=True if self.allow_proprietary_text else None,
        )
        filtered = _scrub_bundle_sources(
            filtered,
            public_boundary=self.remote or public_scope,
        )
        if not bundle.is_generatable and filtered.status == "ready":
            filtered = filtered.model_copy(
                update={
                    "status": bundle.status,
                    "diagnostics": {
                        **filtered.diagnostics,
                        "answer_gate": {
                            "status": bundle.status,
                            "reason": "upstream_bundle_ineligible",
                            "provider_called": False,
                        },
                    },
                }
            )
        return filtered

    def _bundle_from_search_response(
        self,
        response: SearchResponse,
        *,
        query: str | None = None,
        search_request: SearchRequest | None = None,
    ) -> EvidenceBundle:
        """Build a Bundle while retaining the immutable response for fallback."""

        active_build = getattr(self.search_service, "build_id", None)
        if active_build is not None and response.build_id != active_build:
            raise ValueError("search response does not belong to the selected build")
        if query is not None and normalize_query(query) != normalize_query(response.request.get("query", "")):
            raise ValueError("search response does not belong to the requested query")
        if response.status == "no_results":
            response = response.model_copy(update={"groups": [], "weak_results": []})
        dataset = getattr(self.search_service, "serving_dataset_id", None)
        verify_search_scope(response, dataset)
        diagnostics = response.query_plan.get("diagnostics") or {}
        reader = getattr(self.search_service, "repository", None)
        original = response
        display_only = self.public_only or (self.remote and not self.allow_proprietary_text)
        local_names = not self.remote and (search_request is None or search_request.allow_local_descriptions)
        response = available_search_page(
            response, public_only=display_only, reader=reader if local_names else None,
        )
        require_route = False
        required_fields: tuple[str, ...] = ()
        checked = response
        records_verified = False
        if ("relation_scope" in diagnostics or response.query_plan.get("intent") == "relationship"
                or any(item.evidence_type in ("relation", "relationship") and item.strength == "direct"
                       for group in response.groups for row in group.results for item in row.evidence)):
            recheck = getattr(self.search_service, "verified_relationship_page", None)
            checked = recheck(response) if callable(recheck) else None
            records_verified = checked is not None
        elif response.status == "ok":
            bound = acquisition_page(response, reader)
            checked, require_route, required_fields = bound.page, bound.require_route, bound.fields
            records_verified = checked is not None and checked is not response
        if getattr(self.search_service, "repository", None) is not reader:
            checked = None
        scoped = checked is not original or bool(original.weak_results)
        response = checked or response.model_copy(update={"groups": [], "weak_results": []})
        scope_value = _profile_value(self.search_service)
        scope: BundleDataScope | None = (
            scope_value if scope_value in {"local-full"} else None
        )  # type: ignore[assignment]
        def select(page: SearchResponse) -> EvidenceBundle:
            selected = self.bundle_builder.build(
                page, include_weak=False if diagnostics.get("name_suggestions_only") else None,
                query=query, build_id=page.build_id, data_scope=scope,
                public_only=True if self.public_only else None, remote=True if self.remote else None,
                allow_proprietary_text=True if self.allow_proprietary_text else None,
            )
            return _scrub_bundle_sources(selected, public_boundary=self.remote or self.public_only)

        bundle = select(response)
        proof = (
            ConditionProof("ambiguous_query") if response.status == "ambiguous"
            else condition_proof(response, bundle, request=search_request, require_route=require_route,
                                 required_fields=required_fields)
        )
        if proof.evidence_ids is not None and set(bundle.evidence_ids) != proof.evidence_ids:
            # Re-run selection on the proof so budgets, conflicts, IDs and minimum counts stay consistent.
            groups = [group.model_copy(update={"results": [
                row.model_copy(update={"evidence": [e for e in row.evidence if e.evidence_id in proof.evidence_ids]})
                for row in group.results
            ]}) for group in response.groups]
            bundle = select(response.model_copy(update={"groups": groups, "weak_results": []}))
            proof = condition_proof(response, bundle, request=search_request, require_route=require_route,
                                    required_fields=required_fields)
        if (not live_search_proof(response, bundle, reader, self.search_service, records_verified=records_verified)
                or getattr(self.search_service, "repository", None) is not reader
                or getattr(self.search_service, "serving_dataset_id", None) != dataset):
            scoped = True
            bundle = select(response.model_copy(update={"groups": [], "weak_results": []}))
        if scoped:
            # Neither a failed live read nor a narrowed proof authorizes the
            # original result previews in the local fallback.
            bundle = bundle.model_copy(update={"diagnostics": {**bundle.diagnostics, "scoped_fallback": True}})
        reason = proof.reason
        if reason:
            diagnostics = dict(bundle.diagnostics)
            diagnostics["status"] = "insufficient_evidence"
            diagnostics["insufficient_reason"] = reason
            diagnostics["answer_gate"] = {
                "status": "insufficient_evidence",
                "reason": reason,
                "provider_called": False,
            }
            bundle = bundle.model_copy(
                update={
                    "status": "insufficient_evidence",
                    "diagnostics": diagnostics,
                }
            )
        return bundle

    def _prepare_request(
        self, request: AnswerRequest, *, search_request: SearchRequest | None = None,
    ) -> _PreparedAnswerInput:
        if request.evidence_bundle is not None:
            return _PreparedAnswerInput(
                bundle=self._prepare_existing_bundle(request.evidence_bundle),
            )
        if request.search_request is None:
            raise AnswerServiceConfigurationError(
                "answer request did not resolve to a search request or EvidenceBundle"
            )
        if self.search_service is None:
            raise AnswerServiceConfigurationError(
                "search_service is required when AnswerRequest has no EvidenceBundle"
            )
        # The transport reference cannot carry in-process visibility limits,
        # member IDs or manual predicates. Keep them out of the wire payload.
        search_request = search_request or _search_request(request.search_request)
        response = self.search_service.search(search_request)
        return _PreparedAnswerInput(
            bundle=self._bundle_from_search_response(response, query=request.query, search_request=search_request),
            retrieval_response=response,
        )

    def _bundle_from_request(self, request: AnswerRequest) -> EvidenceBundle:
        """Compatibility helper retained for callers inspecting the boundary."""

        return self._prepare_request(request).bundle

    def _generator_for(self, provider_id: str | None) -> AnswerGenerator:
        if provider_id is None:
            return self.generator
        metadata = self.generator.metadata
        if metadata is not None and metadata.provider_id == provider_id:
            return self.generator
        provider = self.providers.get(provider_id)
        if provider is None:
            raise ProviderConfigurationError("requested provider is not configured")
        return AnswerGenerator(
            provider,
            prompt_builder=self.generator.prompt_builder,
            config=self.generator.config,
        )

    def _fallback_payload(
        self,
        bundle: EvidenceBundle,
        retrieval_response: SearchResponse | None,
        *,
        reason: str,
        error_category: str | None = None,
    ) -> dict[str, Any]:
        public_boundary = self.remote or self.public_only
        # The original hit can also contain an unselected preview or a reused
        # evidence ID. Only the filtered bundle may cross this boundary.
        source = (
            retrieval_response
            if not public_boundary and not bundle.diagnostics.get("scoped_fallback")
            and retrieval_response is not None and retrieval_response.status != "no_results"
            else bundle
        )
        return build_structured_fallback(
            source,
            reason=reason,
            error_category=error_category,
            bundle=bundle,
            query=bundle.query,
            build_id=bundle.build_id,
            public_only=public_boundary,
        )

    def _error_response(
        self,
        bundle: EvidenceBundle,
        generator: AnswerGenerator,
        error: ProviderError,
        *,
        retrieval_response: SearchResponse | None = None,
    ) -> AnswerResponse:
        prompt = generator.build_prompt(bundle)
        diagnostics = generator.diagnostics_for(
            bundle,
            prompt=prompt,
            invoked=True,
        )
        diagnostics["error_category"] = error.code
        diagnostics["provider_error"] = True
        diagnostics["stage"] = "generation"
        diagnostics["structured_fallback"] = True
        return AnswerResponse(
            build_id=bundle.build_id,
            query=bundle.query,
            status="provider_error",
            answer=None,
            evidence=bundle.evidence,
            claims=(),
            confidence="uncertain",
            retrieval_diagnostics=dict(bundle.diagnostics),
            generation_diagnostics=diagnostics,
            model=_model_metadata(generator),
            error=error.as_answer_error(),
            fallback=self._fallback_payload(
                bundle,
                retrieval_response,
                reason=error.code,
                error_category=error.code,
            ),
        )

    @staticmethod
    def _retrieval_error_category(error: Exception) -> str:
        if isinstance(error, TimeoutError) or "timeout" in type(error).__name__.casefold():
            return "retrieval_timeout"
        if isinstance(error, (TypeError, ValueError, KeyError, AssertionError)):
            return "retrieval_invalid"
        return "retrieval_unavailable"

    def _retrieval_error_response(
        self,
        request: AnswerRequest,
        error: Exception,
    ) -> AnswerResponse:
        category = self._retrieval_error_category(error)
        build_id = getattr(self.search_service, "build_id", None)
        if build_id is None or not str(build_id).strip():
            build_id = "unknown-build"
        retryable = category in {"retrieval_timeout", "retrieval_unavailable"}
        message = {
            "retrieval_timeout": "retrieval request timed out",
            "retrieval_unavailable": "retrieval service is unavailable",
            "retrieval_invalid": "retrieval service returned invalid data",
        }[category]
        fallback = build_structured_fallback(
            None,
            reason=category,
            error_category=category,
            query=request.query,
            build_id=str(build_id),
        )
        retrieval_diagnostics = {
            "stage": "retrieval",
            "retrieval_error": True,
            "error_category": category,
            "provider_called": False,
            "fallback": "structured_search_unavailable",
        }
        selected = getattr(self.search_service, "serving_dataset_id", None)
        if selected:
            retrieval_diagnostics["dataset_id"] = selected
        generation_diagnostics = {
            "stage": "retrieval",
            "provider_invoked": False,
            "structured_fallback": True,
        }
        return AnswerResponse(
            build_id=str(build_id),
            query=request.query or "unknown-query",
            status="retrieval_error",
            answer=None,
            evidence=(),
            claims=(),
            confidence="uncertain",
            retrieval_diagnostics=retrieval_diagnostics,
            generation_diagnostics=generation_diagnostics,
            model=None,
            error={
                "category": category,
                "message": message,
                "retryable": retryable,
                "stage": "retrieval",
            },
            fallback=fallback,
        )

    def _answer_prepared(
        self,
        request: AnswerRequest,
        prepared: _PreparedAnswerInput,
        *,
        timeout_seconds: float | None,
    ) -> AnswerResponse:
        bundle = prepared.bundle
        diagnostics = dict(bundle.diagnostics)
        diagnostics.pop("citation_targets", None)
        diagnostics.pop("dataset_id", None)
        selected = getattr(self.search_service, "serving_dataset_id", None)
        if selected:
            diagnostics["dataset_id"] = selected
        bundle = bundle.model_copy(update={"diagnostics": diagnostics})

        def fallback_for(reason: str) -> dict[str, Any]:
            return self._fallback_payload(bundle, prepared.retrieval_response, reason=reason)

        timeout = request.timeout_seconds if timeout_seconds is None else timeout_seconds
        if not bundle.is_generatable:
            return _response_from_generation(
                bundle,
                self.generator.run(bundle, timeout_seconds=timeout),
                fallback_for=fallback_for,
                citation_policy=self.citation_policy,
            )
        try:
            generator = self._generator_for(request.provider_id)
        except ProviderError as error:
            return self._error_response(
                bundle,
                self.generator,
                error,
                retrieval_response=prepared.retrieval_response,
            )
        try:
            result = generator.run(bundle, timeout_seconds=timeout)
        except ProviderError as error:
            return self._error_response(
                bundle,
                generator,
                error,
                retrieval_response=prepared.retrieval_response,
            )
        return _response_from_generation(
            bundle,
            result,
            fallback_for=fallback_for,
            citation_policy=self.citation_policy,
        )

    def answer(
        self,
        request: AnswerRequest | EvidenceBundle | SearchRequest | Mapping[str, Any] | str,
        *,
        timeout_seconds: float | None = None,
    ) -> AnswerResponse:
        """Return one structured answer response for a bundle or search request."""

        normalized = _coerce_request(request)
        try:
            prepared = self._prepare_request(
                normalized, search_request=request if isinstance(request, SearchRequest) else None,
            )
        except (CursorMismatch, CursorError):
            # Cursor errors are transport-level request errors, not a model or
            # retrieval outage; the CLI/API map them to their normal 409/422
            # contract instead of turning them into a business answer status.
            raise
        except Exception as error:
            return self._retrieval_error_response(normalized, error)
        return self._answer_prepared(
            normalized,
            prepared,
            timeout_seconds=timeout_seconds,
        )

    @staticmethod
    def _validate_retry_options(
        max_retries: int,
        retry_backoff_seconds: float,
    ) -> tuple[int, float]:
        if type(max_retries) is not int or not 0 <= max_retries <= MAX_RETRIES:
            raise ValueError(f"max_retries must be an integer between 0 and {MAX_RETRIES}")
        if (
            isinstance(retry_backoff_seconds, bool)
            or not math.isfinite(float(retry_backoff_seconds))
            or not 0.0 <= float(retry_backoff_seconds) <= MAX_RETRY_BACKOFF_SECONDS
        ):
            raise ValueError(
                "retry_backoff_seconds must be finite and between 0 and "
                f"{MAX_RETRY_BACKOFF_SECONDS:g}"
            )
        return max_retries, float(retry_backoff_seconds)

    @staticmethod
    def _with_runtime_diagnostics(
        response: AnswerResponse,
        *,
        attempts: int,
        max_retries: int,
        retry_backoff_seconds: float,
    ) -> AnswerResponse:
        runtime = {
            "runtime_version": ANSWER_RUNTIME_VERSION,
            "attempts": attempts,
            "retries": max(0, attempts - 1),
            "max_retries": max_retries,
            "retry_backoff_seconds": retry_backoff_seconds,
            "bounded": True,
        }
        retrieval_diagnostics = dict(response.retrieval_diagnostics)
        generation_diagnostics = dict(response.generation_diagnostics)
        if response.error is not None and response.error.stage == "retrieval":
            retrieval_diagnostics["answer_runtime"] = runtime
        else:
            generation_diagnostics["answer_runtime"] = runtime
        return response.model_copy(
            update={
                "retrieval_diagnostics": retrieval_diagnostics,
                "generation_diagnostics": generation_diagnostics,
            }
        )

    def answer_with_retry(
        self,
        request: AnswerRequest | EvidenceBundle | SearchRequest | Mapping[str, Any] | str,
        *,
        timeout_seconds: float | None = None,
        max_retries: int = 0,
        retry_backoff_seconds: float = 0.0,
    ) -> AnswerResponse:
        """Answer with a bounded retry policy while preserving one Bundle per attempt.

        Retrieval is retried only when it fails before a Bundle is available;
        once retrieval succeeds, subsequent retries reuse the same prepared
        Bundle.  Generation and retrieval errors remain explicit in the final
        response and never expose provider payloads or exception chains.
        """

        max_retries, retry_backoff_seconds = self._validate_retry_options(
            max_retries,
            retry_backoff_seconds,
        )
        normalized = _coerce_request(request)
        attempts = 0
        max_attempts = max_retries + 1
        response: AnswerResponse
        prepared: _PreparedAnswerInput | None = None
        reader = getattr(self.search_service, "repository", None)
        detail = getattr(self.search_service, "quest_projection_repository", None)
        dataset = getattr(self.search_service, "serving_dataset_id", None)
        while True:
            attempts += 1
            if prepared is None:
                try:
                    prepared = self._prepare_request(
                        normalized, search_request=request if isinstance(request, SearchRequest) else None,
                    )
                except (CursorMismatch, CursorError):
                    raise
                except Exception as error:
                    response = self._retrieval_error_response(normalized, error)
                else:
                    response = self._answer_prepared(
                        normalized,
                        prepared,
                        timeout_seconds=timeout_seconds,
                    )
            else:
                # A timeout must not turn an old bundle into a fresh grant.
                # Keep one search and the original bundle across attempts.
                if reader is not None:
                    try:
                        if (reader is not getattr(self.search_service, "repository", None)
                                or detail is not getattr(self.search_service, "quest_projection_repository", None)
                                or dataset != getattr(self.search_service, "serving_dataset_id", None)):
                            raise ValueError("answer source changed during retry")
                        if prepared.retrieval_response is None:
                            current = self._prepare_existing_bundle(prepared.bundle)
                        else:
                            current = self._bundle_from_search_response(
                                prepared.retrieval_response, query=normalized.query,
                                search_request=request if isinstance(request, SearchRequest) else None,
                            )
                        if (not current.is_generatable or current.evidence != prepared.bundle.evidence
                                or current.build_id != prepared.bundle.build_id):
                            raise ValueError("answer evidence changed during retry")
                    except Exception as error:
                        response = self._retrieval_error_response(normalized, error)
                        break
                response = self._answer_prepared(
                    normalized,
                    prepared,
                    timeout_seconds=timeout_seconds,
                )
            if (
                response.error is None
                or not response.error.retryable
                or attempts >= max_attempts
            ):
                break
            if retry_backoff_seconds:
                delay = min(
                    MAX_RETRY_BACKOFF_SECONDS,
                    retry_backoff_seconds * (2 ** (attempts - 1)),
                )
                time.sleep(delay)
        return self._with_runtime_diagnostics(
            response,
            attempts=attempts,
            max_retries=max_retries,
            retry_backoff_seconds=retry_backoff_seconds,
        )

    answer_with_retries = answer_with_retry

    generate = answer
    invoke = answer

    def answer_bundle(
        self,
        bundle: EvidenceBundle,
        *,
        timeout_seconds: float | None = None,
    ) -> AnswerResponse:
        """Convenience entry point for callers that already built a bundle."""

        return self.answer(
            AnswerRequest(evidence_bundle=bundle),
            timeout_seconds=timeout_seconds,
        )

    def answer_from_search_response(
        self,
        response: SearchResponse,
        *,
        query: str | None = None,
        timeout_seconds: float | None = None,
    ) -> AnswerResponse:
        """Build a Bundle from one frozen response and answer it."""

        bundle = self._bundle_from_search_response(response, query=query)
        return self._answer_prepared(
            AnswerRequest(evidence_bundle=bundle),
            _PreparedAnswerInput(bundle=bundle, retrieval_response=response),
            timeout_seconds=timeout_seconds,
        )


def answer_request(
    request: AnswerRequest | EvidenceBundle | SearchRequest | Mapping[str, Any] | str,
    *,
    provider: Any | None = None,
    search_service: SearchServiceLike | None = None,
    generation_config: GenerationConfig | None = None,
    citation_policy: CitationAuditPolicy | Mapping[str, Any] | None = None,
    remote: bool = False,
    allow_proprietary_text: bool = False,
) -> AnswerResponse:
    """Functional convenience wrapper around :class:`AnswerService`."""

    return AnswerService(
        provider,
        search_service=search_service,
        generation_config=generation_config,
        citation_policy=citation_policy,
        remote=remote,
        allow_proprietary_text=allow_proprietary_text,
    ).answer(request)


__all__ = [
    "ANSWER_RUNTIME_VERSION",
    "AnswerService",
    "AnswerServiceConfigurationError",
    "MAX_RETRIES",
    "MAX_RETRY_BACKOFF_SECONDS",
    "CitationAuditPolicy",
    "SearchServiceLike",
    "answer_request",
]
