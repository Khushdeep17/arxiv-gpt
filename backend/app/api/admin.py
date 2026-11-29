"""Admin-only API endpoints.

Protected by the ``require_admin`` dependency — only users with role='admin'
can access these routes.  Prefix: /api/v1/admin.
"""
import logging

from fastapi import APIRouter, Depends
from sqlalchemy import select, func
from sqlalchemy.orm import Session

from app.api.deps import require_admin
from app.db.session import get_db
from app.models.db_models import Paper, SavedPaper, Search, Summary, User
from app.core.redis import get_redis_client, get_in_memory_cache_stats

logger = logging.getLogger(__name__)

router = APIRouter(
    prefix="/api/v1/admin",
    tags=["admin"],
    dependencies=[Depends(require_admin)],
)


@router.get("/stats")
async def admin_stats(db: Session = Depends(get_db)):
    """
    Returns system-wide health and usage metrics for admin dashboards.

    Metrics:
    - total_users, active_users, users_by_role, users_by_provider: user account breakdown.
    - total_searches, total_saved_papers, total_papers, total_summaries: corpus & activity counts.
    - database: active SQL dialect & connection status.
    - redis_connected & redis_status: live connectivity or in-memory fallback status.
    - redis_info & cache_metrics: cache hit/miss counts, hit rate percentage, and memory info.
    """
    # Query 1: Single GROUP BY covers total_users, active_users, role breakdown, and provider breakdown
    users_by_role: dict[str, int] = {}
    users_by_provider: dict[str, int] = {}
    total_users = 0
    active_users = 0
    user_rows = db.execute(
        select(
            User.role,
            User.auth_provider,
            User.is_active,
            func.count(User.id).label("cnt"),
        ).group_by(User.role, User.auth_provider, User.is_active)
    ).all()
    for role, provider, is_active, cnt in user_rows:
        count_val = int(cnt or 0)
        total_users += count_val
        if is_active:
            active_users += count_val
        users_by_role[role] = users_by_role.get(role, 0) + count_val
        users_by_provider[provider] = users_by_provider.get(provider, 0) + count_val

    # Query 2: Single scalar-subquery SELECT for corpus/activity counts
    counts_row = db.execute(
        select(
            select(func.count(Search.id)).scalar_subquery().label("total_searches"),
            select(func.count(SavedPaper.id)).scalar_subquery().label("total_saved_papers"),
            select(func.count(Paper.id)).scalar_subquery().label("total_papers"),
            select(func.count(Summary.id)).scalar_subquery().label("total_summaries"),
        )
    ).one()
    total_searches = int(counts_row.total_searches or 0)
    total_saved_papers = int(counts_row.total_saved_papers or 0)
    total_papers = int(counts_row.total_papers or 0)
    total_summaries = int(counts_row.total_summaries or 0)
    dialect_name = db.get_bind().dialect.name if db.get_bind() is not None else "unknown"

    # Redis & cache hit metrics
    redis_connected = False
    redis_info: dict = {}
    in_memory_stats = get_in_memory_cache_stats()

    try:
        redis = await get_redis_client()
        if redis is not None:
            info = await redis.info("stats")
            mem_info = await redis.info("memory")
            hits = int(info.get("keyspace_hits", 0))
            misses = int(info.get("keyspace_misses", 0))
            total_ops = hits + misses
            hit_rate = round((hits / total_ops) * 100, 2) if total_ops > 0 else 0.0
            redis_connected = True
            redis_info = {
                "keyspace_hits": hits,
                "keyspace_misses": misses,
                "hit_rate_percent": hit_rate,
                "total_commands_processed": int(info.get("total_commands_processed", 0)),
                "used_memory_human": mem_info.get("used_memory_human", "N/A"),
            }
    except Exception as exc:
        logger.debug("Redis info unavailable in admin/stats: %s", exc)

    if redis_connected:
        cache_metrics = {
            "backend": "redis",
            "hits": redis_info["keyspace_hits"],
            "misses": redis_info["keyspace_misses"],
            "hit_rate_percent": redis_info["hit_rate_percent"],
        }
    else:
        cache_metrics = {
            "backend": "in_memory",
            "hits": in_memory_stats["hits"],
            "misses": in_memory_stats["misses"],
            "hit_rate_percent": in_memory_stats["hit_rate_percent"],
            "cached_entries": in_memory_stats["cached_entries"],
            "blacklisted_tokens": in_memory_stats["blacklisted_tokens"],
        }

    return {
        "total_users": total_users,
        "active_users": active_users,
        "users_by_role": users_by_role,
        "users_by_provider": users_by_provider,
        "total_searches": total_searches,
        "total_saved_papers": total_saved_papers,
        "total_papers": total_papers,
        "total_summaries": total_summaries,
        "database": {"status": "connected", "dialect": dialect_name},
        "redis_connected": redis_connected,
        "redis_status": "connected" if redis_connected else "in_memory_fallback",
        "redis_info": redis_info,
        "cache_metrics": cache_metrics,
    }
