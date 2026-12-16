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
    # Worker threads for sync endpoints. The DB pool is always sized above this, because a
    # pool smaller than the thread count deadlocks under load: threads waiting for a
    # connection starve the threads that would release one.
    worker_threads: int = 40
    # Number of API processes (uvicorn --workers). Used to split the per-IP rate limit.
    workers: int = 1
    # Deliver WebSocket events through PostgreSQL LISTEN/NOTIFY so every API process (or
    # server, behind a load balancer) reaches its own connected clients (NFR-16).
    realtime_bus: bool = True

    # --- Machine-to-machine token for the vision worker and edge agents ---
    ingest_token: str = "change-me-ingest-token"

    media_dir: Path = API_DIR / "media"
    # Automated database backups (NFR-12): pg_dump every N hours, newest `backup_keep` kept.
    backup_dir: Path = REPO_ROOT / "infra" / "backups"
    backup_interval_hours: float = 24
    backup_keep: int = 7
    pg_bin_dir: Path = REPO_ROOT / "infra" / "pg" / "pgsql" / "bin"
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
