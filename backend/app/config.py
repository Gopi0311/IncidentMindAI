"""Application configuration loaded from environment variables."""

import os
from pathlib import Path
from dotenv import load_dotenv

BASE_DIR = Path(__file__).resolve().parent.parent
_ENV_FILE = BASE_DIR / ".env"
if _ENV_FILE.is_file():
    load_dotenv(_ENV_FILE, override=True)


def normalize_database_url(raw_url: str | None, default_sqlite_path: Path) -> str:
    """Normalize DATABASE_URL for SQLAlchemy 2.x while preserving local SQLite fallback."""
    cleaned = (raw_url or "").strip()
    if not cleaned:
        return f"sqlite:///{default_sqlite_path.as_posix()}"
    if cleaned.startswith("postgres://"):
        return cleaned.replace("postgres://", "postgresql://", 1)
    return cleaned


def parse_cors_origins(raw_origins: str | None) -> list[str]:
    """Parse comma-separated CORS origins and strip trailing slashes."""
    source = (
        raw_origins
        if raw_origins is not None and raw_origins.strip()
        else "http://localhost:5173,http://127.0.0.1:5173"
    )
    return [
        origin.strip().rstrip("/")
        for origin in source.split(",")
        if origin.strip().rstrip("/")
    ]


class Config:
    """Base configuration for IncidentMind AI Flask backend."""

    SECRET_KEY: str = os.getenv("SECRET_KEY", "dev-secret-key-change-me")
    FLASK_ENV: str = os.getenv("FLASK_ENV", "production")
    MAX_CONTENT_LENGTH: int = 1 * 1024 * 1024  # 1 MiB request cap
    TRUST_PROXY_HEADERS: bool = (
        os.getenv("TRUST_PROXY_HEADERS", "1").strip().lower() in {"1", "true", "yes"}
    )

    # Supports Supabase PostgreSQL via DATABASE_URL or local SQLite fallback
    SQLALCHEMY_DATABASE_URI: str = normalize_database_url(
        os.getenv("DATABASE_URL"),
        BASE_DIR / "instance" / "incidentmind.db",
    )
    SQLALCHEMY_TRACK_MODIFICATIONS: bool = False
    SQLALCHEMY_ENGINE_OPTIONS: dict = (
        {"pool_pre_ping": True, "pool_recycle": 300}
        if SQLALCHEMY_DATABASE_URI.startswith("postgresql")
        else {}
    )

    # Comma-separated list of allowed frontend origins
    CORS_ORIGINS: list[str] = parse_cors_origins(os.getenv("CORS_ORIGINS"))

    # Supabase Auth JWT verification configuration
    SUPABASE_URL: str = os.getenv("SUPABASE_URL", "").strip().rstrip("/")
    SUPABASE_JWKS_URL: str = os.getenv("SUPABASE_JWKS_URL", "").strip() or (
        f"{SUPABASE_URL}/auth/v1/.well-known/jwks.json" if SUPABASE_URL else ""
    )
    SUPABASE_JWT_SECRET: str = os.getenv("SUPABASE_JWT_SECRET", "").strip()
    SUPABASE_JWT_AUDIENCE: str = (
        os.getenv("SUPABASE_JWT_AUDIENCE", "").strip() or "authenticated"
    )

    # API Rate Limiting configuration (Flask-Limiter)
    RATELIMIT_ENABLED: bool = (
        os.getenv("RATELIMIT_ENABLED", "1").strip().lower() in {"1", "true", "yes"}
    )
    RATELIMIT_HEADERS_ENABLED: bool = True
    RATELIMIT_STORAGE_URI: str = (
        os.getenv("RATELIMIT_STORAGE_URI", "").strip() or "memory://"
    )
    RATELIMIT_DEFAULT: str = (
        os.getenv("RATELIMIT_DEFAULT", "").strip() or "120 per minute"
    )
    RATELIMIT_INVESTIGATE: str = (
        os.getenv("RATELIMIT_INVESTIGATE", "").strip() or "10 per minute"
    )
    RATELIMIT_RESOLVE: str = (
        os.getenv("RATELIMIT_RESOLVE", "").strip() or "20 per minute"
    )
    RATELIMIT_MEMORY_RECALL: str = (
        os.getenv("RATELIMIT_MEMORY_RECALL", "").strip() or "20 per minute"
    )
    RATELIMIT_TELEMETRY: str = (
        os.getenv("RATELIMIT_TELEMETRY", "").strip() or "60 per minute"
    )
    RATELIMIT_HEALTH_PROBE: str = (
        os.getenv("RATELIMIT_HEALTH_PROBE", "").strip() or "10 per minute"
    )

    # Groq API configuration
    GROQ_API_KEY: str = os.getenv("GROQ_API_KEY", "").strip()
    GROQ_MODEL: str = os.getenv("GROQ_MODEL", "").strip() or "openai/gpt-oss-120b"
    GROQ_FALLBACK_MODEL: str = (
        os.getenv("GROQ_FALLBACK_MODEL", "").strip() or "openai/gpt-oss-20b"
    )
    GROQ_TIMEOUT_SECONDS: float = float(
        os.getenv("GROQ_TIMEOUT_SECONDS", "").strip() or "30"
    )

    # Hindsight Cloud configuration
    HINDSIGHT_BASE_URL: str = (
        os.getenv("HINDSIGHT_BASE_URL", "").strip() or "https://api.hindsight.ai"
    )
    HINDSIGHT_API_KEY: str = os.getenv("HINDSIGHT_API_KEY", "").strip()
    HINDSIGHT_BANK_ID: str = (
        os.getenv("HINDSIGHT_BANK_ID", "").strip() or "incidentmind-incidents"
    )
    HINDSIGHT_TIMEOUT_SECONDS: float = float(
        os.getenv("HINDSIGHT_TIMEOUT_SECONDS", "").strip() or "15"
    )

    # Redis & Celery background worker configuration
    REDIS_URL: str = os.getenv("REDIS_URL", "").strip() or "redis://127.0.0.1:6379/0"
    CELERY_BROKER_URL: str = (
        os.getenv("CELERY_BROKER_URL", "").strip() or REDIS_URL
    )
    CELERY_RESULT_BACKEND: str = (
        os.getenv("CELERY_RESULT_BACKEND", "").strip() or REDIS_URL
    )
    CELERY_TASK_ALWAYS_EAGER: bool = (
        os.getenv("CELERY_TASK_ALWAYS_EAGER", "0").strip().lower()
        in {"1", "true", "yes"}
    )
    CELERY_TASK_SOFT_TIME_LIMIT: int = int(
        os.getenv("CELERY_TASK_SOFT_TIME_LIMIT", "").strip() or "150"
    )
    CELERY_TASK_TIME_LIMIT: int = int(
        os.getenv("CELERY_TASK_TIME_LIMIT", "").strip() or "180"
    )
