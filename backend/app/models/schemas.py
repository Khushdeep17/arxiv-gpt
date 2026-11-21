import uuid
from datetime import datetime
from typing import Any, Dict, List, Optional
from pydantic import (
    BaseModel,
    EmailStr,
    Field,
    ConfigDict,
    field_validator,
    model_validator,
)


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


class SearchRequest(BaseModel):
    query: str
    max_results: int = 3
    sort_by: str = "recent"
    generate_pdf: bool = False
    generate_synthesis: bool = False


class Synthesis(BaseModel):
    executive_summary: str
    consensus: List[str]
    contrasts: List[str]
    open_gaps: List[str]


class SynthesizeRequest(BaseModel):
    query: str
    papers: List[Dict[str, Any]]
    search_id: Optional[uuid.UUID] = None
    generate_pdf: bool = True


class SynthesizeResponse(BaseModel):
    synthesis: Dict[str, Any]
    pdf_filename: Optional[str] = None


class GeneratePdfRequest(BaseModel):
    query: str
    papers: List[Dict[str, Any]]
    synthesis: Optional[Dict[str, Any]] = None
    search_id: Optional[uuid.UUID] = None


class GeneratePdfResponse(BaseModel):
    pdf_filename: str


class SearchResponse(BaseModel):
    search_id: Optional[uuid.UUID] = None  # Phase 5: Session identifier for conversational memory
    papers: List[Paper]
    query: str
    optimized_query: Optional[str] = None   # Phase 2: LLM-planned arXiv query string
    synthesis: Optional[Synthesis] = None   # Phase 3: Cross-document comparative meta-synthesis
    execution_trace: Optional[List[dict]] = None  # Phase 4: State Machine execution trace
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
    avatar_url: Optional[str] = None
    is_active: bool = True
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
    avatar_url: Optional[str] = None
    is_active: bool = True
    created_at: datetime
    total_searches: int = 0
    saved_papers_count: int = 0

    model_config = ConfigDict(from_attributes=True)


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
    title: str
    url: str
    authors: List[str] = Field(default_factory=list)
    published: Optional[str] = None
    category: Optional[str] = None
    summary: Optional[dict] = None
    arxiv_id: Optional[str] = None
    notes: Optional[str] = None


