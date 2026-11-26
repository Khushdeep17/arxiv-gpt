import asyncio
import os
import time
import unittest
import uuid
from unittest.mock import patch, AsyncMock
from starlette.testclient import TestClient
from sqlalchemy.orm import sessionmaker

os.environ.setdefault("GROQ_API_KEY", "mock_groq_key_for_testing")
os.environ.setdefault("JWT_SECRET_KEY", "mock_test_jwt_secret_key_for_rate_limits_32b!")

from app.db.base import Base
from app.db.session import get_db
from app.models import db_models
from app.main import app as fastapi_app
from app.core.security import create_access_token, hash_password
from app.services.job_service import JobService
from app.tests.db_test_utils import create_test_engine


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


class TestEndpointRateLimiting(unittest.TestCase):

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
        fastapi_app.dependency_overrides.clear()
        Base.metadata.drop_all(cls.test_engine)
        cls.test_engine.dispose()

    @patch.object(JobService, "_execute_job", new_callable=AsyncMock)
    def test_01_guest_endpoint_rate_limit_blocks_4th_request(self, mock_exec):
        """Guest users on expensive AI job submit route are limited to 3 req/min."""
        # Use unique client IP via header simulation
        random_ip = f"203.0.113.{uuid.uuid4().hex[:6]}"
        headers = {
            "X-Test-Enforce-Rate-Limit": "1",
            "X-Forwarded-For": random_ip,
        }

        # First 3 submissions are accepted (202)
        for i in range(3):
            res = self.client.post(
                "/api/v1/research/jobs",
                json={"query": f"rate limit test {i}", "max_results": 2},
                headers=headers,
            )
            self.assertEqual(res.status_code, 202, f"Request {i+1} should be accepted")

        # 4th submission is rejected with 429
        res4 = self.client.post(
            "/api/v1/research/jobs",
            json={"query": "rate limit test 4", "max_results": 2},
            headers=headers,
        )
        self.assertEqual(res4.status_code, 429)
        self.assertIn("Retry-After", res4.headers)
        self.assertIn("X-RateLimit-Limit", res4.headers)
        self.assertEqual(res4.headers["X-RateLimit-Limit"], "3")
        self.assertEqual(res4.headers["X-RateLimit-Remaining"], "0")
        self.assertIn("Too many AI requests", res4.json()["detail"])

    @patch.object(JobService, "_execute_job", new_callable=AsyncMock)
    def test_02_rate_limit_isolation_between_endpoints(self, mock_exec):
        """Reaching rate limit on /jobs does not block /history or other DB routes."""
        db = self.TestSession()
        user = db_models.User(
            email=f"iso_{uuid.uuid4().hex[:6]}@example.com",
            hashed_password=hash_password("Pass1234!"),
            full_name="Iso User",
        )
        db.add(user)
        db.commit()
        db.refresh(user)
        user_id = user.id
        db.close()

        token = create_access_token(subject=str(user_id))
        headers = {
            "Authorization": f"Bearer {token}",
            "X-Test-Enforce-Rate-Limit": "1",
        }

        # Exhaust 8 submissions for auth user
        for i in range(8):
            res = self.client.post(
                "/api/v1/research/jobs",
                json={"query": f"auth limit test {i}", "max_results": 2},
                headers=headers,
            )
            self.assertEqual(res.status_code, 202)

        # 9th submission is blocked
        res9 = self.client.post(
            "/api/v1/research/jobs",
            json={"query": "auth limit test 9", "max_results": 2},
            headers=headers,
        )
        self.assertEqual(res9.status_code, 429)

        # But calling /history works normally (200 OK) because limits are endpoint-isolated
        hist_res = self.client.get("/history", headers=headers)
        self.assertEqual(hist_res.status_code, 200)

    def test_03_global_middleware_429_includes_cors_and_proxy_ip_headers(self):
        """Global middleware 429 must include CORS headers and isolate clients via X-Forwarded-For."""
        from app.core.config import settings

        ip_a = f"198.51.100.{uuid.uuid4().hex[:6]}"
        ip_b = f"198.51.100.{uuid.uuid4().hex[:6]}"
        base_headers = {
            "Origin": "http://localhost:3000",
            "X-Test-Enforce-Rate-Limit": "1",
        }

        with patch.object(settings, "RATE_LIMIT_ANON_PER_MINUTE", 2):
            for _ in range(2):
                ok_res = self.client.get("/auth/me", headers={**base_headers, "X-Forwarded-For": ip_a})
                self.assertNotEqual(ok_res.status_code, 429)

            blocked_res = self.client.get("/auth/me", headers={**base_headers, "X-Forwarded-For": ip_a})
            self.assertEqual(blocked_res.status_code, 429)
            self.assertEqual(blocked_res.headers.get("access-control-allow-origin"), "http://localhost:3000")
            self.assertIn("Retry-After", blocked_res.headers.get("access-control-expose-headers", ""))
            self.assertIn("x-request-id", {k.lower() for k in blocked_res.headers.keys()})

            # Different forwarded client IP behind reverse proxy stays unaffected
            other_res = self.client.get("/auth/me", headers={**base_headers, "X-Forwarded-For": ip_b})
            self.assertNotEqual(other_res.status_code, 429)

    def test_04_rejected_requests_do_not_consume_window_quota(self):
        """Blocked 429 retries must not append timestamps or prolong the sliding-window block."""
        from app.core.redis import check_rate_limit, _in_memory_rate_limits

        async def _verify():
            ident = f"quota_{uuid.uuid4().hex[:8]}"
            with patch("app.core.redis.get_redis_client", return_value=None):
                ok1, rem1, _ = await check_rate_limit(ident, limit=2, window_seconds=1)
                ok2, rem2, _ = await check_rate_limit(ident, limit=2, window_seconds=1)
                self.assertTrue(ok1)
                self.assertTrue(ok2)
                self.assertEqual(rem1, 1)
                self.assertEqual(rem2, 0)

                for _ in range(5):
                    blocked, rem_b, retry = await check_rate_limit(ident, limit=2, window_seconds=1)
                    self.assertFalse(blocked)
                    self.assertEqual(rem_b, 0)
                    self.assertGreaterEqual(retry, 1)

                self.assertEqual(len(_in_memory_rate_limits[f"rate:{ident}"]), 2)
                await asyncio.sleep(1.05)

                ok_after, _, _ = await check_rate_limit(ident, limit=2, window_seconds=1)
                self.assertTrue(ok_after)

        _run(_verify())

    def test_05_redis_rate_limiter_removes_rejected_member(self):
        """Redis path must zrem blocked request member so retries never extend lockout."""
        from unittest.mock import MagicMock
        from app.core.redis import check_rate_limit

        mock_pipe = MagicMock()
        mock_pipe.execute = AsyncMock(return_value=[0, 1, 4, True])
        mock_client = MagicMock()
        mock_client.pipeline.return_value = mock_pipe
        mock_client.zrem = AsyncMock(return_value=1)
        mock_client.zrange = AsyncMock(return_value=[("oldest", time.time() - 10)])

        async def _verify():
            with patch("app.core.redis.get_redis_client", return_value=mock_client):
                allowed, rem, retry = await check_rate_limit("redis_user", limit=3, window_seconds=60)
                self.assertFalse(allowed)
                self.assertEqual(rem, 0)
                self.assertGreaterEqual(retry, 49)
                mock_client.zrem.assert_awaited_once()

        _run(_verify())


if __name__ == "__main__":
    unittest.main()
