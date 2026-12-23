"""SOS calls: the caller's side (citizen app) and the control room's side."""
from __future__ import annotations

import uuid

from fastapi import APIRouter, Depends, HTTPException, Request, status
from sqlalchemy import select
from sqlalchemy.orm import Session

from .. import audit, sos
from ..db import DB
from ..deps import ensure_zone_access, require, require_citizen
from ..models import SosCall, User
from ..schemas import IncidentOut, SosIn, SosLocation, SosOut, SosStaffOut

router = APIRouter(prefix="/api/v1", tags=["SOS"])


def _mine(db: Session, call_id: uuid.UUID, user: User) -> SosCall:
    call = db.get(SosCall, call_id)
    if call is None or call.citizen_id != user.id:
        raise HTTPException(status.HTTP_404_NOT_FOUND, "SOS call not found")
    return call


@router.post("/citizen/sos", response_model=SosOut, status_code=201,
             summary="Call for help. A second press returns the call that is still open")
def call_for_help(body: SosIn, user: User = Depends(require_citizen), db: Session = DB):
    db.scalar(select(User.id).where(User.id == user.id).with_for_update())      # two quick presses are one call
    call = sos.open_call(db, user)
    if call is None:
        call = sos.start(db, user, **body.model_dump())
    db.commit()
    return sos.caller_view(call)


@router.get("/citizen/sos", response_model=SosOut | None, summary="My open SOS call, or null")
def my_call(user: User = Depends(require_citizen), db: Session = DB):
    call = sos.open_call(db, user)
    return sos.caller_view(call) if call else None


@router.get("/citizen/sos/{call_id}", response_model=SosOut, summary="One of my SOS calls")
def one_call(call_id: uuid.UUID, user: User = Depends(require_citizen), db: Session = DB):
    return sos.caller_view(_mine(db, call_id, user))


@router.post("/citizen/sos/{call_id}/location", response_model=SosOut, summary="Where I am now, while the call is open")
def my_location(call_id: uuid.UUID, body: SosLocation, user: User = Depends(require_citizen), db: Session = DB):
    call = _mine(db, call_id, user)
    if call.closed_at is None:
        sos.locate(db, call, body.lat, body.lng, body.accuracy_m)
        db.commit()
    return sos.caller_view(call)


@router.post("/citizen/sos/{call_id}/safe", response_model=SosOut, summary="I am safe. Staff still check and close the call")
def i_am_safe(call_id: uuid.UUID, user: User = Depends(require_citizen), db: Session = DB):
    call = _mine(db, call_id, user)
    if call.closed_at is None and call.safe_at is None:
        sos.say_safe(db, call, user)
        db.commit()
    return sos.caller_view(call)


def _staff_call(db: Session, call_id: uuid.UUID, user: User) -> SosCall:
    call = db.get(SosCall, call_id)
    if call is None:
        raise HTTPException(status.HTTP_404_NOT_FOUND, "SOS call not found")
    ensure_zone_access(user, call.zone_id)
    return call


@router.get("/sos/{call_id}", response_model=SosStaffOut, summary="Where the caller is and how to reach them")
def staff_call(call_id: uuid.UUID, request: Request, user: User = Depends(require("alerts.act")), db: Session = DB):
    call = _staff_call(db, call_id, user)
    data = sos.staff_view(db, call)
    if db.scalar(select(audit.AuditLog.id).where(audit.AuditLog.action == "sos.opened", audit.AuditLog.actor_id == user.id,
                                                 audit.AuditLog.resource_id == str(call.id)).limit(1)) is None:
        audit.record(db, "sos.opened", actor=user, resource_type="sos", resource_id=call.id, request=request)   # it shows a phone number
        db.commit()
    return data


@router.post("/sos/{call_id}/incident", response_model=IncidentOut, summary="Open the vehicle search around this call")
def call_incident(call_id: uuid.UUID, user: User = Depends(require("vehicles.search")), db: Session = DB):
    call = _staff_call(db, call_id, user)
    if call.lat is None:
        raise HTTPException(status.HTTP_409_CONFLICT, "The caller's phone gave no location")
    i = sos.make_incident(db, call, user)
    db.commit()
    return i
