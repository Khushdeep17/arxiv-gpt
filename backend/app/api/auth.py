import logging
import time
from typing import Optional
from urllib.parse import urlparse
from fastapi import APIRouter, Depends, Header, HTTPException, status
from sqlalchemy import select, func
from sqlalchemy.orm import Session
from sqlalchemy.exc import IntegrityError

from app.db.session import get_db
from app.models.db_models import User, Search, SavedPaper
from app.models.schemas import (
    UserCreate,
    UserLogin,
    UserResponse,
    AuthResponse,
    UserProfileUpdate,
    PasswordSetRequest,
    PasswordChangeRequest,
    UserProfileResponse,
    GoogleAuthRequest,
    ForgotPasswordRequest,
    ResetPasswordRequest,
)
from app.core.config import DEFAULT_LOCAL_CORS_ORIGINS, settings
from app.core.rate_limit import rate_limit
from app.core.security import (
    hash_password,
    verify_password,
    create_access_token,
    decode_access_token,
    create_password_reset_token,
    decode_password_reset_token,
)
from app.core.redis import (
    blacklist_token,
    is_token_blacklisted,
    invalidate_user_sessions,
)
from app.api.deps import get_current_user
from app.services.persistence_service import PersistenceService

logger = logging.getLogger(__name__)

router = APIRouter(prefix="/auth", tags=["auth"])

_auth_public_rate_limit = rate_limit(
    guest_limit=10,
    user_limit=20,
    window_seconds=60,
    detail_prefix="Too many authentication attempts",
)
_auth_sensitive_rate_limit = rate_limit(
    guest_limit=10,
    user_limit=10,
    window_seconds=60,
    detail_prefix="Too many password attempts",
)


def _build_user_profile_response(db: Session, user: User) -> UserProfileResponse:
    """Build a full user profile response with usage counts."""
    total_searches = db.scalar(
        select(func.count(Search.id)).where(Search.user_id == user.id)
    ) or 0
    saved_papers_count = db.scalar(
        select(func.count(SavedPaper.id)).where(SavedPaper.user_id == user.id)
    ) or 0
    return UserProfileResponse(
        id=user.id,
        email=user.email,
        full_name=user.full_name,
        is_active=user.is_active,
        role=user.role,
        auth_provider=user.auth_provider,
        avatar_url=user.avatar_url,
        has_password=user.has_password,
        created_at=user.created_at,
        total_searches=total_searches,
        saved_papers_count=saved_papers_count,
    )


async def _blacklist_bearer_header(authorization: Optional[str]) -> None:
    """Revoke the Bearer JWT in the Authorization header for its remaining lifetime."""
    if not authorization or not authorization.startswith("Bearer "):
        return
    token = authorization.split("Bearer ", 1)[1].strip()
    if not token:
        return
    try:
        payload = decode_access_token(token)
        jti = payload.get("jti") or token
        remaining = int(payload.get("exp", 0) - time.time())
        await blacklist_token(jti, ttl_seconds=max(60, remaining))
    except Exception as exc:
        logger.debug("Failed to blacklist bearer token: %s", exc)


def _is_allowed_google_redirect_uri(redirect_uri: str) -> bool:
    """Validate client-supplied OAuth redirect_uri against trusted app origins."""
    candidate = redirect_uri.strip()
    configured_default = (settings.GOOGLE_REDIRECT_URI or "").strip()
    if configured_default and candidate == configured_default:
        return True

    parsed = urlparse(candidate)
    if parsed.scheme not in ("http", "https") or not parsed.netloc:
        return False
    if parsed.query or parsed.fragment or parsed.path != "/auth/google/callback":
        return False

    allowed_origins = set()
    if settings.FRONTEND_URL:
        allowed_origins.add(settings.FRONTEND_URL.rstrip("/").lower())
    for origin in settings.CORS_ORIGINS or []:
        if origin and origin != "*":
            allowed_origins.add(origin.rstrip("/").lower())
    if not settings.RENDER:
        for origin in DEFAULT_LOCAL_CORS_ORIGINS:
            allowed_origins.add(origin.rstrip("/").lower())

    origin = f"{parsed.scheme}://{parsed.netloc}".lower()
    return origin in allowed_origins


@router.get("/config")
def get_auth_config():
    """
    Public authentication capability metadata for frontend initialization.
    Exposes only public OAuth client ID (never client secrets).
    """
    return {
        "google_enabled": bool(settings.GOOGLE_CLIENT_ID),
        "google_client_id": settings.GOOGLE_CLIENT_ID,
        "google_redirect_uri": settings.GOOGLE_REDIRECT_URI,
    }


@router.post(
    "/register",
    response_model=AuthResponse,
    status_code=status.HTTP_201_CREATED,
    dependencies=[Depends(_auth_public_rate_limit)],
)
def register(request: UserCreate, db: Session = Depends(get_db)):
    """
    Registers a new user account.
    Normalizes email, checks case-insensitively for duplicates, hashes password using Argon2id,
    persists the user, and returns an access JWT along with public user details.
    """
    normalized_email = request.email.strip().lower()

    # Pre-check for existing account with case insensitivity
    existing = db.scalar(select(User).where(func.lower(User.email) == normalized_email))
    if existing:
        raise HTTPException(
            status_code=status.HTTP_409_CONFLICT,
            detail="Email already registered",
        )

    hashed_pw = hash_password(request.password)

    clean_full_name = (
        request.full_name.strip()[:255]
        if isinstance(request.full_name, str) and request.full_name.strip()
        else None
    )

    new_user = User(
        email=normalized_email,
        hashed_password=hashed_pw,
        full_name=clean_full_name,
        is_active=True,
        role="user",
        auth_provider="local",
    )

    try:
        db.add(new_user)
        db.commit()
        db.refresh(new_user)
        logger.info(f"User registered successfully: id={new_user.id}")
    except IntegrityError:
        db.rollback()
        raise HTTPException(
            status_code=status.HTTP_409_CONFLICT,
            detail="Email already registered",
        )

    access_token = create_access_token(subject=str(new_user.id))

    return AuthResponse(
        access_token=access_token,
        token_type="bearer",
        user=UserResponse.model_validate(new_user),
    )


@router.post(
    "/login",
    response_model=AuthResponse,
    dependencies=[Depends(_auth_public_rate_limit)],
)
def login(request: UserLogin, db: Session = Depends(get_db)):
    """
    Authenticates a user by email and password.
    Returns a generic 401 response on any authentication failure to prevent user enumeration.
    """
    invalid_credentials_exc = HTTPException(
        status_code=status.HTTP_401_UNAUTHORIZED,
        detail="Invalid email or password",
        headers={"WWW-Authenticate": "Bearer"},
    )

    normalized_email = request.email.strip().lower()

    user = db.scalar(select(User).where(func.lower(User.email) == normalized_email))
    if not user:
        raise invalid_credentials_exc

    # OAuth users have no local password — guide them to use their OAuth provider
    if user.hashed_password is None:
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST,
            detail=f"This account uses {user.auth_provider} sign-in. Please use that provider to log in.",
        )

    if not verify_password(request.password, user.hashed_password):
        raise invalid_credentials_exc

    if not user.is_active:
        raise HTTPException(
            status_code=status.HTTP_401_UNAUTHORIZED,
            detail="Inactive user account",
            headers={"WWW-Authenticate": "Bearer"},
        )

    access_token = create_access_token(subject=str(user.id))

    return AuthResponse(
        access_token=access_token,
        token_type="bearer",
        user=UserResponse.model_validate(user),
    )


@router.get("/me", response_model=UserProfileResponse)
def get_me(current_user: User = Depends(get_current_user), db: Session = Depends(get_db)):
    """
    Returns full profile information along with user usage stats.
    """
    return _build_user_profile_response(db, current_user)


@router.patch("/profile", response_model=UserProfileResponse)
def update_profile(
    payload: UserProfileUpdate,
    current_user: User = Depends(get_current_user),
    db: Session = Depends(get_db),
):
    """
    Updates mutable account settings: full_name and avatar_url.
    """
    if "full_name" in payload.model_fields_set:
        current_user.full_name = payload.full_name.strip() if payload.full_name else None
    if "avatar_url" in payload.model_fields_set:
        current_user.avatar_url = payload.avatar_url

    db.add(current_user)
    db.commit()
    db.refresh(current_user)

    return _build_user_profile_response(db, current_user)


@router.post(
    "/set-password",
    response_model=AuthResponse,
    dependencies=[Depends(_auth_sensitive_rate_limit)],
)
async def set_password(
    payload: PasswordSetRequest,
    current_user: User = Depends(get_current_user),
    authorization: Optional[str] = Header(None),
    db: Session = Depends(get_db),
):
    """
    Allows an OAuth-registered user (who has no local password yet) to set a local password,
    enabling email+password sign-in alongside OAuth.
    """
    if current_user.hashed_password is not None:
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST,
            detail="A password is already set on this account. Use change-password instead.",
        )

    current_user.hashed_password = hash_password(payload.new_password)
    db.add(current_user)
    db.commit()
    db.refresh(current_user)

    await _blacklist_bearer_header(authorization)
    await invalidate_user_sessions(str(current_user.id))
    new_token = create_access_token(subject=str(current_user.id))
    return AuthResponse(
        access_token=new_token,
        token_type="bearer",
        user=UserResponse.model_validate(current_user),
    )


@router.post(
    "/change-password",
    response_model=AuthResponse,
    dependencies=[Depends(_auth_sensitive_rate_limit)],
)
async def change_password(
    payload: PasswordChangeRequest,
    current_user: User = Depends(get_current_user),
    authorization: Optional[str] = Header(None),
    db: Session = Depends(get_db),
):
    """
    Verifies old password, updates password hash using Argon2id, revokes current session token,
    and returns a fresh access token.
    """
    if current_user.hashed_password is None:
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST,
            detail="Password change is not available for OAuth accounts. Use your identity provider.",
        )

    if not verify_password(payload.old_password, current_user.hashed_password):
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST,
            detail="Current password verification failed",
        )

    current_user.hashed_password = hash_password(payload.new_password)
    db.add(current_user)
    db.commit()
    db.refresh(current_user)

    # Invalidate previous token & all earlier active sessions for this user
    await _blacklist_bearer_header(authorization)
    await invalidate_user_sessions(str(current_user.id))

    # Issue fresh token (strictly after invalidation timestamp)
    new_token = create_access_token(subject=str(current_user.id))
    return AuthResponse(
        access_token=new_token,
        token_type="bearer",
        user=UserResponse.model_validate(current_user),
    )


@router.post("/logout")
async def logout(
    current_user: User = Depends(get_current_user),
    authorization: Optional[str] = Header(None),
):
    """
    Revokes the current JWT session token by writing it to the Redis token blacklist.
    """
    await _blacklist_bearer_header(authorization)

    return {"message": "Successfully logged out and token invalidated."}


@router.delete("/account", status_code=status.HTTP_204_NO_CONTENT)
async def delete_account(
    current_user: User = Depends(get_current_user),
    authorization: Optional[str] = Header(None),
    db: Session = Depends(get_db),
):
    """
    Deletes the authenticated user account and cascades cleanup of search history,
    saved papers, unreferenced papers/summaries, and orphaned PDF/cache artifacts.
    """
    from app.api.routes import purge_deleted_search_artifacts

    user_id = current_user.id
    cleanup = PersistenceService.delete_user_with_cleanup(db, current_user)
    logger.info("User account deleted: id=%s", user_id)

    await purge_deleted_search_artifacts(
        deleted_papers=cleanup.get("deleted_papers") or [],
        orphaned_pdfs=cleanup.get("orphaned_pdfs") or [],
    )

    await _blacklist_bearer_header(authorization)
    await invalidate_user_sessions(str(user_id))

    return None


# ===========================================================================
# Google OAuth2
# ===========================================================================

@router.post(
    "/google",
    response_model=AuthResponse,
    dependencies=[Depends(_auth_public_rate_limit)],
)
async def google_oauth(request: GoogleAuthRequest, db: Session = Depends(get_db)):
    """
    Authenticates or registers a user via Google OAuth2.

    Accepts either:
    - ``id_token`` from Google Identity Services on the frontend, or
    - ``code`` (authorization code) exchanged via Google's token endpoint.

    Verifies the credential with Google, extracts email, full_name, and avatar_url, then:
    - Finds existing user by email → issues access token.
    - New email → creates account with auth_provider='google', hashed_password=None, role='user'.
    """
    if not settings.GOOGLE_CLIENT_ID:
        raise HTTPException(
            status_code=status.HTTP_503_SERVICE_UNAVAILABLE,
            detail="Google OAuth is not configured on this server.",
        )

    if request.redirect_uri and not _is_allowed_google_redirect_uri(request.redirect_uri):
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST,
            detail="Invalid OAuth redirect URI.",
        )

    import httpx as _httpx

    id_token_to_verify = request.id_token
    token_info: Optional[dict] = None

    try:
        async with _httpx.AsyncClient(timeout=10.0) as client:
            if not id_token_to_verify and request.code:
                if not settings.GOOGLE_CLIENT_SECRET:
                    raise HTTPException(
                        status_code=status.HTTP_503_SERVICE_UNAVAILABLE,
                        detail="Google OAuth client secret is not configured on this server.",
                    )
                token_resp = await client.post(
                    "https://oauth2.googleapis.com/token",
                    data={
                        "code": request.code,
                        "client_id": settings.GOOGLE_CLIENT_ID,
                        "client_secret": settings.GOOGLE_CLIENT_SECRET,
                        "redirect_uri": request.redirect_uri or settings.GOOGLE_REDIRECT_URI,
                        "grant_type": "authorization_code",
                    },
                )
                if token_resp.status_code != 200:
                    raise HTTPException(
                        status_code=status.HTTP_401_UNAUTHORIZED,
                        detail="Google authorization code exchange failed.",
                    )
                token_data = token_resp.json()
                id_token_to_verify = token_data.get("id_token")

                if not id_token_to_verify:
                    access_tok = token_data.get("access_token")
                    if not access_tok:
                        raise HTTPException(
                            status_code=status.HTTP_401_UNAUTHORIZED,
                            detail="Google response did not include credentials.",
                        )
                    userinfo_resp = await client.get(
                        "https://www.googleapis.com/oauth2/v3/userinfo",
                        headers={"Authorization": f"Bearer {access_tok}"},
                    )
                    if userinfo_resp.status_code != 200:
                        raise HTTPException(
                            status_code=status.HTTP_401_UNAUTHORIZED,
                            detail="Failed to retrieve Google user profile.",
                        )
                    token_info = userinfo_resp.json()

            if token_info is None:
                resp = await client.get(
                    "https://oauth2.googleapis.com/tokeninfo",
                    params={"id_token": id_token_to_verify},
                )
                if resp.status_code != 200:
                    raise HTTPException(
                        status_code=status.HTTP_401_UNAUTHORIZED,
                        detail="Google token verification failed.",
                    )
                token_info = resp.json()

                # Validate audience for ID tokens
                aud = token_info.get("aud", "")
                if aud != settings.GOOGLE_CLIENT_ID:
                    raise HTTPException(
                        status_code=status.HTTP_401_UNAUTHORIZED,
                        detail="Google token audience mismatch.",
                    )
    except HTTPException:
        raise
    except Exception as exc:
        logger.error("Google token verification error: %s", exc)
        raise HTTPException(
            status_code=status.HTTP_401_UNAUTHORIZED,
            detail="Could not verify Google credential.",
        )

    if token_info.get("email_verified") not in (True, "true", "True"):
        raise HTTPException(
            status_code=status.HTTP_401_UNAUTHORIZED,
            detail="Google email address is not verified.",
        )

    google_email = (token_info.get("email") or "").strip().lower()
    if not google_email:
        raise HTTPException(
            status_code=status.HTTP_422_UNPROCESSABLE_ENTITY,
            detail="Google account does not expose an email address.",
        )

    raw_full_name = token_info.get("name") or token_info.get("given_name") or None
    full_name = (
        raw_full_name.strip()[:255]
        if isinstance(raw_full_name, str) and raw_full_name.strip()
        else None
    )
    avatar_url = token_info.get("picture") or None

    # Find or create user
    user = db.scalar(select(User).where(func.lower(User.email) == google_email))
    if user is None:
        user = User(
            email=google_email,
            hashed_password=None,
            full_name=full_name,
            avatar_url=avatar_url,
            is_active=True,
            role="user",
            auth_provider="google",
        )
        try:
            db.add(user)
            db.commit()
            db.refresh(user)
            logger.info("Google OAuth: new user created id=%s email=%s", user.id, google_email)
        except IntegrityError:
            db.rollback()
            user = db.scalar(select(User).where(func.lower(User.email) == google_email))
            if user is None:
                raise HTTPException(
                    status_code=status.HTTP_500_INTERNAL_SERVER_ERROR,
                    detail="Failed to create user account.",
                )
    else:
        changed = False
        if not user.full_name and full_name:
            user.full_name = full_name
            changed = True
        if not user.avatar_url and avatar_url:
            user.avatar_url = avatar_url
            changed = True
        if changed:
            db.add(user)
            db.commit()
            db.refresh(user)
        logger.info("Google OAuth: existing user signed in id=%s", user.id)

    if not user.is_active:
        raise HTTPException(
            status_code=status.HTTP_401_UNAUTHORIZED,
            detail="Inactive user account",
            headers={"WWW-Authenticate": "Bearer"},
        )

    access_token = create_access_token(subject=str(user.id))
    user_response = UserResponse.model_validate(user)
    if avatar_url and not user_response.avatar_url:
        user_response.avatar_url = avatar_url
    return AuthResponse(
        access_token=access_token,
        token_type="bearer",
        user=user_response,
    )


# ===========================================================================
# Forgot Password / Reset Password
# ===========================================================================

@router.post(
    "/forgot-password",
    status_code=status.HTTP_200_OK,
    dependencies=[Depends(_auth_public_rate_limit)],
)
async def forgot_password(request: ForgotPasswordRequest, db: Session = Depends(get_db)):
    """
    Initiates the password-reset flow.

    Always returns 200 OK regardless of whether the email is registered,
    preventing user enumeration attacks.  Works for both local and Google-registered
    accounts so Google users can also set a local password if desired.
    """
    from app.services.email_service import send_password_reset_email

    normalized_email = request.email.strip().lower()
    user = db.scalar(select(User).where(func.lower(User.email) == normalized_email))

    if user and user.is_active:
        reset_token = create_password_reset_token(normalized_email)
        await send_password_reset_email(normalized_email, reset_token)
    else:
        logger.debug("Forgot-password requested for unknown/inactive email: %s", normalized_email)

    return {"message": "If that email is registered, a password-reset link has been sent."}


@router.post(
    "/reset-password",
    status_code=status.HTTP_200_OK,
    dependencies=[Depends(_auth_public_rate_limit)],
)
async def reset_password(request: ResetPasswordRequest, db: Session = Depends(get_db)):
    """
    Completes the password-reset flow.

    Validates the signed reset JWT (including single-use JTI check), hashes the
    new password with Argon2id, updates the user record, blacklists the reset
    token against replay, and invalidates all existing user sessions.
    Returns 400 for any token problem (expired, tampered, replayed, wrong type).
    """
    payload = decode_password_reset_token(request.token)
    if not payload:
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST,
            detail="Invalid or expired password-reset token.",
        )

    jti = payload.get("jti")
    if jti and await is_token_blacklisted(f"pwreset:{jti}"):
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST,
            detail="Invalid or expired password-reset token.",
        )

    email = payload["sub"]
    user = db.scalar(select(User).where(func.lower(User.email) == email))
    if not user or not user.is_active:
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST,
            detail="Invalid or expired password-reset token.",
        )

    user.hashed_password = hash_password(request.new_password)
    db.add(user)
    db.commit()

    # Enforce single-use reset token and revoke all existing user JWT sessions
    if jti:
        remaining = max(60, int(payload.get("exp", 0) - time.time()))
        await blacklist_token(f"pwreset:{jti}", ttl_seconds=remaining)
    await invalidate_user_sessions(str(user.id))

    logger.info("Password reset completed and sessions invalidated for user id=%s", user.id)

    return {"message": "Password has been reset successfully. You may now log in with your new password."}
