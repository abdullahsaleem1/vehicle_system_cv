"""FR-02 / FR-16 / FR-17 / FR-18: detection ingest, live feed, search and Re-ID matching."""
from __future__ import annotations

import uuid
from datetime import datetime, timedelta, timezone

import numpy as np
from fastapi import APIRouter, Depends, HTTPException, Query, Request, status
from sqlalchemy import func, or_, select
from sqlalchemy.exc import IntegrityError
from sqlalchemy.orm import Session

from .. import audit, describe, safety
from ..common import display_plate, normalize_plate, paginate, validate_plate
from ..corrections import correct_plate
from ..db import DB
from ..deps import IngestDevice, ensure_zone_access, require, require_ingest_token, zone_scope
from ..gates import circling_rule, gate_rules, publish_event
from ..logic import (_json, active_watch_entry, alert_dict, detection_dict, raise_alert, run_detection_rules, save_b64_jpeg,
                     trusted_plate_of)
from ..models import Alert, AlertStatus, AlertType, Camera, CameraHealth, Detection, RegistryVehicle, Role, User, Zone
from ..realtime import hub
from ..schemas import (AnomalyIngest, DescriptionSearch, DetectionIngest, DetectionOut, PlateCorrection, SimilarDetection,
                       VehicleSummary)

router = APIRouter(prefix="/api/v1", tags=["Detections"])

ANOMALY_TITLES = {
    "stopped_vehicle": "Vehicle stopped where stopping is not allowed",
    "wrong_way": "Wrong-way driving",
    "sudden_decel": "Sudden hard braking",
    "collision_proxy": "Possible collision",
}
# Two pictures of one vehicle from two cameras score this much or more 9 times in 10, and pictures of two different
# vehicles about 1 time in 200 (docs/report/results/vehicle_details.json)
SIMILARITY = 0.5
DETECTION_COUNT_CAP = 10_000      # list totals stop here ("10,000+"), see common.paginate


def _ensure_enabled(db: Session, camera_id: uuid.UUID) -> None:
    """A disabled camera is not monitored. (Edge sync still accepts what was recorded before it was disabled.)"""
    cam = db.get(Camera, camera_id)
    if cam is not None and not cam.enabled:
        raise HTTPException(status.HTTP_403_FORBIDDEN, "This camera is disabled")


def ingest_detection(db: Session, body: DetectionIngest, *, source: str = "live") -> tuple[Detection, bool]:
    """Insert one detection and run the rule engine. Raises IntegrityError on duplicate client_event_id."""
    cam = db.get(Camera, body.camera_id)
    if cam is None:
        raise HTTPException(status.HTTP_404_NOT_FOUND, f"Camera {body.camera_id} not found")
    zone = db.get(Zone, cam.zone_id)
    plate = normalize_plate(body.plate)
    emb = None
    if body.embedding:
        v = np.asarray(body.embedding, dtype=np.float32)
        n = float(np.linalg.norm(v))
        emb = (v / n).tolist() if n > 0 else None
    det = Detection(
        camera_id=cam.id, zone_id=cam.zone_id, plate=plate, plate_raw=body.plate,
        plate_confidence=body.plate_confidence, vehicle_confidence=body.vehicle_confidence,
        vehicle_type=body.vehicle_type, vehicle_type_confidence=body.vehicle_type_confidence,
        color=body.color, color_confidence=body.color_confidence, make=body.make, model=body.model,
        model_confidence=body.model_confidence, body_type=body.body_type, body_type_confidence=body.body_type_confidence,
        vehicle_bbox=body.vehicle_bbox.model_dump() if body.vehicle_bbox else None,
        plate_bbox=body.plate_bbox.model_dump() if body.plate_bbox else None,
        snapshot_path=save_b64_jpeg("detections", body.snapshot_b64),
        plate_crop_path=save_b64_jpeg("plates", body.plate_crop_b64),
        embedding=emb, embedding_version=body.embedding_version if emb else None, track_id=body.track_id, source=source, client_event_id=body.client_event_id,
        detected_at=body.detected_at if body.detected_at.tzinfo else body.detected_at.replace(tzinfo=timezone.utc),
    )
    db.add(det)
    db.flush()
    det.camera, det.zone = cam, zone
    plate_ok = trusted_plate_of(det, zone)
    det.gate_event = gate_rules(db, det, cam, zone, plate_ok)
    hit = run_detection_rules(db, det, cam, zone)
    if plate_ok:
        circling_rule(db, det, cam, zone, plate_ok)
    safety.join_vehicle(db, det, cam, zone)
    safety.look_rules(db, det, cam, zone, plate_ok)
    if source == "live":
        cam.last_seen_at = datetime.now(timezone.utc)
        if cam.health_status != CameraHealth.ONLINE:
            cam.health_status = CameraHealth.ONLINE
            audit.record(db, "camera.health_changed", resource_type="camera", resource_id=cam.id, actor_role="system",
                         details={"status": "online", "detail": "sent a detection"})
            hub.publish("camera.health", {"camera_id": str(cam.id), "name": cam.name, "status": "online"},
                        zone_id=cam.zone_id)
    return det, hit


@router.post("/ingest/detections", response_model=DetectionOut, status_code=201,
             summary="Vision worker -> API: publish one vehicle detection")
def ingest(body: DetectionIngest, device: IngestDevice = Depends(require_ingest_token), db: Session = DB):
    device.ensure_camera(body.camera_id)
    _ensure_enabled(db, body.camera_id)
    try:
        det, hit = ingest_detection(db, body, source=body.source or "live")
        db.commit()
    except IntegrityError:
        db.rollback()
        raise HTTPException(status.HTTP_409_CONFLICT, "Duplicate client_event_id")
    data = detection_dict(det, watchlist_hit=hit)
    hub.publish("detection.created", _json(data), zone_id=det.zone_id)
    if det.gate_event is not None:
        publish_event(det.gate_event)
    return data


@router.post("/ingest/anomalies", status_code=201,
             summary="Behavior engine (Model 2) -> API: raise an anomaly alert")
def ingest_anomaly(body: AnomalyIngest, device: IngestDevice = Depends(require_ingest_token), db: Session = DB):
    device.ensure_camera(body.camera_id)
    _ensure_enabled(db, body.camera_id)
    cam = db.get(Camera, body.camera_id)
    if cam is None:
        raise HTTPException(status.HTTP_404_NOT_FOUND, "Camera not found")
    if body.client_event_id:
        known = db.scalar(select(Alert.id).where(Alert.alert_type.in_(safety.INCIDENTS), Alert.zone_id == cam.zone_id,
                                                 or_(Alert.details["client_event_id"].astext == body.client_event_id,
                                                     Alert.details["reports"].contains([body.client_event_id]))))
        if known:
            return {"alert_id": str(known)}
    zone = db.get(Zone, cam.zone_id)
    when = body.occurred_at if body.occurred_at.tzinfo else body.occurred_at.replace(tzinfo=timezone.utc)
    if body.event_type == "accident_update":
        alert = safety.update_accident(db, cam, str(body.details.get("accident")), body.details.get("vehicles") or [])
        db.commit()
        return {"alert_id": str(alert.id) if alert else None}
    tracks = [int(t) for t in body.details.get("track_ids") or ([] if body.track_id is None else [body.track_id])]
    details = {**body.details, "client_event_id": body.client_event_id, "event_type": body.event_type, "camera": cam.name,
               "camera_id": str(cam.id), "track_id": body.track_id, "track_ids": tracks, "confidence": body.confidence,
               "occurred_at": when.isoformat(), "snapshot_path": save_b64_jpeg("anomalies", body.snapshot_b64)}
    if body.event_type == "accident":
        details["pictures"] = [save_b64_jpeg("anomalies", p) for p in body.pictures_b64]
        details["reports"] = [body.client_event_id]
        alert = safety.report_accident(db, cam, zone, when, details)
    else:
        title = ANOMALY_TITLES.get(body.event_type, body.event_type.replace("_", " ").capitalize())
        vehicles = safety.known_vehicles(db, cam, zone, tracks, when)
        plate = normalize_plate(body.plate) or (vehicles[0]["plate"] if len(vehicles) == 1 else None)
        alert = raise_alert(db, alert_type=AlertType.ANOMALY, severity=body.severity, title=f"{title} at {cam.name}",
                            zone_id=cam.zone_id, plate=plate, details={**details, "vehicles": vehicles})
    db.commit()
    return {"alert_id": str(alert.id)}


def record_plate_search(db: Session, user: User, plate: str, reason: str | None, request: Request) -> None:
    """Every search for one plate is in the audit log. Operators must also say why they search."""
    reason = (reason or "").strip()
    if user.role == Role.OPERATOR and len(reason) < 5:
        raise HTTPException(status.HTTP_422_UNPROCESSABLE_CONTENT, "Say why you are searching for this plate")
    audit.record(db, "vehicle.searched", actor=user, resource_type="plate", resource_id=normalize_plate(plate),
                 details={"reason": reason[:300] or None}, request=request)
    db.commit()


@router.get("/detections", summary="Search detections (plate, zone, camera, type, colour, time range)")
def list_detections(
    request: Request,
    plate: str | None = None, zone_id: uuid.UUID | None = None, camera_id: uuid.UUID | None = None,
    vehicle_type: str | None = None, color: str | None = None, make: str | None = None, model: str | None = None,
    body_type: str | None = None, has_plate: bool | None = None,
    since: datetime | None = None, until: datetime | None = None,
    reason: str | None = Query(None, max_length=300, description="Why this plate is searched; operators must give it"),
    page: int = 1, page_size: int = Query(25, le=200),
    user: User = Depends(require("live.view")), db: Session = DB,
):
    stmt = select(Detection).order_by(Detection.detected_at.desc())
    scope = zone_scope(user)
    if scope is not None:
        stmt = stmt.where(Detection.zone_id.in_(scope))
    if plate:
        record_plate_search(db, user, plate, reason, request)
        p = normalize_plate(plate)
        stmt = stmt.where(Detection.plate.like(f"%{p}%"))
    if zone_id:
        stmt = stmt.where(Detection.zone_id == zone_id)
    if camera_id:
        stmt = stmt.where(Detection.camera_id == camera_id)
    if vehicle_type:
        stmt = stmt.where(Detection.vehicle_type.ilike(vehicle_type))
    if color:
        stmt = stmt.where(Detection.color.ilike(color))
    for column, value in ((Detection.make, make), (Detection.model, model), (Detection.body_type, body_type)):
        if value:
            stmt = stmt.where(func.lower(column) == value.lower())
    if has_plate is True:
        stmt = stmt.where(Detection.plate.is_not(None))
    elif has_plate is False:
        stmt = stmt.where(Detection.plate.is_(None))
    if since:
        stmt = stmt.where(Detection.detected_at >= since)
    if until:
        stmt = stmt.where(Detection.detected_at <= until)
    return paginate(db, stmt, page, page_size, detection_dict, count_cap=DETECTION_COUNT_CAP)


@router.get("/detections/describe", response_model=DescriptionSearch,
            summary='Search by description, such as "red Mehran near Gate 2 last night"')
def describe_detections(request: Request, text: str = Query(..., min_length=3, max_length=200), limit: int = Query(60, ge=1, le=200),
                        user: User = Depends(require("vehicles.search")), db: Session = DB):
    scope = zone_scope(user)
    d = describe.understand(db, text, scope)
    found = describe.search(db, d, scope, limit)
    audit.record(db, "vehicle.described", actor=user, resource_type="search", details={"text": text, "results": len(found)},
                 request=request)
    db.commit()
    return {"understood": d, "items": [{"detection": detection_dict(x), "full_match": full} for x, full in found]}


@router.get("/detections/{detection_id}", response_model=DetectionOut)
def get_detection(detection_id: uuid.UUID, user: User = Depends(require("live.view")), db: Session = DB):
    d = db.get(Detection, detection_id)
    if d is None:
        raise HTTPException(status.HTTP_404_NOT_FOUND, "Detection not found")
    ensure_zone_access(user, d.zone_id)
    return detection_dict(d)


@router.post("/detections/{detection_id}/plate", response_model=DetectionOut,
             summary="Correct a misread plate (alerts and the gate log follow)")
def correct_detection(detection_id: uuid.UUID, body: PlateCorrection, request: Request,
                      user: User = Depends(require("plates.correct")), db: Session = DB):
    d = db.get(Detection, detection_id, with_for_update={"of": Detection})
    if d is None:
        raise HTTPException(status.HTTP_404_NOT_FOUND, "Detection not found")
    ensure_zone_access(user, d.zone_id)
    plate, before = validate_plate(body.plate), d.plate
    if plate == before:
        raise HTTPException(status.HTTP_409_CONFLICT, "The detection already has this plate")
    changed, hit = correct_plate(db, d, plate, user)
    audit.record(db, "detection.plate_corrected", actor=user, resource_type="detection", resource_id=d.id,
                 details={"from": before, "to": plate, "alerts_closed": sum(a.status == AlertStatus.CLOSED for a in changed)},
                 request=request)
    db.commit()
    data = detection_dict(d, watchlist_hit=hit)
    hub.publish("detection.updated", _json(data), zone_id=d.zone_id)
    for a in changed:
        hub.publish("alert.updated", _json(alert_dict(a)), zone_id=a.zone_id)
    if d.gate_event is not None:
        publish_event(d.gate_event)
    return data


@router.get("/detections/{detection_id}/similar", response_model=list[SimilarDetection],
            summary="Re-ID: find the same physical vehicle on other cameras by appearance")
def similar_detections(
    detection_id: uuid.UUID, hours: int = Query(24, ge=1, le=720), threshold: float = Query(SIMILARITY, ge=0, le=1),
    limit: int = Query(10, ge=1, le=50), user: User = Depends(require("vehicles.search")), db: Session = DB,
):
    d = db.get(Detection, detection_id)
    if d is None:
        raise HTTPException(status.HTTP_404_NOT_FOUND, "Detection not found")
    ensure_zone_access(user, d.zone_id)
    if not d.embedding:
        raise HTTPException(status.HTTP_422_UNPROCESSABLE_CONTENT, "This detection has no appearance embedding")
    start = d.detected_at - timedelta(hours=hours)
    end = d.detected_at + timedelta(hours=hours)
    stmt = select(Detection).where(Detection.id != d.id, Detection.embedding.is_not(None),
                                   Detection.embedding_version.is_not_distinct_from(d.embedding_version),
                                   Detection.detected_at.between(start, end))
    scope = zone_scope(user)
    if scope is not None:
        stmt = stmt.where(Detection.zone_id.in_(scope))
    cands = db.scalars(stmt.order_by(Detection.detected_at.desc()).limit(20000)).all()
    if not cands:
        return []
    q = np.asarray(d.embedding, dtype=np.float32)
    mat = np.asarray([c.embedding for c in cands], dtype=np.float32)
    sims = mat @ q                                   # embeddings are L2-normalised: dot = cosine
    order = np.argsort(-sims)
    out = []
    seen_tracks: set[tuple] = set()
    for i in order:
        if sims[i] < threshold or len(out) >= limit:
            break
        c = cands[int(i)]
        key = (c.camera_id, c.track_id) if c.track_id is not None else (c.id,)
        if c.camera_id == d.camera_id and c.track_id is not None and c.track_id == d.track_id:
            continue                                 # same tracked object, not a re-identification
        if key in seen_tracks:
            continue
        seen_tracks.add(key)
        out.append({"detection": detection_dict(c), "similarity": round(float(sims[i]), 4)})
    audit.record(db, "reid.search", actor=user, resource_type="detection", resource_id=d.id,
                 details={"matches": len(out), "threshold": threshold})
    db.commit()
    return out


def _sightings(db: Session, user: User, plate: str, hours: int) -> list[Detection]:
    """Oldest first; the newest 1,000 if there are more."""
    since = datetime.now(timezone.utc) - timedelta(hours=hours)
    stmt = select(Detection).where(Detection.plate == plate, Detection.detected_at >= since)
    scope = zone_scope(user)
    if scope is not None:
        stmt = stmt.where(Detection.zone_id.in_(scope))
    return db.scalars(stmt.order_by(Detection.detected_at.desc()).limit(1000)).all()[::-1]


@router.get("/vehicles/{plate}/path", summary="Cross-camera travel path of a plate (chronological sightings)")
def vehicle_path(plate: str, request: Request, hours: int = Query(24, ge=1, le=720),
                 reason: str | None = Query(None, max_length=300, description="Operators must give it"),
                 user: User = Depends(require("vehicles.search")), db: Session = DB):
    record_plate_search(db, user, plate, reason, request)
    return [{"detection_id": r.id, "detected_at": r.detected_at, "camera_id": r.camera_id,
             "camera_name": r.camera.name, "zone_name": r.zone.name, "lat": r.camera.lat, "lng": r.camera.lng,
             "snapshot_url": detection_dict(r)["snapshot_url"]} for r in _sightings(db, user, normalize_plate(plate), hours)]


@router.get("/vehicles/{plate}", response_model=VehicleSummary,
            summary="Everything about one plate: registration record, watchlist entry and sightings")
def vehicle_summary(plate: str, request: Request, hours: int = Query(168, ge=1, le=720),
                    reason: str | None = Query(None, max_length=300, description="Operators must give it"),
                    user: User = Depends(require("vehicles.search")), db: Session = DB):
    p = validate_plate(plate)
    record_plate_search(db, user, p, reason, request)
    entry = active_watch_entry(db, p)
    return {"plate": p, "plate_display": display_plate(p),
            "registry": db.scalar(select(RegistryVehicle).where(RegistryVehicle.plate == p)),     # never the owner
            "watchlist_reason": entry.reason if entry else None,
            "sightings": [{**detection_dict(r, entry is not None), "lat": r.camera.lat, "lng": r.camera.lng}
                          for r in _sightings(db, user, p, hours)]}
