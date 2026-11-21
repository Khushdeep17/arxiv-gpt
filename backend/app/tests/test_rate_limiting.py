import os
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


if __name__ == "__main__":
    unittest.main()
