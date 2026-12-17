"""Password hashing (NFR-06) and JWT access/refresh tokens (NFR-08)."""
from __future__ import annotations

import hashlib
import hmac
import secrets
import uuid
from datetime import datetime, timedelta, timezone

import bcrypt
import jwt

from .config import get_settings


def hash_password(password: str) -> str:
    rounds = get_settings().bcrypt_rounds
    # bcrypt only uses the first 72 bytes; pre-hash longer inputs so nothing is silently dropped.
    data = password.encode("utf-8")
    if len(data) > 72:
        data = hashlib.sha256(data).hexdigest().encode("ascii")
    return bcrypt.hashpw(data, bcrypt.gensalt(rounds=rounds)).decode("ascii")


def verify_password(password: str, password_hash: str) -> bool:
    data = password.encode("utf-8")
    if len(data) > 72:
        data = hashlib.sha256(data).hexdigest().encode("ascii")
    try:
        return bcrypt.checkpw(data, password_hash.encode("ascii"))
    except ValueError:
        return False


def _encode(sub: str, role: str, token_type: str, ttl: timedelta, extra: dict | None = None) -> tuple[str, str, datetime]:
    s = get_settings()
    now = datetime.now(timezone.utc)
    exp = now + ttl
    jti = uuid.uuid4().hex
    payload = {"sub": sub, "role": role, "type": token_type, "iat": now, "exp": exp, "jti": jti}
    if extra:
        payload.update(extra)
    return jwt.encode(payload, s.jwt_secret, algorithm=s.jwt_algorithm), jti, exp


def create_access_token(user_id: uuid.UUID, role: str, zone_id: uuid.UUID | None) -> tuple[str, datetime]:
    token, _, exp = _encode(str(user_id), role, "access",
                            timedelta(minutes=get_settings().access_token_minutes),
                            {"zone": str(zone_id) if zone_id else None})
    return token, exp


def create_refresh_token(user_id: uuid.UUID, role: str) -> tuple[str, datetime]:
    token, _, exp = _encode(str(user_id), role, "refresh", timedelta(days=get_settings().refresh_token_days))
    return token, exp


def decode_token(token: str) -> dict:
    s = get_settings()
    return jwt.decode(token, s.jwt_secret, algorithms=[s.jwt_algorithm],
                      options={"require": ["exp", "sub", "jti", "type"]})


def generate_otp() -> str:
    return f"{secrets.randbelow(1_000_000):06d}"


def hash_otp(code: str) -> str:
    return hmac.new(get_settings().jwt_secret.encode(), code.encode(), hashlib.sha256).hexdigest()


def constant_time_equals(a: str, b: str) -> bool:
    return hmac.compare_digest(a, b)


def create_mfa_token(user_id: uuid.UUID, role: str, stage: str) -> tuple[str, datetime]:
    """Short-lived token proving the password step passed; only accepted by the /auth/mfa endpoints.
    stage is "setup" (must add an authenticator app first) or "verify" (enter the app's code)."""
    token, _, exp = _encode(str(user_id), role, "mfa", timedelta(minutes=get_settings().mfa_token_minutes),
                            {"stage": stage})
    return token, exp


def create_media_token(user_id: uuid.UUID, role: str) -> str:
    """Token for <img src="/media/...?token=">: it opens media files only, so a URL copied from a
    log or browser history cannot call the API. Same lifetime as the access token it accompanies."""
    token, _, _ = _encode(str(user_id), role, "media", timedelta(minutes=get_settings().access_token_minutes))
    return token
