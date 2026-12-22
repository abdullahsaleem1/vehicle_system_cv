"""FR-02 / FR-16 / FR-17 / FR-18: detection ingest, live feed, search and Re-ID matching."""
from __future__ import annotations

import uuid
from datetime import datetime, timedelta, timezone

import numpy as np
from fastapi import APIRouter, Depends, HTTPException, Query, status
from sqlalchemy import select
from sqlalchemy.exc import IntegrityError
from sqlalchemy.orm import Session

from .. import audit
from ..common import normalize_plate, paginate
from ..db import DB
from ..deps import IngestDevice, ensure_zone_access, require, require_ingest_token, zone_scope
from ..gates import circling_rule, gate_rules, publish_event
from ..logic import (_json, detection_dict, raise_alert, run_detection_rules, save_b64_jpeg,
                     trusted_plate_of)
from ..models import AlertType, Camera, CameraHealth, Detection, User, Zone
from ..realtime import hub
from ..schemas import AnomalyIngest, DetectionIngest, DetectionOut, SimilarDetection

router = APIRouter(prefix="/api/v1", tags=["Detections"])

ANOMALY_TITLES = {
    "stopped_vehicle": "Vehicle stopped in lane",
    "wrong_way": "Wrong-way driving",
    "sudden_decel": "Sudden hard braking",
    "collision_proxy": "Possible collision",
}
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
        color=body.color, color_confidence=body.color_confidence,
        vehicle_bbox=body.vehicle_bbox.model_dump() if body.vehicle_bbox else None,
        plate_bbox=body.plate_bbox.model_dump() if body.plate_bbox else None,
        snapshot_path=save_b64_jpeg("detections", body.snapshot_b64),
        plate_crop_path=save_b64_jpeg("plates", body.plate_crop_b64),
        embedding=emb, track_id=body.track_id, source=source, client_event_id=body.client_event_id,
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
    if source == "live":
        cam.last_seen_at = datetime.now(timezone.utc)
        if cam.health_status != CameraHealth.ONLINE:
            cam.health_status = CameraHealth.ONLINE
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
    snap = save_b64_jpeg("anomalies", body.snapshot_b64)
    title = ANOMALY_TITLES.get(body.event_type, body.event_type.replace("_", " ").capitalize())
    alert = raise_alert(db, alert_type=AlertType.ANOMALY, severity=body.severity, title=f"{title} at {cam.name}",
                        zone_id=cam.zone_id, details={"event_type": body.event_type, "camera": cam.name,
                                                      "track_id": body.track_id, "confidence": body.confidence,
                                                      "occurred_at": body.occurred_at.isoformat(),
                                                      "snapshot_path": snap, **body.details})
    db.commit()
    return {"alert_id": str(alert.id)}


@router.get("/detections", summary="Search detections (plate, zone, camera, type, colour, time range)")
def list_detections(
    plate: str | None = None, zone_id: uuid.UUID | None = None, camera_id: uuid.UUID | None = None,
    vehicle_type: str | None = None, color: str | None = None, has_plate: bool | None = None,
    since: datetime | None = None, until: datetime | None = None,
    page: int = 1, page_size: int = Query(25, le=200),
    user: User = Depends(require("live.view")), db: Session = DB,
):
    stmt = select(Detection).order_by(Detection.detected_at.desc())
    scope = zone_scope(user)
    if scope is not None:
        stmt = stmt.where(Detection.zone_id.in_(scope))
    if plate:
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
    if has_plate is True:
        stmt = stmt.where(Detection.plate.is_not(None))
    elif has_plate is False:
        stmt = stmt.where(Detection.plate.is_(None))
    if since:
        stmt = stmt.where(Detection.detected_at >= since)
    if until:
        stmt = stmt.where(Detection.detected_at <= until)
    return paginate(db, stmt, page, page_size, detection_dict, count_cap=DETECTION_COUNT_CAP)


@router.get("/detections/{detection_id}", response_model=DetectionOut)
def get_detection(detection_id: uuid.UUID, user: User = Depends(require("live.view")), db: Session = DB):
    d = db.get(Detection, detection_id)
    if d is None:
        raise HTTPException(status.HTTP_404_NOT_FOUND, "Detection not found")
    ensure_zone_access(user, d.zone_id)
    return detection_dict(d)


@router.get("/detections/{detection_id}/similar", response_model=list[SimilarDetection],
            summary="Re-ID: find the same physical vehicle on other cameras by appearance")
def similar_detections(
    detection_id: uuid.UUID, hours: int = Query(24, ge=1, le=720), threshold: float = Query(0.75, ge=0, le=1),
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
                                   Detection.detected_at.between(start, end))
    scope = zone_scope(user)
    if scope is not None:
        stmt = stmt.where(Detection.zone_id.in_(scope))
    cands = db.scalars(stmt.limit(20000)).all()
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


@router.get("/vehicles/{plate}/path", summary="Cross-camera travel path of a plate (chronological sightings)")
def vehicle_path(plate: str, hours: int = Query(24, ge=1, le=720), user: User = Depends(require("vehicles.search")),
                 db: Session = DB):
    p = normalize_plate(plate)
    since = datetime.now(timezone.utc) - timedelta(hours=hours)
    stmt = select(Detection).where(Detection.plate == p, Detection.detected_at >= since).order_by(Detection.detected_at)
    scope = zone_scope(user)
    if scope is not None:
        stmt = stmt.where(Detection.zone_id.in_(scope))
    rows = db.scalars(stmt.limit(1000)).all()
    return [{"detection_id": r.id, "detected_at": r.detected_at, "camera_id": r.camera_id,
             "camera_name": r.camera.name, "zone_name": r.zone.name, "lat": r.camera.lat, "lng": r.camera.lng,
             "snapshot_url": detection_dict(r)["snapshot_url"]} for r in rows]
