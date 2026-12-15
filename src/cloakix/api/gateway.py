"""Dedicated, authenticated FastAPI app. Does not expose legacy masking endpoints."""

from __future__ import annotations

import asyncio
import hashlib
import json
import os
import secrets
import time
from collections import deque
from collections.abc import AsyncIterator, Awaitable, Callable, Mapping
from contextlib import asynccontextmanager
from threading import Event
from typing import Literal, TypeVar

from fastapi import FastAPI, Request, Response
from fastapi.concurrency import run_in_threadpool
from fastapi.responses import JSONResponse
from pydantic import BaseModel, ConfigDict, Field

from cloakix.gateway import Access, Gateway, GatewayError, Message, Policy
from cloakix.gateway._wire import parse_object
from cloakix.gateway.service import MAX_MESSAGES, MAX_TEXT
from cloakix.gateway.sessions import ID
from cloakix.masker import Masker


class Strict(BaseModel):
    model_config = ConfigDict(extra="forbid", strict=True)


class ChatMessage(Strict):
    role: Literal["user", "assistant", "system", "tool"]
    content: str = Field(min_length=1, max_length=MAX_TEXT)


class Chat(Strict):
    model: Literal["cloakix-local"] = "cloakix-local"
    messages: list[ChatMessage] = Field(min_length=1, max_length=MAX_MESSAGES)
    stream: bool = False
    restore: bool = False
    preserve_placeholders: bool = False


class Restore(Strict):
    exchange_id: str = Field(pattern="^[0-9a-f]{48}$")
    text: str = Field(min_length=1, max_length=MAX_TEXT)


T = TypeVar("T", bound=BaseModel)


async def _read(request: Request, limit: int) -> bytearray:
    raw = bytearray()
    async for chunk in request.stream():
        if len(raw) + len(chunk) > limit:
            raise GatewayError("payload_limit", 413)
        raw.extend(chunk)
    return raw


async def _body(request: Request, schema: type[T]) -> T:
    types = request.headers.getlist("content-type")
    if (
        len(types) != 1
        or types[0].partition(";")[0].strip().lower() != "application/json"
        or request.headers.getlist("content-encoding") not in ([], ["identity"])
    ):
        raise GatewayError("json_required", 415)
    raw = await _read(request, 262144)
    try:
        return schema.model_validate(parse_object(raw))
    except (ValueError, RecursionError):
        raise GatewayError("invalid_request", 422) from None


def _session(request: Request) -> str:
    ids = request.headers.getlist("x-cloakix-session")
    if len(ids) != 1 or not ID.fullmatch(ids[0]):
        raise GatewayError("invalid_session_or_exchange", 403)
    return ids[0]


def _error(exc: GatewayError) -> JSONResponse:
    return JSONResponse(
        {"error": exc.code}, status_code=exc.status, headers={"Cache-Control": "no-store"}
    )


async def _watch_disconnect(request: Request, cancel: Event) -> None:
    # Start only once the entire request body has been consumed.
    try:
        while (await request.receive())["type"] != "http.disconnect":
            pass
    finally:
        cancel.set()


def create_gateway_app(
    gateway: Gateway,
    keys: Mapping[str, Access],
    *,
    rpm: int = 60,
    audit: Callable[[str, int], None] | None = None,
) -> FastAPI:
    """Keys come from deployment config. One rate window per tenant per process."""
    if not keys or type(rpm) is not int or rpm <= 0:
        raise ValueError("Configure gateway keys and a positive rate limit")
    registry = {}
    windows: dict[str, deque[float]] = {}
    for key, access in keys.items():
        if not isinstance(access, Access) or not (
            32 <= len(key) <= 256
            and key.isascii()
            and key.isprintable()
            and not any(c.isspace() for c in key)
        ):
            raise ValueError("Invalid gateway configuration")
        registry[hashlib.sha256(key.encode()).digest()] = access
        windows[access.tenant] = deque()

    async def sweep() -> None:
        while True:
            await asyncio.sleep(min(30, gateway.sessions.ttl))
            await run_in_threadpool(gateway.sessions.cleanup)

    @asynccontextmanager
    async def lifespan(app: FastAPI) -> AsyncIterator[None]:
        task = None
        try:
            for policy in (gateway.policy, *gateway.tenants.values()):
                await run_in_threadpool(policy.masker.load)
            await run_in_threadpool(gateway.sessions.cleanup)
            task = asyncio.create_task(sweep())
            app.state.worker = task
            yield
        finally:
            if task is not None:
                task.cancel()
                await asyncio.gather(task, return_exceptions=True)
            gateway.sessions.close()

    app = FastAPI(
        title="Cloakix gateway", lifespan=lifespan, openapi_url=None, redirect_slashes=False
    )

    def authorize(request: Request) -> Access:
        headers = request.headers.getlist("authorization")
        if len(headers) != 1 or not headers[0].startswith("Bearer "):
            raise GatewayError("unauthorized", 401)
        digest = hashlib.sha256(headers[0][7:].encode()).digest()
        identity = registry.get(digest)
        if identity is None:
            raise GatewayError("unauthorized", 401)
        queue = windows[identity.tenant]
        now = time.monotonic()
        while queue and queue[0] <= now - 60:
            queue.popleft()
        if len(queue) >= rpm:
            raise GatewayError("rate_limit", 429)
        queue.append(now)
        return identity

    @app.middleware("http")
    async def guard(
        request: Request, call_next: Callable[[Request], Awaitable[Response]]
    ) -> Response:
        operation = "request"
        try:
            if request.scope["path"] != "/ready":
                request.state.access = authorize(request)
            if request.scope["query_string"]:
                raise GatewayError("unsupported_query", 422)
            worker = getattr(request.app.state, "worker", None)
            if worker is None or worker.done():
                raise GatewayError("not_ready", 503)
            response = await call_next(request)
            operation = getattr(request.scope.get("route"), "name", "unknown")
        except GatewayError as exc:
            response = _error(exc)
        except Exception:
            response = _error(GatewayError("gateway_unavailable", 503))
        response.headers["Cache-Control"] = "no-store"
        if audit:
            try:
                audit(operation, response.status_code)
            except Exception:
                return _error(GatewayError("audit_unavailable", 503))
        return response

    @app.get("/ready")
    async def ready() -> dict[str, bool]:
        return {"ready": True}

    @app.post("/v1/sessions", status_code=201)
    async def create_session(request: Request) -> dict[str, str | int]:
        await _read(request, 0)
        sid = await run_in_threadpool(gateway.sessions.create, request.state.access)
        return {"session_id": sid, "expires_in": gateway.sessions.ttl}

    @app.delete("/v1/sessions", status_code=204)
    async def delete_session(request: Request) -> Response:
        await _read(request, 0)
        await run_in_threadpool(gateway.sessions.delete, _session(request), request.state.access)
        return Response(status_code=204)

    @app.post("/v1/restore")
    async def restore(request: Request) -> dict[str, str]:
        body = await _body(request, Restore)
        text = await run_in_threadpool(
            gateway.sessions.restore,
            _session(request),
            request.state.access,
            body.exchange_id,
            body.text,
        )
        return {"text": text}

    @app.post("/v1/chat/completions")
    async def chat(request: Request) -> Response:
        body = await _body(request, Chat)
        sid = _session(request) if "x-cloakix-session" in request.headers else None
        cancel = Event()
        watcher = asyncio.create_task(_watch_disconnect(request, cancel))
        try:
            result = await run_in_threadpool(
                gateway.complete,
                request.state.access,
                [Message(m.role, m.content) for m in body.messages],
                session_id=sid,
                restore=body.restore,
                preserve_placeholders=body.preserve_placeholders,
                cancel=cancel,
            )
        finally:
            cancel.set()
            watcher.cancel()
            await asyncio.gather(watcher, return_exceptions=True)
        meta: dict[str, object] = {"id": "chatcmpl-" + secrets.token_hex(12), "model": body.model}
        if result.exchange_id:
            meta["exchange_id"] = result.exchange_id
        msg = {"role": "assistant", "content": result.text}
        if body.stream:
            # No byte of the response is sent until the entire reply passed the output scan.
            events = []
            for delta, finish in [(msg, None), ({}, "stop")]:
                payload = {
                    **meta,
                    "object": "chat.completion.chunk",
                    "choices": [{"index": 0, "delta": delta, "finish_reason": finish}],
                }
                events.append("data: " + json.dumps(payload) + "\n\n")
            return Response("".join(events) + "data: [DONE]\n\n", media_type="text/event-stream")
        return JSONResponse(
            {
                **meta,
                "object": "chat.completion",
                "choices": [{"index": 0, "message": msg, "finish_reason": "stop"}],
            }
        )

    return app


def from_env() -> FastAPI:
    """Local rules and mock provider only. Explicitly configure any external adapter in code."""
    key = os.environ.get("CLOAKIX_GATEWAY_KEY", "")
    masker = Masker(
        ner=False, languages=["ar", "en", "ur", "hi", "fr", "de", "es"], regions=["gcc", "eg", "pk"]
    )
    return create_gateway_app(Gateway(Policy(masker)), {key: Access("local", "chat", restore=True)})
