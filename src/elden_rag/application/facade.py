"""Protocol-independent, read-only application boundary for P4.

The facade deliberately owns request coercion and business error mapping while
delegating retrieval, answer generation and entity projection to the existing
application services.  Transport adapters can therefore share one set of
semantics without importing FastAPI, MCP or any other protocol package.
"""

from __future__ import annotations

from collections.abc import Callable, Mapping
from dataclasses import dataclass
from enum import Enum
from typing import Any, Generic, Literal, TypeVar

from pydantic import (
    BaseModel,
    ConfigDict,
    Field,
    StrictBool,
    StrictInt,
    StrictStr,
    ValidationError,
    field_validator,
)

from elden_rag.application.answer_runtime import (
    ANSWER_RUNTIME_VERSION,
    AnswerRuntime,
)
from elden_rag.application.crafting_service import (
    CraftingDataError,
    CraftingNotFound,
    CraftingService,
)
from elden_rag.application.entry_detail_service import (
    EntryDetailNotFound,
    EntryDetailService,
)
from elden_rag.application.relation_graph_service import (
    RelationGraphDataError,
    RelationGraphNotFound,
    RelationGraphService,
)
from elden_rag.application.search_service import (
    API_SCHEMA_VERSION,
    EntityResponse,
    HealthResponse,
    IndexNotReady,
    SearchResponse,
    SearchService,
    VersionResponse,
)
from elden_rag.domain.answer import (
    AnswerRequest as DomainAnswerRequest,
    AnswerResponse,
    EvidenceBundle,
)
from elden_rag.domain.crafting import CraftingLinks, CraftingRequest
from elden_rag.domain.entry_detail import (
    EntryDetail,
    EntryDetailRequest as DomainEntryDetailRequest,
    EntryDetailResponse,
)
from elden_rag.domain.relation_graph import RelationGraph, RelationGraphRequest
from elden_rag.domain.character_directory import CharacterDirectory, CharacterDirectoryRequest
from elden_rag.retrieval import SearchRequest as DomainSearchRequest
from elden_rag.retrieval import StructuredFilters
from elden_rag.retrieval.pagination import CursorError, CursorMismatch
from elden_rag.storage import RepositoryVersionError
from elden_rag.application.random_entry_service import (
    RandomEntryRequest,
    RandomEntryResponse,
    RandomEntryService,
)


FACADE_SCHEMA_VERSION = "p4-knowledge-facade-v1"


class _FacadeModel(BaseModel):
    """Strict model base for protocol-neutral input and diagnostic DTOs."""

    model_config = ConfigDict(extra="forbid")


class SearchRequestInput(_FacadeModel):
    """JSON-friendly search input shared by future transport adapters."""

    query: StrictStr = Field(min_length=1)
    entity_types: tuple[StrictStr, ...] = ()
    content_scope: Literal["all", "base", "dlc"] = "all"
    stat_context: Literal["any", "default_pve", "shared", "pve", "pvp"] = "any"
    limit: StrictInt = Field(default=20, ge=1, le=10000)
    limit_per_group: StrictInt = Field(default=10, ge=1, le=10000)
    require_all_terms: StrictBool = False
    filters: dict[str, Any] = Field(default_factory=dict)
    cursor: StrictStr | None = None

    @field_validator("query")
    @classmethod
    def require_query_text(cls, value: str) -> str:
        if not value.strip():
            raise ValueError("query must not be empty")
        return value

    @field_validator("cursor")
    @classmethod
    def require_cursor_text(cls, value: str | None) -> str | None:
        if value is not None and not value.strip():
            raise ValueError("cursor must not be empty")
        return value

    @field_validator("filters", mode="before")
    @classmethod
    def require_filter_mapping(cls, value: Any) -> Any:
        if not isinstance(value, Mapping):
            raise TypeError("filters must be an object")
        return dict(value)

    def to_domain(self) -> DomainSearchRequest:
        """Convert to the existing retrieval request without reimplementing it."""

        return DomainSearchRequest(
            query=self.query,
            entity_types=tuple(self.entity_types),
            content_scope=self.content_scope,
            stat_context=self.stat_context,
            limit=self.limit,
            limit_per_group=self.limit_per_group,
            require_all_terms=self.require_all_terms,
            filters=StructuredFilters.from_mapping(self.filters),
            cursor=self.cursor,
        )

    @classmethod
    def from_domain(cls, request: DomainSearchRequest) -> "SearchRequestInput":
        return cls.model_validate(
            {
                "query": request.query,
                "entity_types": request.entity_types,
                "content_scope": request.content_scope,
                "stat_context": request.stat_context,
                "limit": request.limit,
                "limit_per_group": request.limit_per_group,
                "require_all_terms": request.require_all_terms,
                "filters": dict(request.filters.values()),
                "cursor": request.cursor,
            }
        )


class EntryRequest(_FacadeModel):
    """Stable input for entity/entry lookups."""

    entity_id: StrictStr = Field(min_length=1)

    @field_validator("entity_id")
    @classmethod
    def require_entity_id(cls, value: str) -> str:
        value = value.strip()
        if not value:
            raise ValueError("entity_id must not be empty")
        return value


class StatusRequest(_FacadeModel):
    """Explicit empty request for service status queries."""


class FacadeErrorCode(str, Enum):
    """Stable business errors; HTTP/MCP status mapping belongs to adapters."""

    INVALID_REQUEST = "invalid_request"
    NOT_FOUND = "not_found"
    CURSOR_MISMATCH = "cursor_mismatch"
    DATA_UNAVAILABLE = "data_unavailable"
    INDEX_NOT_READY = "index_not_ready"
    INTERNAL_ERROR = "internal_error"


_SAFE_ERROR_MESSAGES: dict[FacadeErrorCode, str] = {
    FacadeErrorCode.INVALID_REQUEST: "request is invalid",
    FacadeErrorCode.NOT_FOUND: "entry was not found",
    FacadeErrorCode.CURSOR_MISMATCH: "cursor does not match the active build",
    FacadeErrorCode.DATA_UNAVAILABLE: "requested data is unavailable",
    FacadeErrorCode.INDEX_NOT_READY: "search index is not ready",
    FacadeErrorCode.INTERNAL_ERROR: "internal application error",
}


class FacadeErrorPayload(_FacadeModel):
    """Safe, serializable business error data with no exception details."""

    schema_version: str = FACADE_SCHEMA_VERSION
    build_id: str | None = None
    profile: str | None = None
    status: Literal["error"] = "error"
    code: FacadeErrorCode
    message: str = Field(min_length=1)


class KnowledgeFacadeError(RuntimeError):
    """A transport-neutral business failure raised by :class:`KnowledgeFacade`."""

    def __init__(
        self,
        code: FacadeErrorCode | str,
        message: str | None = None,
        *,
        build_id: str | None = None,
        profile: str | None = None,
        transport_code: str | None = None,
    ) -> None:
        self.code = FacadeErrorCode(code)
        self.message = (message or _SAFE_ERROR_MESSAGES[self.code]).strip()
        if not self.message:
            self.message = _SAFE_ERROR_MESSAGES[self.code]
        self.build_id = build_id
        self.profile = profile
        # A legacy adapter may need to retain a historical wire code while the
        # protocol-neutral business code remains stable (for example,
        # ``invalid_cursor`` versus ``invalid_request``).
        self.transport_code = transport_code
        super().__init__(self.message)

    @property
    def status(self) -> Literal["error"]:
        return "error"

    def as_payload(self) -> FacadeErrorPayload:
        return FacadeErrorPayload(
            build_id=self.build_id,
            code=self.code,
            message=self.message,
            profile=self.profile,
        )

    def as_dict(self) -> dict[str, Any]:
        return self.as_payload().model_dump(mode="json")


# Short names are useful to adapters and keep the public contract discoverable.
FacadeError = KnowledgeFacadeError
BusinessError = KnowledgeFacadeError
ApplicationError = KnowledgeFacadeError


T = TypeVar("T")


@dataclass(frozen=True, slots=True)
class FacadeResult(Generic[T]):
    """Optional-result form for adapters that do not want exception control flow."""

    status: Literal["ok", "error"]
    value: T | None = None
    error: FacadeErrorPayload | None = None
    build_id: str | None = None
    profile: str | None = None

    def __post_init__(self) -> None:
        if self.status == "ok":
            if self.value is None or self.error is not None:
                raise ValueError("successful facade result needs a value only")
        elif self.status == "error":
            if self.value is not None or self.error is None:
                raise ValueError("failed facade result needs an error only")
        else:
            raise ValueError("unsupported facade result status")

    @property
    def ok(self) -> bool:
        return self.status == "ok"

    def unwrap(self) -> T:
        if self.error is not None:
            raise KnowledgeFacadeError(
                self.error.code,
                self.error.message,
                build_id=self.error.build_id,
                profile=self.profile,
            )
        assert self.value is not None
        return self.value

    def as_dict(self) -> dict[str, Any]:
        value: Any = self.value
        if hasattr(value, "model_dump"):
            value = value.model_dump(mode="json")
        return {
            "status": self.status,
            "value": value,
            "error": self.error.model_dump(mode="json") if self.error else None,
            "build_id": self.build_id,
            "profile": self.profile,
        }

    def model_dump(self, *, mode: str = "python") -> dict[str, Any]:
        payload = self.as_dict()
        if (
            mode == "json"
            and self.value is not None
            and hasattr(self.value, "model_dump")
        ):
            payload["value"] = self.value.model_dump(mode="json")
        return payload


class ServiceDiagnostics(_FacadeModel):
    """Operator-safe diagnostics returned by the shared application boundary."""

    schema_version: str = ANSWER_RUNTIME_VERSION
    build_id: str | None = None
    status: Literal["ready", "not_ready"]
    retrieval: dict[str, Any] = Field(default_factory=dict)
    answering: dict[str, Any] = Field(default_factory=dict)


# Result aliases make the facade contract explicit without duplicating the
# stable P1/P3 response models or changing their wire schemas.
SearchResult = SearchResponse
AnswerResult = AnswerResponse
EntityResult = EntityResponse
EntryDetailResult = EntryDetail
CraftingResult = CraftingLinks
CraftingLinksResult = CraftingLinks
ServiceStatus = HealthResponse
ServiceStatusResponse = HealthResponse
# Keep the established positional dataclass available under its familiar
# name; the strict JSON/Pydantic form is explicitly named ``SearchRequestInput``.
SearchRequest = DomainSearchRequest
AnswerRequest = DomainAnswerRequest
AnswerRequestInput = DomainAnswerRequest
SearchKnowledgeRequest = SearchRequestInput
AnswerQuestionRequest = DomainAnswerRequest
EntryDetailRequest = DomainEntryDetailRequest
EntityRequest = EntryRequest
ServiceStatusRequest = StatusRequest
FacadeSearchRequest = SearchRequestInput
KnowledgeSearchRequest = SearchRequestInput


class KnowledgeFacade:
    """Shared read-only application API for REST, MCP and CLI adapters.

    The facade has no transport dependencies.  It accepts either the strict
    facade DTOs or the existing domain request objects, then delegates to the
    already-tested ``SearchService`` and ``AnswerRuntime`` implementations.
    """

    version = FACADE_SCHEMA_VERSION

    def __init__(
        self,
        search_service: SearchService | None = None,
        *,
        answer_runtime: AnswerRuntime | None = None,
        startup_error: str | None = None,
        entry_detail_service: EntryDetailService | None = None,
        relation_graph_service: RelationGraphService | None = None,
        crafting_service: CraftingService | None = None,
    ) -> None:
        self.search_service = search_service
        self._answer_runtime = answer_runtime
        # Search and detail projections intentionally live in separate immutable
        # builds (schema v1 and schema v2).  Explicit detail services may
        # therefore bind a different, independently validated SearchService.
        self._entry_detail_service = entry_detail_service or (
            EntryDetailService(search_service) if search_service is not None else None
        )
        self._relation_graph_service = relation_graph_service or (
            RelationGraphService(search_service) if search_service is not None else None
        )
        self._crafting_service = crafting_service or (
            CraftingService(search_service) if search_service is not None else None
        )
        self._startup_error = (
            "validated search index is unavailable" if startup_error else None
        )
        if search_service is not None and answer_runtime is None:
            # Keep direct facade construction equivalent to the existing API
            # default: retrieval remains ready even when answering is disabled.
            self._answer_runtime = AnswerRuntime.from_config(search_service, None)

    @property
    def answer_runtime(self) -> AnswerRuntime | None:
        return self._answer_runtime

    def set_answer_runtime(self, runtime: AnswerRuntime | None) -> None:
        """Atomically replace the answer runtime while keeping one search build."""

        if runtime is not None:
            runtime_service = runtime.answer_service.search_service
            if runtime_service is not self.search_service:
                raise ValueError("answer runtime must use the facade search service")
        self._answer_runtime = runtime

    @property
    def profile(self) -> str | None:
        service = self.search_service
        if service is None:
            return None
        value = getattr(service, "profile", None)
        value = getattr(value, "value", value)
        text = str(value).strip() if value is not None else ""
        return text or None

    @property
    def build_id(self) -> str | None:
        service = self.search_service
        if service is None:
            return None
        try:
            value = getattr(service, "build_id", None)
        except Exception:
            return None
        text = str(value).strip() if value is not None else ""
        return text or None

    def _error(
        self,
        code: FacadeErrorCode,
        *,
        build_id: str | None = None,
    ) -> KnowledgeFacadeError:
        return KnowledgeFacadeError(
            code,
            build_id=self.build_id if build_id is None else build_id,
            profile=self.profile,
        )

    def _map_exception(self, exc: Exception) -> KnowledgeFacadeError:
        if isinstance(exc, KnowledgeFacadeError):
            return exc
        if isinstance(exc, CursorMismatch):
            return self._error(FacadeErrorCode.CURSOR_MISMATCH)
        if isinstance(exc, CursorError):
            return KnowledgeFacadeError(
                FacadeErrorCode.INVALID_REQUEST,
                build_id=self.build_id,
                profile=self.profile,
                transport_code="invalid_cursor",
            )
        if isinstance(exc, EntryDetailNotFound):
            return self._error(FacadeErrorCode.NOT_FOUND)
        if isinstance(exc, RelationGraphNotFound):
            return self._error(FacadeErrorCode.NOT_FOUND)
        if isinstance(exc, RelationGraphDataError):
            return self._error(FacadeErrorCode.DATA_UNAVAILABLE)
        if isinstance(exc, CraftingNotFound):
            return self._error(FacadeErrorCode.NOT_FOUND)
        if isinstance(exc, CraftingDataError):
            return self._error(FacadeErrorCode.DATA_UNAVAILABLE)
        if isinstance(
            exc, (IndexNotReady, RepositoryVersionError, FileNotFoundError, OSError)
        ):
            return self._error(FacadeErrorCode.INDEX_NOT_READY)
        if isinstance(exc, (ValidationError, TypeError, ValueError)):
            return self._error(FacadeErrorCode.INVALID_REQUEST)
        return self._error(FacadeErrorCode.INTERNAL_ERROR)

    def _invoke(
        self,
        operation: Callable[[], T],
        *,
        expected_build_id: str | None = None,
    ) -> T:
        try:
            value = operation()
        except Exception as exc:
            raise self._map_exception(exc) from None
        if expected_build_id is not None:
            actual_build_id = getattr(value, "build_id", None)
            if actual_build_id != expected_build_id:
                raise self._error(FacadeErrorCode.DATA_UNAVAILABLE)
        return value

    def _require_service(self) -> SearchService:
        if self.search_service is None:
            raise self._error(FacadeErrorCode.INDEX_NOT_READY)
        return self.search_service

    def _require_answer_runtime(self) -> AnswerRuntime:
        if self._answer_runtime is None:
            raise self._error(FacadeErrorCode.INDEX_NOT_READY)
        return self._answer_runtime

    @staticmethod
    def _coerce_search_request(
        request: SearchRequestInput | DomainSearchRequest | Mapping[str, Any] | str,
    ) -> DomainSearchRequest:
        if isinstance(request, DomainSearchRequest):
            return request
        if isinstance(request, SearchRequestInput):
            return request.to_domain()
        if isinstance(request, str):
            return DomainSearchRequest(request)
        if isinstance(request, Mapping):
            return SearchRequestInput.model_validate(request).to_domain()
        raise TypeError(
            "search request must be a facade request, domain request, mapping, or string"
        )

    @staticmethod
    def _coerce_entry_request(
        request: EntryRequest | Mapping[str, Any] | str,
    ) -> EntryRequest:
        if isinstance(request, EntryRequest):
            return request
        if isinstance(request, str):
            return EntryRequest(entity_id=request)
        if isinstance(request, Mapping):
            return EntryRequest.model_validate(request)
        raise TypeError("entry request must be an EntryRequest, mapping, or string")

    @staticmethod
    def _coerce_entry_detail_request(
        request: (DomainEntryDetailRequest | EntryRequest | Mapping[str, Any] | str),
    ) -> DomainEntryDetailRequest:
        if isinstance(request, DomainEntryDetailRequest):
            return request
        if isinstance(request, EntryRequest):
            return DomainEntryDetailRequest(entity_id=request.entity_id)
        if isinstance(request, str):
            return DomainEntryDetailRequest(entity_id=request)
        if isinstance(request, Mapping):
            return DomainEntryDetailRequest.model_validate(request)
        raise TypeError(
            "detail request must be an EntryDetailRequest, EntryRequest, mapping, or string"
        )

    @staticmethod
    def _coerce_relation_graph_request(
        request: RelationGraphRequest | Mapping[str, Any] | str,
    ) -> RelationGraphRequest:
        if isinstance(request, RelationGraphRequest):
            return request
        if isinstance(request, str):
            return RelationGraphRequest(entity_id=request)
        if isinstance(request, Mapping):
            return RelationGraphRequest.model_validate(request)
        model_dump = getattr(request, "model_dump", None)
        if callable(model_dump):
            return RelationGraphRequest.model_validate(model_dump(mode="python"))
        raise TypeError(
            "relation graph request must be a RelationGraphRequest, mapping, or string"
        )

    @staticmethod
    def _coerce_crafting_request(
        request: CraftingRequest | Mapping[str, Any] | str,
    ) -> CraftingRequest:
        if isinstance(request, CraftingRequest):
            return request
        if isinstance(request, str):
            return CraftingRequest(entity_id=request)
        if isinstance(request, Mapping):
            return CraftingRequest.model_validate(request)
        model_dump = getattr(request, "model_dump", None)
        if callable(model_dump):
            return CraftingRequest.model_validate(model_dump(mode="python"))
        raise TypeError(
            "crafting request must be a CraftingRequest, mapping, or string"
        )

    @staticmethod
    def _coerce_answer_request(
        request: (
            DomainAnswerRequest
            | EvidenceBundle
            | DomainSearchRequest
            | SearchRequestInput
            | Mapping[str, Any]
            | str
        ),
    ) -> DomainAnswerRequest:
        if isinstance(request, DomainAnswerRequest):
            return request
        if isinstance(request, EvidenceBundle):
            return DomainAnswerRequest(evidence_bundle=request)
        if isinstance(request, SearchRequestInput):
            return DomainAnswerRequest(search_request=request.to_domain())
        if isinstance(request, DomainSearchRequest):
            return DomainAnswerRequest(search_request=request)
        if isinstance(request, str):
            return DomainAnswerRequest(query=request)
        if isinstance(request, Mapping):
            return DomainAnswerRequest.model_validate(request)
        raise TypeError(
            "answer request must be an AnswerRequest, evidence bundle, search request, mapping, or string"
        )

    def search(
        self,
        request: SearchRequestInput | DomainSearchRequest | Mapping[str, Any] | str,
    ) -> SearchResponse:
        """Run one search while preserving the existing P1 response model."""

        try:
            normalized = self._coerce_search_request(request)
        except Exception as exc:
            raise self._map_exception(exc) from None
        service = self._require_service()
        return self._invoke(
            lambda: service.search(normalized),
            expected_build_id=self.build_id,
        )

    def answer(
        self,
        request: (
            DomainAnswerRequest
            | EvidenceBundle
            | DomainSearchRequest
            | SearchRequestInput
            | Mapping[str, Any]
            | str
        ),
        *,
        timeout_seconds: float | None = None,
        max_retries: int | None = None,
        retry_backoff_seconds: float | None = None,
    ) -> AnswerResponse:
        """Answer through the configured runtime and the same retrieval build."""

        try:
            normalized = self._coerce_answer_request(request)
        except Exception as exc:
            raise self._map_exception(exc) from None
        runtime = self._require_answer_runtime()
        return self._invoke(
            lambda: runtime.answer(
                normalized,
                timeout_seconds=timeout_seconds,
                max_retries=max_retries,
                retry_backoff_seconds=retry_backoff_seconds,
            ),
            expected_build_id=self.build_id,
        )

    search_knowledge = search
    answer_question = answer

    def get_entity(
        self,
        request: EntryRequest | Mapping[str, Any] | str,
        *,
        require_found: bool = False,
    ) -> EntityResponse:
        """Read the legacy entity response; unknown entities remain HTTP-200 compatible."""

        try:
            normalized = self._coerce_entry_request(request)
        except Exception as exc:
            raise self._map_exception(exc) from None
        service = self._require_service()
        response = self._invoke(
            lambda: service.get_entity(normalized.entity_id),
            expected_build_id=self.build_id,
        )
        if require_found and response.status == "unknown_entity":
            raise self._error(FacadeErrorCode.NOT_FOUND, build_id=response.build_id)
        return response

    def get_legacy_entity(
        self, request: EntryRequest | Mapping[str, Any] | str
    ) -> EntityResponse:
        """Explicit alias for the response-compatible entity lookup."""

        return self.get_entity(request)

    def get_entry(
        self, request: EntryRequest | Mapping[str, Any] | str
    ) -> EntityResponse:
        """Strict entry lookup for adapters whose contract uses ``not_found``."""

        return self.get_entity(request, require_found=True)

    entity = get_entity

    def _require_entry_detail_service(self) -> EntryDetailService:
        if self._entry_detail_service is None:
            raise self._error(FacadeErrorCode.INDEX_NOT_READY)
        return self._entry_detail_service

    def _projection_build_id(self, service: Any) -> str | None:
        value = getattr(service, "build_id", None)
        if value is None:
            bound = getattr(service, "search_service", None)
            value = getattr(bound, "build_id", None)
        text = str(value).strip() if value is not None else ""
        return text or self.build_id

    def get_entry_detail(
        self,
        request: DomainEntryDetailRequest | EntryRequest | Mapping[str, Any] | str,
    ) -> EntryDetail:
        """Return the additive typed detail while leaving ``get_entity`` legacy."""

        try:
            normalized = self._coerce_entry_detail_request(request)
        except Exception as exc:
            raise self._map_exception(exc) from None
        detail_service = self._require_entry_detail_service()
        return self._invoke(
            lambda: detail_service.get_detail(normalized),
            expected_build_id=self._projection_build_id(detail_service),
        )

    get_typed_entry_detail = get_entry_detail
    get_entry_detail_v1 = get_entry_detail

    def get_random_entry(
        self, request: RandomEntryRequest | Mapping[str, Any],
    ) -> RandomEntryResponse:
        detail = self._require_entry_detail_service()
        return self._invoke(
            lambda: RandomEntryService(
                detail.search_service.repository, public_only=detail.is_public_profile,
            ).select(RandomEntryRequest.model_validate(request)),
            expected_build_id=self._projection_build_id(detail),
        )

    def _require_relation_graph_service(self) -> RelationGraphService:
        if self._relation_graph_service is None:
            raise self._error(FacadeErrorCode.INDEX_NOT_READY)
        return self._relation_graph_service

    def get_entry_graph(
        self,
        request: RelationGraphRequest | Mapping[str, Any] | str,
    ) -> RelationGraph:
        """Return a bounded reviewed relationship graph for one entry."""

        try:
            normalized = self._coerce_relation_graph_request(request)
        except Exception as exc:
            raise self._map_exception(exc) from None
        graph_service = self._require_relation_graph_service()
        return self._invoke(
            lambda: graph_service.get_graph(normalized),
            expected_build_id=self._projection_build_id(graph_service),
        )

    get_relation_graph = get_entry_graph
    get_graph = get_entry_graph

    def get_character_directory(
        self,
        request: CharacterDirectoryRequest | Mapping[str, Any] | None = None,
    ) -> CharacterDirectory:
        try:
            normalized = (
                request if isinstance(request, CharacterDirectoryRequest)
                else CharacterDirectoryRequest.model_validate(request or {})
            )
        except Exception as exc:
            raise self._map_exception(exc) from None
        graph_service = self._require_relation_graph_service()
        return self._invoke(
            lambda: graph_service.get_character_directory(normalized),
            expected_build_id=self._projection_build_id(graph_service),
        )

    def _require_crafting_service(self) -> CraftingService:
        if self._crafting_service is None:
            raise self._error(FacadeErrorCode.INDEX_NOT_READY)
        return self._crafting_service

    def get_crafting_links(
        self,
        request: CraftingRequest | Mapping[str, Any] | str,
    ) -> CraftingLinks:
        """Return the bounded product/material crafting projection."""

        try:
            normalized = self._coerce_crafting_request(request)
        except Exception as exc:
            raise self._map_exception(exc) from None
        crafting_service = self._require_crafting_service()
        return self._invoke(
            lambda: crafting_service.get_crafting_links(normalized),
            expected_build_id=self._projection_build_id(crafting_service),
        )

    get_recipe_links = get_crafting_links
    get_crafting = get_crafting_links

    def health(self) -> HealthResponse:
        """Return retrieval health plus the safe answering projection."""

        service = self._require_service()
        response = self._invoke(
            lambda: service.health(),
            expected_build_id=self.build_id,
        )
        runtime = self._answer_runtime
        if runtime is None:
            return response
        try:
            answering = runtime.diagnostics().get("answering", {})
        except Exception:
            answering = {}
        return response.model_copy(
            update={
                "answering_status": answering.get("status"),
                "answering_provider": answering.get("provider_id"),
            }
        )

    def get_service_status(
        self, request: StatusRequest | Mapping[str, Any] | None = None
    ) -> HealthResponse:
        if request is not None:
            try:
                if isinstance(request, StatusRequest):
                    StatusRequest.model_validate(request.model_dump())
                elif isinstance(request, Mapping):
                    StatusRequest.model_validate(request)
                else:
                    raise TypeError(
                        "status request must be a StatusRequest or empty mapping"
                    )
            except Exception as exc:
                raise self._map_exception(exc) from None
        return self.health()

    status = get_service_status

    def diagnostics(self) -> ServiceDiagnostics:
        """Return diagnostics without exposing paths, secrets, text or tracebacks."""

        runtime = self._answer_runtime
        if runtime is not None:
            try:
                return ServiceDiagnostics.model_validate(runtime.diagnostics())
            except Exception:
                pass
        if self.search_service is None:
            return ServiceDiagnostics(
                status="not_ready",
                build_id=None,
                retrieval={
                    "status": "not_ready",
                    "detail": self._startup_error or "search index is not ready",
                },
                answering={"status": "not_ready"},
            )
        return ServiceDiagnostics(
            build_id=self.build_id,
            status="ready",
            retrieval={
                "status": "ready",
                "build_id": self.build_id,
                "profile": self.profile,
            },
            answering={"status": "not_ready"},
        )

    def version_info(self) -> VersionResponse:
        """Return the existing version contract, including a nullable build ID."""

        service = self.search_service
        if service is None:
            return VersionResponse(build_id=None)
        return self._invoke(
            lambda: service.version(),
            expected_build_id=None,
        )

    version_response = version_info

    def _result(self, operation: Callable[[], T]) -> FacadeResult[T]:
        try:
            value = operation()
        except KnowledgeFacadeError as exc:
            return FacadeResult(
                status="error",
                error=exc.as_payload(),
                build_id=exc.build_id,
                profile=exc.profile,
            )
        return FacadeResult(
            status="ok",
            value=value,
            build_id=getattr(value, "build_id", None) or self.build_id,
            profile=self.profile,
        )

    def try_search(
        self,
        request: SearchRequestInput | DomainSearchRequest | Mapping[str, Any] | str,
    ) -> FacadeResult[SearchResponse]:
        return self._result(lambda: self.search(request))

    try_search_knowledge = try_search

    def try_answer(
        self,
        request: (
            DomainAnswerRequest
            | EvidenceBundle
            | DomainSearchRequest
            | SearchRequestInput
            | Mapping[str, Any]
            | str
        ),
        *,
        timeout_seconds: float | None = None,
        max_retries: int | None = None,
        retry_backoff_seconds: float | None = None,
    ) -> FacadeResult[AnswerResponse]:
        return self._result(
            lambda: self.answer(
                request,
                timeout_seconds=timeout_seconds,
                max_retries=max_retries,
                retry_backoff_seconds=retry_backoff_seconds,
            )
        )

    try_answer_question = try_answer

    def try_get_entity(
        self,
        request: EntryRequest | Mapping[str, Any] | str,
        *,
        require_found: bool = False,
    ) -> FacadeResult[EntityResponse]:
        return self._result(
            lambda: self.get_entity(request, require_found=require_found)
        )

    def try_get_entry(
        self, request: EntryRequest | Mapping[str, Any] | str
    ) -> FacadeResult[EntityResponse]:
        return self._result(lambda: self.get_entry(request))

    def try_get_entry_detail(
        self,
        request: DomainEntryDetailRequest | EntryRequest | Mapping[str, Any] | str,
    ) -> FacadeResult[EntryDetail]:
        return self._result(lambda: self.get_entry_detail(request))

    def try_get_entry_graph(
        self,
        request: RelationGraphRequest | Mapping[str, Any] | str,
    ) -> FacadeResult[RelationGraph]:
        return self._result(lambda: self.get_entry_graph(request))

    try_get_relation_graph = try_get_entry_graph
    try_get_graph = try_get_entry_graph

    def try_get_crafting_links(
        self,
        request: CraftingRequest | Mapping[str, Any] | str,
    ) -> FacadeResult[CraftingLinks]:
        return self._result(lambda: self.get_crafting_links(request))

    try_get_recipe_links = try_get_crafting_links
    try_get_crafting = try_get_crafting_links

    try_get_typed_entry_detail = try_get_entry_detail
    try_get_entry_detail_v1 = try_get_entry_detail

    def try_health(self) -> FacadeResult[HealthResponse]:
        return self._result(self.health)

    def try_get_service_status(
        self, request: StatusRequest | Mapping[str, Any] | None = None
    ) -> FacadeResult[HealthResponse]:
        return self._result(lambda: self.get_service_status(request))

    try_status = try_get_service_status


__all__ = [
    "API_SCHEMA_VERSION",
    "ApplicationError",
    "AnswerRequest",
    "AnswerRequestInput",
    "AnswerQuestionRequest",
    "AnswerResult",
    "AnswerResponse",
    "BusinessError",
    "CraftingDataError",
    "CraftingLinks",
    "CraftingLinksResult",
    "CraftingNotFound",
    "CraftingRequest",
    "CraftingResult",
    "CraftingService",
    "EntityRequest",
    "EntityResult",
    "EntryRequest",
    "EntryDetailRequest",
    "EntryDetailNotFound",
    "EntryDetailResult",
    "EntryDetail",
    "EntryDetailResponse",
    "EntryDetailService",
    "RelationGraph",
    "RelationGraphDataError",
    "RelationGraphNotFound",
    "RelationGraphRequest",
    "RelationGraphService",
    "FacadeError",
    "FacadeErrorCode",
    "FacadeErrorPayload",
    "FacadeResult",
    "FacadeSearchRequest",
    "FACADE_SCHEMA_VERSION",
    "HealthResponse",
    "KnowledgeFacade",
    "KnowledgeFacadeError",
    "KnowledgeSearchRequest",
    "SearchRequest",
    "SearchRequestInput",
    "SearchKnowledgeRequest",
    "SearchResponse",
    "SearchResult",
    "ServiceDiagnostics",
    "ServiceStatus",
    "ServiceStatusResponse",
    "StatusRequest",
    "ServiceStatusRequest",
]
