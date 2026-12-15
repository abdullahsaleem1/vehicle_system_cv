"""FR-09: watchlist of flagged plates."""
from __future__ import annotations

import uuid
from datetime import date

from fastapi import APIRouter, Depends, HTTPException, Query, Request, status
from sqlalchemy import or_, select
from sqlalchemy.orm import Session

from .. import audit
from ..common import display_plate, normalize_plate, paginate, validate_plate
from ..db import get_db
from ..deps import require_admin, require_manager
from ..models import Role, User, WatchlistEntry, WatchReason, WatchStatus
from ..schemas import WatchlistIn, WatchlistOut, WatchlistUpdate

router = APIRouter(prefix="/api/v1/watchlist", tags=["Watchlist"])


def _out(w: WatchlistEntry) -> dict:
    data = WatchlistOut.model_validate(w).model_dump()
    data["plate_display"] = display_plate(w.plate)
    return data


@router.get("", summary="List watchlist entries")
def list_watchlist(
    status_: WatchStatus | None = Query(None, alias="status"), reason: WatchReason | None = None,
    plate: str | None = None, page: int = 1, page_size: int = Query(25, le=200),
    user: User = Depends(require_admin), db: Session = Depends(get_db),
):
    stmt = select(WatchlistEntry).order_by(WatchlistEntry.created_at.desc())
    if status_:
        stmt = stmt.where(WatchlistEntry.status == status_)
    if reason:
        stmt = stmt.where(WatchlistEntry.reason == reason)
    if plate:
        stmt = stmt.where(WatchlistEntry.plate.like(f"%{normalize_plate(plate)}%"))
    return paginate(db, stmt, page, page_size, _out)


@router.post("", response_model=WatchlistOut, status_code=201, summary="Flag a plate")
def add_watchlist(body: WatchlistIn, request: Request, user: User = Depends(require_manager),
                  db: Session = Depends(get_db)):
    plate = validate_plate(body.plate)
    if body.expiry_date and body.expiry_date < date.today():
        raise HTTPException(status.HTTP_422_UNPROCESSABLE_CONTENT, "Expiry date is in the past")
    existing = db.scalar(select(WatchlistEntry).where(
        WatchlistEntry.plate == plate,
        or_(WatchlistEntry.status == WatchStatus.ACTIVE, WatchlistEntry.status == WatchStatus.PENDING_VERIFICATION)))
    if existing is not None:
        raise HTTPException(status.HTTP_409_CONFLICT, f"{display_plate(plate)} is already on the watchlist")
    if body.responsible_officer_id:
        officer = db.get(User, body.responsible_officer_id)
        if officer is None or officer.role == Role.CITIZEN:
            raise HTTPException(status.HTTP_422_UNPROCESSABLE_CONTENT, "Responsible officer not found")
    w = WatchlistEntry(plate=plate, reason=body.reason, notes=body.notes, expiry_date=body.expiry_date,
                       added_by=user.id, responsible_officer_id=body.responsible_officer_id)
    db.add(w)
    db.flush()
    audit.record(db, "watchlist.added", actor=user, resource_type="watchlist", resource_id=w.id,
                 details={"plate": plate, "reason": body.reason.value}, request=request)
    db.commit()
    return _out(w)


@router.patch("/{entry_id}", response_model=WatchlistOut, summary="Edit, deactivate or remove an entry")
def update_watchlist(entry_id: uuid.UUID, body: WatchlistUpdate, request: Request,
                     user: User = Depends(require_manager), db: Session = Depends(get_db)):
    w = db.get(WatchlistEntry, entry_id)
    if w is None:
        raise HTTPException(status.HTTP_404_NOT_FOUND, "Entry not found")
    changes = body.model_dump(exclude_unset=True)
    for k, v in changes.items():
        setattr(w, k, v)
    audit.record(db, "watchlist.updated", actor=user, resource_type="watchlist", resource_id=w.id,
                 details={"plate": w.plate, **changes}, request=request)
    db.commit()
    return _out(w)


@router.delete("/{entry_id}", response_model=WatchlistOut, summary="Remove an entry (kept for history)")
def remove_watchlist(entry_id: uuid.UUID, request: Request, user: User = Depends(require_manager),
                     db: Session = Depends(get_db)):
    w = db.get(WatchlistEntry, entry_id)
    if w is None:
        raise HTTPException(status.HTTP_404_NOT_FOUND, "Entry not found")
    w.status = WatchStatus.REMOVED
    audit.record(db, "watchlist.removed", actor=user, resource_type="watchlist", resource_id=w.id,
                 details={"plate": w.plate}, request=request)
    db.commit()
    return _out(w)
