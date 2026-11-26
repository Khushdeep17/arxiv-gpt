import asyncio
import json
import logging
import math
import time
import uuid
from contextlib import asynccontextmanager
from typing import Any, AsyncGenerator, Dict, Optional, Tuple

import redis.asyncio as aioredis
from app.core.config import settings

logger = logging.getLogger(__name__)

# ---------------------------------------------------------------------------
# Global Loop-Aware Client Pool & Fallback Structures
# ---------------------------------------------------------------------------
_loop_clients: Dict[asyncio.AbstractEventLoop, aioredis.Redis] = {}

# In-memory fallbacks when Redis is not configured or temporarily unreachable
_in_memory_cache: Dict[str, Tuple[float, Any]] = {}  # key -> (expiry_timestamp, value)
_in_memory_locks: Dict[str, asyncio.Lock] = {}
_in_memory_rate_limits: Dict[str, list[float]] = {}  # key -> list of request timestamps
_in_memory_token_blacklist: Dict[str, float] = {}  # token_hash -> expiry_timestamp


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
    now = time.time()
    cached = _in_memory_cache.get(key)
    if cached is not None:
        expires_at, data = cached
        if now < expires_at:
            return data
        _in_memory_cache.pop(key, None)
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
# Distributed Locking (Thundering Herd / Cache Stampede Prevention)
# ---------------------------------------------------------------------------
@asynccontextmanager
async def distributed_lock(
    lock_name: str,
    timeout_seconds: int = 60,
    blocking_timeout: float = 15.0,
) -> AsyncGenerator[bool, None]:
    """
    Acquires a distributed lock using Redis, or falls back to an asyncio.Lock.
    Ensures identical queries executed concurrently only perform a single LLM inference.
    """
    client = await get_redis_client()
    if client is not None:
        lock = client.lock(f"lock:{lock_name}", timeout=timeout_seconds, blocking_timeout=blocking_timeout)
        acquired = False
        try:
            acquired = await lock.acquire()
            yield acquired
        finally:
            if acquired:
                try:
                    await lock.release()
                except Exception as exc:
                    logger.debug("Redis lock release exception: %s", exc)
        return

    # In-memory lock fallback
    if lock_name not in _in_memory_locks:
        _in_memory_locks[lock_name] = asyncio.Lock()
    local_lock = _in_memory_locks[lock_name]
    try:
        await asyncio.wait_for(local_lock.acquire(), timeout=blocking_timeout)
        try:
            yield True
        finally:
            local_lock.release()
    except asyncio.TimeoutError:
        yield False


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

    _in_memory_token_blacklist[token_identifier] = time.time() + ttl_seconds


async def is_token_blacklisted(token_identifier: str) -> bool:
    """Checks whether a JWT token identifier has been revoked."""
    key = f"bl:token:{token_identifier}"
    client = await get_redis_client()
    if client is not None:
        try:
            val = await client.get(key)
            return val is not None
        except Exception as exc:
            logger.warning("Redis token blacklist check failed: %s", exc)

    now = time.time()
    exp = _in_memory_token_blacklist.get(token_identifier)
    if exp is not None:
        if now < exp:
            return True
        _in_memory_token_blacklist.pop(token_identifier, None)
    return False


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
