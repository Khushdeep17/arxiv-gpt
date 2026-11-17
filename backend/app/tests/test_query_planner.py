"""
Unit tests for Phase 2: QueryPlanner (Autonomous Query Decomposer).

Tests cover:
  - plan_to_arxiv_query: correct boolean arXiv query string assembly
  - _extract_plan_json:  valid JSON parsing + field validation/clamping
  - QueryPlanner.plan_async: LLM happy-path and graceful degradation
  - ArxivService integration: fetch_papers_async uses the planner
"""

import asyncio
import json
import os
import unittest
from unittest.mock import AsyncMock, MagicMock, patch

os.environ.setdefault("GROQ_API_KEY", "mock_groq_key_for_testing")

from app.services.query_planner import (
    QueryPlanner,
    QueryPlan,
    _extract_plan_json,
    _fallback_plan,
    plan_to_arxiv_query,
    INTENT_VALUES,
)
from app.services.arxiv_service import ArxivService


# ---------------------------------------------------------------------------
# Helper: run a coroutine in test context
# ---------------------------------------------------------------------------
def _run(coro):
    return asyncio.get_event_loop().run_until_complete(coro)


# ---------------------------------------------------------------------------
# plan_to_arxiv_query
# ---------------------------------------------------------------------------
class TestPlanToArxivQuery(unittest.TestCase):

    def test_both_terms_and_cats(self):
        plan = QueryPlan(
            arxiv_categories=["cs.CL", "cs.AI"],
            search_terms=["RLHF", "reward modeling"],
            intent="overview",
        )
        result = plan_to_arxiv_query(plan)
        self.assertIn('"RLHF"', result)
        self.assertIn('"reward modeling"', result)
        self.assertIn("cat:cs.CL", result)
        self.assertIn("cat:cs.AI", result)
        # Should have AND connector
        self.assertIn(" AND ", result)

    def test_terms_only(self):
        plan = QueryPlan(arxiv_categories=[], search_terms=["transformers"], intent="overview")
        result = plan_to_arxiv_query(plan)
        self.assertIn('"transformers"', result)
        self.assertNotIn("cat:", result)

    def test_cats_only(self):
        plan = QueryPlan(arxiv_categories=["cs.RO"], search_terms=[], intent="overview")
        result = plan_to_arxiv_query(plan)
        self.assertIn("cat:cs.RO", result)
        self.assertNotIn('"', result)

    def test_empty_plan_returns_default(self):
        plan = QueryPlan(arxiv_categories=[], search_terms=[], intent="overview")
        result = plan_to_arxiv_query(plan)
        self.assertEqual(result, "cs.AI")


# ---------------------------------------------------------------------------
# _extract_plan_json
# ---------------------------------------------------------------------------
class TestExtractPlanJson(unittest.TestCase):

    def test_valid_plan(self):
        raw = json.dumps({
            "arxiv_categories": ["cs.CL", "cs.AI"],
            "search_terms": ["RAG", "retrieval augmented generation"],
            "intent": "overview",
        })
        plan = _extract_plan_json(raw)
        self.assertEqual(plan["arxiv_categories"], ["cs.CL", "cs.AI"])
        self.assertEqual(plan["search_terms"], ["RAG", "retrieval augmented generation"])
        self.assertEqual(plan["intent"], "overview")

    def test_markdown_fence_stripped(self):
        raw = "```json\n{\"arxiv_categories\":[\"cs.CV\"],\"search_terms\":[\"ViT\"],\"intent\":\"latest_research\"}\n```"
        plan = _extract_plan_json(raw)
        self.assertEqual(plan["arxiv_categories"], ["cs.CV"])
        self.assertEqual(plan["intent"], "latest_research")

    def test_invalid_intent_defaults_to_overview(self):
        raw = json.dumps({
            "arxiv_categories": ["cs.AI"],
            "search_terms": ["AI"],
            "intent": "INVALID_INTENT_VALUE",
        })
        plan = _extract_plan_json(raw)
        self.assertEqual(plan["intent"], "overview")

    def test_too_many_categories_clamped_to_4(self):
        raw = json.dumps({
            "arxiv_categories": ["cs.AI", "cs.CL", "cs.CV", "cs.LG", "cs.RO", "cs.SD"],
            "search_terms": ["deep learning"],
            "intent": "overview",
        })
        plan = _extract_plan_json(raw)
        self.assertLessEqual(len(plan["arxiv_categories"]), 4)

    def test_empty_categories_defaults_to_cs_ai(self):
        raw = json.dumps({
            "arxiv_categories": [],
            "search_terms": ["something"],
            "intent": "overview",
        })
        plan = _extract_plan_json(raw)
        self.assertEqual(plan["arxiv_categories"], ["cs.AI"])

    def test_invalid_json_raises(self):
        with self.assertRaises(Exception):
            _extract_plan_json("not json at all {{{")


# ---------------------------------------------------------------------------
# _fallback_plan
# ---------------------------------------------------------------------------
class TestFallbackPlan(unittest.TestCase):

    def test_fallback_uses_query_as_term(self):
        plan = _fallback_plan("my raw query")
        self.assertEqual(plan["search_terms"], ["my raw query"])
        self.assertEqual(plan["arxiv_categories"], ["cs.AI"])
        self.assertEqual(plan["intent"], "overview")


# ---------------------------------------------------------------------------
# QueryPlanner.plan_async (async tests)
# ---------------------------------------------------------------------------
class TestQueryPlannerAsync(unittest.TestCase):

    def _make_mock_response(self, plan_dict: dict):
        """Build a minimal mock that mimics the Groq response structure."""
        content_mock = MagicMock()
        content_mock.message.content = json.dumps(plan_dict)
        response_mock = MagicMock()
        response_mock.choices = [content_mock]
        return response_mock

    @patch("app.services.query_planner._get_async_client")
    def test_happy_path_returns_structured_plan(self, mock_get_client):
        expected = {
            "arxiv_categories": ["cs.CL", "cs.AI"],
            "search_terms": ["large language models", "LLM fine-tuning"],
            "intent": "latest_research",
        }
        mock_client = AsyncMock()
        mock_client.chat.completions.create = AsyncMock(
            return_value=self._make_mock_response(expected)
        )
        mock_get_client.return_value = mock_client

        plan = _run(QueryPlanner.plan_async("latest LLM fine-tuning research"))

        self.assertEqual(plan["arxiv_categories"], ["cs.CL", "cs.AI"])
        self.assertIn("large language models", plan["search_terms"])
        self.assertEqual(plan["intent"], "latest_research")

    @patch("app.services.query_planner._get_async_client")
    def test_llm_failure_returns_fallback(self, mock_get_client):
        mock_client = AsyncMock()
        mock_client.chat.completions.create = AsyncMock(
            side_effect=RuntimeError("Groq API quota exhausted")
        )
        mock_get_client.return_value = mock_client

        plan = _run(QueryPlanner.plan_async("some query"))

        # Fallback: original query preserved, default category
        self.assertEqual(plan["search_terms"], ["some query"])
        self.assertEqual(plan["arxiv_categories"], ["cs.AI"])

    @patch("app.services.query_planner._get_async_client")
    def test_malformed_json_returns_fallback(self, mock_get_client):
        content_mock = MagicMock()
        content_mock.message.content = "Sorry, I cannot help with that."
        response_mock = MagicMock()
        response_mock.choices = [content_mock]

        mock_client = AsyncMock()
        mock_client.chat.completions.create = AsyncMock(return_value=response_mock)
        mock_get_client.return_value = mock_client

        plan = _run(QueryPlanner.plan_async("robotics manipulation"))
        # Should fall back gracefully, not crash
        self.assertIn("search_terms", plan)
        self.assertIn("arxiv_categories", plan)

    @patch("app.services.query_planner._get_async_client")
    def test_all_valid_intents_accepted(self, mock_get_client):
        for intent in INTENT_VALUES:
            payload = {
                "arxiv_categories": ["cs.AI"],
                "search_terms": ["test"],
                "intent": intent,
            }
            content_mock = MagicMock()
            content_mock.message.content = json.dumps(payload)
            response_mock = MagicMock()
            response_mock.choices = [content_mock]

            mock_client = AsyncMock()
            mock_client.chat.completions.create = AsyncMock(return_value=response_mock)
            mock_get_client.return_value = mock_client

            plan = _run(QueryPlanner.plan_async(f"query about {intent}"))
            self.assertEqual(plan["intent"], intent, f"Intent '{intent}' should be accepted")


# ---------------------------------------------------------------------------
# ArxivService.fetch_papers_async — integration with QueryPlanner
# ---------------------------------------------------------------------------
class TestArxivServicePhase2(unittest.TestCase):

    def setUp(self):
        ArxivService._cached_search.cache_clear()

    def tearDown(self):
        ArxivService._cached_search.cache_clear()

    @patch("app.services.arxiv_service.ArxivService._cached_search")
    @patch("app.services.query_planner.QueryPlanner.plan_async")
    def test_fetch_papers_async_uses_planner_query(self, mock_plan_async, mock_cached_search):
        """fetch_papers_async must call the planner and pass its output to arXiv search."""
        from app.services.query_planner import QueryPlan

        mock_plan_async.return_value = QueryPlan(
            arxiv_categories=["cs.CL"],
            search_terms=["attention mechanism"],
            intent="overview",
        )
        mock_cached_search.return_value = (
            [{
                "title": "Attention Is All You Need",
                "summary": "Transformer abstract",
                "url": "https://arxiv.org/pdf/1706.03762",
                "authors": ["Vaswani"],
                "published": "2017-06-12",
                "category": "cs.CL",
            }],
            '("attention mechanism") AND (cat:cs.CL)',
        )

        papers, oq = _run(ArxivService.fetch_papers_async("attention in NLP", max_results=1))

        # Planner was consulted
        mock_plan_async.assert_called_once_with("attention in NLP")
        # arXiv search received planner's output, not raw query
        called_query = mock_cached_search.call_args[0][0]
        self.assertIn("attention mechanism", called_query)
        self.assertIn("cat:cs.CL", called_query)
        # Papers returned correctly
        self.assertEqual(len(papers), 1)
        self.assertEqual(papers[0]["title"], "Attention Is All You Need")
        # optimized_query returned
        self.assertIn("attention mechanism", oq)

    @patch("app.services.arxiv_service.ArxivService._cached_search")
    @patch("app.services.query_planner.QueryPlanner.plan_async")
    def test_fetch_papers_async_arxiv_failure_returns_empty(self, mock_plan_async, mock_cached_search):
        """arXiv network failure must return empty list, not propagate exception."""
        from app.services.query_planner import QueryPlan

        mock_plan_async.return_value = QueryPlan(
            arxiv_categories=["cs.AI"], search_terms=["test"], intent="overview"
        )
        mock_cached_search.side_effect = ConnectionError("arXiv is down")

        papers, oq = _run(ArxivService.fetch_papers_async("test query"))

        self.assertEqual(papers, [])
        self.assertIsInstance(oq, str)   # optimized_query still returned


if __name__ == "__main__":
    unittest.main()
