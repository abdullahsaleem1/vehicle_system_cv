"""Core domain logic shared by routers: media storage, notifications and the rule engine.

Rule engine (run for every accepted detection):
  1. Watchlist match  -> High-severity ``watchlist_hit`` alert (FR-09)
  2. Clone detection  -> same plate seen at another camera faster than physically
                         possible -> High-severity ``clone`` alert (G-02, FR-18)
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
from .models import (
    Alert,
    AlertStatus,
    AlertType,
    Camera,
    CitizenVehicle,
    Detection,
    Evidence,
    Notification,
    Role,
    Severity,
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
    """Zone admins of a zone plus all super-admins."""
    conds = [User.role == Role.SUPER_ADMIN]
    if zone_id is not None:
        conds.append(and_(User.role == Role.ZONE_ADMIN, User.zone_id == zone_id))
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


def active_watch_entry(db: Session, plate: str) -> WatchlistEntry | None:
    today = date.today()
    return db.scalars(
        select(WatchlistEntry).where(
            WatchlistEntry.plate == plate,
            WatchlistEntry.status == WatchStatus.ACTIVE,
            or_(WatchlistEntry.expiry_date.is_(None), WatchlistEntry.expiry_date >= today),
        ).order_by(WatchlistEntry.created_at.desc())
    ).first()


def run_detection_rules(db: Session, det: Detection, camera: Camera, zone: Zone) -> bool:
    """Apply all rules to a freshly inserted detection. Returns True on a watchlist hit."""
    settings = get_settings()
    hit = False
    min_conf = float((zone.alert_thresholds or {}).get("min_plate_confidence", 0.0))
    trusted_plate = det.plate if det.plate and (det.plate_confidence or 0) >= min_conf else None
    if not trusted_plate:
        return False

    # 1. Watchlist
    entry = active_watch_entry(db, trusted_plate)
    if entry is not None:
        hit = True
        recent = db.scalar(select(Alert.id).where(
            Alert.alert_type == AlertType.WATCHLIST_HIT, Alert.plate == trusted_plate,
            Alert.zone_id == zone.id, Alert.status != AlertStatus.CLOSED,
            Alert.created_at >= det.detected_at - timedelta(minutes=5)))
        if recent is None:   # throttle: one open alert per plate/zone per 5 minutes
            raise_alert(db, alert_type=AlertType.WATCHLIST_HIT, severity=Severity.HIGH,
                        title=f"Watchlist hit: {display_plate(trusted_plate)} ({entry.reason.value.replace('_', ' ')})",
                        zone_id=zone.id, plate=trusted_plate, detection=det, watchlist=entry,
                        details={"camera": camera.name, "zone": zone.name, "reason": entry.reason.value,
                                 "plate_confidence": det.plate_confidence})

    # 2. Clone / duplicate plate: same plate, other camera, implausible travel speed
    window_start = det.detected_at - timedelta(minutes=settings.clone_window_minutes)
    others = db.scalars(select(Detection).where(
        Detection.plate == trusted_plate, Detection.id != det.id, Detection.camera_id != camera.id,
        Detection.detected_at >= window_start, Detection.detected_at <= det.detected_at + timedelta(minutes=1),
    ).order_by(Detection.detected_at.desc()).limit(20)).all()
    for other in others:
        cam_other = other.camera
        km = haversine_km(camera.lat, camera.lng, cam_other.lat, cam_other.lng)
        hours = max(abs((det.detected_at - other.detected_at).total_seconds()) / 3600.0, 1e-6)
        speed = km / hours
        if km >= 1.0 and speed > settings.clone_max_speed_kmh:
            dup = db.scalar(select(Alert.id).where(
                Alert.alert_type == AlertType.CLONE, Alert.plate == trusted_plate,
                Alert.status != AlertStatus.CLOSED, Alert.created_at >= window_start))
            if dup is None:
                raise_alert(db, alert_type=AlertType.CLONE, severity=Severity.HIGH,
                            title=f"Possible cloned plate {display_plate(trusted_plate)}",
                            zone_id=zone.id, plate=trusted_plate, detection=det, related_detection_id=other.id,
                            details={"camera_a": cam_other.name, "camera_b": camera.name,
                                     "distance_km": round(km, 2),
                                     "minutes_apart": round(hours * 60, 1),
                                     "implied_speed_kmh": round(speed, 1),
                                     "max_plausible_kmh": settings.clone_max_speed_kmh,
                                     "vehicle_a": {"type": other.vehicle_type, "color": other.color},
                                     "vehicle_b": {"type": det.vehicle_type, "color": det.color}},
                            extra_recipients=zone_managers(db, other.zone_id))
            break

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
