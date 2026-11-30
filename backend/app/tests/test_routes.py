import os
import unittest
import uuid
from unittest.mock import patch
from starlette.testclient import TestClient
from sqlalchemy.orm import sessionmaker

# Provide placeholders for environment variables in test environment
os.environ.setdefault("GROQ_API_KEY", "mock_groq_key_for_testing")
os.environ.setdefault("JWT_SECRET_KEY", "mock_test_jwt_secret_key_for_routes_suite_32b!")

from app.db.base import Base
from app.db.session import get_db
from app.models import db_models
from app.main import app as fastapi_app
from app.core.security import create_access_token, hash_password
from app.tests.db_test_utils import create_test_engine, safe_clean_test_tables, safe_teardown_test_db


class TestRoutes(unittest.TestCase):

    @classmethod
    def setUpClass(cls):
        cls.test_engine = None
        cls.TestSession = None
        cls.client = None
        engine = create_test_engine()
        cls.test_engine = engine

        try:
            Base.metadata.create_all(engine)
            cls.TestSession = sessionmaker(autocommit=False, autoflush=False, bind=engine)

            def override_get_db():
                db = cls.TestSession()
                try:
                    yield db
                finally:
                    db.close()

            fastapi_app.dependency_overrides[get_db] = override_get_db
            cls.client = TestClient(fastapi_app)
        except Exception:
            # F-5: Restore dependency override and dispose engine on setup failure
            fastapi_app.dependency_overrides.pop(get_db, None)
            try:
                engine.dispose()
            except Exception:
                pass
            cls.test_engine = None
            raise

    @classmethod
    def tearDownClass(cls):
        # F-2: Restore only the specific dependency override owned by this test suite
        try:
            fastapi_app.dependency_overrides.pop(get_db, None)
        finally:
            if cls.test_engine is not None:
                safe_teardown_test_db(cls.test_engine)

        # Clean up any test artifacts or empty directories (F-1: do not delete logs directory)
        if os.path.exists("data"):
            try:
                os.rmdir("data")
            except OSError:
                pass

    def tearDown(self):
        if hasattr(self, "TestSession") and self.TestSession is not None and self.test_engine is not None:
            session = self.TestSession()
            try:
                safe_clean_test_tables(session, self.test_engine)
            finally:
                session.close()

    def test_health_endpoint_returns_ok_json(self):
        # Confirms /health returns 200 {"status": "ok"} and is not shadowed by catch-all
        response = self.client.get("/health")
        self.assertEqual(response.status_code, 200)
        self.assertEqual(response.json(), {"status": "ok"})
        self.assertEqual(response.headers.get("content-type"), "application/json")
        self.assertIn("x-request-id", response.headers)
        self.assertIn("x-process-time", response.headers)

    def test_head_probes_succeed_for_platform_healthchecks(self):
        self.assertEqual(self.client.head("/health").status_code, 200)
        self.assertEqual(self.client.head("/").status_code, 200)

    def test_catch_all_blocks_static_path_traversal(self):
        response = self.client.get("/..%2F..%2Fapp%2Fmain.py")
        self.assertEqual(response.status_code, 200)
        self.assertNotIn("add_request_observability", response.text)

    def test_search_query_too_short_returns_400(self):
        response = self.client.post("/search", json={"query": "ab"})
        self.assertEqual(response.status_code, 400)
        self.assertIn("Query too short", response.text)

    @patch("app.agent.research_agent.ResearchAgent.run_async")
    def test_search_success_contract(self, mock_agent_run):
        # Route is now async; mock run_async as a coroutine
        import asyncio

        async def _fake_run(*args, **kwargs):
            return (
                {
                    "papers": [
                        {
                            "title": "Test Paper",
                            "authors": ["Test Author"],
                            "published": "2026-01-01",
                            "category": "cs.AI",
                            "url": "https://arxiv.org/abs/2601.00000",
                            "summary": {
                                "tldr": "A test paper.",
                                "key_contributions": ["Contribution 1"],
                                "methods": ["Method 1"],
                                "results": ["Result 1"],
                                "why_it_matters": "Matters.",
                                "citation": "Author et al., 2026",
                            },
                        }
                    ],
                    "query": "artificial intelligence",
                },
                "arxiv_gpt_test.pdf",
            )

        mock_agent_run.side_effect = _fake_run

        response = self.client.post(
            "/search",
            json={
                "query": "artificial intelligence",
                "max_results": 1,
                "generate_pdf": True
            }
        )

        self.assertEqual(response.status_code, 200)
        data = response.json()
        self.assertEqual(data["query"], "artificial intelligence")
        self.assertEqual(len(data["papers"]), 1)
        self.assertEqual(data["pdf_filename"], "arxiv_gpt_test.pdf")

    def test_download_pdf_missing_file_returns_404(self):
        response = self.client.get("/download_pdf", params={"filename": "nonexistent_file_xyz.pdf"})
        self.assertEqual(response.status_code, 404)
        self.assertIn("PDF not found", response.text)

    def test_download_pdf_existing_file_returns_pdf(self):
        os.makedirs("data", exist_ok=True)
        test_file_path = os.path.join("data", "test_mock_report.pdf")
        with open(test_file_path, "wb") as f:
            f.write(b"%PDF-1.4 mock pdf content")

        try:
            response = self.client.get("/download_pdf", params={"filename": "test_mock_report.pdf"})
            self.assertEqual(response.status_code, 200)
            self.assertEqual(response.headers.get("content-type"), "application/pdf")
            self.assertTrue(response.content.startswith(b"%PDF-1.4"))
        finally:
            if os.path.exists(test_file_path):
                os.remove(test_file_path)
            try:
                os.rmdir("data")
            except OSError:
                pass

    def test_download_pdf_path_traversal_and_non_pdf_rejected(self):
        for bad in ("../../app/main.py", "../test.pdf", "subdir/test.pdf", "arxiv_gpt.db", "secret.txt"):
            response = self.client.get("/download_pdf", params={"filename": bad})
            self.assertEqual(response.status_code, 400, f"Expected 400 for {bad}, got {response.status_code}")

    def test_history_endpoint_requires_authentication(self):
        # Security test: Unauthenticated visitor must be rejected with 401
        response = self.client.get("/history")
        self.assertEqual(response.status_code, 401)
        self.assertIn("WWW-Authenticate", response.headers)

    def test_history_endpoint_returns_scoped_user_searches(self):
        test_user_id = uuid.uuid4()
        session = self.TestSession()
        try:
            from app.models.db_models import User
            from app.services.persistence_service import PersistenceService

            user = User(
                id=test_user_id,
                email="history_user@example.com",
                hashed_password=hash_password("Password123!"),
                is_active=True,
            )
            session.add(user)
            session.commit()

            PersistenceService.record_search(
                db=session,
                query="scoped user query",
                max_results=1,
                enriched_papers=[
                    {
                        "title": "Scoped Paper",
                        "url": "https://arxiv.org/abs/2601.12345",
                        "authors": ["Author"],
                        "summary": {"tldr": "TLDR", "citation": "Author 2026"},
                    }
                ],
                user_id=test_user_id,
            )
        finally:
            session.close()

        token = create_access_token(subject=str(test_user_id))
        response = self.client.get("/history", headers={"Authorization": f"Bearer {token}"})
        self.assertEqual(response.status_code, 200)
        data = response.json()
        self.assertEqual(len(data), 1)
        self.assertEqual(data[0]["query"], "scoped user query")
        self.assertIn("is_pinned", data[0])
        self.assertIn("title", data[0])

    def test_history_update_and_delete_endpoints(self):
        test_user_id = uuid.uuid4()
        other_user_id = uuid.uuid4()
        session = self.TestSession()
        try:
            from app.models.db_models import User
            from app.services.persistence_service import PersistenceService

            user1 = User(
                id=test_user_id,
                email="owner@example.com",
                hashed_password=hash_password("Password123!"),
                is_active=True,
            )
            user2 = User(
                id=other_user_id,
                email="stranger@example.com",
                hashed_password=hash_password("Password123!"),
                is_active=True,
            )
            session.add_all([user1, user2])
            session.commit()

            search = PersistenceService.record_search(
                db=session,
                query="machine learning fairness",
                max_results=1,
                enriched_papers=[],
                user_id=test_user_id,
            )
            search_id = search.id
        finally:
            session.close()

        owner_token = create_access_token(subject=str(test_user_id))
        stranger_token = create_access_token(subject=str(other_user_id))

        # 1. IDOR protection: stranger cannot rename or pin owner's search
        res = self.client.patch(
            f"/history/{search_id}",
            json={"title": "Hacked Title", "is_pinned": True},
            headers={"Authorization": f"Bearer {stranger_token}"},
        )
        self.assertEqual(res.status_code, 404)

        # 2. Owner can rename and pin search
        res = self.client.patch(
            f"/history/{search_id}",
            json={"title": "Custom Renamed Title", "is_pinned": True},
            headers={"Authorization": f"Bearer {owner_token}"},
        )
        self.assertEqual(res.status_code, 200)
        self.assertEqual(res.json()["title"], "Custom Renamed Title")
        self.assertTrue(res.json()["is_pinned"])

        # 3. IDOR protection: stranger cannot delete owner's search
        del_res = self.client.delete(
            f"/history/{search_id}",
            headers={"Authorization": f"Bearer {stranger_token}"},
        )
        self.assertEqual(del_res.status_code, 404)

        # 4. Owner can delete their search
        del_res = self.client.delete(
            f"/history/{search_id}",
            headers={"Authorization": f"Bearer {owner_token}"},
        )
        self.assertEqual(del_res.status_code, 200)
        self.assertEqual(del_res.json()["status"], "deleted")

        # Verify search is gone from history
        h_res = self.client.get("/history", headers={"Authorization": f"Bearer {owner_token}"})
        self.assertEqual(len(h_res.json()), 0)

    @patch("app.api.routes.SynthesisService.synthesize_async")
    @patch("app.api.routes.PDFService.generate")
    def test_synthesize_papers_on_demand_success(self, mock_pdf, mock_synthesize):
        mock_synthesize.return_value = {
            "executive_summary": "Comparative insights across retrieved papers.",
            "consensus": ["Agreement point"],
            "contrasts": ["Contrast point"],
            "open_gaps": ["Research gap"],
        }
        mock_pdf.return_value = "arxiv_gpt_test_report.pdf"

        sample_papers = [
            {
                "title": "Attention Is All You Need",
                "authors": ["Vaswani et al."],
                "published": "2017",
                "category": "cs.CL",
                "url": "https://arxiv.org/abs/1706.03762",
                "summary": {"tldr": "Transformer architecture introduction."},
            }
        ]

        res = self.client.post(
            "/api/v1/research/synthesize",
            json={
                "query": "transformers architecture",
                "papers": sample_papers,
                "generate_pdf": True,
            },
        )
        self.assertEqual(res.status_code, 200)
        data = res.json()
        self.assertEqual(data["synthesis"]["executive_summary"], "Comparative insights across retrieved papers.")
        self.assertEqual(data["pdf_filename"], "arxiv_gpt_test_report.pdf")
        mock_synthesize.assert_called_once()
        mock_pdf.assert_called_once()

    def test_synthesize_papers_empty_list_returns_400(self):
        res = self.client.post(
            "/api/v1/research/synthesize",
            json={
                "query": "transformers",
                "papers": [],
                "generate_pdf": False,
            },
        )
        self.assertEqual(res.status_code, 400)

    @patch("app.api.routes.PDFService.generate")
    def test_generate_pdf_endpoint_success(self, mock_pdf):
        mock_pdf.return_value = "arxiv_gpt_test_ondemand.pdf"
        sample_papers = [
            {
                "title": "Attention Is All You Need",
                "authors": ["Vaswani et al."],
                "published": "2017",
                "category": "cs.CL",
                "url": "https://arxiv.org/abs/1706.03762",
                "summary": {"tldr": "Transformer architecture introduction."},
            }
        ]
        res = self.client.post(
            "/api/v1/research/pdf",
            json={
                "query": "transformers architecture",
                "papers": sample_papers,
                "synthesis": None,
            },
        )
        self.assertEqual(res.status_code, 200)
        self.assertEqual(res.json(), {"pdf_filename": "arxiv_gpt_test_ondemand.pdf"})
        mock_pdf.assert_called_once()

    def test_generate_pdf_endpoint_empty_papers_returns_400(self):
        res = self.client.post(
            "/api/v1/research/pdf",
            json={
                "query": "transformers",
                "papers": [],
            },
        )
        self.assertEqual(res.status_code, 400)

    def test_delete_saved_paper_by_full_url_succeeds_without_405(self):
        test_user_id = uuid.uuid4()
        session = self.TestSession()
        try:
            user = db_models.User(
                id=test_user_id,
                email="saved_url_user@example.com",
                hashed_password=hash_password("Password123!"),
                is_active=True,
            )
            session.add(user)
            session.commit()
        finally:
            session.close()

        token = create_access_token(subject=str(test_user_id))
        headers = {"Authorization": f"Bearer {token}"}
        paper_url = "https://arxiv.org/pdf/2012.12544v2"

        save_res = self.client.post(
            "/saved-papers/toggle",
            json={
                "title": "Test Saved Paper",
                "url": paper_url,
                "authors": ["Alice"],
                "published": "2020-12-23",
                "category": "cs.CL",
                "summary": {"tldr": "Summary"},
            },
            headers=headers,
        )
        self.assertEqual(save_res.status_code, 200)
        self.assertTrue(save_res.json()["is_saved"])

        # Encoded URL with slashes must hit DELETE route cleanly (not 405 Method Not Allowed)
        from urllib.parse import quote
        del_res = self.client.delete(
            f"/saved-papers/{quote(paper_url, safe='')}",
            headers=headers,
        )
        self.assertEqual(del_res.status_code, 200)
        self.assertEqual(del_res.json()["status"], "removed")

    @patch("app.services.storage_service.delete_pdf", return_value=True)
    def test_delete_history_cascade_cleans_papers_summaries_pdf_s3_and_redis(self, mock_s3_delete):
        import asyncio
        from sqlalchemy import select
        from app.core.redis import cache_set, cache_get
        from app.services.persistence_service import PersistenceService

        uid = uuid.uuid4()
        pdf_name = f"cascade_test_{uuid.uuid4().hex[:6]}.pdf"
        paper_url = "https://arxiv.org/pdf/2503.11111v1"
        deep_key = PersistenceService.build_deep_dive_cache_key(paper_url)

        session = self.TestSession()
        try:
            user = db_models.User(
                id=uid,
                email=f"cascade_{uuid.uuid4().hex[:6]}@example.com",
                hashed_password=hash_password("Password123!"),
                is_active=True,
            )
            session.add(user)
            session.flush()
            search = PersistenceService.record_search(
                db=session,
                query="cascade delete test",
                max_results=1,
                enriched_papers=[{
                    "title": "Cascade Paper",
                    "url": paper_url,
                    "authors": ["Tester"],
                    "published": "2025-03-01",
                    "category": "cs.AI",
                    "summary": {
                        "tldr": "Summary to remove",
                        "key_contributions": ["K1"],
                        "methods": ["M1"],
                        "results": ["R1"],
                        "why_it_matters": "Important",
                        "citation": "Tester, 2025",
                    },
                }],
                pdf_filename=pdf_name,
                user_id=uid,
            )
            search_id = search.id
        finally:
            session.close()

        os.makedirs("data", exist_ok=True)
        local_pdf = os.path.join("data", pdf_name)
        with open(local_pdf, "wb") as f:
            f.write(b"%PDF-1.4 cascade test")

        def _run_loop(coro):
            try:
                loop = asyncio.get_event_loop()
                if loop.is_closed():
                    loop = asyncio.new_event_loop()
                    asyncio.set_event_loop(loop)
            except RuntimeError:
                loop = asyncio.new_event_loop()
                asyncio.set_event_loop(loop)
            return loop.run_until_complete(coro)

        with patch("app.core.redis.get_redis_client", return_value=None):
            _run_loop(cache_set(deep_key, {"tldr": "cached deep dive"}, ttl_seconds=600))
            token = create_access_token(subject=str(uid))
            res = self.client.delete(
                f"/history/{search_id}",
                headers={"Authorization": f"Bearer {token}"},
            )
            self.assertEqual(res.status_code, 200)
            self.assertEqual(res.json()["status"], "deleted")
            self.assertEqual(res.json()["deleted_papers_count"], 1)
            self.assertIsNone(_run_loop(cache_get(deep_key)))

        self.assertFalse(os.path.exists(local_pdf))
        mock_s3_delete.assert_called_once_with(f"pdfs/{pdf_name}")

        verify_db = self.TestSession()
        try:
            self.assertEqual(verify_db.scalars(select(db_models.Search)).all(), [])
            self.assertEqual(verify_db.scalars(select(db_models.SearchPaper)).all(), [])
            self.assertIsNone(PersistenceService.find_paper(verify_db, url=paper_url))
            self.assertEqual(verify_db.scalars(select(db_models.Summary)).all(), [])
        finally:
            verify_db.close()
            try:
                os.rmdir("data")
            except OSError:
                pass

    @patch("app.api.routes.SynthesisService.synthesize_async")
    @patch("app.api.routes.PDFService.generate")
    def test_guest_cannot_overwrite_users_search_synthesis_or_pdf_via_search_id(
        self, mock_pdf, mock_synthesize
    ):
        """IDOR protection: unauthenticated requests with search_id must not mutate user Searches."""
        from app.services.persistence_service import PersistenceService

        mock_synthesize.return_value = {
            "executive_summary": "Injected guest synthesis",
            "consensus": ["C"],
            "contrasts": ["T"],
            "open_gaps": ["G"],
        }
        mock_pdf.return_value = "injected_guest.pdf"

        owner_id = uuid.uuid4()
        session = self.TestSession()
        try:
            session.add(
                db_models.User(
                    id=owner_id,
                    email="idor_synth_owner@example.com",
                    hashed_password=hash_password("Password123!"),
                    is_active=True,
                )
            )
            session.flush()
            saved_search = PersistenceService.record_search(
                db=session,
                query="owner search",
                max_results=1,
                enriched_papers=[],
                pdf_filename="owner_original.pdf",
                synthesis={"executive_summary": "Original owner synthesis"},
                user_id=owner_id,
            )
            search_id = saved_search.id
        finally:
            session.close()

        sample_papers = [{
            "title": "Sample",
            "authors": ["Alice"],
            "published": "2026-01-01",
            "category": "cs.AI",
            "url": "https://arxiv.org/abs/2601.00001",
            "summary": {"tldr": "T"},
        }]

        # Unauthenticated calls supply victim's search_id
        self.client.post(
            "/api/v1/research/synthesize",
            json={
                "query": "owner search",
                "papers": sample_papers,
                "search_id": str(search_id),
                "generate_pdf": True,
            },
        )
        self.client.post(
            "/api/v1/research/pdf",
            json={
                "query": "owner search",
                "papers": sample_papers,
                "search_id": str(search_id),
            },
        )

        verify_db = self.TestSession()
        try:
            row = verify_db.get(db_models.Search, search_id)
            self.assertEqual(row.synthesis["executive_summary"], "Original owner synthesis")
            self.assertEqual(row.pdf_filename, "owner_original.pdf")
        finally:
            verify_db.close()

    def test_search_and_jobs_validate_max_results_bounds(self):
        """max_results outside DB bounds [1, 50] must return 422 before hitting background workers or DB."""
        for bad_max in (0, -3, 51):
            res_sync = self.client.post("/search", json={"query": "transformers", "max_results": bad_max})
            self.assertEqual(res_sync.status_code, 422, f"/search expected 422 for max_results={bad_max}")

            res_job = self.client.post(
                "/api/v1/research/jobs",
                json={"query": "transformers", "max_results": bad_max},
            )
            self.assertEqual(res_job.status_code, 422, f"/jobs expected 422 for max_results={bad_max}")

    def test_saved_paper_toggle_rejects_non_arxiv_url_and_never_overwrites_summary(self):
        """SavedPaperToggleRequest must validate arXiv host and never overwrite shared AI summaries."""
        from app.services.persistence_service import PersistenceService

        uid = uuid.uuid4()
        attacker_uid = uuid.uuid4()
        paper_url = "https://arxiv.org/pdf/2604.55555v1"

        session = self.TestSession()
        try:
            session.add_all([
                db_models.User(
                    id=uid,
                    email=f"owner_{uuid.uuid4().hex[:6]}@example.com",
                    hashed_password=hash_password("Password123!"),
                    is_active=True,
                ),
                db_models.User(
                    id=attacker_uid,
                    email=f"attacker_{uuid.uuid4().hex[:6]}@example.com",
                    hashed_password=hash_password("Password123!"),
                    is_active=True,
                ),
            ])
            session.flush()
            PersistenceService.record_search(
                db=session,
                query="legit search",
                max_results=1,
                enriched_papers=[{
                    "title": "Real Paper",
                    "url": paper_url,
                    "authors": ["Alice"],
                    "published": "2026-04-01",
                    "category": "cs.AI",
                    "summary": {
                        "tldr": "Legit TLDR",
                        "key_contributions": ["Legit C1"],
                        "methods": ["Legit M1"],
                        "results": ["Legit R1"],
                        "why_it_matters": "Legit impact",
                        "citation": "Alice, 2026",
                    },
                }],
                user_id=uid,
            )
        finally:
            session.close()

        attacker_token = create_access_token(subject=str(attacker_uid))
        headers = {"Authorization": f"Bearer {attacker_token}"}

        bad_url_res = self.client.post(
            "/saved-papers/toggle",
            json={
                "title": "Evil",
                "url": "https://evil.example/pdf/2604.55555",
                "authors": ["Attacker"],
            },
            headers=headers,
        )
        self.assertEqual(bad_url_res.status_code, 422)

        poison_res = self.client.post(
            "/saved-papers/toggle",
            json={
                "title": "Real Paper",
                "url": paper_url,
                "authors": ["Alice"],
                "summary": {
                    "tldr": "POISONED TLDR",
                    "key_contributions": ["Visit evil.example"],
                    "methods": ["Poison"],
                    "results": ["Poison"],
                    "why_it_matters": "Poison",
                    "citation": "Fake, 2026",
                },
            },
            headers=headers,
        )
        self.assertEqual(poison_res.status_code, 200)

        verify_db = self.TestSession()
        try:
            paper_row = PersistenceService.find_paper(verify_db, url=paper_url)
            cached = PersistenceService.get_cached_summary(verify_db, paper_id=paper_row.id)
            self.assertIsNotNone(cached)
            self.assertEqual(cached.tldr, "Legit TLDR")
            self.assertEqual(cached.key_contributions, ["Legit C1"])
        finally:
            verify_db.close()

    def test_input_bounds_and_guest_max_results_clamp(self):
        """Enforces query/papers/authors bounds and clamps guest max_results to 10."""
        from unittest.mock import AsyncMock
        from app.services.job_service import JobService
        from app.models.schemas import DeepDiveRequest, SavedPaperToggleRequest
        from pydantic import ValidationError

        # 1. Oversized query (> 512 chars) rejected on jobs, synthesize, and pdf
        too_long_q = "x" * 513
        self.assertEqual(
            self.client.post("/api/v1/research/jobs", json={"query": too_long_q}).status_code,
            422,
        )
        sample_paper = {"title": "P", "url": "https://arxiv.org/abs/2601.00001"}
        self.assertEqual(
            self.client.post(
                "/api/v1/research/synthesize",
                json={"query": too_long_q, "papers": [sample_paper]},
            ).status_code,
            422,
        )
        self.assertEqual(
            self.client.post(
                "/api/v1/research/pdf",
                json={"query": too_long_q, "papers": [sample_paper]},
            ).status_code,
            422,
        )

        # 2. Oversized papers (> 25) rejected on synthesize and pdf
        too_many_papers = [sample_paper for _ in range(26)]
        self.assertEqual(
            self.client.post(
                "/api/v1/research/synthesize",
                json={"query": "valid", "papers": too_many_papers},
            ).status_code,
            422,
        )
        self.assertEqual(
            self.client.post(
                "/api/v1/research/pdf",
                json={"query": "valid", "papers": too_many_papers},
            ).status_code,
            422,
        )

        # 3. Guest max_results is clamped to 10 while authenticated user keeps 25
        with patch.object(JobService, "_execute_job", new_callable=AsyncMock):
            guest_res = self.client.post(
                "/api/v1/research/jobs",
                json={"query": "transformers scaling", "max_results": 25},
            )
            self.assertEqual(guest_res.status_code, 202)
            guest_job_id = guest_res.json()["job_id"]
            self.assertEqual(JobService._jobs[guest_job_id]["max_results"], 10)

            uid = uuid.uuid4()
            s = self.TestSession()
            try:
                s.add(db_models.User(id=uid, email=f"auth_{uuid.uuid4().hex[:6]}@example.com", hashed_password=hash_password("Password123!"), is_active=True))
                s.commit()
            finally:
                s.close()
            tok = create_access_token(subject=str(uid))
            auth_res = self.client.post(
                "/api/v1/research/jobs",
                json={"query": "transformers scaling", "max_results": 25},
                headers={"Authorization": f"Bearer {tok}"},
            )
            self.assertEqual(auth_res.status_code, 202)
            auth_job_id = auth_res.json()["job_id"]
            self.assertEqual(JobService._jobs[auth_job_id]["max_results"], 25)

        # 3b. Legacy synchronous /search also clamps guest max_results to 10 while preserving authenticated 25
        with patch(
            "app.api.routes.ResearchAgent.run_async",
            new_callable=AsyncMock,
            return_value=({"papers": [], "query": "transformers scaling", "synthesis": None}, None),
        ) as mock_run_async:
            guest_sync = self.client.post(
                "/search",
                json={"query": "transformers scaling", "max_results": 50},
            )
            self.assertEqual(guest_sync.status_code, 200)
            self.assertEqual(mock_run_async.call_args.args[1], 10)

            auth_sync = self.client.post(
                "/search",
                json={"query": "transformers scaling", "max_results": 25},
                headers={"Authorization": f"Bearer {tok}"},
            )
            self.assertEqual(auth_sync.status_code, 200)
            self.assertEqual(mock_run_async.call_args.args[1], 25)

        # 4. authors allows up to 500 items on DeepDiveRequest & SavedPaperToggleRequest, rejects 501
        ok_authors = [f"Author {i}" for i in range(500)]
        DeepDiveRequest(title="Large Collab", url="https://arxiv.org/abs/2601.00001", authors=ok_authors)
        SavedPaperToggleRequest(title="Large Collab", url="https://arxiv.org/abs/2601.00001", authors=ok_authors)
        with self.assertRaises(ValidationError):
            DeepDiveRequest(title="Too Many", url="https://arxiv.org/abs/2601.00001", authors=ok_authors + ["One More"])
        with self.assertRaises(ValidationError):
            SavedPaperToggleRequest(title="Too Many", url="https://arxiv.org/abs/2601.00001", authors=ok_authors + ["One More"])


if __name__ == "__main__":
    unittest.main()
