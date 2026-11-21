import logging
from typing import Optional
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
    PasswordChangeRequest,
    UserProfileResponse,
)
from app.core.security import hash_password, verify_password, create_access_token, decode_access_token
from app.core.redis import blacklist_token
from app.api.deps import get_current_user

logger = logging.getLogger(__name__)

router = APIRouter(prefix="/auth", tags=["auth"])


@router.post("/register", response_model=AuthResponse, status_code=status.HTTP_201_CREATED)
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

    new_user = User(
        email=normalized_email,
        hashed_password=hashed_pw,
        full_name=request.full_name,
        is_active=True,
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


@router.post("/login", response_model=AuthResponse)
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
    total_searches = db.scalar(
        select(func.count(Search.id)).where(Search.user_id == current_user.id)
    ) or 0
    saved_papers_count = db.scalar(
        select(func.count(SavedPaper.id)).where(SavedPaper.user_id == current_user.id)
    ) or 0

    return UserProfileResponse(
        id=current_user.id,
        email=current_user.email,
        full_name=current_user.full_name,
        avatar_url=current_user.avatar_url,
        is_active=current_user.is_active,
        created_at=current_user.created_at,
        total_searches=total_searches,
        saved_papers_count=saved_papers_count,
    )


@router.patch("/profile", response_model=UserProfileResponse)
def update_profile(
    payload: UserProfileUpdate,
    current_user: User = Depends(get_current_user),
    db: Session = Depends(get_db),
):
    """
    Updates mutable account settings: full_name and avatar_url.
    """
    if payload.full_name is not None:
        current_user.full_name = payload.full_name.strip() or None
    if payload.avatar_url is not None:
        current_user.avatar_url = payload.avatar_url.strip() or None

    db.add(current_user)
    db.commit()
    db.refresh(current_user)

    total_searches = db.scalar(
        select(func.count(Search.id)).where(Search.user_id == current_user.id)
    ) or 0
    saved_papers_count = db.scalar(
        select(func.count(SavedPaper.id)).where(SavedPaper.user_id == current_user.id)
    ) or 0

    return UserProfileResponse(
        id=current_user.id,
        email=current_user.email,
        full_name=current_user.full_name,
        avatar_url=current_user.avatar_url,
        is_active=current_user.is_active,
        created_at=current_user.created_at,
        total_searches=total_searches,
        saved_papers_count=saved_papers_count,
    )


@router.post("/change-password", response_model=AuthResponse)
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
    if not verify_password(payload.old_password, current_user.hashed_password):
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST,
            detail="Current password verification failed",
        )

    current_user.hashed_password = hash_password(payload.new_password)
    db.add(current_user)
    db.commit()
    db.refresh(current_user)

    # Invalidate previous token in Redis
    if authorization and authorization.startswith("Bearer "):
        old_token = authorization.split("Bearer ", 1)[1].strip()
        try:
            old_payload = decode_access_token(old_token)
            jti = old_payload.get("jti") or old_token
            # TTL equal to remaining lifetime
            remaining = int(old_payload.get("exp", 0) - old_payload.get("iat", 0))
            await blacklist_token(jti, ttl_seconds=max(60, remaining))
        except Exception as exc:
            logger.debug("Failed to blacklist old token on password change: %s", exc)

    # Issue fresh token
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
    if authorization and authorization.startswith("Bearer "):
        token = authorization.split("Bearer ", 1)[1].strip()
        try:
            payload = decode_access_token(token)
            jti = payload.get("jti") or token
            remaining = int(payload.get("exp", 0) - payload.get("iat", 0))
            await blacklist_token(jti, ttl_seconds=max(60, remaining))
        except Exception as exc:
            logger.warning("Error revoking token on logout: %s", exc)

    return {"message": "Successfully logged out and token invalidated."}


@router.delete("/account", status_code=status.HTTP_204_NO_CONTENT)
async def delete_account(
    current_user: User = Depends(get_current_user),
    authorization: Optional[str] = Header(None),
    db: Session = Depends(get_db),
):
    """
    Deletes the authenticated user account and cascades cleanup of search history and saved papers.
    """
    user_id = current_user.id
    db.delete(current_user)
    db.commit()
    logger.info("User account deleted: id=%s", user_id)

    if authorization and authorization.startswith("Bearer "):
        token = authorization.split("Bearer ", 1)[1].strip()
        try:
            payload = decode_access_token(token)
            jti = payload.get("jti") or token
            await blacklist_token(jti, ttl_seconds=3600)
        except Exception:
            pass

    return None
