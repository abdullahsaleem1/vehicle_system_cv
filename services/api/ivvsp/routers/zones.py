"""FR-03: surveillance zones, camera devices, stream checks and device health."""
from __future__ import annotations

import concurrent.futures
import hashlib
import hmac
import re
import secrets
import time
import uuid
from datetime import datetime, timezone
from pathlib import Path

from fastapi import APIRouter, Depends, HTTPException, Request, status
from sqlalchemy import func, select, update
from sqlalchemy.orm import Session

from .. import audit
from ..common import polygon_center
from ..config import REPO_ROOT
from ..db import DB
from ..deps import (IngestDevice, can, ensure_zone_access, hash_device_key, require, require_ingest_token, require_staff,
                    zone_scope)
from ..models import Camera, CameraHealth, DeviceKey, Gate, GateDirection, Role, Society, User, Zone
from ..realtime import hub
from ..safety import false_accidents
from ..schemas import (CameraIn, CameraOut, CameraUpdate, DeviceKeyCreated, DeviceKeyIn, DeviceKeyOut, Heartbeat,
                       Message, PreviewLink, StreamCheck, StreamUrlCheck, ZoneIn, ZoneOut, ZoneUpdate, WatchedCamera)

router = APIRouter(prefix="/api/v1", tags=["Zones & Cameras"])

PREVIEW_LINK_SECONDS = 60      # time to open the stream; an open stream keeps playing


def _zone_out(db: Session, z: Zone) -> ZoneOut:
    n = db.scalar(select(func.count()).select_from(Camera).where(Camera.zone_id == z.id)) or 0
    out = ZoneOut.model_validate(z)
    out.camera_count = n
    return out


# ------------------------------------------------------------------ zones
@router.get("/zones", response_model=list[ZoneOut], summary="List zones visible to the caller")
def list_zones(user: User = Depends(require_staff), db: Session = DB):
    stmt = select(Zone).order_by(Zone.name)
    scope = zone_scope(user)
    if scope is not None:
        stmt = stmt.where(Zone.id.in_(scope))
    return [_zone_out(db, z) for z in db.scalars(stmt).all()]


@router.post("/zones", response_model=ZoneOut, status_code=201, summary="Create a zone from a GeoJSON polygon")
def create_zone(body: ZoneIn, request: Request, actor: User = Depends(require("sites.manage")), db: Session = DB):
    society_id = body.society_id
    if actor.role != Role.SUPER_ADMIN:
        if actor.role != Role.SOCIETY_ADMIN or actor.society_id is None or society_id not in (None, actor.society_id):
            raise HTTPException(status.HTTP_403_FORBIDDEN, "You can add zones only to your own society")
        society_id = actor.society_id
    if society_id is not None and db.get(Society, society_id) is None:
        raise HTTPException(status.HTTP_404_NOT_FOUND, "Society not found")
    if db.scalar(select(Zone.id).where(func.lower(Zone.name) == body.name.lower())):
        raise HTTPException(status.HTTP_409_CONFLICT, "A zone with this name already exists")
    lat, lng = polygon_center(body.boundary)
    z = Zone(name=body.name, society_id=society_id, description=body.description, city=body.city, boundary=body.boundary,
             center_lat=lat, center_lng=lng, alert_thresholds=body.alert_thresholds)
    db.add(z)
    db.flush()
    audit.record(db, "zone.created", actor=actor, resource_type="zone", resource_id=z.id,
                 details={"name": z.name}, request=request)
    db.commit()
    hub.publish("zone.created", {"id": str(z.id), "name": z.name}, zone_id=z.id)
    return _zone_out(db, z)


@router.get("/zones/{zone_id}", response_model=ZoneOut)
def get_zone(zone_id: uuid.UUID, user: User = Depends(require_staff), db: Session = DB):
    z = db.get(Zone, zone_id)
    if z is None:
        raise HTTPException(status.HTTP_404_NOT_FOUND, "Zone not found")
    ensure_zone_access(user, z.id)
    return _zone_out(db, z)


@router.patch("/zones/{zone_id}", response_model=ZoneOut, summary="Edit a zone, its boundary or alert thresholds")
def update_zone(zone_id: uuid.UUID, body: ZoneUpdate, request: Request, actor: User = Depends(require("sites.manage")),
                db: Session = DB):
    z = db.get(Zone, zone_id)
    if z is None:
        raise HTTPException(status.HTTP_404_NOT_FOUND, "Zone not found")
    ensure_zone_access(actor, z.id)
    changes = body.model_dump(exclude_unset=True)
    if changes.get("society_id") and changes["society_id"] != z.society_id:
        if actor.role != Role.SUPER_ADMIN:
            raise HTTPException(status.HTTP_403_FORBIDDEN, "Only the platform owner can move a zone to another society")
        if db.get(Society, changes["society_id"]) is None:
            raise HTTPException(status.HTTP_404_NOT_FOUND, "Society not found")
        if db.scalar(select(Gate.id).where(Gate.zone_id == z.id).limit(1)):
            raise HTTPException(status.HTTP_409_CONFLICT, "A zone with gates cannot move: its visits belong to the society")
        db.execute(update(User).where(User.zone_id == z.id, User.role != Role.CITIZEN)
                   .values(society_id=changes["society_id"]))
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
def delete_zone(zone_id: uuid.UUID, request: Request, actor: User = Depends(require("sites.manage")),
                db: Session = DB):
    z = db.get(Zone, zone_id)
    if z is None:
        raise HTTPException(status.HTTP_404_NOT_FOUND, "Zone not found")
    ensure_zone_access(actor, z.id)
    if (db.scalar(select(func.count()).select_from(Camera).where(Camera.zone_id == z.id))
            or db.scalar(select(Gate.id).where(Gate.zone_id == z.id).limit(1))):
        raise HTTPException(status.HTTP_409_CONFLICT, "This zone still has cameras or gates")
    db.delete(z)
    audit.record(db, "zone.deleted", actor=actor, resource_type="zone", resource_id=zone_id,
                 details={"name": z.name}, request=request)
    db.commit()
    return Message(detail="Zone deleted")


# ------------------------------------------------------------------ cameras
def _camera_for(user: User, cam: Camera) -> CameraOut:
    """Stream addresses often hold the camera's own password: only people who set cameras up see it."""
    out = CameraOut.model_validate(cam)
    if not can(user, "sites.manage"):
        out.stream_url = re.sub(r"://[^/@]*@", "://", out.stream_url)
    return out


def _managed_camera(db: Session, actor: User, camera_id: uuid.UUID) -> Camera:
    cam = db.get(Camera, camera_id)
    if cam is None:
        raise HTTPException(status.HTTP_404_NOT_FOUND, "Camera not found")
    ensure_zone_access(actor, cam.zone_id)
    return cam


def _check_gate(db: Session, zone_id: uuid.UUID, gate_id: uuid.UUID | None, direction: GateDirection | None) -> None:
    if (gate_id is None) != (direction is None):
        raise HTTPException(status.HTTP_422_UNPROCESSABLE_CONTENT, "A gate camera needs both a gate and a direction")
    if gate_id is not None:
        gate = db.get(Gate, gate_id)
        if gate is None or gate.zone_id != zone_id:
            raise HTTPException(status.HTTP_422_UNPROCESSABLE_CONTENT, "The gate must be in the camera's zone")


@router.get("/cameras", response_model=list[CameraOut], summary="List cameras (optionally per zone)")
def list_cameras(zone_id: uuid.UUID | None = None, user: User = Depends(require("live.view")),
                 db: Session = DB):
    stmt = select(Camera).order_by(Camera.name)
    scope = zone_scope(user)
    if scope is not None:
        stmt = stmt.where(Camera.zone_id.in_(scope))
    if zone_id:
        stmt = stmt.where(Camera.zone_id == zone_id)
    return [_camera_for(user, c) for c in db.scalars(stmt)]


@router.post("/cameras", response_model=CameraOut, status_code=201, summary="Register a camera in a zone")
def create_camera(body: CameraIn, request: Request, actor: User = Depends(require("sites.manage")),
                  db: Session = DB):
    if db.get(Zone, body.zone_id) is None:
        raise HTTPException(status.HTTP_404_NOT_FOUND, "Zone not found")
    ensure_zone_access(actor, body.zone_id)
    _check_gate(db, body.zone_id, body.gate_id, body.gate_direction)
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
def get_camera(camera_id: uuid.UUID, user: User = Depends(require("live.view")), db: Session = DB):
    cam = db.get(Camera, camera_id)
    if cam is None:
        raise HTTPException(status.HTTP_404_NOT_FOUND, "Camera not found")
    ensure_zone_access(user, cam.zone_id)
    return _camera_for(user, cam)


@router.patch("/cameras/{camera_id}", response_model=CameraOut)
def update_camera(camera_id: uuid.UUID, body: CameraUpdate, request: Request, actor: User = Depends(require("sites.manage")),
                  db: Session = DB):
    cam = db.get(Camera, camera_id)
    if cam is None:
        raise HTTPException(status.HTTP_404_NOT_FOUND, "Camera not found")
    ensure_zone_access(actor, cam.zone_id)
    changes = body.model_dump(exclude_unset=True)
    if changes.get("zone_id"):
        if db.get(Zone, changes["zone_id"]) is None:
            raise HTTPException(status.HTTP_404_NOT_FOUND, "Zone not found")
        ensure_zone_access(actor, changes["zone_id"])
    if "gate_id" in changes and changes["gate_id"] is None:
        changes["gate_direction"] = None
    if {"zone_id", "gate_id", "gate_direction"} & set(changes):
        _check_gate(db, changes.get("zone_id") or cam.zone_id, changes.get("gate_id", cam.gate_id),
                    changes.get("gate_direction", cam.gate_direction))
    if changes.get("lanes") is None:
        changes.pop("lanes", None)
    for k, v in changes.items():
        setattr(cam, k, v)
    audit.record(db, "camera.updated", actor=actor, resource_type="camera", resource_id=cam.id, details=changes,
                 request=request)
    db.commit()
    return cam


@router.delete("/cameras/{camera_id}", response_model=Message)
def delete_camera(camera_id: uuid.UUID, request: Request, actor: User = Depends(require("sites.manage")),
                  db: Session = DB):
    cam = db.get(Camera, camera_id)
    if cam is None:
        raise HTTPException(status.HTTP_404_NOT_FOUND, "Camera not found")
    ensure_zone_access(actor, cam.zone_id)
    cam.enabled = False   # soft-delete: detections keep their foreign key
    cam.health_status = CameraHealth.OFFLINE
    audit.record(db, "camera.disabled", actor=actor, resource_type="camera", resource_id=cam.id, request=request)
    db.commit()
    return Message(detail="Camera disabled")


# ------------------------------------------------------------------ live preview and device keys
@router.get("/cameras/{camera_id}/preview", response_model=PreviewLink,
            summary="Short-lived link to the camera's live video")
def camera_preview(camera_id: uuid.UUID, user: User = Depends(require("live.view")), db: Session = DB):
    cam = db.get(Camera, camera_id)
    if cam is None:
        raise HTTPException(status.HTTP_404_NOT_FOUND, "Camera not found")
    ensure_zone_access(user, cam.zone_id)
    if not cam.preview_port or not cam.preview_key:
        raise HTTPException(status.HTTP_404_NOT_FOUND, "This camera has no live preview right now")
    expires = int(time.time()) + PREVIEW_LINK_SECONDS
    # must match ivvsp_vision.worker.preview_signature
    sig = hmac.new(cam.preview_key.encode(), str(expires).encode(), hashlib.sha256).hexdigest()
    return PreviewLink(port=cam.preview_port, path=f"/stream.mjpg?expires={expires}&sig={sig}",
                       expires_in=PREVIEW_LINK_SECONDS)


@router.get("/cameras/{camera_id}/device-keys", response_model=list[DeviceKeyOut],
            summary="A camera's device keys (never the keys themselves)")
def list_device_keys(camera_id: uuid.UUID, actor: User = Depends(require("sites.manage")), db: Session = DB):
    _managed_camera(db, actor, camera_id)
    return db.scalars(select(DeviceKey).where(DeviceKey.camera_id == camera_id)
                      .order_by(DeviceKey.created_at.desc())).all()


@router.post("/cameras/{camera_id}/device-keys", response_model=DeviceKeyCreated, status_code=201,
             summary="Create a key for the device behind this camera (shown once)")
def create_device_key(camera_id: uuid.UUID, body: DeviceKeyIn, request: Request,
                      actor: User = Depends(require("sites.manage")), db: Session = DB):
    _managed_camera(db, actor, camera_id)
    key = "ivd_" + secrets.token_urlsafe(32)
    row = DeviceKey(camera_id=camera_id, label=body.label, key_hash=hash_device_key(key), created_by=actor.id)
    db.add(row)
    db.flush()
    audit.record(db, "device_key.created", actor=actor, resource_type="camera", resource_id=camera_id,
                 details={"key_id": row.id, "label": body.label}, request=request)
    db.commit()
    return DeviceKeyCreated(**DeviceKeyOut.model_validate(row).model_dump(), key=key)


@router.delete("/cameras/{camera_id}/device-keys/{key_id}", response_model=DeviceKeyOut,
               summary="Revoke a device key (takes effect at once)")
def revoke_device_key(camera_id: uuid.UUID, key_id: uuid.UUID, request: Request,
                      actor: User = Depends(require("sites.manage")), db: Session = DB):
    _managed_camera(db, actor, camera_id)
    row = db.get(DeviceKey, key_id)
    if row is None or row.camera_id != camera_id:
        raise HTTPException(status.HTTP_404_NOT_FOUND, "Device key not found")
    if row.revoked_at is None:
        row.revoked_at = datetime.now(timezone.utc)
        audit.record(db, "device_key.revoked", actor=actor, resource_type="camera", resource_id=camera_id,
                     details={"key_id": row.id, "label": row.label}, request=request)
    db.commit()
    return row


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
def check_stream_url(body: StreamUrlCheck, request: Request, actor: User = Depends(require("sites.manage")),
                     db: Session = DB):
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
def check_camera(camera_id: uuid.UUID, request: Request, actor: User = Depends(require("sites.manage")),
                 db: Session = DB):
    cam = _managed_camera(db, actor, camera_id)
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


@router.get("/ingest/cameras", response_model=list[WatchedCamera],
            summary="Vision worker / edge agent: enabled cameras and their stream sources")
def worker_cameras(edge: bool | None = None, device: IngestDevice = Depends(require_ingest_token), db: Session = DB):
    stmt = select(Camera).where(Camera.enabled.is_(True)).order_by(Camera.name)
    if edge is not None:
        stmt = stmt.where(Camera.is_edge.is_(edge))
    if device.camera_id is not None:
        stmt = stmt.where(Camera.id == device.camera_id)
    cams = db.scalars(stmt).all()
    wrong = false_accidents(db, [c.id for c in cams])
    return [WatchedCamera.model_validate(c).model_copy(update={"false_accidents": wrong.get(str(c.id), [])}) for c in cams]


@router.post("/cameras/{camera_id}/heartbeat", response_model=Message,
             summary="Device health heartbeat from the vision worker / edge agent")
def heartbeat(camera_id: uuid.UUID, body: Heartbeat, device: IngestDevice = Depends(require_ingest_token),
              db: Session = DB):
    device.ensure_camera(camera_id)
    cam = db.get(Camera, camera_id)
    if cam is None:
        raise HTTPException(status.HTTP_404_NOT_FOUND, "Camera not found")
    changed = cam.health_status != body.status
    cam.health_status = body.status
    cam.last_seen_at = datetime.now(timezone.utc)
    if body.fps is not None:
        cam.fps = body.fps
    if body.status == CameraHealth.OFFLINE:
        cam.preview_port = cam.preview_key = None  # worker stopped: no live preview any more
    elif body.preview_port is not None:
        cam.preview_port = body.preview_port
        cam.preview_key = body.preview_key
    if changed:
        audit.record(db, "camera.health_changed", resource_type="camera", resource_id=cam.id, actor_role="system",
                     details={"status": body.status.value, "detail": body.detail})
    db.commit()
    if changed:
        hub.publish("camera.health", {"camera_id": str(cam.id), "name": cam.name, "status": body.status.value,
                                      "fps": cam.fps, "preview_port": cam.preview_port}, zone_id=cam.zone_id)
    return Message(detail="ok")
