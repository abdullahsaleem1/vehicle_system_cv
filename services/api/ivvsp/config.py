"""Runtime configuration, read from environment variables or services/api/.env.

Every setting can be overridden with an ``IVVSP_`` prefixed environment variable,
e.g. ``IVVSP_DATABASE_URL``.
"""
from __future__ import annotations

from functools import lru_cache
from pathlib import Path

from pydantic_settings import BaseSettings, SettingsConfigDict

API_DIR = Path(__file__).resolve().parents[1]          # services/api
REPO_ROOT = API_DIR.parents[1]                         # repository root


class Settings(BaseSettings):
    model_config = SettingsConfigDict(
        env_prefix="IVVSP_", env_file=str(API_DIR / ".env"), extra="ignore"
    )

    app_name: str = "IVVSP API"
    environment: str = "development"

    database_url: str = "postgresql+psycopg://ivvsp:ivvsp@127.0.0.1:5433/ivvsp"

    # --- Auth (NFR-06, NFR-08) ---
    jwt_secret: str = "change-me-in-.env"
    jwt_algorithm: str = "HS256"
    access_token_minutes: int = 60
    refresh_token_days: int = 7
    bcrypt_rounds: int = 12
    otp_ttl_minutes: int = 10
    # Dev mode: the OTP is returned in the API response / logged instead of sent by SMS.
    otp_dev_mode: bool = True

    # --- PII encryption at rest (NFR-24): base64 of 32 random bytes (AES-256) ---
    pii_key: str = ""

    # --- Abuse protection (NFR-09) ---
    rate_limit_per_minute: int = 100

    # --- Machine-to-machine token for the vision worker and edge agents ---
    ingest_token: str = "change-me-ingest-token"

    media_dir: Path = API_DIR / "media"
    cors_origins: str = "*"

    # --- Clone detection (G-02): fastest plausible average road speed in km/h ---
    clone_max_speed_kmh: float = 120.0
    clone_window_minutes: int = 60

    @property
    def cors_list(self) -> list[str]:
        return [o.strip() for o in self.cors_origins.split(",") if o.strip()]


@lru_cache
def get_settings() -> Settings:
    return Settings()
