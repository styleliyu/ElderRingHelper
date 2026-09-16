"""Application services shared by command-line and HTTP interfaces."""

from elden_rag.application.search_service import (
    API_SCHEMA_VERSION,
    EntityResponse,
    HealthResponse,
    IndexNotReady,
    SearchResponse,
    SearchService,
    VersionResponse,
)


def __getattr__(name: str):
    """Load answer runtime symbols lazily to keep search imports acyclic."""

    if name in {
        "ANSWER_RUNTIME_VERSION",
        "AnswerRuntime",
        "ConfiguredUnavailableProvider",
        "RetryPolicy",
        "build_answer_provider",
    }:
        from elden_rag.application import answer_runtime

        return getattr(answer_runtime, name)
    if name in {
        "ApplicationError",
        "AnswerRequest",
        "AnswerRequestInput",
        "AnswerQuestionRequest",
        "AnswerResult",
        "BusinessError",
        "EntityRequest",
        "EntityResult",
        "EntryDetailRequest",
        "EntryRequest",
        "FacadeError",
        "FacadeErrorCode",
        "FacadeErrorPayload",
        "FacadeResult",
        "FacadeSearchRequest",
        "FACADE_SCHEMA_VERSION",
        "KnowledgeFacade",
        "KnowledgeFacadeError",
        "KnowledgeSearchRequest",
        "SearchRequestInput",
        "SearchKnowledgeRequest",
        "SearchRequest",
        "SearchResult",
        "ServiceDiagnostics",
        "ServiceStatus",
        "ServiceStatusResponse",
        "ServiceStatusRequest",
        "StatusRequest",
    }:
        from elden_rag.application import facade

        return getattr(facade, name)
    raise AttributeError(name)


__all__ = [
    "ANSWER_RUNTIME_VERSION",
    "API_SCHEMA_VERSION",
    "AnswerRuntime",
    "AnswerRequest",
    "AnswerRequestInput",
    "AnswerQuestionRequest",
    "AnswerResult",
    "ApplicationError",
    "BusinessError",
    "ConfiguredUnavailableProvider",
    "EntityRequest",
    "EntityResult",
    "EntityResponse",
    "EntryDetailRequest",
    "EntryRequest",
    "FacadeError",
    "FacadeErrorCode",
    "FacadeErrorPayload",
    "FacadeResult",
    "FacadeSearchRequest",
    "FACADE_SCHEMA_VERSION",
    "HealthResponse",
    "IndexNotReady",
    "KnowledgeFacade",
    "KnowledgeFacadeError",
    "KnowledgeSearchRequest",
    "SearchResponse",
    "SearchRequest",
    "SearchRequestInput",
    "SearchKnowledgeRequest",
    "SearchResult",
    "SearchService",
    "ServiceDiagnostics",
    "ServiceStatus",
    "ServiceStatusResponse",
    "ServiceStatusRequest",
    "RetryPolicy",
    "StatusRequest",
    "VersionResponse",
    "build_answer_provider",
]
