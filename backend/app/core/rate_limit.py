"""
Endpoint-Specific Sliding-Window Rate Limiting Dependency.

Provides fine-grained, tiered throttling for compute-expensive operations
(e.g., LLM inference, multi-agent workflows, comparative synthesis)
distinct from global network DDoS limits.
"""
from typing import Callable
from fastapi import HTTPException, Request, status
from app.core.config import settings
from app.core.redis import check_rate_limit
from app.core.security import decode_access_token


def get_client_ip(request: Request) -> str:
    """Extracts client IP cleanly across reverse proxies (e.g. Render) and direct clients."""
    forwarded = request.headers.get("X-Forwarded-For")
    if forwarded:
        hops = [h.strip() for h in forwarded.split(",") if h.strip()]
        if hops:
            trusted_hops = max(1, settings.TRUSTED_PROXY_HOPS)
            return hops[-min(trusted_hops, len(hops))][:64]
    return request.client.host if request.client else "unknown"


def is_rate_limit_exempt(request: Request) -> bool:
    """Skips internal Starlette/FastAPI TestClient unless explicitly enforced in tests."""
    return bool(
        request.client
        and request.client.host == "testclient"
        and not request.headers.get("X-Test-Enforce-Rate-Limit")
    )


def resolve_rate_limit_subject(request: Request) -> tuple[bool, str]:
    """Identify caller via cryptographically verified access JWT, else fall back to client IP."""
    auth_header = request.headers.get("Authorization")
    if auth_header and auth_header.startswith("Bearer "):
        raw_token = auth_header.split("Bearer ", 1)[1].strip()
        if raw_token:
            try:
                payload = decode_access_token(raw_token)
                sub = str(payload.get("sub") or "").strip()
                if sub:
                    return True, sub
            except Exception:
                pass
    return False, get_client_ip(request)


def rate_limit(
    guest_limit: int = 3,
    user_limit: int = 8,
    window_seconds: int = 60,
    detail_prefix: str = "Too many AI requests",
) -> Callable:
    """
    Returns a FastAPI dependency that enforces endpoint-specific sliding-window limits.

    Parameters:
      guest_limit: Maximum requests per window for anonymous IP-based clients.
      user_limit: Maximum requests per window for authenticated Bearer-token clients.
      window_seconds: Rolling window duration in seconds (default 60).
    """
    async def dependency(request: Request) -> None:
        if not settings.ENABLE_RATE_LIMITER:
            return

        if is_rate_limit_exempt(request):
            return

        is_authenticated, subject_id = resolve_rate_limit_subject(request)
        if is_authenticated:
            identifier = f"endpoint:{request.url.path}:user:{subject_id}"
            limit = user_limit
        else:
            identifier = f"endpoint:{request.url.path}:ip:{subject_id}"
            limit = guest_limit

        allowed, remaining, retry_after = await check_rate_limit(
            identifier=identifier,
            limit=limit,
            window_seconds=window_seconds,
        )

        if not allowed:
            raise HTTPException(
                status_code=status.HTTP_429_TOO_MANY_REQUESTS,
                detail=f"{detail_prefix}. Please wait {retry_after}s before trying again.",
                headers={
                    "Retry-After": str(retry_after),
                    "X-RateLimit-Limit": str(limit),
                    "X-RateLimit-Remaining": "0",
                },
            )

    return dependency
