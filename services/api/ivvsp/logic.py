"""Core domain logic shared by routers: media storage, notifications and the rule engine.

Rule engine (run for every accepted detection):
  1. Watchlist match  -> High-severity ``watchlist_hit`` alert (FR-09)
  2. Clone detection  -> same plate seen at another camera faster than physically
                         possible -> High-severity ``clone`` alert (G-02, FR-18)
     Average speed    -> plausible, but above the zone's limit -> Medium ``speed`` alert (FR-04)
  3. Citizen monitoring -> notify owners of verified, monitored vehicles (FR-14)
"""
from __future__ import annotations

import base64
import binascii
import hashlib
import uuid
from datetime import date, datetime, timedelta, timezone
from pathlib import Path

from fastapi import HTTPException, UploadFile, status
from sqlalchemy import and_, or_, select
from sqlalchemy.orm import Session

from . import audit
from .common import display_plate, haversine_km
from .config import get_settings
from .deps import can, zone_scope
from .models import (
    Alert,
    AlertStatus,
    AlertType,
    Camera,
    Case,
    CaseLink,
    CitizenVehicle,
    Complaint,
    Detection,
    Evidence,
    Gate,
    GateEvent,
    Notification,
    Report,
    Role,
    Severity,
    StaffZone,
    User,
    VehicleVerification,
    WatchlistEntry,
    WatchStatus,
    Zone,
)
from .realtime import hub

ALLOWED_UPLOADS = {
    "image/jpeg": ".jpg", "image/png": ".png", "image/webp": ".webp", "image/heic": ".heic",
    "video/mp4": ".mp4", "video/quicktime": ".mov", "audio/mpeg": ".mp3", "audio/mp4": ".m4a", "audio/x-m4a": ".m4a",
    "audio/aac": ".aac", "audio/wav": ".wav", "audio/x-wav": ".wav", "audio/webm": ".webm",
    "audio/ogg": ".ogg", "audio/3gpp": ".3gp", "application/pdf": ".pdf",
}
MAX_UPLOAD_BYTES = 50 * 1024 * 1024


# --------------------------------------------------------------------------- media
def media_root() -> Path:
    root = get_settings().media_dir
    root.mkdir(parents=True, exist_ok=True)
    return root


def _dated_dir(kind: str) -> Path:
    now = datetime.now(timezone.utc)
    d = media_root() / kind / f"{now:%Y}" / f"{now:%m}" / f"{now:%d}"
    d.mkdir(parents=True, exist_ok=True)
    return d


def media_url(rel_path: str | None) -> str | None:
    return f"/media/{rel_path}" if rel_path else None


def staff_may_open(db: Session, user: User, rel_path: str) -> bool:
    """Whether a staff account may open a stored file: it must belong to a record the account can already see."""
    if user.role == Role.SUPER_ADMIN:
        return True
    scope = zone_scope(user) or frozenset()
    cases = select(Case.id).where(Case.zone_id.in_(scope))
    if not can(user, "cases.manage"):                      # officers see only the cases assigned to them
        cases = cases.where(Case.assigned_to == user.id)
    sees_cases, sees_alerts = can(user, "cases.view"), can(user, "alerts.view")

    def linked(kind: str, target_id: uuid.UUID) -> bool:
        return sees_cases and db.scalar(select(CaseLink.id).where(
            CaseLink.target_type == kind, CaseLink.target_id == target_id, CaseLink.case_id.in_(cases))) is not None

    for det_id, zone_id in db.execute(select(Detection.id, Detection.zone_id).where(
            or_(Detection.snapshot_path == rel_path, Detection.plate_crop_path == rel_path))).all():
        if (zone_id in scope and can(user, "live.view")) or linked("detection", det_id):
            return True
        # a clone alert in this zone also shows the sighting in the other zone
        if sees_alerts and db.scalar(select(Alert.id).where(
                Alert.zone_id.in_(scope),
                or_(Alert.detection_id == det_id, Alert.related_detection_id == det_id)).limit(1)) is not None:
            return True
        if can(user, "gatelog.view"):
            at_gate = select(GateEvent.id).join(Gate).where(GateEvent.detection_id == det_id, Gate.zone_id.in_(scope))
            if user.gate_ids is not None:
                at_gate = at_gate.where(Gate.id.in_(user.gate_ids))
            if db.scalar(at_gate.limit(1)) is not None:
                return True
    for alert_id, zone_id in db.execute(select(Alert.id, Alert.zone_id).where(
            Alert.details.has_key("snapshot_path"), Alert.details["snapshot_path"].astext == rel_path)).all():
        if (zone_id in scope and sees_alerts) or linked("alert", alert_id):
            return True
    for ev in db.scalars(select(Evidence).where(Evidence.file_path == rel_path)).all():
        if ev.uploaded_by == user.id:
            return True
        if sees_cases and ev.case_id is not None and db.scalar(cases.where(Case.id == ev.case_id)) is not None:
            return True
        for kind, model, ref in (("report", Report, ev.report_id), ("complaint", Complaint, ev.complaint_id)):
            if ref is not None and (linked(kind, ref) or (
                    can(user, "reports.view") and db.scalar(select(model.zone_id).where(model.id == ref)) in scope)):
                return True
    # Ownership documents of citizens' vehicles belong to no zone; whoever verifies residents may open them
    return can(user, "residents.manage") and db.scalar(
        select(CitizenVehicle.id).where(CitizenVehicle.document_path == rel_path)) is not None


def save_b64_jpeg(kind: str, data_b64: str | None) -> str | None:
    if not data_b64:
        return None
    try:
        raw = base64.b64decode(data_b64.split(",", 1)[-1], validate=True)
    except (binascii.Error, ValueError):
        raise HTTPException(status.HTTP_422_UNPROCESSABLE_CONTENT, "Image is not valid base64")
    if not raw.startswith(b"\xff\xd8"):
        raise HTTPException(status.HTTP_422_UNPROCESSABLE_CONTENT, "Image must be a JPEG")
    path = _dated_dir(kind) / f"{uuid.uuid4().hex}.jpg"
    path.write_bytes(raw)
    return path.relative_to(media_root()).as_posix()


async def store_upload(
    db: Session, upload: UploadFile, *, uploaded_by: User, kind: str,
    case_id: uuid.UUID | None = None, report_id: uuid.UUID | None = None,
    complaint_id: uuid.UUID | None = None, description: str | None = None,
    allowed: set[str] | None = None,
) -> Evidence:
    mime = (upload.content_type or "").split(";")[0].strip().lower()
    if mime not in ALLOWED_UPLOADS or (allowed is not None and mime not in allowed):
        raise HTTPException(status.HTTP_415_UNSUPPORTED_MEDIA_TYPE, f"File type '{mime}' is not allowed")
    data = await upload.read()
    if len(data) == 0:
        raise HTTPException(status.HTTP_422_UNPROCESSABLE_CONTENT, "Empty file")
    if len(data) > MAX_UPLOAD_BYTES:
        raise HTTPException(status.HTTP_413_REQUEST_ENTITY_TOO_LARGE, "File exceeds 50 MB")
    path = _dated_dir(kind) / f"{uuid.uuid4().hex}{ALLOWED_UPLOADS[mime]}"
    path.write_bytes(data)
    ev = Evidence(
        case_id=case_id, report_id=report_id, complaint_id=complaint_id,
        file_path=path.relative_to(media_root()).as_posix(),
        original_name=(upload.filename or path.name)[:255], mime_type=mime, size_bytes=len(data),
        sha256=hashlib.sha256(data).hexdigest(), description=description, uploaded_by=uploaded_by.id,
    )
    db.add(ev)
    return ev


# --------------------------------------------------------------------------- notifications
def notify(db: Session, user_ids: set[uuid.UUID], *, kind: str, title: str, body: str,
           ref_type: str | None = None, ref_id: uuid.UUID | None = None) -> None:
    for uid in user_ids:
        n = Notification(user_id=uid, kind=kind, title=title, body=body, ref_type=ref_type, ref_id=ref_id)
        db.add(n)
        db.flush()
        hub.publish("notification.created", {
            "id": str(n.id), "kind": kind, "title": title, "body": body,
            "ref_type": ref_type, "ref_id": str(ref_id) if ref_id else None,
        }, user_ids={str(uid)})


def zone_managers(db: Session, zone_id: uuid.UUID | None) -> set[uuid.UUID]:
    """Staff to tell about something in a zone: its supervisors and operators, the society's admins and the owner."""
    conds = [User.role == Role.SUPER_ADMIN]
    if zone_id is not None:
        extra = select(StaffZone.user_id).where(StaffZone.zone_id == zone_id)
        conds.append(and_(User.role.in_((Role.ZONE_ADMIN, Role.OPERATOR)),
                          or_(User.zone_id == zone_id, User.id.in_(extra))))
        society = select(Zone.society_id).where(Zone.id == zone_id).scalar_subquery()
        conds.append(and_(User.role == Role.SOCIETY_ADMIN, User.society_id == society))
    return set(db.scalars(select(User.id).where(User.is_active.is_(True), or_(*conds))).all())


# --------------------------------------------------------------------------- serialisers
def detection_dict(d: Detection, watchlist_hit: bool = False) -> dict:
    return {
        "id": d.id, "camera_id": d.camera_id, "camera_name": d.camera.name if d.camera else None,
        "zone_id": d.zone_id, "zone_name": d.zone.name if d.zone else None,
        "plate": d.plate, "plate_display": display_plate(d.plate), "plate_confidence": d.plate_confidence,
        "vehicle_confidence": d.vehicle_confidence, "vehicle_type": d.vehicle_type,
        "vehicle_type_confidence": d.vehicle_type_confidence, "color": d.color,
        "color_confidence": d.color_confidence, "vehicle_bbox": d.vehicle_bbox, "plate_bbox": d.plate_bbox,
        "snapshot_url": media_url(d.snapshot_path), "plate_crop_url": media_url(d.plate_crop_path),
        "track_id": d.track_id, "source": d.source, "detected_at": d.detected_at,
        "watchlist_hit": watchlist_hit,
    }


def alert_dict(a: Alert) -> dict:
    snap = a.detection.snapshot_path if a.detection is not None else a.details.get("snapshot_path")
    return {
        "id": a.id, "alert_type": a.alert_type, "severity": a.severity, "status": a.status, "title": a.title,
        "plate": a.plate, "details": a.details, "detection_id": a.detection_id,
        "related_detection_id": a.related_detection_id, "report_id": a.report_id,
        "watchlist_id": a.watchlist_id, "zone_id": a.zone_id, "assigned_to": a.assigned_to,
        "case_id": a.case_id, "admin_action": a.admin_action, "created_at": a.created_at,
        "updated_at": a.updated_at, "resolved_at": a.resolved_at, "snapshot_url": media_url(snap),
        "camera_id": a.detection.camera_id if a.detection is not None else None,
        "vehicle_type": a.detection.vehicle_type if a.detection is not None else None,
        "vehicle_color": a.detection.color if a.detection is not None else None,
        "camera_name": (a.detection.camera.name if a.detection is not None
                        else a.details.get("camera") or a.details.get("camera_b")),
    }


def _json(d: dict) -> dict:
    return {k: (v.value if hasattr(v, "value") else (str(v) if isinstance(v, (uuid.UUID, datetime)) else v))
            for k, v in d.items()}


# --------------------------------------------------------------------------- alerts
def raise_alert(db: Session, *, alert_type: AlertType, severity: Severity, title: str,
                zone_id: uuid.UUID | None, plate: str | None = None, details: dict | None = None,
                detection: Detection | None = None, related_detection_id: uuid.UUID | None = None,
                report_id: uuid.UUID | None = None, watchlist: WatchlistEntry | None = None,
                extra_recipients: set[uuid.UUID] | None = None) -> Alert:
    alert = Alert(
        alert_type=alert_type, severity=severity, status=AlertStatus.NEW, title=title, plate=plate,
        details=details or {}, detection_id=detection.id if detection else None,
        related_detection_id=related_detection_id, report_id=report_id,
        watchlist_id=watchlist.id if watchlist else None, zone_id=zone_id,
        assigned_to=watchlist.responsible_officer_id if watchlist else None,
    )
    db.add(alert)
    db.flush()
    alert.detection = detection
    audit.record(db, "alert.created", resource_type="alert", resource_id=alert.id, actor_role="system",
                 details={"type": alert_type.value, "severity": severity.value, "plate": plate})
    hub.publish("alert.created", _json(alert_dict(alert)), zone_id=zone_id)
    recipients = zone_managers(db, zone_id) | (extra_recipients or set())
    if alert.assigned_to:
        recipients.add(alert.assigned_to)
    notify(db, recipients, kind="alert", title=f"[{severity.value.upper()}] {title}",
           body=f"Plate {display_plate(plate) or 'unknown'}", ref_type="alert", ref_id=alert.id)
    return alert


REPEAT_NOTIFY_AFTER = timedelta(minutes=30)


def alert_or_repeat(db: Session, *, alert_type: AlertType, zone_id: uuid.UUID, plate: str, detection: Detection,
                    camera: Camera, details: dict, extra_recipients: set[uuid.UUID] | None = None, **kwargs) -> Alert:
    """Raise an alert, or add the sighting to the open alert for the same plate, type and zone.

    One vehicle passing many times stays one row in the queue. Staff are told again only if it reappears after
    ``REPEAT_NOTIFY_AFTER``.
    """
    seen = detection.detected_at
    open_alert = db.scalars(select(Alert).where(
        Alert.alert_type == alert_type, Alert.plate == plate, Alert.zone_id == zone_id,
        Alert.status != AlertStatus.CLOSED).order_by(Alert.created_at.desc()).limit(1).with_for_update()).first()
    if open_alert is None:
        return raise_alert(db, alert_type=alert_type, zone_id=zone_id, plate=plate, detection=detection,
                           extra_recipients=extra_recipients,
                           details={**details, "sightings": 1, "last_seen_at": seen.isoformat(),
                                    "last_camera": camera.name}, **kwargs)
    d = dict(open_alert.details)
    last = datetime.fromisoformat(d["last_seen_at"]) if d.get("last_seen_at") else open_alert.created_at
    d["sightings"] = d.get("sightings", 1) + 1
    if seen >= last:                                       # an edge device may deliver older sightings later
        d.update(last_seen_at=seen.isoformat(), last_camera=camera.name, last_detection_id=str(detection.id))
    if "speed_kmh" in details and details["speed_kmh"] > d.get("speed_kmh", 0):
        d.update(details)                                  # keep the fastest pass
    open_alert.details = d
    db.flush()
    hub.publish("alert.updated", _json(alert_dict(open_alert)), zone_id=zone_id)
    if seen - last > REPEAT_NOTIFY_AFTER:
        recipients = zone_managers(db, zone_id) | (extra_recipients or set())
        if open_alert.assigned_to:
            recipients.add(open_alert.assigned_to)
        notify(db, recipients, kind="alert", title=f"Seen again: {open_alert.title}"[:200],
               body=f"At {camera.name}, sighting {d['sightings']}", ref_type="alert", ref_id=open_alert.id)
    return open_alert


def pending_watch_entry(db: Session, plate: str) -> WatchlistEntry | None:
    """A citizen's lost/stolen-plate report that staff have not confirmed yet."""
    return db.scalars(select(WatchlistEntry).where(
        WatchlistEntry.plate == plate, WatchlistEntry.status == WatchStatus.PENDING_VERIFICATION,
    ).order_by(WatchlistEntry.created_at.desc())).first()


def active_watch_entry(db: Session, plate: str) -> WatchlistEntry | None:
    today = date.today()
    return db.scalars(
        select(WatchlistEntry).where(
            WatchlistEntry.plate == plate,
            WatchlistEntry.status == WatchStatus.ACTIVE,
            or_(WatchlistEntry.expiry_date.is_(None), WatchlistEntry.expiry_date >= today),
        ).order_by(WatchlistEntry.created_at.desc())
    ).first()


MIN_SPEED_DISTANCE_KM = 0.1      # closer cameras: a second of clock error changes the speed too much
SPEED_TOLERANCE = 1.10           # the limit is exceeded only above this factor (clock and position error)
MAX_READABLE_SPEED_KMH = 250.0   # faster than this over a short distance is a misread plate, not a fast car


def _threshold(zone: Zone, key: str, default: float) -> float:
    value = (zone.alert_thresholds or {}).get(key)
    return float(value) if value is not None else float(default)


def trusted_plate_of(det: Detection, zone: Zone) -> str | None:
    """The plate, if it was read well enough for this zone's rules."""
    min_conf = _threshold(zone, "min_plate_confidence", 0.0)
    return det.plate if det.plate and (det.plate_confidence or 0) >= min_conf else None


def run_detection_rules(db: Session, det: Detection, camera: Camera, zone: Zone) -> bool:
    """Apply all rules to a freshly inserted detection. Returns True on a watchlist hit."""
    settings = get_settings()
    hit = False
    trusted_plate = trusted_plate_of(det, zone)
    if not trusted_plate:
        return False

    # 1. Watchlist
    entry = active_watch_entry(db, trusted_plate)
    pending = pending_watch_entry(db, trusted_plate) if entry is None else None
    if entry is not None:
        hit = True
        alert_or_repeat(db, alert_type=AlertType.WATCHLIST_HIT, severity=Severity.HIGH,
                        title=f"Watchlist hit: {display_plate(trusted_plate)} ({entry.reason.value.replace('_', ' ')})",
                        zone_id=zone.id, plate=trusted_plate, detection=det, camera=camera, watchlist=entry,
                        details={"camera": camera.name, "zone": zone.name, "reason": entry.reason.value,
                                 "plate_confidence": det.plate_confidence})
    elif pending is not None:
        alert_or_repeat(db, alert_type=AlertType.SUSPICIOUS_REPORT, severity=Severity.LOW,
                        title=f"Unconfirmed {pending.reason.value.replace('_', ' ')} report: "
                              f"{display_plate(trusted_plate)} seen",
                        zone_id=zone.id, plate=trusted_plate, detection=det, camera=camera,
                        report_id=pending.source_report_id,
                        details={"camera": camera.name, "zone": zone.name, "reason": pending.reason.value,
                                 "unconfirmed": True, "plate_confidence": det.plate_confidence})

    # 2. Same plate at another camera. The distance is a straight line, so the real speed is at least this high.
    window = timedelta(minutes=_threshold(zone, "clone_window_min", settings.clone_window_minutes))
    others = db.scalars(select(Detection).where(
        Detection.plate == trusted_plate, Detection.id != det.id, Detection.camera_id != camera.id,
        Detection.detected_at >= det.detected_at - window, Detection.detected_at <= det.detected_at + timedelta(minutes=1),
    ).order_by(Detection.detected_at.desc()).limit(20)).all()
    limit = _threshold(zone, "speed_limit_kmh", 0)
    for n, other in enumerate(others):
        cam_other = other.camera
        km = haversine_km(camera.lat, camera.lng, cam_other.lat, cam_other.lng)
        hours = max(abs((det.detected_at - other.detected_at).total_seconds()) / 3600.0, 1e-6)
        speed = km / hours
        if km >= 1.0 and speed > settings.clone_max_speed_kmh:      # implausible travel: a cloned plate
            alert_or_repeat(db, alert_type=AlertType.CLONE, severity=Severity.HIGH,
                            title=f"Possible cloned plate {display_plate(trusted_plate)}",
                            zone_id=zone.id, plate=trusted_plate, detection=det, camera=camera,
                            related_detection_id=other.id,
                            details={"camera_a": cam_other.name, "camera_b": camera.name,
                                     "distance_km": round(km, 2),
                                     "minutes_apart": round(hours * 60, 1),
                                     "implied_speed_kmh": round(speed, 1),
                                     "max_plausible_kmh": settings.clone_max_speed_kmh,
                                     "vehicle_a": {"type": other.vehicle_type, "color": other.color},
                                     "vehicle_b": {"type": det.vehicle_type, "color": det.color}},
                            extra_recipients=zone_managers(db, other.zone_id))
            break
        # Average speed from the previous camera on the vehicle's way (advisory: cameras are not certified meters)
        if (n == 0 and limit > 0 and km >= MIN_SPEED_DISTANCE_KM and other.detected_at < det.detected_at
                and limit * SPEED_TOLERANCE < speed <= MAX_READABLE_SPEED_KMH):
            alert_or_repeat(db, alert_type=AlertType.SPEED, severity=Severity.MEDIUM,
                            title=f"Average speed {speed:.0f} km/h in a {limit:.0f} km/h zone: "
                                  f"{display_plate(trusted_plate)}",
                            zone_id=zone.id, plate=trusted_plate, detection=det, camera=camera,
                            related_detection_id=other.id,
                            details={"camera_a": cam_other.name, "camera_b": camera.name,
                                     "distance_km": round(km, 2),
                                     "seconds_apart": round(hours * 3600, 1),
                                     "speed_kmh": round(speed, 1), "limit_kmh": limit, "advisory": True})

    # 3. Citizen vehicle monitoring
    owners = db.scalars(select(CitizenVehicle.owner_id).where(
        CitizenVehicle.plate == trusted_plate, CitizenVehicle.monitoring_enabled.is_(True),
        CitizenVehicle.verification == VehicleVerification.VERIFIED)).all()
    if owners:
        notify(db, set(owners), kind="vehicle_sighting",
               title=f"Your vehicle {display_plate(trusted_plate)} was seen",
               body=f"Detected in {zone.name} at {det.detected_at:%Y-%m-%d %H:%M} UTC",
               ref_type="detection", ref_id=det.id)
    return hit
