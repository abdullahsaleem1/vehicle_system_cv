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
    # Dev mode: verification codes are also returned in the API response and logged. Never in production.
    otp_dev_mode: bool = True
    # Two-factor sign-in (authenticator app). Roles listed here must set it up at their next sign-in;
    # other staff may turn it on themselves. Citizens use email verification instead.
    mfa_required_roles: str = "super_admin,society_admin,zone_admin"
    mfa_token_minutes: int = 5
    # Citizens confirm every sign-in with a 6-digit code emailed to them (the mobile app's two-step sign-in).
    # Unverified citizens always get a code: entering it verifies the account.
    citizen_login_code: bool = True
    # Account lockout: this many wrong passwords or codes in a row locks the account for a while.
    login_max_failures: int = 5
    login_lockout_minutes: int = 15

    # --- Email (verification and password-reset codes); see mailer.py for a free Gmail setup ---
    smtp_host: str = ""
    smtp_port: int = 587
    smtp_user: str = ""
    smtp_password: str = ""
    smtp_from: str = ""
    smtp_starttls: bool = True
    smtp_ssl: bool = False          # true for port 465
    smtp_timeout: float = 15

    # --- PII encryption at rest (NFR-24): base64 of 32 random bytes (AES-256) ---
    pii_key: str = ""

    # --- Abuse protection (NFR-09) ---
    rate_limit_per_minute: int = 100
    # Worker threads for sync endpoints. The DB pool is always sized above this, because a
    # pool smaller than the thread count deadlocks under load: threads waiting for a
    # connection starve the threads that would release one.
    worker_threads: int = 40
    # Number of API processes (uvicorn --workers); start_api.ps1 passes it to uvicorn.
    workers: int = 1
    # Deliver WebSocket events through PostgreSQL LISTEN/NOTIFY so every API process (or
    # server, behind a load balancer) reaches its own connected clients (NFR-16).
    realtime_bus: bool = True

    # --- Machine-to-machine token for the vision worker and edge agents ---
    ingest_token: str = "change-me-ingest-token"
    # Accept the shared token above for every camera. Default: on except in production, where each camera needs its
    # own device key (POST /cameras/{id}/device-keys).
    allow_shared_ingest_token: bool | None = None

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

    # --- Alerts (FR-04): nobody acknowledged it for this long, so senior staff are told. 0 turns it off ---
    alert_escalation_minutes: int = 30
    accident_escalation_minutes: int = 3     # injured people cannot wait as long as other alerts

    # --- Phone notifications through Expo's push service (outbox.py) ---
    push_enabled: bool = True
    expo_push_url: str = "https://exp.host/--/api/v2/push"
    expo_access_token: str = ""             # only if "enhanced push security" is on in the Expo account
    maintenance: bool = True                 # the clean-up, escalation and backup loop
    outbox_interval_s: float = 2            # pause between looking for messages to send; 0 turns sending off
    # Webhooks may point to http:// and private addresses, such as a barrier controller at the same site
    webhook_allow_private: bool = False

    # Interactive API docs (/docs, /redoc, /openapi.json). Default: on except in production.
    api_docs: bool | None = None

    @property
    def cors_list(self) -> list[str]:
        return [o.strip() for o in self.cors_origins.split(",") if o.strip()]

    @property
    def is_production(self) -> bool:
        return self.environment.lower() in ("production", "prod")

    @property
    def docs_enabled(self) -> bool:
        return self.api_docs if self.api_docs is not None else not self.is_production

    @property
    def shared_ingest_allowed(self) -> bool:
        return self.allow_shared_ingest_token if self.allow_shared_ingest_token is not None else not self.is_production

    @property
    def mfa_roles(self) -> set[str]:
        return {r.strip() for r in self.mfa_required_roles.split(",") if r.strip()}

    def production_problems(self) -> list[str]:
        """Settings that are unsafe for a real deployment. Production refuses to start while any remain."""
        problems = []
        if self.jwt_secret.startswith("change-me") or len(self.jwt_secret) < 32:
            problems.append("IVVSP_JWT_SECRET must be a random value of at least 32 characters")
        if self.ingest_token.startswith("change-me") or len(self.ingest_token) < 24:
            problems.append("IVVSP_INGEST_TOKEN must be a random value of at least 24 characters")
        if not self.pii_key:
            problems.append("IVVSP_PII_KEY is not set")
        if self.otp_dev_mode:
            problems.append("IVVSP_OTP_DEV_MODE must be false (codes would be returned by the API)")
        if not self.smtp_host:
            problems.append("IVVSP_SMTP_HOST is not set (citizens could not receive verification codes)")
        if "*" in self.cors_list or not self.cors_list:
            problems.append("IVVSP_CORS_ORIGINS must list the dashboard's address, not *")
        return problems


@lru_cache
def get_settings() -> Settings:
    return Settings()
