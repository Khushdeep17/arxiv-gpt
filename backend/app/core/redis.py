import asyncio
import json
import logging
import math
import time
import uuid
from typing import Any, Dict, Optional, Tuple

import redis.asyncio as aioredis
from app.core.config import settings
from app.core.security import next_timestamp_ns

logger = logging.getLogger(__name__)

# ---------------------------------------------------------------------------
# Global Loop-Aware Client Pool & Fallback Structures
# ---------------------------------------------------------------------------
_loop_clients: Dict[asyncio.AbstractEventLoop, aioredis.Redis] = {}

# In-memory fallbacks when Redis is not configured or temporarily unreachable
_in_memory_cache: Dict[str, Tuple[float, Any]] = {}  # key -> (expiry_timestamp, value)
_in_memory_rate_limits: Dict[str, list[float]] = {}  # key -> list of request timestamps
_in_memory_token_blacklist: Dict[str, float] = {}  # token_hash -> expiry_timestamp
_in_memory_session_revocations: Dict[str, Tuple[float, int]] = {}  # user_id -> (expiry_ts, revoked_ns)
_in_memory_cache_hits: int = 0
_in_memory_cache_misses: int = 0


def _get_current_loop() -> Optional[asyncio.AbstractEventLoop]:
    try:
        return asyncio.get_running_loop()
    except RuntimeError:
        return None


async def get_redis_client() -> Optional[aioredis.Redis]:
    """
    Returns the Redis client for the currently active asyncio event loop.
    Ensures safe operation across test suites, multiple event loops, and worker threads.
    Gracefully returns None if Redis is disabled or unreachable.
    """
    if not settings.REDIS_URL or not settings.REDIS_URL.strip():
        return None

    loop = _get_current_loop()
    if loop is None:
        return None

    # Clean up references to closed loops to prevent memory leaks
    for l in list(_loop_clients.keys()):
        if l.is_closed():
            _loop_clients.pop(l, None)

    client = _loop_clients.get(loop)
    if client is not None:
        return client

    try:
        client = aioredis.from_url(
            settings.REDIS_URL.strip(),
            decode_responses=True,
            socket_timeout=3.0,
            socket_connect_timeout=3.0,
            retry_on_timeout=True,
        )
        await client.ping()
        _loop_clients[loop] = client
        logger.info("Successfully connected to Redis at %s", settings.REDIS_URL.split("@")[-1])
        return client
    except Exception as exc:
        logger.warning("Redis connection failed (%s); degrading to in-memory fallback.", exc)
        return None


async def close_redis() -> None:
    """Closes Redis connections during application shutdown or test teardown."""
    loop = _get_current_loop()
    if loop is not None and loop in _loop_clients:
        client = _loop_clients.pop(loop, None)
        if client is not None:
            try:
                await client.close()
                logger.info("Redis client for active loop closed cleanly.")
            except Exception as exc:
                logger.warning("Error closing Redis client: %s", exc)
    else:
        for l, client in list(_loop_clients.items()):
            if not l.is_closed():
                try:
                    await client.close()
                except Exception:
                    pass
        _loop_clients.clear()


# ---------------------------------------------------------------------------
# Multi-Tier Distributed Caching
# ---------------------------------------------------------------------------
async def cache_get(key: str) -> Optional[Any]:
    """Fetches a value from Redis or in-memory fallback."""
    client = await get_redis_client()
    if client is not None:
        try:
            val = await client.get(key)
            if val is not None:
                return json.loads(val)
            return None
        except Exception as exc:
            logger.warning("Redis cache_get failed for '%s': %s", key, exc)

    # In-memory fallback
    global _in_memory_cache_hits, _in_memory_cache_misses
    now = time.time()
    cached = _in_memory_cache.get(key)
    if cached is not None:
        expires_at, data = cached
        if now < expires_at:
            _in_memory_cache_hits += 1
            return data
        _in_memory_cache.pop(key, None)
    _in_memory_cache_misses += 1
    return None


async def cache_set(key: str, value: Any, ttl_seconds: int = 3600) -> None:
    """Saves a JSON-serializable value to Redis or in-memory fallback."""
    serialized = json.dumps(value)
    client = await get_redis_client()
    if client is not None:
        try:
            await client.set(key, serialized, ex=ttl_seconds)
            return
        except Exception as exc:
            logger.warning("Redis cache_set failed for '%s': %s", key, exc)

    # In-memory fallback
    _in_memory_cache[key] = (time.time() + ttl_seconds, value)
    # Bounded cache cleanup: purge expired items if memory map exceeds 500
    if len(_in_memory_cache) > 500:
        now = time.time()
        expired = [k for k, (exp, _) in _in_memory_cache.items() if exp <= now]
        for k in expired:
            _in_memory_cache.pop(k, None)


async def cache_delete(key: str) -> None:
    """Invalidates a cache key."""
    client = await get_redis_client()
    if client is not None:
        try:
            await client.delete(key)
        except Exception as exc:
            logger.warning("Redis cache_delete failed for '%s': %s", key, exc)
    _in_memory_cache.pop(key, None)


# ---------------------------------------------------------------------------
# Token Blacklist & Session Revocation (Production Auth Hardening)
# ---------------------------------------------------------------------------
async def blacklist_token(token_identifier: str, ttl_seconds: int) -> None:
    """Adds a revoked JWT identifier to the blacklist with TTL."""
    key = f"bl:token:{token_identifier}"
    client = await get_redis_client()
    if client is not None:
        try:
            await client.set(key, "revoked", ex=max(1, ttl_seconds))
            return
        except Exception as exc:
            logger.warning("Redis token blacklist write failed: %s", exc)

    now = time.time()
    if len(_in_memory_token_blacklist) > 5000:
        expired = [k for k, exp in _in_memory_token_blacklist.items() if exp <= now]
        for k in expired:
            _in_memory_token_blacklist.pop(k, None)
    _in_memory_token_blacklist[token_identifier] = now + ttl_seconds


async def is_token_blacklisted(token_identifier: str) -> bool:
    """Checks whether a JWT token identifier has been revoked."""
    key = f"bl:token:{token_identifier}"
    client = await get_redis_client()
    if client is not None:
        try:
            val = await client.get(key)
            if val is not None:
                return True
        except Exception as exc:
            logger.warning("Redis token blacklist check failed: %s", exc)

    now = time.time()
    exp = _in_memory_token_blacklist.get(token_identifier)
    if exp is not None:
        if now < exp:
            return True
        _in_memory_token_blacklist.pop(token_identifier, None)
    return False


async def invalidate_user_sessions(user_id: str, ttl_seconds: Optional[int] = None) -> None:
    """Marks all access tokens issued at or before now for user_id as revoked."""
    revoked_ns = next_timestamp_ns()
    effective_ttl = ttl_seconds or max(3600, settings.ACCESS_TOKEN_EXPIRE_MINUTES * 60 + 120)
    key = f"session:revoked_before:{user_id}"

    client = await get_redis_client()
    if client is not None:
        try:
            await client.set(key, str(revoked_ns), ex=max(60, effective_ttl))
            return
        except Exception as exc:
            logger.warning("Redis session invalidation failed for user %s: %s", user_id, exc)

    now = time.time()
    if len(_in_memory_session_revocations) > 5000:
        expired = [uid for uid, (exp, _) in _in_memory_session_revocations.items() if exp <= now]
        for uid in expired:
            _in_memory_session_revocations.pop(uid, None)
    _in_memory_session_revocations[str(user_id)] = (now + effective_ttl, revoked_ns)


async def is_user_session_revoked(
    user_id: str,
    token_iat_ns: Optional[int],
    token_iat: Optional[Any],
) -> bool:
    """Returns True if the token was issued at or before the user's last session invalidation."""
    revoked_ns: Optional[int] = None
    key = f"session:revoked_before:{user_id}"

    client = await get_redis_client()
    if client is not None:
        try:
            val = await client.get(key)
            if val is not None:
                revoked_ns = int(val)
        except Exception as exc:
            logger.warning("Redis session revocation check failed for user %s: %s", user_id, exc)

    entry = _in_memory_session_revocations.get(str(user_id))
    if entry is not None:
        exp, stored_ns = entry
        if time.time() < exp:
            revoked_ns = max(revoked_ns, stored_ns) if revoked_ns is not None else stored_ns
        else:
            _in_memory_session_revocations.pop(str(user_id), None)

    if revoked_ns is None:
        return False

    if token_iat_ns is not None:
        token_ns = int(token_iat_ns)
    elif token_iat is not None:
        token_ns = int(float(token_iat) * 1_000_000_000)
    else:
        return True

    return token_ns <= revoked_ns


def get_in_memory_cache_stats() -> Dict[str, Any]:
    """Returns basic in-memory cache & blacklist telemetry for admin metrics."""
    now = time.time()
    active_cache = sum(1 for exp, _ in _in_memory_cache.values() if exp > now)
    active_blacklist = sum(1 for exp in _in_memory_token_blacklist.values() if exp > now)
    total_ops = _in_memory_cache_hits + _in_memory_cache_misses
    hit_rate = round((_in_memory_cache_hits / total_ops) * 100, 2) if total_ops > 0 else 0.0
    return {
        "hits": _in_memory_cache_hits,
        "misses": _in_memory_cache_misses,
        "hit_rate_percent": hit_rate,
        "cached_entries": active_cache,
        "blacklisted_tokens": active_blacklist,
    }


# ---------------------------------------------------------------------------
# Sliding-Window Rate Limiting (Token Bucket / Sliding Window)
# ---------------------------------------------------------------------------
async def check_rate_limit(
    identifier: str,
    limit: int,
    window_seconds: int = 60,
) -> Tuple[bool, int, int]:
    """
    Sliding window rate limiter.
    Returns:
      (is_allowed: bool, remaining_requests: int, retry_after_seconds: int)
    """
    now = time.time()
    key = f"rate:{identifier}"
    client = await get_redis_client()

    if client is not None:
        try:
            pipe = client.pipeline()
            # Remove requests older than the sliding window
            pipe.zremrangebyscore(key, 0, now - window_seconds)
            # Add current timestamp with unique member tag to prevent sub-millisecond collision overwrites
            member = f"{now}:{uuid.uuid4().hex[:6]}"
            pipe.zadd(key, {member: now})
            # Count elements in window
            pipe.zcard(key)
            # Set TTL on key
            pipe.expire(key, window_seconds)
            _, _, count, _ = await pipe.execute()

            if count > limit:
                # Never leave blocked attempts in the window (prevents extending lockouts on retries)
                await client.zrem(key, member)
                oldest = await client.zrange(key, 0, 0, withscores=True)
                retry_after = math.ceil(window_seconds - (now - oldest[0][1])) if oldest else window_seconds
                return False, 0, max(1, retry_after)
            return True, max(0, limit - count), 0
        except Exception as exc:
            logger.warning("Redis rate limit check failed: %s", exc)

    # In-memory sliding window fallback
    cutoff = now - window_seconds
    timestamps = [ts for ts in _in_memory_rate_limits.get(key, []) if ts > cutoff]
    if len(timestamps) >= limit:
        _in_memory_rate_limits[key] = timestamps
        retry_after = math.ceil(window_seconds - (now - timestamps[0]))
        return False, 0, max(1, retry_after)

    timestamps.append(now)
    _in_memory_rate_limits[key] = timestamps
    if len(_in_memory_rate_limits) > 2000:
        stale_keys = [k for k, vals in _in_memory_rate_limits.items() if not vals or vals[-1] <= cutoff]
        for k in stale_keys:
            _in_memory_rate_limits.pop(k, None)

    return True, max(0, limit - len(timestamps)), 0
