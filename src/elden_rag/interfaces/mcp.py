"""MCP adapter for the P4 read-only tools, resources and transports.

This module owns only MCP input/output projection.  All business decisions are
delegated to :class:`elden_rag.application.KnowledgeFacade`; this keeps the
adapter independent from retrieval, storage and answer-provider details.

The adapter exposes an in-process ``MCPServer`` so stdio and Streamable HTTP
can share the same facade without calling one transport from another.  The
FastAPI host owns the HTTP session-manager lifecycle; the stdio entry point
owns only its subprocess/server lifecycle.
"""

from __future__ import annotations

import json
import re
from collections.abc import Callable, Iterator, Mapping
from contextlib import contextmanager
from dataclasses import dataclass
from enum import Enum
from typing import TYPE_CHECKING, Annotated, Any, Literal

from mcp.server import MCPServer
from mcp.types import CallToolResult, TextContent, ToolAnnotations
from pydantic import BaseModel, ConfigDict, Field, model_validator
from starlette.datastructures import MutableHeaders
from starlette.exceptions import HTTPException
from starlette.requests import Request
from starlette.responses import Response

from elden_rag.application import (
    FacadeErrorCode,
    FacadeErrorPayload,
    FacadeResult,
    KnowledgeFacade,
    KnowledgeFacadeError,
    SearchKnowledgeRequest,
    ServiceStatusRequest,
    EntryDetailRequest,
)
from elden_rag.domain.answer import AnswerRequest as DomainAnswerRequest
from elden_rag.domain.crafting import CraftingRequest
from elden_rag.domain.entry_detail import EntryDetail
from elden_rag.domain.relation_graph import RelationGraphRequest

if TYPE_CHECKING:
    from .public_read import ReadAccess


MCP_TOOL_SCHEMA_VERSION = "p4-mcp-tools-v1"
MCP_SERVER_NAME = "elden-rag-knowledge"
MCP_SERVER_VERSION = MCP_TOOL_SCHEMA_VERSION
MCP_HTTP_PATH = "/mcp"
MCP_ENTRY_DETAIL_RESOURCE_SCHEMA_VERSION = "entry-detail-v1"
MCP_ENTRY_RESOURCE_URI_TEMPLATE = "eldenring://entries/{entity_id}"
MCP_ENTRY_DETAIL_RESOURCE_URI_TEMPLATE = MCP_ENTRY_RESOURCE_URI_TEMPLATE
MCP_ENTRY_DETAIL_SCHEMA_URI = "eldenring://schema/entry-detail"
MCP_RESOURCE_MIME_TYPE = "application/json"
MCP_SCHEMA_RESOURCE_MIME_TYPE = "application/schema+json"

# The current REST request models allow 1..10000 search rows per group and a
# 0..300 second answer timeout.  The MCP adapter reuses those models rather
# than introducing a more permissive protocol-specific request shape.  This
# separate byte budget bounds the serialized result even when a caller asks
# for the largest legal page.
MCP_OUTPUT_MAX_BYTES = 64 * 1024
MCP_OUTPUT_LIMIT_BYTES = MCP_OUTPUT_MAX_BYTES
MCP_SUMMARY_MAX_CHARS = 240


@dataclass
class _FacadeBinding:
    """Mutable binding used only so a host can replace its answer runtime.

    Synthetic test applications can replace the answer runtime after the
    FastAPI app is created.  Keeping the binding inside the adapter lets the
    already-mounted HTTP app observe that replacement without rebuilding
    routes or transport state.
    """

    facade: Any

    @contextmanager
    def read(self, tool_name: str) -> Iterator[Any]:
        from .entry_access import active_facade_read

        facade = self.facade
        component = {
            "get_entry_detail": "_entry_detail_service",
            "get_entry_graph": "_relation_graph_service",
            "get_crafting_links": "_crafting_service",
        }.get(tool_name)
        with active_facade_read(facade, component=component):
            yield facade
        if self.facade is not facade:
            raise KnowledgeFacadeError(FacadeErrorCode.DATA_UNAVAILABLE)


class McpToolResponse(BaseModel):
    """Stable structured result shared by all P4 MCP tools."""

    model_config = ConfigDict(extra="forbid")

    schema_version: str = MCP_TOOL_SCHEMA_VERSION
    build_id: str | None = None
    profile: str | None = None
    status: Literal["ok", "error"]
    summary: str = Field(min_length=1, max_length=MCP_SUMMARY_MAX_CHARS)
    data: dict[str, Any] | None = None
    error: FacadeErrorPayload | None = None
    truncated: bool = False

    @model_validator(mode="after")
    def validate_result_shape(self) -> "McpToolResponse":
        if self.status == "ok" and (self.data is None or self.error is not None):
            raise ValueError("successful MCP result needs data only")
        if self.status == "error" and (self.data is not None or self.error is None):
            raise ValueError("failed MCP result needs an error only")
        return self


class McpAnswerRequest(BaseModel):
    """Question and search options accepted by the P4 answer tool."""

    model_config = ConfigDict(extra="forbid")

    query: str | None = Field(default=None, min_length=1)
    search_request: SearchKnowledgeRequest | None = None
    timeout_seconds: float = Field(default=30.0, gt=0, le=300)

    @model_validator(mode="after")
    def require_one_question_source(self) -> "McpAnswerRequest":
        if self.query is None and self.search_request is None:
            raise ValueError("answer request needs query or search_request")
        if (
            self.query is not None
            and self.search_request is not None
            and self.query.strip() != self.search_request.query.strip()
        ):
            raise ValueError("answer query disagrees with search_request")
        return self

    def to_domain(self) -> DomainAnswerRequest:
        payload: dict[str, Any] = {
            "query": self.query,
            "timeout_seconds": self.timeout_seconds,
        }
        if self.search_request is not None:
            payload["search_request"] = self.search_request.model_dump(mode="python")
        return DomainAnswerRequest.model_validate(payload)


McpToolResult = Annotated[CallToolResult, McpToolResponse]


_OMIT = object()
_SENSITIVE_KEY_NAMES = frozenset(
    {
        "absolute_path",
        "api_key",
        "apikey",
        "authorization",
        "credential",
        "credentials",
        "exception",
        "file",
        "local_param_row_id",
        "local_path",
        "password",
        "path",
        "record_id",
        "record_ids",
        "secret",
        "source_flag_id",
        "source_record_id",
        "stack_trace",
        "traceback",
        "token",
    }
)
_SENSITIVE_KEY_WORDS = frozenset(
    {
        "credential",
        "exception",
        "file",
        "password",
        "path",
        "secret",
        "token",
        "traceback",
    }
)
_PATH_PATTERN = re.compile(
    r"(?i)(?<![\w:/])(?:file://|[a-z]:[\\/]|\\\\|"
    r"/(?:home|Users|root|tmp|private|var|opt|mnt|srv|etc|Volumes|workspace)/)"
    r"""[^\r\n"'<>,，。;；]+"""
)
_CAMEL_BOUNDARY = re.compile(r"(?<=[a-z0-9])(?=[A-Z])|(?<=[A-Z])(?=[A-Z][a-z])")


def _safe_identity(facade: Any, name: str) -> str | None:
    try:
        value = getattr(facade, name, None)
    except Exception:
        return None
    if value is None:
        return None
    text = _redact_text(str(value).strip())
    return text or None


def _safe_key(key: Any) -> str:
    return _CAMEL_BOUNDARY.sub("_", str(key)).casefold().replace("-", "_")


def _is_sensitive_key(key: Any) -> bool:
    normalized = _safe_key(key)
    if normalized in _SENSITIVE_KEY_NAMES or normalized.endswith(("_api_key", "_authorization")):
        return True
    # Match field-name words instead of arbitrary substrings: ``profile`` is
    # a required business identity and must not be dropped merely because it
    # ends with the letters ``file``.
    return any(word in _SENSITIVE_KEY_WORDS for word in normalized.split("_"))


def _redact_text(value: str) -> str:
    """Keep useful short text while avoiding path-shaped values."""

    return _PATH_PATTERN.sub("[redacted]", value)


def _truncate_text(value: str, max_chars: int) -> str:
    if len(value) <= max_chars:
        return value
    if max_chars <= 1:
        return value[:max_chars]
    return value[: max_chars - 1].rstrip() + "…"


def _is_safe_graph_path(value: Any) -> bool:
    """Allow only entity-ID traversal paths, never filesystem paths."""

    if not isinstance(value, (list, tuple)) or not 2 <= len(value) <= 3:
        return False
    return all(
        isinstance(item, str)
        and re.fullmatch(r"(?:er|demo):[^:]+:.+", item) is not None
        for item in value
    )


def _safe_project(
    value: Any,
    *,
    key: Any = None,
    allow_graph_path: bool = False,
) -> Any:
    """Convert a business response into a safe JSON-compatible projection."""

    safe_graph_path = (
        allow_graph_path
        and _safe_key(key) == "path"
        and _is_safe_graph_path(value)
    )
    if key is not None and _is_sensitive_key(key) and not safe_graph_path:
        return _OMIT
    if isinstance(value, BaseModel):
        return _safe_project(
            value.model_dump(mode="json"),
            key=key,
            allow_graph_path=allow_graph_path,
        )
    if isinstance(value, Enum):
        return _safe_project(
            value.value,
            key=key,
            allow_graph_path=allow_graph_path,
        )
    if isinstance(value, str):
        return _redact_text(value)
    if value is None or isinstance(value, (bool, int, float)):
        return value
    if isinstance(value, Mapping):
        projected: dict[str, Any] = {}
        for raw_key, raw_value in value.items():
            safe_value = _safe_project(
                raw_value,
                key=raw_key,
                allow_graph_path=allow_graph_path,
            )
            if safe_value is not _OMIT:
                projected[str(raw_key)] = safe_value
        return projected
    if isinstance(value, (list, tuple, set, frozenset)):
        projected_items = []
        for item in value:
            safe_item = _safe_project(item, allow_graph_path=allow_graph_path)
            if safe_item is not _OMIT:
                projected_items.append(safe_item)
        return projected_items
    return _redact_text(str(value))


def _json_bytes(value: Any) -> bytes:
    return json.dumps(
        value,
        ensure_ascii=False,
        sort_keys=True,
        separators=(",", ":"),
        allow_nan=False,
    ).encode("utf-8")


_PRIORITY_KEYS = (
    "schema_version",
    "build_id",
    "profile",
    "status",
    "query",
    "entity_id",
    "entity",
    "summary",
    "total",
    "next_cursor",
    "groups",
    "error",
)


def _clip_json(value: Any, *, string_chars: int, collection_items: int, mapping_keys: int) -> Any:
    """Deterministically reduce nested JSON without changing scalar types."""

    if isinstance(value, str):
        return _truncate_text(value, string_chars)
    if isinstance(value, list):
        return [
            _clip_json(
                item,
                string_chars=string_chars,
                collection_items=collection_items,
                mapping_keys=mapping_keys,
            )
            for item in value[:collection_items]
        ]
    if isinstance(value, dict):
        keys = list(value)
        prioritized = [key for key in _PRIORITY_KEYS if key in value]
        selected = prioritized + [key for key in keys if key not in prioritized]
        return {
            str(key): _clip_json(
                value[key],
                string_chars=string_chars,
                collection_items=collection_items,
                mapping_keys=mapping_keys,
            )
            for key in selected[:mapping_keys]
        }
    return value


def _wire_size(payload: Mapping[str, Any]) -> int:
    # Include the short text content and a small protocol envelope allowance;
    # structured_content itself remains the exact JSON represented by payload.
    return len(_json_bytes(payload)) + len(str(payload.get("summary", "")).encode("utf-8")) + 256


def _base_payload(
    facade: Any,
    *,
    schema_version: str = MCP_TOOL_SCHEMA_VERSION,
    status: Literal["ok", "error"],
    summary: str,
    data: dict[str, Any] | None,
    error: FacadeErrorPayload | None,
    truncated: bool = False,
) -> dict[str, Any]:
    return McpToolResponse(
        schema_version=schema_version,
        build_id=_safe_identity(facade, "build_id"),
        profile=_safe_identity(facade, "profile"),
        status=status,
        summary=_truncate_text(
            _redact_text(summary.strip()) or "request completed",
            MCP_SUMMARY_MAX_CHARS,
        ),
        data=data,
        error=error,
        truncated=truncated,
    ).model_dump(mode="json")


def _limit_payload(
    payload: dict[str, Any],
    facade: Any,
    *,
    schema_version: str = MCP_TOOL_SCHEMA_VERSION,
) -> dict[str, Any]:
    if _wire_size(payload) <= MCP_OUTPUT_MAX_BYTES:
        return payload

    data = payload.get("data")
    if isinstance(data, dict):
        for string_chars, collection_items, mapping_keys in (
            (4096, 64, 48),
            (2048, 32, 32),
            (1024, 16, 20),
            (512, 8, 12),
            (256, 4, 8),
            (128, 2, 4),
            (64, 1, 2),
        ):
            candidate = dict(payload)
            candidate["data"] = _clip_json(
                data,
                string_chars=string_chars,
                collection_items=collection_items,
                mapping_keys=mapping_keys,
            )
            candidate["truncated"] = True
            if _wire_size(candidate) <= MCP_OUTPUT_MAX_BYTES:
                return candidate

    # The error projection is intentionally small and remains a valid
    # structured result if even an aggressively clipped data projection cannot
    # fit.  Do not include the original exception or the discarded payload.
    limit_error = KnowledgeFacadeError(
        FacadeErrorCode.DATA_UNAVAILABLE,
        "response exceeds the MCP output limit",
        build_id=_safe_identity(facade, "build_id"),
        profile=_safe_identity(facade, "profile"),
    )
    return _base_payload(
        facade,
        schema_version=schema_version,
        status="error",
        summary="response exceeds the MCP output limit",
        data=None,
        error=limit_error.as_payload(),
        truncated=True,
    )


def _summary(tool_name: str, data: Mapping[str, Any]) -> str:
    status = str(data.get("status") or "completed")
    if tool_name == "search_knowledge":
        return f"search {status}; {int(data.get('total') or 0)} result(s)"
    if tool_name == "answer_question":
        return f"answer {status}"
    if tool_name == "get_entry_detail":
        return f"entry {status}"
    if tool_name == "get_entry_graph":
        return f"entry graph; {int(data.get('total_edges') or 0)} edge(s)"
    if tool_name == "get_crafting_links":
        return f"crafting {status}; {int(data.get('total_links') or 0)} link(s)"
    return f"service status {status}"


def _result(
    facade: Any,
    *,
    tool_name: str,
    value: Any,
) -> McpToolResult:
    data = _safe_project(value, allow_graph_path=tool_name == "get_entry_graph")
    if not isinstance(data, dict):
        raise TypeError("facade response must serialize to an object")
    payload = _base_payload(
        facade,
        status="ok",
        summary=_summary(tool_name, data),
        data=data,
        error=None,
    )
    payload = _limit_payload(payload, facade)
    validated = McpToolResponse.model_validate(payload)
    return CallToolResult(
        content=[TextContent(type="text", text=validated.summary)],
        structured_content=validated.model_dump(mode="json"),
        is_error=validated.status == "error",
    )


_ENTRY_DETAIL_DATA_SCHEMA = EntryDetail.model_json_schema()
_ENTRY_DETAIL_RESOURCE_SCHEMA: dict[str, Any] = {
    "$schema": "https://json-schema.org/draft/2020-12/schema",
    "$id": MCP_ENTRY_DETAIL_SCHEMA_URI,
    "title": "Elden Ring entry detail resource",
    "description": (
        "Read-only entry detail envelope. The data object is the shared "
        "facade projection and may gain sections in a later schema version."
    ),
    "type": "object",
    "additionalProperties": False,
    "required": [
        "schema_version",
        "build_id",
        "profile",
        "status",
        "summary",
        "data",
        "error",
        "truncated",
    ],
    "properties": {
        "schema_version": {
            "const": MCP_ENTRY_DETAIL_RESOURCE_SCHEMA_VERSION,
        },
        "build_id": {"type": ["string", "null"]},
        "profile": {"type": ["string", "null"]},
        "status": {"enum": ["ok", "error"]},
        "summary": {"type": "string", "maxLength": MCP_SUMMARY_MAX_CHARS},
        "data": {
            "anyOf": [
                {
                    key: value
                    for key, value in _ENTRY_DETAIL_DATA_SCHEMA.items()
                    if key not in {"$defs", "$schema"}
                },
                {"type": "null"},
            ]
        },
        "error": {
            "type": ["object", "null"],
            "additionalProperties": False,
            "required": ["schema_version", "build_id", "profile", "status", "code", "message"],
            "properties": {
                "schema_version": {"type": "string"},
                "build_id": {"type": ["string", "null"]},
                "profile": {"type": ["string", "null"]},
                "status": {"const": "error"},
                "code": {"type": "string"},
                "message": {"type": "string"},
            },
        },
        "truncated": {"type": "boolean"},
    },
}
if "$defs" in _ENTRY_DETAIL_DATA_SCHEMA:
    _ENTRY_DETAIL_RESOURCE_SCHEMA["$defs"] = _ENTRY_DETAIL_DATA_SCHEMA["$defs"]


def _resource_json(payload: Mapping[str, Any]) -> str:
    """Serialize a resource payload with stable ordering and UTF-8 bytes."""

    return json.dumps(
        payload,
        ensure_ascii=False,
        sort_keys=True,
        separators=(",", ":"),
        allow_nan=False,
    )


def _resource_error_result(
    facade: Any,
    *,
    error: KnowledgeFacadeError,
) -> str:
    safe_error = FacadeErrorPayload.model_validate(_safe_project(error.as_payload()))
    payload = _base_payload(
        facade,
        schema_version=MCP_ENTRY_DETAIL_RESOURCE_SCHEMA_VERSION,
        status="error",
        summary=error.message,
        data=None,
        error=safe_error,
    )
    return _resource_json(
        _limit_payload(
            payload,
            facade,
            schema_version=MCP_ENTRY_DETAIL_RESOURCE_SCHEMA_VERSION,
        )
    )


def _read_entry_resource(binding: _FacadeBinding, entity_id: str) -> str:
    """Project one entry through the same facade used by the tool."""

    try:
        with binding.read("get_entry_detail") as facade:
            request = EntryDetailRequest(entity_id=entity_id)
            value = _unwrap(_legacy_entry_lookup(facade, request))
            data = _safe_project(value)
            if not isinstance(data, dict):
                raise TypeError("facade response must serialize to an object")
            payload = _base_payload(
                facade, schema_version=MCP_ENTRY_DETAIL_RESOURCE_SCHEMA_VERSION,
                status="ok", summary="entry detail resource", data=data, error=None,
            )
            return _resource_json(_limit_payload(payload, facade, schema_version=MCP_ENTRY_DETAIL_RESOURCE_SCHEMA_VERSION))
    except KnowledgeFacadeError as exc:
        return _resource_error_result(binding.facade, error=exc)
    except Exception:
        facade = binding.facade
        return _resource_error_result(
            facade,
            error=KnowledgeFacadeError(
                FacadeErrorCode.INTERNAL_ERROR,
                build_id=_safe_identity(facade, "build_id"),
                profile=_safe_identity(facade, "profile"),
            ),
        )


def _legacy_entry_lookup(facade: Any, request: Any) -> Any:
    """Use the typed detail projection, with a legacy fake-facade fallback.

    Small P4 compatibility doubles may only implement ``get_entry`` or
    ``get_legacy_entity``.  A real ``KnowledgeFacade`` always has
    ``get_entry_detail`` and therefore never takes the legacy branch.
    """

    typed = getattr(facade, "get_entry_detail", None)
    if callable(typed):
        return typed(request)
    legacy = getattr(facade, "get_entry", None)
    if callable(legacy):
        entity_id = getattr(request, "entity_id", None)
        return legacy(entity_id if entity_id is not None else request)
    legacy = getattr(facade, "get_legacy_entity", None)
    if callable(legacy):
        entity_id = getattr(request, "entity_id", None)
        return legacy(entity_id if entity_id is not None else request)
    return facade.get_entry_detail(request)


class _McpHttp:
    """Check the host's read policy at dispatch and while sending an SDK response."""

    def __init__(self, server: MCPServer, transport: Any) -> None:
        self.server = server
        self.transport = transport

    def allows(self, request: Request) -> bool:
        return self._access(request) is not None

    def _access(self, request: Request, initial: ReadAccess | None = None) -> ReadAccess | None:
        from .public_read import ReadAccess

        state = request.app.state
        dataset = getattr(state, "dataset_binding", None)
        # Dataset hosts register the transport. A stand-alone host can mount it directly.
        mounted = getattr(state, "mcp_http_app", None if dataset is not None else self)
        if (not getattr(state, "mcp_http_enabled", False)
                or getattr(state, "mcp_server", None) is not self.server
                or mounted is not self):
            return None
        # ReadAccess also checks the catalog for children and published roots.
        if (dataset is not None and dataset.root is request.app and dataset.publication is None
                and dataset.catalog is not None and not dataset.catalog_available()):
            return None
        try:
            if initial is None:
                initial = ReadAccess.capture(request)
            else:
                initial.require_current(request)
        except HTTPException:
            return None
        if not initial.public:
            return initial
        binding = getattr(self.server, "_elden_rag_facade_binding", None)
        if isinstance(binding, _FacadeBinding) and binding.facade is state.knowledge_facade and initial.released:
            return initial
        return None

    async def __call__(self, scope: dict[str, Any], receive: Any, send: Any) -> None:
        # The SDK's inner Starlette application replaces scope["app"].
        request = Request(dict(scope)) if scope["type"] == "http" and "app" in scope else None
        access = self._access(request) if request is not None else None
        denied = Response(status_code=404, headers={"Cache-Control": "private, no-store"})
        if request is not None and access is None:
            await denied(scope, receive, send)
            return
        binding = getattr(self.server, "_elden_rag_facade_binding", None)
        facade = getattr(binding, "facade", None)
        pending = None
        started = stopped = False

        async def private_send(message: dict[str, Any]) -> None:
            nonlocal pending, started, stopped
            if stopped:
                return
            if request is not None and (
                getattr(self.server, "_elden_rag_facade_binding", None) is not binding
                or getattr(binding, "facade", None) is not facade
                or self._access(request, access) is None
            ):
                stopped = True
                if started:
                    # Already committed SSE headers cannot be replaced with a 404.
                    await send({"type": "http.response.body", "body": b"", "more_body": False})
                else:
                    await denied(scope, receive, send)
                return
            if message["type"] == "http.response.start":
                headers = MutableHeaders(scope=message)
                headers["Cache-Control"] = "private, no-store, no-transform"
                if request is not None and not headers.get("content-type", "").startswith("text/event-stream"):
                    # Hold only the headers until the first body, never buffer a stream.
                    pending = message
                    return
                started = True
            elif pending is not None:
                if message.get("more_body"):
                    del MutableHeaders(scope=pending)["content-length"]
                await send(pending)
                pending = None
                started = True
            await send(message)

        await self.transport(scope, receive, private_send)


def create_mcp_http_app(
    server: MCPServer,
    *,
    host: str = "127.0.0.1",
    json_response: bool = False,
    stateless_http: bool = False,
    session_idle_timeout: float | None = 1800,
    max_sessions: int | None = 10000,
) -> Any:
    """Create a mount-ready Streamable HTTP app for ``/mcp``.

    The wrapped Starlette application deliberately uses ``/`` as its inner
    route.  A FastAPI host mounts it at :data:`MCP_HTTP_PATH`; using the SDK's
    default inner ``/mcp`` would otherwise produce an accidental
    ``/mcp/mcp`` endpoint.  Calling this function creates the server's session
    manager; the host must enter ``server.session_manager.run()`` in its
    lifespan before serving requests.
    """

    if server is None:
        raise TypeError("create_mcp_http_app requires an MCPServer")
    transport = server.streamable_http_app(
        streamable_http_path="/",
        json_response=json_response,
        stateless_http=stateless_http,
        session_idle_timeout=session_idle_timeout,
        max_sessions=max_sessions,
        host=host,
    )
    return _McpHttp(server, transport)


def run_mcp_stdio(server: MCPServer) -> None:
    """Run one MCP server over stdio; SDK logs remain on stderr."""

    if server is None:
        raise TypeError("run_mcp_stdio requires an MCPServer")
    server.run("stdio")


def _error_result(
    facade: Any,
    *,
    error: KnowledgeFacadeError,
) -> McpToolResult:
    safe_error = FacadeErrorPayload.model_validate(_safe_project(error.as_payload()))
    payload = _base_payload(
        facade,
        status="error",
        summary=error.message,
        data=None,
        error=safe_error,
    )
    validated = McpToolResponse.model_validate(_limit_payload(payload, facade))
    return CallToolResult(
        content=[TextContent(type="text", text=validated.summary)],
        structured_content=validated.model_dump(mode="json"),
        is_error=True,
    )


def _unwrap(value: Any) -> Any:
    if not isinstance(value, FacadeResult):
        return value
    if not value.ok:
        assert value.error is not None
        raise KnowledgeFacadeError(
            value.error.code, value.error.message,
            build_id=value.error.build_id, profile=value.error.profile,
        )
    return value.value


def _run(
    binding: _FacadeBinding,
    *,
    tool_name: str,
    operation: Callable[[Any], Any],
) -> McpToolResult:
    try:
        with binding.read(tool_name) as facade:
            return _result(facade, tool_name=tool_name, value=_unwrap(operation(facade)))
    except KnowledgeFacadeError as exc:
        return _error_result(binding.facade, error=exc)
    except Exception:
        facade = binding.facade
        # The SDK turns uncaught exceptions into a tool error and logs a
        # traceback.  Keep the adapter boundary deterministic and silent so
        # internal implementation details cannot reach MCP clients or logs.
        return _error_result(
            facade,
            error=KnowledgeFacadeError(
                FacadeErrorCode.INTERNAL_ERROR,
                build_id=_safe_identity(facade, "build_id"),
                profile=_safe_identity(facade, "profile"),
            ),
        )


def create_mcp_server(
    facade: KnowledgeFacade,
    *,
    name: str = MCP_SERVER_NAME,
    version: str = MCP_SERVER_VERSION,
) -> MCPServer:
    """Create the read-only P4 tools plus the P5 graph/crafting tools."""

    if facade is None:
        raise TypeError("create_mcp_server requires a KnowledgeFacade")
    binding = _FacadeBinding(facade)
    server = MCPServer(
        name=name,
        version=version,
        description=(
            "Read-only Elden Ring knowledge search, entry access and "
            "versioned detail resources."
        ),
        debug=False,
        log_level="CRITICAL",
    )
    annotations = ToolAnnotations(read_only_hint=True, open_world_hint=False)

    @server.tool(
        description="Search the knowledge index with the shared search request.",
        annotations=annotations,
        structured_output=True,
    )
    def search_knowledge(request: SearchKnowledgeRequest) -> McpToolResult:
        return _run(
            binding,
            tool_name="search_knowledge",
            operation=lambda facade: facade.search_knowledge(request),
        )

    @server.tool(
        description="Answer a question using the shared evidence-first answer runtime.",
        annotations=annotations,
        structured_output=True,
    )
    def answer_question(request: McpAnswerRequest) -> McpToolResult:
        return _run(
            binding,
            tool_name="answer_question",
            operation=lambda facade: facade.answer_question(
                request.to_domain(),
                timeout_seconds=request.timeout_seconds,
            ),
        )

    @server.tool(
        description="Read one entry through the strict entry-detail contract.",
        annotations=annotations,
        structured_output=True,
    )
    def get_entry_detail(request: EntryDetailRequest) -> McpToolResult:
        return _run(
            binding,
            tool_name="get_entry_detail",
            operation=lambda facade: _legacy_entry_lookup(facade, request),
        )

    @server.tool(
        description="Return the current read-only service status and build identity.",
        annotations=annotations,
        structured_output=True,
    )
    def get_service_status(
        request: ServiceStatusRequest | None = None,
    ) -> McpToolResult:
        return _run(
            binding,
            tool_name="get_service_status",
            operation=lambda facade: (facade.get_service_status(request) if request is not None
                                      else facade.get_service_status()),
        )

    @server.tool(
        description="Return a bounded reviewed relationship graph for one entry.",
        annotations=annotations,
        structured_output=True,
    )
    def get_entry_graph(request: RelationGraphRequest) -> McpToolResult:
        return _run(
            binding,
            tool_name="get_entry_graph",
            operation=lambda facade: facade.get_entry_graph(request),
        )

    @server.tool(
        description="Return bounded product/material crafting links for one entry.",
        annotations=annotations,
        structured_output=True,
    )
    def get_crafting_links(request: CraftingRequest) -> McpToolResult:
        return _run(
            binding,
            tool_name="get_crafting_links",
            operation=lambda facade: facade.get_crafting_links(request),
        )

    @server.resource(
        MCP_ENTRY_RESOURCE_URI_TEMPLATE,
        name="entry-detail",
        description="Read one entry through the shared versioned detail projection.",
        mime_type=MCP_RESOURCE_MIME_TYPE,
    )
    def entry_detail_resource(entity_id: str) -> str:
        return _read_entry_resource(binding, entity_id)

    @server.resource(
        MCP_ENTRY_DETAIL_SCHEMA_URI,
        name="entry-detail-schema",
        description="JSON Schema for the entry detail resource envelope.",
        mime_type=MCP_SCHEMA_RESOURCE_MIME_TYPE,
    )
    def entry_detail_schema() -> str:
        return _resource_json(_ENTRY_DETAIL_RESOURCE_SCHEMA)

    # The binding is deliberately an implementation detail.  It permits the
    # public demo to swap its deterministic answer runtime while keeping the
    # already-mounted HTTP transport and its session manager intact.
    setattr(server, "_elden_rag_facade_binding", binding)
    return server


def update_mcp_server_facade(server: MCPServer, facade: KnowledgeFacade) -> MCPServer:
    """Update the facade observed by an existing server without rebuilding it."""

    if server is None or facade is None:
        raise TypeError("update_mcp_server_facade requires a server and facade")
    binding = getattr(server, "_elden_rag_facade_binding", None)
    if not isinstance(binding, _FacadeBinding):
        raise TypeError("server was not created by create_mcp_server")
    binding.facade = facade
    return server


# Explicit aliases keep startup code discoverable without making transports
# call each other or duplicating business logic.
build_mcp_server = create_mcp_server
create_server = create_mcp_server
build_mcp_http_app = create_mcp_http_app
create_streamable_http_app = create_mcp_http_app


__all__ = [
    "MCP_ENTRY_DETAIL_RESOURCE_SCHEMA_VERSION",
    "MCP_ENTRY_DETAIL_RESOURCE_URI_TEMPLATE",
    "MCP_ENTRY_DETAIL_SCHEMA_URI",
    "MCP_ENTRY_RESOURCE_URI_TEMPLATE",
    "MCP_HTTP_PATH",
    "MCP_OUTPUT_LIMIT_BYTES",
    "MCP_OUTPUT_MAX_BYTES",
    "MCP_RESOURCE_MIME_TYPE",
    "MCP_SCHEMA_RESOURCE_MIME_TYPE",
    "MCP_SERVER_NAME",
    "MCP_SERVER_VERSION",
    "MCP_TOOL_SCHEMA_VERSION",
    "McpAnswerRequest",
    "McpToolResponse",
    "McpToolResult",
    "build_mcp_server",
    "build_mcp_http_app",
    "create_mcp_server",
    "create_mcp_http_app",
    "create_server",
    "create_streamable_http_app",
    "run_mcp_stdio",
    "update_mcp_server_facade",
]
