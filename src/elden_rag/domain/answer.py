"""P3 answer and evidence contracts.

The answer layer deliberately has no dependency on a model SDK.  ``Evidence``
and ``EvidenceBundle`` are the only facts a provider is allowed to receive;
provider output is represented separately and is parsed again at the local
boundary before it can become an answer response.
"""

from __future__ import annotations

from collections.abc import Mapping
from datetime import date
from typing import Any, Literal

from pydantic import AliasChoices, Field, model_validator

from elden_rag.domain.p0 import StrictModel


AnswerSchemaVersion = Literal[1]
EvidenceKind = Literal["original_text", "structured_fact", "relationship"]
EvidenceStrength = Literal["direct", "cooccurrence", "inference"]
EvidenceType = Literal[
    "description",
    "npc_dialogue",
    "world_text",
    "location",
    "entity_name",
    "alias",
    "acquisition",
    "theme_tag",
    "stat",
    "relationship",
    "structured_fact",
    "text",
    "fact",
    "chunk",
    "relation",
]
BundleStatus = Literal["ready", "no_evidence", "insufficient_evidence"]
AnswerStatus = Literal["ok", "no_evidence", "insufficient_evidence", "refused"]
ConfidenceStatus = Literal["supported", "qualified", "uncertain", "refused"]
AnswerResponseStatus = AnswerStatus | Literal["provider_error", "retrieval_error"]
ErrorStage = Literal["retrieval", "generation"]


class EvidenceSourceRef(StrictModel):
    """A source pointer safe to carry with a selected evidence item.

    Local paths are retained for local auditing, while public projection may
    omit them.  No credential-bearing field is part of this contract.
    """

    source_id: str | None = None
    kind: Literal["fact", "opinion"] | None = None
    captured_at: date | None = None
    dataset: str | None = None
    file: str | None = None
    path: str | None = None
    record_ids: tuple[str, ...] = ()
    repository_url: str | None = None
    revision: str | None = None
    table: str | None = None
    url: str | None = None
    license: str | None = None
    usage_restrictions: str | None = None

    @model_validator(mode="after")
    def require_a_source_pointer(self) -> EvidenceSourceRef:
        if not any(
            (
                self.source_id,
                self.dataset,
                self.file,
                self.path,
                self.record_ids,
                self.repository_url,
                self.url,
            )
        ):
            raise ValueError("evidence source must contain a source pointer")
        return self


class Evidence(StrictModel):
    """One auditable fact or text fragment supplied to a provider."""

    schema_version: AnswerSchemaVersion = 1
    evidence_id: str = Field(min_length=1)
    chunk_id: str | None = None
    entity_id: str | None = None
    entity_ids: tuple[str, ...] = ()
    evidence_type: EvidenceType
    evidence_kind: EvidenceKind = "original_text"
    text: str | None = Field(
        default=None,
        validation_alias=AliasChoices("text", "content"),
    )
    structured_fact: dict[str, Any] | None = Field(
        default=None,
        validation_alias=AliasChoices("structured_fact", "fact", "payload"),
    )
    source_refs: tuple[EvidenceSourceRef, ...] = Field(
        min_length=1,
        validation_alias=AliasChoices("source_refs", "sources", "source_ref"),
    )
    game_version: str | None = None
    data_version: str | None = None
    build_id: str | None = None
    strength: EvidenceStrength = Field(
        default="direct",
        validation_alias=AliasChoices("strength", "evidence_strength"),
    )
    publicly_releasable: bool

    @model_validator(mode="before")
    @classmethod
    def normalize_evidence_aliases(cls, value: Any) -> Any:
        if not isinstance(value, Mapping):
            return value
        data = dict(value)
        if "source_refs" not in data:
            sources = data.pop("sources", None)
            source_ref = data.pop("source_ref", None)
            if sources is not None:
                data["source_refs"] = sources
            elif source_ref is not None:
                data["source_refs"] = [source_ref]
        else:
            data.pop("sources", None)
            data.pop("source_ref", None)
        if "text" not in data and "content" in data:
            data["text"] = data.pop("content")
        else:
            data.pop("content", None)
        if "structured_fact" not in data:
            fact = data.pop("fact", None)
            payload = data.pop("payload", None)
            if fact is not None:
                data["structured_fact"] = fact
            elif payload is not None:
                data["structured_fact"] = payload
        else:
            data.pop("fact", None)
            data.pop("payload", None)
        if "strength" not in data and "evidence_strength" in data:
            data["strength"] = data.pop("evidence_strength")
        else:
            data.pop("evidence_strength", None)
        if data.get("evidence_kind") is None:
            data["evidence_kind"] = "original_text" if data.get("text") or data.get("content") else "structured_fact"
        if data.get("strength") is None:
            data["strength"] = "direct"
        return data

    @model_validator(mode="after")
    def require_supported_content(self) -> Evidence:
        if not self.text or not self.text.strip():
            if not self.structured_fact:
                raise ValueError("evidence must contain text or a structured fact")
        if not self.entity_id and not self.entity_ids:
            raise ValueError("evidence must identify at least one entity")
        if self.entity_id and self.entity_ids and self.entity_id not in self.entity_ids:
            raise ValueError("entity_id must be included in entity_ids when both are set")
        if self.evidence_kind == "original_text" and not self.text:
            raise ValueError("original_text evidence must contain text")
        if self.evidence_kind == "structured_fact" and not self.structured_fact:
            raise ValueError("structured_fact evidence must contain a structured fact")
        return self


class EvidenceBundle(StrictModel):
    """A request-scoped, immutable set of evidence selected for one answer."""

    schema_version: AnswerSchemaVersion = 1
    bundle_id: str = Field(min_length=1)
    query: str = Field(min_length=1)
    build_id: str = Field(min_length=1)
    status: BundleStatus = "ready"
    evidence: tuple[Evidence, ...] = ()
    retrieval_profile: str = Field(default="p1", min_length=1)
    data_scope: Literal["local-full", "public-demo"] | None = None
    diagnostics: dict[str, Any] = Field(default_factory=dict)

    @model_validator(mode="after")
    def validate_bundle(self) -> EvidenceBundle:
        evidence_ids = [item.evidence_id for item in self.evidence]
        if len(evidence_ids) != len(set(evidence_ids)):
            raise ValueError("evidence IDs must be unique within a bundle")
        mismatched = sorted(
            {
                item.build_id
                for item in self.evidence
                if item.build_id is not None and item.build_id != self.build_id
            }
        )
        if mismatched:
            raise ValueError("all evidence must belong to the bundle build")
        if not self.evidence and self.status == "ready":
            object.__setattr__(self, "status", "no_evidence")
        if self.evidence and self.status == "no_evidence":
            # A selector may retain candidates while declaring that none are
            # sufficient for generation; this is a valid, explicit boundary.
            return self
        return self

    @property
    def evidence_ids(self) -> tuple[str, ...]:
        return tuple(item.evidence_id for item in self.evidence)

    @property
    def is_generatable(self) -> bool:
        return self.status == "ready" and bool(self.evidence)


class SearchRequestRef(StrictModel):
    """JSON-friendly reference to a structured search request.

    This is intentionally a reference, not a second retrieval implementation;
    the answer service can hand it to the existing Search Service later.
    """

    query: str = Field(min_length=1)
    entity_types: tuple[str, ...] = ()
    content_scope: Literal["all", "base", "dlc"] = "all"
    stat_context: Literal["any", "default_pve", "shared", "pve", "pvp"] = "any"
    limit: int = Field(default=20, ge=1, le=10000)
    limit_per_group: int = Field(default=10, ge=1, le=10000)
    require_all_terms: bool = False
    filters: dict[str, Any] = Field(default_factory=dict)
    cursor: str | None = None

    @model_validator(mode="after")
    def normalize_request(self) -> SearchRequestRef:
        if not self.query.strip():
            raise ValueError("search request query must not be empty")
        if self.cursor is not None and not self.cursor.strip():
            raise ValueError("search request cursor must not be empty")
        return self


class AnswerRequest(StrictModel):
    """Input accepted by the shared answer service and its transports.

    Callers may provide an existing bundle or a search request reference.  A
    bare query is supported as a small JSON/CLI convenience and is normalized
    into a search request reference; no retrieval is performed here.
    """

    schema_version: AnswerSchemaVersion = 1
    query: str | None = None
    search_request: SearchRequestRef | None = None
    evidence_bundle: EvidenceBundle | None = None
    provider_id: str | None = Field(default=None, min_length=1)
    timeout_seconds: float = Field(default=30.0, gt=0, le=300)

    @model_validator(mode="before")
    @classmethod
    def normalize_domain_search_request(cls, value: Any) -> Any:
        if not isinstance(value, Mapping):
            return value
        data = dict(value)
        request = data.get("search_request")
        if request is not None and not isinstance(request, Mapping):
            if hasattr(request, "model_dump"):
                data["search_request"] = request.model_dump(mode="python")
            elif hasattr(request, "query"):
                filters = getattr(request, "filters", {})
                if not isinstance(filters, Mapping) and hasattr(filters, "values"):
                    filters = dict(filters.values())
                data["search_request"] = {
                    key: getattr(request, key)
                    for key in (
                        "query",
                        "entity_types",
                        "content_scope",
                        "stat_context",
                        "limit",
                        "limit_per_group",
                        "require_all_terms",
                        "cursor",
                    )
                    if hasattr(request, key)
                } | {"filters": dict(filters or {})}
        return data

    @model_validator(mode="after")
    def require_answer_source(self) -> AnswerRequest:
        if self.search_request is not None and self.evidence_bundle is not None:
            raise ValueError("answer request must choose a search request or evidence bundle")
        if self.search_request is None and self.evidence_bundle is None and self.query is None:
            raise ValueError("answer request needs a search request, evidence bundle, or query")
        query = self.query
        if self.search_request is not None:
            if query is not None and query.strip() != self.search_request.query.strip():
                raise ValueError("answer request query disagrees with search request")
            object.__setattr__(self, "query", self.search_request.query)
        elif self.evidence_bundle is not None:
            if query is not None and query.strip() != self.evidence_bundle.query.strip():
                raise ValueError("answer request query disagrees with evidence bundle")
            object.__setattr__(self, "query", self.evidence_bundle.query)
        else:
            assert query is not None
            if not query.strip():
                raise ValueError("answer request query must not be empty")
            object.__setattr__(self, "search_request", SearchRequestRef(query=query))
        return self


class AnswerClaim(StrictModel):
    """One generated statement and the evidence IDs it claims to organize."""

    schema_version: AnswerSchemaVersion = 1
    claim_id: str = Field(min_length=1)
    text: str = Field(min_length=1)
    evidence_ids: tuple[str, ...] = Field(
        min_length=1,
        validation_alias=AliasChoices("evidence_ids", "citations"),
    )
    confidence: Literal["supported", "qualified", "uncertain"] = "supported"

    @model_validator(mode="after")
    def normalize_claim(self) -> AnswerClaim:
        if not self.text.strip():
            raise ValueError("answer claim text must not be empty")
        if len(self.evidence_ids) != len(set(self.evidence_ids)):
            object.__setattr__(self, "evidence_ids", tuple(dict.fromkeys(self.evidence_ids)))
        return self


class ProviderOutput(StrictModel):
    """The only structured output accepted from an untrusted provider."""

    schema_version: AnswerSchemaVersion = 1
    status: AnswerStatus
    answer: str | None = None
    claims: tuple[AnswerClaim, ...] = ()
    refusal_reason: str | None = None

    @model_validator(mode="after")
    def enforce_output_shape(self) -> ProviderOutput:
        if self.status == "ok":
            if not self.answer or not self.answer.strip():
                raise ValueError("successful provider output needs an answer")
            if not self.claims:
                raise ValueError("successful provider output needs claims")
            if self.refusal_reason is not None:
                raise ValueError("successful provider output cannot contain a refusal")
        elif self.claims:
            raise ValueError("non-success provider output cannot contain claims")
        if self.status == "refused" and not (
            (self.refusal_reason and self.refusal_reason.strip())
            or (self.answer and self.answer.strip())
        ):
            raise ValueError("refused provider output needs a reason")
        return self


class ModelMetadata(StrictModel):
    """Auditable model identity; secrets and raw provider payloads are excluded."""

    provider_id: str = Field(min_length=1)
    model_id: str = Field(min_length=1)
    protocol_version: str = Field(min_length=1)
    revision: str | None = None


AnswerErrorCategory = Literal[
    "provider_disabled",
    "provider_timeout",
    "provider_unavailable",
    "invalid_output",
    "forged_citation",
    "provider_configuration",
    "citation_missing",
    "citation_unsupported",
    "retrieval_timeout",
    "retrieval_unavailable",
    "retrieval_invalid",
]


class AnswerError(StrictModel):
    """Safe, serializable error information with no raw provider payload."""

    category: AnswerErrorCategory
    message: str = Field(min_length=1)
    retryable: bool = False
    stage: ErrorStage = "generation"


class AnswerResponse(StrictModel):
    """Transport-level answer contract shared by the CLI and HTTP layers."""

    schema_version: AnswerSchemaVersion = 1
    build_id: str = Field(min_length=1)
    query: str = Field(min_length=1)
    status: AnswerResponseStatus
    answer: str | None = None
    evidence: tuple[Evidence, ...] = ()
    claims: tuple[AnswerClaim, ...] = ()
    confidence: ConfidenceStatus
    retrieval_diagnostics: dict[str, Any] = Field(default_factory=dict)
    generation_diagnostics: dict[str, Any] = Field(default_factory=dict)
    model: ModelMetadata | None = None
    error: AnswerError | None = None
    fallback: dict[str, Any] | None = None

    @model_validator(mode="after")
    def enforce_response_boundary(self) -> AnswerResponse:
        if self.status == "ok":
            if not self.answer or not self.answer.strip() or not self.claims:
                raise ValueError("successful answer response needs answer and claims")
            if self.error is not None:
                raise ValueError("successful answer response cannot contain an error")
        elif self.claims:
            raise ValueError("non-success answer response cannot contain claims")
        if self.status in {"provider_error", "retrieval_error"} and self.error is None:
            raise ValueError(f"{self.status} response needs error information")
        return self


# Names used by later P3 tasks and integrations.  They are aliases, not
# duplicate models, so the JSON and validation semantics stay identical.
EvidenceItem = Evidence
AnswerEvidence = Evidence
AnswerFragment = AnswerClaim
ModelInfo = ModelMetadata
ProviderMetadata = ModelMetadata
ProviderResult = ProviderOutput
ProviderResponse = ProviderOutput


__all__ = [
    "AnswerClaim",
    "AnswerError",
    "AnswerErrorCategory",
    "AnswerEvidence",
    "AnswerFragment",
    "AnswerRequest",
    "AnswerResponse",
    "AnswerResponseStatus",
    "AnswerSchemaVersion",
    "AnswerStatus",
    "BundleStatus",
    "ConfidenceStatus",
    "Evidence",
    "EvidenceBundle",
    "EvidenceItem",
    "EvidenceKind",
    "EvidenceSourceRef",
    "EvidenceStrength",
    "EvidenceType",
    "ErrorStage",
    "ModelInfo",
    "ModelMetadata",
    "ProviderOutput",
    "ProviderMetadata",
    "ProviderResponse",
    "ProviderResult",
    "SearchRequestRef",
]
