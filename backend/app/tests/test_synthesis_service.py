"""
Unit tests for Phase 3: SynthesisService (Cross-Document Comparative Meta-Synthesis).

Tests cover:
  - _extract_synthesis_json: parsing, markdown code fences, validation
  - _fallback_synthesis: single/multi-paper resilience, empty paper handling
  - SynthesisService.synthesize_async: LLM happy-path and fallback behavior
  - SynthesisService.synthesize: sync shim execution
  - PDFService integration: rendering synthesis section
"""

import asyncio
import json
import os
import unittest
from unittest.mock import AsyncMock, MagicMock, patch

os.environ.setdefault("GROQ_API_KEY", "mock_groq_key_for_testing")

from app.services.synthesis_service import (
    SynthesisService,
    SynthesisResult,
    _extract_synthesis_json,
    _fallback_synthesis,
    _format_papers_for_prompt,
)
from app.services.pdf_service import PDFService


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


class TestSynthesisExtraction(unittest.TestCase):

    def test_valid_json_extraction(self):
        sample = {
            "executive_summary": "Recent advances in RAG combine sparse and dense retrieval.",
            "consensus": ["Dense retrieval improves recall", "Reranking reduces hallucinations"],
            "contrasts": ["Dense methods require more memory vs BM25"],
            "open_gaps": ["Multilingual cross-domain generalization remains challenging"],
        }
        raw = json.dumps(sample)
        result = _extract_synthesis_json(raw)
        self.assertEqual(result["executive_summary"], sample["executive_summary"])
        self.assertEqual(len(result["consensus"]), 2)
        self.assertEqual(len(result["contrasts"]), 1)
        self.assertEqual(len(result["open_gaps"]), 1)

    def test_markdown_fence_stripped(self):
        sample = {
            "executive_summary": "Transformers dominate modern NLP architectures.",
            "consensus": ["Self-attention scales with sequence length"],
            "contrasts": ["Linear vs quadratic attention trade-offs"],
            "open_gaps": ["Extreme long-context reasoning limits"],
        }
        raw = f"```json\n{json.dumps(sample)}\n```"
        result = _extract_synthesis_json(raw)
        self.assertEqual(result["executive_summary"], sample["executive_summary"])

    def test_missing_summary_raises_value_error(self):
        raw = json.dumps({"consensus": ["Some consensus"]})
        with self.assertRaises(ValueError):
            _extract_synthesis_json(raw)

    def test_non_json_raises_value_error(self):
        with self.assertRaises(ValueError):
            _extract_synthesis_json("Plain text with no JSON object")


class TestFallbackSynthesis(unittest.TestCase):

    def test_empty_papers_returns_minimal_result(self):
        fallback = _fallback_synthesis([], "test query")
        self.assertIn("No papers available", fallback["executive_summary"])
        self.assertEqual(fallback["consensus"], [])

    def test_single_paper_fallback(self):
        papers = [
            {
                "title": "Solo Research Paper",
                "category": "cs.AI",
                "summary": {"tldr": "A novel solo finding in artificial intelligence."},
            }
        ]
        fallback = _fallback_synthesis(papers, "artificial intelligence")
        self.assertIn("Solo Research Paper", fallback["executive_summary"])
        self.assertTrue(len(fallback["consensus"]) >= 1)
        self.assertTrue(len(fallback["contrasts"]) >= 1)
        self.assertTrue(len(fallback["open_gaps"]) >= 1)

    def test_multi_paper_fallback(self):
        papers = [
            {"title": "Paper A", "category": "cs.CL", "summary": {"tldr": "TLDR A"}},
            {"title": "Paper B", "category": "cs.CL", "summary": {"tldr": "TLDR B"}},
        ]
        fallback = _fallback_synthesis(papers, "NLP query")
        self.assertIn("Paper A", fallback["executive_summary"])
        self.assertTrue(len(fallback["consensus"]) >= 1)
        self.assertTrue(len(fallback["contrasts"]) >= 1)


class TestSynthesisServiceAsync(unittest.TestCase):

    def _make_mock_response(self, content_dict: dict):
        content_mock = MagicMock()
        content_mock.message.content = json.dumps(content_dict)
        response_mock = MagicMock()
        response_mock.choices = [content_mock]
        return response_mock

    def test_empty_papers_returns_none(self):
        result = _run(SynthesisService.synthesize_async([], "test query"))
        self.assertIsNone(result)

    @patch("app.services.synthesis_service._get_async_client")
    def test_happy_path_returns_structured_synthesis(self, mock_get_client):
        expected = {
            "executive_summary": "Both papers address reinforcement learning from human feedback.",
            "consensus": ["Direct alignment avoids reward model collapse"],
            "contrasts": ["DPO is simpler to train than PPO"],
            "open_gaps": ["Safety alignment on multilingual reasoning benchmarks"],
        }
        mock_client = AsyncMock()
        mock_client.chat.completions.create = AsyncMock(
            return_value=self._make_mock_response(expected)
        )
        mock_get_client.return_value = mock_client

        papers = [
            {
                "title": "Direct Preference Optimization",
                "authors": ["Rafailov et al."],
                "published": "2023-05-29",
                "category": "cs.LG",
                "summary": {"tldr": "DPO aligns language models without explicit reward modeling."},
            }
        ]

        result = _run(SynthesisService.synthesize_async(papers, "RLHF alignment"))
        self.assertIsNotNone(result)
        self.assertEqual(result["executive_summary"], expected["executive_summary"])
        self.assertEqual(result["consensus"], expected["consensus"])

    @patch("app.services.synthesis_service._get_async_client")
    def test_llm_failure_returns_fallback_synthesis(self, mock_get_client):
        mock_client = AsyncMock()
        mock_client.chat.completions.create = AsyncMock(
            side_effect=RuntimeError("Groq synthesis API rate limit or outage")
        )
        mock_get_client.return_value = mock_client

        papers = [
            {
                "title": "Robustness Paper",
                "authors": ["Author"],
                "published": "2026-01-01",
                "category": "cs.CR",
                "summary": {"tldr": "System resilience under adversarial attacks."},
            }
        ]

        result = _run(SynthesisService.synthesize_async(papers, "adversarial robustness"))
        self.assertIsNotNone(result)
        self.assertIn("Robustness Paper", result["executive_summary"])
        self.assertTrue(len(result["consensus"]) >= 1)

    @patch("app.services.synthesis_service.SynthesisService.synthesize_async")
    def test_sync_shim_delegates_to_async(self, mock_async):
        expected = SynthesisResult(
            executive_summary="Sync test summary",
            consensus=["Point A"],
            contrasts=["Point B"],
            open_gaps=["Point C"],
        )
        mock_async.return_value = expected

        papers = [{"title": "Test Paper", "summary": {"tldr": "TLDR"}}]
        result = SynthesisService.synthesize(papers, "query")
        self.assertEqual(result, expected)


class TestPDFWithSynthesis(unittest.TestCase):

    def test_pdf_generation_with_synthesis_succeeds(self):
        papers = [
            {
                "title": "Synthesis Test Paper",
                "authors": ["Test Author"],
                "published": "2026-01-01",
                "category": "cs.AI",
                "url": "https://arxiv.org/abs/2601.00000",
                "summary": {
                    "tldr": "A paper tested with cross-synthesis.",
                    "key_contributions": ["Contribution A"],
                    "methods": ["Method A"],
                    "results": ["Result A"],
                    "why_it_matters": "Matters",
                    "citation": "Author 2026",
                },
            }
        ]
        synthesis = {
            "executive_summary": "Comprehensive analysis of modern deep learning breakthroughs.",
            "consensus": ["Transformers represent the current state-of-the-art across modalities."],
            "contrasts": ["Dense vs Sparse MoE architectures exhibit trade-offs in GPU memory."],
            "open_gaps": ["Long-tail reasoning accuracy under distribution shifts."],
        }

        os.makedirs("data", exist_ok=True)
        pdf_name = PDFService.generate(papers, "deep learning", synthesis=synthesis)
        self.assertIsNotNone(pdf_name)
        pdf_path = os.path.join("data", pdf_name)
        self.assertTrue(os.path.exists(pdf_path))
        self.assertGreater(os.path.getsize(pdf_path), 1000)

        # Cleanup generated test PDF
        try:
            os.remove(pdf_path)
        except OSError:
            pass


if __name__ == "__main__":
    unittest.main()
