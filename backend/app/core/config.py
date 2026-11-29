import os
from pathlib import Path
from dotenv import load_dotenv

# Single canonical .env at repository root (used consistently by local dev & Docker Compose)
_root_env = Path(__file__).resolve().parent.parent.parent.parent / ".env"

if _root_env.is_file():
    load_dotenv(dotenv_path=_root_env)
else:
    load_dotenv()

DEFAULT_LOCAL_CORS_ORIGINS = [
    "http://localhost:3000",
    "http://127.0.0.1:3000",
    "http://localhost:8000",
    "http://127.0.0.1:8000",
]


def is_render_environment() -> bool:
    return os.getenv("RENDER", "").strip().lower() in ("true", "1", "yes")


def normalize_database_url(url: str | None, is_render: bool | None = None) -> str:
    """
    Normalizes database URL for psycopg v3 and validates production database configuration.
    In local development, defaults to SQLite if no URL is provided.
    On Render, requires a valid PostgreSQL connection string and fails fast if missing or invalid.
    """
    if is_render is None:
        is_render = is_render_environment()

    clean_url = url.strip().strip("'").strip('"') if url else ""

    if is_render:
        if not clean_url:
            raise RuntimeError(
                "DATABASE_URL environment variable is required on Render. "
                "SQLite fallback is not permitted in production."
            )
        if not (
            clean_url.startswith("postgresql://")
            or clean_url.startswith("postgres://")
            or clean_url.startswith("postgresql+")
        ):
            raise RuntimeError(
                "Production DATABASE_URL on Render must be a PostgreSQL connection string."
            )
        # Normalize Render and Heroku postgres URLs for SQLAlchemy + psycopg v3
        if clean_url.startswith("postgres://"):
            return clean_url.replace("postgres://", "postgresql+psycopg://", 1)
        if clean_url.startswith("postgresql://") and not clean_url.startswith("postgresql+"):
            return clean_url.replace("postgresql://", "postgresql+psycopg://", 1)
        return clean_url

    # Local development behavior
    if not clean_url:
        return "sqlite:///./data/arxiv_gpt.db"
    if clean_url.startswith("postgres://"):
        return clean_url.replace("postgres://", "postgresql+psycopg://", 1)
    if clean_url.startswith("postgresql://") and not clean_url.startswith("postgresql+"):
        return clean_url.replace("postgresql://", "postgresql+psycopg://", 1)
    return clean_url


def parse_cors_origins(origins_str: str | None, is_render: bool | None = None) -> list[str]:
    """
    Parses and validates CORS allowed origins.
    In local development, defaults to standard local frontend origins if unspecified.
    On Render, requires explicit allowed origins and strictly forbids wildcard '*'.
    """
    if is_render is None:
        is_render = is_render_environment()

    if origins_str and origins_str.strip():
        raw_items = [item.strip() for item in origins_str.split(",") if item.strip()]
        parsed = [item.rstrip("/") for item in raw_items]
    else:
        parsed = []

    if is_render:
        if not parsed:
            render_url = os.getenv("RENDER_EXTERNAL_URL", "").strip().rstrip("/")
            if render_url:
                parsed = [render_url]
        if not parsed:
            raise RuntimeError(
                "CORS_ORIGINS environment variable is required on Render. "
                "Configure explicit allowed origins (e.g. 'https://arxiv-gpt.onrender.com')."
            )
        if "*" in parsed:
            raise RuntimeError(
                "Wildcard CORS origin ('*') is not permitted on Render. "
                "Configure explicit allowed origins."
            )
        return parsed

    # Local development behavior
    if not parsed:
        return DEFAULT_LOCAL_CORS_ORIGINS.copy()
    return parsed


def parse_int_env(key: str, default: int) -> int:
    val = os.getenv(key)
    if not val or not val.strip():
        return default
    try:
        parsed = int(val.strip())
        return parsed if parsed > 0 else default
    except ValueError:
        return default


class Settings:
    GROQ_API_KEY: str | None = os.getenv("GROQ_API_KEY")
    DATABASE_URL: str = normalize_database_url(os.getenv("DATABASE_URL"))
    SUMMARY_MODEL_NAME: str = os.getenv("SUMMARY_MODEL_NAME", "openai/gpt-oss-120b")
    SUMMARY_PROMPT_VERSION: str = os.getenv("SUMMARY_PROMPT_VERSION", "v2.0")
    SYNTHESIS_MODEL_NAME: str = os.getenv("SYNTHESIS_MODEL_NAME", "openai/gpt-oss-120b")
    PLANNER_MODEL_NAME: str = os.getenv("PLANNER_MODEL_NAME", "qwen/qwen3.8-27b")
    MAX_CONCURRENT_LLM_CALLS: int = parse_int_env("MAX_CONCURRENT_LLM_CALLS", 10)

    # Authentication & JWT configuration
    JWT_SECRET_KEY: str | None = os.getenv("JWT_SECRET_KEY")
    JWT_ALGORITHM: str = os.getenv("JWT_ALGORITHM", "HS256").strip() or "HS256"
    ACCESS_TOKEN_EXPIRE_MINUTES: int = parse_int_env("ACCESS_TOKEN_EXPIRE_MINUTES", 60)

    # Deployment & CORS configuration
    RENDER: bool = is_render_environment()
    CORS_ORIGINS: list[str] = parse_cors_origins(os.getenv("CORS_ORIGINS"))

    # AWS S3 Persistent Storage (Optional — additive, never a hard dependency)
    AWS_ACCESS_KEY_ID: str | None = os.getenv("AWS_ACCESS_KEY_ID")
    AWS_SECRET_ACCESS_KEY: str | None = os.getenv("AWS_SECRET_ACCESS_KEY")
    AWS_REGION: str = os.getenv("AWS_REGION", "us-east-1")
    S3_BUCKET_NAME: str | None = os.getenv("S3_BUCKET_NAME")
    S3_PRESIGN_EXPIRY: int = parse_int_env("S3_PRESIGN_EXPIRY", 3600)

    # Redis & Distributed Caching
    REDIS_URL: str | None = os.getenv("REDIS_URL")
    ENABLE_RATE_LIMITER: bool = os.getenv("ENABLE_RATE_LIMITER", "true").lower() in ("true", "1")
    RATE_LIMIT_AUTH_PER_MINUTE: int = parse_int_env("RATE_LIMIT_AUTH_PER_MINUTE", 60)
    RATE_LIMIT_ANON_PER_MINUTE: int = parse_int_env("RATE_LIMIT_ANON_PER_MINUTE", 20)
    TRUSTED_PROXY_HOPS: int = parse_int_env("TRUSTED_PROXY_HOPS", 1)

    # Google OAuth2 (optional — omit to disable Google Sign-In)
    GOOGLE_CLIENT_ID: str | None = os.getenv("GOOGLE_CLIENT_ID")
    GOOGLE_CLIENT_SECRET: str | None = os.getenv("GOOGLE_CLIENT_SECRET")
    GOOGLE_REDIRECT_URI: str = os.getenv("GOOGLE_REDIRECT_URI", "http://localhost:3000/auth/google/callback")

    # Resend Email Service (optional — falls back to console logging in dev)
    RESEND_API_KEY: str | None = os.getenv("RESEND_API_KEY")
    RESEND_FROM_EMAIL: str = os.getenv("RESEND_FROM_EMAIL", "onboarding@resend.dev")

    # Frontend Base URL (used for password-reset links in emails)
    FRONTEND_URL: str = os.getenv("FRONTEND_URL", "http://localhost:3000").rstrip("/") or "http://localhost:3000"

    # Password reset JWT TTL (minutes)
    PASSWORD_RESET_TOKEN_EXPIRE_MINUTES: int = parse_int_env("PASSWORD_RESET_TOKEN_EXPIRE_MINUTES", 15)

    def __init__(
        self,
        database_url: str | None = None,
        cors_origins: str | None = None,
        is_render: bool | None = None,
    ):
        if is_render is not None:
            self.RENDER = is_render
        if database_url is not None or is_render is not None:
            raw_db = database_url if database_url is not None else os.getenv("DATABASE_URL")
            self.DATABASE_URL = normalize_database_url(raw_db, is_render=self.RENDER)
        if cors_origins is not None or is_render is not None:
            raw_cors = cors_origins if cors_origins is not None else os.getenv("CORS_ORIGINS")
            self.CORS_ORIGINS = parse_cors_origins(raw_cors, is_render=self.RENDER)

    def get_jwt_secret_key(self) -> str:
        """
        Returns the validated JWT signing secret key.
        Raises RuntimeError if missing, blank, placeholder, or shorter than 32 characters.
        """
        if not self.JWT_SECRET_KEY or not self.JWT_SECRET_KEY.strip():
            raise RuntimeError(
                "JWT_SECRET_KEY environment variable is not configured. "
                "Authentication operations require a valid signing key. "
                "Configure JWT_SECRET_KEY in your environment or .env file."
            )
        secret = self.JWT_SECRET_KEY.strip()
        lower_secret = secret.lower()
        if lower_secret in (
            "replace_with_a_secure_random_32_character_string_here",
            "changeme",
            "secret",
            "your-secret-key",
        ) or lower_secret.startswith("replace_with_"):
            raise RuntimeError(
                "JWT_SECRET_KEY is using an insecure placeholder value. "
                "Configure a strong random signing secret (at least 32 characters)."
            )
        if len(secret) < 32:
            raise RuntimeError(
                "JWT_SECRET_KEY must be at least 32 characters long."
            )
        return secret


settings = Settings()
