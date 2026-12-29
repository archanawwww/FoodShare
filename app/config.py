"""
Configuration settings for the FoodShare Flask application.

Reads settings from environment variables (or a local .env file during
development) so sensitive credentials are never hardcoded in source files.
"""

import os
from pathlib import Path
from dotenv import load_dotenv

# Root folder of the project (one level above the app/ directory)
BASE_DIR = Path(__file__).resolve().parent.parent

# Load .env file if it exists in the project root
load_dotenv(BASE_DIR / ".env")


def _build_database_uri():
    """
    Return the SQLAlchemy database connection string.

    - In Docker Compose / production: uses PostgreSQL from DATABASE_URL.
    - For quick local runs without PostgreSQL: falls back to a local SQLite file.
    """
    db_url = os.environ.get("DATABASE_URL", "").strip()
    if db_url:
        # Some cloud providers supply postgres:// which SQLAlchemy 2.x expects as postgresql://
        if db_url.startswith("postgres://"):
            db_url = db_url.replace("postgres://", "postgresql://", 1)
        return db_url

    instance_dir = BASE_DIR / "instance"
    instance_dir.mkdir(parents=True, exist_ok=True)
    return f"sqlite:///{instance_dir / 'foodshare.db'}"


class Config:
    """Default configuration used for development and Docker production."""

    SECRET_KEY = os.environ.get("SECRET_KEY", "dev-foodshare-secret-change-in-prod")
    SQLALCHEMY_DATABASE_URI = _build_database_uri()
    SQLALCHEMY_TRACK_MODIFICATIONS = False
    SQLALCHEMY_ENGINE_OPTIONS = {
        # Checks stale DB connections before using them (helpful with Docker PostgreSQL)
        "pool_pre_ping": True,
    }

    # Image upload settings
    UPLOAD_FOLDER = str(BASE_DIR / "app" / "static" / "uploads")
    MAX_UPLOAD_MB = int(os.environ.get("MAX_UPLOAD_MB", "5"))
    MAX_CONTENT_LENGTH = MAX_UPLOAD_MB * 1024 * 1024
    ALLOWED_IMAGE_EXTENSIONS = {"png", "jpg", "jpeg", "webp", "gif"}

    # Secure session cookie defaults
    SESSION_COOKIE_HTTPONLY = True
    SESSION_COOKIE_SAMESITE = "Lax"


class TestConfig(Config):
    """Isolated configuration used when running automated Pytest tests."""

    TESTING = True
    SECRET_KEY = "test-secret-key"
    SQLALCHEMY_DATABASE_URI = "sqlite:///:memory:"
    SQLALCHEMY_ENGINE_OPTIONS = {}
