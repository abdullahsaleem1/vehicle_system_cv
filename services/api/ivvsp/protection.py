"""Stolen-vehicle protection: the parked lock, the owner's answer, and the one-tap theft report.

Only an owner whose papers were checked can lock a vehicle or report it stolen here. That check is why a theft report from
the app goes on the watchlist at once, while a report about any other plate waits for staff.
"""
from __future__ import annotations

from datetime import datetime, timedelta, timezone

from sqlalchemy import select
from sqlalchemy.orm import Session

from . import audit
from .common import display_plate, make_reference
from .followup import begin
from .logic import LOCAL_TZ, _json, alert_dict, alert_or_repeat, notify, raise_alert
from .models import (Alert, AlertStatus, AlertType, Camera, CitizenVehicle, Detection, GateDirection, Incident, IncidentKind,
                     MembershipStatus, Report, ReportStatus, ReportType, Role, Severity,
                     SocietyMembership, StaffGate, User, VehicleVerification, WatchlistEntry,
                     WatchReason, WatchStatus, Zone)
from .progress import add_step
from .realtime import hub

LOCK_GRACE = timedelta(minutes=1)          # the camera's clock and the phone's clock can differ
STILL_DRIVING = timedelta(minutes=30)      # the nightly lock waits until the car has not been seen for this long
SAME_PLACE_IOU = 0.6                       # the vehicle's box has not moved: it is parked in the camera's view
LAST_SEEN_DAYS = 7


# --------------------------------------------------------------------------- is it locked?
def _night_start(v: CitizenVehicle, at: datetime) -> datetime | None:
    """When the nightly lock that covers ``at`` began."""
    if not v.night_lock_from or not v.night_lock_to:
        return None
    local = at.astimezone(LOCAL_TZ)
    begin, end = (datetime.strptime(t, "%H:%M").time() for t in (v.night_lock_from, v.night_lock_to))
    now = local.time()
    if begin == end or not (begin <= now < end if begin < end else now >= begin or now < end):
        return None
    day = local.date() if now >= begin else local.date() - timedelta(days=1)
    start = datetime.combine(day, begin, LOCAL_TZ)
    return None if v.unlocked_at is not None and v.unlocked_at >= start else start


def locked_since(v: CitizenVehicle, at: datetime | None = None) -> tuple[datetime | None, bool]:
    """Since when the vehicle is locked, and whether the owner locked it by hand."""
    at = at or datetime.now(timezone.utc)
    if v.locked_at is not None and v.locked_at + LOCK_GRACE <= at:
        return v.locked_at, True
    return _night_start(v, at), False


def _overlap(a: dict | None, b: dict | None) -> float:
    if not a or not b:
        return 0.0
    w, h = min(a["x2"], b["x2"]) - max(a["x1"], b["x1"]), min(a["y2"], b["y2"]) - max(a["y1"], b["y1"])
    if w <= 0 or h <= 0:
        return 0.0
    both = sum((r["x2"] - r["x1"]) * (r["y2"] - r["y1"]) for r in (a, b))
    return w * h / (both - w * h)


# --------------------------------------------------------------------------- cameras
def _direction(det: Detection, camera: Camera) -> GateDirection | None:
    if camera.gate_id is None:
        return None
    event = getattr(det, "gate_event", None)               # a camera that watches both lanes: the log knows which
    return event.direction if event is not None else camera.gate_direction


def moved_rule(db: Session, det: Detection, camera: Camera, zone: Zone, plate: str) -> bool:
    """A locked vehicle passed a camera. Asks the owner and tells staff. True: the owner was told or has nothing to know."""
    v = db.scalar(select(CitizenVehicle).where(CitizenVehicle.plate == plate,
                                               CitizenVehicle.verification == VehicleVerification.VERIFIED))
    if v is None:
        return False
    since, by_hand = locked_since(v, det.detected_at)
    if since is None:
        return False
    before = db.scalars(select(Detection).where(
        Detection.plate == plate, Detection.id != det.id, Detection.detected_at <= det.detected_at)
        .order_by(Detection.detected_at.desc()).limit(1)).first()
    direction = _direction(det, camera)
    if before is not None and before.camera_id == camera.id and _overlap(before.vehicle_bbox, det.vehicle_bbox) >= SAME_PLACE_IOU:
        return True                                        # parked where this camera can see it
    if not by_hand and _open_alert(db, plate) is None and (
            direction == GateDirection.ENTRY
            or before is not None and det.detected_at - before.detected_at < STILL_DRIVING):
        return False                                       # the owner is only coming home late
    leaving = direction in (GateDirection.EXIT, GateDirection.BOTH)
    alert = alert_or_repeat(
        db, alert_type=AlertType.PARKED_VEHICLE_MOVED, severity=Severity.HIGH if leaving else Severity.MEDIUM,
        title=f"{display_plate(plate)} is moving, but its owner locked it", zone_id=zone.id, plate=plate, detection=det,
        camera=camera, details={"camera": camera.name, "zone": zone.name, "locked_since": since.isoformat(),
                                "leaving": leaving, "owner_answer": "waiting", "plate_confidence": det.plate_confidence})
    first = alert.details.get("sightings", 1) == 1
    news = leaving and not first and not alert.details.get("leaving")
    if news:
        alert.severity, alert.details = Severity.HIGH, {**alert.details, "leaving": True}
        db.flush()
        hub.publish("alert.updated", _json(alert_dict(alert)), zone_id=alert.zone_id)
    if first or news:
        notify(db, {v.owner_id}, kind="parked_vehicle_moved", title=f"Is it you driving {display_plate(plate)}?",
               body=f"Your locked vehicle was seen at {camera.name} on {det.detected_at.astimezone(LOCAL_TZ):%d %b at %H:%M}. "
                    "Open the app and answer.", ref_type="citizen_vehicle", ref_id=v.id)
    if leaving:
        tell_guards(db, det, camera, plate, "Its owner locked it. Ask the driver to wait and call your supervisor.")
    return True


def tell_guards(db: Session, det: Detection, camera: Camera, plate: str, why: str) -> None:
    """The guards at this gate are the only people who can still stop the car."""
    if _direction(det, camera) not in (GateDirection.EXIT, GateDirection.BOTH) or (
            datetime.now(timezone.utc) - det.detected_at > timedelta(minutes=10)):
        return
    guards = set(db.scalars(select(User.id).join(StaffGate, StaffGate.user_id == User.id).where(
        StaffGate.gate_id == camera.gate_id, User.role == Role.GUARD, User.is_active.is_(True))))
    notify(db, guards, kind="stop_vehicle", title=f"Stop {display_plate(plate)} at {camera.name}"[:200], body=why)


# --------------------------------------------------------------------------- the owner
def _open_alert(db: Session, plate: str) -> Alert | None:
    return db.scalars(select(Alert).where(
        Alert.alert_type == AlertType.PARKED_VEHICLE_MOVED, Alert.plate == plate, Alert.status != AlertStatus.CLOSED)
        .order_by(Alert.created_at.desc()).limit(1)).first()


def theft_entry(db: Session, v: CitizenVehicle) -> WatchlistEntry | None:
    """The live watchlist entry that this owner's own theft report made."""
    return db.scalars(select(WatchlistEntry).join(Report, Report.id == WatchlistEntry.source_report_id).where(
        WatchlistEntry.plate == v.plate, WatchlistEntry.reason == WatchReason.STOLEN, Report.citizen_id == v.owner_id,
        WatchlistEntry.status.in_((WatchStatus.ACTIVE, WatchStatus.PENDING_VERIFICATION)))
        .order_by(WatchlistEntry.created_at.desc()).limit(1)).first()


def state(db: Session, v: CitizenVehicle) -> dict:
    """What the owner's app shows about the lock."""
    since, by_hand = locked_since(v)
    if v.locked_at is not None:                            # within the first minute it already counts as locked
        since, by_hand = v.locked_at, True
    stolen, alert = theft_entry(db, v), _open_alert(db, v.plate)
    moved = None
    if alert is not None and stolen is None and v.verification == VehicleVerification.VERIFIED:
        moved = {"seen_at": alert.details.get("last_seen_at") or alert.created_at,
                 "camera_name": alert.details.get("last_camera")}
    return {"locked": since is not None and stolen is None, "locked_since": since if stolen is None else None,
            "locked_by_hand": by_hand and stolen is None, "reported_stolen": stolen is not None, "moved": moved}


def set_lock(db: Session, v: CitizenVehicle, locked: bool, owner: User) -> None:
    now = datetime.now(timezone.utc)
    v.locked_at, v.unlocked_at = (now, None) if locked else (None, now)
    if not locked:                                         # whoever holds the owner's phone says that it is them
        close_alerts(db, v.plate, "the owner says it is them", owner)
    audit.record(db, "citizen_vehicle.locked" if locked else "citizen_vehicle.unlocked", actor=owner,
                 resource_type="citizen_vehicle", resource_id=v.id)


def close_alerts(db: Session, plate: str, why: str, owner: User) -> None:
    for a in db.scalars(select(Alert).where(Alert.alert_type == AlertType.PARKED_VEHICLE_MOVED, Alert.plate == plate,
                                            Alert.status != AlertStatus.CLOSED).with_for_update()).all():
        before, a.status = a.status, AlertStatus.CLOSED
        a.resolved_at, a.admin_action = datetime.now(timezone.utc), f"close by system: {why}"
        a.details = {**a.details, "owner_answer": "mine"}
        audit.record(db, "alert.close", actor=owner, resource_type="alert", resource_id=a.id,
                     details={"from": before.value, "to": "closed", "note": why})
        db.flush()
        hub.publish("alert.updated", _json(alert_dict(a)), zone_id=a.zone_id)


def report_stolen(db: Session, v: CitizenVehicle, owner: User, note: str | None) -> Report:
    """Put the vehicle on the watchlist now, tell staff, and record a theft that staff can search around."""
    now = datetime.now(timezone.utc)
    last = db.scalars(select(Detection).where(Detection.plate == v.plate, Detection.detected_at >= now - timedelta(days=LAST_SEEN_DAYS))
                      .order_by(Detection.detected_at.desc()).limit(1)).first()
    what = " ".join(x for x in (v.color, v.make, v.model) if x and x != "Not given")
    where = (f"Last seen at {last.camera.name} on {last.detected_at.astimezone(LOCAL_TZ):%d %b at %H:%M}." if last
             else f"No camera has seen it in the last {LAST_SEEN_DAYS} days.")
    text = " ".join(x for x in (f"{display_plate(v.plate)} ({what}) was stolen." if what else f"{display_plate(v.plate)} was stolen.",
                                (note or "").strip(), where) if x)
    r = Report(reference=make_reference("RPT"), report_type=ReportType.STOLEN_PLATE, citizen_id=owner.id, plate=v.plate,
               description=text, lat=last.camera.lat if last else None, lng=last.camera.lng if last else None,
               incident_date=now.astimezone(LOCAL_TZ).date(), zone_id=last.zone_id if last else None,
               status=ReportStatus.UNDER_REVIEW)
    begin(r, None, None)
    db.add(r)
    db.flush()
    entry = WatchlistEntry(plate=v.plate, reason=WatchReason.STOLEN, status=WatchStatus.ACTIVE, source_report_id=r.id,
                           notes=f"Reported stolen in the app by its verified owner ({r.reference})")
    db.add(entry)
    db.flush()
    if last is not None:
        db.add(Incident(reference=make_reference("INC"), kind=IncidentKind.THEFT, occurred_at=last.detected_at,
                        lat=last.camera.lat, lng=last.camera.lng, address=f"Last seen at {last.camera.name}"[:300],
                        description=text, zone_id=last.zone_id, created_by=owner.id))
    moved = _open_alert(db, v.plate)
    if moved is not None:
        moved.severity, moved.details = Severity.HIGH, {**moved.details, "owner_answer": "stolen"}
        db.flush()
        hub.publish("alert.updated", _json(alert_dict(moved)), zone_id=moved.zone_id)
    # The owner's own society hears of it, also when no camera has seen the vehicle
    homes = select(SocietyMembership.society_id).where(SocietyMembership.user_id == owner.id,
                                                       SocietyMembership.status == MembershipStatus.APPROVED)
    admins = set(db.scalars(select(User.id).where(User.role == Role.SOCIETY_ADMIN, User.is_active.is_(True),
                                                  User.society_id.in_(homes))))
    raise_alert(db, alert_type=AlertType.SUSPICIOUS_REPORT, severity=Severity.HIGH, extra_recipients=admins, zone_id=r.zone_id, plate=v.plate,
                title=f"Stolen: {display_plate(v.plate)}, reported by its verified owner"[:200], report_id=r.id,
                details={"reference": r.reference, "reason": "stolen", "vehicle": what, "last_seen": where,
                         "owner_answer": "stolen", **({"camera": last.camera.name, "snapshot_path": last.snapshot_path} if last else {})})
    audit.record(db, "citizen.vehicle_reported_stolen", actor=owner, resource_type="report", resource_id=r.id,
                 details={"plate": v.plate, "watchlist": str(entry.id)})
    add_step(db, r, "under_review", "Every camera is now looking for your vehicle.")
    return r


def report_found(db: Session, v: CitizenVehicle, entry: WatchlistEntry, owner: User) -> None:
    entry.status = WatchStatus.REMOVED
    entry.notes = f"{entry.notes or ''} | the owner has the vehicle back"
    r = db.get(Report, entry.source_report_id)
    r.status = ReportStatus.RESOLVED
    v.locked_at, v.unlocked_at = None, datetime.now(timezone.utc)
    close_alerts(db, v.plate, "the owner has the vehicle back", owner)
    add_step(db, r, "resolved", "You told us that you have the vehicle back.")
    audit.record(db, "citizen.vehicle_found", actor=owner, resource_type="report", resource_id=r.id, details={"plate": v.plate})
