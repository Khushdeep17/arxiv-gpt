"""Advanced authentication & authorization tests.

Covers:
- Google OAuth2 login flow (ID token & authorization code exchange, mocked Google API).
- Forgot-password and reset-password flows (mocked Resend API + dev fallback).
- Expired, tampered, wrong-type, and replayed reset token rejection.
- Session invalidation across active JWTs after password reset & password change.
- RBAC: require_admin returns 401 unauthenticated, 403 for users, 200 for admins.
- IDOR: User A cannot view, modify, or delete User B's saved papers or search history.
"""
import asyncio
import os
import uuid
import unittest
from datetime import datetime, timedelta, timezone
from unittest.mock import patch, AsyncMock, MagicMock

os.environ.setdefault("GROQ_API_KEY", "mock_groq_key_for_testing")
os.environ.setdefault("JWT_SECRET_KEY", "mock_test_jwt_secret_key_advanced_auth_32b!")
os.environ.setdefault("GOOGLE_CLIENT_ID", "mock-google-client-id.apps.googleusercontent.com")
os.environ.setdefault("GOOGLE_CLIENT_SECRET", "mock-google-client-secret")

import jwt
from starlette.testclient import TestClient
from sqlalchemy.orm import sessionmaker
from sqlalchemy import select

from app.db.base import Base
from app.db.session import get_db
from app.models.db_models import User, SavedPaper, Paper
from app.main import app as fastapi_app
from app.core.config import settings
from app.core.redis import _in_memory_session_revocations, _in_memory_token_blacklist
from app.core.security import (
    create_access_token,
    create_password_reset_token,
    verify_password_reset_token,
)
from app.services.persistence_service import PersistenceService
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


class TestAdvancedAuth(unittest.TestCase):

    @classmethod
    def setUpClass(cls):
        cls._orig_redis_url = settings.REDIS_URL
        cls._orig_google_client_id = settings.GOOGLE_CLIENT_ID
        cls._orig_google_client_secret = settings.GOOGLE_CLIENT_SECRET
        settings.REDIS_URL = None  # Keep tests isolated in-memory without touching live Redis
        settings.GOOGLE_CLIENT_ID = "mock-google-client-id.apps.googleusercontent.com"
        settings.GOOGLE_CLIENT_SECRET = "mock-google-client-secret"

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
        settings.REDIS_URL = cls._orig_redis_url
        settings.GOOGLE_CLIENT_ID = cls._orig_google_client_id
        settings.GOOGLE_CLIENT_SECRET = cls._orig_google_client_secret
        fastapi_app.dependency_overrides.pop(get_db, None)
        safe_teardown_test_db(cls.test_engine)

    def tearDown(self):
        _in_memory_session_revocations.clear()
        _in_memory_token_blacklist.clear()
        session = self.TestSession()
        try:
            safe_clean_test_tables(session, self.test_engine)
        finally:
            session.close()

    # ------------------------------------------------------------------
    # Helpers
    # ------------------------------------------------------------------
    def _register(self, email, password="TestPass1234!", full_name=None):
        return self.client.post(
            "/auth/register",
            json={"email": email, "password": password, "full_name": full_name},
        )

    def _make_admin(self, user_id):
        db = self.TestSession()
        try:
            user = db.get(User, user_id)
            user.role = "admin"
            db.commit()
        finally:
            db.close()

    # ==================================================================
    # Auth Config Endpoint
    # ==================================================================
    def test_00_auth_config_exposes_public_google_status(self):
        """GET /auth/config returns google_enabled and client ID without secrets."""
        res = self.client.get("/auth/config")
        self.assertEqual(res.status_code, 200)
        data = res.json()
        self.assertTrue(data["google_enabled"])
        self.assertEqual(data["google_client_id"], settings.GOOGLE_CLIENT_ID)
        self.assertNotIn("google_client_secret", data)

    # ==================================================================
    # Google OAuth2 — new user creation (ID token)
    # ==================================================================
    def test_01_google_oauth_creates_new_user(self):
        """POST /auth/google with a valid Google ID token creates a new account."""
        mock_token_info = {
            "aud": settings.GOOGLE_CLIENT_ID,
            "email": "new_google_user@gmail.com",
            "email_verified": "true",
            "name": "Google New User",
            "picture": "https://lh3.googleusercontent.com/avatar.png",
            "sub": "google-uid-001",
        }

        mock_resp = MagicMock()
        mock_resp.status_code = 200
        mock_resp.json.return_value = mock_token_info

        with patch("httpx.AsyncClient.get", new=AsyncMock(return_value=mock_resp)):
            res = self.client.post("/auth/google", json={"id_token": "fake.google.id.token"})

        self.assertEqual(res.status_code, 200, res.text)
        data = res.json()
        self.assertIn("access_token", data)
        self.assertEqual(data["user"]["email"], "new_google_user@gmail.com")
        self.assertEqual(data["user"]["auth_provider"], "google")
        self.assertEqual(data["user"]["role"], "user")
        self.assertEqual(data["user"]["avatar_url"], "https://lh3.googleusercontent.com/avatar.png")

        # Verify DB record
        db = self.TestSession()
        try:
            user = db.scalar(select(User).where(User.email == "new_google_user@gmail.com"))
            self.assertIsNotNone(user)
            self.assertIsNone(user.hashed_password)
            self.assertEqual(user.auth_provider, "google")
            self.assertEqual(user.role, "user")
        finally:
            db.close()

        # Verify Google-created user cannot log in via local password endpoint
        local_login = self.client.post(
            "/auth/login",
            json={"email": "new_google_user@gmail.com", "password": "SomePassword123!"},
        )
        self.assertEqual(local_login.status_code, 400)

    # ==================================================================
    # Google OAuth2 — existing user sign-in
    # ==================================================================
    def test_02_google_oauth_signs_in_existing_user(self):
        """POST /auth/google with an existing email issues a valid JWT for the same user."""
        reg = self._register("existing_google@example.com")
        self.assertEqual(reg.status_code, 201)
        original_id = reg.json()["user"]["id"]

        mock_token_info = {
            "aud": settings.GOOGLE_CLIENT_ID,
            "email": "existing_google@example.com",
            "email_verified": True,
            "name": "Existing User",
        }
        mock_resp = MagicMock()
        mock_resp.status_code = 200
        mock_resp.json.return_value = mock_token_info

        with patch("httpx.AsyncClient.get", new=AsyncMock(return_value=mock_resp)):
            res = self.client.post("/auth/google", json={"id_token": "fake.google.id.token2"})

        self.assertEqual(res.status_code, 200, res.text)
        data = res.json()
        self.assertEqual(data["user"]["id"], original_id)
        self.assertIn("access_token", data)

    # ==================================================================
    # Google OAuth2 — authorization code exchange
    # ==================================================================
    def test_02b_google_oauth_authorization_code_flow(self):
        """POST /auth/google exchanges an authorization code and issues an app JWT."""
        mock_token_exchange = MagicMock()
        mock_token_exchange.status_code = 200
        mock_token_exchange.json.return_value = {"id_token": "exchanged.google.id.token"}

        mock_token_info = MagicMock()
        mock_token_info.status_code = 200
        mock_token_info.json.return_value = {
            "aud": settings.GOOGLE_CLIENT_ID,
            "email": "code_flow_user@gmail.com",
            "email_verified": "true",
            "name": "Code Flow User",
            "picture": "https://lh3.googleusercontent.com/code.png",
        }

        with patch("httpx.AsyncClient.post", new=AsyncMock(return_value=mock_token_exchange)), patch(
            "httpx.AsyncClient.get", new=AsyncMock(return_value=mock_token_info)
        ):
            res = self.client.post(
                "/auth/google",
                json={
                    "code": "4/0AY0e-g7MockAuthorizationCode",
                    "redirect_uri": "http://localhost:3000/auth/google/callback",
                },
            )

        self.assertEqual(res.status_code, 200, res.text)
        data = res.json()
        self.assertEqual(data["user"]["email"], "code_flow_user@gmail.com")
        self.assertEqual(data["user"]["auth_provider"], "google")

    # ==================================================================
    # Google OAuth2 — audience mismatch & unverified email rejection
    # ==================================================================
    def test_03_google_oauth_rejects_wrong_audience_and_unverified_email(self):
        """POST /auth/google rejects mismatched audience or unverified email with 401."""
        wrong_aud_resp = MagicMock()
        wrong_aud_resp.status_code = 200
        wrong_aud_resp.json.return_value = {
            "aud": "wrong-client-id.apps.googleusercontent.com",
            "email": "attacker@evil.com",
            "email_verified": True,
        }

        with patch("httpx.AsyncClient.get", new=AsyncMock(return_value=wrong_aud_resp)):
            res = self.client.post("/auth/google", json={"id_token": "malicious.token"})
        self.assertEqual(res.status_code, 401)

        unverified_resp = MagicMock()
        unverified_resp.status_code = 200
        unverified_resp.json.return_value = {
            "aud": settings.GOOGLE_CLIENT_ID,
            "email": "unverified@gmail.com",
            "email_verified": "false",
        }

        with patch("httpx.AsyncClient.get", new=AsyncMock(return_value=unverified_resp)):
            res2 = self.client.post("/auth/google", json={"id_token": "unverified.token"})
        self.assertEqual(res2.status_code, 401)

    # ==================================================================
    # Forgot Password — always 200 (no user enumeration)
    # ==================================================================
    @patch("app.services.email_service.send_password_reset_email", new_callable=AsyncMock)
    def test_04_forgot_password_returns_200_for_unknown_email(self, mock_send):
        """POST /auth/forgot-password always returns 200 even for unknown emails."""
        res = self.client.post(
            "/auth/forgot-password",
            json={"email": "nobody@nonexistent-example.com"},
        )
        self.assertEqual(res.status_code, 200)
        self.assertIn("password-reset link", res.json()["message"])
        mock_send.assert_not_called()

    def test_05_forgot_password_dispatches_via_resend_and_falls_back_in_dev(self):
        """POST /auth/forgot-password sends via Resend API when key is set, or logs in dev."""
        self._register("reset_target@example.com")

        # 1. With RESEND_API_KEY configured: posts to Resend API
        mock_resend_resp = MagicMock()
        mock_resend_resp.status_code = 200
        with patch.object(settings, "RESEND_API_KEY", "re_mock_test_key"), patch(
            "httpx.AsyncClient.post", new=AsyncMock(return_value=mock_resend_resp)
        ) as mock_post:
            res = self.client.post(
                "/auth/forgot-password",
                json={"email": "reset_target@example.com"},
            )
            self.assertEqual(res.status_code, 200)
            mock_post.assert_awaited_once()
            call_kwargs = mock_post.call_args.kwargs
            self.assertEqual(call_kwargs["json"]["to"], ["reset_target@example.com"])
            self.assertIn("/reset-password?token=", call_kwargs["json"]["html"])

        # 2. Without RESEND_API_KEY: logs cleanly without crashing
        with patch.object(settings, "RESEND_API_KEY", None):
            res_dev = self.client.post(
                "/auth/forgot-password",
                json={"email": "reset_target@example.com"},
            )
            self.assertEqual(res_dev.status_code, 200)

    # ==================================================================
    # Reset Password — valid flow + session invalidation + single-use
    # ==================================================================
    def test_06_reset_password_updates_password_invalidates_sessions_and_prevents_replay(self):
        """POST /auth/reset-password updates password, revokes old JWTs, and prevents replay."""
        reg = self._register("will_reset@example.com", password="OldPassword1!")
        self.assertEqual(reg.status_code, 201)
        old_session_token = reg.json()["access_token"]

        # Confirm old session works before reset
        me_before = self.client.get("/auth/me", headers={"Authorization": f"Bearer {old_session_token}"})
        self.assertEqual(me_before.status_code, 200)

        reset_token = create_password_reset_token("will_reset@example.com")
        res = self.client.post(
            "/auth/reset-password",
            json={"token": reset_token, "new_password": "BrandNew2026!"},
        )
        self.assertEqual(res.status_code, 200)

        # Existing session token issued before reset MUST now be invalidated (401)
        me_after = self.client.get("/auth/me", headers={"Authorization": f"Bearer {old_session_token}"})
        self.assertEqual(me_after.status_code, 401)

        # Replaying the same reset token MUST fail (single-use enforcement)
        replay_res = self.client.post(
            "/auth/reset-password",
            json={"token": reset_token, "new_password": "AnotherNew2026!"},
        )
        self.assertEqual(replay_res.status_code, 400)

        # New password must work for login and new session must succeed
        login_res = self.client.post(
            "/auth/login",
            json={"email": "will_reset@example.com", "password": "BrandNew2026!"},
        )
        self.assertEqual(login_res.status_code, 200)
        new_session_token = login_res.json()["access_token"]

        me_new = self.client.get("/auth/me", headers={"Authorization": f"Bearer {new_session_token}"})
        self.assertEqual(me_new.status_code, 200)

        # Old password must NOT work
        old_res = self.client.post(
            "/auth/login",
            json={"email": "will_reset@example.com", "password": "OldPassword1!"},
        )
        self.assertEqual(old_res.status_code, 401)

    # ==================================================================
    # Reset Password — expired token
    # ==================================================================
    def test_07_reset_password_expired_token_rejected(self):
        """POST /auth/reset-password with an expired token returns 400."""
        self._register("expired_reset@example.com")

        secret = settings.get_jwt_secret_key()
        now = datetime.now(timezone.utc)
        expired_payload = {
            "sub": "expired_reset@example.com",
            "type": "password_reset",
            "iat": now - timedelta(minutes=20),
            "exp": now - timedelta(minutes=5),
            "jti": str(uuid.uuid4()),
        }
        expired_token = jwt.encode(expired_payload, secret, algorithm="HS256")

        res = self.client.post(
            "/auth/reset-password",
            json={"token": expired_token, "new_password": "NewPassword1!"},
        )
        self.assertEqual(res.status_code, 400)
        self.assertIn("Invalid or expired", res.json()["detail"])

    # ==================================================================
    # Reset Password — tampered token
    # ==================================================================
    def test_08_reset_password_tampered_token_rejected(self):
        """POST /auth/reset-password with a tampered token returns 400."""
        self._register("tamper_reset@example.com")
        valid_token = create_password_reset_token("tamper_reset@example.com")
        tampered = valid_token[:-4] + ("wxyz" if valid_token[-4:] != "wxyz" else "abcd")

        res = self.client.post(
            "/auth/reset-password",
            json={"token": tampered, "new_password": "ShouldNot1!"},
        )
        self.assertEqual(res.status_code, 400)

    # ==================================================================
    # Reset Password — wrong token type
    # ==================================================================
    def test_09_reset_password_wrong_token_type_rejected(self):
        """An access token (type=access) must not be accepted as a reset token."""
        reg = self._register("wrong_type@example.com")
        access_token = reg.json()["access_token"]

        res = self.client.post(
            "/auth/reset-password",
            json={"token": access_token, "new_password": "NewPassword1!"},
        )
        self.assertEqual(res.status_code, 400)

    # ==================================================================
    # RBAC — require_admin returns 403 for regular users
    # ==================================================================
    def test_10_rbac_admin_endpoint_rejects_regular_user(self):
        """GET /api/v1/admin/stats returns 403 for a standard user."""
        reg = self._register("regular_user@example.com")
        token = reg.json()["access_token"]

        res = self.client.get(
            "/api/v1/admin/stats",
            headers={"Authorization": f"Bearer {token}"},
        )
        self.assertEqual(res.status_code, 403)
        self.assertIn("Admin privileges required", res.json()["detail"])

    # ==================================================================
    # RBAC — require_admin grants access to admin role
    # ==================================================================
    def test_11_rbac_admin_endpoint_grants_admin_role(self):
        """GET /api/v1/admin/stats returns 200 for a user with role='admin'."""
        reg = self._register("admin_user@example.com")
        user_id = uuid.UUID(reg.json()["user"]["id"])
        self._make_admin(user_id)

        token = create_access_token(subject=str(user_id))
        res = self.client.get(
            "/api/v1/admin/stats",
            headers={"Authorization": f"Bearer {token}"},
        )
        self.assertEqual(res.status_code, 200, res.text)
        data = res.json()
        self.assertEqual(data["total_users"], 1)
        self.assertEqual(data["users_by_role"]["admin"], 1)
        self.assertIn("total_searches", data)
        self.assertIn("total_saved_papers", data)
        self.assertIn("redis_connected", data)
        self.assertIn("redis_status", data)
        self.assertIn("cache_metrics", data)

    # ==================================================================
    # RBAC — unauthenticated access returns 401 (not 403)
    # ==================================================================
    def test_12_rbac_admin_endpoint_requires_authentication(self):
        """GET /api/v1/admin/stats returns 401 when no token is supplied."""
        res = self.client.get("/api/v1/admin/stats")
        self.assertEqual(res.status_code, 401)

    # ==================================================================
    # IDOR — User A cannot view or delete User B's saved resources & searches
    # ==================================================================
    def test_13_idor_user_cannot_view_or_delete_other_users_saved_resources(self):
        """User A must not be able to view, modify, or delete User B's saved papers or searches."""
        reg_a = self._register("idor_user_a@example.com")
        reg_b = self._register("idor_user_b@example.com")
        token_a = reg_a.json()["access_token"]
        token_b = reg_b.json()["access_token"]
        user_b_id = uuid.UUID(reg_b.json()["user"]["id"])

        paper_url = "https://arxiv.org/abs/9999.11111"
        db = self.TestSession()
        try:
            paper = Paper(
                title="B's Secret Paper",
                url=paper_url,
                authors=["B Author"],
                published="2026-01-01",
                category="cs.AI",
            )
            db.add(paper)
            db.flush()
            sp = SavedPaper(user_id=user_b_id, paper_id=paper.id)
            db.add(sp)
            db.commit()
            paper_id = paper.id
            sp_id = sp.id

            search_b = PersistenceService.record_search(
                db=db,
                query="User B Confidential Search",
                max_results=1,
                enriched_papers=[],
                user_id=user_b_id,
            )
            search_b_id = search_b.id
        finally:
            db.close()

        # 1. User A cannot view User B's saved papers or URLs
        saved_a = self.client.get("/saved-papers", headers={"Authorization": f"Bearer {token_a}"})
        self.assertEqual(saved_a.status_code, 200)
        self.assertEqual(saved_a.json(), [])

        urls_a = self.client.get("/saved-papers/urls", headers={"Authorization": f"Bearer {token_a}"})
        self.assertEqual(urls_a.status_code, 200)
        self.assertEqual(urls_a.json(), [])

        # 2. User A cannot delete User B's saved paper (by paper UUID, SavedPaper UUID, or URL)
        for identifier in (str(paper_id), str(sp_id), paper_url):
            del_res = self.client.delete(
                f"/saved-papers/{identifier}",
                headers={"Authorization": f"Bearer {token_a}"},
            )
            self.assertEqual(del_res.status_code, 404)

        # Verify User B's saved paper is still intact
        saved_b = self.client.get("/saved-papers", headers={"Authorization": f"Bearer {token_b}"})
        self.assertEqual(saved_b.status_code, 200)
        self.assertEqual(len(saved_b.json()), 1)

        # 3. User A cannot view, rename, or delete User B's search history
        hist_a = self.client.get("/history", headers={"Authorization": f"Bearer {token_a}"})
        self.assertEqual(hist_a.json(), [])

        patch_res = self.client.patch(
            f"/history/{search_b_id}",
            json={"title": "Tampered"},
            headers={"Authorization": f"Bearer {token_a}"},
        )
        self.assertEqual(patch_res.status_code, 404)

        del_hist_res = self.client.delete(
            f"/history/{search_b_id}",
            headers={"Authorization": f"Bearer {token_a}"},
        )
        self.assertEqual(del_hist_res.status_code, 404)

    # ==================================================================
    # Security — verify_password_reset_token unit tests
    # ==================================================================
    def test_14_verify_password_reset_token_unit(self):
        """Unit test for create/verify password reset token round-trip."""
        email = "roundtrip@example.com"
        token = create_password_reset_token(email)
        result = verify_password_reset_token(token)
        self.assertEqual(result, email)

    def test_15_verify_password_reset_token_rejects_garbage(self):
        """verify_password_reset_token returns None for garbage input."""
        self.assertIsNone(verify_password_reset_token("not.a.token"))
        self.assertIsNone(verify_password_reset_token(""))
        self.assertIsNone(verify_password_reset_token(None))  # type: ignore[arg-type]

    # ==================================================================
    # OAuth user cannot change password via /auth/change-password
    # ==================================================================
    def test_16_oauth_user_cannot_change_password(self):
        """An OAuth account must receive 400 on POST /auth/change-password."""
        db = self.TestSession()
        try:
            oauth_user = User(
                email="oauth_no_pw@example.com",
                hashed_password=None,
                auth_provider="google",
                role="user",
                is_active=True,
            )
            db.add(oauth_user)
            db.commit()
            db.refresh(oauth_user)
            token = create_access_token(subject=str(oauth_user.id))
        finally:
            db.close()

        res = self.client.post(
            "/auth/change-password",
            json={"old_password": "anything", "new_password": "NewPass1234!"},
            headers={"Authorization": f"Bearer {token}"},
        )
        self.assertEqual(res.status_code, 400)
        self.assertIn("OAuth", res.json()["detail"])

    # ==================================================================
    # Admin stats with mocked live Redis metrics
    # ==================================================================
    def test_17_admin_stats_with_connected_redis(self):
        """GET /api/v1/admin/stats reports Redis cache hit/miss stats when connected."""
        reg = self._register("redis_admin@example.com")
        user_id = uuid.UUID(reg.json()["user"]["id"])
        self._make_admin(user_id)
        token = create_access_token(subject=str(user_id))

        async def fake_info(section):
            if section == "stats":
                return {
                    "keyspace_hits": 75,
                    "keyspace_misses": 25,
                    "total_commands_processed": 400,
                }
            return {"used_memory_human": "1.20M"}

        mock_redis = MagicMock()
        mock_redis.info = AsyncMock(side_effect=fake_info)

        with patch("app.api.admin.get_redis_client", new=AsyncMock(return_value=mock_redis)):
            res = self.client.get(
                "/api/v1/admin/stats",
                headers={"Authorization": f"Bearer {token}"},
            )

        self.assertEqual(res.status_code, 200)
        data = res.json()
        self.assertTrue(data["redis_connected"])
        self.assertEqual(data["redis_status"], "connected")
        self.assertEqual(data["redis_info"]["keyspace_hits"], 75)
        self.assertEqual(data["redis_info"]["hit_rate_percent"], 75.0)
        self.assertEqual(data["cache_metrics"]["backend"], "redis")

    # ==================================================================
    # OAuth user can set a local password & use forgot-password
    # ==================================================================
    def test_18_oauth_user_can_set_password_and_login_locally(self):
        """POST /auth/set-password lets Google OAuth users set a local password."""
        db = self.TestSession()
        try:
            oauth_user = User(
                email="oauth_setpw@gmail.com",
                hashed_password=None,
                auth_provider="google",
                role="user",
                is_active=True,
            )
            db.add(oauth_user)
            db.commit()
            db.refresh(oauth_user)
            old_token = create_access_token(subject=str(oauth_user.id))
        finally:
            db.close()

        # Before setting password, /auth/me reports has_password=False
        me_before = self.client.get("/auth/me", headers={"Authorization": f"Bearer {old_token}"})
        self.assertEqual(me_before.status_code, 200)
        self.assertFalse(me_before.json()["has_password"])

        set_res = self.client.post(
            "/auth/set-password",
            json={"new_password": "OAuthLocalPass123!"},
            headers={"Authorization": f"Bearer {old_token}"},
        )
        self.assertEqual(set_res.status_code, 200, set_res.text)
        fresh_token = set_res.json()["access_token"]
        self.assertTrue(set_res.json()["user"]["has_password"])
        self.assertEqual(set_res.json()["user"]["auth_provider"], "google")

        # Calling /auth/set-password a second time is rejected (must use change-password)
        dup_res = self.client.post(
            "/auth/set-password",
            json={"new_password": "AnotherPass123!"},
            headers={"Authorization": f"Bearer {fresh_token}"},
        )
        self.assertEqual(dup_res.status_code, 400)

        # Now local email+password login works
        login_res = self.client.post(
            "/auth/login",
            json={"email": "oauth_setpw@gmail.com", "password": "OAuthLocalPass123!"},
        )
        self.assertEqual(login_res.status_code, 200)

    def test_19_google_user_can_request_forgot_password(self):
        """Google-registered users can also receive a password reset link via forgot-password."""
        db = self.TestSession()
        try:
            db.add(
                User(
                    email="google_forgot@gmail.com",
                    hashed_password=None,
                    auth_provider="google",
                    role="user",
                    is_active=True,
                )
            )
            db.commit()
        finally:
            db.close()

        with patch(
            "app.services.email_service.send_password_reset_email", new_callable=AsyncMock
        ) as mock_send:
            mock_send.return_value = True
            res = self.client.post(
                "/auth/forgot-password",
                json={"email": "google_forgot@gmail.com"},
            )
            self.assertEqual(res.status_code, 200)
            mock_send.assert_awaited_once()

    def test_20_profile_avatar_url_persistence_and_xss_rejection(self):
        """PATCH /auth/profile saves valid avatar URLs/data-URIs and rejects SVG/javascript."""
        reg = self._register("pfp_user@example.com")
        token = reg.json()["access_token"]
        headers = {"Authorization": f"Bearer {token}"}

        # Unsafe schemes must be rejected
        for bad_avatar in ("javascript:alert(1)", "data:image/svg+xml;base64,PHN2Zz4="):
            bad_res = self.client.patch(
                "/auth/profile",
                json={"avatar_url": bad_avatar},
                headers=headers,
            )
            self.assertEqual(bad_res.status_code, 422)

        # Valid raster data URI persists cleanly
        sample_png = "data:image/png;base64,iVBORw0KGgoAAAANSUhEUgAAAAEAAAABCAYAAAAfFcSJAAAADUlEQVR42mNk+M9QDwADhgGAWjR9awAAAABJRU5ErkJggg=="
        ok_res = self.client.patch(
            "/auth/profile",
            json={"avatar_url": sample_png},
            headers=headers,
        )
        self.assertEqual(ok_res.status_code, 200)
        self.assertEqual(ok_res.json()["avatar_url"], sample_png)

        # Updating only full_name preserves existing avatar_url
        name_res = self.client.patch(
            "/auth/profile",
            json={"full_name": "PFP Preserved"},
            headers=headers,
        )
        self.assertEqual(name_res.status_code, 200)
        self.assertEqual(name_res.json()["avatar_url"], sample_png)

    def test_21_register_sets_explicit_local_role_and_provider(self):
        """POST /auth/register explicitly assigns role='user' and auth_provider='local'."""
        res = self._register("explicit_local@example.com")
        self.assertEqual(res.status_code, 201, res.text)
        user = res.json()["user"]
        self.assertEqual(user["role"], "user")
        self.assertEqual(user["auth_provider"], "local")
        self.assertTrue(user["has_password"])

    def test_22_google_oauth_rejects_untrusted_redirect_uri(self):
        """POST /auth/google rejects arbitrary or host-spoofed redirect_uri values with 400."""
        bad_uris = [
            "https://evil.example/auth/google/callback",
            "https://localhost:3000.evil.com/auth/google/callback",
            "http://localhost:3000/wrong-callback",
            "http://localhost:3000/auth/google/callback?next=https://evil.example",
            "javascript:alert(1)",
        ]
        for bad_uri in bad_uris:
            res = self.client.post(
                "/auth/google",
                json={"code": "mock-code", "redirect_uri": bad_uri},
            )
            self.assertEqual(res.status_code, 400, f"Expected 400 for {bad_uri}, got {res.status_code}")
            self.assertIn("Invalid OAuth redirect URI", res.json()["detail"])

    def test_23_email_service_escapes_html_in_reset_link(self):
        """_build_reset_html escapes HTML attribute characters in reset_link."""
        from app.services.email_service import _build_reset_html

        malicious_link = 'https://app.example/reset-password?token=abc"><script>alert(1)</script>'
        rendered = _build_reset_html(malicious_link)
        self.assertNotIn('"><script>', rendered)
        self.assertIn("&quot;&gt;&lt;script&gt;alert(1)&lt;/script&gt;", rendered)

    def test_24_auth_endpoints_enforce_rate_limiting(self):
        """Sensitive public auth endpoints enforce per-route rate limits with 429 + Retry-After."""
        headers = {
            "X-Test-Enforce-Rate-Limit": "1",
            "X-Forwarded-For": "198.51.100.77",
        }
        # Register one real account so /login reaches verification
        self._register("ratelimit_target@example.com", password="RateLimitPass1!")

        # Guest limit on public auth routes is 10 per 60s window
        for attempt in range(10):
            res = self.client.post(
                "/auth/login",
                json={"email": "ratelimit_target@example.com", "password": "WrongPassword1!"},
                headers=headers,
            )
            self.assertEqual(res.status_code, 401, f"Attempt {attempt + 1} unexpected status: {res.text}")

        blocked = self.client.post(
            "/auth/login",
            json={"email": "ratelimit_target@example.com", "password": "WrongPassword1!"},
            headers=headers,
        )
        self.assertEqual(blocked.status_code, 429, blocked.text)
        self.assertIn("Too many authentication attempts", blocked.json()["detail"])
        self.assertIn("Retry-After", blocked.headers)

    def test_25_missing_resend_key_never_logs_reset_link_in_production(self):
        """When RENDER=True and RESEND_API_KEY is missing, reset links must not appear in logs."""
        import asyncio
        from app.core.config import settings
        from app.services.email_service import send_password_reset_email

        try:
            loop = asyncio.get_event_loop()
            if loop.is_closed():
                loop = asyncio.new_event_loop()
                asyncio.set_event_loop(loop)
        except RuntimeError:
            loop = asyncio.new_event_loop()
            asyncio.set_event_loop(loop)

        with patch.object(settings, "RESEND_API_KEY", None), patch.object(settings, "RENDER", True):
            with self.assertLogs("app.services.email_service", level="ERROR") as logs:
                ok = loop.run_until_complete(
                    send_password_reset_email("prod@example.com", "secret-reset-jwt-token")
                )
            self.assertFalse(ok)
            joined = "\n".join(logs.output)
            self.assertNotIn("secret-reset-jwt-token", joined)
            self.assertNotIn("/reset-password?token=", joined)


if __name__ == "__main__":
    unittest.main()
