"""Citizen mobile-app endpoints: FR-10, FR-11, FR-12, FR-13, FR-14, FR-15."""
from __future__ import annotations

import uuid
from datetime import date, datetime, timedelta, timezone

from fastapi import APIRouter, Depends, File, Form, HTTPException, Query, Request, UploadFile, status
from fastapi.concurrency import run_in_threadpool
from sqlalchemy import func, select
from sqlalchemy.orm import Session

from .. import audit, outbox, protection, voice
from ..common import display_plate, make_reference, validate_plate, zone_for_point
from ..db import DB
from ..deps import require_citizen
from ..logic import (
    ALLOWED_UPLOADS,
    active_watch_entry,
    media_root,
    notify,
    raise_alert,
    store_upload,
    zone_managers,
)
from ..models import (
    Advisory,
    Alert,
    AlertType,
    CitizenVehicle,
    Complaint,
    ComplaintCategory,
    Detection,
    Evidence,
    RegistrationStatus,
    RegistryVehicle,
    Report,
    ReportType,
    Severity,
    User,
    VehicleVerification,
    WatchlistEntry,
    WatchReason,
    WatchStatus,
    Zone,
)
from ..followup import begin, can_reopen, sighting_note
from ..progress import DONE, timeline
from ..schemas import (
    AdvisoryOut,
    CitizenVehicleOut,
    CitizenVehicleUpdate,
    ComplaintOut,
    Message,
    ReportOut,
    StolenIn,
    TranscriptionOut,
    VehicleSighting,
    VehicleStatusOut,
    ZoneSafetySummary,
)
from .cases import evidence_out

router = APIRouter(prefix="/api/v1/citizen", tags=["Citizen"])

MEDIA_TYPES = {"image/jpeg", "image/png", "image/webp", "image/heic", "video/mp4", "video/quicktime"}   # iPhones: HEIC, .mov
AUDIO_TYPES = {m for m in ALLOWED_UPLOADS if m.startswith("audio/")}
DOC_TYPES = {"image/jpeg", "image/png", "application/pdf"}
MAX_FILES = 5


def report_out(db: Session, r: Report) -> dict:
    data = ReportOut.model_validate(r).model_dump()
    data["media"] = [evidence_out(e) for e in db.scalars(select(Evidence).where(Evidence.report_id == r.id))]
    data["timeline"] = timeline(db, r)
    data.update(late=r.late_at is not None and r.status not in DONE, can_reopen=can_reopen(r))
    return data


def complaint_out(db: Session, c: Complaint) -> dict:
    data = ComplaintOut.model_validate(c).model_dump()
    data["has_audio"] = bool(c.audio_path)
    data["media"] = [evidence_out(e) for e in db.scalars(select(Evidence).where(Evidence.complaint_id == c.id))]
    data["timeline"] = timeline(db, c)
    data.update(late=c.late_at is not None and c.status not in DONE, can_reopen=can_reopen(c))
    return data


def _cross_reference(db: Session, plate: str | None) -> dict:
    if not plate:
        return {"plate_provided": False}
    since = datetime.now(timezone.utc) - timedelta(days=30)
    n = db.scalar(select(func.count()).select_from(Detection).where(Detection.plate == plate,
                                                                     Detection.detected_at >= since)) or 0
    last = db.scalars(select(Detection).where(Detection.plate == plate).order_by(Detection.detected_at.desc())).first()
    entry = active_watch_entry(db, plate)
    reg = db.scalar(select(RegistryVehicle).where(RegistryVehicle.plate == plate))
    return {
        "plate_provided": True,
        "on_watchlist": entry is not None,
        "watchlist_reason": entry.reason.value if entry else None,
        "detections_last_30_days": n,
        "last_seen_at": last.detected_at.isoformat() if last else None,
        "last_seen_zone": last.zone.name if last else None,
        "registry_status": reg.status.value if reg else "unregistered",
        "registry_vehicle": {"make": reg.make, "model": reg.model, "color": reg.color} if reg else None,
    }


# ------------------------------------------------------------------ FR-10 vehicle status
@router.get("/vehicle-status/{plate}", response_model=VehicleStatusOut,
            summary="Public-safe registration status of a plate")
def vehicle_status(plate: str, request: Request, user: User = Depends(require_citizen),
                   db: Session = DB):
    p = validate_plate(plate)
    reg = db.scalar(select(RegistryVehicle).where(RegistryVehicle.plate == p))
    entry = active_watch_entry(db, p)
    if entry is not None and entry.reason in (WatchReason.STOLEN, WatchReason.LOST_PLATE):
        reg_status, flag, ind = RegistrationStatus.REPORTED_STOLEN.value, "suspicious", "red"
        msg = "This plate has been reported lost or stolen. Do not approach; report sightings in the app."
    elif reg is None:
        reg_status, flag, ind = RegistrationStatus.UNREGISTERED.value, "suspicious" if entry else "clear", "amber"
        msg = "No registration record was found for this plate."
    elif reg.status == RegistrationStatus.REPORTED_STOLEN:
        reg_status, flag, ind = reg.status.value, "suspicious", "red"
        msg = "This vehicle is recorded as stolen."
    elif entry is not None:
        reg_status, flag, ind = reg.status.value, "suspicious", "amber"
        msg = "This vehicle is registered but is flagged. Report any concerns through the app."
    else:
        reg_status, flag, ind = reg.status.value, "clear", "green"
        msg = "This vehicle is registered and has no public flags."
    audit.record(db, "citizen.vehicle_status_checked", actor=user, resource_type="plate", resource_id=p,
                 details={"result": reg_status, "indicator": ind}, request=request)
    db.commit()
    # Only public-safe fields: no owner name, CNIC or law-enforcement detail is returned.
    return VehicleStatusOut(plate=p, plate_display=display_plate(p), registration_status=reg_status,
                            public_flag=flag, indicator=ind, make=reg.make if reg else None,
                            model=reg.model if reg else None, color=reg.color if reg else None,
                            year=reg.year if reg else None, last_verified_at=reg.last_verified_at if reg else None,
                            message=msg)


# ------------------------------------------------------------------ FR-12 / FR-13 reports
@router.post("/reports", response_model=ReportOut, status_code=201,
             summary="Report a suspicious vehicle or a lost/stolen plate (multipart, with evidence)")
async def create_report(
    request: Request,
    report_type: ReportType = Form(...),
    description: str = Form(..., min_length=5),
    plate: str | None = Form(None),
    lat: float | None = Form(None),
    lng: float | None = Form(None),
    address: str | None = Form(None),
    incident_date: date | None = Form(None),
    occurred_at: datetime | None = Form(None, description="When the citizen saw it"),
    time_margin_min: int | None = Form(None, ge=0, le=720, description="How far off that time can be"),
    files: list[UploadFile] = File(default_factory=list),
    user: User = Depends(require_citizen),
    db: Session = DB,
):
    files = [f for f in files if f.filename]
    if len(files) > MAX_FILES:
        raise HTTPException(status.HTTP_422_UNPROCESSABLE_CONTENT, f"At most {MAX_FILES} files")
    if report_type in (ReportType.LOST_PLATE, ReportType.STOLEN_PLATE):
        if not plate:
            raise HTTPException(status.HTTP_422_UNPROCESSABLE_CONTENT, "Plate number is required")
        if not files:
            raise HTTPException(status.HTTP_422_UNPROCESSABLE_CONTENT,
                                "Upload the vehicle registration document as proof of ownership")
    elif lat is None or lng is None:
        raise HTTPException(status.HTTP_422_UNPROCESSABLE_CONTENT, "Location (lat, lng) is required")
    p = validate_plate(plate) if plate else None
    zone_id = zone_for_point(db, lat, lng)
    r = Report(reference=make_reference("RPT"), report_type=report_type, citizen_id=user.id, plate=p,
               description=description.strip(), lat=lat, lng=lng, address=address, incident_date=incident_date,
               zone_id=zone_id, cross_reference=_cross_reference(db, p))
    begin(r, occurred_at, time_margin_min)
    db.add(r)
    db.flush()
    allowed = DOC_TYPES if report_type != ReportType.SUSPICIOUS_VEHICLE else MEDIA_TYPES
    for f in files:
        await store_upload(db, f, uploaded_by=user, kind="reports", report_id=r.id, allowed=allowed)

    managers = zone_managers(db, zone_id)
    if report_type in (ReportType.LOST_PLATE, ReportType.STOLEN_PLATE):
        # FR-13: staff check ownership before the plate goes on the live watchlist, otherwise anyone could have
        # any car stopped. Until then a sighting raises only a low-severity alert.
        if active_watch_entry(db, p) is None:
            w = WatchlistEntry(plate=p, reason=WatchReason.STOLEN if report_type == ReportType.STOLEN_PLATE
                               else WatchReason.LOST_PLATE, status=WatchStatus.PENDING_VERIFICATION,
                               notes=f"From citizen report {r.reference} (waiting for ownership check)",
                               source_report_id=r.id)
            db.add(w)
            db.flush()
            audit.record(db, "watchlist.pending_added", actor=user, resource_type="watchlist", resource_id=w.id,
                         details={"plate": p, "report": r.reference})
        notify(db, managers, kind="report_verification",
               title=f"Verify ownership: {report_type.value.replace('_', ' ')} {display_plate(p)}",
               body=f"Report {r.reference} by {user.name}", ref_type="report", ref_id=r.id)
    else:
        xref = r.cross_reference or {}
        sev = Severity.HIGH if xref.get("on_watchlist") else Severity.LOW
        raise_alert(db, alert_type=AlertType.SUSPICIOUS_REPORT, severity=sev,
                    title=f"Citizen report: suspicious vehicle {display_plate(p) or '(no plate)'}",
                    zone_id=zone_id, plate=p, report_id=r.id,
                    details={"reference": r.reference, "address": address, "cross_reference": xref})
    audit.record(db, "citizen.report_submitted", actor=user, resource_type="report", resource_id=r.id,
                 details={"type": report_type.value, "plate": p, "files": len(files)}, request=request)
    notify(db, {user.id}, kind="report_received", title=f"Report {r.reference} received",
           body="Thank you. Your report has been routed to the responsible authority.", ref_type="report", ref_id=r.id)
    db.commit()
    return report_out(db, r)


@router.get("/reports", response_model=list[ReportOut], summary="My reports and their status")
def my_reports(user: User = Depends(require_citizen), db: Session = DB):
    rows = db.scalars(select(Report).where(Report.citizen_id == user.id).order_by(Report.created_at.desc())).all()
    out = []
    for r in rows:
        d = report_out(db, r)
        d["cross_reference"] = None        # internal cross-reference is not exposed to citizens
        d["admin_notes"] = None
        out.append(d)
    return out


@router.get("/reports/{report_id}", response_model=ReportOut)
def my_report(report_id: uuid.UUID, user: User = Depends(require_citizen), db: Session = DB):
    r = db.get(Report, report_id)
    if r is None or r.citizen_id != user.id:
        raise HTTPException(status.HTTP_404_NOT_FOUND, "Report not found")
    d = report_out(db, r)
    d["cross_reference"], d["admin_notes"] = None, None
    return d


# ------------------------------------------------------------------ FR-15 complaints + voice
@router.post("/transcribe", response_model=TranscriptionOut,
             summary="Transcribe a voice narration (Urdu/English) and suggest a category")
async def transcribe(audio: UploadFile = File(...), user: User = Depends(require_citizen)):
    if not voice.available():
        raise HTTPException(status.HTTP_503_SERVICE_UNAVAILABLE, "Speech recognition is not installed on the server")
    mime = (audio.content_type or "").split(";")[0].lower()
    if mime not in AUDIO_TYPES:
        raise HTTPException(status.HTTP_415_UNSUPPORTED_MEDIA_TYPE, f"Unsupported audio type '{mime}'")
    data = await audio.read()
    if not data or len(data) > 20 * 1024 * 1024:
        raise HTTPException(status.HTTP_422_UNPROCESSABLE_CONTENT, "Audio must be between 1 byte and 20 MB")
    tmp = media_root() / "tmp"
    tmp.mkdir(parents=True, exist_ok=True)
    path = tmp / f"{uuid.uuid4().hex}{ALLOWED_UPLOADS[mime]}"
    path.write_bytes(data)
    try:
        return await run_in_threadpool(voice.transcribe, path)
    finally:
        path.unlink(missing_ok=True)


@router.post("/complaints", response_model=ComplaintOut, status_code=201,
             summary="Submit a traffic complaint (text and/or voice, optional photos)")
async def create_complaint(
    request: Request,
    category: ComplaintCategory = Form(...),
    description: str | None = Form(None),
    plate: str | None = Form(None),
    lat: float | None = Form(None),
    lng: float | None = Form(None),
    address: str | None = Form(None),
    occurred_at: datetime | None = Form(None, description="When it happened"),
    time_margin_min: int | None = Form(None, ge=0, le=720, description="How far off that time can be"),
    audio: UploadFile | None = File(None),
    files: list[UploadFile] = File(default_factory=list),
    user: User = Depends(require_citizen),
    db: Session = DB,
):
    files = [f for f in files if f.filename]
    if len(files) > MAX_FILES:
        raise HTTPException(status.HTTP_422_UNPROCESSABLE_CONTENT, f"At most {MAX_FILES} files")
    has_audio = audio is not None and bool(audio.filename)
    if not (description and description.strip()) and not has_audio:
        raise HTTPException(status.HTTP_422_UNPROCESSABLE_CONTENT, "Provide a description or a voice recording")
    if lat is None and not address:
        raise HTTPException(status.HTTP_422_UNPROCESSABLE_CONTENT, "Provide a GPS location or an address")
    p = validate_plate(plate) if plate else None
    c = Complaint(reference=make_reference("CMP"), citizen_id=user.id, category=category, plate=p,
                  description=(description or "").strip(), lat=lat, lng=lng, address=address,
                  zone_id=zone_for_point(db, lat, lng))
    begin(c, occurred_at, time_margin_min)
    db.add(c)
    db.flush()
    if has_audio:
        ev = await store_upload(db, audio, uploaded_by=user, kind="voice", complaint_id=c.id, allowed=AUDIO_TYPES,
                                description="Voice narration")
        c.audio_path = ev.file_path
        if voice.available():
            try:
                result = await run_in_threadpool(voice.transcribe, media_root() / ev.file_path)
                c.transcript, c.transcript_language = result["text"], result["language"]
                if not c.description:
                    c.description = result["text"]
            except Exception as exc:  # transcription failure must not lose the complaint
                c.transcript = None
                audit.record(db, "voice.transcription_failed", actor=user, resource_type="complaint",
                             resource_id=c.id, details={"error": str(exc)[:200]})
        if not c.description:
            c.description = "(voice complaint - transcript pending)"
    for f in files:
        await store_upload(db, f, uploaded_by=user, kind="complaints", complaint_id=c.id, allowed=MEDIA_TYPES)
    notify(db, zone_managers(db, c.zone_id), kind="complaint", title=f"New complaint: {category.value.replace('_', ' ')}",
           body=c.description[:140] + sighting_note(db, c), ref_type="complaint", ref_id=c.id)
    notify(db, {user.id}, kind="complaint_received", title=f"Complaint {c.reference} received",
           body="Your complaint has been routed to the traffic authority.", ref_type="complaint", ref_id=c.id)
    # Without the citizen's name or contact details: the receiver asks us if it needs them
    outbox.emit(db, "complaint.created", {
        "reference": c.reference, "category": category, "plate": p, "description": c.description, "lat": lat, "lng": lng,
        "address": address, "zone_id": c.zone_id, "created_at": c.created_at}, zone_id=c.zone_id)
    audit.record(db, "citizen.complaint_submitted", actor=user, resource_type="complaint", resource_id=c.id,
                 details={"category": category.value, "voice": has_audio}, request=request)
    db.commit()
    return complaint_out(db, c)


@router.get("/complaints", response_model=list[ComplaintOut], summary="My complaints and their status")
def my_complaints(user: User = Depends(require_citizen), db: Session = DB):
    rows = db.scalars(select(Complaint).where(Complaint.citizen_id == user.id).order_by(Complaint.created_at.desc()))
    out = []
    for c in rows:
        d = complaint_out(db, c)
        d["admin_notes"] = None
        out.append(d)
    return out


# ------------------------------------------------------------------ FR-14 my vehicles
def vehicle_out(db: Session, v: CitizenVehicle) -> CitizenVehicleOut:
    return CitizenVehicleOut.model_validate({**{k: getattr(v, k) for k in CitizenVehicleOut.model_fields if hasattr(v, k)},
                                             "plate_display": display_plate(v.plate), **protection.state(db, v)})


@router.get("/vehicles", response_model=list[CitizenVehicleOut], summary="My registered vehicles")
def my_vehicles(user: User = Depends(require_citizen), db: Session = DB):
    rows = db.scalars(select(CitizenVehicle).where(CitizenVehicle.owner_id == user.id)
                      .order_by(CitizenVehicle.created_at)).all()
    return [vehicle_out(db, v) for v in rows]


@router.post("/vehicles", response_model=CitizenVehicleOut, status_code=201,
             summary="Register my vehicle for monitoring (with registration document)")
async def add_vehicle(
    request: Request,
    plate: str = Form(...), make: str | None = Form(None, max_length=50), model: str | None = Form(None, max_length=50),
    color: str | None = Form(None, max_length=30), year: int = Form(..., ge=1950, le=2100),
    notify_pref: str = Form("push"), document: UploadFile = File(...),
    user: User = Depends(require_citizen), db: Session = DB,
):
    p = validate_plate(plate)
    if db.scalar(select(CitizenVehicle.id).where(CitizenVehicle.owner_id == user.id, CitizenVehicle.plate == p)):
        raise HTTPException(status.HTTP_409_CONFLICT, "You have already registered this vehicle")
    other = db.scalar(select(CitizenVehicle.id).where(CitizenVehicle.plate == p,
                                                      CitizenVehicle.verification == VehicleVerification.VERIFIED))
    if other:
        raise HTTPException(status.HTTP_409_CONFLICT, "This vehicle is already verified under another account")
    ev = await store_upload(db, document, uploaded_by=user, kind="vehicle_docs", allowed=DOC_TYPES,
                            description=f"Registration document for {p}")
    # Ownership check against the (simulated) registry: auto-verify when the citizen's CNIC matches.
    reg = db.scalar(select(RegistryVehicle).where(RegistryVehicle.plate == p))
    verified = reg is not None and user.cnic_index is not None and reg.owner_cnic_index == user.cnic_index
    # Make, model and colour are optional for the citizen: fill gaps from the registry record when there is one.
    def pick(given: str | None, known: str | None) -> str:
        return (given or "").strip() or (known or "") or "Not given"
    v = CitizenVehicle(owner_id=user.id, plate=p, make=pick(make, reg.make if reg else None),
                       model=pick(model, reg.model if reg else None), color=pick(color, reg.color if reg else None),
                       year=year,
                       notify_pref=notify_pref if notify_pref in ("push", "sms", "both") else "push",
                       document_path=ev.file_path,
                       verification=VehicleVerification.VERIFIED if verified else VehicleVerification.PENDING)
    db.add(v)
    db.flush()
    audit.record(db, "citizen.vehicle_registered", actor=user, resource_type="citizen_vehicle", resource_id=v.id,
                 details={"plate": p, "auto_verified": verified}, request=request)
    db.commit()
    return vehicle_out(db, v)


def _own_vehicle(db: Session, vehicle_id: uuid.UUID, user: User) -> CitizenVehicle:
    v = db.scalar(select(CitizenVehicle).where(CitizenVehicle.id == vehicle_id).with_for_update())
    if v is None or v.owner_id != user.id:
        raise HTTPException(status.HTTP_404_NOT_FOUND, "Vehicle not found")
    return v


def _verified(v: CitizenVehicle) -> None:
    if v.verification != VehicleVerification.VERIFIED:
        raise HTTPException(status.HTTP_403_FORBIDDEN, "This is available once ownership is verified")


@router.patch("/vehicles/{vehicle_id}", response_model=CitizenVehicleOut,
              summary="Change messages, lock or unlock the parked vehicle, or set the nightly lock")
def update_vehicle(vehicle_id: uuid.UUID, body: CitizenVehicleUpdate, user: User = Depends(require_citizen),
                   db: Session = DB):
    v = _own_vehicle(db, vehicle_id, user)
    changes = body.model_dump(exclude_unset=True)
    locked = changes.pop("locked", None)
    if locked or changes.get("night_lock_from"):
        _verified(v)
    for k, val in changes.items():
        setattr(v, k, val)
    if locked is not None:
        protection.set_lock(db, v, locked, user)
    db.commit()
    return vehicle_out(db, v)


@router.post("/vehicles/{vehicle_id}/stolen", response_model=CitizenVehicleOut,
             summary="My verified vehicle was stolen: every camera looks for it from now on")
def vehicle_stolen(vehicle_id: uuid.UUID, body: StolenIn, user: User = Depends(require_citizen), db: Session = DB):
    v = _own_vehicle(db, vehicle_id, user)
    _verified(v)
    if protection.theft_entry(db, v) is not None:
        raise HTTPException(status.HTTP_409_CONFLICT, "You have already reported this vehicle stolen")
    protection.report_stolen(db, v, user, body.note)
    db.commit()
    return vehicle_out(db, v)


@router.post("/vehicles/{vehicle_id}/found", response_model=CitizenVehicleOut, summary="I have my stolen vehicle back")
def vehicle_found(vehicle_id: uuid.UUID, user: User = Depends(require_citizen), db: Session = DB):
    v = _own_vehicle(db, vehicle_id, user)
    entry = protection.theft_entry(db, v)
    if entry is None:
        raise HTTPException(status.HTTP_409_CONFLICT, "This vehicle is not reported stolen")
    protection.report_found(db, v, entry, user)
    db.commit()
    return vehicle_out(db, v)


@router.delete("/vehicles/{vehicle_id}", response_model=Message)
def delete_vehicle(vehicle_id: uuid.UUID, user: User = Depends(require_citizen), db: Session = DB):
    v = db.get(CitizenVehicle, vehicle_id)
    if v is None or v.owner_id != user.id:
        raise HTTPException(status.HTTP_404_NOT_FOUND, "Vehicle not found")
    db.delete(v)
    audit.record(db, "citizen.vehicle_removed", actor=user, resource_type="citizen_vehicle", resource_id=vehicle_id)
    db.commit()
    return Message(detail="Vehicle removed")


@router.get("/vehicles/{vehicle_id}/sightings", response_model=list[VehicleSighting],
            summary="Where my verified vehicle was detected")
def vehicle_sightings(vehicle_id: uuid.UUID, days: int = Query(7, ge=1, le=90), user: User = Depends(require_citizen),
                      db: Session = DB):
    v = db.get(CitizenVehicle, vehicle_id)
    if v is None or v.owner_id != user.id:
        raise HTTPException(status.HTTP_404_NOT_FOUND, "Vehicle not found")
    if v.verification != VehicleVerification.VERIFIED:
        raise HTTPException(status.HTTP_403_FORBIDDEN, "Sightings are available once ownership is verified")
    since = datetime.now(timezone.utc) - timedelta(days=days)
    rows = db.scalars(select(Detection).where(Detection.plate == v.plate, Detection.detected_at >= since)
                      .order_by(Detection.detected_at.desc()).limit(200)).all()
    return [VehicleSighting(detected_at=r.detected_at, zone_name=r.zone.name, camera_name=r.camera.name) for r in rows]


# ------------------------------------------------------------------ FR-11 safety information
@router.get("/advisories", response_model=list[AdvisoryOut], summary="Active public traffic advisories")
def advisories(zone_id: uuid.UUID | None = None, user: User = Depends(require_citizen), db: Session = DB):
    stmt = select(Advisory).where(Advisory.active.is_(True)).order_by(Advisory.created_at.desc())
    if zone_id:
        stmt = stmt.where((Advisory.zone_id == zone_id) | (Advisory.zone_id.is_(None)))
    return db.scalars(stmt).all()


@router.get("/safety-summary", response_model=list[ZoneSafetySummary],
            summary="Anonymised incident counts per zone (no plates, no personal data)")
def safety_summary(city: str | None = None, user: User = Depends(require_citizen), db: Session = DB):
    now = datetime.now(timezone.utc)
    zones = db.scalars(select(Zone).where(Zone.city.ilike(city)) if city else select(Zone)).all()
    out = []
    for z in zones:
        n7 = db.scalar(select(func.count()).select_from(Alert).where(
            Alert.zone_id == z.id, Alert.created_at >= now - timedelta(days=7))) or 0
        n30 = db.scalar(select(func.count()).select_from(Alert).where(
            Alert.zone_id == z.id, Alert.created_at >= now - timedelta(days=30))) or 0
        level = "high" if n7 >= 20 else "moderate" if n7 >= 5 else "low"
        out.append(ZoneSafetySummary(zone_id=z.id, zone_name=z.name, city=z.city, incidents_last_7_days=n7,
                                     incidents_last_30_days=n30, level=level))
    return out


@router.get("/zones", summary="Zone names for filters (public fields only)")
def public_zones(user: User = Depends(require_citizen), db: Session = DB):
    return [{"id": z.id, "name": z.name, "city": z.city, "center_lat": z.center_lat, "center_lng": z.center_lng}
            for z in db.scalars(select(Zone).order_by(Zone.name))]
