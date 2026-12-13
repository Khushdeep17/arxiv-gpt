import asyncio
import hashlib
import json
import logging
import time
import uuid
from typing import Any, AsyncGenerator, Callable, Dict, Optional, Set

from app.agent.research_graph import ResearchGraph
from app.core.redis import cache_get, cache_set
from app.db.session import SessionLocal

logger = logging.getLogger(__name__)


def compute_query_hash(
    query: str,
    max_results: int,
    generate_synthesis: bool = False,
    sort_by: str = "relevance",
    date_range: str = "all",
    generate_pdf: bool = False,
    analysis_mode: str = "abstract",
) -> str:
    normalized = (
        f"{query.strip().lower()}::{max_results}::{sort_by.strip().lower()}::"
        f"{date_range.strip().lower()}::{generate_synthesis}::{generate_pdf}::{analysis_mode.strip().lower()}"
    )
    return hashlib.sha256(normalized.encode("utf-8")).hexdigest()[:16]


class JobService:
    """
    Orchestrates asynchronous research jobs and Server-Sent Events (SSE) streaming.
    Decouples long-running LLM research workflows from the HTTP request-response cycle.
    """

    # Bounded in-memory store for active/recent jobs (augmented with 24h Redis persistence)
    _MAX_IN_MEMORY_JOBS = 200
    _jobs: Dict[str, Dict[str, Any]] = {}
    # Subscribers per job: job_id -> set of asyncio.Queue
    _subscribers: Dict[str, Set[asyncio.Queue]] = {}

    @classmethod
    def _prune_in_memory_jobs(cls) -> None:
        """Evict oldest completed/failed jobs when _jobs exceeds _MAX_IN_MEMORY_JOBS."""
        if len(cls._jobs) <= cls._MAX_IN_MEMORY_JOBS:
            return
        finished = [
            (jid, job.get("updated_at", 0.0))
            for jid, job in cls._jobs.items()
            if job.get("status") in ("COMPLETED", "FAILED")
        ]
        finished.sort(key=lambda item: item[1])
        excess = len(cls._jobs) - cls._MAX_IN_MEMORY_JOBS
        for jid, _ in finished[:excess]:
            cls._jobs.pop(jid, None)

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

    @staticmethod
    def can_access_job(job: Optional[Dict[str, Any]], user_id: Optional[uuid.UUID]) -> bool:
        """Allow public access to guest jobs (user_id is None); restrict owned jobs to their owner."""
        if not job:
            return False
        owner_id = job.get("user_id")
        if owner_id is None:
            return True
        if user_id is None:
            return False
        return str(owner_id) == str(user_id)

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
            cls._prune_in_memory_jobs()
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
            job = await cache_get(f"job:state:{job_id}")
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

        # Store in event replay history before persisting to Redis so late SSE clients never miss events
        if "events" not in job:
            job["events"] = []
        job["events"].append({"event": event_type, "data": event_payload})

        # Cache in Redis with 24 hour TTL
        await cache_set(f"job:state:{job_id}", job, ttl_seconds=86400)

        await cls._emit_event(job_id, event_type, event_payload)

    @classmethod
    def submit_job(
        cls,
        query: str,
        max_results: int = 3,
        generate_pdf: bool = False,
        generate_synthesis: bool = False,
        sort_by: str = "relevance",
        date_range: str = "all",
        analysis_mode: str = "abstract",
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
            "sort_by": sort_by,
            "date_range": date_range,
            "analysis_mode": analysis_mode,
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
        cls._prune_in_memory_jobs()

        # Spawn background execution worker
        asyncio.create_task(
            cls._execute_job(
                job_id=job_id,
                query=query,
                max_results=max_results,
                generate_pdf=generate_pdf,
                generate_synthesis=generate_synthesis,
                sort_by=sort_by,
                date_range=date_range,
                analysis_mode=analysis_mode,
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
        sort_by: str = "relevance",
        date_range: str = "all",
        analysis_mode: str = "abstract",
        user_id: Optional[uuid.UUID] = None,
    ) -> None:
        """
        Background worker executing the ResearchGraph.
        Uses Redis for lightweight seen-paper rotation (fresh results on repeat queries)
        rather than freezing entire query responses, preventing stale results and cache poisoning.
        """
        topic_hash = compute_query_hash(
            query,
            max_results,
            generate_synthesis=False,
            sort_by=sort_by,
            date_range=date_range,
            generate_pdf=False,
            analysis_mode=analysis_mode,
        )
        user_scope = str(user_id) if user_id else "guest"
        seen_key = f"seen:papers:{user_scope}:{topic_hash}"

        try:
            await cls.update_job(
                job_id=job_id,
                status="RUNNING",
                stage="PLANNING",
                progress=15,
                message="Optimizing search query & selecting arXiv taxonomy categories...",
            )

            seen_raw = await cache_get(seen_key)
            exclude_urls = seen_raw if isinstance(seen_raw, list) else []

            # Callback for graph stages
            async def on_graph_stage(stage: str, progress: int, msg: str) -> None:
                await cls.update_job(
                    job_id=job_id,
                    status="RUNNING",
                    stage=stage,
                    progress=progress,
                    message=msg,
                )

            # Execute pipeline inside an isolated DB session
            with SessionLocal() as db:
                await on_graph_stage("FETCHING", 35, "Querying arXiv repository and discovering fresh papers...")

                state = await ResearchGraph.run(
                    raw_query=query,
                    max_results=max_results,
                    generate_pdf=generate_pdf,
                    generate_synthesis=generate_synthesis,
                    sort_by=sort_by,
                    date_range=date_range,
                    analysis_mode=analysis_mode,
                    diversify=True,
                    exclude_urls=exclude_urls,
                    db=db,
                    user_id=user_id,
                    on_stage=on_graph_stage,
                )

                enriched = state.get("enriched_papers") or []
                if enriched:
                    new_urls = [p.get("url") for p in enriched if p.get("url")]
                    combined_seen = list(dict.fromkeys([*exclude_urls, *new_urls]))[-18:]
                    await cache_set(seen_key, combined_seen, ttl_seconds=7200)

                result_payload = {
                    "query": state["raw_query"],
                    "optimized_query": state["current_search_query"],
                    "papers": enriched,
                    "synthesis": state["synthesis"],
                    "pdf_filename": state["pdf_filename"],
                    "search_id": str(state["search_id"]) if state.get("search_id") else None,
                    "execution_trace": state["execution_trace"],
                }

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

        # Register subscriber BEFORE yielding replays so events emitted during yield aren't lost
        queue: asyncio.Queue = asyncio.Queue()
        cls._get_subscribers(job_id).add(queue)
        seen_event_count = 0

        try:
            # 1. Replay past events in order so the client never misses intermediate progress stages
            past_events = list(job.get("events", []))
            if past_events:
                for past in past_events:
                    seen_event_count += 1
                    yield f"event: {past['event']}\ndata: {json.dumps(past['data'])}\n\n"
                    if past["event"] in ("complete", "error"):
                        return
            else:
                # Emit current status as a sanitized SSE payload (omit internal fields such as user_id)
                initial_event = "complete" if job["status"] == "COMPLETED" else ("error" if job["status"] == "FAILED" else "progress")
                fallback_payload = {
                    "job_id": job.get("job_id", job_id),
                    "status": job.get("status"),
                    "stage": job.get("stage"),
                    "progress": job.get("progress", 0),
                    "message": job.get("message", ""),
                    "result": job.get("result"),
                    "error": job.get("error"),
                    "timestamp": job.get("updated_at", job.get("created_at")),
                }
                yield f"event: {initial_event}\ndata: {json.dumps(fallback_payload)}\n\n"
                if job["status"] in ("COMPLETED", "FAILED"):
                    return

            # Drain any events queued while yielding replays before entering wait loop
            while not queue.empty():
                payload = queue.get_nowait()
                if payload["event"] in ("complete", "error"):
                    yield f"event: {payload['event']}\ndata: {json.dumps(payload['data'])}\n\n"
                    return
                if seen_event_count < len(job.get("events", [])):
                    seen_event_count += 1
                    yield f"event: {payload['event']}\ndata: {json.dumps(payload['data'])}\n\n"

            # 2. Stream subsequent live updates
            while True:
                # Wait for next event with a periodic heartbeat to keep connection alive
                try:
                    payload = await asyncio.wait_for(queue.get(), timeout=15.0)
                    yield f"event: {payload['event']}\ndata: {json.dumps(payload['data'])}\n\n"
                    if payload["event"] in ("complete", "error"):
                        break
                except asyncio.TimeoutError:
                    # Re-check job state in case terminal update completed outside queue
                    latest = await cls.get_job(job_id)
                    if latest and latest.get("status") in ("COMPLETED", "FAILED"):
                        term_event = "complete" if latest["status"] == "COMPLETED" else "error"
                        term_payload = {
                            "job_id": latest.get("job_id", job_id),
                            "status": latest.get("status"),
                            "stage": latest.get("stage"),
                            "progress": latest.get("progress", 100),
                            "message": latest.get("message", ""),
                            "result": latest.get("result"),
                            "error": latest.get("error"),
                            "timestamp": latest.get("updated_at", latest.get("created_at")),
                        }
                        yield f"event: {term_event}\ndata: {json.dumps(term_payload)}\n\n"
                        break
                    # Heartbeat comment to prevent client timeout
                    yield ": ping\n\n"
        finally:
            subs = cls._get_subscribers(job_id)
            subs.discard(queue)
            if not subs:
                cls._subscribers.pop(job_id, None)
