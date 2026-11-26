import unittest
from unittest.mock import patch, MagicMock, AsyncMock
from datetime import datetime
import arxiv
import os

os.environ.setdefault("GROQ_API_KEY", "mock_groq_key_for_testing")

from app.services.arxiv_service import ArxivService
from app.services.query_planner import QueryPlan


class DummyResult:
    def __init__(self, title="Attention Is All You Need", summary="Transformer paper",
                 pdf_url="https://arxiv.org/pdf/1706.03762", authors=None,
                 published=None, primary_category="cs.CL"):
        self.title = title
        self.summary = summary
        self.pdf_url = pdf_url
        self.authors = authors or [MagicMock(name="Ashish Vaswani")]
        self.authors[0].name = "Ashish Vaswani"
        self.published = published or datetime(2017, 6, 12)
        self.primary_category = primary_category


# Reusable planner stub — returns a fixed plan so tests don't hit Groq
_STUB_PLAN = QueryPlan(
    arxiv_categories=["cs.CL"],
    search_terms=["transformer"],
    intent="overview",
)


class TestArxivService(unittest.TestCase):

    def setUp(self):
        ArxivService._cached_search.cache_clear()

    def tearDown(self):
        ArxivService._cached_search.cache_clear()

    @patch("app.services.arxiv_service.QueryPlanner.plan", return_value=_STUB_PLAN)
    @patch("arxiv.Client")
    def test_fetch_papers_success(self, mock_client_cls, _mock_plan):
        mock_client = MagicMock()
        mock_client_cls.return_value = mock_client
        mock_client.results.return_value = [DummyResult()]

        papers = ArxivService.fetch_papers("transformer", max_results=1)

        self.assertEqual(len(papers), 1)
        self.assertEqual(papers[0]["title"], "Attention Is All You Need")
        self.assertEqual(papers[0]["authors"], ["Ashish Vaswani"])
        self.assertEqual(papers[0]["category"], "cs.CL")
        self.assertEqual(papers[0]["published"], "2017-06-12")

    @patch("app.services.arxiv_service.QueryPlanner.plan", return_value=_STUB_PLAN)
    @patch("arxiv.Client")
    def test_fetch_papers_empty_results_cached(self, mock_client_cls, _mock_plan):
        mock_client = MagicMock()
        mock_client_cls.return_value = mock_client
        mock_client.results.return_value = []

        # First call: query returns empty
        papers1 = ArxivService.fetch_papers("nonexistent topic 12345", max_results=3)
        self.assertEqual(papers1, [])
        self.assertEqual(mock_client.results.call_count, 1)

        # Second call: hits LRU cache; arXiv client NOT called again
        papers2 = ArxivService.fetch_papers("nonexistent topic 12345", max_results=3)
        self.assertEqual(papers2, [])
        self.assertEqual(mock_client.results.call_count, 1)

    @patch("app.services.arxiv_service.QueryPlanner.plan", return_value=_STUB_PLAN)
    @patch("arxiv.Client")
    def test_fetch_papers_retry_on_transient_error(self, mock_client_cls, _mock_plan):
        mock_client = MagicMock()
        mock_client_cls.return_value = mock_client

        with patch("tenacity.wait_exponential.__call__", return_value=0.01):
            mock_client.results.side_effect = [
                ConnectionError("Temporary network glitch"),
                [DummyResult(title="Recovered Paper")],
            ]

            papers = ArxivService.fetch_papers("recovery test", max_results=1)
            self.assertEqual(len(papers), 1)
            self.assertEqual(papers[0]["title"], "Recovered Paper")
            self.assertEqual(mock_client.results.call_count, 2)

    @patch("app.services.arxiv_service.QueryPlanner.plan", return_value=_STUB_PLAN)
    @patch("arxiv.Client")
    def test_fetch_papers_exhaustion_returns_empty_and_not_cached(self, mock_client_cls, _mock_plan):
        mock_client = MagicMock()
        mock_client_cls.return_value = mock_client

        with patch("tenacity.wait_exponential.__call__", return_value=0.01):
            mock_client.results.side_effect = ConnectionError("Persistent network failure")

            papers = ArxivService.fetch_papers("outage test", max_results=1)
            self.assertEqual(papers, [])
            self.assertEqual(mock_client.results.call_count, 3)

            cache_info = ArxivService._cached_search.cache_info()
            self.assertEqual(cache_info.currsize, 0)

            # Once network recovers, next search executes fresh and succeeds
            mock_client.results.side_effect = None
            mock_client.results.return_value = [DummyResult(title="Network Restored Paper")]
            papers_restored = ArxivService.fetch_papers("outage test", max_results=1)
            self.assertEqual(len(papers_restored), 1)
            self.assertEqual(papers_restored[0]["title"], "Network Restored Paper")

    @patch("app.services.arxiv_service.QueryPlanner.plan", return_value=_STUB_PLAN)
    @patch("arxiv.Client")
    def test_fetch_papers_permanent_error_does_not_retry(self, mock_client_cls, _mock_plan):
        mock_client = MagicMock()
        mock_client_cls.return_value = mock_client
        mock_client.results.side_effect = ValueError("Invalid syntax query")

        papers = ArxivService.fetch_papers("bad query", max_results=1)
        self.assertEqual(papers, [])
        # Permanent error should NOT be retried
        self.assertEqual(mock_client.results.call_count, 1)

    def test_map_sort_criterion(self):
        self.assertEqual(ArxivService._map_sort_criterion("relevance"), arxiv.SortCriterion.Relevance)
        self.assertEqual(ArxivService._map_sort_criterion(""), arxiv.SortCriterion.Relevance)
        self.assertEqual(ArxivService._map_sort_criterion("latest"), arxiv.SortCriterion.SubmittedDate)
        self.assertEqual(ArxivService._map_sort_criterion("recent"), arxiv.SortCriterion.SubmittedDate)
        self.assertEqual(ArxivService._map_sort_criterion("submitted_date"), arxiv.SortCriterion.SubmittedDate)

    def test_apply_date_range(self):
        q = "cat:cs.AI"
        self.assertEqual(ArxivService._apply_date_range(q, "all"), q)
        self.assertEqual(ArxivService._apply_date_range(q, ""), q)

        for window in ("30d", "6m", "1y", "3y"):
            filtered = ArxivService._apply_date_range(q, window)
            self.assertTrue(filtered.startswith("(cat:cs.AI) AND submittedDate:["))
            self.assertTrue(filtered.endswith("2359]"))
            # arXiv API expects 12-digit YYYYMMDDHHMM bounds (day-level keeps LRU cache stable)
            bracket = filtered.split("submittedDate:[")[1][:-1]
            start_s, end_s = bracket.split(" TO ")
            self.assertEqual(len(start_s), 12)
            self.assertEqual(len(end_s), 12)
            self.assertTrue(start_s.endswith("0000"))
            self.assertTrue(end_s.endswith("2359"))

        q_1y = ArxivService._apply_date_range(q, "1y")
        # Check idempotency: does not duplicate submittedDate if already present
        q_dup = ArxivService._apply_date_range(q_1y, "1y")
        self.assertEqual(q_dup, q_1y)

        # SearchRequest schema normalizes new presets
        from app.models.schemas import SearchRequest
        self.assertEqual(SearchRequest(query="rlhf", date_range="30d").date_range, "30d")
        self.assertEqual(SearchRequest(query="rlhf", date_range="6m").date_range, "6m")
        self.assertEqual(SearchRequest(query="rlhf", date_range="1y").date_range, "1y")
        self.assertEqual(SearchRequest(query="rlhf", date_range="3y").date_range, "3y")
        self.assertEqual(SearchRequest(query="rlhf", date_range="unknown").date_range, "all")

    @patch("app.services.arxiv_service.QueryPlanner.plan", return_value=_STUB_PLAN)
    @patch("arxiv.Client")
    def test_fetch_papers_with_sort_and_date_range(self, mock_client_cls, _mock_plan):
        mock_client = MagicMock()
        mock_client_cls.return_value = mock_client
        mock_client.results.return_value = [DummyResult()]

        papers = ArxivService.fetch_papers("transformer", max_results=1, sort_by="latest", date_range="1y")
        self.assertEqual(len(papers), 1)

        # Verify arxiv.Search was initialized with SubmittedDate
        call_args = mock_client.results.call_args
        search_obj = call_args[0][0]
        self.assertEqual(search_obj.sort_by, arxiv.SortCriterion.SubmittedDate)
        self.assertIn("submittedDate:[", search_obj.query)

    @patch("app.services.arxiv_service.QueryPlanner.plan_async", new_callable=AsyncMock, return_value=_STUB_PLAN)
    @patch("arxiv.Client")
    def test_fetch_papers_async_diversifies_and_avoids_seen_urls(self, mock_client_cls, _mock_plan):
        import asyncio

        def _run_coro(coro):
            try:
                loop = asyncio.get_event_loop()
                if loop.is_closed():
                    loop = asyncio.new_event_loop()
                    asyncio.set_event_loop(loop)
            except RuntimeError:
                loop = asyncio.new_event_loop()
                asyncio.set_event_loop(loop)
            return loop.run_until_complete(coro)

        mock_client = MagicMock()
        mock_client_cls.return_value = mock_client
        candidate_pool = [
            DummyResult(title=f"Paper {i}", pdf_url=f"https://arxiv.org/pdf/2501.0000{i}v1")
            for i in range(1, 7)
        ]
        mock_client.results.return_value = candidate_pool

        first_batch, _ = _run_coro(
            ArxivService.fetch_papers_async("nerf gaussians", max_results=2, diversify=True)
        )
        self.assertEqual(len(first_batch), 2)
        seen_urls = [p["url"] for p in first_batch]

        # Repeat search excluding first batch -> picks unseen papers from the cached pool
        second_batch, _ = _run_coro(
            ArxivService.fetch_papers_async(
                "nerf gaussians",
                max_results=2,
                diversify=True,
                exclude_urls=seen_urls,
            )
        )
        self.assertEqual(len(second_batch), 2)
        second_urls = {p["url"] for p in second_batch}
        self.assertTrue(second_urls.isdisjoint(set(seen_urls)))


if __name__ == "__main__":
    unittest.main()
