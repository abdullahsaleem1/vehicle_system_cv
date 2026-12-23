"""Core domain logic shared by routers: media storage, notifications and the rule engine.

Rule engine (run for every accepted detection):
  1. Watchlist match  -> High-severity ``watchlist_hit`` alert (FR-09)
  2. Clone detection  -> same plate seen at another camera faster than physically
                         possible -> High-severity ``clone`` alert (G-02, FR-18)
     Average speed    -> plausible, but above the zone's limit -> Medium ``speed`` alert (FR-04)
  3. Mismatch         -> the vehicle does not look like the one registered with that plate ->
                         Medium or Low ``plate_mismatch`` alert
  4. Citizen monitoring -> notify owners of verified, monitored vehicles (FR-14)
"""
from __future__ import annotations

import base64
import binascii
import hashlib
import uuid
from datetime import date, datetime, timedelta, timezone
from pathlib import Path
from zoneinfo import ZoneInfo

from fastapi import HTTPException, UploadFile, status
from sqlalchemy import and_, or_, select
from sqlalchemy.orm import Session

from . import audit, outbox
from .common import display_plate, haversine_km, normalize_plate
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
    RegistryVehicle,
    Report,
    Role,
    Severity,
    StaffZone,
    User,
    VehicleVerification,
    WatchlistEntry,
    WatchReason,
    WatchStatus,
    Zone,
)
from .realtime import hub

LOCAL_TZ = ZoneInfo("Asia/Karachi")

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
            or_(and_(Alert.details.has_key("snapshot_path"), Alert.details["snapshot_path"].astext == rel_path),
                and_(Alert.alert_type == AlertType.ACCIDENT, Alert.details["pictures"].contains([rel_path]))))).all():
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
    if kind not in ("report_received", "complaint_received"):      # they have just sent it themselves
        outbox.push(db, user_ids, title=title, body=body,
                    data={"kind": kind, "ref_type": ref_type, "ref_id": str(ref_id) if ref_id else None})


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
        "color_confidence": d.color_confidence, "make": d.make, "model": d.model, "model_confidence": d.model_confidence,
        "body_type": d.body_type, "body_type_confidence": d.body_type_confidence, "vehicle_bbox": d.vehicle_bbox, "plate_bbox": d.plate_bbox,
        "snapshot_url": media_url(d.snapshot_path), "plate_crop_url": media_url(d.plate_crop_path),
        "track_id": d.track_id, "source": d.source, "detected_at": d.detected_at,
        "watchlist_hit": watchlist_hit, "corrected_at": d.corrected_at,
        "plate_as_read": normalize_plate(d.plate_raw) if d.corrected_at else None,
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
        "camera_id": a.detection.camera_id if a.detection is not None else a.details.get("camera_id"),
        "vehicle_type": a.detection.vehicle_type if a.detection is not None else None,
        "vehicle_color": a.detection.color if a.detection is not None else None,
        "vehicle_make": a.detection.make if a.detection is not None else None,
        "vehicle_model": a.detection.model if a.detection is not None else None,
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
    outbox.emit(db, "alert.created", alert_event(alert), zone_id=zone_id)
    recipients = zone_managers(db, zone_id) | (extra_recipients or set())
    if alert.assigned_to:
        recipients.add(alert.assigned_to)
    notify(db, recipients, kind="alert", title=f"[{severity.value.upper()}] {title}",
           body=f"Plate {display_plate(plate)}" if plate else "No plate", ref_type="alert", ref_id=alert.id)
    return alert


def alert_event(a: Alert) -> dict:
    """What a webhook receives. Pictures are left out: opening them needs an account here."""
    d = alert_dict(a)
    return {**{k: d[k] for k in ("id", "alert_type", "severity", "status", "title", "plate", "zone_id", "camera_id",
                                 "camera_name", "vehicle_type", "vehicle_color", "created_at")},
            "details": {k: v for k, v in a.details.items() if k not in ("snapshot_path", "seen_in")}}


def senior_staff(db: Session, zone_id: uuid.UUID | None) -> set[uuid.UUID]:
    """Who an alert is escalated to: the platform owner and the admins of the zone's society."""
    society = select(Zone.society_id).where(Zone.id == zone_id).scalar_subquery()
    return set(db.scalars(select(User.id).where(User.is_active.is_(True), or_(
        User.role == Role.SUPER_ADMIN, and_(User.role == Role.SOCIETY_ADMIN, User.society_id == society)))).all())


def escalate(db: Session, alerts: list[Alert], *, note: str | None, actor: User | None = None) -> None:
    """Hand alerts to senior staff. Each person gets one message, however many alerts there are."""
    told: dict[uuid.UUID, list[Alert]] = {}
    seniors: dict[uuid.UUID | None, set[uuid.UUID]] = {}
    for a in alerts:
        before, a.status = a.status, AlertStatus.ESCALATED
        a.admin_action = f"escalate by {actor.name if actor else 'System'}" + (f": {note}" if note else "")
        if actor is None:
            audit.record(db, "alert.escalate", resource_type="alert", resource_id=a.id, actor_role="system",
                         details={"from": before.value, "to": a.status.value, "note": note})
        outbox.emit(db, "alert.escalated", {**alert_event(a), "note": note}, zone_id=a.zone_id)
        if a.zone_id not in seniors:
            seniors[a.zone_id] = senior_staff(db, a.zone_id)
        for uid in seniors[a.zone_id] - ({actor.id} if actor else set()):
            told.setdefault(uid, []).append(a)
    text = note or f"Escalated by {actor.name if actor else 'the system'}"
    for uid, mine in told.items():
        one = mine[0]
        notify(db, {uid}, kind="alert_escalated", ref_type="alert", ref_id=one.id,
               title=(f"Escalated: {one.title}" if len(mine) == 1 else f"{len(mine)} alerts were escalated")[:200],
               body=text[:1].upper() + text[1:])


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
                           details={**details, "sightings": 1, "seen_in": [str(detection.id)], "last_seen_at": seen.isoformat(),
                                    "last_camera": camera.name}, **kwargs)
    d = dict(open_alert.details)
    last = datetime.fromisoformat(d["last_seen_at"]) if d.get("last_seen_at") else open_alert.created_at
    d["sightings"] = d.get("sightings", 1) + 1
    d["seen_in"] = (d.get("seen_in", []) + [str(detection.id)])[-20:]      # see corrections.py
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
    if det.corrected_at is not None:                       # a person read it from the picture
        return det.plate
    min_conf = _threshold(zone, "min_plate_confidence", 0.0)
    return det.plate if det.plate and (det.plate_confidence or 0) >= min_conf else None


# Colours that one car can show in different light, so a difference inside a group says nothing
COLOUR_GROUPS = [{"white", "silver", "grey", "beige"}, {"black", "grey"}, {"black", "blue"}, {"grey", "blue"},
                 {"red", "maroon", "orange", "brown"}, {"brown", "beige", "yellow", "orange"}, {"black", "brown", "maroon"},
                 {"green", "grey"}, {"green", "black"}]
MISMATCH_PLATE_CONF = 0.8      # below this, a misread plate is more likely than a wrong vehicle
MISMATCH_TYPE_CONF = 0.7
MISMATCH_COLOUR_CONF = 0.7
MISMATCH_MAKE_CONF = 0.9
NAMED_MODELS = {"cuore", "hijet", "mira", "v2", "x-pv", "br-v", "city", "civic", "grace", "vezel", "sportage", "alto", "bolan",
                "carry", "cultus", "every", "khyber", "liana", "margalla", "mehran", "swift", "wagon r", "aqua", "axio",
                "corolla", "fortuner", "hiace", "hilux", "land cruiser", "passo", "prado", "premio", "prius", "vitz"}
# Checked on 653 labelled vehicles (Vehicle-Rear Set01, one frame each) against their true type and colour: at these
# limits no false type difference and 2 false colour differences. The colour reader is this sure of only 4% of
# vehicles, so few real colour differences are caught until it is replaced.


def vehicle_differences(det: Detection, record: RegistryVehicle) -> list[str]:
    """What clearly differs between the vehicle seen and the plate's record: "type", "make" and "colour".

    Only a motorcycle against anything else counts as a different type: the detector mixes up vans, pickups and SUVs.
    """
    out = []
    if det.vehicle_type and (det.vehicle_type_confidence or 0) >= MISMATCH_TYPE_CONF and (
            (det.vehicle_type.lower() == "motorcycle") != (record.body_type.lower() == "motorcycle")):
        out.append("type")
    # Only for records of a model that the camera can name: it may give an unknown model the name of a similar one
    if (det.make and (det.model_confidence or 0) >= MISMATCH_MAKE_CONF and record.model.lower() in NAMED_MODELS
            and det.make.lower() != record.make.lower()):
        out.append("make")
    seen, known = (det.color or "").lower(), record.color.lower().replace("gray", "grey")
    names = set().union(*COLOUR_GROUPS)
    if (seen in names and known in names and seen != known and (det.color_confidence or 0) >= MISMATCH_COLOUR_CONF
            and not any({seen, known} <= g for g in COLOUR_GROUPS)):
        out.append("colour")
    return out


def mismatch_rule(db: Session, det: Detection, camera: Camera, zone: Zone, plate: str) -> None:
    """A plate on the wrong vehicle: moved from another car, or copied."""
    if det.corrected_at is None and (det.plate_confidence or 0) < MISMATCH_PLATE_CONF:
        return
    record = db.scalar(select(RegistryVehicle).where(RegistryVehicle.plate == plate))
    differs = vehicle_differences(det, record) if record else []
    if not differs:
        return
    seen = " ".join(x for x in (det.color.lower() if "colour" in differs else None,
                                f"{det.make} {det.model}" if "make" in differs else (det.vehicle_type or "").lower()) if x)
    alert_or_repeat(db, alert_type=AlertType.PLATE_MISMATCH, zone_id=zone.id, plate=plate, detection=det, camera=camera,
                    severity=Severity.MEDIUM if {"type", "make"} & set(differs) else Severity.LOW,
                    title=f"{display_plate(plate)} is registered to a {record.color.lower()} {record.make} "
                          f"{record.model}, but the camera saw a {seen}"[:200],
                    details={"camera": camera.name, "zone": zone.name, "differs": differs,
                             "seen": {"type": det.vehicle_type, "make": det.make, "model": det.model, "color": det.color},
                             "registered": {"make": record.make, "model": record.model, "color": record.color,
                                            "type": record.body_type}, "plate_confidence": det.plate_confidence})


def run_detection_rules(db: Session, det: Detection, camera: Camera, zone: Zone) -> bool:
    """Apply all rules to a freshly inserted detection. Returns True on a watchlist hit."""
    from .protection import moved_rule, tell_guards        # it uses the alerts above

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
        if entry.reason == WatchReason.STOLEN:
            tell_guards(db, det, camera, trusted_plate, "It is reported stolen. Keep a safe distance and call your supervisor.")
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

    # 3. The vehicle against the plate's registration record
    mismatch_rule(db, det, camera, zone, trusted_plate)

    # 4. A vehicle that its owner locked. The owner is asked, so the ordinary message below is not needed.
    if entry is None and moved_rule(db, det, camera, zone, trusted_plate):
        return hit

    # 5. Citizen vehicle monitoring. A corrected plate can be hours old, and "was seen" would then mislead.
    if det.corrected_at is not None and datetime.now(timezone.utc) - det.detected_at > timedelta(hours=1):
        return hit
    owners = db.scalars(select(CitizenVehicle.owner_id).where(
        CitizenVehicle.plate == trusted_plate, CitizenVehicle.monitoring_enabled.is_(True),
        CitizenVehicle.verification == VehicleVerification.VERIFIED)).all()
    if owners:
        notify(db, set(owners), kind="vehicle_sighting",
               title=f"Your vehicle {display_plate(trusted_plate)} was seen",
               body=f"Detected in {zone.name} on {det.detected_at.astimezone(LOCAL_TZ):%d %b at %H:%M}",
               ref_type="detection", ref_id=det.id)
    return hit
