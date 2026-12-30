"""FastAPI transport for the shared search and answer services."""

from __future__ import annotations

from collections.abc import Mapping
from contextlib import AsyncExitStack, ExitStack, asynccontextmanager
from functools import partial
import logging
import json
import os
from pathlib import Path
from typing import Any, Callable, Literal
from weakref import proxy
from urllib.error import HTTPError, URLError
from urllib.request import Request as UrlRequest, urlopen

from fastapi import FastAPI, HTTPException, Query, Request, Response
from fastapi.exceptions import RequestValidationError
from fastapi.responses import JSONResponse, RedirectResponse
from mcp.server import MCPServer
from pydantic import BaseModel, ConfigDict, Field, SecretStr, field_validator
from starlette.middleware.gzip import GZipMiddleware
from starlette.staticfiles import StaticFiles

from elden_rag.answering.runtime import AnswerRuntime, RetryPolicy
from elden_rag.application import (
    API_SCHEMA_VERSION,
    ANSWER_RUNTIME_VERSION,
    EntityResponse,
    FacadeErrorCode,
    KnowledgeFacade,
    KnowledgeFacadeError,
    HealthResponse,
    SearchService,
    VersionResponse,
    CraftingService,
    EntryDetailService,
    RelationGraphService,
)
from elden_rag.application.crafting_service import restricted_crafting
from elden_rag.application.mechanic_presentation import player_mechanic_text
from elden_rag.application.search_resources import attach_configured_scaling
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
from elden_rag.domain.mod_items import ModItemPreview
from elden_rag.domain.relation_graph import RelationGraph, RelationGraphRequest
from elden_rag.interfaces.mcp import (
    MCP_HTTP_PATH,
    create_mcp_http_app,
    create_mcp_server,
)
from elden_rag.retrieval.pagination import CursorError, CursorMismatch
from elden_rag.storage import DetailReadOnlyRepository, ReadOnlyRepository, RepositoryVersionError
from elden_rag.storage.local_repairs import use_repairs
from elden_rag.storage.visual_store import MountedIconFiles
from elden_rag.application.random_entry_service import RandomEntryRequest, RandomEntryResponse
from elden_rag.application.catalog import CatalogService
from elden_rag.application.mod_source_version import mod_source_version
from elden_rag.application.visual_search_service import VisualEncoderPool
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
from .boss_encounters import local_enemy_detail, without_encounters
from elden_rag.storage.enemy_status_flags import EnemyStatusFlagReader
from .boss_resistances import router as boss_resistances_router
from .catalog_routes import install_catalog_routes
from .entry_access import _approved_game, attach_local_reading, install_entry_access
from .entry_suggestions import install_entry_suggestions
from .entry_links import install_entry_links
from .reading_mentions import install_reading_mentions
from .comparison_routes import install_comparison_route
from .mod_change_index import install_mod_change_index
from .mod_replacement_index import install_mod_replacement_index
from .feedback import create_feedback_router
from .map_points import install_map_points
from .wiki_basemap import install_wiki_basemap
from .world_landmarks import install_world_landmarks
from .map_routes import install_map_routes
from .wiki_topics import install_wiki_topics
from .provided_items import install_provided_items
from .public_detail import public_detail
from .public_read import ReadAccess, current_entry_images, is_public_release, listed_identity, public_read
from .seo_urls import listed_article
from .quest_places import install_quest_places
from .quest_directory import install_quest_directory
from .quest_crossings import install_quest_crossings
from .quest_rewards import install_quest_rewards
from .quest_text_items import install_quest_text_items
from .search_routes import FilterBody, SearchBody, install_search_route
from .visual_setup import release_visual_services
from .weapon_effects import install_weapon_effects
from .wearable_effects import install_wearable_effects
from .mod_equipment import install_mod_equipment
from .shield_ashes import install_shield_ashes
from .weapon_matrix import install_weapon_matrix
from .cookbook_recipes import install_cookbook_recipes
from .elemental_weapons import install_elemental_weapons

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
    is_dlc: bool | None = Field(default=None, exclude_if=lambda value: value is None)
    name_zh: str | None = None
    name_en: str | None = None
    image: Any | None = None
    mod_item: ModItemPreview | None = Field(default=None, exclude_if=lambda value: value is None)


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
    mcp_http_policy: Literal["public_split_mounted_v1"] | None = Field(
        default=None, exclude_if=lambda value: value is None,
    )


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
            normalized = Path(path).as_posix().lstrip("/")
            if normalized.startswith("assets/"):
                response.headers.setdefault(
                    "Cache-Control",
                    "public, max-age=31536000, immutable",
                )
            elif normalized in {"", ".", "index.html"}:
                response.headers.setdefault("Cache-Control", "no-cache")
        return response


def _error(
    *, code: str, message: str, status_code: int, build_id: str | None = None
) -> JSONResponse:
    payload = ErrorResponse(build_id=build_id, code=code, message=message).model_dump(
        mode="json"
    )
    return JSONResponse(
        status_code=status_code, content=payload, headers={"Cache-Control": "private, no-store"},
    )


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
    optional_datasets: frozenset[str] | None = None,
    detail_output_root: Path | str | None = None,
    mount_context: Any | None = None,
    visual_encoders: VisualEncoderPool | None = None,
    _icon_files: MountedIconFiles | None = None,
) -> FastAPI:
    """Assemble an app and transfer all owned readers to its lifespan on success."""
    # Startup can fail before the ASGI lifespan is entered. Each constructor
    # registers its own rollback as soon as a resource becomes available.
    mounting = ExitStack()
    try:
        app = _assemble_app(
            mounting,
            service=service, facade=facade, answer_service=answer_service,
            answer_runtime=answer_runtime, output_root=output_root, config_path=config_path,
            project_root=project_root, mcp_server=mcp_server, mcp_enabled=mcp_enabled,
            mcp_http_enabled=mcp_http_enabled, detail_enabled=detail_enabled,
            random_enabled=random_enabled, feedback_config=feedback_config, ui_enabled=ui_enabled,
            ui_default_entry=ui_default_entry, ui_dist=ui_dist, entry_images_root=entry_images_root,
            entry_image_mapping_path=entry_image_mapping_path,
            source_image_stores=source_image_stores, mcp_host=mcp_host,
            answer_session_store=answer_session_store, answer_provider_probe=answer_provider_probe,
            answer_session_runtime_factory=answer_session_runtime_factory, dataset_id=dataset_id,
            datasets_config_path=datasets_config_path, optional_datasets=optional_datasets,
            detail_output_root=detail_output_root, mount_context=mount_context,
            visual_encoders=visual_encoders, _icon_files=_icon_files,
        )
    except BaseException as error:
        try:
            mounting.close()
        except BaseException as cleanup_error:
            raise error from cleanup_error
        raise
    mounting.pop_all()
    return app


def _assemble_app(
    mounting: ExitStack,
    *,
    service: SearchService | None,
    facade: KnowledgeFacade | None,
    answer_service: Any | None,
    answer_runtime: AnswerRuntime | None,
    output_root: Path | str,
    config_path: Path | str | None,
    project_root: Path | str,
    mcp_server: MCPServer | None,
    mcp_enabled: bool | None,
    mcp_http_enabled: bool | None,
    detail_enabled: bool | None,
    random_enabled: bool | None,
    feedback_config: FeedbackConfig | None,
    ui_enabled: bool | None,
    ui_default_entry: bool | None,
    ui_dist: Path | str | None,
    entry_images_root: Path | str | None,
    entry_image_mapping_path: Path | str | None,
    source_image_stores: Mapping[str, EntryImageStore] | None,
    mcp_host: str,
    answer_session_store: AnswerSessionStore | None,
    answer_provider_probe: Callable[[AnswerSessionConfig], None] | None,
    answer_session_runtime_factory: Callable[
        [AnswerSessionConfig, SearchService, RetryPolicy], Any
    ]
    | None,
    dataset_id: str,
    datasets_config_path: Path | str | None,
    optional_datasets: frozenset[str] | None,
    detail_output_root: Path | str | None,
    mount_context: Any | None,
    visual_encoders: VisualEncoderPool | None,
    _icon_files: MountedIconFiles | None,
) -> FastAPI:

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
                detail_output_root=detail_output_root,
                config_path=config_path,
                project_root=project_root,
                mount_context=mount_context,
            )
            mounting.callback(service.close)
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

    # The caller can reuse an injected service after teardown or a rejected
    # mount. Keep its own scope and projection alive for the whole loan.
    service_binding = ExitStack()
    mounting.callback(service_binding.close)
    if not owns_service and isinstance(service, SearchService):
        for attribute in ("serving_dataset_id", "api_prefix", "quest_enabled"):
            if attribute in vars(service):
                service_binding.callback(setattr, service, attribute, getattr(service, attribute))
            else:
                service_binding.callback(vars(service).pop, attribute, None)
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
            with ExitStack() as preparing:
                detail_repository = (
                    prepared
                    if reuse_detail
                    else DetailReadOnlyRepository.open_current(detail_root, mount_context=mount_context)
                )
                if not reuse_detail:
                    preparing.callback(detail_repository.close)
                    attach_configured_scaling(detail_repository)
                projection = SearchService(
                    detail_repository,
                    defer_retrieval=True,
                    profile=Profile.LOCAL_FULL,
                    owns_repository=not reuse_detail,
                    quest_enabled=runtime_config.search.quest_enabled,
                    quest_search_enabled=runtime_config.search.quest_search_enabled,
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
                detail_projection_service = projection
                mounting.callback(projection.close)
                preparing.pop_all()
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
        mounting.callback(catalog_service.close)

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

    if catalog_service is not None and image_store is not None:
        catalog_service.bind_illustrations({
            eid for eid in catalog_service.article_names
            if image_store.get(eid, build_id=catalog_service.build_id) is not None
        })

    def release_mounted_readers(app: FastAPI, *, owned: bool) -> None:
        # A withdrawal can detach these objects from app.state. Only close
        # readers captured when this mount was assembled, never replacements.
        with ExitStack() as shutdown:
            if detail_projection_service is not None:
                shutdown.callback(detail_projection_service.close)
            if owned and service is not None:
                shutdown.callback(service.close)
            shutdown.callback(service_binding.close)
            shutdown.callback(mounted_sessions.clear)
            if catalog_service is not None:
                shutdown.callback(catalog_service.close)
            if mounted_comparison is not None:
                shutdown.callback(mounted_comparison.close)
            if mounted_encoders is not None:
                shutdown.callback(mounted_encoders.clear)
            shutdown.callback(release_visual_services, app)

    @asynccontextmanager
    async def lifespan(app: FastAPI):
        from elden_rag.interfaces.datasets import close_unstarted_datasets

        try:
            async with AsyncExitStack() as resources:
                # Every child already owns its readers. Its own finally block
                # takes over upon entry, even if its session fails to start.
                pending = dict(mounted_children)
                try:
                    for name, child in mounted_children:
                        if app.state.dataset_apps.get(name) is not child:
                            continue
                        context = child.router.lifespan_context(child)
                        del pending[name]
                        await resources.enter_async_context(context)
                except BaseException as startup_error:
                    try:
                        close_unstarted_datasets(pending.values())
                    except BaseException as cleanup_error:
                        raise startup_error from cleanup_error
                    raise
                # Detached before startup. No session was started for them.
                close_unstarted_datasets(pending.values())
                if app.state.mcp_http_enabled and app.state.mcp_server is not None:
                    await resources.enter_async_context(app.state.mcp_server.session_manager.run())
                yield
        finally:
            release_mounted_readers(app, owned=owns_service or getattr(app.state, "dataset_owns_service", False))

    app = FastAPI(
        title="Elden RAG Search and Answer API",
        version="1.0.0",
        openapi_url="/v1/openapi.json",
        docs_url="/v1/docs",
        lifespan=lifespan,
    )
    app.state.search_service = service
    app.state.release_service_binding = service_binding.close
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
        pair = getattr(app.state, "repair_pair", None)
        # Mounted libraries receive the full path, including every parent ASGI mount.
        path = request.url.path.removeprefix(request.scope.get("root_path", "").rstrip("/"))
        public_page = path.startswith("/entries/")
        reads_filters = public_page or path.startswith("/v1/entries/") or path in {
            "/v1/boss-resistances", "/v1/mod-changes", "/v1/mod-replacements",
            "/v1/datasets", "/v1/search", "/v1/catalog", "/v1/answer", "/v1/icon-search", "/v1/visual-search",
        }
        reads_items = reads_filters or path.startswith(("/v1/entities/", "/v1/map/", "/v1/topics/collections/"))
        plan = None
        if (pair is not None and reads_items and dataset_id == "eldenring"
                and getattr(app.state.search_service, "repository", None) is pair.search
                and getattr(app.state.detail_projection_service, "repository", None) is pair.detail
                and getattr(app.state.catalog_service, "repository", None) is pair.detail and pair.still_mounted()):
            if public_page or public_read(request):
                if reads_filters:
                    plan = pair.public_omissions
            elif _approved_game(app, request, dataset_id="eldenring"):
                plan = app.state.repair_pair = pair.for_request()
        if plan is not None:
            with use_repairs((pair.search, plan), (pair.detail, plan)):
                response = await call_next(request)
            response.headers.setdefault("Cache-Control", "private, no-store")
        else:
            response = await call_next(request)
        if path.startswith("/v1/entries/") or path == "/v1/diagnostics":
            response.headers["Cache-Control"] = "private, no-store"
        elif path.startswith("/v1/") and response.status_code >= 400:
            response.headers.setdefault("Cache-Control", "private, no-store")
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
    app.state.mod_items = {}
    app.state.mod_stats = {}
    app.state.mod_routes = {}
    app.state.guide_smithing = {}
    app.state.guide_outfits = {}
    app.state.mod_replacements = {}
    app.state.ui_default_active = ui_available and effective_ui_default_entry
    if app.state.ui_default_active:

        @app.get("/", include_in_schema=False)
        async def ui_default_entry_redirect() -> RedirectResponse:
            return RedirectResponse(url="/ui/", status_code=307)

    if effective_detail_enabled or catalog_service is not None:
        from elden_rag.interfaces.seo_pages import install_seo_routes

        install_seo_routes(app, dataset_id=dataset_id)
    elif dataset_id == "eldenring":
        from elden_rag.interfaces.seo_discovery import install_discovery_routes

        install_discovery_routes(app)

    if ui_available:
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

    # The framework caches endpoint functions beyond the ASGI lifespan. The app owns its state.
    app_state = proxy(app.state)

    def require_facade() -> KnowledgeFacade:
        active = app_state.knowledge_facade
        if active is None:
            raise HTTPException(
                status_code=503,
                detail=app_state.startup_error or "search index is not ready",
            )
        return active

    feedback_directory = (Path(project_root) / feedback_config.directory).resolve()
    app_state.feedback_directory = feedback_directory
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
                                              current_profile=lambda: require_facade().profile, owner=app))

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
        if profile != Profile.LOCAL_FULL.value or bool(getattr(getattr(active_facade.search_service, "repository", None), "public_only", False)):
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
        status, config = app_state.answer_sessions.resolve(session_id)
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
        startup_runtime = app_state.startup_answer_runtime
        retry_policy = (
            startup_runtime.retry_policy
            if startup_runtime is not None
            else RetryPolicy()
        )
        factory = app_state.answer_session_runtime_factory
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
        runtime = app_state.startup_answer_runtime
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
        active = app_state.knowledge_facade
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
        elif request.url.path.endswith((
            "/v1/map/routes", "/v1/map/places", "/v1/map/graces", "/v1/map/landmarks", "/v1/map/grace-pins",
        )):
            message = "无效的地点查询条件"
        elif request.url.path.endswith(("/weapon-effects", "/enchantable-weapons", "/mod-equipment", "/shield-ashes")):
            message = "无效的武器配置"
        elif request.url.path.endswith(("/v1/wearable-effects", "/v1/wearable-effects/catalog")):
            message = "无效的防具或护符选择"
        elif request.url.path.endswith("/v1/settings/answering"):
            message = "answering settings request is invalid"
        else:
            # A validation exception contains the submitted body and query values.
            message = "请求参数无效，请检查必填项、类型和取值范围"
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
        return _error(code="index_not_ready", message="validated search index is unavailable", status_code=503)

    @app.exception_handler(HTTPException)
    async def http_handler(request: Request, exc: HTTPException) -> JSONResponse:
        code = "index_not_ready" if exc.status_code == 503 else "invalid_request"
        response = _error(
            code=code,
            message=str(exc.detail),
            status_code=exc.status_code,
            build_id=active_build_id(),
        )
        for name, value in (exc.headers or {}).items():
            if name.lower() in {"allow", "retry-after", "www-authenticate"}:
                response.headers[name] = value
            elif name.lower() == "cache-control" and value.lower() == "no-store":
                response.headers[name] = value
        return response

    error_responses: dict[int | str, dict[str, Any]] = {
        409: {"model": ErrorResponse, "description": "Cursor/build mismatch"},
        422: {"model": ErrorResponse, "description": "Invalid request"},
        503: {"model": ErrorResponse, "description": "Index not ready"},
    }

    registry = datasets_config_path or os.environ.get("ELDEN_RAG_DATASETS_CONFIG")
    if dataset_id == "eldenring":
        _icon_files = MountedIconFiles() if registry and image_store is not None else None
    elif not entry_image_mapping_path:
        _icon_files = None
    mounting.callback(release_visual_services, app)
    install_catalog_routes(app, visual_encoders=visual_encoders, icon_files=_icon_files)
    install_entry_suggestions(app)
    install_comparison_route(app)
    install_search_route(app, require_facade, error_responses)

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
        if request.url.path.endswith((
            "/v1/map/routes", "/v1/map/places", "/v1/map/graces", "/v1/map/landmarks", "/v1/map/grace-pins",
            "/weapon-effects", "/enchantable-weapons", "/mod-equipment", "/shield-ashes",
            "/v1/wearable-effects", "/v1/wearable-effects/catalog",
        )):
            response.headers["Cache-Control"] = "private, no-store"
        return response

    @app.get("/v1/entities/random", response_model=RandomEntryResponse,
             responses={422: error_responses[422], 503: error_responses[503]})
    def random_entity(
        request: Request,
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
        access = ReadAccess.capture(request, dataset_id=dataset_id)
        scope_res = resolve_scope_request(scope, scope_capability, strict=strict_scope)
        selected = require_facade().get_random_entry(RandomEntryRequest(
            entity_type=entity_type, scope=scope_res.effective_scope, exclude_entity_id=exclude_entity_id,
        ))
        access.require_current(request)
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
    def entries_summary(request: Request, body: EntrySummaryRequest, response: Response) -> EntrySummaryResponse:
        response.headers["Cache-Control"] = "private, no-store"
        access = ReadAccess.capture(request, dataset_id=dataset_id)
        public = access.public
        service = app_state.search_service
        detail_projection_service = app_state.detail_projection_service
        catalog_service = app_state.catalog_service
        repo = None
        if detail_projection_service is not None and callable(getattr(getattr(detail_projection_service, "repository", None), "get_entities_many", None)):
            repo = detail_projection_service.repository
        elif service is not None and callable(getattr(getattr(service, "repository", None), "get_entities_many", None)):
            repo = service.repository
        if repo is None:
            raise HTTPException(status_code=503, detail="validated index is unavailable")
        unique_ids = list(dict.fromkeys(body.entity_ids))
        records = repo.get_entities_many(unique_ids)
        image_store = current_entry_images(app_state, dataset_id, public=public, titles_only=access.titles_only)
        active_bid = repo.build_id
        rag_bid = service.repository.build_id if service is not None and getattr(service, "repository", None) is not None else active_bid
        items: list[EntrySummaryItem] = []
        missing: list[str] = []
        for eid in unique_ids:
            row = records.get(eid)
            if row is None:
                missing.append(eid)
                continue
            if public:
                article_id = listed_identity(catalog_service, eid, row)
                if not article_id:
                    missing.append(eid)
                    continue
            else:
                article_id = catalog_service.article_links.get(eid) if catalog_service is not None else None
            lookup_id = article_id or eid
            card = None if public else app_state.mod_items.get(lookup_id)
            title = catalog_service.article_names.get(lookup_id) if public else row.get("name_zh")
            if not public and row["entity_type"] == "mechanic":
                title = player_mechanic_text(title)
            img = None
            if image_store is not None:
                img_model = image_store.get(lookup_id, build_id=active_bid)
                if img_model is None and rag_bid != active_bid:
                    img_model = image_store.get(lookup_id, build_id=rag_bid)
                if img_model is not None:
                    img = img_model.model_dump(mode="json")
            items.append(
                EntrySummaryItem(
                    entity_id=str(row["entity_id"]),
                    entity_type=str(row["entity_type"]),
                    subcategory=row.get("subcategory"),
                    is_dlc=row.get("is_dlc") if dataset_id == "eldenring" and lookup_id == eid else None,
                    name_zh=title,
                    name_en=catalog_service.article_names_en.get(lookup_id) if public else row.get("name_en"),
                    image=img,
                    mod_item=card.preview(source_version=mod_source_version(dataset_id, card)) if card else None,
                )
            )
        access.require_current(request)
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
    def entity(entity_id: str, request: Request, response: Response) -> EntityResponse:
        response.headers["Cache-Control"] = "private, no-store"
        access = ReadAccess.capture(request, dataset_id=dataset_id)
        if access.public and not is_public_release(request, entity_id=entity_id):
            raise KnowledgeFacadeError(FacadeErrorCode.NOT_FOUND)
        result = require_facade().get_legacy_entity(entity_id)
        access.require_current(request)
        return result

    if effective_detail_enabled:
        install_entry_access(app, Path(project_root))
        app.state.enemy_status_flags = EnemyStatusFlagReader(Path(project_root))
        install_entry_links(app)
        install_cookbook_recipes(app)
        app.include_router(boss_resistances_router)
        install_mod_change_index(app)
        if app.state.dataset_id == "eldenring":
            install_mod_replacement_index(app)
        install_reading_mentions(app)
        install_map_routes(app)
        install_wiki_topics(app)
        install_map_points(app)
        install_world_landmarks(app)
        install_wiki_basemap(app)
        install_provided_items(app)
        install_quest_rewards(app)
        install_quest_directory(app)
        install_quest_crossings(app)
        install_quest_text_items(app)
        install_quest_places(app)
        install_weapon_matrix(app)
        install_mod_equipment(app)
        install_elemental_weapons(app)
        install_weapon_effects(app, Path(project_root))
        install_wearable_effects(app, Path(project_root))
        install_shield_ashes(app, Path(project_root))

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
            http_request: Request,
            http_response: Response,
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
            http_response.headers["Cache-Control"] = "private, no-store"
            access = ReadAccess.capture(http_request, dataset_id=dataset_id)
            response = require_facade().get_entry_detail(request)
            public = access.public
            if public or dataset_id != "eldenring":
                response = without_encounters(response)
            if public:
                visible = public_detail(
                    app_state, request.entity_id, response,
                    released=is_public_release(http_request, entity_id=response.entry.entity_id),
                )
                if visible is None:
                    raise KnowledgeFacadeError(FacadeErrorCode.NOT_FOUND)
                response = visible
            elif dataset_id == "eldenring":
                response = local_enemy_detail(http_request, response)
                response = attach_local_reading(http_request, request, response)
            eid = response.entry.entity_id
            item = None if public else app_state.mod_items.get(eid)
            replacements = () if public else app_state.mod_replacements.get(eid, ())
            if (item or replacements) and response.build_id == app_state.detail_diagnostics.get("build_id"):
                response = response.model_copy(update={
                    "mod_item": item,
                    "mod_stats": app_state.mod_stats.get(eid),
                    "mod_routes": app_state.mod_routes.get(eid, ()),
                    "guide_smithing": app_state.guide_smithing.get(eid),
                    "guide_outfit": app_state.guide_outfits.get(eid),
                    "replacements": replacements,
                })
            image_store = current_entry_images(app_state, dataset_id, public=public, titles_only=access.titles_only)
            if image_store is not None:
                response = response.model_copy(update={"image": image_store.get(response.entry.entity_id, build_id=response.build_id)})
            access.require_current(http_request)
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
            http_request: Request,
            depth: int = Query(default=1, ge=1, le=2),
            limit: int = Query(default=50, ge=1, le=200),
            cursor: str | None = None,
        ) -> RelationGraph:
            # The graph includes quotations and paths beyond the public chapter's scope.
            access = ReadAccess.capture(http_request, dataset_id=dataset_id)
            if access.public:
                raise KnowledgeFacadeError(FacadeErrorCode.NOT_FOUND)
            try:
                request = RelationGraphRequest(
                    entity_id=entity_id,
                    depth=depth,
                    limit=limit,
                    cursor=cursor,
                )
            except (TypeError, ValueError) as exc:
                raise HTTPException(status_code=422, detail=str(exc)) from exc
            graph = require_facade().get_entry_graph(request)
            access.require_current(http_request)
            return graph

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
            http_request: Request,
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
            access = ReadAccess.capture(http_request, dataset_id=dataset_id)
            if access.public:
                catalog = app_state.catalog_service
                if listed_article(catalog, request.entity_id) != request.entity_id:
                    raise KnowledgeFacadeError(FacadeErrorCode.NOT_FOUND)
                links = restricted_crafting(request, catalog.build_id)
            else:
                links = require_facade().get_crafting_links(request)
            access.require_current(http_request)
            return links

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
        transport = app_state.mcp_http_app
        mounted = (
            app_state.mcp_http_enabled and transport is not None
            and app_state.mcp_server is not None and getattr(transport, "server", None) is app_state.mcp_server
        )
        http_allowed = bool(mounted and transport.allows(request))
        public_split = (
            mounted and not http_allowed and app_state.detail_projection_service is not None
            and public_read(request)
        )
        profile = (
            runtime_config.profile.value
            if runtime_config is not None
            else active_facade.profile
        )
        answering = dict(payload.get("answering") or {})
        answering["ui_enabled"] = bool(app_state.ui_answering_enabled)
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
                "detail": app_state.detail_diagnostics,
                "mcp_http_policy": "public_split_mounted_v1" if public_split else None,
                "capabilities": {
                    "rest": True,
                    "quest_player_enabled": bool(
                        ui_config.quest_player_enabled and effective_detail_enabled
                        and getattr(app_state.search_service, "quest_enabled", False)
                    ),
                    "detail": app_state.detail_enabled,
                    "ui_enabled": app_state.ui_enabled,
                    "ui_available": app_state.ui_available,
                    "mcp_enabled": app_state.mcp_enabled,
                    "mcp_http": http_allowed,
                    "mcp_stdio": app_state.mcp_stdio_enabled,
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
        session_id = app_state.answer_sessions.create(
            AnswerSessionConfig(
                provider="deepseek",
                model=body.model,
                credential=body.credential.get_secret_value(),
            )
        )
        app_state.answer_sessions.delete(old_session_id)
        response.set_cookie(
            SESSION_COOKIE_NAME,
            session_id,
            max_age=int(app_state.answer_sessions.absolute_ttl_seconds),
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
            app_state.answer_provider_probe(config)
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
        app_state.answer_sessions.delete(request.cookies.get(SESSION_COOKIE_NAME))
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

    mounted_sessions = app.state.answer_sessions
    mounted_encoders = app.state.visual_encoders if visual_encoders is None else None
    if dataset_id == "eldenring":
        from elden_rag.interfaces.datasets import install_datasets, release_datasets
        from elden_rag.interfaces.seo_urls import mounted_catalogs
        if optional_datasets is None:
            raw_optional = os.environ.get("ELDEN_RAG_OPTIONAL_DATASETS", "")
            optional_datasets = frozenset(item.strip() for item in raw_optional.split(",") if item.strip())
        create_child = partial(create_app, _icon_files=_icon_files) if _icon_files else create_app
        try:
            install_datasets(app, registry, create_child=create_child, optional=optional_datasets)
            mounting.callback(release_datasets, app)
        finally:
            if _icon_files:
                _icon_files.clear()
        # Registration can change while publishing the catalogs. Use the
        # same owners as rollback, captured before any publication hooks.
        mounted_children, mounted_comparison = app.state.dataset_owners
        catalogs = mounted_catalogs(app)
        for mounted in (app, *app.state.dataset_apps.values()):
            mounted.state.public_catalogs = catalogs
    else:
        mounted_children, mounted_comparison = (), None

    app.state.release_mounted_readers = release_mounted_readers

    # Attaching may retire the search service's previous projection. Wait
    # until every mandatory route and child is ready before changing it.
    if detail_projection_service is not None:
        attach_quest_projection = getattr(service, "attach_quest_projection", None)
        if not owns_service and isinstance(service, SearchService):
            service_binding.enter_context(service.temporary_quest_projection(
                detail_projection_service.repository,
                enabled=detail_projection_service.quest_search_enabled,
            ))
        elif callable(attach_quest_projection):
            attach_quest_projection(
                detail_projection_service.repository,
                enabled=detail_projection_service.quest_search_enabled,
            )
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
