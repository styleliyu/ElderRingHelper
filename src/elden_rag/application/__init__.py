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
        "CraftingDataError",
        "CraftingLinksService",
        "CraftingNotFound",
        "CraftingService",
        "RecipeService",
    }:
        from elden_rag.application import crafting_service

        return getattr(crafting_service, name)
    if name in {
        "GraphService",
        "RelationGraphDataError",
        "RelationGraphNotFound",
        "RelationGraphService",
        "RelationshipGraphService",
    }:
        from elden_rag.application import relation_graph_service

        return getattr(relation_graph_service, name)
    if name in {
        "CraftingLink",
        "CraftingLinks",
        "CraftingLinksResponse",
        "CraftingRequest",
        "CraftingResponse",
        "CraftingDirection",
        "CraftingStatus",
    }:
        from elden_rag.domain import crafting

        return getattr(crafting, name)
    if name in {"RelationGraph", "RelationGraphRequest", "RelationGraphStatus"}:
        from elden_rag.domain import relation_graph

        return getattr(relation_graph, name)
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
        "EntryDetailResult",
        "EntryDetail",
        "EntryDetailResponse",
        "EntryDetailNotFound",
        "EntryDetailService",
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
    "CraftingDataError",
    "CraftingLink",
    "CraftingLinks",
    "CraftingLinksResponse",
    "CraftingLinksService",
    "CraftingNotFound",
    "CraftingRequest",
    "CraftingResponse",
    "CraftingDirection",
    "CraftingStatus",
    "CraftingService",
    "EntityRequest",
    "EntityResult",
    "EntityResponse",
    "EntryDetailRequest",
    "EntryDetailResult",
    "EntryDetail",
    "EntryDetailResponse",
    "EntryDetailNotFound",
    "EntryDetailService",
    "EntryRequest",
    "GraphService",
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
    "RelationGraph",
    "RelationGraphDataError",
    "RelationGraphNotFound",
    "RelationGraphRequest",
    "RelationGraphStatus",
    "RelationGraphService",
    "RelationshipGraphService",
    "RecipeService",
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
