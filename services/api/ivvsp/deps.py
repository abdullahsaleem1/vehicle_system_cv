"""Request dependencies: authentication, role checks and zone scoping (NFR-07)."""
from __future__ import annotations

import hashlib
import uuid
from collections.abc import Callable
from dataclasses import dataclass
from datetime import datetime, timedelta, timezone

import jwt
from fastapi import Depends, Header, HTTPException, status
from fastapi.security import HTTPAuthorizationCredentials, HTTPBearer
from sqlalchemy import select
from sqlalchemy.orm import Session

from .config import get_settings
from .db import DB
from .models import DeviceKey, RevokedToken, Role, User
from .security import constant_time_equals, decode_token

bearer = HTTPBearer(auto_error=False)

ADMIN_ROLES = (Role.SUPER_ADMIN, Role.ZONE_ADMIN, Role.OFFICER)


def _unauthorized(detail: str = "Not authenticated") -> HTTPException:
    return HTTPException(status.HTTP_401_UNAUTHORIZED, detail, headers={"WWW-Authenticate": "Bearer"})


def user_from_token(db: Session, token: str, expected_type: str = "access") -> tuple[User, dict]:
    try:
        payload = decode_token(token)
    except jwt.ExpiredSignatureError:
        raise _unauthorized("Token expired")
    except jwt.PyJWTError:
        raise _unauthorized("Invalid token")
    if payload.get("type") != expected_type:
        raise _unauthorized("Wrong token type")
    if db.get(RevokedToken, payload["jti"]) is not None:
        raise _unauthorized("Token revoked")
    try:
        user = db.get(User, uuid.UUID(payload["sub"]))
    except ValueError:
        raise _unauthorized("Invalid token subject")
    if user is None or not user.is_active:
        raise _unauthorized("Account inactive")
    # Password changed/reset, two-factor reset or account re-enabled since this token was issued
    if user.tokens_valid_after is not None and int(payload.get("iat", 0)) < int(user.tokens_valid_after.timestamp()):
        raise _unauthorized("Session ended. Please sign in again.")
    return user, payload


def get_current_user(
    creds: HTTPAuthorizationCredentials | None = Depends(bearer), db: Session = DB
) -> User:
    if creds is None or creds.scheme.lower() != "bearer":
        raise _unauthorized()
    user, _ = user_from_token(db, creds.credentials)
    # End the read-only transaction now so the DB connection goes back to the pool. Without
    # this, a request holds a connection while it queues for a worker thread to run the
    # endpoint, and under load the pool runs dry (found by the load test). The user object
    # stays loaded because sessions use expire_on_commit=False.
    db.commit()
    return user


def get_token_payload(creds: HTTPAuthorizationCredentials | None = Depends(bearer)) -> dict:
    if creds is None:
        raise _unauthorized()
    try:
        return decode_token(creds.credentials)
    except jwt.PyJWTError:
        raise _unauthorized("Invalid token")


def require_roles(*roles: Role) -> Callable[[User], User]:
    def checker(user: User = Depends(get_current_user)) -> User:
        if user.role not in roles:
            raise HTTPException(status.HTTP_403_FORBIDDEN, "Your role is not allowed to perform this action")
        return user
    return checker


require_admin = require_roles(*ADMIN_ROLES)
require_manager = require_roles(Role.SUPER_ADMIN, Role.ZONE_ADMIN)
require_super = require_roles(Role.SUPER_ADMIN)
require_citizen = require_roles(Role.CITIZEN)


def zone_scope(user: User) -> uuid.UUID | None:
    """Zone an admin is restricted to; ``None`` means unrestricted (super-admin)."""
    if user.role == Role.SUPER_ADMIN:
        return None
    if user.zone_id is None:
        # Zone/officer accounts without a zone see nothing rather than everything.
        return uuid.UUID(int=0)
    return user.zone_id


def ensure_zone_access(user: User, zone_id: uuid.UUID | None) -> None:
    scope = zone_scope(user)
    if scope is not None and zone_id != scope:
        raise HTTPException(status.HTTP_403_FORBIDDEN, "This record belongs to a zone outside your assignment")


def hash_device_key(key: str) -> str:
    # The key is 32 random bytes, so a plain hash is enough (there is nothing to guess)
    return hashlib.sha256(key.encode()).hexdigest()


@dataclass(frozen=True)
class IngestDevice:
    """The machine behind an ingest request. ``camera_id`` is None for the shared development token."""
    camera_id: uuid.UUID | None

    def ensure_camera(self, camera_id: uuid.UUID) -> None:
        if self.camera_id is not None and self.camera_id != camera_id:
            raise HTTPException(status.HTTP_403_FORBIDDEN, "This device key belongs to another camera")


def require_ingest_token(x_ingest_token: str | None = Header(default=None), db: Session = DB) -> IngestDevice:
    """Machine authentication for the vision worker and edge agents: a camera's device key, or the shared token."""
    if x_ingest_token:
        key = db.scalar(select(DeviceKey).where(DeviceKey.key_hash == hash_device_key(x_ingest_token),
                                                DeviceKey.revoked_at.is_(None)))
        if key is not None:
            now = datetime.now(timezone.utc)
            if key.last_used_at is None or now - key.last_used_at > timedelta(minutes=1):
                key.last_used_at = now
            db.commit()
            return IngestDevice(camera_id=key.camera_id)
        settings = get_settings()
        if settings.shared_ingest_allowed and constant_time_equals(x_ingest_token, settings.ingest_token):
            return IngestDevice(camera_id=None)
    raise HTTPException(status.HTTP_401_UNAUTHORIZED, "Invalid ingest token")
