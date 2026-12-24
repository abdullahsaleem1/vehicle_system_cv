"""FR-19: synchronisation of detections cached on edge devices while offline."""
from __future__ import annotations

from fastapi import APIRouter, Depends, HTTPException, status
from sqlalchemy import or_, select
from sqlalchemy.exc import IntegrityError
from sqlalchemy.orm import Session

from .. import audit
from ..db import DB
from ..deps import IngestDevice, require, require_ingest_token, zone_scope
from ..gates import publish_event
from ..logic import _json, detection_dict
from ..models import Camera, CameraHealth, Detection, EdgeSyncBatch, User
from ..realtime import hub
from ..schemas import EdgeSyncIn, EdgeSyncOut
from .detections import ingest_detection

router = APIRouter(prefix="/api/v1/edge", tags=["Edge sync"])


@router.post("/sync", response_model=EdgeSyncOut,
             summary="Upload a batch of offline-cached detections (idempotent by client_event_id)")
def sync(body: EdgeSyncIn, device: IngestDevice = Depends(require_ingest_token), db: Session = DB):
    device.ensure_camera(body.camera_id)
    cam = db.get(Camera, body.camera_id)
    if cam is None:
        raise HTTPException(status.HTTP_404_NOT_FOUND, "Camera not found")
    ids = [e.client_event_id for e in body.events]
    known = set(db.scalars(select(Detection.client_event_id).where(Detection.client_event_id.in_(ids))).all())
    inserted, dupes, errors, details = 0, 0, 0, []
    seen: set[str] = set()
    created = []
    for ev in body.events:
        if ev.client_event_id in known or ev.client_event_id in seen:
            dupes += 1
            continue
        seen.add(ev.client_event_id)
        if ev.camera_id != body.camera_id:
            errors += 1
            details.append(f"{ev.client_event_id}: camera mismatch")
            continue
        sp = db.begin_nested()
        try:
            det, _ = ingest_detection(db, ev, source="edge")
            sp.commit()
            inserted += 1
            created.append(det)
        except IntegrityError:
            sp.rollback()
            dupes += 1
        except HTTPException as exc:
            sp.rollback()
            errors += 1
            details.append(f"{ev.client_event_id}: {exc.detail}")
    batch = EdgeSyncBatch(camera_id=cam.id, received=len(body.events), inserted=inserted, duplicates=dupes,
                          errors=errors, offline_from=body.offline_from, offline_to=body.offline_to)
    db.add(batch)
    if cam.health_status != CameraHealth.ONLINE:
        audit.record(db, "camera.health_changed", resource_type="camera", resource_id=cam.id, actor_role="edge_device",
                     details={"status": "online", "detail": "sent its detections"})
    cam.health_status = CameraHealth.ONLINE
    db.flush()
    # An edge device also sends its everyday detections here, one by one. Only a catch-up after an outage is news.
    after_outage = body.offline_from is not None
    if after_outage or errors:
        audit.record(db, "edge.sync", resource_type="camera", resource_id=cam.id, actor_role="edge_device",
                     details={"batch_id": batch.id, "received": len(body.events), "inserted": inserted,
                              "duplicates": dupes, "errors": errors})
    db.commit()
    if after_outage:
        hub.publish("edge.synced", {"camera_id": str(cam.id), "camera_name": cam.name, "inserted": inserted,
                                    "duplicates": dupes, "errors": errors}, zone_id=cam.zone_id)
    hub.publish("camera.health", {"camera_id": str(cam.id), "name": cam.name, "status": "online"}, zone_id=cam.zone_id)
    for det in created[-20:]:
        hub.publish("detection.created", _json(detection_dict(det)), zone_id=det.zone_id)
        if det.gate_event is not None:
            publish_event(det.gate_event)
    return EdgeSyncOut(batch_id=batch.id, received=len(body.events), inserted=inserted, duplicates=dupes,
                       errors=errors, error_details=details[:50])


@router.get("/batches", summary="What edge devices sent after an outage")
def batches(user: User = Depends(require("live.view")), db: Session = DB):
    stmt = select(EdgeSyncBatch).where(or_(EdgeSyncBatch.offline_from.is_not(None), EdgeSyncBatch.errors > 0)).order_by(EdgeSyncBatch.created_at.desc()).limit(100)
    scope = zone_scope(user)
    if scope is not None:
        stmt = stmt.join(Camera, Camera.id == EdgeSyncBatch.camera_id).where(Camera.zone_id.in_(scope))
    rows = db.scalars(stmt).all()
    return [{"id": b.id, "camera_id": b.camera_id, "received": b.received, "inserted": b.inserted,
             "duplicates": b.duplicates, "errors": b.errors, "offline_from": b.offline_from,
             "offline_to": b.offline_to, "created_at": b.created_at} for b in rows]
