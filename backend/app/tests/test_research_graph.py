"""
Unit tests for Phase 4: ResearchGraph & Agentic State Machine.

Tests cover:
  - Happy path: Plan -> Fetch -> Evaluate -> Summarize -> Synthesize -> Persist
  - Cyclic loop: Failure triggers Refine Query -> Fetch -> Proceed
  - Max iterations safety boundary (no infinite loop)
  - Execution trace structure and timing verification
"""

import asyncio
import os
import unittest
from unittest.mock import AsyncMock, MagicMock, patch

os.environ.setdefault("GROQ_API_KEY", "mock_groq_key_for_testing")

from app.agent.research_graph import ResearchGraph, AgentState
from app.services.query_planner import QueryPlan


def _run(coro):
    try:
        loop = asyncio.get_event_loop()
        if loop.is_closed():
            loop = asyncio.new_event_loop()
            asyncio.set_event_loop(loop)
    except RuntimeError:
        loop = asyncio.new_event_loop()
        asyncio.set_event_loop(loop)
    return loop.run_until_complete(coro)


class TestResearchGraph(unittest.TestCase):

    def _sample_paper(self, title="Graph Neural Networks for Molecules"):
        return {
            "title": title,
            "authors": ["Test Author"],
            "published": "2026-01-01",
            "category": "cs.LG",
            "url": "https://arxiv.org/abs/2601.11111",
            "summary": "GNN representations for molecular property prediction.",
        }

    def _sample_summary(self):
        return {
            "tldr": "GNN molecular prediction.",
            "key_contributions": ["Contribution 1"],
            "methods": ["Message passing"],
            "results": ["95% AUC"],
            "why_it_matters": "Accelerates drug discovery",
            "citation": "Author et al., 2026",
        }

    @patch("app.agent.research_graph.QueryPlanner.plan_async")
    @patch("app.agent.research_graph.ArxivService.fetch_papers_async")
    @patch("app.agent.research_graph.SummarizerService.summarize_async")
    @patch("app.agent.research_graph.SynthesisService.synthesize_async")
    def test_happy_path_execution_trace(
        self,
        mock_synthesize,
        mock_summarize,
        mock_fetch,
        mock_plan,
    ):
        """Happy path traverses all state machine nodes in expected sequence."""
        mock_plan.return_value = QueryPlan(
            arxiv_categories=["cs.LG"],
            search_terms=["GNN"],
            intent="overview",
        )
        mock_fetch.return_value = ([self._sample_paper()], '("GNN") AND (cat:cs.LG)')
        mock_summarize.return_value = self._sample_summary()
        mock_synthesize.return_value = {
            "executive_summary": "Graph neural networks meta-review.",
            "consensus": ["GNNs capture topology"],
            "contrasts": ["Scalability trade-offs"],
            "open_gaps": ["OOD generalization"],
        }

        state = _run(
            ResearchGraph.run(
                raw_query="GNN molecules",
                max_results=1,
                generate_pdf=False,
                generate_synthesis=True,
                max_iterations=2,
            )
        )

        self.assertEqual(len(state["enriched_papers"]), 1)
        self.assertIsNotNone(state["synthesis"])
        self.assertEqual(state["iteration"], 1)

        # Check execution trace sequence
        trace_nodes = [step["node"] for step in state["execution_trace"]]
        self.assertIn("plan_query", trace_nodes)
        self.assertIn("fetch_papers", trace_nodes)
        self.assertIn("evaluate_relevance", trace_nodes)
        self.assertIn("parallel_summarize", trace_nodes)
        self.assertIn("cross_synthesis", trace_nodes)
        self.assertIn("persist_and_export", trace_nodes)

        # Ensure durations are positive numbers
        for step in state["execution_trace"]:
            self.assertGreaterEqual(step["duration_ms"], 0.0)

    @patch("app.agent.research_graph.QueryPlanner.plan_async")
    @patch("app.agent.research_graph.ArxivService.fetch_papers_async")
    @patch("app.agent.research_graph.SummarizerService.summarize_async")
    @patch("app.agent.research_graph.SynthesisService.synthesize_async")
    def test_synthesis_skipped_by_default(
        self,
        mock_synthesize,
        mock_summarize,
        mock_fetch,
        mock_plan,
    ):
        """When generate_synthesis=False, synthesis step is omitted from execution."""
        mock_plan.return_value = QueryPlan(
            arxiv_categories=["cs.LG"],
            search_terms=["GNN"],
            intent="overview",
        )
        mock_fetch.return_value = ([self._sample_paper()], '("GNN") AND (cat:cs.LG)')
        mock_summarize.return_value = self._sample_summary()

        state = _run(
            ResearchGraph.run(
                raw_query="GNN molecules",
                max_results=1,
                generate_pdf=False,
                generate_synthesis=False,
                max_iterations=2,
            )
        )

        self.assertEqual(len(state["enriched_papers"]), 1)
        self.assertIsNone(state["synthesis"])
        mock_synthesize.assert_not_called()

        trace_nodes = [step["node"] for step in state["execution_trace"]]
        self.assertNotIn("cross_synthesis", trace_nodes)

    @patch("app.agent.research_graph.QueryPlanner.plan_async")
    @patch("app.agent.research_graph.ArxivService.fetch_papers_async")
    @patch("app.agent.research_graph.QueryPlanner.refine_query_async")
    @patch("app.agent.research_graph.SummarizerService.summarize_async")
    @patch("app.agent.research_graph.SynthesisService.synthesize_async")
    def test_cyclic_self_correction_on_zero_results(
        self,
        mock_synthesize,
        mock_summarize,
        mock_refine,
        mock_fetch,
        mock_plan,
    ):
        """
        When first fetch returns 0 papers, evaluator fails and routes
        to refine_query_node, which relaxes the query and retries.
        """
        mock_plan.return_value = QueryPlan(
            arxiv_categories=["cs.AI"],
            search_terms=["obscure topic 9999"],
            intent="overview",
        )
        # Iteration 1 returns empty; Iteration 2 returns a recovered paper
        mock_fetch.side_effect = [
            ([], '("obscure topic 9999") AND (cat:cs.AI)'),
            ([self._sample_paper(title="Recovered After Refinement")], '(obscure topic) AND (cat:cs.AI)'),
        ]
        mock_refine.return_value = "(obscure topic) AND (cat:cs.AI)"
        mock_summarize.return_value = self._sample_summary()
        mock_synthesize.return_value = {
            "executive_summary": "Recovered search summary",
            "consensus": ["Point"],
            "contrasts": ["Point"],
            "open_gaps": ["Point"],
        }

        state = _run(
            ResearchGraph.run(
                raw_query="obscure topic 9999",
                max_results=1,
                generate_pdf=False,
                max_iterations=2,
            )
        )

        # Confirms loop incremented iteration to 2
        self.assertEqual(state["iteration"], 2)
        self.assertEqual(len(state["enriched_papers"]), 1)
        self.assertEqual(state["enriched_papers"][0]["title"], "Recovered After Refinement")

        # Trace must contain refine_query step
        trace_nodes = [step["node"] for step in state["execution_trace"]]
        self.assertIn("refine_query", trace_nodes)
        mock_refine.assert_called_once()

    @patch("app.agent.research_graph.QueryPlanner.plan_async")
    @patch("app.agent.research_graph.ArxivService.fetch_papers_async")
    @patch("app.agent.research_graph.QueryPlanner.refine_query_async")
    def test_max_iterations_terminates_gracefully(
        self,
        mock_refine,
        mock_fetch,
        mock_plan,
    ):
        """
        When all iterations fail to return papers, graph terminates
        safely at max_iterations without infinite looping.
        """
        mock_plan.return_value = QueryPlan(
            arxiv_categories=["cs.AI"],
            search_terms=["impossible query"],
            intent="overview",
        )
        mock_fetch.return_value = ([], "impossible query")
        mock_refine.return_value = "relaxed impossible query"

        state = _run(
            ResearchGraph.run(
                raw_query="impossible query",
                max_results=1,
                generate_pdf=False,
                max_iterations=2,
            )
        )

        self.assertEqual(state["iteration"], 2)
        self.assertEqual(state["enriched_papers"], [])
        self.assertIsNone(state["synthesis"])

        # Trace finishes with persist_and_export
        trace_nodes = [step["node"] for step in state["execution_trace"]]
        self.assertEqual(trace_nodes[-1], "persist_and_export")


if __name__ == "__main__":
    unittest.main()
