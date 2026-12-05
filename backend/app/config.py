"""Settings, read from backend/.env (local) or environment variables (Render).

Validation errors never show the values: they are secrets.
"""

from __future__ import annotations

from functools import lru_cache
from pathlib import Path

from pydantic import field_validator
from pydantic_settings import BaseSettings, SettingsConfigDict

BACKEND_DIR = Path(__file__).resolve().parent.parent


class DatabaseSettings(BaseSettings):
    """Only what migrations need."""

    model_config = SettingsConfigDict(
        env_file=BACKEND_DIR / ".env", env_file_encoding="utf-8", extra="ignore", hide_input_in_errors=True
    )

    database_url: str

    @field_validator("database_url")
    @classmethod
    def _psycopg_driver(cls, v: str) -> str:
        # Neon gives "postgresql://..."; SQLAlchemy needs the psycopg 3 driver named.
        for prefix in ("postgresql://", "postgres://"):
            if v.startswith(prefix):
                return "postgresql+psycopg://" + v[len(prefix) :]
        return v


class Settings(DatabaseSettings):
    jwt_secret: str
    worker_token: str
    frontend_origin: str = "http://localhost:3000"  # several: comma-separated
    jwt_hours: float = 12
    heartbeat_timeout_seconds: float = 60  # no heartbeat this long: the session ends as worker_lost
    away_cap_minutes: float = 30  # away longer than this counts as "left for the day"
    default_timezone: str = "UTC"  # for "today" when the browser doesn't send its own

    @field_validator("jwt_secret", "worker_token")
    @classmethod
    def _long_enough(cls, v: str) -> str:
        if len(v) < 32:
            raise ValueError("must be at least 32 characters: "
                             'python -c "import secrets; print(secrets.token_urlsafe(48))"')  # fmt: skip
        return v

    @property
    def origins(self) -> list[str]:
        return [o.strip().rstrip("/") for o in self.frontend_origin.split(",") if o.strip()]


@lru_cache
def get_settings() -> Settings:
    return Settings()
