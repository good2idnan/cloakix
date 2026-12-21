"""Stateless, loopback-only document processing for the playground."""

from __future__ import annotations

import asyncio
import base64
import sys
from io import BytesIO, TextIOWrapper
from threading import Event
from typing import Any

from fastapi import FastAPI, Request
from fastapi.concurrency import run_in_threadpool
from fastapi.responses import JSONResponse

from cloakix.api.gateway import _read, _watch_disconnect
from cloakix.documents import (
    FORMATS,
    DocumentError,
    _convert,
    _ocr_language,
    _write_text,
)
from cloakix.gateway import GatewayError

from .detection import Engine, Session, Settings

_LIMIT = 16 * 1024 * 1024
_PREVIEW = 12000


class _Output(BytesIO):
    def write(self, data: Any, /) -> int:
        if self.tell() + len(data) > _LIMIT:
            raise DocumentError("document_limit")
        return super().write(data)


def _process(
    data: bytes,
    kind: str,
    engine: Engine,
    settings: Settings,
    ocr: str,
    preserve: bool,
    cancel: Event,
) -> JSONResponse:
    run = Session(engine.policy(settings), settings, cancel)
    run.preserve_formatting = preserve
    original = masked = ""
    truncated = False

    def capture(before: str, after: str) -> None:
        nonlocal original, masked, truncated
        if truncated:
            return
        if original:
            before, after = "\n" + before, "\n" + after
        original += before[: _PREVIEW - len(original)]
        masked += after[: _PREVIEW - len(masked)]
        truncated = max(len(original), len(masked)) >= _PREVIEW

    if kind in {".docx", ".xlsx", ".pdf"}:
        run.preview = capture
        output = _convert(data, kind, run, ocr)
    else:
        destination = _Output()
        with (
            TextIOWrapper(BytesIO(data), encoding="utf8", newline="") as source,
            TextIOWrapper(destination, encoding="utf8", newline="") as target,
        ):
            _write_text(source, target, kind, run)
            target.flush()
            output = destination.getvalue()
        original = data[: 4 * _PREVIEW].decode("utf-8-sig", errors="replace")[:_PREVIEW]
        masked = output[: 4 * _PREVIEW].decode("utf-8-sig", errors="replace")[:_PREVIEW]
        truncated = max(len(original), len(masked)) >= _PREVIEW
    if len(output) > _LIMIT:
        raise DocumentError("document_limit")
    return JSONResponse(
        {
            "original": original,
            "masked": masked,
            "truncated": truncated,
            "replacements": run.result.replacements,
            **run.summary(),
            "content": base64.b64encode(output).decode("ascii"),
        }
    )


def register(app: FastAPI, engine: Engine) -> None:
    slot = asyncio.Lock()

    @app.get("/api/ocr")
    def capabilities() -> dict[str, list[str]]:
        try:
            if sys.version_info >= (3, 11):
                from cloakix.documents.pdf import installed_languages

                return {"languages": installed_languages()}
        except ImportError:
            pass
        return {"languages": []}

    @app.post("/api/document")
    async def document(request: Request) -> JSONResponse:
        headers = request.headers
        if (
            headers.get("origin") != "http://" + headers.get("host", "")
            or headers.get("sec-fetch-site", "same-origin") != "same-origin"
        ):
            return JSONResponse({"error": "invalid_origin"}, status_code=403)
        if (
            headers.getlist("content-type") != ["application/octet-stream"]
            or "content-encoding" in headers
        ):
            return JSONResponse({"error": "invalid_type"}, status_code=415)
        kind = "." + headers.get("x-cloakix-format", "")
        layout = headers.get("x-cloakix-layout", "preserve")
        if kind not in FORMATS or layout not in ("preserve", "simple"):
            return JSONResponse({"error": "unsupported_format"}, status_code=422)
        try:
            settings = Settings.model_validate_json(headers.get("x-cloakix-settings", "{}"))
        except ValueError:
            return JSONResponse({"error": "invalid_settings"}, status_code=422)
        if slot.locked():
            return JSONResponse({"error": "busy"}, status_code=429)
        try:
            ocr = _ocr_language(headers.get("x-cloakix-ocr") or False)
            if ocr and kind != ".pdf":
                raise DocumentError("invalid_ocr")
            async with slot:
                data = await asyncio.wait_for(_read(request, _LIMIT), timeout=30)
                if not data:
                    raise DocumentError("empty_file")
                cancel = Event()
                watcher = asyncio.create_task(_watch_disconnect(request, cancel))
                try:
                    return await run_in_threadpool(
                        _process,
                        bytes(data),
                        kind,
                        engine,
                        settings,
                        ocr,
                        layout == "preserve",
                        cancel,
                    )
                finally:
                    cancel.set()
                    watcher.cancel()
                    await asyncio.gather(watcher, return_exceptions=True)
        except GatewayError as exc:
            return JSONResponse(
                {"error": "document_limit" if exc.status == 413 else "model_unavailable"},
                status_code=exc.status,
            )
        except DocumentError as exc:
            code = str(exc)
            return JSONResponse(
                {"error": code}, status_code=403 if code == "policy_blocked" else 422
            )
        except Exception:
            return JSONResponse({"error": "invalid_document"}, status_code=422)
