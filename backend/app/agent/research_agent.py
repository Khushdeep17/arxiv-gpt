import asyncio
import logging
import uuid
from typing import Optional
from sqlalchemy.orm import Session

from app.agent.research_graph import ResearchGraph, _summarize_with_cache

logger = logging.getLogger(__name__)

# ---------------------------------------------------------------------------
# Concurrency guard: at most 3 simultaneous Groq requests.
# Protects against 429 rate-limit bursts while still parallelising fully.
# ---------------------------------------------------------------------------
_GROQ_SEMAPHORE = asyncio.Semaphore(3)


async def _summarize_with_cache(
    paper: dict,
    db: Optional[Session],
) -> dict:
    """
    Returns a summary dict for one paper.

    Priority order:
      1. DB cache hit  → return immediately (no LLM call)
      2. Async Groq call (bounded by _GROQ_SEMAPHORE)
    """
    # ── 1. Cache lookup ───────────────────────────────────────────────────
    if db is not None:
        try:
            db_paper = PersistenceService.find_paper(
                db,
                url=paper.get("url", ""),
                arxiv_id=paper.get("arxiv_id"),
            )
            if db_paper is not None:
                cached = PersistenceService.get_cached_summary(
                    db=db,
                    paper_id=db_paper.id,
                    model_name=settings.SUMMARY_MODEL_NAME,
                    prompt_version=settings.SUMMARY_PROMPT_VERSION,
                )
                if cached is not None:
                    logger.info(
                        "Cache hit for '%s'", paper.get("title", "")[:40]
                    )
                    return {
                        "tldr": cached.tldr,
                        "key_contributions": cached.key_contributions,
                        "methods": cached.methods,
                        "results": cached.results,
                        "why_it_matters": cached.why_it_matters,
                        "citation": cached.citation,
                    }
        except Exception as exc:
            logger.warning("DB cache lookup failed: %s", exc)

    # ── 2. Async LLM call (rate-limited) ─────────────────────────────────
    async with _GROQ_SEMAPHORE:
        return await SummarizerService.summarize_async(paper)


class ResearchAgent:
    """
    Orchestrates paper retrieval, parallel summarisation, PDF generation,
    and database persistence.

    Two entry points:
      • run_async()  — preferred (FastAPI async route, fully parallel)
      • run()        — legacy sync shim kept for unit-test backward compat
    """

    # ------------------------------------------------------------------
    # ✅ Phase 4: Autonomous State Machine & Research Graph execution
    # ------------------------------------------------------------------
    @staticmethod
    async def run_async(
        query: str,
        max_results: int = 3,
        generate_pdf: bool = False,
        db: Optional[Session] = None,
        user_id: Optional[uuid.UUID] = None,
    ):
        """
        Executes the autonomous ResearchGraph:
          - Plan Query -> Ingest Papers -> Relevance Critic
          - Self-Correction retry loop if 0 papers or off-topic
          - Parallel LLM Summarization pool (asyncio.gather)
          - Cross-Document Comparative Synthesis (Meta-Review)
          - Database Persistence & PDF Export
          - Immutable Execution Trace for Observability
        """
        state = await ResearchGraph.run(
            raw_query=query,
            max_results=max_results,
            generate_pdf=generate_pdf,
            db=db,
            user_id=user_id,
        )

        return {
            "search_id": state.get("search_id"),
            "papers": state["enriched_papers"],
            "query": state["raw_query"],
            "optimized_query": state["current_search_query"],
            "synthesis": state["synthesis"],
            "execution_trace": state["execution_trace"],
        }, state["pdf_filename"]

    # ------------------------------------------------------------------
    # Legacy sync shim — kept so existing unit tests that mock
    # ResearchAgent.run continue to pass without modification.
    # ------------------------------------------------------------------
    @staticmethod
    def run(
        query: str,
        max_results: int = 3,
        generate_pdf: bool = False,
        db: Optional[Session] = None,
        user_id: Optional[uuid.UUID] = None,
    ):
        """
        Synchronous wrapper around run_async.
        Uses asyncio.run() when no event loop is active (tests, scripts),
        or get_event_loop().run_until_complete() inside an existing loop.
        """
        try:
            loop = asyncio.get_event_loop()
            if loop.is_running():
                # Already inside an async context (shouldn't happen in normal
                # FastAPI flow since the route is now async, but guards tests).
                import concurrent.futures
                with concurrent.futures.ThreadPoolExecutor(max_workers=1) as pool:
                    future = pool.submit(
                        asyncio.run,
                        ResearchAgent.run_async(
                            query, max_results, generate_pdf, db, user_id
                        ),
                    )
                    return future.result()
            return loop.run_until_complete(
                ResearchAgent.run_async(query, max_results, generate_pdf, db, user_id)
            )
        except RuntimeError:
            return asyncio.run(
                ResearchAgent.run_async(query, max_results, generate_pdf, db, user_id)
            )
