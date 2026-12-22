"""Application configuration loaded from environment variables."""

from __future__ import annotations

import logging
import os
import secrets
from urllib.parse import quote_plus

from dotenv import load_dotenv

load_dotenv()

logger = logging.getLogger(__name__)


def _parse_bool(value: str | None, default: bool = False) -> bool:
    if value is None:
        return default
    return value.strip().lower() in {"1", "true", "yes", "on"}


def build_database_uri() -> str:
    """Construct the SQLAlchemy database URI.

    Uses DATABASE_URL when explicitly set; otherwise builds a MySQL (PyMySQL)
    connection string from DB_* environment variables.
    """
    explicit_url = os.getenv("DATABASE_URL", "").strip()
    if explicit_url:
        # Normalize relative sqlite:///instance/... URLs cleanly
        return explicit_url

    db_user = quote_plus(os.getenv("DB_USER", "expense_user"))
    db_password = quote_plus(os.getenv("DB_PASSWORD", ""))
    db_host = os.getenv("DB_HOST", "127.0.0.1").strip()
    db_port = os.getenv("DB_PORT", "3306").strip()
    db_name = os.getenv("DB_NAME", "expense_tracker").strip()
    return f"mysql+pymysql://{db_user}:{db_password}@{db_host}:{db_port}/{db_name}?charset=utf8mb4"


class Config:
    """Base configuration."""

    ENV = os.getenv("FLASK_ENV", "development").strip().lower()
    DEBUG = ENV == "development"
    TESTING = False

    SECRET_KEY = os.getenv("SECRET_KEY", "").strip()
    if not SECRET_KEY:
        if ENV == "production":
            raise RuntimeError(
                "SECRET_KEY environment variable must be set when FLASK_ENV=production."
            )
        SECRET_KEY = secrets.token_hex(32)
        logger.warning(
            "SECRET_KEY is not set; using an ephemeral development key. "
            "Set SECRET_KEY in .env for persistent sessions."
        )

    SQLALCHEMY_DATABASE_URI = build_database_uri()
    AUTO_CREATE_TABLES = _parse_bool(os.getenv("AUTO_CREATE_TABLES"), default=True)
    ENABLE_DEMO_ACCOUNT = _parse_bool(os.getenv("ENABLE_DEMO_ACCOUNT"), default=True)
    CSRF_ENABLED = _parse_bool(os.getenv("CSRF_ENABLED"), default=True)
    BCRYPT_ROUNDS = int(os.getenv("BCRYPT_ROUNDS", "12"))

    # Gemini AI Integration (Interactions API)
    GEMINI_API_KEY = os.getenv("GEMINI_API_KEY", "").strip()
    GEMINI_MODEL = os.getenv("GEMINI_MODEL", "gemini-4-hydrogen").strip() or "gemini-4-hydrogen"
    AI_REQUIRE_GEMINI = _parse_bool(os.getenv("AI_REQUIRE_GEMINI"), default=False)

    SESSION_COOKIE_NAME = "ledgerflow_session"
    SESSION_COOKIE_HTTPONLY = True
    SESSION_COOKIE_SAMESITE = "Lax"
    SESSION_COOKIE_SECURE = _parse_bool(os.getenv("SESSION_COOKIE_SECURE"), default=False)
    PERMANENT_SESSION_LIFETIME = 60 * 60 * 24 * 7  # 7 days

    CORS_ORIGINS = [
        origin.strip()
        for origin in os.getenv("CORS_ORIGINS", "").split(",")
        if origin.strip()
    ]
    MAX_CONTENT_LENGTH = 1 * 1024 * 1024  # 1 MB request cap
