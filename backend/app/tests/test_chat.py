"""
Unit tests for Phase 5: Conversational Working Memory & Q&A Service.

Tests cover:
  - ChatService.get_search_or_404 authorization checks
  - ChatService.ask_question_async (working memory prompt construction & persistence)
  - Citation extraction from assistant response
  - Multi-turn conversation history retrieval
  - FastAPI Route endpoints:
      POST /search/{search_id}/chat
      GET /search/{search_id}/chat
"""

import asyncio
import os
import unittest
import uuid
from unittest.mock import AsyncMock, MagicMock, patch
from starlette.testclient import TestClient
from sqlalchemy.orm import sessionmaker

os.environ.setdefault("GROQ_API_KEY", "mock_groq_key_for_testing")
os.environ.setdefault("JWT_SECRET_KEY", "mock_test_jwt_secret_key_for_chat_suite_32b!")

from app.db.base import Base
from app.db.session import get_db
from app.models.db_models import User, Search, Paper, SearchPaper, Summary, ChatMessage
from app.main import app as fastapi_app
from app.services.chat_service import ChatService, _extract_citations
from app.core.security import create_access_token, hash_password
from app.tests.db_test_utils import create_test_engine, safe_clean_test_tables, safe_teardown_test_db


def _run(coro):
    return asyncio.get_event_loop().run_until_complete(coro)


class TestChatService(unittest.TestCase):

    @classmethod
    def setUpClass(cls):
        cls.test_engine = create_test_engine()
        Base.metadata.create_all(cls.test_engine)
        cls.TestSession = sessionmaker(autocommit=False, autoflush=False, bind=cls.test_engine)

        def override_get_db():
            db = cls.TestSession()
            try:
                yield db
            finally:
                db.close()

        fastapi_app.dependency_overrides[get_db] = override_get_db
        cls.client = TestClient(fastapi_app)

    @classmethod
    def tearDownClass(cls):
        fastapi_app.dependency_overrides.pop(get_db, None)
        if cls.test_engine is not None:
            safe_teardown_test_db(cls.test_engine)

    def setUp(self):
        self.db = self.TestSession()

    def tearDown(self):
        self.db.rollback()
        safe_clean_test_tables(self.db, self.test_engine)
        self.db.close()

    def _seed_search(self, user_id=None):
        search = Search(
            query="quantum machine learning",
            user_id=user_id,
            synthesis={
                "executive_summary": "Quantum algorithms speed up kernel methods.",
                "consensus": ["Quantum state preparation is a bottleneck"],
                "contrasts": ["Variational vs fault-tolerant architectures"],
                "open_gaps": ["Barren plateau mitigation"],
            },
        )
        self.db.add(search)
        self.db.flush()

        paper = Paper(
            title="Quantum Support Vector Machines",
            authors=["Alice Physicist", "Bob Quantum"],
            published="2026-02-01",
            category="quant-ph",
            url="https://arxiv.org/abs/2602.00001",
            abstract="We introduce a quantum kernel SVM with exponential speedup.",
        )
        self.db.add(paper)
        self.db.flush()

        summary = Summary(
            paper_id=paper.id,
            model_name="openai/gpt-oss-120b",
            prompt_version="v1.0",
            tldr="Quantum SVM achieves exponential speedup on dense vectors.",
            key_contributions=["Novel quantum kernel construction"],
            methods=["Variational quantum circuits"],
            results=["99% fidelity on benchmark"],
            why_it_matters="Pioneers practical quantum ML",
            citation="Physicist et al., 2026",
        )
        self.db.add(summary)

        sp = SearchPaper(search_id=search.id, paper_id=paper.id, rank=1)
        self.db.add(sp)
        self.db.commit()
        self.db.refresh(search)
        return search

    def test_citation_extractor_matches_paper_titles_and_authors(self):
        papers = [
            {
                "title": "Quantum Support Vector Machines",
                "authors": ["Physicist", "Quantum"],
                "published": "2026-02-01",
                "summary": {"citation": "Physicist et al., 2026"},
            }
        ]
        text_with_ref = "As demonstrated in Paper 1 and by Physicist, quantum kernels reduce training time."
        citations = _extract_citations(text_with_ref, papers)
        self.assertEqual(len(citations), 1)
        self.assertEqual(citations[0], "Physicist et al., 2026")

    def test_search_not_found_raises_404(self):
        random_id = uuid.uuid4()
        from fastapi import HTTPException
        with self.assertRaises(HTTPException) as cm:
            ChatService.get_search_or_404(self.db, random_id)
        self.assertEqual(cm.exception.status_code, 404)

    def test_cross_user_isolation_raises_403(self):
        owner_id = uuid.uuid4()
        intruder_id = uuid.uuid4()
        search = self._seed_search(user_id=owner_id)

        from fastapi import HTTPException
        with self.assertRaises(HTTPException) as cm:
            ChatService.get_search_or_404(self.db, search.id, user_id=intruder_id)
        self.assertEqual(cm.exception.status_code, 403)

    @patch("app.services.chat_service._get_async_client")
    def test_ask_question_creates_both_messages_and_persists(self, mock_get_client):
        search = self._seed_search()

        content_mock = MagicMock()
        content_mock.message.content = "According to Paper 1, quantum SVMs provide exponential speedup over classical kernels."
        response_mock = MagicMock()
        response_mock.choices = [content_mock]

        mock_client = AsyncMock()
        mock_client.chat.completions.create = AsyncMock(return_value=response_mock)
        mock_get_client.return_value = mock_client

        assistant_msg = _run(
            ChatService.ask_question_async(
                db=self.db,
                search_id=search.id,
                user_message="What are the key advantages of Paper 1?",
            )
        )

        self.assertIsNotNone(assistant_msg.id)
        self.assertEqual(assistant_msg.role, "assistant")
        self.assertIn("exponential speedup", assistant_msg.content)
        self.assertTrue(len(assistant_msg.citations) >= 1)

        # Confirm 2 messages exist in history (1 user, 1 assistant)
        history = ChatService.get_chat_history(self.db, search.id)
        self.assertEqual(len(history), 2)
        self.assertEqual(history[0].role, "user")
        self.assertEqual(history[0].content, "What are the key advantages of Paper 1?")
        self.assertEqual(history[1].role, "assistant")

    @patch("app.services.chat_service._get_async_client")
    def test_llm_failure_provides_resilient_fallback_answer(self, mock_get_client):
        search = self._seed_search()

        mock_client = AsyncMock()
        mock_client.chat.completions.create = AsyncMock(side_effect=RuntimeError("Groq service temporarily offline"))
        mock_get_client.return_value = mock_client

        assistant_msg = _run(
            ChatService.ask_question_async(
                db=self.db,
                search_id=search.id,
                user_message="Explain the mathematical formulation.",
            )
        )

        self.assertIsNotNone(assistant_msg.id)
        self.assertEqual(assistant_msg.role, "assistant")
        self.assertIn("quantum machine learning", assistant_msg.content)

    @patch("app.services.chat_service._get_async_client")
    def test_api_post_and_get_chat_endpoints(self, mock_get_client):
        search = self._seed_search()

        content_mock = MagicMock()
        content_mock.message.content = "Paper 1 uses variational circuits for high dimensional classification."
        response_mock = MagicMock()
        response_mock.choices = [content_mock]

        mock_client = AsyncMock()
        mock_client.chat.completions.create = AsyncMock(return_value=response_mock)
        mock_get_client.return_value = mock_client

        # POST /search/{search_id}/chat
        res = self.client.post(
            f"/search/{search.id}/chat",
            json={"message": "Can you summarize the architecture?"},
        )
        self.assertEqual(res.status_code, 200)
        data = res.json()
        self.assertEqual(data["role"], "assistant")
        self.assertEqual(data["search_id"], str(search.id))
        self.assertIn("variational circuits", data["content"])

        # GET /search/{search_id}/chat
        history_res = self.client.get(f"/search/{search.id}/chat")
        self.assertEqual(history_res.status_code, 200)
        history_data = history_res.json()
        self.assertEqual(len(history_data), 2)
        self.assertEqual(history_data[0]["role"], "user")
        self.assertEqual(history_data[1]["role"], "assistant")


if __name__ == "__main__":
    unittest.main()
