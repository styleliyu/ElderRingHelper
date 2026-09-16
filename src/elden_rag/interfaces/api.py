"""FastAPI transport for the shared search and answer services."""

from __future__ import annotations

from contextlib import asynccontextmanager
from pathlib import Path
from typing import Any, Literal

from fastapi import FastAPI, HTTPException, Request
from fastapi.exceptions import RequestValidationError
from fastapi.responses import JSONResponse
from mcp.server import MCPServer
from pydantic import BaseModel, ConfigDict, Field

from elden_rag.application import (
    API_SCHEMA_VERSION,
    ANSWER_RUNTIME_VERSION,
    AnswerRuntime,
    EntityResponse,
    FacadeErrorCode,
    KnowledgeFacade,
    KnowledgeFacadeError,
    HealthResponse,
    SearchResponse,
    SearchService,
    VersionResponse,
)
from elden_rag.config import ConfigurationError, McpConfig, load_config
from elden_rag.domain.answer import AnswerRequest, AnswerResponse
from elden_rag.interfaces.mcp import (
    MCP_HTTP_PATH,
    create_mcp_http_app,
    create_mcp_server,
)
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


class _McpNoSlashMiddleware:
    """Forward the fixed ``/mcp`` endpoint without Starlette's 307 redirect."""

    def __init__(self, app: Any, *, mcp_app: Any) -> None:
        self.app = app
        self.mcp_app = mcp_app

    async def __call__(self, scope: dict[str, Any], receive: Any, send: Any) -> None:
        if scope.get("type") == "http" and scope.get("path") == MCP_HTTP_PATH:
            forwarded = dict(scope)
            forwarded["path"] = "/"
            forwarded["raw_path"] = b"/"
            root_path = str(scope.get("root_path") or "").rstrip("/")
            forwarded["root_path"] = f"{root_path}{MCP_HTTP_PATH}"
            await self.mcp_app(forwarded, receive, send)
            return
        await self.app(scope, receive, send)


def _error(
    *, code: str, message: str, status_code: int, build_id: str | None = None
) -> JSONResponse:
    payload = ErrorResponse(
        build_id=build_id, code=code, message=message
    ).model_dump(mode="json")
    return JSONResponse(status_code=status_code, content=payload)


def _facade_error_status(code: FacadeErrorCode) -> int:
    """Map business errors to HTTP without making the facade HTTP-aware."""

    return {
        FacadeErrorCode.INVALID_REQUEST: 422,
        FacadeErrorCode.NOT_FOUND: 404,
        FacadeErrorCode.CURSOR_MISMATCH: 409,
        FacadeErrorCode.DATA_UNAVAILABLE: 503,
        FacadeErrorCode.INDEX_NOT_READY: 503,
        FacadeErrorCode.INTERNAL_ERROR: 500,
    }[code]


def create_app(
    service: SearchService | None = None,
    *,
    facade: KnowledgeFacade | None = None,
    answer_service: Any | None = None,
    answer_runtime: AnswerRuntime | None = None,
    output_root: Path | str = Path("artifacts/rag"),
    config_path: Path | str | None = None,
    project_root: Path | str = Path.cwd(),
    mcp_server: MCPServer | None = None,
    mcp_enabled: bool | None = None,
    mcp_http_enabled: bool | None = None,
    mcp_host: str = "127.0.0.1",
) -> FastAPI:
    """Create an app; an unavailable index remains inspectable via health/version."""

    startup_error: str | None = None
    owns_service = service is None and facade is None
    runtime_config = None
    if facade is not None:
        if service is not None and facade.search_service is not service:
            raise ValueError("facade and service must reference the same search service")
        if answer_service is not None or answer_runtime is not None:
            raise ValueError("facade cannot be combined with answer_service or answer_runtime")
        if config_path is not None:
            runtime_config = load_config(config_path)
        service = facade.search_service
        answer_runtime = facade.answer_runtime
    elif service is None:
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
    if facade is None and answer_runtime is None:
        if answer_service is not None:
            answer_runtime = AnswerRuntime(answer_service)
        elif service is not None:
            answer_runtime = AnswerRuntime.from_config(service, runtime_config)
    if facade is None:
        facade = KnowledgeFacade(
            service,
            answer_runtime=answer_runtime,
            startup_error=startup_error,
        )

    mcp_config = runtime_config.mcp if runtime_config is not None else McpConfig()
    effective_mcp_enabled = (
        mcp_config.enabled if mcp_enabled is None else mcp_enabled
    )
    effective_mcp_http_enabled = (
        mcp_config.http_enabled
        if mcp_http_enabled is None
        else mcp_http_enabled
    )
    if type(effective_mcp_enabled) is not bool:
        raise TypeError("mcp_enabled must be a boolean when provided")
    if type(effective_mcp_http_enabled) is not bool:
        raise TypeError("mcp_http_enabled must be a boolean when provided")
    if not isinstance(mcp_host, str) or not mcp_host.strip():
        raise ValueError("mcp_host must be a non-empty string")

    active_mcp_server: MCPServer | None = None
    mcp_http_app: Any | None = None
    if effective_mcp_enabled:
        active_mcp_server = mcp_server or create_mcp_server(facade)
        if effective_mcp_http_enabled:
            mcp_http_app = create_mcp_http_app(
                active_mcp_server,
                host=mcp_host.strip(),
            )

    @asynccontextmanager
    async def lifespan(app: FastAPI):
        try:
            if app.state.mcp_http_enabled and app.state.mcp_server is not None:
                # ``streamable_http_app`` creates a per-server manager.  Enter
                # it here because mounted Starlette applications do not
                # automatically run their own lifespan under FastAPI.
                async with app.state.mcp_server.session_manager.run():
                    yield
            else:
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
    app.state.knowledge_facade = facade
    app.state.startup_error = startup_error
    app.state.mcp_config = mcp_config
    app.state.mcp_enabled = effective_mcp_enabled
    app.state.mcp_http_enabled = (
        effective_mcp_enabled and effective_mcp_http_enabled
    )
    app.state.mcp_stdio_enabled = (
        effective_mcp_enabled and mcp_config.stdio_enabled
    )
    app.state.mcp_server = active_mcp_server
    app.state.mcp_http_app = mcp_http_app

    if mcp_http_app is not None:
        # The inner SDK app uses ``/``; this fixed outer mount is the public
        # endpoint and keeps the existing /v1 routes untouched.
        app.add_middleware(_McpNoSlashMiddleware, mcp_app=mcp_http_app)
        app.mount(MCP_HTTP_PATH, mcp_http_app, name="mcp")

    def require_facade() -> KnowledgeFacade:
        active = app.state.knowledge_facade
        if active is None:
            raise HTTPException(
                status_code=503,
                detail=app.state.startup_error or "search index is not ready",
            )
        return active

    def active_build_id() -> str | None:
        active = app.state.knowledge_facade
        return active.build_id if active is not None else None

    @app.exception_handler(KnowledgeFacadeError)
    async def facade_error_handler(
        request: Request, exc: KnowledgeFacadeError
    ) -> JSONResponse:
        return _error(
            code=exc.transport_code or exc.code.value,
            message=exc.message,
            status_code=_facade_error_status(exc.code),
            build_id=exc.build_id or active_build_id(),
        )

    @app.exception_handler(CursorMismatch)
    async def cursor_mismatch_handler(
        request: Request, exc: CursorMismatch
    ) -> JSONResponse:
        return _error(
            code="cursor_mismatch",
            message=str(exc),
            status_code=409,
            build_id=active_build_id(),
        )

    @app.exception_handler(RequestValidationError)
    async def request_validation_handler(
        request: Request, exc: RequestValidationError
    ) -> JSONResponse:
        return _error(
            code="invalid_request",
            message=str(exc),
            status_code=422,
            build_id=active_build_id(),
        )

    @app.exception_handler(CursorError)
    async def cursor_error_handler(request: Request, exc: CursorError) -> JSONResponse:
        return _error(
            code="invalid_cursor",
            message=str(exc),
            status_code=422,
            build_id=active_build_id(),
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
        return _error(
            code=code,
            message=str(exc.detail),
            status_code=exc.status_code,
            build_id=active_build_id(),
        )

    error_responses: dict[int | str, dict[str, Any]] = {
        409: {"model": ErrorResponse, "description": "Cursor/build mismatch"},
        422: {"model": ErrorResponse, "description": "Invalid request"},
        503: {"model": ErrorResponse, "description": "Index not ready"},
    }

    @app.post("/v1/search", response_model=SearchResponse, responses=error_responses)
    def search(body: SearchBody) -> SearchResponse:
        try:
            request = body.to_domain()
        except (TypeError, ValueError) as exc:
            raise HTTPException(status_code=422, detail=str(exc)) from exc
        return require_facade().search(request)

    @app.post(
        "/v1/answer",
        response_model=AnswerResponse,
        responses={
            422: {"model": ErrorResponse, "description": "Invalid request"},
            503: {"model": ErrorResponse, "description": "Index or answer runtime not ready"},
        },
    )
    def answer(body: AnswerRequest) -> AnswerResponse:
        try:
            return require_facade().answer(body, timeout_seconds=body.timeout_seconds)
        except (TypeError, ValueError) as exc:
            raise HTTPException(status_code=422, detail=str(exc)) from exc

    @app.get(
        "/v1/entities/{entity_id}",
        response_model=EntityResponse,
        responses={503: error_responses[503]},
    )
    def entity(entity_id: str) -> EntityResponse:
        return require_facade().get_legacy_entity(entity_id)

    @app.get(
        "/v1/health",
        response_model=HealthResponse,
        responses={503: error_responses[503]},
    )
    def health() -> HealthResponse | JSONResponse:
        return require_facade().health()

    @app.get("/v1/diagnostics", response_model=DiagnosticsResponse)
    def diagnostics() -> DiagnosticsResponse:
        return DiagnosticsResponse.model_validate(
            require_facade().diagnostics().model_dump(mode="python")
        )

    @app.get("/v1/version", response_model=VersionResponse)
    def version() -> VersionResponse:
        return require_facade().version_info()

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
