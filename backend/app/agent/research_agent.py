import asyncio
import logging
import uuid
from typing import Optional, Any
from sqlalchemy.orm import Session

from app.agent.research_graph import ResearchGraph, _summarize_with_cache

from app.core.config import settings

logger = logging.getLogger(__name__)


class ResearchAgent:
    """
    Orchestrates paper retrieval, parallel summarisation, PDF generation,
    and database persistence.

    Two entry points:
      • run_async()  — preferred (FastAPI async route, fully parallel)
      • run()        — legacy sync shim kept for unit-test backward compat
    """

    # ------------------------------------------------------------------
    # Autonomous State Machine & Research Graph execution
    # ------------------------------------------------------------------
    @staticmethod
    async def run_async(
        query: str,
        max_results: int = 3,
        generate_pdf: bool = False,
        generate_synthesis: bool = False,
        db: Optional[Session] = None,
        user_id: Optional[uuid.UUID] = None,
        on_stage: Optional[Any] = None,
        sort_by: str = "relevance",
        date_range: str = "all",
        analysis_mode: str = "abstract",
    ):
        """
        Executes the autonomous ResearchGraph:
          - Plan Query -> Ingest Papers -> Relevance Critic
          - Self-Correction retry loop if 0 papers or off-topic
          - Parallel LLM Summarization pool (asyncio.gather)
          - Cross-Document Comparative Synthesis (Meta-Review, optional)
          - Database Persistence & PDF Export
          - Immutable Execution Trace for Observability
        """
        state = await ResearchGraph.run(
            raw_query=query,
            max_results=max_results,
            generate_pdf=generate_pdf,
            generate_synthesis=generate_synthesis,
            db=db,
            user_id=user_id,
            on_stage=on_stage,
            sort_by=sort_by,
            date_range=date_range,
            analysis_mode=analysis_mode,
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
        generate_synthesis: bool = False,
        db: Optional[Session] = None,
        user_id: Optional[uuid.UUID] = None,
        sort_by: str = "relevance",
        date_range: str = "all",
        analysis_mode: str = "abstract",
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
                            query, max_results, generate_pdf, generate_synthesis, db, user_id,
                            sort_by=sort_by, date_range=date_range, analysis_mode=analysis_mode
                        ),
                    )
                    return future.result()
            return loop.run_until_complete(
                ResearchAgent.run_async(
                    query, max_results, generate_pdf, generate_synthesis, db, user_id,
                    sort_by=sort_by, date_range=date_range, analysis_mode=analysis_mode
                )
            )
        except RuntimeError:
            return asyncio.run(
                ResearchAgent.run_async(
                    query, max_results, generate_pdf, generate_synthesis, db, user_id,
                    sort_by=sort_by, date_range=date_range, analysis_mode=analysis_mode
                )
            )
