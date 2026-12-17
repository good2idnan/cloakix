"""Loopback playground, with local assets and no storage or external proxy."""

from __future__ import annotations

from collections import Counter
from collections.abc import Awaitable, Callable
from pathlib import Path
from typing import Literal

from fastapi import FastAPI, Request, Response
from fastapi.concurrency import run_in_threadpool
from fastapi.responses import FileResponse, JSONResponse
from fastapi.staticfiles import StaticFiles
from pydantic import Field
from starlette.middleware.trustedhost import TrustedHostMiddleware

from cloakix import Masker
from cloakix.api.gateway import Strict, _body
from cloakix.gateway import GatewayError, Policy
from cloakix.operators import Replacer

_ASSETS = Path(__file__).parent / "static"


class Sample(Strict):
    text: str = Field(min_length=1, max_length=20_000)
    operator: Literal["redact", "type", "tag"] = "redact"


def _mask(policy: Policy, sample: Sample) -> dict[str, object]:
    counts: Counter[str] = Counter()
    parts: list[str] = []
    position = 0
    replace = Replacer(sample.operator)
    for match in policy.decisions(sample.text, "input"):
        if match.action == "block":
            raise GatewayError("blocked", 403)
        kind = min(match.types, key=lambda t: policy.masker._ranks.get(t, 999))
        counts[kind] += 1
        parts.append(sample.text[position : match.start])
        parts.append(replace(kind, sample.text[match.start : match.end]))
        position = match.end
    parts.append(sample.text[position:])
    return {"masked_text": "".join(parts), "counts": dict(counts)}


def create_app() -> FastAPI:
    app = FastAPI(openapi_url=None, redirect_slashes=False)
    app.add_middleware(TrustedHostMiddleware, allowed_hosts=["127.0.0.1", "localhost"])
    policy = Policy(
        Masker(
            ner=False,
            languages=["en", "ar", "ur", "hi", "fr", "de", "es"],
            regions=["gcc", "eg", "pk"],
        )
    )

    @app.middleware("http")
    async def local(
        request: Request, call_next: Callable[[Request], Awaitable[Response]]
    ) -> Response:
        origin = request.headers.get("origin")
        if request.scope["query_string"] or (
            origin and origin != "http://" + request.headers.get("host", "")
        ):
            response: Response = Response(status_code=403)
        else:
            response = await call_next(request)
        response.headers["Cache-Control"] = "no-store"
        response.headers["Content-Security-Policy"] = (
            "default-src 'self'; frame-ancestors 'none'; object-src 'none'; base-uri 'none'"
        )
        response.headers["Referrer-Policy"] = "no-referrer"
        response.headers["X-Content-Type-Options"] = "nosniff"
        return response

    @app.get("/")
    async def index() -> FileResponse:
        return FileResponse(_ASSETS / "index.html")

    @app.post("/api/mask")
    async def mask(request: Request) -> JSONResponse:
        try:
            body = await _body(request, Sample)
            return JSONResponse(await run_in_threadpool(_mask, policy, body))
        except GatewayError as exc:
            return JSONResponse(
                {"error": "blocked" if exc.status == 403 else "invalid_request"},
                status_code=exc.status,
            )
        except Exception:
            return JSONResponse({"error": "unavailable"}, status_code=503)

    app.mount("/static", StaticFiles(directory=_ASSETS))
    return app
