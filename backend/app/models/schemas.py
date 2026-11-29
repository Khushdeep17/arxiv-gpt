import uuid
from datetime import datetime
from typing import Any, Dict, List, Optional
from urllib.parse import urlparse
from pydantic import (
    BaseModel,
    EmailStr,
    Field,
    ConfigDict,
    field_validator,
    model_validator,
)

ALLOWED_ARXIV_HOSTS = {"arxiv.org", "www.arxiv.org", "export.arxiv.org"}


def validate_arxiv_url(value: Any) -> str:
    """Ensure submitted paper URLs point to an allowed arXiv host over HTTP(S)."""
    if not isinstance(value, str):
        raise ValueError("Paper URL must be a string.")
    cleaned = value.strip()
    parsed = urlparse(cleaned)
    host = (parsed.hostname or "").lower()
    if (
        parsed.scheme not in ("http", "https")
        or parsed.username
        or parsed.password
        or host not in ALLOWED_ARXIV_HOSTS
    ):
        raise ValueError("URL must point to arxiv.org over HTTP(S).")
    return cleaned


class Summary(BaseModel):
    tldr: str
    key_contributions: List[str]
    methods: List[str]
    results: List[str]
    why_it_matters: str
    citation: str


class Paper(BaseModel):
    title: str
    authors: List[str]
    published: str
    category: str
    url: str
    summary: Summary
    abstract: Optional[str] = None
    analysis_source: Optional[str] = None


class SearchRequest(BaseModel):
    query: str = Field(..., max_length=512)
    max_results: int = Field(default=3, ge=1, le=50)
    sort_by: str = "relevance"
    date_range: str = "all"
    analysis_mode: str = "abstract"
    generate_pdf: bool = False
    generate_synthesis: bool = False

    @field_validator("analysis_mode", mode="before")
    @classmethod
    def normalize_analysis_mode(cls, v: Any) -> str:
        if isinstance(v, str):
            clean = v.strip().lower()
            if clean in ("full", "deep", "pdf", "full_pdf", "deep_read"):
                return "full"
        return "abstract"

    @field_validator("sort_by", mode="before")
    @classmethod
    def normalize_sort_by(cls, v: Any) -> str:
        if isinstance(v, str):
            clean = v.strip().lower()
            if clean in ("latest", "recent", "submitteddate", "submitted_date", "date"):
                return "latest"
            return "relevance"
        return "relevance"

    @field_validator("date_range", mode="before")
    @classmethod
    def normalize_date_range(cls, v: Any) -> str:
        if isinstance(v, str):
            clean = v.strip().lower()
            if clean in ("30d", "1m", "past_30_days", "past_month", "1_month"):
                return "30d"
            if clean in ("6m", "180d", "past_6_months", "6_months"):
                return "6m"
            if clean in ("1y", "past_1_year", "past_year", "1_year"):
                return "1y"
            if clean in ("3y", "past_3_years", "3_years"):
                return "3y"
            return "all"
        return "all"


class Synthesis(BaseModel):
    executive_summary: str
    consensus: List[str]
    contrasts: List[str]
    open_gaps: List[str]


class SynthesizeRequest(BaseModel):
    query: str = Field(..., min_length=1, max_length=512)
    papers: List[Dict[str, Any]] = Field(..., max_length=25)
    search_id: Optional[uuid.UUID] = None
    generate_pdf: bool = True


class SynthesizeResponse(BaseModel):
    synthesis: Dict[str, Any]
    pdf_filename: Optional[str] = None


class GeneratePdfRequest(BaseModel):
    query: str = Field(..., min_length=1, max_length=512)
    papers: List[Dict[str, Any]] = Field(..., max_length=25)
    synthesis: Optional[Dict[str, Any]] = None
    search_id: Optional[uuid.UUID] = None


class GeneratePdfResponse(BaseModel):
    pdf_filename: str


class DeepDiveRequest(BaseModel):
    title: str = Field(..., min_length=1, max_length=512)
    url: str = Field(..., min_length=8, max_length=1024)
    authors: List[str] = Field(default_factory=list, max_length=500)
    published: Optional[str] = Field(default=None, max_length=64)
    category: Optional[str] = Field(default=None, max_length=64)
    abstract: Optional[str] = Field(default=None, max_length=10000)

    @field_validator("url")
    @classmethod
    def check_arxiv_url(cls, v: str) -> str:
        return validate_arxiv_url(v)


class DeepDiveResponse(BaseModel):
    summary: Summary
    analysis_source: str = "full_pdf"
    cached: bool = False


class SearchResponse(BaseModel):
    search_id: Optional[uuid.UUID] = None  # Session identifier for conversational history
    papers: List[Paper]
    query: str
    optimized_query: Optional[str] = None   # LLM-planned arXiv query string
    synthesis: Optional[Synthesis] = None   # Cross-document comparative meta-synthesis
    execution_trace: Optional[List[dict]] = None  # State Machine execution trace
    pdf_filename: Optional[str] = None


# ---------------------------------------------------------
# Authentication & User Management Schemas
# ---------------------------------------------------------

class UserCreate(BaseModel):
    email: EmailStr
    password: str = Field(..., min_length=8, description="Password must be at least 8 characters long.")
    full_name: Optional[str] = Field(default=None, max_length=255)

    @field_validator("email", mode="before")
    @classmethod
    def normalize_email(cls, v: Any) -> Any:
        if isinstance(v, str):
            return v.strip().lower()
        return v

    @field_validator("password")
    @classmethod
    def validate_password(cls, v: str) -> str:
        if not v or not v.strip():
            raise ValueError("Password cannot be empty or whitespace-only.")
        if len(v) < 8:
            raise ValueError("Password must be at least 8 characters long.")
        return v


class UserLogin(BaseModel):
    email: EmailStr
    password: str = Field(..., min_length=1, description="Plaintext password.")

    @field_validator("email", mode="before")
    @classmethod
    def normalize_email(cls, v: Any) -> Any:
        if isinstance(v, str):
            return v.strip().lower()
        return v


class UserResponse(BaseModel):
    id: uuid.UUID
    email: EmailStr
    full_name: Optional[str] = None
    is_active: bool = True
    role: str = "user"
    auth_provider: str = "local"
    avatar_url: Optional[str] = None
    has_password: bool = True
    created_at: datetime

    model_config = ConfigDict(from_attributes=True)


class Token(BaseModel):
    access_token: str
    token_type: str = "bearer"


class AuthResponse(BaseModel):
    access_token: str
    token_type: str = "bearer"
    user: UserResponse


class TokenData(BaseModel):
    sub: Optional[str] = None
    user_id: Optional[uuid.UUID] = None

    @model_validator(mode="after")
    def sync_sub_and_user_id(self) -> "TokenData":
        if self.sub and not self.user_id:
            try:
                self.user_id = uuid.UUID(self.sub)
            except (ValueError, TypeError):
                pass
        elif self.user_id and not self.sub:
            self.sub = str(self.user_id)
        return self


# ---------------------------------------------------------
# SDE Asynchronous Job & SSE Streaming Schemas
# ---------------------------------------------------------

class ResearchJobSubmitResponse(BaseModel):
    job_id: str
    status: str
    created_at: float
    stream_url: str
    poll_url: str


class ResearchJobStatusResponse(BaseModel):
    job_id: str
    status: str
    stage: str
    progress: int
    message: str
    result: Optional[dict] = None
    error: Optional[str] = None
    created_at: float
    updated_at: float


# ---------------------------------------------------------
# Account Settings & Profile Management Schemas
# ---------------------------------------------------------

class UserProfileUpdate(BaseModel):
    full_name: Optional[str] = Field(None, max_length=255)
    avatar_url: Optional[str] = Field(None, max_length=200000)

    @field_validator("avatar_url", mode="before")
    @classmethod
    def validate_avatar_url(cls, v: Any) -> Optional[str]:
        if v is None:
            return None
        if not isinstance(v, str):
            raise ValueError("Avatar URL must be a string.")
        cleaned = v.strip()
        if not cleaned:
            return None
        lower = cleaned.lower()
        if lower.startswith(("https://", "http://")):
            if len(cleaned) > 2048:
                raise ValueError("Avatar URL must be at most 2048 characters.")
            return cleaned
        # Allow compact raster image data URLs (strictly disallow SVG to prevent XSS)
        allowed_data_prefixes = (
            "data:image/png;base64,",
            "data:image/jpeg;base64,",
            "data:image/jpg;base64,",
            "data:image/webp;base64,",
            "data:image/gif;base64,",
        )
        if lower.startswith(allowed_data_prefixes):
            if len(cleaned) > 200000:
                raise ValueError("Uploaded profile image is too large (max ~150 KB).")
            return cleaned
        raise ValueError(
            "Avatar must be an http(s) image URL or a PNG/JPEG/WEBP/GIF image upload."
        )


class PasswordSetRequest(BaseModel):
    new_password: str = Field(..., min_length=8)

    @field_validator("new_password")
    @classmethod
    def validate_new_password(cls, v: str) -> str:
        if not v or not v.strip():
            raise ValueError("New password cannot be empty or whitespace-only.")
        if len(v) < 8:
            raise ValueError("New password must be at least 8 characters long.")
        return v


class PasswordChangeRequest(BaseModel):
    old_password: str = Field(..., min_length=1)
    new_password: str = Field(..., min_length=8)

    @field_validator("new_password")
    @classmethod
    def validate_new_password(cls, v: str) -> str:
        if not v or not v.strip():
            raise ValueError("New password cannot be empty or whitespace-only.")
        if len(v) < 8:
            raise ValueError("New password must be at least 8 characters long.")
        return v


class UserProfileResponse(BaseModel):
    id: uuid.UUID
    email: EmailStr
    full_name: Optional[str] = None
    is_active: bool = True
    role: str = "user"
    auth_provider: str = "local"
    avatar_url: Optional[str] = None
    has_password: bool = True
    created_at: datetime
    total_searches: int = 0
    saved_papers_count: int = 0

    model_config = ConfigDict(from_attributes=True)


# ---------------------------------------------------------
# OAuth2 & Password Reset Schemas
# ---------------------------------------------------------

class GoogleAuthRequest(BaseModel):
    """Google OAuth2 request supporting either GIS ID token or authorization code."""
    id_token: Optional[str] = Field(default=None, min_length=10, description="Google ID token from GIS.")
    code: Optional[str] = Field(default=None, min_length=4, description="Google OAuth2 authorization code.")
    redirect_uri: Optional[str] = Field(default=None, description="Redirect URI used during code exchange.")

    @model_validator(mode="after")
    def validate_token_or_code(self) -> "GoogleAuthRequest":
        if not self.id_token and not self.code:
            raise ValueError("Either 'id_token' or 'code' must be provided.")
        return self


class ForgotPasswordRequest(BaseModel):
    email: EmailStr

    @field_validator("email", mode="before")
    @classmethod
    def normalize_email(cls, v: Any) -> Any:
        if isinstance(v, str):
            return v.strip().lower()
        return v


class ResetPasswordRequest(BaseModel):
    token: str = Field(..., min_length=10, description="Password-reset JWT from the email link.")
    new_password: str = Field(..., min_length=8)

    @field_validator("new_password")
    @classmethod
    def validate_new_password(cls, v: str) -> str:
        if not v or not v.strip():
            raise ValueError("New password cannot be empty or whitespace-only.")
        if len(v) < 8:
            raise ValueError("New password must be at least 8 characters long.")
        return v


# ---------------------------------------------------------
# Search History Management Schemas (Rename, Pin, Delete)
# ---------------------------------------------------------

class HistoryItemUpdate(BaseModel):
    title: Optional[str] = Field(None, max_length=512, description="Custom renamed title for the search session.")
    is_pinned: Optional[bool] = Field(None, description="Pin status for the search session.")


class HistoryItemResponse(BaseModel):
    id: str
    query: str
    title: str
    is_pinned: bool = False
    optimized_query: Optional[str] = None
    timestamp: str
    pdf_filename: Optional[str] = None
    synthesis: Optional[dict] = None
    papers: List[dict] = Field(default_factory=list)


# ---------------------------------------------------------
# Saved Papers / Bookmark Schemas
# ---------------------------------------------------------

class SavedPaperToggleRequest(BaseModel):
    title: str = Field(..., min_length=1, max_length=512)
    url: str = Field(..., min_length=8, max_length=1024)
    authors: List[str] = Field(default_factory=list, max_length=500)
    published: Optional[str] = Field(default=None, max_length=64)
    category: Optional[str] = Field(default=None, max_length=64)
    summary: Optional[dict] = None
    abstract: Optional[str] = Field(default=None, max_length=10000)
    analysis_source: Optional[str] = Field(default=None, max_length=64)
    arxiv_id: Optional[str] = Field(default=None, max_length=64)
    notes: Optional[str] = Field(default=None, max_length=5000)

    @field_validator("url")
    @classmethod
    def check_arxiv_url(cls, v: str) -> str:
        return validate_arxiv_url(v)


