from contextlib import asynccontextmanager
import logging
from pathlib import Path
import time
import uuid

from fastapi import FastAPI, Request
from fastapi.middleware.cors import CORSMiddleware
from fastapi.responses import FileResponse, JSONResponse
from fastapi.staticfiles import StaticFiles

from app.api.auth import router as auth_router
from app.api.routes import router
from app.api.admin import router as admin_router
from app.core.config import settings, DEFAULT_LOCAL_CORS_ORIGINS
from app.core.logging import setup_logging
from app.core.rate_limit import is_rate_limit_exempt, resolve_rate_limit_subject
from app.core.redis import check_rate_limit, close_redis
from app.db.session import engine

setup_logging()
logger = logging.getLogger(__name__)

STATIC_DIR = Path(__file__).resolve().parent / "static"
STATIC_ASSETS_DIR = STATIC_DIR / "static"
INDEX_HTML_PATH = STATIC_DIR / "index.html"

# Prevent caching of index.html so browsers always receive the latest SPA updates
HTML_CACHE_HEADERS = {
    "Cache-Control": "no-cache, no-store, must-revalidate",
    "Pragma": "no-cache",
    "Expires": "0",
}


@asynccontextmanager
async def lifespan(app: FastAPI):
    """Manage application startup and clean resource teardown."""
    settings.get_jwt_secret_key()
    logger.info("arXiv-GPT API starting up (environment=%s)", "render" if settings.RENDER else "local")
    yield
    logger.info("arXiv-GPT API shutting down; disposing database and redis pools")
    engine.dispose()
    await close_redis()


app = FastAPI(
    title="arXiv-GPT",
    description="Distributed Production AI Research Assistant API",
    version="2.1",
    lifespan=lifespan,
    docs_url=None if settings.RENDER else "/docs",
    redoc_url=None if settings.RENDER else "/redoc",
    openapi_url=None if settings.RENDER else "/openapi.json",
)


def _is_docs_path(path: str) -> bool:
    return (
        path == "/docs"
        or path.startswith("/docs/")
        or path == "/redoc"
        or path.startswith("/redoc/")
        or path == "/openapi.json"
    )


# Registered first -> innermost middleware; CORS and observability wrap 429 responses too
@app.middleware("http")
async def rate_limiting_middleware(request: Request, call_next):
    """
    Distributed Sliding-Window Rate Limiting Middleware.
    Enforces per-user / per-IP request budgets and injects standard rate-limit headers.
    """
    path = request.url.path
    if not settings.ENABLE_RATE_LIMITER:
        return await call_next(request)

    if is_rate_limit_exempt(request) or request.method == "OPTIONS" or path in ("/health", "/favicon.ico") or path.startswith("/static"):
        return await call_next(request)

    is_authenticated, subject_id = resolve_rate_limit_subject(request)
    if is_authenticated:
        identifier = f"user:{subject_id}"
        limit = settings.RATE_LIMIT_AUTH_PER_MINUTE
    else:
        identifier = f"ip:{subject_id}"
        limit = settings.RATE_LIMIT_ANON_PER_MINUTE

    allowed, remaining, retry_after = await check_rate_limit(identifier, limit=limit, window_seconds=60)
    if not allowed:
        return JSONResponse(
            status_code=429,
            content={"detail": "Too many requests. Please slow down."},
            headers={
                "Retry-After": str(retry_after),
                "X-RateLimit-Limit": str(limit),
                "X-RateLimit-Remaining": "0",
            },
        )

    response = await call_next(request)
    # Preserve endpoint-specific rate limit headers (e.g. guest 3/min, user 8/min on AI routes)
    if "x-ratelimit-limit" not in {k.lower() for k in response.headers.keys()} and response.status_code != 429:
        response.headers["X-RateLimit-Limit"] = str(limit)
        response.headers["X-RateLimit-Remaining"] = str(remaining)
    return response


@app.middleware("http")
async def add_request_observability(request: Request, call_next):
    """Attach a unique request ID and execution latency header to every response."""
    request_id = request.headers.get("X-Request-ID") or uuid.uuid4().hex[:12]
    start = time.perf_counter()
    response = await call_next(request)
    elapsed_ms = (time.perf_counter() - start) * 1000
    response.headers["X-Request-ID"] = request_id
    response.headers["X-Process-Time"] = f"{elapsed_ms:.2f}ms"
    return response


@app.middleware("http")
async def add_security_headers(request: Request, call_next):
    """Gate API schema docs in Render production and attach standard HTTP security headers."""
    if settings.RENDER and _is_docs_path(request.url.path):
        response = JSONResponse(status_code=404, content={"detail": "Not Found"})
    else:
        response = await call_next(request)

    response.headers.setdefault("X-Content-Type-Options", "nosniff")
    response.headers.setdefault("X-Frame-Options", "DENY")
    response.headers.setdefault("Referrer-Policy", "strict-origin-when-cross-origin")
    response.headers.setdefault(
        "Permissions-Policy",
        "camera=(), microphone=(), geolocation=(), payment=(), usb=()",
    )
    if settings.RENDER:
        response.headers.setdefault(
            "Strict-Transport-Security",
            "max-age=31536000; includeSubDomains",
        )
    return response


# Registered last -> outermost middleware so 429/500 responses receive CORS headers
_effective_cors_origins = list(settings.CORS_ORIGINS)
if not settings.RENDER:
    for _local_origin in DEFAULT_LOCAL_CORS_ORIGINS:
        if _local_origin not in _effective_cors_origins:
            _effective_cors_origins.append(_local_origin)

app.add_middleware(
    CORSMiddleware,
    allow_origins=_effective_cors_origins,
    allow_credentials=False,
    allow_methods=["GET", "POST", "PATCH", "DELETE", "OPTIONS"],
    allow_headers=["Authorization", "Content-Type", "X-Request-ID"],
    expose_headers=[
        "Retry-After",
        "X-RateLimit-Limit",
        "X-RateLimit-Remaining",
        "X-Process-Time",
        "X-Request-ID",
    ],
)


@app.exception_handler(Exception)
async def global_exception_handler(request: Request, exc: Exception):
    """Catch unhandled server exceptions cleanly without leaking internal traces."""
    logger.exception("Unhandled exception on %s %s: %s", request.method, request.url.path, exc)
    return JSONResponse(
        status_code=500,
        content={"detail": "An unexpected internal server error occurred."},
    )


# API routers registered before static/SPA catch-all
app.include_router(auth_router)
app.include_router(router)
app.include_router(admin_router)


# Mount compiled React static assets when present (Docker production or local build)
if STATIC_ASSETS_DIR.is_dir():
    app.mount(
        "/static",
        StaticFiles(directory=str(STATIC_ASSETS_DIR)),
        name="static",
    )


def _serve_index_or_api_status():
    if INDEX_HTML_PATH.is_file():
        return FileResponse(str(INDEX_HTML_PATH), headers=HTML_CACHE_HEADERS)
    payload = {
        "service": "arXiv-GPT API",
        "version": "2.1",
        "status": "operational",
    }
    if not settings.RENDER:
        payload["docs"] = "/docs"
    return JSONResponse(payload)


@app.api_route("/health", methods=["GET", "HEAD"])
def health_check():
    """Liveness probe used by Render health checks and container orchestrators."""
    return {"status": "ok"}


@app.api_route("/", methods=["GET", "HEAD"])
def serve_root():
    """Serves the compiled React SPA index.html or API status metadata."""
    return _serve_index_or_api_status()


@app.get("/{full_path:path}")
def serve_spa_catchall(full_path: str):
    """
    Fallback router for Single-Page Application (SPA) client-side HTML5 history routing.
    Preserves direct deep-links (e.g. /login, /register, /settings) upon page refresh.
    """
    # Serve SPA entry for client-side OAuth callback before blocking backend /auth/* routes
    if full_path == "auth/google/callback":
        return _serve_index_or_api_status()

    # Prevent intercepting API or docs routes
    if (
        full_path.startswith("auth/")
        or full_path.startswith("api/")
        or full_path.startswith("docs")
        or full_path.startswith("redoc")
        or full_path.startswith("openapi.json")
    ):
        return JSONResponse(status_code=404, content={"detail": "Not Found"})
    return _serve_index_or_api_status()
