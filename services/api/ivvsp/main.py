"""IVVSP API application entry point.

Run (from the repository root)::

    .\\yolo_env\\Scripts\\python.exe -m uvicorn ivvsp.main:app --app-dir services/api --host 0.0.0.0 --port 8080

Interactive API docs: http://127.0.0.1:8080/docs  ·  OpenAPI JSON: /openapi.json
"""
from __future__ import annotations

import asyncio
import logging
import mimetypes
import time
from contextlib import asynccontextmanager

import anyio
from fastapi import Depends, FastAPI, HTTPException, Query, Request, WebSocket, WebSocketDisconnect, status
from fastapi.middleware.cors import CORSMiddleware
from fastapi.responses import FileResponse, JSONResponse
from sqlalchemy import select, text
from sqlalchemy.orm import Session

from . import __version__, outbox
from .config import get_settings
from .db import DB, SessionLocal, engine
from .deps import user_from_token
from .followup import mark_late
from .jobs import backup_due, close_overdue_visits, escalate_unacknowledged, mark_stale_cameras, run_backup, run_purge
from .logic import media_root, staff_may_open
from .metrics import RateLimiter, metrics
from .models import AlertType, Evidence, Role
from .realtime import Client, hub
from .routers import (alerts, auth, cases, citizen, detections, edge, followup, gates, governance, incidents,
                      notifications, public, review, safety, sos, users, watchlist, webhooks, zones)
from .sos import escalate_unanswered

logging.basicConfig(level=logging.INFO, format="%(asctime)s %(levelname)s %(name)s: %(message)s")
log = logging.getLogger("ivvsp")
settings = get_settings()
# NFR-09 per-IP limit, enforced by each API process. A browser keeps its connections open (keep-alive), so most of
# one client's requests reach the same process: splitting the limit across processes blocked normal dashboard use.
limiter = RateLimiter(settings.rate_limit_per_minute)
MAINTENANCE_LOCK = 734_221   # pg advisory lock: only one API process runs a maintenance cycle


def _locked(db) -> bool:
    return bool(db.scalar(text("SELECT pg_try_advisory_xact_lock(:k)"), {"k": MAINTENANCE_LOCK}))


async def _maintenance_loop() -> None:
    last_purge = 0.0
    while True:
        await asyncio.sleep(15)
        try:
            with SessionLocal() as db:
                if await asyncio.to_thread(_locked, db):
                    await asyncio.to_thread(mark_stale_cameras, db)
            with SessionLocal() as db:
                if await asyncio.to_thread(_locked, db):
                    await asyncio.to_thread(close_overdue_visits, db)
            with SessionLocal() as db:
                if await asyncio.to_thread(_locked, db):
                    await asyncio.to_thread(escalate_unanswered, db)
            with SessionLocal() as db:
                if await asyncio.to_thread(_locked, db):
                    await asyncio.to_thread(mark_late, db)
            if settings.alert_escalation_minutes > 0:
                with SessionLocal() as db:
                    if await asyncio.to_thread(_locked, db):
                        await asyncio.to_thread(escalate_unacknowledged, db, settings.alert_escalation_minutes)
            if settings.accident_escalation_minutes > 0:
                with SessionLocal() as db:
                    if await asyncio.to_thread(_locked, db):
                        await asyncio.to_thread(escalate_unacknowledged, db, settings.accident_escalation_minutes,
                                                None, AlertType.ACCIDENT)
            with SessionLocal() as db:
                await asyncio.to_thread(outbox.check_receipts, db)
            if time.time() - last_purge > 24 * 3600:
                with SessionLocal() as db:
                    if await asyncio.to_thread(_locked, db):
                        await asyncio.to_thread(run_purge, db)
                last_purge = time.time()
            if settings.backup_interval_hours > 0 and backup_due(settings):
                with SessionLocal() as db:
                    if await asyncio.to_thread(_locked, db):
                        await asyncio.to_thread(run_backup, settings)
        except Exception:  # keep the loop alive; errors are logged
            log.exception("maintenance loop error")


async def _outbox_loop() -> None:
    while True:
        sent = 0
        try:
            with SessionLocal() as db:
                sent = await asyncio.to_thread(outbox.deliver_due, db)
        except Exception:  # keep the loop alive; errors are logged
            log.exception("outbox loop error")
        await asyncio.sleep(0.1 if sent else settings.outbox_interval_s)


@asynccontextmanager
async def lifespan(app: FastAPI):
    problems = settings.production_problems()
    if settings.is_production and problems:
        for p in problems:
            log.critical("unsafe production setting: %s", p)
        raise RuntimeError("Refusing to start in production with unsafe settings (see the log above)")
    for p in problems:
        log.warning("not production-ready: %s", p)
    hub.bind_loop(asyncio.get_running_loop())
    anyio.to_thread.current_default_thread_limiter().total_tokens = settings.worker_threads
    media_root()
    if settings.realtime_bus:
        hub.start_bus(engine, engine.url.set(drivername="postgresql").render_as_string(hide_password=False))
    tasks = [asyncio.create_task(loop()) for loop, on in (
        (_maintenance_loop, settings.maintenance), (_outbox_loop, settings.outbox_interval_s > 0)) if on]
    log.info("IVVSP API %s started (env=%s)", __version__, settings.environment)
    yield
    for task in tasks:
        task.cancel()
    hub.stop_bus()


TAGS = [
    {"name": "Auth", "description": "FR-01 registration, OTP, JWT login/refresh/logout"},
    {"name": "Users", "description": "FR-01 staff provisioning (super-admin)"},
    {"name": "Zones & Cameras", "description": "FR-03 zones, devices, stream checks, health"},
    {"name": "Detections", "description": "FR-02/16/17/18 ingest, search, Re-ID, travel path"},
    {"name": "Alerts", "description": "FR-04 alert lifecycle"},
    {"name": "Watchlist", "description": "FR-09 flagged plates"},
    {"name": "Cases", "description": "FR-05/06 case workflow and evidence"},
    {"name": "Citizen", "description": "FR-10..15 mobile-app endpoints"},
    {"name": "Citizen input review", "description": "Admin queue for reports, complaints, vehicles, advisories"},
    {"name": "Notifications", "description": "In-app notifications"},
    {"name": "Governance & Analytics", "description": "FR-07 privacy, FR-08 audit, analytics, NFR-21 health"},
    {"name": "Societies & Gates", "description": "Societies, gates, entry and exit log, visitor passes, residents, roles"},
    {"name": "Public site", "description": "Marketing site: transparency figures, demo requests"},
    {"name": "Webhooks", "description": "Signed events sent to other systems"},
    {"name": "Edge sync", "description": "FR-19 offline cache synchronisation"},
]

app = FastAPI(
    title="IVVSP API",
    version=__version__,
    description=(
        "Intelligent Vehicle Verification, Surveillance & Public Safety Platform.\n\n"
        "Authenticate with `POST /api/v1/auth/login`, then send `Authorization: Bearer <access_token>`.\n"
        "Real-time events: `ws://<host>/ws?token=<access_token>`."
    ),
    openapi_tags=TAGS,
    lifespan=lifespan,
    docs_url="/docs" if settings.docs_enabled else None,
    redoc_url="/redoc" if settings.docs_enabled else None,
    openapi_url="/openapi.json" if settings.docs_enabled else None,
)


@app.middleware("http")
async def guard(request: Request, call_next):
    start = time.perf_counter()
    path = request.url.path
    # CORS preflights (OPTIONS) are the browser's own checks, not client requests: they are not counted
    if (path.startswith("/api/") and request.method != "OPTIONS"
            and "/ingest/" not in path and "/edge/" not in path and "/heartbeat" not in path):
        ip = request.client.host if request.client else "unknown"
        ok, retry = limiter.check(ip)
        if not ok:
            return JSONResponse({"detail": f"Rate limit exceeded ({settings.rate_limit_per_minute} requests/minute)"}, status_code=429,
                                headers={"Retry-After": str(retry)})
    response = await call_next(request)
    elapsed = (time.perf_counter() - start) * 1000
    if path.startswith("/api/"):
        metrics.observe(elapsed)
    response.headers["X-Response-Time-ms"] = f"{elapsed:.1f}"
    h = response.headers
    h["X-Content-Type-Options"] = "nosniff"
    h["X-Frame-Options"] = "DENY"
    h["Referrer-Policy"] = "no-referrer"
    h["Permissions-Policy"] = "camera=(), microphone=(), geolocation=()"
    if path.startswith(("/api/", "/media/")):
        # JSON and files are never rendered as pages: nothing may run or embed them
        h["Content-Security-Policy"] = "default-src 'none'; frame-ancestors 'none'"
    if path.startswith("/api/") and "cache-control" not in h:
        h["Cache-Control"] = "no-store"      # personal data must not sit in shared or disk caches
    if request.url.scheme == "https" or request.headers.get("x-forwarded-proto") == "https":
        h["Strict-Transport-Security"] = "max-age=31536000; includeSubDomains"
    return response


# added last, so it is outermost: a "too many requests" answer needs these headers too, or browsers hide it from the page
app.add_middleware(CORSMiddleware, allow_origins=settings.cors_list, allow_credentials=False,
                   allow_methods=["*"], allow_headers=["*"])


for r in (auth, users, zones, detections, alerts, watchlist, cases, citizen, review, notifications,
          governance, edge, gates, webhooks, public, incidents, safety, sos, followup):
    app.include_router(r.router)


@app.get("/", include_in_schema=False)
def root():
    if not settings.docs_enabled:
        return {"service": "IVVSP API", "version": __version__}
    return {"service": "IVVSP API", "version": __version__, "docs": "/docs", "openapi": "/openapi.json"}


@app.get("/media/{path:path}", tags=["Notifications"], summary="Protected media (snapshots, evidence, audio)")
def media(path: str, request: Request,
          token: str | None = Query(None, description="The media_token from sign-in/refresh (for <img src>)"),
          db: Session = DB):
    if token is not None:
        user, _ = user_from_token(db, token, expected_type="media")
    else:
        auth_header = request.headers.get("authorization", "")
        if not auth_header.lower().startswith("bearer "):
            raise HTTPException(status.HTTP_401_UNAUTHORIZED, "Not authenticated")
        user, _ = user_from_token(db, auth_header.split(" ", 1)[1])
    root = media_root().resolve()
    target = (root / path).resolve()
    if root not in target.parents or not target.is_file():
        raise HTTPException(status.HTTP_404_NOT_FOUND, "File not found")
    if user.role == Role.CITIZEN:
        owned = db.scalar(select(Evidence.id).where(Evidence.file_path == path, Evidence.uploaded_by == user.id))
        if owned is None:
            raise HTTPException(status.HTTP_404_NOT_FOUND, "File not found")
    elif not staff_may_open(db, user, target.relative_to(root).as_posix()):
        raise HTTPException(status.HTTP_404_NOT_FOUND, "File not found")
    media_type = mimetypes.guess_type(target.name)[0] or "application/octet-stream"
    return FileResponse(target, media_type=media_type, headers={"Cache-Control": "private, max-age=3600"})


@app.websocket("/ws")
async def websocket_endpoint(ws: WebSocket, token: str = Query(...)):
    with SessionLocal() as db:
        try:
            user, _ = user_from_token(db, token)
        except HTTPException:
            await ws.close(code=4401)
            return
        client = Client(ws=ws, user_id=user.id, role=user.role.value,
                        permissions=user.permissions,
                        zone_ids=None if user.zone_ids is None else frozenset(map(str, user.zone_ids)),
                        gate_ids=None if user.gate_ids is None else frozenset(map(str, user.gate_ids)))
    await ws.accept()
    hub.add(client)
    await ws.send_json({"event": "hello", "data": {"user_id": str(user.id), "role": user.role.value,
                                                   "zone_id": str(user.zone_id) if user.zone_id else None}})

    async def sender():
        while True:
            msg = await client.queue.get()
            await ws.send_text(msg)

    send_task = asyncio.create_task(sender())
    try:
        while True:
            msg = await ws.receive_text()       # client pings keep the socket alive
            if msg == "ping":
                await ws.send_json({"event": "pong"})
    except WebSocketDisconnect:
        pass
    finally:
        send_task.cancel()
        hub.remove(client)
