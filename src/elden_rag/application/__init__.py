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
    raise AttributeError(name)


__all__ = [
    "ANSWER_RUNTIME_VERSION",
    "API_SCHEMA_VERSION",
    "AnswerRuntime",
    "ConfiguredUnavailableProvider",
    "EntityResponse",
    "HealthResponse",
    "IndexNotReady",
    "SearchResponse",
    "SearchService",
    "RetryPolicy",
    "VersionResponse",
    "build_answer_provider",
]
