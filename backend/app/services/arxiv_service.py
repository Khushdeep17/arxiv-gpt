"""
arXiv paper retrieval service.

Integrates with QueryPlanner — a fast LLM call (qwen/qwen3.8-27b via Groq)
that autonomously converts any free-text query into a precise arXiv boolean search string,
with support for relevance/date sorting criteria and temporal window filtering.
"""

import arxiv
import asyncio
from datetime import datetime, timedelta, timezone
import logging
from functools import lru_cache
import random
import re
from typing import Iterable, Optional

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

    @staticmethod
    def _map_sort_criterion(sort_by: str) -> arxiv.SortCriterion:
        """Maps user sort criteria string to arxiv.SortCriterion enum."""
        clean = (sort_by or "").strip().lower()
        if clean in ("latest", "submitteddate", "submitted_date", "recent", "date"):
            return arxiv.SortCriterion.SubmittedDate
        return arxiv.SortCriterion.Relevance

    @staticmethod
    def _apply_date_range(query: str, date_range: str) -> str:
        """
        Appends an arXiv submittedDate range clause when a non-default time filter is specified.
        Uses arXiv's 12-digit GMT minute format [YYYYMMDD0000 TO YYYYMMDD2359] so queries
        conform to the arXiv API spec and preserve same-day LRU cache hits.
        """
        clean_range = (date_range or "").strip().lower()
        if clean_range in ("all", "all_time", "", "none"):
            return query

        now = datetime.now(timezone.utc)
        if clean_range in ("30d", "1m", "past_30_days", "past_month", "1_month"):
            start_date = now - timedelta(days=30)
        elif clean_range in ("6m", "180d", "past_6_months", "6_months"):
            start_date = now - timedelta(days=180)
        elif clean_range in ("1y", "past_1_year", "past_year", "1_year"):
            start_date = now - timedelta(days=365)
        elif clean_range in ("3y", "past_3_years", "3_years"):
            start_date = now - timedelta(days=365 * 3)
        else:
            return query

        start_str = start_date.strftime("%Y%m%d0000")
        end_str = now.strftime("%Y%m%d2359")
        date_filter = f"submittedDate:[{start_str} TO {end_str}]"

        if "submittedDate:" in query:
            return query

        if query.strip():
            return f"({query.strip()}) AND {date_filter}"
        return date_filter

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
    def _search_arxiv(optimized_query: str, max_results: int = 5, sort_by: str = "relevance"):
        """Execute a single arXiv search with an already-optimized query and sort criterion."""
        criterion = ArxivService._map_sort_criterion(sort_by)
        client = arxiv.Client(page_size=max_results, delay_seconds=2.0, num_retries=2)
        search = arxiv.Search(
            query=optimized_query,
            max_results=max_results,
            sort_by=criterion,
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
    # LRU-cached search (key = optimized query string + max_results + sort_by)
    # ------------------------------------------------------------------
    @staticmethod
    @lru_cache(maxsize=32)
    def _cached_search(optimized_query: str, max_results: int = 5, sort_by: str = "relevance"):
        return ArxivService._search_arxiv(optimized_query, max_results, sort_by)

    @staticmethod
    def _canonical_paper_key(url: str) -> str:
        """Normalizes an arXiv URL so v1/v2 or http/https versions match identically."""
        if not url:
            return ""
        clean = str(url).strip().lower()
        m = re.search(r"(?:abs|pdf)/([0-9]{4}\.[0-9]{4,5}|[a-z\-]+(?:\.[a-z]{2})?/[0-9]{7})", clean)
        return m.group(1) if m else clean

    @staticmethod
    def _select_diverse_papers(
        pool: list[dict],
        max_results: int,
        exclude_urls: Optional[Iterable[str]] = None,
    ) -> list[dict]:
        """
        Selects `max_results` papers from the relevance candidate pool while prioritizing
        unseen works and adding light randomization so repeated identical searches discover fresh papers.
        """
        if not pool or max_results <= 0:
            return []

        excluded_keys = {
            ArxivService._canonical_paper_key(u)
            for u in (exclude_urls or [])
            if ArxivService._canonical_paper_key(u)
        }
        unseen = [
            p for p in pool
            if ArxivService._canonical_paper_key(p.get("url", "")) not in excluded_keys
        ]
        seen = [
            p for p in pool
            if ArxivService._canonical_paper_key(p.get("url", "")) in excluded_keys
        ]

        if len(unseen) >= max_results:
            return random.sample(unseen, max_results)

        selected = list(unseen)
        random.shuffle(selected)
        needed = max_results - len(selected)
        if needed > 0 and seen:
            selected.extend(random.sample(seen, min(len(seen), needed)))
        return selected

    # ------------------------------------------------------------------
    # Public async entry point (Phase 2 primary path)
    # ------------------------------------------------------------------
    @staticmethod
    async def fetch_papers_async(
        query: str,
        max_results: int = 5,
        sort_by: str = "relevance",
        date_range: str = "all",
        diversify: bool = False,
        exclude_urls: Optional[Iterable[str]] = None,
    ) -> tuple[list, str]:
        """
        Full async pipeline:
          1. QueryPlanner LLM call -> structured arXiv query (~200 ms) unless already optimized
          2. Apply date range filter to the query if requested
          3. arXiv search (sync, run in executor so it doesn't block event loop)
          4. When diversify=True, samples varied/unseen papers from a broader candidate pool
          5. Returns (papers, optimized_query)
        """
        # If query is already boolean-formatted or contains category filters, bypass re-planning
        if "cat:" in query or " AND " in query or " OR " in query:
            optimized_query = query
        else:
            optimized_query = await ArxivService.build_query_async(query)

        # Apply date range filter if specified
        final_query = ArxivService._apply_date_range(optimized_query, date_range)
        pool_size = min(max(max_results * 5, 15), 25) if diversify else max_results

        loop = asyncio.get_event_loop()
        try:
            papers, oq = await loop.run_in_executor(
                None,
                ArxivService._cached_search,
                final_query,
                pool_size,
                sort_by,
            )
            if diversify and papers:
                selected = ArxivService._select_diverse_papers(papers, max_results, exclude_urls=exclude_urls)
            else:
                selected = list(papers[:max_results]) if papers else []
            logger.info(
                "Fetched %d papers (pool=%d, diversify=%s) for query='%s' (sort=%s, range=%s)",
                len(selected), len(papers), diversify, query[:60], sort_by, date_range,
            )
            return selected, oq
        except Exception as exc:
            logger.warning("arXiv fetch failed: %s", exc)
            return [], final_query

    # ------------------------------------------------------------------
    # Legacy sync entry point — kept for backward-compat / unit tests
    # ------------------------------------------------------------------
    @staticmethod
    def fetch_papers(
        query: str,
        max_results: int = 5,
        sort_by: str = "relevance",
        date_range: str = "all",
    ) -> list:
        """
        Sync wrapper used by legacy code and unit tests that mock
        ArxivService.fetch_papers directly.
        """
        try:
            plan = QueryPlanner.plan(query)
            optimized_query = plan_to_arxiv_query(plan)
            final_query = ArxivService._apply_date_range(optimized_query, date_range)
            papers, _ = ArxivService._cached_search(final_query, max_results, sort_by)
            logger.info(
                "Fetched %d papers (sync) for query='%s' (sort=%s, range=%s)", len(papers), query[:60], sort_by, date_range
            )
            return papers
        except Exception as exc:
            logger.error("arXiv fetch (sync) failed after retries: %s", exc)
            return []
