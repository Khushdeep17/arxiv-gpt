"""
arXiv paper retrieval service.

Phase 2 upgrade: the brittle hardcoded SEARCH_ALIASES / CATEGORY_MAP
dictionaries have been replaced by QueryPlanner — a fast LLM call
(llama-3.1-8b-instant, ~200 ms) that autonomously converts any free-text
query into a precise arXiv boolean search string.

The old dictionaries are retained below only as an *offline* emergency
fallback; they are never consulted during normal operation.
"""

import arxiv
import asyncio
import logging
from functools import lru_cache

import tenacity

from app.services.query_planner import QueryPlanner, plan_to_arxiv_query

logger = logging.getLogger(__name__)

# Suppress verbose internal arxiv library rate-limit sleep logging from console spam
logging.getLogger("arxiv").setLevel(logging.WARNING)

# Transient network/service exceptions that warrant exponential retry
TRANSIENT_ERRORS = (
    arxiv.ArxivError,
    ConnectionError,
    TimeoutError,
    OSError,
)


class ArxivService:

    # ------------------------------------------------------------------
    # Phase 2: async planning path (called from run_async)
    # ------------------------------------------------------------------
    @staticmethod
    async def build_query_async(query: str) -> str:
        """
        Uses QueryPlanner to convert raw user query → arXiv boolean string.
        Runs the LLM planning call asynchronously; returns in ~200 ms.
        """
        plan = await QueryPlanner.plan_async(query)
        optimized = plan_to_arxiv_query(plan)
        logger.info("ArxivService: '%s' -> '%s'", query[:60], optimized[:100])
        return optimized

    # ------------------------------------------------------------------
    # Core arXiv search (sync, retried by tenacity)
    # ------------------------------------------------------------------
    @staticmethod
    @tenacity.retry(
        stop=tenacity.stop_after_attempt(3),
        wait=tenacity.wait_exponential(multiplier=1, min=2, max=6),
        retry=tenacity.retry_if_exception_type(TRANSIENT_ERRORS),
        reraise=True,
    )
    def _search_arxiv(optimized_query: str, max_results: int = 5):
        """Execute a single arXiv search with an already-optimized query."""
        client = arxiv.Client(page_size=max_results, delay_seconds=2.0, num_retries=2)
        search = arxiv.Search(
            query=optimized_query,
            max_results=max_results,
            sort_by=arxiv.SortCriterion.Relevance,
        )

        papers = []
        for result in client.results(search):
            papers.append({
                "title":     result.title,
                "summary":   result.summary.strip() if result.summary else "",
                "url":       result.pdf_url,
                "authors":   [a.name for a in result.authors],
                "published": result.published.strftime("%Y-%m-%d"),
                "category":  result.primary_category,
            })

        return papers, optimized_query

    # ------------------------------------------------------------------
    # LRU-cached search (key = optimized query string + max_results)
    # ------------------------------------------------------------------
    @staticmethod
    @lru_cache(maxsize=32)
    def _cached_search(optimized_query: str, max_results: int = 5):
        return ArxivService._search_arxiv(optimized_query, max_results)

    # ------------------------------------------------------------------
    # Public async entry point (Phase 2 primary path)
    # ------------------------------------------------------------------
    @staticmethod
    async def fetch_papers_async(query: str, max_results: int = 5) -> tuple[list, str]:
        """
        Full async pipeline:
          1. QueryPlanner LLM call -> structured arXiv query (~200 ms) unless already optimized
          2. arXiv search (sync, run in executor so it doesn't block event loop)
          3. Returns (papers, optimized_query)
        """
        # If query is already boolean-formatted or contains category filters, bypass re-planning
        if "cat:" in query or " AND " in query or " OR " in query:
            optimized_query = query
        else:
            optimized_query = await ArxivService.build_query_async(query)

        loop = asyncio.get_event_loop()
        try:
            papers, oq = await loop.run_in_executor(
                None,
                ArxivService._cached_search,
                optimized_query,
                max_results,
            )
            logger.info("Fetched %d papers for query='%s'", len(papers), query[:60])
            return papers, oq
        except Exception as exc:
            logger.warning("arXiv fetch failed: %s", exc)
            return [], optimized_query

    # ------------------------------------------------------------------
    # Legacy sync entry point — kept for backward-compat / unit tests
    # ------------------------------------------------------------------
    @staticmethod
    def fetch_papers(query: str, max_results: int = 5) -> list:
        """
        Sync wrapper used by legacy code and unit tests that mock
        ArxivService.fetch_papers directly.

        In production the async route calls fetch_papers_async instead.
        """
        try:
            # Build the optimized query synchronously via the planner's sync shim
            plan = QueryPlanner.plan(query)
            optimized_query = plan_to_arxiv_query(plan)
            papers, _ = ArxivService._cached_search(optimized_query, max_results)
            logger.info(
                "Fetched %d papers (sync) for query='%s'", len(papers), query[:60]
            )
            return papers
        except Exception as exc:
            logger.error("arXiv fetch (sync) failed after retries: %s", exc)
            return []
