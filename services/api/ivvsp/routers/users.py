"""FR-01 (admin provisioning): super-admins create and manage staff accounts."""
from __future__ import annotations

import uuid
from datetime import datetime, timezone

from fastapi import APIRouter, Depends, HTTPException, Query, Request, status
from sqlalchemy import or_, select
from sqlalchemy.orm import Session

from .. import audit, crypto
from ..common import paginate
from ..db import DB
from ..deps import require_manager, require_super, zone_scope
from ..models import Role, User, Zone
from ..schemas import AdminCreate, AdminPasswordReset, Message, UserOut, UserUpdate
from ..security import hash_password
from .auth import user_out

router = APIRouter(prefix="/api/v1/users", tags=["Users"])


@router.get("", summary="List users (super-admin: all; zone admin: staff of own zone)")
def list_users(
    role: Role | None = None, q: str | None = None, page: int = 1, page_size: int = Query(25, le=200),
    user: User = Depends(require_manager), db: Session = DB,
):
    stmt = select(User).order_by(User.created_at.desc())
    scope = zone_scope(user)
    if scope is not None:
        stmt = stmt.where(User.zone_id == scope)
    if role:
        stmt = stmt.where(User.role == role)
    if q:
        stmt = stmt.where(or_(User.name.ilike(f"%{q}%"), User.email.ilike(f"%{q}%")))
    return paginate(db, stmt, page, page_size, user_out)


@router.get("/officers", response_model=list[UserOut], summary="Officers available for assignment")
def list_officers(zone_id: uuid.UUID | None = None, user: User = Depends(require_manager),
                  db: Session = DB):
    stmt = select(User).where(User.role.in_([Role.OFFICER, Role.ZONE_ADMIN]), User.is_active.is_(True))
    scope = zone_scope(user) or zone_id
    if scope is not None:
        stmt = stmt.where(User.zone_id == scope)
    return [user_out(u) for u in db.scalars(stmt.order_by(User.name)).all()]


@router.post("", response_model=UserOut, status_code=201, summary="Provision an admin/officer account")
def create_user(body: AdminCreate, request: Request, actor: User = Depends(require_super),
                db: Session = DB):
    if body.role == Role.CITIZEN:
        raise HTTPException(status.HTTP_422_UNPROCESSABLE_CONTENT, "Citizens register through the mobile app")
    if body.role in (Role.ZONE_ADMIN, Role.OFFICER) and body.zone_id is None:
        raise HTTPException(status.HTTP_422_UNPROCESSABLE_CONTENT, "Zone admins and officers need a zone")
    if body.zone_id and db.get(Zone, body.zone_id) is None:
        raise HTTPException(status.HTTP_404_NOT_FOUND, "Zone not found")
    if db.scalar(select(User.id).where(User.email == body.email.lower())):
        raise HTTPException(status.HTTP_409_CONFLICT, "Email already in use")
    if body.phone and db.scalar(select(User.id).where(User.phone_index == crypto.blind_index(body.phone))):
        raise HTTPException(status.HTTP_409_CONFLICT, "Phone already in use")
    u = User(name=body.name, email=body.email.lower(), password_hash=hash_password(body.password), role=body.role,
             zone_id=body.zone_id if body.role != Role.SUPER_ADMIN else None, is_verified=True,
             phone_enc=crypto.encrypt(body.phone), phone_index=crypto.blind_index(body.phone))
    db.add(u)
    db.flush()
    audit.record(db, "user.created", actor=actor, resource_type="user", resource_id=u.id,
                 details={"role": body.role.value, "zone_id": body.zone_id}, request=request)
    db.commit()
    return user_out(u)


@router.patch("/{user_id}", response_model=UserOut, summary="Change role, zone or active state")
def update_user(user_id: uuid.UUID, body: UserUpdate, request: Request, actor: User = Depends(require_super),
                db: Session = DB):
    u = db.get(User, user_id)
    if u is None:
        raise HTTPException(status.HTTP_404_NOT_FOUND, "User not found")
    if u.id == actor.id and (body.is_active is False or (body.role and body.role != Role.SUPER_ADMIN)):
        raise HTTPException(status.HTTP_400_BAD_REQUEST, "You cannot demote or disable your own account")
    changes = body.model_dump(exclude_unset=True)
    if "zone_id" in changes and changes["zone_id"] and db.get(Zone, changes["zone_id"]) is None:
        raise HTTPException(status.HTTP_404_NOT_FOUND, "Zone not found")
    for k, v in changes.items():
        setattr(u, k, v)
    if changes.get("is_active") is False or ("role" in changes) or ("zone_id" in changes):
        # sign the account out everywhere: a disabled account, or tokens carrying the old role/zone
        u.tokens_valid_after = datetime.now(timezone.utc)
    audit.record(db, "user.updated", actor=actor, resource_type="user", resource_id=u.id, details=changes,
                 request=request)
    db.commit()
    return user_out(u)


@router.post("/{user_id}/reset-password", response_model=Message, summary="Set a new password for a staff account")
def reset_password(user_id: uuid.UUID, body: AdminPasswordReset, request: Request,
                   actor: User = Depends(require_super), db: Session = DB):
    u = db.get(User, user_id)
    if u is None:
        raise HTTPException(status.HTTP_404_NOT_FOUND, "User not found")
    if u.role == Role.CITIZEN:
        raise HTTPException(status.HTTP_422_UNPROCESSABLE_CONTENT, "Citizens reset their own password in the app")
    u.password_hash = hash_password(body.password)
    u.tokens_valid_after = datetime.now(timezone.utc)
    u.failed_logins = 0
    u.locked_until = None
    # the password itself is never written to the audit trail
    audit.record(db, "user.password_reset", actor=actor, resource_type="user", resource_id=u.id, request=request)
    db.commit()
    return {"detail": "Password updated"}


def _staff(db: Session, user_id: uuid.UUID) -> User:
    u = db.get(User, user_id)
    if u is None:
        raise HTTPException(status.HTTP_404_NOT_FOUND, "User not found")
    if u.role == Role.CITIZEN:
        raise HTTPException(status.HTTP_422_UNPROCESSABLE_CONTENT, "Only staff accounts")
    return u


@router.post("/{user_id}/reset-mfa", response_model=UserOut,
             summary="Remove a staff member's authenticator app (lost phone); they set it up again at next sign-in")
def reset_mfa(user_id: uuid.UUID, request: Request, actor: User = Depends(require_super), db: Session = DB):
    u = _staff(db, user_id)
    u.totp_enabled = False
    u.totp_secret_enc = None
    u.totp_last_step = None
    u.recovery_codes = []
    u.tokens_valid_after = datetime.now(timezone.utc)
    audit.record(db, "user.mfa_reset", actor=actor, resource_type="user", resource_id=u.id, request=request)
    db.commit()
    return user_out(u)


@router.post("/{user_id}/unlock", response_model=UserOut, summary="Lift a lockout caused by failed sign-ins")
def unlock(user_id: uuid.UUID, request: Request, actor: User = Depends(require_super), db: Session = DB):
    u = _staff(db, user_id)
    u.locked_until = None
    u.failed_logins = 0
    audit.record(db, "user.unlocked", actor=actor, resource_type="user", resource_id=u.id, request=request)
    db.commit()
    return user_out(u)
