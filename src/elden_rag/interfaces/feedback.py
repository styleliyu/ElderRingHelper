"""Bounded anonymous feedback transport. No public read or review routes."""

import ipaddress
import json
import re
from typing import Callable
from urllib.parse import urlsplit

from fastapi import APIRouter, FastAPI, Request
from fastapi.responses import JSONResponse
from pydantic import BaseModel, ValidationError
from starlette.concurrency import run_in_threadpool

from elden_rag.config import FeedbackConfig
from elden_rag.domain.entry_feedback import EntryFeedback, SiteFeedback
from elden_rag.storage.feedback_repository import FeedbackError, FeedbackRepository

from .reader_locks import bind_reader


class FeedbackReceipt(BaseModel):
    receipt_id: str
    status: str = "submitted"


def _origin(value: str) -> str:
    parsed = urlsplit(value)
    if parsed.scheme not in {"http", "https"} or not parsed.hostname or parsed.username or parsed.password:
        return ""
    port = parsed.port
    host = parsed.hostname.lower()
    if ":" in host:
        host = f"[{host}]"
    return f"{parsed.scheme.lower()}://{host}" + (f":{port}" if port and port != {"http": 80, "https": 443}[parsed.scheme] else "")


def _client_address(request: Request, config: FeedbackConfig) -> str:
    address = request.client.host if request.client else "unknown"
    networks = [ipaddress.ip_network(value) for value in config.trusted_proxies]

    def trusted(value: str) -> bool:
        try:
            return any(ipaddress.ip_address(value) in network for network in networks)
        except ValueError:
            return False

    # Walk from the actual peer; discard all spoofable values left of the first
    # untrusted hop. ASGI servers must leave request.client as the socket peer.
    if trusted(address):
        forwarded = request.headers.get("x-forwarded-for", "")
        if len(forwarded) > 2048:
            raise FeedbackError(422, "invalid_proxy_chain")
        for hop in reversed(forwarded.split(",")):
            hop = hop.strip()
            if not hop:
                break
            try:
                hop = str(ipaddress.ip_address(hop))
            except ValueError:
                raise FeedbackError(422, "invalid_proxy_chain") from None
            address = hop
            if not trusted(hop):
                break
    try:
        return str(ipaddress.ip_address(address))
    except ValueError:
        return address


def create_feedback_router(config: FeedbackConfig, repository: FeedbackRepository,
                           validate_entry: Callable[[EntryFeedback], str], *,
                           current_profile: Callable[[], str] | None = None,
                           owner: FastAPI | None = None) -> APIRouter:
    router = APIRouter()
    lookup = bind_reader(owner, repository) if owner is not None else lambda _: repository

    @router.post("/v1/entry-feedback", status_code=201, response_model=FeedbackReceipt,
                 responses={200: {"model": FeedbackReceipt}, **{
                     status: {"description": description} for status, description in (
                         (403, "Same-origin request required"), (404, "Feedback disabled"),
                         (409, "Idempotency conflict or changed build"), (413, "Body exceeds 16 KiB"),
                         (422, "Invalid feedback"), (429, "Anonymous quota exceeded"), (503, "Inbox unavailable"))}},
                 openapi_extra={"requestBody": {"required": True, "content": {"application/json": {
                     "schema": EntryFeedback.model_json_schema()}}}, "parameters": [{
                         "name": "Idempotency-Key", "in": "header", "required": True,
                         "schema": {"type": "string", "pattern": "^[A-Za-z0-9_-]{16,128}$"}}]})
    async def submit(request: Request) -> JSONResponse:
        return await submit_feedback(request, EntryFeedback)

    @router.post("/v1/site-feedback", status_code=201, response_model=FeedbackReceipt,
                 openapi_extra={"requestBody": {"required": True, "content": {"application/json": {
                     "schema": SiteFeedback.model_json_schema()}}}, "parameters": [{
                         "name": "Idempotency-Key", "in": "header", "required": True,
                         "schema": {"type": "string", "pattern": "^[A-Za-z0-9_-]{16,128}$"}}]})
    async def submit_site(request: Request) -> JSONResponse:
        return await submit_feedback(request, SiteFeedback)

    async def submit_feedback(request: Request, model: type[EntryFeedback] | type[SiteFeedback]) -> JSONResponse:
        try:
            if not config.enabled:
                raise FeedbackError(404, "feedback_disabled")
            origin = request.headers.get("origin")
            referer = request.headers.get("referer")
            allowed = {_origin(value) for value in config.allowed_origins}
            try:
                if ((origin is None and referer is None)
                        or (origin is not None and _origin(origin) not in allowed)
                        or (referer is not None and _origin(referer) not in allowed)
                        or (origin and (urlsplit(origin).path or urlsplit(origin).query or urlsplit(origin).fragment))
                        or request.headers.get("sec-fetch-site") == "cross-site"):
                    raise FeedbackError(403, "feedback_same_origin_required")
            except ValueError:
                raise FeedbackError(403, "feedback_same_origin_required") from None
            if request.headers.get("content-type", "").split(";", 1)[0].strip() != "application/json":
                raise FeedbackError(422, "feedback_json_required")
            key = request.headers.get("idempotency-key", "")
            if not re.fullmatch(r"[A-Za-z0-9_-]{16,128}", key):
                raise FeedbackError(422, "invalid_idempotency_key")
            raw = bytearray()
            async for chunk in request.stream():
                if len(raw) + len(chunk) > 16384:
                    raise FeedbackError(413, "feedback_body_too_large")
                raw.extend(chunk)
            try:
                payload = model.model_validate(json.loads(raw))
            except (ValueError, UnicodeError, ValidationError, RecursionError):
                raise FeedbackError(422, "invalid_feedback") from None
            client = _client_address(request, config)
            store = lookup(request)

            def persist() -> tuple[dict[str, str], bool]:
                if current_profile is not None:
                    replay = store.replay(payload, key, current_profile())
                    if replay is not None:
                        return replay, False
                profile = (current_profile() if current_profile is not None else "local-full") if isinstance(payload, SiteFeedback) else validate_entry(payload)
                return store.submit(payload, key, client, profile)

            receipt, created = await run_in_threadpool(persist)
            return JSONResponse(receipt, status_code=201 if created else 200,
                                headers={"Cache-Control": "no-store"})
        except FeedbackError as exc:
            return JSONResponse({"code": exc.code, "message": "反馈未保存，请检查输入或稍后重试。"},
                                status_code=exc.status, headers={"Cache-Control": "no-store", **(
                                    {"Retry-After": "600"} if exc.status == 429 else {})})

    return router
