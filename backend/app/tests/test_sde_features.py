import asyncio
import os
import unittest
import uuid
from unittest.mock import patch, AsyncMock
from starlette.testclient import TestClient
from sqlalchemy.orm import sessionmaker

os.environ.setdefault("GROQ_API_KEY", "mock_groq_key_for_testing")
os.environ.setdefault("JWT_SECRET_KEY", "mock_test_jwt_secret_key_for_sde_suite_32b!")

from app.db.base import Base
from app.db.session import get_db
from app.models import db_models
from app.main import app as fastapi_app
from app.core.security import create_access_token, hash_password
from app.core.redis import (
    check_rate_limit,
    distributed_lock,
    blacklist_token,
    is_token_blacklisted,
    cache_set,
    cache_get,
)
from app.services.job_service import JobService
from app.tests.db_test_utils import create_test_engine, safe_clean_test_tables, safe_teardown_test_db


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


class TestSDEFeatures(unittest.TestCase):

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
        safe_teardown_test_db(cls.test_engine)

    def tearDown(self):
        if hasattr(self, "TestSession") and self.TestSession is not None and self.test_engine is not None:
            session = self.TestSession()
            try:
                safe_clean_test_tables(session, self.test_engine)
            finally:
                session.close()

    # -----------------------------------------------------------------------
    # Milestone 2: Async Job Decoupling & SSE Tests
    # -----------------------------------------------------------------------

    def test_submit_research_job_returns_202(self):
        """Verifies POST /api/v1/research/jobs returns 202 Accepted with stream URLs."""
        with patch.object(JobService, "_execute_job", new_callable=AsyncMock):
            res = self.client.post(
                "/api/v1/research/jobs",
                json={"query": "quantum computing algorithms", "max_results": 2},
            )
            self.assertEqual(res.status_code, 202)
            data = res.json()
            self.assertIn("job_id", data)
            self.assertEqual(data["status"], "PENDING")
            self.assertIn("stream_url", data)
            self.assertIn("poll_url", data)

    def test_submit_research_job_short_query_returns_400(self):
        """Validates query length constraint on job submission."""
        res = self.client.post("/api/v1/research/jobs", json={"query": "ab"})
        self.assertEqual(res.status_code, 400)

    def test_get_job_status_lifecycle(self):
        """Verifies GET /api/v1/research/jobs/{id} returns job state."""
        job_id = str(uuid.uuid4())
        JobService._jobs[job_id] = {
            "job_id": job_id,
            "status": "RUNNING",
            "stage": "SUMMARIZING",
            "progress": 65,
            "message": "Summarizing papers in parallel...",
            "result": None,
            "error": None,
            "created_at": 1000.0,
            "updated_at": 1005.0,
        }

        res = self.client.get(f"/api/v1/research/jobs/{job_id}")
        self.assertEqual(res.status_code, 200)
        data = res.json()
        self.assertEqual(data["status"], "RUNNING")
        self.assertEqual(data["stage"], "SUMMARIZING")
        self.assertEqual(data["progress"], 65)

    def test_get_job_status_not_found(self):
        res = self.client.get(f"/api/v1/research/jobs/{uuid.uuid4()}")
        self.assertEqual(res.status_code, 404)

    # -----------------------------------------------------------------------
    # Milestone 3: Redis Distributed Cache, Locks & Rate Limiting
    # -----------------------------------------------------------------------

    def test_redis_cache_operations(self):
        async def _test():
            await cache_set("test:key", {"status": "ok", "value": 42}, ttl_seconds=60)
            res = await cache_get("test:key")
            self.assertEqual(res, {"status": "ok", "value": 42})
        _run(_test())

    def test_distributed_lock_mutual_exclusion(self):
        """Ensures distributed lock enforces serial access."""
        async def _test():
            lock_name = f"test_lock_{uuid.uuid4().hex[:8]}"
            order = []

            async def worker(w_id, delay):
                async with distributed_lock(lock_name, timeout_seconds=5):
                    order.append(f"start_{w_id}")
                    await asyncio.sleep(delay)
                    order.append(f"end_{w_id}")

            await asyncio.gather(worker("A", 0.05), worker("B", 0.05))
            # Start of B must come after End of A (or vice versa)
            self.assertEqual(order[1], order[0].replace("start", "end"))
        _run(_test())

    def test_sliding_window_rate_limiter(self):
        """Validates rate limit ceiling and window sliding."""
        async def _test():
            uid = f"test_user_{uuid.uuid4().hex[:8]}"
            # Allow 3 requests
            ok1, rem1, _ = await check_rate_limit(uid, limit=3, window_seconds=60)
            ok2, rem2, _ = await check_rate_limit(uid, limit=3, window_seconds=60)
            ok3, rem3, _ = await check_rate_limit(uid, limit=3, window_seconds=60)
            # 4th should be rejected
            ok4, rem4, retry4 = await check_rate_limit(uid, limit=3, window_seconds=60)

            self.assertTrue(ok1)
            self.assertTrue(ok2)
            self.assertTrue(ok3)
            self.assertFalse(ok4)
            self.assertEqual(rem4, 0)
            self.assertGreater(retry4, 0)
        _run(_test())

    # -----------------------------------------------------------------------
    # Milestone 4: Production Auth & Account Management
    # -----------------------------------------------------------------------

    def test_token_blacklist_on_logout(self):
        """Verifies token revocation: logged out tokens return 401."""
        db = self.TestSession()
        user = db_models.User(
            email="logout_test@example.com",
            hashed_password=hash_password("Password123!"),
            full_name="Logout User",
        )
        db.add(user)
        db.commit()
        db.refresh(user)
        db.close()

        # Login to receive token
        login_res = self.client.post(
            "/auth/login",
            json={"email": "logout_test@example.com", "password": "Password123!"},
        )
        token = login_res.json()["access_token"]
        headers = {"Authorization": f"Bearer {token}"}

        # Verify access works before logout
        me_res = self.client.get("/auth/me", headers=headers)
        self.assertEqual(me_res.status_code, 200)

        # Logout
        logout_res = self.client.post("/auth/logout", headers=headers)
        self.assertEqual(logout_res.status_code, 200)

        # Verify token is now rejected as revoked
        me_after_logout = self.client.get("/auth/me", headers=headers)
        self.assertEqual(me_after_logout.status_code, 401)
        self.assertIn("revoked", me_after_logout.json()["detail"].lower())

    def test_account_profile_update(self):
        """Tests PATCH /auth/profile updating full_name and avatar_url."""
        db = self.TestSession()
        user = db_models.User(
            email="profile_update@example.com",
            hashed_password=hash_password("Password123!"),
            full_name="Old Name",
        )
        db.add(user)
        db.commit()
        db.refresh(user)
        token = create_access_token(str(user.id))
        db.close()

        headers = {"Authorization": f"Bearer {token}"}
        res = self.client.patch(
            "/auth/profile",
            json={
                "full_name": "New Khushdeep",
                "avatar_url": "https://api.dicebear.com/7.x/bottts/svg?seed=Khush",
            },
            headers=headers,
        )
        self.assertEqual(res.status_code, 200)
        data = res.json()
        self.assertEqual(data["full_name"], "New Khushdeep")
        self.assertEqual(data["avatar_url"], "https://api.dicebear.com/7.x/bottts/svg?seed=Khush")

    def test_password_change_revokes_old_session(self):
        """Verifies password change updates hash and invalidates old token."""
        db = self.TestSession()
        user = db_models.User(
            email="pw_change@example.com",
            hashed_password=hash_password("OldPassword123!"),
        )
        db.add(user)
        db.commit()
        db.refresh(user)
        old_token = create_access_token(str(user.id))
        db.close()

        headers = {"Authorization": f"Bearer {old_token}"}
        change_res = self.client.post(
            "/auth/change-password",
            json={"old_password": "OldPassword123!", "new_password": "BrandNewPassword123!"},
            headers=headers,
        )
        self.assertEqual(change_res.status_code, 200)
        new_token = change_res.json()["access_token"]

        # Old token should now be rejected
        old_req = self.client.get("/auth/me", headers=headers)
        self.assertEqual(old_req.status_code, 401)

        # New token should work
        new_req = self.client.get("/auth/me", headers={"Authorization": f"Bearer {new_token}"})
        self.assertEqual(new_req.status_code, 200)

    def test_delete_account_lifecycle(self):
        """Tests DELETE /auth/account cascades user removal."""
        db = self.TestSession()
        user = db_models.User(
            email="delete_me@example.com",
            hashed_password=hash_password("Password123!"),
        )
        db.add(user)
        db.commit()
        db.refresh(user)
        token = create_access_token(str(user.id))
        db.close()

        headers = {"Authorization": f"Bearer {token}"}
        del_res = self.client.delete("/auth/account", headers=headers)
        self.assertEqual(del_res.status_code, 204)

        # Verify login now fails
        login_res = self.client.post(
            "/auth/login",
            json={"email": "delete_me@example.com", "password": "Password123!"},
        )
        self.assertEqual(login_res.status_code, 401)

    # -----------------------------------------------------------------------
    # Async Parallelization & Concurrency Tests
    # -----------------------------------------------------------------------

    def test_parallel_summarize_concurrency_speedup(self):
        """Verifies ResearchGraph.parallel_summarize_node gathers paper summaries concurrently."""
        from app.agent.research_graph import ResearchGraph
        from app.services.summarizer_service import SummarizerService
        import time

        mock_papers = [
            {"title": f"Paper {i}", "authors": ["A"], "published": "2024-01-01", "category": "cs.AI", "url": f"http://p{i}", "summary": "Abstract"}
            for i in range(1, 4)
        ]

        async def simulated_llm_call(paper):
            await asyncio.sleep(0.1)  # 100ms I/O latency
            return {
                "tldr": f"TLDR for {paper['title']}",
                "key_contributions": ["Contribution 1"],
                "methods": ["Method 1"],
                "results": ["Result 1"],
                "why_it_matters": "Why",
                "citation": "Author, 2024",
            }

        async def run_test():
            state = {
                "papers": mock_papers,
                "execution_trace": [],
            }
            with patch.object(SummarizerService, "summarize_async", side_effect=simulated_llm_call):
                t0 = time.perf_counter()
                result_state = await ResearchGraph.summarize_papers_node(state, db=None)
                elapsed = time.perf_counter() - t0

            # 3 papers * 0.1s sequentially = 0.30s+; concurrently should be < 0.22s
            self.assertLess(elapsed, 0.25, f"Took {elapsed:.3f}s; expected concurrent execution under 0.25s")
            self.assertEqual(len(result_state["enriched_papers"]), 3)
            for idx, p in enumerate(result_state["enriched_papers"], start=1):
                self.assertIn("summary", p)
                self.assertEqual(p["summary"]["tldr"], f"TLDR for Paper {idx}")

        _run(run_test())

    def test_parallel_summarize_resilience_on_single_paper_failure(self):
        """Verifies that 1 paper failure does not crash the entire concurrent batch."""
        from app.agent.research_graph import ResearchGraph
        from app.services.summarizer_service import SummarizerService

        mock_papers = [
            {"title": "Good Paper 1", "authors": ["A1"], "published": "2024", "category": "cs.AI", "url": "http://p1", "summary": "Abs 1"},
            {"title": "Failing Paper 2", "authors": ["A2"], "published": "2024", "category": "cs.AI", "url": "http://p2", "summary": "Abs 2"},
            {"title": "Good Paper 3", "authors": ["A3"], "published": "2024", "category": "cs.AI", "url": "http://p3", "summary": "Abs 3"},
        ]

        async def sometimes_failing_llm(paper):
            if "Failing" in paper["title"]:
                raise RuntimeError("Groq 503 Service Unavailable / Rate Limit Spike")
            return {
                "tldr": f"TLDR for {paper['title']}",
                "key_contributions": ["Good contribution"],
                "methods": ["Good method"],
                "results": ["Good result"],
                "why_it_matters": "Good impact",
                "citation": "Author, 2024",
            }

        async def run_resilience_test():
            state = {
                "papers": mock_papers,
                "execution_trace": [],
            }
            with patch.object(SummarizerService, "summarize_async", side_effect=sometimes_failing_llm):
                result_state = await ResearchGraph.summarize_papers_node(state, db=None)

            self.assertEqual(len(result_state["enriched_papers"]), 3)
            # Papers 1 and 3 should have complete summaries
            self.assertEqual(result_state["enriched_papers"][0]["summary"]["tldr"], "TLDR for Good Paper 1")
            self.assertEqual(result_state["enriched_papers"][2]["summary"]["tldr"], "TLDR for Good Paper 3")
            # Paper 2 should have safe fallback summary without crashing
            self.assertEqual(result_state["enriched_papers"][1]["summary"]["tldr"], "Abs 2")
            self.assertEqual(result_state["enriched_papers"][1]["summary"]["key_contributions"], [])

        _run(run_resilience_test())
