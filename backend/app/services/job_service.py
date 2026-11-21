import asyncio
import hashlib
import json
import logging
import time
import uuid
from typing import Any, AsyncGenerator, Callable, Dict, Optional, Set

from app.agent.research_graph import ResearchGraph
from app.core.redis import cache_get, cache_set, distributed_lock
from app.db.session import SessionLocal

logger = logging.getLogger(__name__)


def compute_query_hash(query: str, max_results: int, generate_synthesis: bool = False) -> str:
    normalized = f"{query.strip().lower()}::{max_results}::{generate_synthesis}"
    return hashlib.sha256(normalized.encode("utf-8")).hexdigest()[:16]


class JobService:
    """
    Orchestrates asynchronous research jobs and Server-Sent Events (SSE) streaming.
    Decouples long-running LLM research workflows from the HTTP request-response cycle.
    """

    # In-memory store for jobs (augmented with Redis persistence)
    _jobs: Dict[str, Dict[str, Any]] = {}
    # Subscribers per job: job_id -> set of asyncio.Queue
    _subscribers: Dict[str, Set[asyncio.Queue]] = {}

    @classmethod
    def _get_subscribers(cls, job_id: str) -> Set[asyncio.Queue]:
        return cls._subscribers.setdefault(job_id, set())

    @classmethod
    async def _emit_event(cls, job_id: str, event_type: str, data: Dict[str, Any]) -> None:
        """Dispatches an SSE event to all connected listeners for this job."""
        queues = list(cls._get_subscribers(job_id))
        payload = {
            "event": event_type,
            "data": data,
        }
        for q in queues:
            try:
                q.put_nowait(payload)
            except Exception as exc:
                logger.debug("Failed to deliver SSE event to queue: %s", exc)

    @classmethod
    async def get_job(cls, job_id: str) -> Optional[Dict[str, Any]]:
        """Retrieves job state from Redis or memory."""
        # 1. Check in-memory state
        if job_id in cls._jobs:
            return cls._jobs[job_id]

        # 2. Check Redis cache
        cached = await cache_get(f"job:state:{job_id}")
        if cached:
            cls._jobs[job_id] = cached
            return cached

        return None

    @classmethod
    async def update_job(
        cls,
        job_id: str,
        status: str,
        stage: str,
        progress: int,
        message: str,
        result: Optional[Dict[str, Any]] = None,
        error: Optional[str] = None,
    ) -> None:
        """Updates job state and broadcasts updates to active SSE streams."""
        now = time.time()
        job = cls._jobs.get(job_id)
        if not job:
            job = {
                "job_id": job_id,
                "created_at": now,
            }
            cls._jobs[job_id] = job

        job["status"] = status
        job["stage"] = stage
        job["progress"] = progress
        job["message"] = message
        job["updated_at"] = now
        if result is not None:
            job["result"] = result
        if error is not None:
            job["error"] = error

        # Cache in Redis with 24 hour TTL
        await cache_set(f"job:state:{job_id}", job, ttl_seconds=86400)

        # Broadcast event
        event_type = "complete" if status == "COMPLETED" else ("error" if status == "FAILED" else "progress")
        event_payload = {
            "job_id": job_id,
            "status": status,
            "stage": stage,
            "progress": progress,
            "message": message,
            "result": result,
            "error": error,
            "timestamp": now,
        }

        # Store in event replay history so late-connecting SSE clients never miss events
        if "events" not in job:
            job["events"] = []
        job["events"].append({"event": event_type, "data": event_payload})

        await cls._emit_event(job_id, event_type, event_payload)

    @classmethod
    def submit_job(
        cls,
        query: str,
        max_results: int = 3,
        generate_pdf: bool = False,
        generate_synthesis: bool = False,
        user_id: Optional[uuid.UUID] = None,
    ) -> Dict[str, Any]:
        """
        Ingests a research query and immediately returns a job ticket in < 50ms.
        Execution runs in an asynchronous background task.
        """
        job_id = str(uuid.uuid4())
        now = time.time()

        job_state = {
            "job_id": job_id,
            "query": query,
            "max_results": max_results,
            "generate_pdf": generate_pdf,
            "generate_synthesis": generate_synthesis,
            "user_id": str(user_id) if user_id else None,
            "status": "PENDING",
            "stage": "INITIALIZING",
            "progress": 5,
            "message": "Research job queued and worker assigned...",
            "result": None,
            "error": None,
            "created_at": now,
            "updated_at": now,
        }
        cls._jobs[job_id] = job_state

        # Spawn background execution worker
        asyncio.create_task(
            cls._execute_job(
                job_id=job_id,
                query=query,
                max_results=max_results,
                generate_pdf=generate_pdf,
                generate_synthesis=generate_synthesis,
                user_id=user_id,
            )
        )

        return {
            "job_id": job_id,
            "status": "PENDING",
            "created_at": now,
            "stream_url": f"/api/v1/research/jobs/{job_id}/stream",
            "poll_url": f"/api/v1/research/jobs/{job_id}",
        }

    @classmethod
    async def _execute_job(
        cls,
        job_id: str,
        query: str,
        max_results: int,
        generate_pdf: bool,
        generate_synthesis: bool,
        user_id: Optional[uuid.UUID],
    ) -> None:
        """Background worker executing the ResearchGraph with Redis cache & locks."""
        query_hash = compute_query_hash(query, max_results, generate_synthesis)

        async def _apply_cache_hit(cached_payload: Dict[str, Any]) -> None:
            search_id_val = cached_payload.get("search_id")
            # If user is authenticated, persist a search session in DB so it appears in history
            if user_id:
                with SessionLocal() as db:
                    try:
                        from app.services.persistence_service import PersistenceService
                        rec = PersistenceService.record_search(
                            db=db,
                            query=query,
                            max_results=max_results,
                            enriched_papers=cached_payload.get("papers", []),
                            pdf_filename=cached_payload.get("pdf_filename"),
                            optimized_query=cached_payload.get("optimized_query"),
                            synthesis=cached_payload.get("synthesis"),
                            user_id=user_id,
                        )
                        if rec:
                            search_id_val = str(rec.id)
                    except Exception as exc:
                        logger.warning("Failed to record cached search in DB: %s", exc)

            res = dict(cached_payload)
            res["search_id"] = search_id_val
            await cls.update_job(
                job_id=job_id,
                status="COMPLETED",
                stage="COMPLETE",
                progress=100,
                message="Research insights loaded from distributed cache (0ms LLM latency).",
                result=res,
            )

        try:
            await cls.update_job(
                job_id=job_id,
                status="RUNNING",
                stage="PLANNING",
                progress=15,
                message="Optimizing search query & selecting arXiv taxonomy categories...",
            )

            # 1. Distributed Cache Check (Fast path) - Only accept if non-empty papers exist
            cache_key = f"cache:research:{query_hash}"
            cached_result = await cache_get(cache_key)
            if cached_result and cached_result.get("papers") and len(cached_result["papers"]) > 0:
                logger.info("Distributed cache hit for query '%s'", query[:40])
                await _apply_cache_hit(cached_result)
                return

            # 2. Acquire Distributed Lock (Prevents Cache Stampede on concurrent queries)
            async with distributed_lock(f"search:{query_hash}", timeout_seconds=90):
                # Double-check cache inside lock
                cached_result = await cache_get(cache_key)
                if cached_result and cached_result.get("papers") and len(cached_result["papers"]) > 0:
                    logger.info("Distributed cache hit inside lock for query '%s'", query[:40])
                    await _apply_cache_hit(cached_result)
                    return

                # Callback for graph stages with smooth human-friendly visual pacing
                async def on_graph_stage(stage: str, progress: int, msg: str) -> None:
                    await cls.update_job(
                        job_id=job_id,
                        status="RUNNING",
                        stage=stage,
                        progress=progress,
                        message=msg,
                    )
                    await asyncio.sleep(0.35)

                # Execute pipeline inside an isolated DB session
                with SessionLocal() as db:
                    await on_graph_stage("FETCHING", 35, "Querying arXiv repository and matching canonical papers...")

                    state = await ResearchGraph.run(
                        raw_query=query,
                        max_results=max_results,
                        generate_pdf=generate_pdf,
                        generate_synthesis=generate_synthesis,
                        db=db,
                        user_id=user_id,
                        on_stage=on_graph_stage,
                    )

                    result_payload = {
                        "query": state["raw_query"],
                        "optimized_query": state["current_search_query"],
                        "papers": state["enriched_papers"],
                        "synthesis": state["synthesis"],
                        "pdf_filename": state["pdf_filename"],
                        "search_id": str(state["search_id"]) if state.get("search_id") else None,
                        "execution_trace": state["execution_trace"],
                    }

                    # Cache complete result in Redis (24 hr TTL) ONLY if papers were successfully retrieved
                    if state.get("enriched_papers") and len(state["enriched_papers"]) > 0:
                        await cache_set(cache_key, result_payload, ttl_seconds=86400)

                    await cls.update_job(
                        job_id=job_id,
                        status="COMPLETED",
                        stage="COMPLETE",
                        progress=100,
                        message="Research analysis successfully completed and saved.",
                        result=result_payload,
                    )

        except Exception as exc:
            logger.exception("Research job %s failed: %s", job_id, exc)
            await cls.update_job(
                job_id=job_id,
                status="FAILED",
                stage="FAILED",
                progress=100,
                message=f"Research job failed: {str(exc)}",
                error=str(exc),
            )
        finally:
            # Cleanup subscribers queue after short grace window
            await asyncio.sleep(10.0)
            cls._subscribers.pop(job_id, None)

    @classmethod
    async def stream_job_events(cls, job_id: str) -> AsyncGenerator[str, None]:
        """
        Streams Server-Sent Events (SSE) to a connected client.
        Format conforms to standard W3C EventSource specifications.
        """
        job = await cls.get_job(job_id)
        if not job:
            yield f"event: error\ndata: {json.dumps({'error': 'Job not found'})}\n\n"
            return

        # 1. Replay past events in order so the client never misses intermediate progress stages
        past_events = job.get("events", [])
        if past_events:
            for past in past_events:
                yield f"event: {past['event']}\ndata: {json.dumps(past['data'])}\n\n"
                if past["event"] in ("complete", "error"):
                    return
        else:
            # Emit current status as fallback
            initial_event = "complete" if job["status"] == "COMPLETED" else ("error" if job["status"] == "FAILED" else "progress")
            yield f"event: {initial_event}\ndata: {json.dumps(job)}\n\n"
            if job["status"] in ("COMPLETED", "FAILED"):
                return

        # 2. Register for subsequent live updates
        queue: asyncio.Queue = asyncio.Queue()
        cls._get_subscribers(job_id).add(queue)

        try:
            while True:
                # Wait for next event with a periodic heartbeat to keep connection alive
                try:
                    payload = await asyncio.wait_for(queue.get(), timeout=15.0)
                    yield f"event: {payload['event']}\ndata: {json.dumps(payload['data'])}\n\n"
                    if payload["event"] in ("complete", "error"):
                        break
                except asyncio.TimeoutError:
                    # Heartbeat comment to prevent client timeout
                    yield ": ping\n\n"
        finally:
            subs = cls._get_subscribers(job_id)
            subs.discard(queue)
            if not subs:
                cls._subscribers.pop(job_id, None)
