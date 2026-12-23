"""Deadlines and camera evidence for citizens' reports and complaints."""
from __future__ import annotations

import uuid
from typing import Literal

from fastapi import APIRouter, Depends, HTTPException, Query, status
from sqlalchemy.orm import Session

from .. import followup
from ..db import DB
from ..deps import ensure_zone_access, require, require_citizen, zone_scope
from ..models import Complaint, Report, User
from ..schemas import AnswerFigures, CameraEvidence, ComplaintOut, IncidentOut, ReopenIn, ReportOut
from .citizen import complaint_out, report_out

router = APIRouter(prefix="/api/v1", tags=["Citizen input review"])
Source = Literal["reports", "complaints"]


def _get(db: Session, source: str, item_id: uuid.UUID, lock: bool = False) -> Report | Complaint:
    item = db.get(Report if source == "reports" else Complaint, item_id, with_for_update=lock)
    if item is None:
        raise HTTPException(status.HTTP_404_NOT_FOUND, "Not found")
    return item


@router.get("/review/deadlines", response_model=AnswerFigures, summary="Open, late, and answered in time")
def deadlines(days: int = Query(30, ge=1, le=365), user: User = Depends(require("reports.view")), db: Session = DB):
    return followup.figures(db, zone_scope(user), days)


@router.get("/review/{source}/{item_id}/cameras", response_model=CameraEvidence,
            summary="What the cameras near this report saw at that time")
def camera_evidence(source: Source, item_id: uuid.UUID, user: User = Depends(require("vehicles.search")), db: Session = DB):
    item = _get(db, source, item_id)
    ensure_zone_access(user, item.zone_id)
    return followup.cameras(db, item, zone_scope(user))


@router.post("/review/{source}/{item_id}/incident", response_model=IncidentOut,
             summary="Open the full vehicle search around this report")
def open_search(source: Source, item_id: uuid.UUID, user: User = Depends(require("vehicles.search")), db: Session = DB):
    item = _get(db, source, item_id, lock=True)
    ensure_zone_access(user, item.zone_id)
    if item.lat is None:
        raise HTTPException(status.HTTP_409_CONFLICT, "This report has no place on the map")
    i = followup.make_incident(db, item, user)
    db.commit()
    return i


@router.post("/citizen/{source}/{item_id}/reopen", response_model=ReportOut | ComplaintOut,
             summary="It is not solved: open my report again (once, within 14 days)")
def reopen(source: Source, item_id: uuid.UUID, body: ReopenIn, user: User = Depends(require_citizen), db: Session = DB):
    item = _get(db, source, item_id, lock=True)
    if item.citizen_id != user.id:
        raise HTTPException(status.HTTP_404_NOT_FOUND, "Not found")
    if not followup.can_reopen(item):
        raise HTTPException(status.HTTP_409_CONFLICT, "This report cannot be opened again. Please send a new one.")
    followup.reopen(db, item, user, body.message.strip())
    db.commit()
    data = report_out(db, item) if source == "reports" else complaint_out(db, item)
    return {**data, "admin_notes": None, **({"cross_reference": None} if source == "reports" else {})}
