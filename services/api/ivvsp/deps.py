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
from sqlalchemy import false, or_, select
from sqlalchemy.orm import Session

from .config import get_settings
from .db import DB
from .models import DeviceKey, Gate, RevokedToken, Role, StaffGate, StaffZone, User, Zone
from .permissions import PERMISSIONS, role_permissions
from .security import constant_time_equals, decode_token

bearer = HTTPBearer(auto_error=False)

STAFF_ROLES = tuple(r for r in Role if r != Role.CITIZEN)
SOCIETY_ROLES = (Role.SOCIETY_ADMIN, Role.AUDITOR)                       # see a whole society
ZONE_ROLES = (Role.ZONE_ADMIN, Role.OPERATOR, Role.OFFICER)              # see their assigned zones
ASSIGNABLE_ROLES = (Role.ZONE_ADMIN, Role.OFFICER)                       # can be given a case or an alert


def staff_zone_ids(db: Session, user: User) -> frozenset[uuid.UUID] | None:
    """Zones a staff account works in; ``None`` means every zone."""
    if user.role == Role.SUPER_ADMIN:
        return None
    if user.role in SOCIETY_ROLES:
        if user.society_id is None:
            return frozenset()
        return frozenset(db.scalars(select(Zone.id).where(Zone.society_id == user.society_id)))
    if user.role == Role.GUARD:
        return frozenset(db.scalars(select(Gate.zone_id).join(StaffGate).where(StaffGate.user_id == user.id)))
    if user.role in ZONE_ROLES:
        extra = db.scalars(select(StaffZone.zone_id).where(StaffZone.user_id == user.id))
        return frozenset(extra) | ({user.zone_id} if user.zone_id else set())
    return frozenset()


def load_access(db: Session, user: User) -> None:
    """Read the account's permissions and reach once per request."""
    user.permissions = role_permissions(db, user.role)
    user.zone_ids = staff_zone_ids(db, user)
    # only guards are limited to single gates; others see every gate of their zones
    user.gate_ids = (frozenset(db.scalars(select(StaffGate.gate_id).where(StaffGate.user_id == user.id)))
                     if user.role == Role.GUARD else None)


def can(user: User, permission: str) -> bool:
    return permission in user.permissions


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
    load_access(db, user)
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


def require(permission: str) -> Callable[[User], User]:
    """Allow staff whose role has the permission (see permissions.py)."""
    assert permission in PERMISSIONS, permission

    def checker(user: User = Depends(get_current_user)) -> User:
        if not can(user, permission):
            raise HTTPException(status.HTTP_403_FORBIDDEN, "Your role is not allowed to perform this action")
        return user
    return checker


require_staff = require_roles(*STAFF_ROLES)
require_citizen = require_roles(Role.CITIZEN)


def zone_scope(user: User) -> frozenset[uuid.UUID] | None:
    """Zones the caller is restricted to; ``None`` means unrestricted (platform owner)."""
    return user.zone_ids


def ensure_zone_access(user: User, zone_id: uuid.UUID | None) -> None:
    scope = zone_scope(user)
    if scope is not None and zone_id not in scope:
        raise HTTPException(status.HTTP_403_FORBIDDEN, "This record belongs to a zone outside your assignment")


def staff_in_reach(user: User):
    """Ids of the staff a restricted account may see: its whole society, or the people of its zones."""
    # A zone can join a society after its staff were created, so their zones and gates count as well as their society
    of_society = user.society_id is not None and user.role in SOCIETY_ROLES
    return select(User.id).where(User.role != Role.CITIZEN, or_(
        User.id == user.id, (User.society_id == user.society_id) if of_society else false(), User.zone_id.in_(user.zone_ids or ()),
        User.id.in_(select(StaffZone.user_id).where(StaffZone.zone_id.in_(user.zone_ids or ()))),
        User.id.in_(select(StaffGate.user_id).join(Gate).where(Gate.zone_id.in_(user.zone_ids or ())))))


def ensure_assignee_zone(officer: User, zone_id: uuid.UUID) -> None:
    """``load_access`` must have run for the officer."""
    if officer.zone_ids is not None and zone_id not in officer.zone_ids:
        raise HTTPException(status.HTTP_422_UNPROCESSABLE_CONTENT, "Officer belongs to a different zone")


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
