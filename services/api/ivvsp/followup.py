"""What happens to a citizen's report or complaint after it arrives: a deadline, and what the cameras saw.

The deadline is a promise to the citizen. When it passes, senior staff are told and the citizen sees that it is late.
"""
from __future__ import annotations

import re
from datetime import datetime, timedelta, timezone
from statistics import median

from sqlalchemy import func, or_, select
from sqlalchemy.orm import Session

from . import audit, incidents
from .common import display_plate, make_reference
from .logic import LOCAL_TZ, alert_dict, detection_dict, notify, senior_staff, zone_managers
from .models import (Alert, AlertType, CitizenUpdate, Complaint, ComplaintCategory, Detection, Incident, IncidentKind, Report,
                     ReportStatus, ReportType, User)
from .progress import DONE, add_step

# Hours until staff must have dealt with it. Papers for a stolen plate come first: the cameras wait for that check.
DUE_HOURS = {
    ReportType.STOLEN_PLATE: 12, ReportType.LOST_PLATE: 24, ReportType.SUSPICIOUS_VEHICLE: 24,
    ComplaintCategory.ILLEGAL_PARKING: 24, ComplaintCategory.ROAD_HAZARD: 24, ComplaintCategory.RECKLESS_DRIVING: 48,
    ComplaintCategory.SIGNAL_VIOLATION: 48, ComplaintCategory.OTHER: 72,
}
REOPEN_WITHIN = timedelta(days=14)
REOPENED_HOURS = 24
NEAR_M = 300
MARGIN = timedelta(minutes=15)             # added to the margin that the citizen gave
PLATE_MARGIN = timedelta(hours=6)          # a named plate is worth a wider look, at any camera
DRIVING = (AlertType.ACCIDENT, AlertType.ANOMALY, AlertType.SPEED)


def _kind(item: Report | Complaint) -> str:
    return "report" if isinstance(item, Report) else "complaint"


def moment(item: Report | Complaint) -> tuple[datetime, timedelta]:
    """When it happened, and how far off that can be. Without an answer from the citizen: when they sent it."""
    return item.occurred_at or item.created_at, timedelta(minutes=item.time_margin_min or 0) + MARGIN


def begin(item: Report | Complaint, occurred_at: datetime | None, margin_min: int | None) -> None:
    now = datetime.now(timezone.utc)
    if occurred_at is not None:
        occurred_at = occurred_at if occurred_at.tzinfo else occurred_at.replace(tzinfo=timezone.utc)
        item.occurred_at, item.time_margin_min = min(occurred_at, now), margin_min
    item.due_at = now + timedelta(hours=DUE_HOURS[item.report_type if isinstance(item, Report) else item.category])


# --------------------------------------------------------------------------- what the cameras saw
def _plate_seen(db: Session, item: Report | Complaint, scope) -> list[Detection]:
    if not item.plate:
        return []
    at, margin = moment(item)
    stmt = select(Detection).where(Detection.plate == item.plate,
                                   Detection.detected_at.between(at - margin - PLATE_MARGIN, at + margin + PLATE_MARGIN))
    if scope is not None:
        stmt = stmt.where(Detection.zone_id.in_(scope))
    rows = db.scalars(stmt.order_by(Detection.detected_at.desc()).limit(200)).all()
    return sorted(rows, key=lambda d: abs(d.detected_at - at))[:5]


def sighting_note(db: Session, item: Report | Complaint) -> str:
    """One sentence for the message to staff, when a camera saw the plate that the citizen named."""
    seen = _plate_seen(db, item, None)
    return (f" {display_plate(item.plate)} was seen at {seen[0].camera.name} on "
            f"{seen[0].detected_at.astimezone(LOCAL_TZ):%d %b at %H:%M}.") if seen else ""


def cameras(db: Session, item: Report | Complaint, scope) -> dict:
    at, margin = moment(item)
    out = {"occurred_at": at, "time_given": item.occurred_at is not None, "margin_min": int(margin.total_seconds() // 60),
           "located": item.lat is not None, "cameras": [], "vehicles": [], "vehicles_found": 0, "events": [],
           "plate_seen": [detection_dict(d) for d in _plate_seen(db, item, scope)]}
    if item.lat is None:
        return out
    told = re.search(r"Vehicle: (.+)", item.description or "")          # the app's field for what it looked like
    place = Incident(kind=IncidentKind.OTHER, occurred_at=at, lat=item.lat, lng=item.lng, zone_id=item.zone_id, description="")
    found = incidents.search(db, place, radius_m=NEAR_M, before=margin, after=margin, looks=told[1] if told else None, scope=scope)
    vehicles = sorted(found["vehicles"], key=lambda v: not (item.plate and v["plate"] == item.plate))      # stable
    events = db.scalars(select(Alert).join(Detection, Detection.id == Alert.detection_id, isouter=True).where(
        Alert.alert_type.in_(DRIVING), Alert.created_at.between(at - margin, at + margin),
        or_(Detection.camera_id.in_([c["id"] for c in found["cameras"]]),
            Alert.details["camera_id"].astext.in_([str(c["id"]) for c in found["cameras"]]),
            Alert.details["camera"].astext.in_([c["name"] for c in found["cameras"]])))
        .order_by(Alert.created_at).limit(10)).all()
    return {**out, "cameras": found["cameras"], "vehicles": vehicles[:10], "vehicles_found": found["vehicles_found"],
            "events": [alert_dict(a) for a in events]}


def make_incident(db: Session, item: Report | Complaint, actor: User) -> Incident:
    """An incident at the same place and time, for the full vehicle search and a case."""
    at, _ = moment(item)
    same = db.scalar(select(Incident).where(Incident.description.startswith(f"{item.reference}: ")))
    if same is not None:
        return same
    i = Incident(reference=make_reference("INC"), kind=IncidentKind.OTHER, occurred_at=at, lat=item.lat, lng=item.lng, address=item.address,
                 description=f"{item.reference}: {item.description}", zone_id=item.zone_id, created_by=actor.id)
    db.add(i)
    db.flush()
    audit.record(db, "incident.created", actor=actor, resource_type="incident", resource_id=i.id,
                 details={"reference": i.reference, _kind(item): item.reference})
    return i


# --------------------------------------------------------------------------- the deadline
def mark_late(db: Session, now: datetime | None = None) -> int:
    now, n = now or datetime.now(timezone.utc), 0
    for model in (Report, Complaint):
        for item in db.scalars(select(model).where(model.status.not_in(DONE), model.late_at.is_(None), model.due_at < now)
                               .limit(200).with_for_update(skip_locked=True)).all():
            item.late_at = now
            notify(db, senior_staff(db, item.zone_id) | zone_managers(db, item.zone_id), kind=f"{_kind(item)}_late",
                   title=f"Late: {_kind(item)} {item.reference} is still open", body=item.description[:140],
                   ref_type=_kind(item), ref_id=item.id)
            add_step(db, item, "late")
            audit.record(db, f"{_kind(item)}.late", resource_type=_kind(item), resource_id=item.id, actor_role="system")
            n += 1
    if n:
        db.commit()
    return n


def can_reopen(item: Report | Complaint) -> bool:
    return (item.status in DONE and item.reopened_at is None
            and datetime.now(timezone.utc) - item.updated_at < REOPEN_WITHIN)


def reopen(db: Session, item: Report | Complaint, citizen: User, message: str) -> None:
    """The citizen says that it is not solved. Once per report, and senior staff hear of it."""
    now = datetime.now(timezone.utc)
    item.status, item.reopened_at, item.late_at = ReportStatus.UNDER_REVIEW, now, None
    item.due_at = now + timedelta(hours=REOPENED_HOURS)
    db.add(CitizenUpdate(report_id=item.id if isinstance(item, Report) else None,
                         complaint_id=None if isinstance(item, Report) else item.id, step="reopened", message=message))
    notify(db, senior_staff(db, item.zone_id) | zone_managers(db, item.zone_id), kind=f"{_kind(item)}_reopened",
           title=f"Not solved: the citizen reopened {item.reference}", body=message[:300], ref_type=_kind(item), ref_id=item.id)
    audit.record(db, f"citizen.{_kind(item)}_reopened", actor=citizen, resource_type=_kind(item), resource_id=item.id)


def figures(db: Session, scope, days: int = 30, now: datetime | None = None) -> dict:
    """How well the promise was kept: of those answered in the last days, how many in time, and how fast."""
    now = now or datetime.now(timezone.utc)
    open_, late, hours, in_time = 0, 0, [], 0
    for model, column in ((Report, CitizenUpdate.report_id), (Complaint, CitizenUpdate.complaint_id)):
        inside = [model.zone_id.in_(scope)] if scope is not None else []
        open_ += db.scalar(select(func.count()).select_from(model).where(model.status.not_in(DONE), *inside)) or 0
        late += db.scalar(select(func.count()).select_from(model).where(model.status.not_in(DONE), model.due_at < now, *inside)) or 0
        first = (select(column.label("item"), func.min(CitizenUpdate.created_at).label("at"))
                 .where(CitizenUpdate.step.in_(("resolved", "dismissed"))).group_by(column).subquery())
        about = model.report_type if model is Report else model.category
        # Against the first promise: a citizen who opens it again gets a new deadline, which must not hide a late answer
        for created, kind, at in db.execute(select(model.created_at, about, first.c.at).join(first, first.c.item == model.id).where(
                first.c.at > now - timedelta(days=days), model.due_at.is_not(None), *inside)):
            hours.append((at - created).total_seconds() / 3600)
            in_time += hours[-1] <= DUE_HOURS[kind]
    return {"open": open_, "late": late, "answered": len(hours), "answered_in_time": in_time,
            "median_hours": round(median(hours), 1) if hours else None, "days": days}
