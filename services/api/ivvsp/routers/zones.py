"""FR-03: surveillance zones, camera devices, stream checks and device health."""
from __future__ import annotations

import concurrent.futures
import uuid
from datetime import datetime, timezone
from pathlib import Path

from fastapi import APIRouter, Depends, HTTPException, Request, status
from sqlalchemy import func, select
from sqlalchemy.orm import Session

from .. import audit
from ..common import polygon_center
from ..config import REPO_ROOT
from ..db import DB
from ..deps import ensure_zone_access, require_admin, require_ingest_token, require_super, zone_scope
from ..models import Camera, CameraHealth, User, Zone
from ..realtime import hub
from ..schemas import (CameraIn, CameraOut, CameraUpdate, Heartbeat, Message, StreamCheck, StreamUrlCheck, ZoneIn,
                       ZoneOut, ZoneUpdate)

router = APIRouter(prefix="/api/v1", tags=["Zones & Cameras"])


def _zone_out(db: Session, z: Zone) -> ZoneOut:
    n = db.scalar(select(func.count()).select_from(Camera).where(Camera.zone_id == z.id)) or 0
    out = ZoneOut.model_validate(z)
    out.camera_count = n
    return out


# ------------------------------------------------------------------ zones
@router.get("/zones", response_model=list[ZoneOut], summary="List zones visible to the caller")
def list_zones(user: User = Depends(require_admin), db: Session = DB):
    stmt = select(Zone).order_by(Zone.name)
    scope = zone_scope(user)
    if scope is not None:
        stmt = stmt.where(Zone.id == scope)
    return [_zone_out(db, z) for z in db.scalars(stmt).all()]


@router.post("/zones", response_model=ZoneOut, status_code=201, summary="Create a zone from a GeoJSON polygon")
def create_zone(body: ZoneIn, request: Request, actor: User = Depends(require_super), db: Session = DB):
    if db.scalar(select(Zone.id).where(func.lower(Zone.name) == body.name.lower())):
        raise HTTPException(status.HTTP_409_CONFLICT, "A zone with this name already exists")
    lat, lng = polygon_center(body.boundary)
    z = Zone(name=body.name, description=body.description, city=body.city, boundary=body.boundary,
             center_lat=lat, center_lng=lng, alert_thresholds=body.alert_thresholds)
    db.add(z)
    db.flush()
    audit.record(db, "zone.created", actor=actor, resource_type="zone", resource_id=z.id,
                 details={"name": z.name}, request=request)
    db.commit()
    hub.publish("zone.created", {"id": str(z.id), "name": z.name}, zone_id=z.id)
    return _zone_out(db, z)


@router.get("/zones/{zone_id}", response_model=ZoneOut)
def get_zone(zone_id: uuid.UUID, user: User = Depends(require_admin), db: Session = DB):
    z = db.get(Zone, zone_id)
    if z is None:
        raise HTTPException(status.HTTP_404_NOT_FOUND, "Zone not found")
    ensure_zone_access(user, z.id)
    return _zone_out(db, z)


@router.patch("/zones/{zone_id}", response_model=ZoneOut, summary="Edit a zone, its boundary or alert thresholds")
def update_zone(zone_id: uuid.UUID, body: ZoneUpdate, request: Request, actor: User = Depends(require_super),
                db: Session = DB):
    z = db.get(Zone, zone_id)
    if z is None:
        raise HTTPException(status.HTTP_404_NOT_FOUND, "Zone not found")
    changes = body.model_dump(exclude_unset=True)
    if "boundary" in changes and changes["boundary"] is not None:
        z.center_lat, z.center_lng = polygon_center(changes["boundary"])
    for k, v in changes.items():
        if v is not None:
            setattr(z, k, v)
    audit.record(db, "zone.updated", actor=actor, resource_type="zone", resource_id=z.id,
                 details={k: v for k, v in changes.items() if k != "boundary"}, request=request)
    db.commit()
    return _zone_out(db, z)


@router.delete("/zones/{zone_id}", response_model=Message)
def delete_zone(zone_id: uuid.UUID, request: Request, actor: User = Depends(require_super),
                db: Session = DB):
    z = db.get(Zone, zone_id)
    if z is None:
        raise HTTPException(status.HTTP_404_NOT_FOUND, "Zone not found")
    if db.scalar(select(func.count()).select_from(Camera).where(Camera.zone_id == z.id)):
        raise HTTPException(status.HTTP_409_CONFLICT, "Move or delete this zone's cameras first")
    db.delete(z)
    audit.record(db, "zone.deleted", actor=actor, resource_type="zone", resource_id=zone_id,
                 details={"name": z.name}, request=request)
    db.commit()
    return Message(detail="Zone deleted")


# ------------------------------------------------------------------ cameras
@router.get("/cameras", response_model=list[CameraOut], summary="List cameras (optionally per zone)")
def list_cameras(zone_id: uuid.UUID | None = None, user: User = Depends(require_admin),
                 db: Session = DB):
    stmt = select(Camera).order_by(Camera.name)
    scope = zone_scope(user)
    if scope is not None:
        stmt = stmt.where(Camera.zone_id == scope)
    if zone_id:
        stmt = stmt.where(Camera.zone_id == zone_id)
    return db.scalars(stmt).all()


@router.post("/cameras", response_model=CameraOut, status_code=201, summary="Register a camera in a zone")
def create_camera(body: CameraIn, request: Request, actor: User = Depends(require_super),
                  db: Session = DB):
    if db.get(Zone, body.zone_id) is None:
        raise HTTPException(status.HTTP_404_NOT_FOUND, "Zone not found")
    cam = Camera(**body.model_dump(), health_status=CameraHealth.OFFLINE)
    db.add(cam)
    db.flush()
    audit.record(db, "camera.created", actor=actor, resource_type="camera", resource_id=cam.id,
                 details={"name": cam.name, "zone_id": cam.zone_id}, request=request)
    db.commit()
    hub.publish("camera.health", {"camera_id": str(cam.id), "name": cam.name, "status": cam.health_status.value},
                zone_id=cam.zone_id)
    return cam


@router.get("/cameras/{camera_id}", response_model=CameraOut)
def get_camera(camera_id: uuid.UUID, user: User = Depends(require_admin), db: Session = DB):
    cam = db.get(Camera, camera_id)
    if cam is None:
        raise HTTPException(status.HTTP_404_NOT_FOUND, "Camera not found")
    ensure_zone_access(user, cam.zone_id)
    return cam


@router.patch("/cameras/{camera_id}", response_model=CameraOut)
def update_camera(camera_id: uuid.UUID, body: CameraUpdate, request: Request, actor: User = Depends(require_super),
                  db: Session = DB):
    cam = db.get(Camera, camera_id)
    if cam is None:
        raise HTTPException(status.HTTP_404_NOT_FOUND, "Camera not found")
    changes = body.model_dump(exclude_unset=True)
    if changes.get("zone_id") and db.get(Zone, changes["zone_id"]) is None:
        raise HTTPException(status.HTTP_404_NOT_FOUND, "Zone not found")
    for k, v in changes.items():
        setattr(cam, k, v)
    audit.record(db, "camera.updated", actor=actor, resource_type="camera", resource_id=cam.id, details=changes,
                 request=request)
    db.commit()
    return cam


@router.delete("/cameras/{camera_id}", response_model=Message)
def delete_camera(camera_id: uuid.UUID, request: Request, actor: User = Depends(require_super),
                  db: Session = DB):
    cam = db.get(Camera, camera_id)
    if cam is None:
        raise HTTPException(status.HTTP_404_NOT_FOUND, "Camera not found")
    cam.enabled = False   # soft-delete: detections keep their foreign key
    cam.health_status = CameraHealth.OFFLINE
    audit.record(db, "camera.disabled", actor=actor, resource_type="camera", resource_id=cam.id, request=request)
    db.commit()
    return Message(detail="Camera disabled")


def _probe_stream(url: str) -> StreamCheck:
    import cv2  # local import: only needed for stream checks

    src = url
    if "://" not in url:
        p = Path(url)
        if not p.is_absolute():
            p = REPO_ROOT / p
        if not p.exists():
            return StreamCheck(reachable=False, detail=f"File not found: {url}")
        src = str(p)
    cap = cv2.VideoCapture(src)
    try:
        if not cap.isOpened():
            return StreamCheck(reachable=False, detail="Stream could not be opened")
        ok, frame = cap.read()
        if not ok or frame is None:
            return StreamCheck(reachable=False, detail="Connected but no frame was received")
        return StreamCheck(reachable=True, detail="Stream is reachable", width=frame.shape[1],
                           height=frame.shape[0], fps=round(cap.get(cv2.CAP_PROP_FPS) or 0, 2) or None)
    finally:
        cap.release()


@router.post("/cameras/check-url", response_model=StreamCheck,
             summary="Verify a stream URL before the camera is registered")
def check_stream_url(body: StreamUrlCheck, request: Request, actor: User = Depends(require_super), db: Session = DB):
    with concurrent.futures.ThreadPoolExecutor(max_workers=1) as pool:
        try:
            result = pool.submit(_probe_stream, body.stream_url).result(timeout=15)
        except concurrent.futures.TimeoutError:
            result = StreamCheck(reachable=False, detail="Timed out after 15 seconds")
    audit.record(db, "camera.stream_checked", actor=actor, resource_type="stream",
                 details={"url": body.stream_url, "reachable": result.reachable}, request=request)
    db.commit()
    return result


@router.post("/cameras/{camera_id}/check", response_model=StreamCheck, summary="Verify stream connectivity")
def check_camera(camera_id: uuid.UUID, request: Request, actor: User = Depends(require_super),
                 db: Session = DB):
    cam = db.get(Camera, camera_id)
    if cam is None:
        raise HTTPException(status.HTTP_404_NOT_FOUND, "Camera not found")
    with concurrent.futures.ThreadPoolExecutor(max_workers=1) as pool:
        try:
            result = pool.submit(_probe_stream, cam.stream_url).result(timeout=15)
        except concurrent.futures.TimeoutError:
            result = StreamCheck(reachable=False, detail="Timed out after 15 seconds")
    if not result.reachable:
        cam.health_status = CameraHealth.OFFLINE
    audit.record(db, "camera.stream_checked", actor=actor, resource_type="camera", resource_id=cam.id,
                 details={"reachable": result.reachable, "detail": result.detail}, request=request)
    db.commit()
    return result


@router.get("/ingest/cameras", response_model=list[CameraOut], dependencies=[Depends(require_ingest_token)],
            summary="Vision worker / edge agent: enabled cameras and their stream sources")
def worker_cameras(edge: bool | None = None, db: Session = DB):
    stmt = select(Camera).where(Camera.enabled.is_(True)).order_by(Camera.name)
    if edge is not None:
        stmt = stmt.where(Camera.is_edge.is_(edge))
    return db.scalars(stmt).all()


@router.post("/cameras/{camera_id}/heartbeat", response_model=Message, dependencies=[Depends(require_ingest_token)],
             summary="Device health heartbeat from the vision worker / edge agent")
def heartbeat(camera_id: uuid.UUID, body: Heartbeat, db: Session = DB):
    cam = db.get(Camera, camera_id)
    if cam is None:
        raise HTTPException(status.HTTP_404_NOT_FOUND, "Camera not found")
    changed = cam.health_status != body.status
    cam.health_status = body.status
    cam.last_seen_at = datetime.now(timezone.utc)
    if body.fps is not None:
        cam.fps = body.fps
    if body.status == CameraHealth.OFFLINE:
        cam.preview_port = None                    # worker stopped: no live preview any more
    elif body.preview_port is not None:
        cam.preview_port = body.preview_port
    if changed:
        audit.record(db, "camera.health_changed", resource_type="camera", resource_id=cam.id, actor_role="system",
                     details={"status": body.status.value, "detail": body.detail})
    db.commit()
    if changed:
        hub.publish("camera.health", {"camera_id": str(cam.id), "name": cam.name, "status": body.status.value,
                                      "fps": cam.fps, "preview_port": cam.preview_port}, zone_id=cam.zone_id)
    return Message(detail="ok")
