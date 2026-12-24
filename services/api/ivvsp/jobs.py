"""Scheduled maintenance: retention purge (NFR-25 / FR-07), watchlist expiry, device health."""
from __future__ import annotations

import logging
import os
import shutil
import subprocess
import time
from datetime import date, datetime, timedelta, timezone
from pathlib import Path

from sqlalchemy import delete, func, or_, select, true, update
from sqlalchemy.orm import Session

from . import audit, outbox
from .archive import archive_closed_cases, due
from .logic import _json, alert_dict, escalate, media_root
from .models import (
    Alert,
    AlertStatus,
    AlertType,
    Camera,
    CameraHealth,
    Case,
    CaseLink,
    Complaint,
    Detection,
    Evidence,
    Incident,
    Notification,
    Report,
    RevokedToken,
    SosCall,
    SystemSetting,
    Visit,
    VisitorPass,
    VisitStatus,
    WatchlistEntry,
    WatchStatus,
)
from .progress import DONE
from .realtime import hub
from .schemas import PrivacySettings

log = logging.getLogger("ivvsp.jobs")
HEALTH_TIMEOUT_S = 60


def get_privacy(db: Session) -> PrivacySettings:
    row = db.get(SystemSetting, "privacy")
    return PrivacySettings.model_validate(row.value) if row else PrivacySettings()


def _in_live_cases(kind: str):
    """Ids of the records of one kind that are linked to a case outside the archive."""
    return (select(CaseLink.target_id).join(Case, Case.id == CaseLink.case_id)
            .where(CaseLink.target_type == kind, Case.archived_at.is_(None)))


def _purgeable_reports(model, policy: PrivacySettings):
    """WHERE clause for finished citizen reports or complaints past retention that no case depends on."""
    cutoff = datetime.now(timezone.utc) - timedelta(days=policy.retention_days.get("reports", 365))
    return (model.status.in_(DONE), model.updated_at < cutoff,
            model.id.not_in(_in_live_cases("report" if model is Report else "complaint")))


def _delete_files(paths) -> int:
    root, n = media_root(), 0
    for rel in paths:
        if rel and (root / rel).is_file():
            (root / rel).unlink()
            n += 1
    return n


def _purge_reports(db: Session, policy: PrivacySettings) -> tuple[int, list[str]]:
    """Delete old finished reports and complaints; returns how many, and their files."""
    total, files = 0, []
    for model, column in ((Report, Evidence.report_id), (Complaint, Evidence.complaint_id)):
        ids = list(db.scalars(select(model.id).where(*_purgeable_reports(model, policy))))
        if not ids:
            continue
        files += db.scalars(delete(Evidence).where(column.in_(ids)).returning(Evidence.file_path))
        if model is Report:
            db.execute(update(Alert).where(Alert.report_id.in_(ids)).values(report_id=None))
            db.execute(update(WatchlistEntry).where(WatchlistEntry.source_report_id.in_(ids)).values(source_report_id=None))
        else:
            files += db.scalars(select(Complaint.audio_path).where(Complaint.id.in_(ids)))
        db.execute(delete(model).where(model.id.in_(ids)))
        total += len(ids)
    return total, files


def _purgeable_detections(policy: PrivacySettings):
    """WHERE clause for detections past retention that no case depends on."""
    cutoff = datetime.now(timezone.utc) - timedelta(days=policy.retention_days.get("detections_unlinked", 90))
    linked_det = _in_live_cases("detection")
    live = select(Case.id).where(Case.archived_at.is_(None))
    case_alert_det = select(Alert.detection_id).where(Alert.case_id.in_(live), Alert.detection_id.is_not(None))
    case_alert_rel = select(Alert.related_detection_id).where(Alert.case_id.in_(live),
                                                              Alert.related_detection_id.is_not(None))
    return (Detection.detected_at < cutoff, Detection.id.not_in(linked_det), Detection.id.not_in(case_alert_det),
            Detection.id.not_in(case_alert_rel))


def purge_preview(db: Session) -> dict:
    """What the next purge would do (shown before an admin runs it)."""
    policy = get_privacy(db)

    def count(model, where) -> int:
        return db.scalar(select(func.count()).select_from(model).where(*where)) or 0
    return {"detections": count(Detection, _purgeable_detections(policy)),
            "reports": count(Report, _purgeable_reports(Report, policy)) + count(Complaint, _purgeable_reports(Complaint, policy)),
            "cases": count(Case, due(_case_days(policy), datetime.now(timezone.utc)))}


def _case_days(policy: PrivacySettings) -> int:
    return policy.retention_days.get("case_linked_after_close", 180)


def run_purge(db: Session, actor=None) -> dict:
    policy = get_privacy(db)
    now = datetime.now(timezone.utc)
    archived = archive_closed_cases(db, _case_days(policy), now)       # first: it frees the sightings of these cases
    db.flush()
    n_reports, files = _purge_reports(db, policy)
    victims = db.execute(select(Detection.id, Detection.snapshot_path, Detection.plate_crop_path).where(
        *_purgeable_detections(policy))).all()
    ids = [v.id for v in victims]
    if ids:
        db.execute(update(Alert).where(Alert.detection_id.in_(ids)).values(detection_id=None))
        db.execute(update(Alert).where(Alert.related_detection_id.in_(ids)).values(related_detection_id=None))
        db.execute(delete(Detection).where(Detection.id.in_(ids)))
    snapshots = [p for v in victims for p in (v.snapshot_path, v.plate_crop_path)]

    live = select(Case.id).where(Case.archived_at.is_(None))
    db.execute(delete(Incident).where(
        Incident.created_at < now - timedelta(days=policy.retention_days.get("reports", 365)),
        or_(Incident.case_id.is_(None), Incident.case_id.not_in(live))))

    db.execute(delete(SosCall).where(SosCall.closed_at < now - timedelta(days=policy.retention_days.get("reports", 365))))

    n_cut = now - timedelta(days=policy.retention_days.get("notifications", 90))
    notif = db.execute(delete(Notification).where(Notification.created_at < n_cut)).rowcount or 0
    # Gate log: finished visits (their entries and exits go with them), then passes nobody uses any more
    g_cut = now - timedelta(days=policy.retention_days.get("gate_log", 90))
    visits = db.execute(delete(Visit).where(
        Visit.status != VisitStatus.INSIDE, func.coalesce(Visit.exit_at, Visit.entry_at) < g_cut)).rowcount or 0
    db.execute(delete(VisitorPass).where(VisitorPass.valid_until < g_cut, VisitorPass.id.not_in(
        select(Visit.pass_id).where(Visit.pass_id.is_not(None)))))
    expired = db.execute(update(WatchlistEntry).where(
        WatchlistEntry.status == WatchStatus.ACTIVE, WatchlistEntry.expiry_date < date.today())
        .values(status=WatchStatus.EXPIRED)).rowcount or 0
    db.execute(delete(RevokedToken).where(RevokedToken.expires_at < now))
    outbox.purge(db)

    result = {"detections_deleted": len(ids), "snapshots_deleted": sum(1 for p in snapshots if p),
              "notifications_deleted": notif, "visits_deleted": visits, "reports_deleted": n_reports,
              "cases_archived": archived, "watchlist_expired": expired, "ran_at": now}
    audit.record(db, "privacy.purge_run", actor=actor, actor_role=None if actor else "system",
                 resource_type="system", details=result)
    db.commit()
    _delete_files(snapshots + files)         # after the commit, so that no record points to a deleted file
    log.info("Retention purge: %s", result)
    return result


def close_overdue_visits(db: Session) -> None:
    from .gates import close_overdue
    late, gone = close_overdue(db)
    if late or gone:
        log.info("gate log: %s overstays, %s exits not seen", late, gone)


def escalate_unacknowledged(db: Session, minutes: int, now: datetime | None = None, only: AlertType | None = None) -> int:
    """Alerts nobody acknowledged in time go to senior staff (FR-04)."""
    cutoff = (now or datetime.now(timezone.utc)) - timedelta(minutes=minutes)
    kind = Alert.alert_type == only if only else true()
    late = db.scalars(select(Alert).where(Alert.status == AlertStatus.NEW, Alert.created_at < cutoff, kind)
                      .order_by(Alert.created_at).limit(500).with_for_update(skip_locked=True, of=Alert)).all()
    if late:
        escalate(db, late, note=f"nobody acknowledged it within {minutes} minutes")
        db.commit()
        for a in late:
            hub.publish("alert.updated", _json(alert_dict(a)), zone_id=a.zone_id)
        log.info("%s alerts escalated", len(late))
    return len(late)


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


# --------------------------------------------------------------------------- backups (NFR-12)
def _pg_dump_exe(settings) -> str | None:
    exe = Path(settings.pg_bin_dir) / ("pg_dump.exe" if os.name == "nt" else "pg_dump")
    return str(exe) if exe.exists() else shutil.which("pg_dump")


def backup_due(settings) -> bool:
    """Due when the newest backup is older than the interval (survives API restarts)."""
    files = sorted(Path(settings.backup_dir).glob("ivvsp_*.dump"))
    if not files:
        return True
    return time.time() - files[-1].stat().st_mtime > settings.backup_interval_hours * 3600


def run_backup(settings) -> dict:
    """pg_dump (custom format) into backup_dir and prune old files; returns what was done."""
    from sqlalchemy.engine import make_url

    exe = _pg_dump_exe(settings)
    if exe is None:
        raise RuntimeError("pg_dump not found (set IVVSP_PG_BIN_DIR)")
    url = make_url(settings.database_url)
    out_dir = Path(settings.backup_dir)
    out_dir.mkdir(parents=True, exist_ok=True)
    out = out_dir / f"ivvsp_{datetime.now():%Y%m%d_%H%M%S}.dump"
    t0 = time.perf_counter()
    subprocess.run([exe, "-h", url.host or "127.0.0.1", "-p", str(url.port or 5432), "-U", url.username,
                    "-F", "c", "-f", str(out), url.database],
                   env={**os.environ, "PGPASSWORD": url.password or ""}, check=True, capture_output=True, timeout=3600)
    removed = 0
    for old in sorted(out_dir.glob("ivvsp_*.dump"))[:-max(1, settings.backup_keep)]:
        old.unlink(missing_ok=True)
        removed += 1
    info = {"file": out.name, "bytes": out.stat().st_size, "seconds": round(time.perf_counter() - t0, 1),
            "pruned": removed}
    log.info("database backup written: %s", info)
    return info

