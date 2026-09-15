"""FastAPI transport for the shared search and answer services."""

from __future__ import annotations

from contextlib import asynccontextmanager
from pathlib import Path
from typing import Any, Literal

from fastapi import FastAPI, HTTPException, Request
from fastapi.exceptions import RequestValidationError
from fastapi.responses import JSONResponse
from pydantic import BaseModel, ConfigDict, Field

from elden_rag.application import (
    API_SCHEMA_VERSION,
    ANSWER_RUNTIME_VERSION,
    AnswerRuntime,
    EntityResponse,
    HealthResponse,
    SearchResponse,
    SearchService,
    VersionResponse,
)
from elden_rag.config import ConfigurationError, load_config
from elden_rag.domain.answer import AnswerRequest, AnswerResponse
from elden_rag.retrieval import SearchRequest, StructuredFilters
from elden_rag.retrieval.pagination import CursorError, CursorMismatch
from elden_rag.storage import RepositoryVersionError


class ErrorResponse(BaseModel):
    model_config = ConfigDict(extra="forbid")

    schema_version: str = API_SCHEMA_VERSION
    build_id: str | None = None
    code: str
    message: str


class FilterBody(BaseModel):
    model_config = ConfigDict(extra="forbid")

    theme: str | None = None
    subtype: str | None = None
    relation: str | None = None
    region: str | None = None
    location: str | None = None
    acquisition_type: str | None = None
    stat_field: str | None = None
    stat_min: float | None = None
    stat_max: float | None = None


class SearchBody(BaseModel):
    model_config = ConfigDict(extra="forbid")

    query: str = Field(min_length=1)
    entity_types: list[str] = Field(default_factory=list)
    content_scope: Literal["all", "base", "dlc"] = "all"
    stat_context: Literal["any", "default_pve", "shared", "pve", "pvp"] = "any"
    limit: int = Field(default=20, ge=1, le=10000)
    limit_per_group: int = Field(default=10, ge=1, le=10000)
    require_all_terms: bool = False
    filters: FilterBody = Field(default_factory=FilterBody)
    cursor: str | None = None

    def to_domain(self) -> SearchRequest:
        return SearchRequest(
            query=self.query,
            entity_types=tuple(self.entity_types),
            content_scope=self.content_scope,
            stat_context=self.stat_context,
            limit=self.limit,
            limit_per_group=self.limit_per_group,
            require_all_terms=self.require_all_terms,
            filters=StructuredFilters.from_mapping(
                self.filters.model_dump(exclude_none=True)
            ),
            cursor=self.cursor,
        )


class DiagnosticsResponse(BaseModel):
    """Operator-safe runtime state; no paths, secrets or evidence text."""

    model_config = ConfigDict(extra="forbid")

    schema_version: str = ANSWER_RUNTIME_VERSION
    build_id: str | None = None
    status: Literal["ready", "not_ready"]
    retrieval: dict[str, Any] = Field(default_factory=dict)
    answering: dict[str, Any] = Field(default_factory=dict)


# Keep the transport name available to integrations while the domain model
# remains the single source of request validation and schema semantics.
AnswerBody = AnswerRequest
DiagnosticResponse = DiagnosticsResponse


def _error(
    *, code: str, message: str, status_code: int, build_id: str | None = None
) -> JSONResponse:
    payload = ErrorResponse(
        build_id=build_id, code=code, message=message
    ).model_dump(mode="json")
    return JSONResponse(status_code=status_code, content=payload)


def create_app(
    service: SearchService | None = None,
    *,
    answer_service: Any | None = None,
    answer_runtime: AnswerRuntime | None = None,
    output_root: Path | str = Path("artifacts/rag"),
    config_path: Path | str | None = None,
    project_root: Path | str = Path.cwd(),
) -> FastAPI:
    """Create an app; an unavailable index remains inspectable via health/version."""

    startup_error: str | None = None
    owns_service = service is None
    runtime_config = None
    if service is None:
        try:
            if config_path is not None:
                runtime_config = load_config(config_path)
            service = SearchService.open(
                output_root=output_root,
                config_path=config_path,
                project_root=project_root,
            )
        except (ConfigurationError, RepositoryVersionError, FileNotFoundError, OSError, ValueError):
            # Keep absolute paths and manifest internals out of HTTP errors.
            # The CLI retains the detailed local diagnostic for operators.
            startup_error = "validated search index is unavailable"
    elif config_path is not None:
        runtime_config = load_config(config_path)

    if answer_runtime is not None and answer_service is not None:
        raise ValueError("answer_runtime cannot be combined with answer_service")
    if answer_runtime is None:
        if answer_service is not None:
            answer_runtime = AnswerRuntime(answer_service)
        elif service is not None:
            answer_runtime = AnswerRuntime.from_config(service, runtime_config)

    @asynccontextmanager
    async def lifespan(app: FastAPI):
        try:
            yield
        finally:
            active = app.state.search_service
            if owns_service and active is not None:
                active.close()

    app = FastAPI(
        title="Elden RAG Search and Answer API",
        version="1.0.0",
        openapi_url="/v1/openapi.json",
        docs_url="/v1/docs",
        lifespan=lifespan,
    )
    app.state.search_service = service
    app.state.answer_runtime = answer_runtime
    app.state.startup_error = startup_error

    def require_service() -> SearchService:
        active = app.state.search_service
        if active is None:
            raise HTTPException(
                status_code=503,
                detail=app.state.startup_error or "search index is not ready",
            )
        return active

    def require_answer_runtime() -> AnswerRuntime:
        active = app.state.answer_runtime
        if active is None:
            raise HTTPException(
                status_code=503,
                detail=app.state.startup_error or "answer runtime is not ready",
            )
        return active

    @app.exception_handler(CursorMismatch)
    async def cursor_mismatch_handler(
        request: Request, exc: CursorMismatch
    ) -> JSONResponse:
        active = app.state.search_service
        return _error(
            code="cursor_mismatch",
            message=str(exc),
            status_code=409,
            build_id=active.build_id if active is not None else None,
        )

    @app.exception_handler(RequestValidationError)
    async def request_validation_handler(
        request: Request, exc: RequestValidationError
    ) -> JSONResponse:
        active = app.state.search_service
        return _error(
            code="invalid_request",
            message=str(exc),
            status_code=422,
            build_id=active.build_id if active is not None else None,
        )

    @app.exception_handler(CursorError)
    async def cursor_error_handler(request: Request, exc: CursorError) -> JSONResponse:
        active = app.state.search_service
        return _error(
            code="invalid_cursor",
            message=str(exc),
            status_code=422,
            build_id=active.build_id if active is not None else None,
        )

    @app.exception_handler(RepositoryVersionError)
    async def repository_handler(
        request: Request, exc: RepositoryVersionError
    ) -> JSONResponse:
        return _error(
            code="index_not_ready", message=str(exc), status_code=503
        )

    @app.exception_handler(HTTPException)
    async def http_handler(request: Request, exc: HTTPException) -> JSONResponse:
        code = "index_not_ready" if exc.status_code == 503 else "invalid_request"
        active = app.state.search_service
        return _error(
            code=code,
            message=str(exc.detail),
            status_code=exc.status_code,
            build_id=active.build_id if active is not None else None,
        )

    error_responses: dict[int | str, dict[str, Any]] = {
        409: {"model": ErrorResponse, "description": "Cursor/build mismatch"},
        422: {"model": ErrorResponse, "description": "Invalid request"},
        503: {"model": ErrorResponse, "description": "Index not ready"},
    }

    @app.post("/v1/search", response_model=SearchResponse, responses=error_responses)
    def search(body: SearchBody) -> SearchResponse:
        active = require_service()
        try:
            request = body.to_domain()
        except (TypeError, ValueError) as exc:
            raise HTTPException(status_code=422, detail=str(exc)) from exc
        return active.search(request)

    @app.post(
        "/v1/answer",
        response_model=AnswerResponse,
        responses={
            422: {"model": ErrorResponse, "description": "Invalid request"},
            503: {"model": ErrorResponse, "description": "Index or answer runtime not ready"},
        },
    )
    def answer(body: AnswerRequest) -> AnswerResponse:
        runtime = require_answer_runtime()
        try:
            return runtime.answer(body, timeout_seconds=body.timeout_seconds)
        except (TypeError, ValueError) as exc:
            raise HTTPException(status_code=422, detail=str(exc)) from exc

    @app.get(
        "/v1/entities/{entity_id}",
        response_model=EntityResponse,
        responses={503: error_responses[503]},
    )
    def entity(entity_id: str) -> EntityResponse:
        return require_service().get_entity(entity_id)

    @app.get(
        "/v1/health",
        response_model=HealthResponse,
        responses={503: error_responses[503]},
    )
    def health() -> HealthResponse | JSONResponse:
        active = app.state.search_service
        if active is None:
            return _error(
                code="index_not_ready",
                message=app.state.startup_error or "search index is not ready",
                status_code=503,
            )
        response = active.health()
        runtime = app.state.answer_runtime
        if runtime is not None:
            answering = runtime.diagnostics().get("answering", {})
            response = response.model_copy(
                update={
                    "answering_status": answering.get("status"),
                    "answering_provider": answering.get("provider_id"),
                }
            )
        return response

    @app.get("/v1/diagnostics", response_model=DiagnosticsResponse)
    def diagnostics() -> DiagnosticsResponse:
        runtime = app.state.answer_runtime
        if runtime is None:
            return DiagnosticsResponse(
                status="not_ready",
                build_id=(
                    app.state.search_service.build_id
                    if app.state.search_service is not None
                    else None
                ),
                retrieval={
                    "status": "not_ready",
                    "detail": app.state.startup_error or "search index is not ready",
                },
                answering={"status": "not_ready"},
            )
        return DiagnosticsResponse.model_validate(runtime.diagnostics())

    @app.get("/v1/version", response_model=VersionResponse)
    def version() -> VersionResponse:
        active = app.state.search_service
        return VersionResponse(build_id=active.build_id if active is not None else None)

    return app


__all__ = [
    "AnswerRequest",
    "AnswerBody",
    "AnswerResponse",
    "DiagnosticResponse",
    "DiagnosticsResponse",
    "ErrorResponse",
    "FilterBody",
    "SearchBody",
    "create_app",
]
