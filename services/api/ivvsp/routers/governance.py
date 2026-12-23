"""FR-07 privacy & retention settings, FR-08 audit log search/export, NFR-21 health, analytics."""
from __future__ import annotations

import csv
import io
import os
import shutil
import subprocess
import time
import uuid
from datetime import datetime, timedelta, timezone

from fastapi import APIRouter, Depends, Query, Request
from fastapi.responses import StreamingResponse
from sqlalchemy import func, select, text
from sqlalchemy.orm import Session

from .. import __version__, audit, crypto, readiness
from ..db import DB
from ..deps import require, staff_in_reach, zone_scope
from ..jobs import get_privacy, purge_preview, run_purge
from ..metrics import metrics
from ..models import (
    Alert,
    AlertStatus,
    AuditLog,
    Camera,
    ConsentRecord,
    CameraHealth,
    Case,
    CaseStatus,
    Complaint,
    Detection,
    Report,
    ReportStatus,
    Role,
    SystemSetting,
    User,
    WatchlistEntry,
    WatchStatus,
)
from ..realtime import hub
from ..schemas import AuditOut, LabelCount, PrivacySettings, PurgeResult, ReadinessReport, StatsOverview, SystemHealth, TimeBucket
from .gates import ensure_society

router = APIRouter(prefix="/api/v1", tags=["Governance & Analytics"])
STARTED = time.time()


# ------------------------------------------------------------------ FR-08 audit
def _audit_stmt(actor_id, action, resource_type, since, until):
    stmt = select(AuditLog).order_by(AuditLog.id.desc())
    if actor_id:
        stmt = stmt.where(AuditLog.actor_id == actor_id)
    if action:
        stmt = stmt.where(AuditLog.action.ilike(f"{action}%"))
    if resource_type:
        stmt = stmt.where(AuditLog.resource_type == resource_type)
    if since:
        stmt = stmt.where(AuditLog.created_at >= since)
    if until:
        stmt = stmt.where(AuditLog.created_at <= until)
    return stmt


@router.get("/audit-logs", summary="Search the immutable audit trail")
def audit_logs(
    actor_id: uuid.UUID | None = None, action: str | None = None, resource_type: str | None = None,
    since: datetime | None = None, until: datetime | None = None, page: int = 1,
    page_size: int = Query(50, le=200), user: User = Depends(require("audit.view")), db: Session = DB,
):
    stmt = _audit_stmt(actor_id, action, resource_type, since, until)
    if user.role != Role.SUPER_ADMIN:
        stmt = stmt.where(AuditLog.actor_id.in_(staff_in_reach(user)))
    page_size = min(max(page_size, 1), 200)
    total = db.scalar(select(func.count()).select_from(stmt.order_by(None).subquery())) or 0
    rows = db.scalars(stmt.offset((max(page, 1) - 1) * page_size).limit(page_size)).all()
    names = dict(db.execute(select(User.id, User.name)).all())
    items = []
    for r in rows:
        o = AuditOut.model_validate(r)
        o.actor_name = names.get(r.actor_id)
        items.append(o)
    return {"items": items, "total": total, "page": page, "page_size": page_size}


AUDIT_VERIFY_SQL = text("""
    WITH c AS (
        SELECT id, chain_seq, hash, prev_hash, ivvsp_audit_hash(a) AS recomputed,
               lag(hash) OVER (ORDER BY chain_seq) AS expected_prev,
               lag(chain_seq) OVER (ORDER BY chain_seq) AS previous_seq
        FROM audit_logs a WHERE chain_seq IS NOT NULL
    )
    SELECT (SELECT count(*) FROM c) AS checked,
           (SELECT count(*) FROM audit_logs WHERE chain_seq IS NULL) AS unchained,
           (SELECT id FROM c WHERE hash IS DISTINCT FROM recomputed
                OR prev_hash IS DISTINCT FROM coalesce(expected_prev, 'GENESIS')
                OR chain_seq <> coalesce(previous_seq, 0) + 1
            ORDER BY chain_seq LIMIT 1) AS broken_at
""")


@router.get("/audit-logs/verify", summary="Re-compute the audit hash chain and report the first broken entry")
def verify_audit_chain(request: Request, user: User = Depends(require("audit.view")), db: Session = DB):
    row = db.execute(AUDIT_VERIFY_SQL).one()
    result = {"ok": row.broken_at is None, "checked": row.checked, "broken_at_id": row.broken_at,
              "unchained_legacy_entries": row.unchained}
    audit.record(db, "audit.verified", actor=user, resource_type="audit_log",
                 details={"ok": result["ok"], "checked": row.checked, "broken_at_id": row.broken_at}, request=request)
    db.commit()
    return result


@router.get("/audit-logs/export", summary="Export filtered audit entries as CSV")
def export_audit(
    request: Request, actor_id: uuid.UUID | None = None, action: str | None = None,
    resource_type: str | None = None, since: datetime | None = None, until: datetime | None = None,
    user: User = Depends(require("privacy.manage")), db: Session = DB,
):
    rows = db.scalars(_audit_stmt(actor_id, action, resource_type, since, until).limit(100_000)).all()
    names = dict(db.execute(select(User.id, User.name)).all())
    buf = io.StringIO()
    w = csv.writer(buf)
    w.writerow(["id", "timestamp_utc", "actor", "actor_role", "action", "resource_type", "resource_id",
                "ip_address", "details"])
    for r in rows:
        w.writerow([r.id, r.created_at.isoformat(), names.get(r.actor_id, ""), r.actor_role or "", r.action,
                    r.resource_type or "", r.resource_id or "", r.ip_address or "", r.details])
    audit.record(db, "audit.exported", actor=user, resource_type="audit_logs", details={"rows": len(rows)},
                 request=request)
    db.commit()
    name = f"audit_logs_{datetime.now(timezone.utc):%Y%m%d_%H%M%S}.csv"
    return StreamingResponse(iter([buf.getvalue()]), media_type="text/csv",
                             headers={"Content-Disposition": f'attachment; filename="{name}"'})


# ------------------------------------------------------------------ FR-07 privacy
@router.get("/settings/privacy", response_model=PrivacySettings)
def read_privacy(user: User = Depends(require("privacy.manage")), db: Session = DB):
    return get_privacy(db)


@router.put("/settings/privacy", response_model=PrivacySettings, summary="Update retention periods & anonymisation")
def write_privacy(body: PrivacySettings, request: Request, user: User = Depends(require("privacy.manage")),
                  db: Session = DB):
    row = db.get(SystemSetting, "privacy")
    before = row.value if row else None
    if row is None:
        db.add(SystemSetting(key="privacy", value=body.model_dump(), updated_by=user.id))
    else:
        row.value, row.updated_by = body.model_dump(), user.id
    audit.record(db, "privacy.updated", actor=user, resource_type="settings", resource_id="privacy",
                 details={"before": before, "after": body.model_dump()}, request=request)
    db.commit()
    return body


@router.get("/settings/privacy/purge/preview", summary="What the next purge would delete or archive")
def purge_preview_count(user: User = Depends(require("privacy.manage")), db: Session = DB):
    return purge_preview(db)


@router.get("/consents", summary="Citizen consent records (read-only; citizens grant or withdraw them in the app)")
def list_consents(page: int = 1, page_size: int = Query(100, le=200), user: User = Depends(require("privacy.manage")),
                  db: Session = DB):
    stmt = (select(ConsentRecord, User.name).join(User, User.id == ConsentRecord.user_id)
            .order_by(ConsentRecord.created_at.desc()))
    total = db.scalar(select(func.count()).select_from(ConsentRecord)) or 0
    rows = db.execute(stmt.offset((max(page, 1) - 1) * page_size).limit(page_size)).all()
    items = [{"id": c.id, "user_id": c.user_id, "citizen_name": name, "consent_type": c.consent_type,
              "granted": c.granted, "policy_version": c.policy_version, "created_at": c.created_at}
             for c, name in rows]
    return {"items": items, "total": total, "page": page, "page_size": page_size}


@router.post("/settings/privacy/purge", response_model=PurgeResult, summary="Run the retention purge now")
def purge_now(user: User = Depends(require("privacy.manage")), db: Session = DB):
    return run_purge(db, actor=user)


@router.get("/exports/citizens.csv", summary="Citizen export with field-level anonymisation")
def export_citizens(request: Request, user: User = Depends(require("privacy.manage")), db: Session = DB):
    policy = get_privacy(db)
    buf = io.StringIO()
    w = csv.writer(buf)
    w.writerow(["id", "name", "email", "cnic", "phone", "verified", "registered_at"])
    for u in db.scalars(select(User).where(User.role == Role.CITIZEN).order_by(User.created_at)):
        cnic = crypto.decrypt(u.cnic_enc) if u.cnic_enc else ""
        phone = crypto.decrypt(u.phone_enc) if u.phone_enc else ""
        if policy.anonymize.get("cnic_in_exports", True):
            cnic = crypto.mask_cnic(cnic) or ""
        if policy.anonymize.get("phone_in_exports", True):
            phone = crypto.mask_phone(phone) or ""
        name = crypto.mask_name(u.name) if policy.anonymize.get("citizen_name", False) else u.name
        w.writerow([u.id, name, u.email, cnic, phone, u.is_verified, u.created_at.isoformat()])
    audit.record(db, "citizens.exported", actor=user, resource_type="users",
                 details={"anonymised": policy.anonymize}, request=request)
    db.commit()
    return StreamingResponse(iter([buf.getvalue()]), media_type="text/csv",
                             headers={"Content-Disposition": 'attachment; filename="citizens.csv"'})


# ------------------------------------------------------------------ security readiness
@router.get("/readiness", response_model=ReadinessReport, summary="Security readiness of a society, for an audit")
def security_readiness(society_id: uuid.UUID | None = None, days: int = Query(30, ge=1, le=365),
                       user: User = Depends(require("audit.view")), db: Session = DB):
    society = ensure_society(db, user, society_id) if society_id else None
    return readiness.report(db, zone_scope(user), society, days)


# ------------------------------------------------------------------ analytics
@router.get("/stats/overview", response_model=StatsOverview, summary="Dashboard KPI tiles")
def overview(day_start: datetime | None = Query(
                 None, description="Start of the viewer's day (their local midnight). Default: midnight UTC."),
             user: User = Depends(require("stats.view")), db: Session = DB):
    scope = zone_scope(user)
    now = datetime.now(timezone.utc)
    day = now.replace(hour=0, minute=0, second=0, microsecond=0)
    if day_start is not None:
        day = day_start if day_start.tzinfo else day_start.replace(tzinfo=timezone.utc)

    def count(model, *conds):
        stmt = select(func.count()).select_from(model).where(*conds)
        if scope is not None and hasattr(model, "zone_id"):
            stmt = stmt.where(model.zone_id.in_(scope))
        return db.scalar(stmt) or 0

    return StatsOverview(
        detections_today=count(Detection, Detection.detected_at >= day),
        detections_last_hour=count(Detection, Detection.detected_at >= now - timedelta(hours=1)),
        plates_read_today=count(Detection, Detection.detected_at >= day, Detection.plate.is_not(None)),
        open_alerts=count(Alert, Alert.status != AlertStatus.CLOSED),
        high_alerts_open=count(Alert, Alert.status != AlertStatus.CLOSED, Alert.severity == "high"),
        open_cases=count(Case, Case.status != CaseStatus.CLOSED),
        pending_reports=count(Report, Report.status == ReportStatus.PENDING),
        pending_complaints=count(Complaint, Complaint.status == ReportStatus.PENDING),
        cameras_online=count(Camera, Camera.health_status == CameraHealth.ONLINE, Camera.enabled.is_(True)),
        cameras_total=count(Camera, Camera.enabled.is_(True)),
        watchlist_active=db.scalar(select(func.count()).select_from(WatchlistEntry)
                                   .where(WatchlistEntry.status == WatchStatus.ACTIVE)) or 0,
    )


@router.get("/stats/detections-timeseries", response_model=list[TimeBucket])
def detections_timeseries(hours: int = Query(24, ge=1, le=24 * 30), bucket: str = Query("hour", pattern="^(hour|day)$"),
                          user: User = Depends(require("stats.view")), db: Session = DB):
    since = datetime.now(timezone.utc) - timedelta(hours=hours)
    b = func.date_trunc(bucket, Detection.detected_at).label("b")
    stmt = select(b, func.count()).where(Detection.detected_at >= since).group_by(b).order_by(b)
    scope = zone_scope(user)
    if scope is not None:
        stmt = stmt.where(Detection.zone_id.in_(scope))
    return [TimeBucket(bucket=r[0], count=r[1]) for r in db.execute(stmt).all()]


@router.get("/stats/breakdown", response_model=list[LabelCount],
            summary="Counts by vehicle_type, color, alert_type or zone")
def breakdown(field: str = Query(..., pattern="^(vehicle_type|color|alert_type|zone)$"), days: int = Query(7, le=365),
              user: User = Depends(require("stats.view")), db: Session = DB):
    since = datetime.now(timezone.utc) - timedelta(days=days)
    scope = zone_scope(user)
    if field == "alert_type":
        stmt = select(Alert.alert_type, func.count()).where(Alert.created_at >= since).group_by(Alert.alert_type)
        if scope is not None:
            stmt = stmt.where(Alert.zone_id.in_(scope))
        return [LabelCount(label=k.value, count=n) for k, n in db.execute(stmt).all()]
    if field == "zone":
        from ..models import Zone
        stmt = (select(Zone.name, func.count(Detection.id)).join(Detection, Detection.zone_id == Zone.id)
                .where(Detection.detected_at >= since).group_by(Zone.name))
        if scope is not None:
            stmt = stmt.where(Zone.id.in_(scope))
        return [LabelCount(label=k, count=n) for k, n in db.execute(stmt).all()]
    col = getattr(Detection, field)
    stmt = select(col, func.count()).where(Detection.detected_at >= since, col.is_not(None)).group_by(col)
    if scope is not None:
        stmt = stmt.where(Detection.zone_id.in_(scope))
    return [LabelCount(label=k, count=n) for k, n in db.execute(stmt.order_by(func.count().desc())).all()]


@router.get("/stats/hotspots", summary="Alert density per camera location (for a map heat layer)")
def hotspots(days: int = Query(30, le=365), user: User = Depends(require("stats.view")), db: Session = DB):
    since = datetime.now(timezone.utc) - timedelta(days=days)
    stmt = (select(Camera.id, Camera.name, Camera.lat, Camera.lng, func.count(Alert.id))
            .join(Detection, Detection.camera_id == Camera.id).join(Alert, Alert.detection_id == Detection.id)
            .where(Alert.created_at >= since).group_by(Camera.id))
    scope = zone_scope(user)
    if scope is not None:
        stmt = stmt.where(Camera.zone_id.in_(scope))
    return [{"camera_id": r[0], "camera_name": r[1], "lat": r[2], "lng": r[3], "alerts": r[4]}
            for r in db.execute(stmt).all()]


# ------------------------------------------------------------------ NFR-21 health
_gpu_cache: dict = {"t": 0.0, "v": None}


def _gpu() -> dict | None:
    if time.time() - _gpu_cache["t"] < 25:
        return _gpu_cache["v"]
    val = None
    exe = shutil.which("nvidia-smi")
    if exe:
        try:
            out = subprocess.run([exe, "--query-gpu=name,utilization.gpu,memory.used,memory.total",
                                  "--format=csv,noheader,nounits"], capture_output=True, text=True, timeout=5,
                                 creationflags=getattr(subprocess, "CREATE_NO_WINDOW", 0)).stdout.strip()
            name, util, used, total = [x.strip() for x in out.splitlines()[0].split(",")]
            val = {"name": name, "utilization_percent": float(util), "memory_used_mb": float(used),
                   "memory_total_mb": float(total)}
        except Exception:
            val = None
    _gpu_cache.update(t=time.time(), v=val)
    return val


@router.get("/system/health", response_model=SystemHealth, summary="Infrastructure health (refresh every 30 s)")
def system_health(user: User = Depends(require("system.health")), db: Session = DB):
    try:
        db.execute(text("SELECT 1"))
        db_state = "ok"
    except Exception as exc:
        db_state = f"error: {exc.__class__.__name__}"
    cpu = mem = mem_mb = None
    try:
        import psutil
        # interval=None compares with this process's previous call; each API worker's first call has none and reads 0.
        # A short sample instead (the handler runs in a worker thread, and the dashboard polls every 30 s).
        cpu = psutil.cpu_percent(interval=0.2)
        vm = psutil.virtual_memory()
        mem, mem_mb = vm.percent, round((vm.total - vm.available) / 1024 / 1024, 1)
    except ImportError:
        pass
    cams = {s.value: 0 for s in CameraHealth}
    for st, n in db.execute(select(Camera.health_status, func.count()).where(Camera.enabled.is_(True))
                            .group_by(Camera.health_status)).all():
        cams[st.value] = n
    p50, p95, rpm = metrics.snapshot()
    return SystemHealth(status="ok" if db_state == "ok" else "degraded", version=__version__, database=db_state,
                        cpu_percent=cpu, memory_percent=mem, memory_used_mb=mem_mb, gpu=_gpu(),
                        api_latency_ms_p50=p50, api_latency_ms_p95=p95, requests_last_minute=rpm,
                        websocket_clients=len(hub.clients), cameras=cams,
                        uptime_s=round(time.time() - STARTED, 1), checked_at=datetime.now(timezone.utc))


@router.get("/system/ping", include_in_schema=False)
def ping():
    return {"ok": True, "pid": os.getpid()}
