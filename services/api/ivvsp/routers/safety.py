"""Accident response, repeat dangerous drivers and dangerous roads."""
from __future__ import annotations

import uuid
from datetime import datetime, timezone

from fastapi import APIRouter, Depends, HTTPException, Query, Request, status
from sqlalchemy import func, select
from sqlalchemy.orm import Session

from .. import audit
from ..common import display_plate, normalize_plate
from ..db import DB
from ..deps import can, ensure_zone_access, require, zone_scope
from ..logic import _json, alert_dict, notify
from ..models import Alert, AlertStatus, AlertType, AuditLog, CitizenVehicle, User, VehicleVerification
from ..realtime import hub
from ..safety import DRIVING, accident_view, drivers, roads
from ..schemas import AccidentResponse, DriverWarning

router = APIRouter(prefix="/api/v1/safety", tags=["Road safety"])


def _accident(db: Session, user: User, alert_id: uuid.UUID, *, lock: bool = False) -> Alert:
    a = db.get(Alert, alert_id, with_for_update={"of": Alert} if lock else None)
    if a is None or a.alert_type != AlertType.ACCIDENT:
        raise HTTPException(status.HTTP_404_NOT_FOUND, "Accident not found")
    ensure_zone_access(user, a.zone_id)
    return a


@router.get("/accidents/{alert_id}", summary="An accident, the vehicles in it, and where they went")
def get_accident(alert_id: uuid.UUID, user: User = Depends(require("alerts.view")), db: Session = DB):
    data = accident_view(db, _accident(db, user, alert_id), zone_scope(user))
    if not can(user, "vehicles.search"):                   # the same limit as the detection search
        data["witnesses"] = data["seen_after"] = data["leads"] = []
    return data


@router.post("/accidents/{alert_id}/response", summary="Record what was done: real or false, 1122 called, injured")
def respond(alert_id: uuid.UUID, body: AccidentResponse, request: Request, user: User = Depends(require("alerts.act")),
            db: Session = DB):
    a = _accident(db, user, alert_id, lock=True)
    now = datetime.now(timezone.utc)
    done = dict(a.details.get("response") or {})
    if body.called_1122 and not done.get("called_1122_at"):
        done.update(called_1122_at=now.isoformat(), called_1122_by=user.name)
    if body.injured is not None:
        done["injured"] = body.injured
    if body.note:
        done["note"] = body.note
    if body.outcome:
        if a.status == AlertStatus.CLOSED:
            raise HTTPException(status.HTTP_409_CONFLICT, "This accident is already closed")
        done.update(outcome=body.outcome, decided_by=user.name, decided_at=now.isoformat())
        if body.outcome == "false_alarm":
            a.status, a.resolved_at = AlertStatus.CLOSED, now
            a.admin_action = f"dismiss by {user.name}: not an accident"
        else:
            a.title = a.title.replace("Possible accident", "Accident", 1)
    if a.status in (AlertStatus.NEW, AlertStatus.ESCALATED):
        a.status = AlertStatus.ACKNOWLEDGED
        a.admin_action = f"acknowledge by {user.name}"
    a.details = {**a.details, "response": done}
    audit.record(db, "accident.response", actor=user, resource_type="alert", resource_id=a.id,
                 details=body.model_dump(exclude_none=True), request=request)
    db.commit()
    hub.publish("alert.updated", _json(alert_dict(a)), zone_id=a.zone_id)
    return accident_view(db, a, zone_scope(user))


@router.get("/drivers", summary="Vehicles with repeated dangerous driving")
def list_drivers(days: int = Query(90, ge=1, le=365), at_least: int = Query(2, ge=1, le=50),
                 user: User = Depends(require("vehicles.search")), db: Session = DB):
    rows = drivers(db, zone_scope(user), days, at_least)[:200]
    warned = dict(db.execute(select(AuditLog.resource_id, func.max(AuditLog.created_at)).where(
        AuditLog.action == "driver.warned", AuditLog.resource_id.in_([r["plate"] for r in rows]))
        .group_by(AuditLog.resource_id)).all())
    residents = set(db.scalars(select(CitizenVehicle.plate).where(
        CitizenVehicle.plate.in_([r["plate"] for r in rows]), CitizenVehicle.verification == VehicleVerification.VERIFIED)))
    return [{**r, "events": r["events"][:20], "last_warned_at": warned.get(r["plate"]), "is_resident": r["plate"] in residents}
            for r in rows]


@router.post("/drivers/{plate}/warning", summary="Send a safety warning to the resident who owns the vehicle")
def warn_driver(plate: str, body: DriverWarning, request: Request, user: User = Depends(require("reports.review")),
                db: Session = DB):
    p = normalize_plate(plate)
    record = drivers(db, zone_scope(user), 90, 1, plate=p)
    if not record or not record[0]["offences"]:
        raise HTTPException(status.HTTP_404_NOT_FOUND, "No dangerous driving is recorded for this plate in your zones")
    owners = set(db.scalars(select(CitizenVehicle.owner_id).where(
        CitizenVehicle.plate == p, CitizenVehicle.verification == VehicleVerification.VERIFIED)))
    if not owners:
        raise HTTPException(status.HTTP_409_CONFLICT, "No resident with a verified account owns this vehicle")
    kinds = ", ".join(f"{DRIVING[k].lower()} ({n})" for k, n in record[0]["kinds"].items())
    notify(db, owners, kind="driving_warning", title=f"Safety warning for {display_plate(p)}",
           body=body.message or f"Recorded in the last 90 days: {kinds}. Please drive carefully. This is a warning, not a fine.")
    audit.record(db, "driver.warned", actor=user, resource_type="vehicle", resource_id=p,
                 details={"offences": record[0]["offences"], "message": body.message}, request=request)
    db.commit()
    return {"sent_to": len(owners)}


@router.get("/roads", summary="Places with the most accidents and dangerous driving")
def dangerous_roads(days: int = Query(30, ge=1, le=365), user: User = Depends(require("alerts.view")), db: Session = DB):
    return roads(db, zone_scope(user), days)
