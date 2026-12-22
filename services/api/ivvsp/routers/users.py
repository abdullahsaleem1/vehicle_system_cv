"""FR-01 (admin provisioning): super-admins create and manage staff accounts."""
from __future__ import annotations

import uuid
from datetime import datetime, timezone

from fastapi import APIRouter, Depends, HTTPException, Query, Request, status
from sqlalchemy import delete, or_, select
from sqlalchemy.orm import Session

from .. import audit, crypto
from ..common import paginate
from ..db import DB
from ..deps import (ASSIGNABLE_ROLES, SOCIETY_ROLES, ZONE_ROLES, ensure_zone_access, require, staff_in_reach,
                    zone_scope)
from ..models import Gate, Role, Society, StaffGate, StaffZone, User, Zone
from ..permissions import role_permissions
from ..schemas import AdminCreate, AdminPasswordReset, Message, UserOut, UserUpdate
from ..security import hash_password
from .auth import user_out

router = APIRouter(prefix="/api/v1/users", tags=["Users"])


@router.get("", summary="List users (platform owner: all; others: staff in their reach)")
def list_users(
    role: Role | None = None, q: str | None = None, page: int = 1, page_size: int = Query(25, le=200),
    user: User = Depends(require("users.view")), db: Session = DB,
):
    stmt = select(User).order_by(User.created_at.desc())
    if zone_scope(user) is not None:
        stmt = stmt.where(User.id.in_(staff_in_reach(user)))
    if role:
        stmt = stmt.where(User.role == role)
    if q:
        stmt = stmt.where(or_(User.name.ilike(f"%{q}%"), User.email.ilike(f"%{q}%")))
    return paginate(db, stmt, page, page_size, user_out)


@router.get("/officers", response_model=list[UserOut], summary="Officers available for assignment")
def list_officers(zone_id: uuid.UUID | None = None, user: User = Depends(require("cases.manage")),
                  db: Session = DB):
    stmt = select(User).where(User.role.in_(ASSIGNABLE_ROLES), User.is_active.is_(True))
    zones = zone_scope(user)
    if zone_id is not None:
        zones = {zone_id} if zones is None else zones & {zone_id}
    if zones is not None:
        stmt = stmt.where(or_(User.zone_id.in_(zones), User.id.in_(
            select(StaffZone.user_id).where(StaffZone.zone_id.in_(zones)))))
    return [user_out(u) for u in db.scalars(stmt.order_by(User.name)).all()]


# ------------------------------------------------------------------ who may manage whom
def _ensure_may_give(db: Session, actor: User, role: Role) -> None:
    """Nobody can create an account that is stronger than their own."""
    if role == Role.CITIZEN:
        raise HTTPException(status.HTTP_422_UNPROCESSABLE_CONTENT, "Citizens register through the mobile app")
    if actor.role != Role.SUPER_ADMIN and (role in (Role.SUPER_ADMIN, Role.SOCIETY_ADMIN)
                                           or not role_permissions(db, role) <= actor.permissions):
        raise HTTPException(status.HTTP_403_FORBIDDEN, "You cannot give this role")


def _managed(db: Session, actor: User, user_id: uuid.UUID) -> User:
    u = db.get(User, user_id)
    if u is None:
        raise HTTPException(status.HTTP_404_NOT_FOUND, "User not found")
    if actor.role != Role.SUPER_ADMIN:
        if u.role == Role.CITIZEN or u.id == actor.id or db.scalar(
                staff_in_reach(actor).where(User.id == u.id)) is None:
            raise HTTPException(status.HTTP_403_FORBIDDEN, "You cannot change this account")
        _ensure_may_give(db, actor, u.role)
    return u


def _place(db: Session, actor: User, u: User, *, zone_id: uuid.UUID | None, zone_ids: list[uuid.UUID],
           gate_ids: list[uuid.UUID], society_id: uuid.UUID | None) -> None:
    """Set where a staff account works, as its role needs, inside one society."""
    zones, gates, society = [], [], None
    if u.role in ZONE_ROLES:
        if zone_id is None:
            raise HTTPException(status.HTTP_422_UNPROCESSABLE_CONTENT, "This role needs a zone")
        zones = list(dict.fromkeys([zone_id, *zone_ids]))
    elif u.role == Role.GUARD:
        if not gate_ids:
            raise HTTPException(status.HTTP_422_UNPROCESSABLE_CONTENT, "A guard needs at least one gate")
        gates = list(dict.fromkeys(gate_ids))
        found = dict(db.execute(select(Gate.id, Gate.zone_id).where(Gate.id.in_(gates))).all())
        if len(found) != len(gates):
            raise HTTPException(status.HTTP_404_NOT_FOUND, "Gate not found")
        zones = list(dict.fromkeys(found[g] for g in gates))
    elif u.role in SOCIETY_ROLES:
        society = society_id or (actor.society_id if actor.role != Role.SUPER_ADMIN else None)
        if society is None or db.get(Society, society) is None:
            raise HTTPException(status.HTTP_422_UNPROCESSABLE_CONTENT, "This role needs a society")
        if actor.role != Role.SUPER_ADMIN and society != actor.society_id:
            raise HTTPException(status.HTTP_403_FORBIDDEN, "This society is outside your assignment")
    if zones:
        rows = db.execute(select(Zone.id, Zone.society_id).where(Zone.id.in_(zones))).all()
        if len(rows) != len(zones):
            raise HTTPException(status.HTTP_404_NOT_FOUND, "Zone not found")
        for z in zones:
            ensure_zone_access(actor, z)
        societies = {s for _, s in rows}
        if len(societies) > 1:
            raise HTTPException(status.HTTP_422_UNPROCESSABLE_CONTENT, "All zones and gates must be in one society")
        society = societies.pop()
    u.zone_id, u.society_id = (zones[0] if zones else None), society
    db.flush()
    db.execute(delete(StaffZone).where(StaffZone.user_id == u.id))
    db.execute(delete(StaffGate).where(StaffGate.user_id == u.id))
    if u.role in ZONE_ROLES:
        db.add_all(StaffZone(user_id=u.id, zone_id=z) for z in zones[1:])
    db.add_all(StaffGate(user_id=u.id, gate_id=g) for g in gates)
    db.flush()


@router.post("", response_model=UserOut, status_code=201, summary="Provision a staff account")
def create_user(body: AdminCreate, request: Request, actor: User = Depends(require("users.manage")),
                db: Session = DB):
    _ensure_may_give(db, actor, body.role)
    if db.scalar(select(User.id).where(User.email == body.email.lower())):
        raise HTTPException(status.HTTP_409_CONFLICT, "Email already in use")
    if body.phone and db.scalar(select(User.id).where(User.phone_index == crypto.blind_index(body.phone))):
        raise HTTPException(status.HTTP_409_CONFLICT, "Phone already in use")
    u = User(name=body.name, email=body.email.lower(), password_hash=hash_password(body.password), role=body.role,
             is_verified=True, phone_enc=crypto.encrypt(body.phone), phone_index=crypto.blind_index(body.phone))
    db.add(u)
    db.flush()
    _place(db, actor, u, zone_id=body.zone_id, zone_ids=body.zone_ids, gate_ids=body.gate_ids,
           society_id=body.society_id)
    audit.record(db, "user.created", actor=actor, resource_type="user", resource_id=u.id,
                 details={"role": body.role.value, "zone_id": u.zone_id, "society_id": u.society_id,
                          "gate_ids": body.gate_ids}, request=request)
    db.commit()
    return user_out(u)


@router.patch("/{user_id}", response_model=UserOut, summary="Change role, zones, gates or active state")
def update_user(user_id: uuid.UUID, body: UserUpdate, request: Request, actor: User = Depends(require("users.manage")),
                db: Session = DB):
    u = _managed(db, actor, user_id)
    if u.id == actor.id and (body.is_active is False or (body.role and body.role != Role.SUPER_ADMIN)):
        raise HTTPException(status.HTTP_400_BAD_REQUEST, "You cannot demote or disable your own account")
    changes = body.model_dump(exclude_unset=True)
    if changes.get("name"):
        u.name = changes["name"]
    if changes.get("is_active") is not None:
        u.is_active = changes["is_active"]
    if changes.get("role"):
        if u.role == Role.CITIZEN:
            raise HTTPException(status.HTTP_422_UNPROCESSABLE_CONTENT, "A citizen account cannot become a staff account")
        _ensure_may_give(db, actor, body.role)
    moved = {"role", "zone_id", "zone_ids", "gate_ids", "society_id"} & set(changes)
    if moved and u.role != Role.CITIZEN:
        extra = [z for z in db.scalars(select(StaffZone.zone_id).where(StaffZone.user_id == u.id))]
        gates = list(db.scalars(select(StaffGate.gate_id).where(StaffGate.user_id == u.id)))
        u.role = body.role or u.role
        _place(db, actor, u, zone_id=changes.get("zone_id", u.zone_id),
               zone_ids=body.zone_ids if body.zone_ids is not None else extra,
               gate_ids=body.gate_ids if body.gate_ids is not None else gates,
               society_id=changes.get("society_id") or u.society_id)
    if changes.get("is_active") is False or moved:
        # sign the account out everywhere: a disabled account, or tokens carrying the old role/zone
        u.tokens_valid_after = datetime.now(timezone.utc)
    audit.record(db, "user.updated", actor=actor, resource_type="user", resource_id=u.id, details=changes,
                 request=request)
    db.commit()
    return user_out(u)


@router.post("/{user_id}/reset-password", response_model=Message, summary="Set a new password for a staff account")
def reset_password(user_id: uuid.UUID, body: AdminPasswordReset, request: Request,
                   actor: User = Depends(require("users.manage")), db: Session = DB):
    u = _managed(db, actor, user_id)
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


def _staff(db: Session, actor: User, user_id: uuid.UUID) -> User:
    u = _managed(db, actor, user_id)
    if u.role == Role.CITIZEN:
        raise HTTPException(status.HTTP_422_UNPROCESSABLE_CONTENT, "Only staff accounts")
    return u


@router.post("/{user_id}/reset-mfa", response_model=UserOut,
             summary="Remove a staff member's authenticator app (lost phone); they set it up again at next sign-in")
def reset_mfa(user_id: uuid.UUID, request: Request, actor: User = Depends(require("users.manage")), db: Session = DB):
    u = _staff(db, actor, user_id)
    u.totp_enabled = False
    u.totp_secret_enc = None
    u.totp_last_step = None
    u.recovery_codes = []
    u.tokens_valid_after = datetime.now(timezone.utc)
    audit.record(db, "user.mfa_reset", actor=actor, resource_type="user", resource_id=u.id, request=request)
    db.commit()
    return user_out(u)


@router.post("/{user_id}/unlock", response_model=UserOut, summary="Lift a lockout caused by failed sign-ins")
def unlock(user_id: uuid.UUID, request: Request, actor: User = Depends(require("users.manage")), db: Session = DB):
    u = _staff(db, actor, user_id)
    u.locked_until = None
    u.failed_logins = 0
    audit.record(db, "user.unlocked", actor=actor, resource_type="user", resource_id=u.id, request=request)
    db.commit()
    return user_out(u)
