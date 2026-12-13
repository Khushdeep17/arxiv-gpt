"""Security hardening regression tests for arXiv-GPT."""

import asyncio
import json
import os
import tempfile
import unittest
import uuid
from types import SimpleNamespace
from unittest.mock import AsyncMock, MagicMock, patch

import httpx
from groq import APIConnectionError, AuthenticationError
from sqlalchemy.orm import sessionmaker
from starlette.testclient import TestClient

os.environ.setdefault("GROQ_API_KEY", "mock_groq_key_for_testing")
os.environ.setdefault("JWT_SECRET_KEY", "mock_test_jwt_secret_key_hardening_suite_32b!")

from app.core.config import settings
from app.core.security import create_access_token, hash_password
from app.db.base import Base
from app.db.session import get_db
from app.main import app as fastapi_app
from app.models import db_models
from app.services.job_service import JobService
from app.services.pdf_service import PDFService
from app.services.query_planner import QueryPlanner
from app.services.summarizer_service import SummarizerService
from app.services.synthesis_service import SynthesisService
from app.tests.db_test_utils import (
    create_test_engine,
    safe_clean_test_tables,
    safe_teardown_test_db,
)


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


def _make_groq_401_error() -> AuthenticationError:
    req = httpx.Request("POST", "https://api.groq.com/openai/v1/chat/completions")
    resp = httpx.Response(401, request=req)
    return AuthenticationError(
        "Error code: 401 - {'error': {'message': 'Invalid API Key', 'code': 'invalid_api_key'}}",
        response=resp,
        body={"error": {"message": "Invalid API Key", "code": "invalid_api_key"}},
    )


class TestResearchJobAccessControl(unittest.TestCase):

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
        try:
            fastapi_app.dependency_overrides.pop(get_db, None)
        finally:
            safe_teardown_test_db(cls.test_engine)

    def tearDown(self):
        JobService._jobs.clear()
        session = self.TestSession()
        try:
            safe_clean_test_tables(session, self.test_engine)
        finally:
            session.close()

    def _create_user(self, email: str) -> tuple[uuid.UUID, str]:
        uid = uuid.uuid4()
        session = self.TestSession()
        try:
            session.add(
                db_models.User(
                    id=uid,
                    email=email,
                    hashed_password=hash_password("Password123!"),
                    is_active=True,
                )
            )
            session.commit()
        finally:
            session.close()
        return uid, create_access_token(subject=str(uid))

    def test_owned_job_allows_owner_and_blocks_anonymous_or_other_users(self):
        owner_id, owner_token = self._create_user("job_owner@example.com")
        _, other_token = self._create_user("job_stranger@example.com")

        job_id = str(uuid.uuid4())
        JobService._jobs[job_id] = {
            "job_id": job_id,
            "user_id": str(owner_id),
            "status": "COMPLETED",
            "stage": "COMPLETE",
            "progress": 100,
            "message": "Done",
            "result": {"query": "secret query", "papers": []},
            "error": None,
            "created_at": 1000.0,
            "updated_at": 1001.0,
        }

        # Anonymous caller rejected (401) on both poll and SSE stream
        anon_poll = self.client.get(f"/api/v1/research/jobs/{job_id}")
        self.assertEqual(anon_poll.status_code, 401)
        anon_stream = self.client.get(f"/api/v1/research/jobs/{job_id}/stream")
        self.assertEqual(anon_stream.status_code, 401)

        # Other authenticated user rejected (403) on both poll and SSE stream
        other_headers = {"Authorization": f"Bearer {other_token}"}
        other_poll = self.client.get(f"/api/v1/research/jobs/{job_id}", headers=other_headers)
        self.assertEqual(other_poll.status_code, 403)
        other_stream = self.client.get(f"/api/v1/research/jobs/{job_id}/stream", headers=other_headers)
        self.assertEqual(other_stream.status_code, 403)

        # Owner succeeds on both poll and SSE stream
        owner_headers = {"Authorization": f"Bearer {owner_token}"}
        owner_poll = self.client.get(f"/api/v1/research/jobs/{job_id}", headers=owner_headers)
        self.assertEqual(owner_poll.status_code, 200)
        self.assertEqual(owner_poll.json()["result"]["query"], "secret query")

        owner_stream = self.client.get(f"/api/v1/research/jobs/{job_id}/stream", headers=owner_headers)
        self.assertEqual(owner_stream.status_code, 200)
        self.assertIn("event: complete", owner_stream.text)
        self.assertNotIn("user_id", owner_stream.text)

    def test_guest_job_remains_accessible_without_auth(self):
        job_id = str(uuid.uuid4())
        JobService._jobs[job_id] = {
            "job_id": job_id,
            "user_id": None,
            "status": "COMPLETED",
            "stage": "COMPLETE",
            "progress": 100,
            "message": "Guest done",
            "result": {"query": "guest query", "papers": []},
            "error": None,
            "created_at": 1000.0,
            "updated_at": 1001.0,
        }

        poll_res = self.client.get(f"/api/v1/research/jobs/{job_id}")
        self.assertEqual(poll_res.status_code, 200)
        self.assertEqual(poll_res.json()["status"], "COMPLETED")

        stream_res = self.client.get(f"/api/v1/research/jobs/{job_id}/stream")
        self.assertEqual(stream_res.status_code, 200)
        self.assertIn("event: complete", stream_res.text)

    def test_redis_cached_owned_job_still_enforces_ownership(self):
        owner_id, _ = self._create_user("redis_job_owner@example.com")
        _, other_token = self._create_user("redis_job_other@example.com")

        job_id = str(uuid.uuid4())
        cached_job = {
            "job_id": job_id,
            "user_id": str(owner_id),
            "status": "COMPLETED",
            "stage": "COMPLETE",
            "progress": 100,
            "message": "From Redis",
            "result": {"papers": []},
            "error": None,
            "created_at": 1000.0,
            "updated_at": 1001.0,
        }

        with patch("app.services.job_service.cache_get", new_callable=AsyncMock, return_value=cached_job):
            res = self.client.get(
                f"/api/v1/research/jobs/{job_id}",
                headers={"Authorization": f"Bearer {other_token}"},
            )
            self.assertEqual(res.status_code, 403)

    def test_missing_job_returns_404_on_poll_and_stream(self):
        missing_id = str(uuid.uuid4())
        self.assertEqual(self.client.get(f"/api/v1/research/jobs/{missing_id}").status_code, 404)
        self.assertEqual(self.client.get(f"/api/v1/research/jobs/{missing_id}/stream").status_code, 404)


class TestGroqAuthErrorObservability(unittest.TestCase):

    def test_summarizer_logs_401_auth_error_without_retrying(self):
        mock_client = MagicMock()
        mock_client.chat.completions.create = AsyncMock(side_effect=_make_groq_401_error())
        paper = {
            "title": "Test Auth Paper",
            "authors": ["Alice"],
            "published": "2026-01-01",
            "summary": "First sentence. Second sentence.",
        }

        with patch("app.services.summarizer_service._get_async_client", return_value=mock_client):
            with self.assertLogs("app.services.summarizer_service", level="ERROR") as cm:
                res = _run(SummarizerService.summarize_async(paper))

        # 401 is permanent auth failure: never retried, loud ERROR logged
        self.assertEqual(mock_client.chat.completions.create.await_count, 1)
        self.assertEqual(res["key_contributions"], [])
        self.assertTrue(any("GROQ AUTH ERROR (401)" in msg for msg in cm.output))

    def test_summarizer_distinguishes_network_error_and_retries_once(self):
        req = httpx.Request("POST", "https://api.groq.com/openai/v1/chat/completions")
        net_err = APIConnectionError(message="DNS timeout", request=req)
        mock_msg = SimpleNamespace(
            content=json.dumps({
                "tldr": "Recovered",
                "key_contributions": ["C1"],
                "methods": ["M1"],
                "results": ["R1"],
                "why_it_matters": "W1",
                "citation": "Alice, 2026",
            })
        )
        mock_resp = SimpleNamespace(choices=[SimpleNamespace(message=mock_msg)])
        mock_client = MagicMock()
        mock_client.chat.completions.create = AsyncMock(side_effect=[net_err, mock_resp])

        paper = {"title": "Net Paper", "authors": ["Alice"], "published": "2026-01-01", "summary": "Abs."}
        with patch("app.services.summarizer_service._get_async_client", return_value=mock_client), patch(
            "app.services.summarizer_service.asyncio.sleep", new_callable=AsyncMock
        ):
            with self.assertLogs("app.services.summarizer_service", level="WARNING") as cm:
                res = _run(SummarizerService.summarize_async(paper))

        self.assertEqual(mock_client.chat.completions.create.await_count, 2)
        self.assertEqual(res["tldr"], "Recovered")
        self.assertTrue(any("transient network/timeout error" in msg.lower() for msg in cm.output))
        self.assertFalse(any("GROQ AUTH ERROR" in msg for msg in cm.output))

    def test_query_planner_and_synthesis_log_401_auth_error_distinctly(self):
        mock_client = MagicMock()
        mock_client.chat.completions.create = AsyncMock(side_effect=_make_groq_401_error())

        with patch("app.services.query_planner._get_async_client", return_value=mock_client):
            with self.assertLogs("app.services.query_planner", level="ERROR") as qp_logs:
                plan = _run(QueryPlanner.plan_async("quantum error correction"))
        self.assertEqual(plan["arxiv_categories"], ["cs.AI"])
        self.assertTrue(any("GROQ AUTH ERROR (401)" in msg for msg in qp_logs.output))

        papers = [{"title": "P1", "authors": ["A"], "published": "2026", "category": "cs.AI", "summary": {"tldr": "T"}}]
        with patch("app.services.synthesis_service._get_async_client", return_value=mock_client):
            with self.assertLogs("app.services.synthesis_service", level="ERROR") as syn_logs:
                syn = _run(SynthesisService.synthesize_async(papers, "quantum"))
        self.assertIsNotNone(syn)
        self.assertTrue(any("GROQ AUTH ERROR (401)" in msg for msg in syn_logs.output))


class TestSecurityHeadersAndProductionSurface(unittest.TestCase):

    @classmethod
    def setUpClass(cls):
        cls.client = TestClient(fastapi_app)

    def test_security_headers_attached_to_responses(self):
        res = self.client.get("/health")
        self.assertEqual(res.status_code, 200)
        self.assertEqual(res.headers.get("x-content-type-options"), "nosniff")
        self.assertEqual(res.headers.get("x-frame-options"), "DENY")
        self.assertEqual(res.headers.get("referrer-policy"), "strict-origin-when-cross-origin")
        self.assertIn("camera=()", res.headers.get("permissions-policy", ""))

    def test_docs_and_openapi_gated_in_render_and_hsts_enabled(self):
        with patch.object(settings, "RENDER", True):
            for path in ("/docs", "/redoc", "/openapi.json"):
                res = self.client.get(path)
                self.assertEqual(res.status_code, 404, f"Expected 404 for {path} when RENDER=True")
                self.assertIn("strict-transport-security", res.headers)

        with patch.object(settings, "RENDER", False):
            self.assertEqual(self.client.get("/docs").status_code, 200)
            self.assertEqual(self.client.get("/openapi.json").status_code, 200)

    def test_download_pdf_rejects_header_injection_and_sets_no_store_for_s3(self):
        for bad in ('bad"name.pdf', "bad;name.pdf", "bad\nname.pdf"):
            res = self.client.get("/download_pdf", params={"filename": bad})
            self.assertEqual(res.status_code, 400)

        with patch("app.services.storage_service.is_s3_configured", return_value=True), patch(
            "app.services.storage_service.get_presigned_url", return_value="https://s3.example/signed.pdf"
        ):
            redir = self.client.get("/download_pdf", params={"filename": "report.pdf"}, follow_redirects=False)
            self.assertEqual(redir.status_code, 307)
            self.assertEqual(redir.headers.get("cache-control"), "no-store")

            resolved = self.client.get("/download_pdf", params={"filename": "report.pdf", "resolve": "true"})
            self.assertEqual(resolved.status_code, 200)
            self.assertEqual(resolved.headers.get("cache-control"), "no-store")

    def test_pdf_service_generates_unpredictable_unique_filenames(self):
        papers = [{
            "title": "Test",
            "authors": ["Alice"],
            "published": "2026-01-01",
            "category": "cs.AI",
            "url": "https://arxiv.org/abs/2601.00001",
            "summary": {"tldr": "TLDR"},
        }]
        with tempfile.TemporaryDirectory() as tmpdir:
            f1 = PDFService.generate(papers, "transformers", output_dir=tmpdir)
            f2 = PDFService.generate(papers, "transformers", output_dir=tmpdir)
            self.assertIsNotNone(f1)
            self.assertIsNotNone(f2)
            self.assertNotEqual(f1, f2)

    def test_storage_upload_pdf_handles_s3_upload_failed_error_gracefully(self):
        from boto3.exceptions import S3UploadFailedError
        from app.services import storage_service

        mock_s3 = MagicMock()
        mock_s3.upload_file.side_effect = S3UploadFailedError("simulated transfer timeout")
        with patch.object(storage_service, "_BUCKET", "test-bucket"), patch.object(
            storage_service, "_client", return_value=mock_s3
        ):
            self.assertIsNone(storage_service.upload_pdf("data/report.pdf"))

    def test_storage_client_strips_expect_header_on_put_object(self):
        from types import SimpleNamespace
        from app.services import storage_service

        req = SimpleNamespace(headers={"Expect": b"100-continue", "Content-Length": "15"})
        storage_service._strip_expect_header(req)
        self.assertNotIn("Expect", req.headers)


if __name__ == "__main__":
    unittest.main()
