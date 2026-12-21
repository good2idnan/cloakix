"""Loopback playground, with local assets and no storage or external proxy."""

from __future__ import annotations

from collections.abc import Awaitable, Callable
from pathlib import Path

from fastapi import FastAPI, Request, Response
from fastapi.concurrency import run_in_threadpool
from fastapi.responses import FileResponse, JSONResponse
from fastapi.staticfiles import StaticFiles
from pydantic import Field
from starlette.middleware.trustedhost import TrustedHostMiddleware

from cloakix.api.gateway import _body
from cloakix.documents import DocumentError
from cloakix.gateway import GatewayError

from .detection import Engine, Session, Settings
from .documents import register

_ASSETS = Path(__file__).parent / "static"


class Sample(Settings):
    text: str = Field(min_length=1, max_length=20_000)


def _mask(engine: Engine, sample: Sample) -> dict[str, object]:
    session = Session(engine.policy(sample), sample)
    try:
        masked = session.apply(sample.text)
    except DocumentError as error:
        if str(error) == "policy_blocked":
            raise GatewayError("blocked", 403) from None
        raise GatewayError("unavailable", 503) from None
    return {"masked_text": masked, **session.summary()}


def create_app() -> FastAPI:
    app = FastAPI(openapi_url=None, redirect_slashes=False)
    app.add_middleware(TrustedHostMiddleware, allowed_hosts=["127.0.0.1", "localhost"])
    engine = Engine()

    @app.get("/api/detection")
    def detection() -> dict[str, object]:
        return engine.status()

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
            return JSONResponse(await run_in_threadpool(_mask, engine, body))
        except GatewayError as exc:
            return JSONResponse(
                {"error": exc.code if exc.status in (403, 503) else "invalid_request"},
                status_code=exc.status,
            )
        except Exception:
            return JSONResponse({"error": "unavailable"}, status_code=503)

    register(app, engine)
    app.mount("/static", StaticFiles(directory=_ASSETS))
    return app
