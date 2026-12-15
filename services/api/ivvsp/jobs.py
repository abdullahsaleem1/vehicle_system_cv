"""Scheduled maintenance: retention purge (NFR-25 / FR-07), watchlist expiry, device health."""
from __future__ import annotations

import logging
from datetime import date, datetime, timedelta, timezone

from sqlalchemy import delete, select, update
from sqlalchemy.orm import Session

from . import audit
from .logic import media_root
from .models import (
    Alert,
    Camera,
    CameraHealth,
    CaseLink,
    Detection,
    Notification,
    RevokedToken,
    SystemSetting,
    WatchlistEntry,
    WatchStatus,
)
from .realtime import hub
from .schemas import PrivacySettings

log = logging.getLogger("ivvsp.jobs")
HEALTH_TIMEOUT_S = 60


def get_privacy(db: Session) -> PrivacySettings:
    row = db.get(SystemSetting, "privacy")
    return PrivacySettings.model_validate(row.value) if row else PrivacySettings()


def run_purge(db: Session, actor=None) -> dict:
    policy = get_privacy(db)
    now = datetime.now(timezone.utc)
    cutoff = now - timedelta(days=policy.retention_days.get("detections_unlinked", 90))

    linked_det = select(CaseLink.target_id).where(CaseLink.target_type == "detection")
    case_alert_det = select(Alert.detection_id).where(Alert.case_id.is_not(None), Alert.detection_id.is_not(None))
    case_alert_rel = select(Alert.related_detection_id).where(Alert.case_id.is_not(None),
                                                              Alert.related_detection_id.is_not(None))
    victims = db.execute(select(Detection.id, Detection.snapshot_path, Detection.plate_crop_path).where(
        Detection.detected_at < cutoff, Detection.id.not_in(linked_det), Detection.id.not_in(case_alert_det),
        Detection.id.not_in(case_alert_rel))).all()
    ids = [v.id for v in victims]
    files_deleted = 0
    if ids:
        db.execute(update(Alert).where(Alert.detection_id.in_(ids)).values(detection_id=None))
        db.execute(update(Alert).where(Alert.related_detection_id.in_(ids)).values(related_detection_id=None))
        db.execute(delete(Detection).where(Detection.id.in_(ids)))
        root = media_root()
        for v in victims:
            for rel in (v.snapshot_path, v.plate_crop_path):
                if rel and (root / rel).is_file():
                    (root / rel).unlink()
                    files_deleted += 1

    n_cut = now - timedelta(days=policy.retention_days.get("notifications", 90))
    notif = db.execute(delete(Notification).where(Notification.created_at < n_cut)).rowcount or 0
    expired = db.execute(update(WatchlistEntry).where(
        WatchlistEntry.status == WatchStatus.ACTIVE, WatchlistEntry.expiry_date < date.today())
        .values(status=WatchStatus.EXPIRED)).rowcount or 0
    db.execute(delete(RevokedToken).where(RevokedToken.expires_at < now))

    result = {"detections_deleted": len(ids), "snapshots_deleted": files_deleted,
              "notifications_deleted": notif, "watchlist_expired": expired, "ran_at": now}
    audit.record(db, "privacy.purge_run", actor=actor, actor_role=None if actor else "system",
                 resource_type="system", details=result)
    db.commit()
    log.info("Retention purge: %s", result)
    return result


def mark_stale_cameras(db: Session) -> int:
    """Cameras that stopped sending heartbeats/detections are marked offline (FR-03 device health)."""
    limit = datetime.now(timezone.utc) - timedelta(seconds=HEALTH_TIMEOUT_S)
    stale = db.scalars(select(Camera).where(
        Camera.enabled.is_(True), Camera.health_status.in_([CameraHealth.ONLINE, CameraHealth.DEGRADED]),
        Camera.last_seen_at < limit)).all()
    for cam in stale:
        # Edge devices keep working offline: they are reported as caching, not dead.
        cam.health_status = CameraHealth.OFFLINE_CACHING if cam.is_edge else CameraHealth.OFFLINE
        audit.record(db, "camera.health_changed", resource_type="camera", resource_id=cam.id, actor_role="system",
                     details={"status": cam.health_status.value, "reason": "no heartbeat"})
        hub.publish("camera.health", {"camera_id": str(cam.id), "name": cam.name,
                                      "status": cam.health_status.value}, zone_id=cam.zone_id)
    if stale:
        db.commit()
    return len(stale)
