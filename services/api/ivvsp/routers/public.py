"""Open to everyone, without an account: the marketing site's transparency figures and contact form."""
from __future__ import annotations

import threading
import time
import uuid
from datetime import datetime, timedelta, timezone

from fastapi import APIRouter, Depends, HTTPException, Request, status
from sqlalchemy import func, select
from sqlalchemy.orm import Session

from .. import audit
from ..db import DB
from ..deps import require, require_citizen
from ..jobs import get_privacy
from ..logic import notify
from ..metrics import RateLimiter
from ..models import (Camera, Complaint, ContactKind, ContactRequest, Detection, Gate, Report, ReportStatus, Role, Society,
                      User)
from ..schemas import ContactRequestOut, ContactRequestUpdate, DemoRequestIn, Message, TransparencyOut

router = APIRouter(prefix="/api/v1", tags=["Public site"])
form_limit = RateLimiter(5, 3600)
CACHE_S = 600
_cache: dict = {"at": 0.0, "value": None}
_lock = threading.Lock()


@router.get("/public/transparency", response_model=TransparencyOut,
            summary="Camera count, retention and totals; no plates, places or people")
def transparency(db: Session = DB):
    with _lock:                       # one count at a time, however many people open the page
        if _cache["value"] is None or time.monotonic() - _cache["at"] > CACHE_S:
            _cache.update(at=time.monotonic(), value=_figures(db))
        return _cache["value"]


def _figures(db: Session) -> dict:
    now = datetime.now(timezone.utc)
    since = now - timedelta(days=30)

    def count(model, *where) -> int:
        return db.scalar(select(func.count()).select_from(model).where(*where)) or 0
    done = (ReportStatus.RESOLVED, ReportStatus.DISMISSED)
    keep = get_privacy(db).retention_days
    return {
        "societies": count(Society), "gates": count(Gate), "cameras": count(Camera, Camera.enabled.is_(True)),
        "sightings_last_30_days": count(Detection, Detection.detected_at >= since),
        "reports_last_30_days": count(Report, Report.created_at >= since) + count(Complaint, Complaint.created_at >= since),
        "reports_answered_last_30_days": count(Report, Report.created_at >= since, Report.status.in_(done))
        + count(Complaint, Complaint.created_at >= since, Complaint.status.in_(done)),
        "sightings_kept_days": keep.get("detections_unlinked", 90), "gate_log_kept_days": keep.get("gate_log", 90),
        "as_of": now,
    }


def _tell_owner(db: Session, r: ContactRequest, title: str) -> None:
    owners = set(db.scalars(select(User.id).where(User.role == Role.SUPER_ADMIN, User.is_active.is_(True))))
    notify(db, owners, kind="contact_request", title=title, body=(r.message or r.name)[:140], ref_type="contact_request",
           ref_id=r.id)


@router.post("/public/demo-requests", response_model=Message, status_code=201, summary="Ask for a demo (marketing site)")
def request_demo(body: DemoRequestIn, request: Request, db: Session = DB):
    if body.website:                  # a field people cannot see: only bots fill it in
        return Message(detail="Thank you. We will contact you.")
    ok, retry = form_limit.check(request.client.host if request.client else "unknown")
    if not ok:
        raise HTTPException(status.HTTP_429_TOO_MANY_REQUESTS, "Too many requests. Please try again later.",
                            headers={"Retry-After": str(retry)})
    r = ContactRequest(kind=ContactKind.DEMO, name=body.name, email=body.email, phone=body.phone,
                       organisation=body.organisation, message=body.message)
    db.add(r)
    db.flush()
    _tell_owner(db, r, f"Demo request from {body.organisation or body.name}"[:200])
    db.commit()
    return Message(detail="Thank you. We will contact you.")


@router.post("/citizen/deletion-request", response_model=Message, status_code=201, tags=["Citizen"],
             summary="Ask staff to delete my account and data")
def request_deletion(request: Request, user: User = Depends(require_citizen), db: Session = DB):
    if db.scalar(select(ContactRequest.id).where(ContactRequest.user_id == user.id, ContactRequest.kind == ContactKind.DELETION,
                                                 ContactRequest.handled_at.is_(None))):
        raise HTTPException(status.HTTP_409_CONFLICT, "You have already asked. Staff will contact you by email.")
    r = ContactRequest(kind=ContactKind.DELETION, name=user.name, email=user.email, user_id=user.id)
    db.add(r)
    db.flush()
    _tell_owner(db, r, "A citizen asked for their data to be deleted")
    audit.record(db, "citizen.deletion_requested", actor=user, resource_type="contact_request", resource_id=r.id, request=request)
    db.commit()
    return Message(detail="Your request was sent. Staff will contact you by email.")


@router.get("/contact-requests", response_model=list[ContactRequestOut], summary="Demo and data deletion requests")
def list_requests(user: User = Depends(require("contacts.manage")), db: Session = DB):
    return db.scalars(select(ContactRequest).order_by(ContactRequest.handled_at.is_not(None),
                                                      ContactRequest.created_at.desc()).limit(500)).all()


@router.patch("/contact-requests/{request_id}", response_model=ContactRequestOut, summary="Mark a request as handled")
def update_request(request_id: uuid.UUID, body: ContactRequestUpdate, request: Request,
                   user: User = Depends(require("contacts.manage")), db: Session = DB):
    r = db.get(ContactRequest, request_id)
    if r is None:
        raise HTTPException(status.HTTP_404_NOT_FOUND, "Request not found")
    r.handled_at, r.handled_by = (datetime.now(timezone.utc), user.id) if body.handled else (None, None)
    r.note = body.note
    audit.record(db, "contact_request.updated", actor=user, resource_type="contact_request", resource_id=r.id,
                 details={"handled": body.handled}, request=request)
    db.commit()
    return r
