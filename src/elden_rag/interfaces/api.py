"""FastAPI transport for the shared search and answer services."""

from __future__ import annotations

import base64
from collections.abc import Mapping
from contextlib import AsyncExitStack, asynccontextmanager
from dataclasses import replace
import logging
import json
import os
from pathlib import Path
from typing import Any, Callable, Literal
from urllib.error import HTTPError, URLError
from urllib.request import Request as UrlRequest, urlopen

from fastapi import FastAPI, HTTPException, Query, Request, Response
from fastapi.exceptions import RequestValidationError
from fastapi.responses import FileResponse, JSONResponse, RedirectResponse
from mcp.server import MCPServer
from pydantic import BaseModel, ConfigDict, Field, SecretStr, field_validator
from starlette.middleware.gzip import GZipMiddleware
from starlette.staticfiles import StaticFiles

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
    RetryPolicy,
    VersionResponse,
    CraftingService,
    EntryDetailService,
    RelationGraphService,
)
from elden_rag.application.visual_search_service import IconSearchService, VisualSearchService
from elden_rag.storage.visual_store import VisualStore
from elden_rag.config import (
    ConfigurationError,
    DetailConfig,
    McpConfig,
    Profile,
    UiConfig,
    FeedbackConfig,
    load_config,
)
from elden_rag.domain.answer import AnswerRequest, AnswerResponse
from elden_rag.domain.crafting import CraftingLinks, CraftingRequest
from elden_rag.domain.entry_detail import EntryDetail, EntryDetailRequest
from elden_rag.domain.relation_graph import RelationGraph, RelationGraphRequest
from elden_rag.interfaces.mcp import (
    MCP_HTTP_PATH,
    create_mcp_http_app,
    create_mcp_server,
)
from elden_rag.retrieval import SearchRequest, StructuredFilters
from elden_rag.retrieval.conditions import NumericPredicate, FIELD_LABELS
from elden_rag.retrieval.pagination import CursorError, CursorMismatch
from elden_rag.storage import DetailReadOnlyRepository, ReadOnlyRepository, RepositoryVersionError
from elden_rag.application.random_entry_service import RandomEntryRequest, RandomEntryResponse
from elden_rag.application.acquisition_presentation import sanitize_public_text
from elden_rag.application.catalog import CatalogFilters, CatalogQuery, CatalogService
from elden_rag.domain.p0 import EntityType
from elden_rag.domain.scope import (
    ScopeCapability,
    ScopeNotSupportedError,
    compute_scope_capability,
    resolve_scope_request,
    scope_capability_from_catalog,
    scope_capability_from_repository,
)
from elden_rag.domain.entry_feedback import EntryFeedback
from elden_rag.storage.feedback_repository import FeedbackRepository, FeedbackError
from elden_rag.storage.entry_images import EntryImageStore
from .feedback import create_feedback_router

from .answer_sessions import (
    AnswerSessionConfig,
    AnswerSessionStore,
    SESSION_COOKIE_NAME,
    SessionLookupStatus,
)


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


class CatalogBody(CatalogQuery):
    strict_scope: bool = False


class IconBody(CatalogBody):
    entity_id: str | None = Field(default=None, min_length=1, max_length=256)
    rgb: str | None = Field(default=None, min_length=200704, max_length=200704)


class SearchBody(BaseModel):
    model_config = ConfigDict(extra="forbid")

    query: str = Field(min_length=1)
    entity_types: list[str] = Field(default_factory=list)
    content_scope: Literal["all", "base", "dlc"] = "all"
    strict_scope: bool = False
    stat_context: Literal["any", "default_pve", "shared", "pve", "pvp"] = "any"
    limit: int = Field(default=20, ge=1, le=10000)
    limit_per_group: int = Field(default=10, ge=1, le=10000)
    require_all_terms: bool = False
    filters: FilterBody = Field(default_factory=FilterBody)
    cursor: str | None = None
    catalog_filters: CatalogFilters = Field(default_factory=CatalogFilters)
    automatic_conditions: bool = True
    ignored_conditions: list[str] = Field(default_factory=list, max_length=30)
    retain_results: bool = False
    include_facets: bool | None = None

    def to_domain(self) -> SearchRequest:
        effects = tuple(NumericPredicate('status_buildup.' + effect, 'gt', 0)
                        for effect in self.catalog_filters.effects if 'status_buildup.' + effect in FIELD_LABELS)
        effect_branches = ((effects,) if self.catalog_filters.effect_match == 'all'
                           else tuple((effect,) for effect in effects)) if effects else ()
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
            numeric_conditions=tuple(NumericPredicate(**row.model_dump()) for row in self.catalog_filters.numeric_conditions),
            condition_branches=effect_branches,
            automatic_conditions=self.automatic_conditions,
            ignored_conditions=tuple(self.ignored_conditions),
            scope_binding=json.dumps({'types': self.entity_types, 'catalog': self.catalog_filters.model_dump(exclude_defaults=True)}, sort_keys=True) if self.catalog_filters.model_fields_set else None,
            retain_results=self.retain_results,
            manual_weapon_types=tuple(int(value) for value in self.catalog_filters.weapon_types if value.isdigit()),
        )


class EntrySummaryRequest(BaseModel):
    """Read-only batch lookup for lightweight entry cards and cross-link thumbnails."""

    model_config = ConfigDict(extra="forbid")

    entity_ids: list[str] = Field(min_length=1, max_length=100)

    @field_validator("entity_ids")
    @classmethod
    def validate_entity_ids(cls, value: list[str]) -> list[str]:
        cleaned: list[str] = []
        for raw in value:
            item = raw.strip()
            if not item or len(item) > 256:
                raise ValueError("each entity_id must be 1-256 non-whitespace characters")
            cleaned.append(item)
        return cleaned


class EntrySummaryItem(BaseModel):
    model_config = ConfigDict(extra="forbid")

    entity_id: str
    entity_type: str
    subcategory: str | None = None
    name_zh: str | None = None
    name_en: str | None = None
    image: Any | None = None


class EntrySummaryResponse(BaseModel):
    model_config = ConfigDict(extra="forbid")

    schema_version: Literal["entry-summary-v1"] = "entry-summary-v1"
    dataset_id: str
    build_id: str
    items: list[EntrySummaryItem] = Field(default_factory=list)
    missing_ids: list[str] = Field(default_factory=list)


class IntegrationCapabilities(BaseModel):
    """Safe boolean-only projection used by the browser integration guide."""

    model_config = ConfigDict(extra="forbid")

    rest: bool
    quest_player_enabled: bool = False
    detail: bool
    ui_enabled: bool
    ui_available: bool
    mcp_enabled: bool
    mcp_http: bool
    mcp_stdio: bool
    random_entry: bool = False
    entry_feedback: bool = False
    site_feedback: bool = False
    content_scope_supported: bool = False
    content_scope: dict[str, Any] | None = None


class DiagnosticsResponse(BaseModel):
    """Operator-safe runtime state; no paths, secrets or evidence text."""

    model_config = ConfigDict(extra="forbid")

    schema_version: str = ANSWER_RUNTIME_VERSION
    build_id: str | None = None
    status: Literal["ready", "not_ready"]
    profile: Literal["local-full"] | None = None
    retrieval: dict[str, Any] = Field(default_factory=dict)
    answering: dict[str, Any] = Field(default_factory=dict)
    detail: dict[str, Any] = Field(default_factory=dict)
    capabilities: IntegrationCapabilities


DEEPSEEK_BASE_URL = "https://api.deepseek.com"
DEEPSEEK_DEFAULT_MODEL = "deepseek-flash"
DEEPSEEK_MODELS = (DEEPSEEK_DEFAULT_MODEL, "deepseek-v4-pro")


class AnsweringSettingsUpdate(BaseModel):
    """A deliberately narrow, local-only DeepSeek session configuration."""

    model_config = ConfigDict(extra="forbid")

    provider: Literal["deepseek"] = "deepseek"
    model: Literal["deepseek-flash", "deepseek-v4-pro"] = DEEPSEEK_DEFAULT_MODEL
    credential: SecretStr
    allow_local_text: Literal[True]

    @field_validator("credential")
    @classmethod
    def validate_credential(cls, value: SecretStr) -> SecretStr:
        secret = value.get_secret_value()
        if not secret or secret != secret.strip() or len(secret) > 512:
            raise ValueError("credential must be 1-512 non-whitespace characters")
        if any(character in "\r\n\x00" for character in secret):
            raise ValueError("credential contains unsupported characters")
        return value


class AnsweringSettingsResponse(BaseModel):
    """Secret-free state for the browser settings page."""

    model_config = ConfigDict(extra="forbid")

    provider: Literal["deepseek"] = "deepseek"
    display_name: str = "DeepSeek"
    base_url: str = DEEPSEEK_BASE_URL
    models: list[str] = Field(default_factory=lambda: list(DEEPSEEK_MODELS))
    selected_model: str = DEEPSEEK_DEFAULT_MODEL
    configured: bool
    source: Literal["session", "startup", "none"]
    active_provider: str | None = None
    active_model: str | None = None
    session_only: bool = True
    local_only: bool = True
    search_ready: bool
    recovery_commands: list[str] = Field(default_factory=list)
    session_status: SessionLookupStatus = "missing"


class AnsweringSettingsTestResponse(BaseModel):
    model_config = ConfigDict(extra="forbid")

    provider: Literal["deepseek"] = "deepseek"
    model: str
    status: Literal["reachable", "unavailable"]
    message: str


class _AnswerSessionAccessError(Exception):
    def __init__(self, *, code: str, message: str, status_code: int = 401) -> None:
        super().__init__(message)
        self.code = code
        self.message = message
        self.status_code = status_code


def _probe_deepseek(config: AnswerSessionConfig) -> None:
    """Verify the approved endpoint without sending local evidence or a question."""

    request = UrlRequest(
        f"{DEEPSEEK_BASE_URL}/models",
        method="GET",
        headers={
            "Accept": "application/json",
            "Authorization": f"Bearer {config.credential}",
        },
    )
    try:
        with urlopen(request, timeout=10) as response:
            if not 200 <= int(response.status) < 300:
                raise RuntimeError("DeepSeek connection test was rejected")
            response.read(1)
    except (HTTPError, URLError, TimeoutError, OSError):
        raise RuntimeError("DeepSeek connection test failed") from None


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


class _ConditionalGZipMiddleware:
    """Compress JSON/HTML/JS/CSS responses while leaving MCP streams untouched."""

    def __init__(self, app: Any, *, minimum_size: int = 1024) -> None:
        self.app = app
        self._gzip = GZipMiddleware(app, minimum_size=minimum_size)

    async def __call__(self, scope: dict[str, Any], receive: Any, send: Any) -> None:
        if scope.get("type") == "http":
            path = str(scope.get("path") or "")
            if path == MCP_HTTP_PATH or path.startswith(f"{MCP_HTTP_PATH}/"):
                await self.app(scope, receive, send)
                return
        await self._gzip(scope, receive, send)


class _CachedUiStaticFiles(StaticFiles):
    """Apply immutable caching to Vite hashed assets and revalidation to index.html."""

    async def get_response(self, path: str, scope: Any) -> Any:
        response = await super().get_response(path, scope)
        if getattr(response, "status_code", 0) == 200:
            normalized = path.lstrip("/")
            if normalized.startswith("assets/"):
                response.headers.setdefault(
                    "Cache-Control",
                    "public, max-age=31536000, immutable",
                )
            elif normalized in {"", ".", "index.html"}:
                response.headers.setdefault("Cache-Control", "no-cache")
        return response


def _normalize_catalog_query(body: CatalogQuery, *, dataset_id: str) -> CatalogQuery:
    if dataset_id == "eldenring" and body.mod_diff != "all":
        return body.model_copy(update={"mod_diff": "all"})
    return body


def _normalize_search_body(body: SearchBody, *, dataset_id: str) -> tuple[SearchBody, dict[str, Any]]:
    filters_dump = body.catalog_filters.model_dump(exclude_defaults=True)
    if dataset_id == "eldenring" and "mod_diff" in filters_dump:
        filters_dump.pop("mod_diff", None)
        normalized_filters = CatalogFilters.model_validate(filters_dump)
        normalized_body = body.model_copy(update={"catalog_filters": normalized_filters})
        return normalized_body, filters_dump
    return body, filters_dump


def _error(
    *, code: str, message: str, status_code: int, build_id: str | None = None
) -> JSONResponse:
    payload = ErrorResponse(build_id=build_id, code=code, message=message).model_dump(
        mode="json"
    )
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


def _query_include_values(values: list[str] | None) -> tuple[str, ...]:
    """Accept repeated or comma-separated include query values."""

    result: list[str] = []
    for value in values or ():
        for item in value.split(","):
            text = item.strip()
            if not text:
                result.append(text)
            elif text not in result:
                result.append(text)
    return tuple(result)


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
    detail_enabled: bool | None = None,
    random_enabled: bool | None = None,
    feedback_config: FeedbackConfig | None = None,
    ui_enabled: bool | None = None,
    ui_default_entry: bool | None = None,
    ui_dist: Path | str | None = None,
    entry_images_root: Path | str | None = None,
    entry_image_mapping_path: Path | str | None = None,
    source_image_stores: Mapping[str, EntryImageStore] | None = None,
    mcp_host: str = "127.0.0.1",
    answer_session_store: AnswerSessionStore | None = None,
    answer_provider_probe: Callable[[AnswerSessionConfig], None] | None = None,
    answer_session_runtime_factory: Callable[
        [AnswerSessionConfig, SearchService, RetryPolicy], Any
    ]
    | None = None,
    dataset_id: str = "eldenring",
    datasets_config_path: Path | str | None = None,
    detail_output_root: Path | str | None = None,
    mount_context: Any | None = None,
) -> FastAPI:
    """Create an app; an unavailable index remains inspectable via health/version."""

    startup_error: str | None = None
    owns_service = service is None and facade is None
    runtime_config = None
    if facade is not None:
        if service is not None and facade.search_service is not service:
            raise ValueError(
                "facade and service must reference the same search service"
            )
        if answer_service is not None or answer_runtime is not None:
            raise ValueError(
                "facade cannot be combined with answer_service or answer_runtime"
            )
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
                mount_context=mount_context,
            )
        except (
            ConfigurationError,
            RepositoryVersionError,
            FileNotFoundError,
            OSError,
            ValueError,
        ):
            # Keep absolute paths and manifest internals out of HTTP errors.
            # The CLI retains the detailed local diagnostic for operators.
            startup_error = "validated search index is unavailable"
    elif config_path is not None:
        runtime_config = load_config(config_path)

    if runtime_config is not None and isinstance(service, SearchService):
        service.quest_enabled = runtime_config.search.quest_enabled

    if answer_runtime is not None and answer_service is not None:
        raise ValueError("answer_runtime cannot be combined with answer_service")
    if facade is None and answer_runtime is None:
        if answer_service is not None:
            answer_runtime = AnswerRuntime(answer_service)
        elif service is not None:
            answer_runtime = AnswerRuntime.from_config(service, runtime_config)
    detail_projection_service: SearchService | None = None
    detail_diagnostics: dict[str, Any] = {"status": "disabled"}
    configured_detail = (
        runtime_config.detail if runtime_config is not None else DetailConfig()
    )
    if (
        facade is None
        and service is not None
        and runtime_config is not None
        and runtime_config.profile is Profile.LOCAL_FULL
        and configured_detail.enabled
    ):
        detail_root = Path(detail_output_root).resolve() if detail_output_root is not None else (Path(project_root) / configured_detail.output_root).resolve()
        try:
            prepared = getattr(service, "quest_projection_repository", None)
            reuse_detail = (
                isinstance(prepared, DetailReadOnlyRepository)
                and prepared.manifest_path == detail_root / "current-manifest.json"
                and getattr(prepared, "_connection", None) is not None
                and prepared.manifest == json.loads((detail_root / "current-manifest.json").read_text(encoding="utf-8"))
            )
            detail_repository = (
                prepared
                if reuse_detail
                else DetailReadOnlyRepository.open_current(detail_root, mount_context=mount_context)
            )
            detail_projection_service = SearchService(
                detail_repository,
                defer_retrieval=True,
                profile=Profile.LOCAL_FULL,
                owns_repository=not reuse_detail,
                quest_enabled=runtime_config.search.quest_enabled,
                quest_search_enabled=runtime_config.search.quest_search_enabled,
            )
            attach_quest_projection = getattr(service, "attach_quest_projection", None)
            if callable(attach_quest_projection):
                quest_search_enabled = runtime_config.search.quest_search_enabled
                if quest_search_enabled is None:
                    quest_search_enabled = detail_projection_service.quest_search_enabled
                attach_quest_projection(
                    detail_repository,
                    enabled=quest_search_enabled,
                )
            counts = detail_repository.counts()
            detail_diagnostics = {
                "status": "ready",
                "schema_version": detail_repository.database_schema_version,
                "build_id": detail_repository.build_id,
                "recipes": counts.get("recipes", 0),
                "recipe_ingredients": counts.get("recipe_ingredients", 0),
                "relations": counts.get("relations", 0),
                "crafting_ready": "recipes" in counts
                and "recipe_ingredients" in counts,
            }
        except (RepositoryVersionError, FileNotFoundError, OSError, ValueError) as exc:
            from elden_rag.storage.overlay import OverlayBaselineError

            detail_diagnostics = {
                "status": "schema_unavailable",
                "schema_version": 1,
                "crafting_ready": False,
                "overlay_baseline_error": isinstance(exc, OverlayBaselineError),
                "detail": str(exc) if isinstance(exc, OverlayBaselineError) else None,
                "message": "schema v2 详情库尚未构建或未通过校验",
            }
    if facade is None:
        if detail_projection_service is not None:
            facade = KnowledgeFacade(
                service,
                answer_runtime=answer_runtime,
                startup_error=startup_error,
                entry_detail_service=EntryDetailService(detail_projection_service),
                relation_graph_service=RelationGraphService(detail_projection_service),
                crafting_service=CraftingService(detail_projection_service),
            )
        else:
            facade = KnowledgeFacade(
                service,
                answer_runtime=answer_runtime,
                startup_error=startup_error,
            )

    mcp_config = runtime_config.mcp if runtime_config is not None else McpConfig()
    detail_config = (
        runtime_config.detail if runtime_config is not None else DetailConfig()
    )
    ui_config = runtime_config.ui if runtime_config is not None else UiConfig()
    feedback_config = feedback_config or (runtime_config.feedback if runtime_config is not None else FeedbackConfig())
    effective_random_enabled = ui_config.random_entry_enabled if random_enabled is None else random_enabled
    _ui_answering_env = os.environ.get("ELDEN_RAG_UI_ANSWERING_ENABLED", "").strip().lower()
    if _ui_answering_env in {"0", "false", "no", "off"}:
        effective_ui_answering_enabled = False
    elif _ui_answering_env in {"1", "true", "yes", "on"}:
        effective_ui_answering_enabled = True
    else:
        effective_ui_answering_enabled = ui_config.answering_enabled
    effective_mcp_enabled = mcp_config.enabled if mcp_enabled is None else mcp_enabled
    effective_mcp_http_enabled = (
        mcp_config.http_enabled if mcp_http_enabled is None else mcp_http_enabled
    )
    effective_detail_enabled = (
        detail_config.enabled if detail_enabled is None else detail_enabled
    )
    requested_detail_enabled = effective_detail_enabled
    if (
        detail_enabled is None
        and runtime_config is not None
        and runtime_config.profile is Profile.LOCAL_FULL
        and detail_config.enabled
        and detail_diagnostics.get("status") != "ready"
    ):
        effective_detail_enabled = False
    effective_ui_enabled = ui_config.enabled if ui_enabled is None else ui_enabled
    effective_ui_default_entry = (
        ui_config.default_entry if ui_default_entry is None else ui_default_entry
    )
    if type(effective_mcp_enabled) is not bool:
        raise TypeError("mcp_enabled must be a boolean when provided")
    if type(effective_mcp_http_enabled) is not bool:
        raise TypeError("mcp_http_enabled must be a boolean when provided")
    if type(effective_detail_enabled) is not bool:
        raise TypeError("detail_enabled must be a boolean when provided")
    if type(effective_random_enabled) is not bool:
        raise TypeError("random_enabled must be a boolean when provided")
    if type(effective_ui_enabled) is not bool:
        raise TypeError("ui_enabled must be a boolean when provided")
    if type(effective_ui_default_entry) is not bool:
        raise TypeError("ui_default_entry must be a boolean when provided")
    if effective_ui_default_entry and not effective_ui_enabled:
        raise ValueError("ui_default_entry requires ui_enabled")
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

    catalog_service = None
    catalog_repository_service = detail_projection_service or service
    if catalog_repository_service is not None and isinstance(getattr(catalog_repository_service, "repository", None), ReadOnlyRepository):
        catalog_service = CatalogService(catalog_repository_service.repository)

    if catalog_service is not None:
        scope_capability: ScopeCapability = scope_capability_from_catalog(catalog_service)
    elif catalog_repository_service is not None:
        scope_capability = scope_capability_from_repository(getattr(catalog_repository_service, "repository", None))
    else:
        scope_capability = compute_scope_capability(total=0, base_count=0, dlc_count=0)

    image_store = None
    image_root = entry_images_root or (os.environ.get("ELDEN_RAG_ENTRY_IMAGES_ROOT") if dataset_id == "eldenring" else None)
    if (image_root or entry_image_mapping_path) and service is not None:
        api_prefix = "" if dataset_id == "eldenring" else f"/datasets/{dataset_id}"
        try:
            image_store = EntryImageStore(
                image_root,
                rag_build_id=service.repository.build_id,
                api_prefix=api_prefix,
                dataset_id=dataset_id,
                mapping_manifest_path=entry_image_mapping_path,
                source_stores=source_image_stores,
            )
        except (OSError, ValueError, KeyError, TypeError, AttributeError):
            if image_root and (Path(image_root) / "manifest.json").is_file() and (entry_image_mapping_path or source_image_stores):
                logging.getLogger(__name__).warning(
                    "Entry image permission mapping failed verification for %s; falling back to native image pack only",
                    dataset_id,
                )
                try:
                    image_store = EntryImageStore(
                        image_root,
                        rag_build_id=service.repository.build_id,
                        api_prefix=api_prefix,
                        dataset_id=dataset_id,
                    )
                except (OSError, ValueError, KeyError, TypeError, AttributeError):
                    logging.getLogger(__name__).warning("Entry images unavailable; continuing with text-only entries")
            else:
                logging.getLogger(__name__).warning("Entry images unavailable; continuing with text-only entries")

    @asynccontextmanager
    async def lifespan(app: FastAPI):
        try:
            async with AsyncExitStack() as resources:
                for child in app.state.dataset_apps.values():
                    await resources.enter_async_context(child.router.lifespan_context(child))
                if app.state.mcp_http_enabled and app.state.mcp_server is not None:
                    await resources.enter_async_context(app.state.mcp_server.session_manager.run())
                yield
        finally:
            if catalog_service is not None:
                catalog_service.close()
            app.state.answer_sessions.clear()
            active = app.state.search_service
            if (owns_service or getattr(app.state, "dataset_owns_service", False)) and active is not None:
                active.close()
            if detail_projection_service is not None:
                detail_projection_service.close()

    app = FastAPI(
        title="Elden RAG Search and Answer API",
        version="1.0.0",
        openapi_url="/v1/openapi.json",
        docs_url="/v1/docs",
        lifespan=lifespan,
    )
    app.state.search_service = service
    if service is not None:
        service.serving_dataset_id = dataset_id
        service.api_prefix = "" if dataset_id == "eldenring" else f"/datasets/{dataset_id}"
    if detail_projection_service is not None:
        detail_projection_service.serving_dataset_id = dataset_id
        detail_projection_service.api_prefix = "" if dataset_id == "eldenring" else f"/datasets/{dataset_id}"
    app.state.dataset_id = dataset_id
    app.state.dataset_apps = {}
    app.state.catalog_service = catalog_service
    app.state.scope_capability = scope_capability
    @app.middleware("http")
    async def dataset_identity(request: Request, call_next):
        response = await call_next(request)
        response.headers.setdefault("X-Elden-Dataset", dataset_id)
        return response
    app.state.answer_runtime = answer_runtime
    app.state.startup_answer_runtime = answer_runtime
    app.state.answer_sessions = answer_session_store or AnswerSessionStore()
    app.state.answer_provider_probe = answer_provider_probe or _probe_deepseek
    app.state.answer_session_runtime_factory = answer_session_runtime_factory
    app.state.knowledge_facade = facade
    app.state.startup_error = startup_error
    app.state.detail_projection_service = detail_projection_service
    app.state.detail_diagnostics = detail_diagnostics
    app.state.mcp_config = mcp_config
    app.state.detail_config = detail_config
    app.state.ui_config = ui_config
    app.state.feedback_config = feedback_config
    app.state.detail_enabled = effective_detail_enabled
    app.state.ui_enabled = effective_ui_enabled
    app.state.ui_default_entry = effective_ui_default_entry
    app.state.mcp_enabled = effective_mcp_enabled
    app.state.mcp_http_enabled = effective_mcp_enabled and effective_mcp_http_enabled
    app.state.mcp_stdio_enabled = effective_mcp_enabled and mcp_config.stdio_enabled
    app.state.mcp_server = active_mcp_server
    app.state.mcp_http_app = mcp_http_app

    ui_dist_path = (
        Path(ui_dist) if ui_dist is not None else Path(project_root) / "web" / "dist"
    ).resolve()
    ui_available = effective_ui_enabled and (ui_dist_path / "index.html").is_file()
    app.state.ui_available = ui_available
    app.state.ui_answering_enabled = effective_ui_answering_enabled
    app.state.entry_images = image_store
    app.state.visual_search = None
    app.state.icon_search = None
    visual_root = os.environ.get("ELDEN_RAG_VISUAL_ROOT")
    encoder_root = os.environ.get("ELDEN_RAG_VISUAL_ENCODER_ROOT")
    if visual_root and encoder_root and image_store is not None and catalog_service is not None:
        try:
            encoder_path = Path(encoder_root).resolve(strict=True)
            if not all((encoder_path / name).is_file() for name in ("int8.onnx", "tokens.json")):
                raise ValueError("missing visual encoder")
            store = VisualStore.open(Path(visual_root), image_store, catalog_service.build_id)
            app.state.visual_search = VisualSearchService(store, image_store, encoder_path)
        except (ImportError, OSError, ValueError, TypeError, AttributeError, EOFError):
            logging.getLogger(__name__).warning("Visual search disabled for %s", dataset_id)
    icon_root = os.environ.get("ELDEN_RAG_ICON_ROOT")
    if icon_root and app.state.visual_search is not None:
        try:
            icons = IconSearchService(app.state.visual_search, Path(icon_root))
            app.state.icon_search = icons
        except (ImportError, OSError, ValueError, TypeError, AttributeError, EOFError):
            logging.getLogger(__name__).warning("Icon search disabled for %s", dataset_id)
    gallery_root = os.environ.get("ELDEN_RAG_ICON_GALLERY_ROOT")
    if gallery_root and app.state.icon_search is not None:
        try:
            app.state.icon_search.enable_upload(Path(gallery_root))
        except (ImportError, OSError, ValueError, TypeError, AttributeError, EOFError):
            logging.getLogger(__name__).warning("Image upload search disabled for %s", dataset_id)
    app.state.ui_default_active = ui_available and effective_ui_default_entry
    if app.state.ui_default_active:

        @app.get("/", include_in_schema=False)
        async def ui_default_entry_redirect() -> RedirectResponse:
            return RedirectResponse(url="/ui/", status_code=307)

    if effective_detail_enabled or catalog_service is not None:
        from elden_rag.interfaces.seo_pages import install_seo_routes

        install_seo_routes(app, dataset_id=dataset_id)

    if ui_available:
        _static_root_files: list[tuple[str, str]] = [
            ("robots.txt", "text/plain; charset=utf-8"),
            ("llms.txt", "text/plain; charset=utf-8"),
        ]
        if catalog_service is None:
            _static_root_files.append(("sitemap.xml", "application/xml; charset=utf-8"))
        for _public_name, _media_type in _static_root_files:
            _public_file = ui_dist_path / _public_name
            if _public_file.is_file():

                def _make_root_static_handler(
                    target: Path, media_type: str
                ):
                    async def _serve_root_static() -> FileResponse:
                        return FileResponse(target, media_type=media_type)

                    return _serve_root_static

                app.add_api_route(
                    f"/{_public_name}",
                    _make_root_static_handler(_public_file, _media_type),
                    methods=["GET"],
                    include_in_schema=False,
                )

        app.mount(
            "/ui",
            _CachedUiStaticFiles(directory=ui_dist_path, html=True),
            name="web-ui",
        )

    if dataset_id == "eldenring":
        app.add_middleware(_ConditionalGZipMiddleware, minimum_size=1024)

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

    feedback_directory = (Path(project_root) / feedback_config.directory).resolve()
    app.state.feedback_directory = feedback_directory
    if feedback_config.enabled:
        root = Path(project_root).resolve()
        protected = [root / name for name in ("web", "src", "data", "config", "schemas", "deploy", "demo", "docs", "tests", ".git")]
        protected += [Path(output_root).resolve() / "builds", Path(detail_output_root).resolve() if detail_output_root is not None else root / detail_config.output_root]
        protected += [database.parent for database in Path(output_root).resolve().glob("*/knowledge.sqlite3")]
        for bound_service in (service, detail_projection_service):
            database = getattr(getattr(bound_service, "repository", None), "database_path", None)
            if database is not None:
                protected.append(Path(database).parent)
        if ui_dist is not None:
            protected.append(Path(ui_dist).resolve())
        if (root.is_relative_to(feedback_directory)
                or any(feedback_directory.is_relative_to(p.resolve()) or p.resolve().is_relative_to(feedback_directory)
                       for p in protected)):
            raise ValueError("feedback requires a separate private directory")
    feedback_repository = FeedbackRepository(feedback_directory)

    def validate_feedback_entry(payload: EntryFeedback) -> str:
        if not effective_detail_enabled:
            raise FeedbackError(503, "feedback_detail_unavailable")
        detail = require_facade().get_entry_detail(EntryDetailRequest(entity_id=payload.entity_id))
        if detail.build_id != payload.build_id:
            raise FeedbackError(409, "feedback_build_changed")
        if detail.status != "found":
            raise FeedbackError(422, "feedback_entry_unavailable")
        return detail.profile

    app.include_router(create_feedback_router(feedback_config, feedback_repository, validate_feedback_entry,
                                              current_profile=lambda: require_facade().profile))

    def require_answering_settings_access(
        request: Request,
        *,
        mutation: bool,
    ) -> KnowledgeFacade:
        active_facade = require_facade()
        profile = (
            runtime_config.profile.value
            if runtime_config is not None
            else active_facade.profile
        )
        if profile != Profile.LOCAL_FULL.value or bool(getattr(getattr(service, "repository", None), "public_only", False)):
            raise HTTPException(
                status_code=403,
                detail="answering settings are available only in local-full mode",
            )

        if mutation and (origin := request.headers.get("origin")):
            host = request.headers.get("host", "").casefold()
            expected_origin = f"{request.url.scheme}://{host}".rstrip("/")
            if origin.casefold().rstrip("/") != expected_origin:
                raise HTTPException(
                    status_code=403,
                    detail="answering settings require a same-origin request",
                )
        return active_facade

    def resolve_answer_session(
        request: Request,
        *,
        required: bool = False,
    ) -> tuple[SessionLookupStatus, AnswerSessionConfig | None]:
        session_id = request.cookies.get(SESSION_COOKIE_NAME)
        status, config = app.state.answer_sessions.resolve(session_id)
        if required and status != "active":
            code = (
                "answer_session_expired"
                if status in {"idle_expired", "absolute_expired"}
                else "answer_session_required"
            )
            message = (
                "answering session expired; configure DeepSeek again"
                if code == "answer_session_expired"
                else "answering session is not configured"
            )
            raise _AnswerSessionAccessError(code=code, message=message)
        return status, config

    def build_session_runtime(config: AnswerSessionConfig) -> AnswerRuntime:
        active_facade = require_facade()
        search_service = active_facade.search_service
        if search_service is None:
            raise HTTPException(status_code=503, detail="search index is not ready")
        startup_runtime = app.state.startup_answer_runtime
        retry_policy = (
            startup_runtime.retry_policy
            if startup_runtime is not None
            else RetryPolicy()
        )
        factory = app.state.answer_session_runtime_factory
        if factory is not None:
            return factory(config, search_service, retry_policy)
        return AnswerRuntime.from_openai_compatible(
            search_service,
            credential=config.credential,
            model_id=config.model,
            base_url=DEEPSEEK_BASE_URL,
            provider_id=config.provider,
            retry_policy=retry_policy,
            allow_proprietary_text=True,
        )

    def answering_settings_state(request: Request) -> AnsweringSettingsResponse:
        active_facade = require_facade()
        search_ready = active_facade.search_service is not None
        session_status, session_config = resolve_answer_session(request)
        runtime = app.state.startup_answer_runtime
        answering: dict[str, Any] = {}
        if runtime is not None:
            try:
                value = runtime.diagnostics().get("answering", {})
                if isinstance(value, dict):
                    answering = value
            except Exception:
                answering = {}
        startup_configured = answering.get("status") == "ready"
        source: Literal["session", "startup", "none"]
        if session_config is not None:
            source = "session"
            selected_model = session_config.model
            configured = True
            active_provider = session_config.provider
            active_model = session_config.model
        elif session_status in {"idle_expired", "absolute_expired"}:
            source = "none"
            selected_model = DEEPSEEK_DEFAULT_MODEL
            configured = False
            active_provider = None
            active_model = None
        else:
            source = "startup" if startup_configured else "none"
            selected_model = DEEPSEEK_DEFAULT_MODEL
            configured = startup_configured
            active_provider = answering.get("provider_id")
            active_model = answering.get("model_id")
        return AnsweringSettingsResponse(
            selected_model=selected_model,
            configured=configured,
            source=source,
            active_provider=active_provider,
            active_model=active_model,
            search_ready=search_ready,
            recovery_commands=(
                []
                if search_ready
                else [
                    "$env:ELDEN_RAG_DATA_ROOT = (Resolve-Path .\\data).Path",
                    "uv run elden-rag serve --config config/rag/local-full.toml "
                    "--host 127.0.0.1 --port 8000",
                ]
            ),
            session_status=session_status,
        )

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
        if request.url.path.endswith("/v1/icon-search"):
            message = "invalid icon search request"
        elif request.url.path == "/v1/settings/answering":
            message = "answering settings request is invalid"
        else:
            message = str(exc)
        return _error(
            code="invalid_request",
            message=message,
            status_code=422,
            build_id=active_build_id(),
        )

    @app.exception_handler(_AnswerSessionAccessError)
    async def answer_session_error_handler(
        request: Request, exc: _AnswerSessionAccessError
    ) -> JSONResponse:
        return _error(
            code=exc.code,
            message=exc.message,
            status_code=exc.status_code,
            build_id=active_build_id(),
        )

    @app.exception_handler(ScopeNotSupportedError)
    async def scope_not_supported_handler(
        request: Request, exc: ScopeNotSupportedError
    ) -> JSONResponse:
        return _error(
            code=exc.code,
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
        return _error(code="index_not_ready", message=str(exc), status_code=503)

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

    @app.post("/v1/visual-search")
    def visual_search(body: CatalogBody) -> dict[str, Any]:
        visual = app.state.visual_search
        if visual is None or catalog_service is None:
            raise HTTPException(status_code=503, detail="外观检索暂不可用")
        query = body.query.strip()
        if not query or body.offset or body.require_all_terms:
            raise HTTPException(status_code=422, detail="请输入外观描述，外观检索不支持分页或全部词命中")
        scope = resolve_scope_request(body.scope, scope_capability, strict=body.strict_scope)
        filters = CatalogQuery.model_validate({
            **body.model_dump(exclude={"strict_scope"}), "query": "", "scope": scope.effective_scope,
        })
        allowed = catalog_service.eligible_entity_ids(_normalize_catalog_query(filters, dataset_id=dataset_id))
        try:
            cards = visual.search(query, allowed, min(30, body.limit))
        except Exception as exc:
            logging.getLogger(__name__).warning("Visual encoder unavailable for %s", dataset_id)
            raise HTTPException(status_code=503, detail="外观检索暂不可用") from exc
        return {"dataset_id": dataset_id, "build_id": catalog_service.build_id, "cards": cards}

    @app.post("/v1/icon-search")
    def icon_search(body: IconBody) -> dict[str, Any]:
        service = app.state.icon_search
        if service is None or catalog_service is None or (body.rgb is not None and service.matcher is None):
            raise HTTPException(status_code=503, detail="图标检索暂不可用")
        if (body.entity_id is None) == (body.rgb is None) or body.query or body.offset or body.require_all_terms:
            raise HTTPException(status_code=422, detail="请提供一个词条或一张图标")
        pixels = None
        if body.rgb is not None:
            try:
                pixels = base64.b64decode(body.rgb, validate=True)
                if len(pixels) != 224 * 224 * 3:
                    raise ValueError("incorrect pixel count")
            except ValueError as exc:
                raise HTTPException(status_code=422, detail="图标像素格式无效") from exc
        scope = resolve_scope_request(body.scope, scope_capability, strict=body.strict_scope)
        filters = CatalogQuery.model_validate({
            **body.model_dump(exclude={"strict_scope", "entity_id", "rgb"}), "scope": scope.effective_scope,
        })
        allowed = catalog_service.eligible_entity_ids(_normalize_catalog_query(filters, dataset_id=dataset_id))
        try:
            cards = service.search(entity_id=body.entity_id, pixels=pixels, allowed=allowed, limit=min(12, body.limit))
        except Exception as exc:
            logging.getLogger(__name__).warning("Icon encoder unavailable for %s", dataset_id)
            raise HTTPException(status_code=503, detail="图标检索暂不可用") from exc
        return {"dataset_id": dataset_id, "build_id": catalog_service.build_id, "cards": cards}

    @app.post("/v1/catalog")
    def catalog(body: CatalogBody) -> dict[str, Any]:
        if catalog_service is None:
            raise HTTPException(status_code=503, detail="词条目录暂不可用")
        scope_res = resolve_scope_request(body.scope, scope_capability, strict=body.strict_scope)
        base_query = CatalogQuery.model_validate(
            {**body.model_dump(exclude={"strict_scope"}), "scope": scope_res.effective_scope}
        )
        normalized_body = _normalize_catalog_query(base_query, dataset_id=dataset_id)
        response = catalog_service.browse(normalized_body)
        if dataset_id == "eldenring":
            facets = dict(response.get("facets") or {})
            facets.pop("mod_diff", None)
            response = {
                **response,
                "facets": facets,
                "items": [{k: v for k, v in item.items() if k != "mod_diff"} for item in response["items"]],
            }
        else:
            for item in response["items"]:
                if item["id"] in catalog_service.equipment_hints:
                    item["equipment_hint"] = catalog_service.equipment_hints[item["id"]]
        if image_store is not None:
            for item in response["items"]:
                image = image_store.get(item["id"], build_id=catalog_service.build_id)
                if image is not None:
                    item["image"] = image.model_dump(mode="json")
        response["requested_scope"] = scope_res.requested_scope
        response["effective_scope"] = scope_res.effective_scope
        response["scope_adjusted"] = scope_res.adjusted
        response["scope_adjusted_reason"] = scope_res.reason
        response["scope_capability"] = scope_capability.to_dict()
        return response

    @app.get("/media/entry-images/{version}/{kind}/{filename}", include_in_schema=False)
    def entry_image_file(version: str, kind: str, filename: str) -> FileResponse:
        path = image_store.file(version, kind, filename) if image_store is not None else None
        if path is None:
            raise HTTPException(status_code=404, detail="图片不可用")
        return FileResponse(path, media_type="image/webp", headers={
            "Cache-Control": "public, max-age=31536000, immutable", "X-Content-Type-Options": "nosniff",
        })

    @app.post("/v1/search", response_model=SearchResponse, responses=error_responses)
    def search(body: SearchBody) -> SearchResponse:
        scope_res = resolve_scope_request(body.content_scope, scope_capability, strict=body.strict_scope)
        scoped_body = body.model_copy(update={"content_scope": scope_res.effective_scope})
        normalized_body, active_catalog_filters = _normalize_search_body(scoped_body, dataset_id=dataset_id)
        try:
            request = normalized_body.to_domain()
            needs_catalogue = bool(active_catalog_filters) or "ammo" in normalized_body.entity_types or normalized_body.require_all_terms
            selected_catalog_query = CatalogQuery(
                **{**normalized_body.catalog_filters.model_dump(), 'numeric_conditions': []},
                types=normalized_body.entity_types,
                scope=normalized_body.content_scope,
                query=normalized_body.query,
                require_all_terms=normalized_body.require_all_terms,
            )
            has_catalog_constraints = bool(
                normalized_body.entity_types
                or active_catalog_filters
                or normalized_body.content_scope != "all"
            )
            if needs_catalogue or (normalized_body.entity_types and catalog_service is not None):
                if catalog_service is None:
                    raise HTTPException(status_code=503, detail="范围筛选暂不可用")
                allowed_ids = catalog_service.eligible_entity_ids(selected_catalog_query)
                native_types = tuple(
                    "weapon" if t == "ammo" else ("npc" if t == "other_npc" else t)
                    for t in selected_catalog_query.selected_types
                )
                if native_types and service is not None and isinstance(service.repository, ReadOnlyRepository) and allowed_ids:
                    native_types = service.repository.entity_types_for_ids(allowed_ids)
                request = replace(
                    request,
                    entity_types=native_types,
                    allowed_entity_ids=allowed_ids,
                )
        except (TypeError, ValueError) as exc:
            raise HTTPException(status_code=422, detail=str(exc)) from exc
        response = require_facade().search(request)
        strong_ids = getattr(response, "_strong_entity_ids", frozenset())
        want_facets = (
            normalized_body.include_facets
            if normalized_body.include_facets is not None
            else (normalized_body.cursor is None)
        )
        computed_facets: dict[str, list[dict[str, Any]]] | None = None
        facet_scope: Literal["strong_matches", "unavailable"] | None = None
        if want_facets:
            if catalog_service is None:
                facet_scope = "unavailable"
            else:
                try:
                    facet_base_ids = strong_ids
                    if has_catalog_constraints:
                        relaxed_body = normalized_body.model_copy(
                            update={
                                "entity_types": [],
                                "content_scope": "all",
                                "catalog_filters": CatalogFilters(),
                                "cursor": None,
                                "retain_results": False,
                                "include_facets": False,
                            }
                        )
                        relaxed_req = relaxed_body.to_domain()
                        if normalized_body.require_all_terms:
                            relaxed_allowed = catalog_service.eligible_entity_ids(
                                CatalogQuery(
                                    query=normalized_body.query,
                                    require_all_terms=True,
                                    scope="all",
                                )
                            )
                            relaxed_req = replace(relaxed_req, allowed_entity_ids=relaxed_allowed)
                        relaxed_resp = require_facade().search(relaxed_req)
                        facet_base_ids = getattr(relaxed_resp, "_strong_entity_ids", frozenset()) | strong_ids
                    full_cat_query = CatalogQuery(
                        **normalized_body.catalog_filters.model_dump(),
                        types=normalized_body.entity_types,
                        scope=normalized_body.content_scope,
                        query=normalized_body.query,
                        require_all_terms=normalized_body.require_all_terms,
                    )
                    computed_facets = catalog_service.facets_for_query(
                        full_cat_query,
                        base_entity_ids=facet_base_ids,
                    )
                    if dataset_id == "eldenring":
                        computed_facets.pop("mod_diff", None)
                    facet_scope = "strong_matches"
                except Exception:
                    logging.getLogger(__name__).warning("Dynamic search facets failed; marking unavailable", exc_info=True)
                    computed_facets = None
                    facet_scope = "unavailable"

        def decorate(result):
            updates: dict[str, Any] = {}
            article_id = catalog_service.article_links.get(result.entity_id) if catalog_service is not None else None
            resolved_id = article_id or result.entity_id
            if catalog_service is not None:
                updates['name_en'] = catalog_service.article_names_en.get(resolved_id)
                clean_name = catalog_service.article_names.get(resolved_id)
                if clean_name and result.entity_type in {"location", "mechanic"}:
                    updates['display_name'] = clean_name
                hint = catalog_service.article_disambiguation.get(resolved_id)
                if hint:
                    updates['disambiguation_hint'] = hint.get('zh')
                    updates['disambiguation_hint_en'] = hint.get('en')
            if article_id:
                updates['article_entity_id'] = article_id
                updates['article_name'] = catalog_service.article_names[article_id]
            if image_store is not None:
                updates["image"] = image_store.get(resolved_id, build_id=response.build_id)
            if dataset_id != "eldenring" and catalog_service is not None:
                updates["equipment_hint"] = catalog_service.equipment_hints.get(resolved_id)
                mod_status = catalog_service.mod_diff_statuses.get(resolved_id)
                if mod_status:
                    updates["mod_diff"] = mod_status
            elif dataset_id == "eldenring":
                updates["mod_diff"] = None
            if result.entity_type == "mechanic":
                updates["evidence"] = [
                    item.model_copy(update={"text": result.preview.text if result.preview
                                            and item.evidence_id in result.preview.evidence_ids else None})
                    if item.evidence_type == "chunk" else item
                    for item in result.evidence
                ]
            if result.preview is not None:
                clean_preview = sanitize_public_text(result.preview.text)
                if clean_preview is None:
                    updates["preview"] = None
                elif clean_preview != result.preview.text:
                    updates["preview"] = result.preview.model_copy(update={"text": clean_preview})
            return result.model_copy(update=updates)
        response = response.model_copy(update={
            "groups": [group.model_copy(update={"results": [decorate(result) for result in group.results]}) for group in response.groups],
            "weak_results": [decorate(result) for result in response.weak_results],
            "facets": computed_facets,
            "facet_scope": facet_scope,
            "requested_scope": scope_res.requested_scope,
            "effective_scope": scope_res.effective_scope,
            "scope_adjusted": scope_res.adjusted,
            "scope_adjusted_reason": scope_res.reason,
            "scope_capability": scope_capability.to_dict(),
        })
        if active_catalog_filters:
            response.request["catalog_filters"] = active_catalog_filters
        else:
            response.request.pop("catalog_filters", None)
        return response

    @app.post(
        "/v1/answer",
        response_model=AnswerResponse,
        responses={
            422: {"model": ErrorResponse, "description": "Invalid request"},
            503: {
                "model": ErrorResponse,
                "description": "Index or answer runtime not ready",
            },
        },
    )
    def answer(request: Request, body: AnswerRequest) -> AnswerResponse:
        try:
            profile = (
                runtime_config.profile.value
                if runtime_config is not None
                else require_facade().profile
            )
            if profile == Profile.LOCAL_FULL.value:
                status, session_config = resolve_answer_session(request)
                if session_config is not None:
                    return build_session_runtime(session_config).answer(
                        body,
                        timeout_seconds=body.timeout_seconds,
                    )
                if status in {"idle_expired", "absolute_expired"}:
                    raise _AnswerSessionAccessError(
                        code="answer_session_expired",
                        message="answering session expired; configure DeepSeek again",
                    )
                if request.cookies.get(SESSION_COOKIE_NAME):
                    raise _AnswerSessionAccessError(
                        code="answer_session_required",
                        message="answering session is not configured",
                    )
            return require_facade().answer(body, timeout_seconds=body.timeout_seconds)
        except (TypeError, ValueError) as exc:
            raise HTTPException(status_code=422, detail=str(exc)) from exc

    @app.middleware("http")
    async def random_no_store(request: Request, call_next: Any) -> Response:
        response = await call_next(request)
        if request.url.path in {"/v1/entities/random", "/v1/entry-feedback", "/v1/site-feedback"}:
            response.headers["Cache-Control"] = "no-store"
        return response

    @app.get("/v1/entities/random", response_model=RandomEntryResponse,
             responses={422: error_responses[422], 503: error_responses[503]})
    def random_entity(
        response: Response,
        scope: Literal["all", "base", "dlc"] = "all",
        strict_scope: bool = False,
        entity_type: EntityType | None = Query(default=None, alias="type"),
        exclude_entity_id: str | None = Query(default=None, min_length=1, max_length=256),
    ) -> RandomEntryResponse:
        response.headers["Cache-Control"] = "no-store"
        if not effective_random_enabled or not requested_detail_enabled:
            raise HTTPException(status_code=404, detail="random exploration is disabled",
                                headers={"Cache-Control": "no-store"})
        if not effective_detail_enabled or detail_diagnostics.get("status") == "schema_unavailable":
            raise HTTPException(status_code=503, detail="validated detail index is unavailable")
        scope_res = resolve_scope_request(scope, scope_capability, strict=strict_scope)
        selected = require_facade().get_random_entry(RandomEntryRequest(
            entity_type=entity_type, scope=scope_res.effective_scope, exclude_entity_id=exclude_entity_id,
        ))
        return selected.model_copy(update={
            "requested_scope": scope_res.requested_scope,
            "effective_scope": scope_res.effective_scope,
            "scope_adjusted": scope_res.adjusted,
            "scope_adjusted_reason": scope_res.reason,
        })

    @app.post(
        "/v1/entries/summary",
        response_model=EntrySummaryResponse,
        responses={422: error_responses[422], 503: error_responses[503]},
    )
    def entries_summary(body: EntrySummaryRequest) -> EntrySummaryResponse:
        repo = None
        if detail_projection_service is not None and callable(getattr(getattr(detail_projection_service, "repository", None), "get_entities_many", None)):
            repo = detail_projection_service.repository
        elif service is not None and callable(getattr(getattr(service, "repository", None), "get_entities_many", None)):
            repo = service.repository
        if repo is None:
            raise HTTPException(status_code=503, detail="validated index is unavailable")
        unique_ids = list(dict.fromkeys(body.entity_ids))
        records = repo.get_entities_many(unique_ids)
        active_bid = repo.build_id
        rag_bid = service.repository.build_id if service is not None and getattr(service, "repository", None) is not None else active_bid
        items: list[EntrySummaryItem] = []
        missing: list[str] = []
        for eid in unique_ids:
            row = records.get(eid)
            if row is None:
                missing.append(eid)
                continue
            img = None
            if image_store is not None:
                article_id = catalog_service.article_links.get(eid) if catalog_service is not None else None
                lookup_id = article_id or eid
                img_model = image_store.get(lookup_id, build_id=active_bid) or image_store.get(lookup_id, build_id=rag_bid)
                if img_model is not None:
                    img = img_model.model_dump(mode="json")
            items.append(
                EntrySummaryItem(
                    entity_id=str(row["entity_id"]),
                    entity_type=str(row["entity_type"]),
                    subcategory=row.get("subcategory"),
                    name_zh=row.get("name_zh"),
                    name_en=row.get("name_en"),
                    image=img,
                )
            )
        return EntrySummaryResponse(
            dataset_id=dataset_id,
            build_id=active_bid,
            items=items,
            missing_ids=missing,
        )

    @app.get(
        "/v1/entities/{entity_id}",
        response_model=EntityResponse,
        responses={503: error_responses[503]},
    )
    def entity(entity_id: str) -> EntityResponse:
        return require_facade().get_legacy_entity(entity_id)

    if effective_detail_enabled:

        @app.get(
            "/v1/entries/{entity_id}/detail",
            response_model=EntryDetail,
            responses={
                404: {"model": ErrorResponse, "description": "Entry not found"},
                422: error_responses[422],
                503: error_responses[503],
            },
        )
        def entry_detail(
            entity_id: str,
            game_version: str | None = None,
            context: Literal["shared", "pve", "pvp"] | None = None,
            upgrade_level: int | None = Query(default=None, ge=0),
            affinity: str | None = None,
            include: list[str] | None = Query(default=None),
        ) -> EntryDetail:
            try:
                request = EntryDetailRequest(
                    entity_id=entity_id,
                    game_version=game_version,
                    context=context,
                    upgrade_level=upgrade_level,
                    affinity=affinity,
                    include=_query_include_values(include),
                )
            except (TypeError, ValueError) as exc:
                raise HTTPException(status_code=422, detail=str(exc)) from exc
            response = require_facade().get_entry_detail(request)
            if image_store is not None:
                response = response.model_copy(update={"image": image_store.get(response.entry.entity_id, build_id=response.build_id)})
            return response


        @app.get(
            "/v1/entries/{entity_id}/relations",
            response_model=RelationGraph,
            responses={
                404: {"model": ErrorResponse, "description": "Entry not found"},
                409: error_responses[409],
                422: error_responses[422],
                503: error_responses[503],
            },
        )
        def entry_relations(
            entity_id: str,
            depth: int = Query(default=1, ge=1, le=2),
            limit: int = Query(default=50, ge=1, le=200),
            cursor: str | None = None,
        ) -> RelationGraph:
            try:
                request = RelationGraphRequest(
                    entity_id=entity_id,
                    depth=depth,
                    limit=limit,
                    cursor=cursor,
                )
            except (TypeError, ValueError) as exc:
                raise HTTPException(status_code=422, detail=str(exc)) from exc
            return require_facade().get_entry_graph(request)

        @app.get(
            "/v1/entries/{entity_id}/crafting",
            response_model=CraftingLinks,
            responses={
                404: {"model": ErrorResponse, "description": "Entry not found"},
                409: error_responses[409],
                422: error_responses[422],
                503: error_responses[503],
            },
        )
        def entry_crafting(
            entity_id: str,
            direction: Literal["inputs", "outputs", "both"] = "both",
            game_version: str | None = None,
            limit: int = Query(default=50, ge=1, le=200),
            cursor: str | None = None,
        ) -> CraftingLinks:
            try:
                request = CraftingRequest(
                    entity_id=entity_id,
                    direction=direction,
                    game_version=game_version,
                    limit=limit,
                    cursor=cursor,
                )
            except (TypeError, ValueError) as exc:
                raise HTTPException(status_code=422, detail=str(exc)) from exc
            return require_facade().get_crafting_links(request)

    @app.get(
        "/v1/health",
        response_model=HealthResponse,
        responses={503: error_responses[503]},
    )
    def health() -> HealthResponse | JSONResponse:
        return require_facade().health()

    @app.get("/v1/diagnostics", response_model=DiagnosticsResponse)
    def diagnostics(request: Request) -> DiagnosticsResponse:
        active_facade = require_facade()
        payload = active_facade.diagnostics().model_dump(mode="python")
        profile = (
            runtime_config.profile.value
            if runtime_config is not None
            else active_facade.profile
        )
        answering = dict(payload.get("answering") or {})
        answering["ui_enabled"] = bool(app.state.ui_answering_enabled)
        if profile == Profile.LOCAL_FULL.value:
            session_status, session_config = resolve_answer_session(request)
            answering["session_status"] = session_status
            if session_config is not None:
                answering.update(
                    {
                        "status": "ready",
                        "provider_id": session_config.provider,
                        "model_id": session_config.model,
                        "source": "session",
                    }
                )
        return DiagnosticsResponse.model_validate(
            {
                **payload,
                "answering": answering,
                "profile": profile,
                "detail": app.state.detail_diagnostics,
                "capabilities": {
                    "rest": True,
                    "quest_player_enabled": bool(
                        ui_config.quest_player_enabled and effective_detail_enabled
                        and getattr(service, "quest_enabled", False)
                    ),
                    "detail": app.state.detail_enabled,
                    "ui_enabled": app.state.ui_enabled,
                    "ui_available": app.state.ui_available,
                    "mcp_enabled": app.state.mcp_enabled,
                    "mcp_http": app.state.mcp_http_enabled,
                    "mcp_stdio": app.state.mcp_stdio_enabled,
                    "random_entry": effective_random_enabled and effective_detail_enabled,
                    "entry_feedback": feedback_config.enabled and effective_detail_enabled,
                    "site_feedback": feedback_config.enabled,
                    "content_scope_supported": scope_capability.supported,
                    "content_scope": scope_capability.to_dict(),
                },
            }
        )

    @app.get(
        "/v1/settings/answering",
        response_model=AnsweringSettingsResponse,
    )
    def get_answering_settings(request: Request) -> AnsweringSettingsResponse:
        require_answering_settings_access(request, mutation=False)
        return answering_settings_state(request)

    @app.put(
        "/v1/settings/answering",
        response_model=AnsweringSettingsResponse,
    )
    def update_answering_settings(
        request: Request,
        response: Response,
        body: AnsweringSettingsUpdate,
    ) -> AnsweringSettingsResponse:
        active_facade = require_answering_settings_access(request, mutation=True)
        if active_facade.search_service is None:
            raise HTTPException(status_code=503, detail="search index is not ready")
        old_session_id = request.cookies.get(SESSION_COOKIE_NAME)
        session_id = app.state.answer_sessions.create(
            AnswerSessionConfig(
                provider="deepseek",
                model=body.model,
                credential=body.credential.get_secret_value(),
            )
        )
        app.state.answer_sessions.delete(old_session_id)
        response.set_cookie(
            SESSION_COOKIE_NAME,
            session_id,
            max_age=int(app.state.answer_sessions.absolute_ttl_seconds),
            path="/v1" if dataset_id == "eldenring" else f"/datasets/{dataset_id}/v1",
            secure=True,
            httponly=True,
            samesite="strict",
        )
        request.cookies[SESSION_COOKIE_NAME] = session_id
        return answering_settings_state(request)

    @app.post(
        "/v1/settings/answering/test",
        response_model=AnsweringSettingsTestResponse,
    )
    def test_answering_settings(request: Request) -> AnsweringSettingsTestResponse:
        require_answering_settings_access(request, mutation=True)
        _, config = resolve_answer_session(request, required=True)
        assert config is not None
        try:
            app.state.answer_provider_probe(config)
        except Exception:
            return AnsweringSettingsTestResponse(
                model=config.model,
                status="unavailable",
                message="无法连接 DeepSeek；密钥、网络或上游服务可能不可用。",
            )
        return AnsweringSettingsTestResponse(
            model=config.model,
            status="reachable",
            message="DeepSeek 连接测试通过。",
        )

    @app.delete(
        "/v1/settings/answering",
        response_model=AnsweringSettingsResponse,
    )
    def clear_answering_settings(
        request: Request,
        response: Response,
    ) -> AnsweringSettingsResponse:
        require_answering_settings_access(request, mutation=True)
        app.state.answer_sessions.delete(request.cookies.get(SESSION_COOKIE_NAME))
        response.delete_cookie(
            SESSION_COOKIE_NAME,
            path="/v1" if dataset_id == "eldenring" else f"/datasets/{dataset_id}/v1",
            secure=True,
            httponly=True,
            samesite="strict",
        )
        request.cookies.pop(SESSION_COOKIE_NAME, None)
        return answering_settings_state(request)

    @app.get("/v1/version", response_model=VersionResponse)
    def version() -> VersionResponse:
        return require_facade().version_info()

    if dataset_id == "eldenring":
        from elden_rag.interfaces.datasets import install_datasets
        install_datasets(app, datasets_config_path or os.environ.get("ELDEN_RAG_DATASETS_CONFIG"))
    return app


__all__ = [
    "AnswerRequest",
    "AnswerBody",
    "AnswerResponse",
    "AnsweringSettingsResponse",
    "AnsweringSettingsTestResponse",
    "AnsweringSettingsUpdate",
    "DiagnosticResponse",
    "DiagnosticsResponse",
    "ErrorResponse",
    "FilterBody",
    "SearchBody",
    "create_app",
]
