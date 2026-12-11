"""The API application: routers under /api/v1, middleware, error answers.

Synchronous on purpose (README, "Synchronous API"): every handler is a plain def, run by FastAPI in
its thread pool (40 threads); one process serves about ten users with room to spare.

Every answer gets the security headers below and an X-Request-ID; errors are {"error": "<code>"}
(the UI turns codes into Hungarian), never a stack trace, never the input echoed back (a refused
login body would otherwise come back with its password). The log line of a request has its method,
route template, status and duration, never the query string (searches can be names).
"""
from __future__ import annotations

import logging
import time
import uuid
from contextlib import asynccontextmanager

from fastapi import FastAPI, Request
from fastapi.exceptions import RequestValidationError
from fastapi.responses import JSONResponse
from starlette.exceptions import HTTPException as StarletteHTTPException

from api.auth import RateLimiter
from api.config import Settings
from api.db import Pools
from api.routes import auth, customers, invoices, items, meta

# ── Config ──────────────────────────────────────────────────────────────
TITLE = "BI platform – vevői lekérdező API"
VERSION = "1"
PREFIX = "/api/v1"
DOC_PATHS = ("/docs", "/redoc", "/openapi.json")     # only with API_DEV=true
SECURITY_HEADERS = {
    "Cache-Control": "no-store",                     # personal data stays out of browser and proxy caches
    "X-Content-Type-Options": "nosniff",
    "Referrer-Policy": "no-referrer",
    "X-Frame-Options": "DENY",
    "Content-Security-Policy": "default-src 'none'; frame-ancestors 'none'",   # JSON needs nothing
}
STATUS_CODES = {404: "not_found", 405: "method_not_allowed"}   # Starlette's own errors as codes
# ────────────────────────────────────────────────────────────────────────

log = logging.getLogger("api")


@asynccontextmanager
async def lifespan(app: FastAPI):
    """The connection pools live from start to stop (a closed pool cannot be opened again)."""
    app.state.pools = Pools(app.state.settings)
    app.state.pools.open()
    yield
    app.state.pools.close()


def create_app(settings: Settings | None = None) -> FastAPI:
    settings = settings or Settings.from_env()
    docs = settings.dev
    app = FastAPI(title=TITLE, version=VERSION, lifespan=lifespan,
                  docs_url="/docs" if docs else None, redoc_url="/redoc" if docs else None,
                  openapi_url="/openapi.json" if docs else None)
    app.state.settings = settings
    app.state.limiter = RateLimiter(settings.rate_limit)
    for module in (auth, customers, invoices, items, meta):
        app.include_router(module.router, prefix=PREFIX)

    @app.middleware("http")
    async def frame(request: Request, call_next):
        request.state.request_id = uuid.uuid4().hex
        started = time.perf_counter()
        try:
            response = await call_next(request)
        except Exception:                       # noqa: BLE001  (logged with its id; the client gets the id only)
            log.exception("unhandled error, request id %s", request.state.request_id)
            response = JSONResponse({"error": "internal_error", "request_id": request.state.request_id}, 500)
        for name, value in SECURITY_HEADERS.items():
            if not (docs and request.url.path in DOC_PATHS and name == "Content-Security-Policy"):
                response.headers[name] = value
        response.headers["X-Request-ID"] = request.state.request_id
        route = request.scope.get("route")
        log.info("%s %s %s %.1fms id=%s", request.method, getattr(route, "path", "-"), response.status_code,
                 (time.perf_counter() - started) * 1000, request.state.request_id)
        return response

    @app.exception_handler(StarletteHTTPException)
    async def http_error(request: Request, exc: StarletteHTTPException):
        code = exc.detail if isinstance(exc.detail, str) and exc.detail.replace("_", "").isalpha() \
            and exc.detail.islower() else STATUS_CODES.get(exc.status_code, "error")
        return JSONResponse({"error": code}, exc.status_code, headers=getattr(exc, "headers", None))

    @app.exception_handler(RequestValidationError)
    async def invalid_request(request: Request, exc: RequestValidationError):
        fields = sorted({".".join(str(p) for p in e.get("loc", ()) if p != "body") for e in exc.errors()})
        return JSONResponse({"error": "invalid_request", "fields": fields}, 422)

    return app
