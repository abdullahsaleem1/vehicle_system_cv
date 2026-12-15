"""Admin review of citizen input: reports, complaints, vehicle verifications and advisories."""
from __future__ import annotations

import uuid

from fastapi import APIRouter, Depends, HTTPException, Query, Request, status
from sqlalchemy import select
from sqlalchemy.orm import Session

from .. import audit
from ..common import display_plate, normalize_plate, paginate
from ..db import get_db
from ..deps import ensure_zone_access, require_admin, require_manager, zone_scope
from ..logic import notify
from ..models import (
    Advisory,
    CitizenVehicle,
    Complaint,
    ComplaintCategory,
    Report,
    ReportStatus,
    ReportType,
    User,
    VehicleVerification,
    WatchlistEntry,
    WatchStatus,
)
from ..schemas import AdvisoryIn, AdvisoryOut, CitizenVehicleOut, ComplaintOut, ComplaintReview, ReportOut, ReportReview
from .citizen import complaint_out, report_out

router = APIRouter(prefix="/api/v1/review", tags=["Citizen input review"])


def _citizen_name(db: Session, uid: uuid.UUID) -> str | None:
    return db.scalar(select(User.name).where(User.id == uid))


@router.get("/reports", summary="Citizen reports queue")
def list_reports(
    status_: ReportStatus | None = Query(None, alias="status"), report_type: ReportType | None = None,
    plate: str | None = None, page: int = 1, page_size: int = Query(25, le=200),
    user: User = Depends(require_admin), db: Session = Depends(get_db),
):
    stmt = select(Report).order_by(Report.created_at.desc())
    scope = zone_scope(user)
    if scope is not None:
        stmt = stmt.where(Report.zone_id == scope)
    if status_:
        stmt = stmt.where(Report.status == status_)
    if report_type:
        stmt = stmt.where(Report.report_type == report_type)
    if plate:
        stmt = stmt.where(Report.plate == normalize_plate(plate))
    return paginate(db, stmt, page, page_size,
                    lambda r: {**report_out(db, r), "citizen_name": _citizen_name(db, r.citizen_id)})


@router.get("/reports/{report_id}", response_model=ReportOut)
def get_report(report_id: uuid.UUID, user: User = Depends(require_admin), db: Session = Depends(get_db)):
    r = db.get(Report, report_id)
    if r is None:
        raise HTTPException(status.HTTP_404_NOT_FOUND, "Report not found")
    ensure_zone_access(user, r.zone_id)
    return report_out(db, r)


@router.post("/reports/{report_id}", response_model=ReportOut, summary="Update report status / verify ownership")
def review_report(report_id: uuid.UUID, body: ReportReview, request: Request, user: User = Depends(require_admin),
                  db: Session = Depends(get_db)):
    r = db.get(Report, report_id)
    if r is None:
        raise HTTPException(status.HTTP_404_NOT_FOUND, "Report not found")
    ensure_zone_access(user, r.zone_id)
    r.status = body.status
    if body.admin_notes is not None:
        r.admin_notes = body.admin_notes
    if body.confirm_watchlist is not None and r.report_type in (ReportType.LOST_PLATE, ReportType.STOLEN_PLATE):
        entry = db.scalar(select(WatchlistEntry).where(WatchlistEntry.source_report_id == r.id))
        if entry is not None:
            entry.status = WatchStatus.ACTIVE if body.confirm_watchlist else WatchStatus.REMOVED
            entry.notes = (entry.notes or "") + (" | ownership verified" if body.confirm_watchlist
                                                 else " | rejected after ownership check")
            entry.added_by = entry.added_by or user.id
    notify(db, {r.citizen_id}, kind="report_status", title=f"Report {r.reference}: {body.status.value.replace('_', ' ')}",
           body="The status of your report has changed.", ref_type="report", ref_id=r.id)
    audit.record(db, "report.reviewed", actor=user, resource_type="report", resource_id=r.id,
                 details={"status": body.status.value, "confirm_watchlist": body.confirm_watchlist}, request=request)
    db.commit()
    return report_out(db, r)


@router.get("/complaints", summary="Citizen complaints queue")
def list_complaints(
    status_: ReportStatus | None = Query(None, alias="status"), category: ComplaintCategory | None = None,
    page: int = 1, page_size: int = Query(25, le=200), user: User = Depends(require_admin),
    db: Session = Depends(get_db),
):
    stmt = select(Complaint).order_by(Complaint.created_at.desc())
    scope = zone_scope(user)
    if scope is not None:
        stmt = stmt.where(Complaint.zone_id == scope)
    if status_:
        stmt = stmt.where(Complaint.status == status_)
    if category:
        stmt = stmt.where(Complaint.category == category)
    return paginate(db, stmt, page, page_size,
                    lambda c: {**complaint_out(db, c), "citizen_name": _citizen_name(db, c.citizen_id),
                               "audio_url": f"/media/{c.audio_path}" if c.audio_path else None})


@router.post("/complaints/{complaint_id}", response_model=ComplaintOut, summary="Update complaint status")
def review_complaint(complaint_id: uuid.UUID, body: ComplaintReview, request: Request,
                     user: User = Depends(require_admin), db: Session = Depends(get_db)):
    c = db.get(Complaint, complaint_id)
    if c is None:
        raise HTTPException(status.HTTP_404_NOT_FOUND, "Complaint not found")
    ensure_zone_access(user, c.zone_id)
    c.status = body.status
    if body.admin_notes is not None:
        c.admin_notes = body.admin_notes
    notify(db, {c.citizen_id}, kind="complaint_status",
           title=f"Complaint {c.reference}: {body.status.value.replace('_', ' ')}",
           body="The status of your complaint has changed.", ref_type="complaint", ref_id=c.id)
    audit.record(db, "complaint.reviewed", actor=user, resource_type="complaint", resource_id=c.id,
                 details={"status": body.status.value}, request=request)
    db.commit()
    return complaint_out(db, c)


@router.get("/vehicles", response_model=list[CitizenVehicleOut], summary="Citizen vehicles awaiting verification")
def pending_vehicles(user: User = Depends(require_manager), db: Session = Depends(get_db)):
    rows = db.scalars(select(CitizenVehicle).where(CitizenVehicle.verification == VehicleVerification.PENDING)
                      .order_by(CitizenVehicle.created_at)).all()
    return [CitizenVehicleOut.model_validate(v).model_copy(update={"plate_display": display_plate(v.plate)})
            for v in rows]


@router.post("/vehicles/{vehicle_id}", response_model=CitizenVehicleOut, summary="Verify or reject ownership")
def verify_vehicle(vehicle_id: uuid.UUID, approve: bool, request: Request, user: User = Depends(require_manager),
                   db: Session = Depends(get_db)):
    v = db.get(CitizenVehicle, vehicle_id)
    if v is None:
        raise HTTPException(status.HTTP_404_NOT_FOUND, "Vehicle not found")
    v.verification = VehicleVerification.VERIFIED if approve else VehicleVerification.REJECTED
    notify(db, {v.owner_id}, kind="vehicle_verification",
           title=f"Vehicle {display_plate(v.plate)} {'verified' if approve else 'rejected'}",
           body="Monitoring is now active." if approve else "The ownership document could not be verified.",
           ref_type="citizen_vehicle", ref_id=v.id)
    audit.record(db, "citizen_vehicle.verified" if approve else "citizen_vehicle.rejected", actor=user,
                 resource_type="citizen_vehicle", resource_id=v.id, request=request)
    db.commit()
    return CitizenVehicleOut.model_validate(v).model_copy(update={"plate_display": display_plate(v.plate)})


@router.get("/advisories", response_model=list[AdvisoryOut])
def list_advisories(user: User = Depends(require_admin), db: Session = Depends(get_db)):
    return db.scalars(select(Advisory).order_by(Advisory.created_at.desc())).all()


@router.post("/advisories", response_model=AdvisoryOut, status_code=201, summary="Publish a public advisory")
def create_advisory(body: AdvisoryIn, request: Request, user: User = Depends(require_manager),
                    db: Session = Depends(get_db)):
    a = Advisory(**body.model_dump(), created_by=user.id)
    db.add(a)
    db.flush()
    audit.record(db, "advisory.created", actor=user, resource_type="advisory", resource_id=a.id, request=request)
    db.commit()
    return a


@router.patch("/advisories/{advisory_id}", response_model=AdvisoryOut)
def toggle_advisory(advisory_id: uuid.UUID, active: bool, request: Request, user: User = Depends(require_manager),
                    db: Session = Depends(get_db)):
    a = db.get(Advisory, advisory_id)
    if a is None:
        raise HTTPException(status.HTTP_404_NOT_FOUND, "Advisory not found")
    a.active = active
    audit.record(db, "advisory.updated", actor=user, resource_type="advisory", resource_id=a.id,
                 details={"active": active}, request=request)
    db.commit()
    return a
