"""FR-07 privacy & retention, FR-08 audit trail, FR-19 edge sync, NFR-09 rate limit, NFR-21 health, analytics."""
from __future__ import annotations

import uuid
from datetime import datetime, timedelta, timezone

import pytest
from sqlalchemy import select, text
from sqlalchemy.exc import DBAPIError

from conftest import INGEST
from ivvsp.db import SessionLocal
from ivvsp.metrics import RateLimiter
from ivvsp.models import AuditLog, Detection, User
from test_operations import ingest


# ------------------------------------------------------------------ FR-08 audit
def test_audit_log_records_actions(client, h_super):
    client.post("/api/v1/watchlist", json={"plate": "LEU5151", "reason": "suspect"}, headers=h_super)
    logs = client.get("/api/v1/audit-logs", params={"action": "watchlist."}, headers=h_super).json()
    entry = next(i for i in logs["items"] if i["details"].get("plate") == "LEU5151")
    assert entry["actor_role"] == "super_admin" and entry["ip_address"] and entry["actor_name"] == "super"


def test_audit_log_is_append_only():
    with SessionLocal() as db:
        first = db.scalars(select(AuditLog).limit(1)).first()
        assert first is not None
        with pytest.raises(DBAPIError):
            db.execute(text("UPDATE audit_logs SET action='tampered' WHERE id=:i"), {"i": first.id})
            db.commit()
        db.rollback()
        with pytest.raises(DBAPIError):
            db.execute(text("DELETE FROM audit_logs WHERE id=:i"), {"i": first.id})
            db.commit()
        db.rollback()
        with pytest.raises(DBAPIError):
            db.execute(text("TRUNCATE audit_logs"))
            db.commit()
        db.rollback()


def test_audit_export_csv(client, h_super, h_zadmin_a):
    assert client.get("/api/v1/audit-logs/export", headers=h_zadmin_a).status_code == 403
    r = client.get("/api/v1/audit-logs/export", headers=h_super)
    assert r.status_code == 200 and r.headers["content-type"].startswith("text/csv")
    assert r.text.splitlines()[0].startswith("id,timestamp_utc,actor")


def test_zone_admin_sees_only_zone_audit(client, world, h_zadmin_a):
    items = client.get("/api/v1/audit-logs", headers=h_zadmin_a).json()["items"]
    with SessionLocal() as db:                                   # everyone whose account belongs to zone 1
        allowed = {str(u) for u in db.scalars(select(User.id).where(User.zone_id == world["z1"]))}
    assert str(world["users"]["zadmin_a"]) in allowed
    assert all(i["actor_id"] in allowed for i in items if i["actor_id"])


# ------------------------------------------------------------------ FR-07 / NFR-25 privacy
def test_privacy_settings_and_purge(client, world, h_super, h_zadmin_a):
    assert client.get("/api/v1/settings/privacy", headers=h_zadmin_a).status_code == 403
    p = client.get("/api/v1/settings/privacy", headers=h_super).json()
    assert p["retention_days"]["detections_unlinked"] == 90
    old = datetime.now(timezone.utc) - timedelta(days=120)
    stale_id = ingest(client, world["c1"], plate="LEO1111", when=old).json()["id"]
    fresh_id = ingest(client, world["c1"], plate="LEO2222").json()["id"]
    r = client.post("/api/v1/settings/privacy/purge", headers=h_super)
    assert r.status_code == 200 and r.json()["detections_deleted"] >= 1
    with SessionLocal() as db:
        assert db.get(Detection, uuid.UUID(stale_id)) is None
        assert db.get(Detection, uuid.UUID(fresh_id)) is not None
    p["retention_days"]["detections_unlinked"] = 30
    r = client.put("/api/v1/settings/privacy", json=p, headers=h_super)
    assert r.json()["retention_days"]["detections_unlinked"] == 30


def test_case_linked_detection_survives_purge(client, world, h_super):
    old = datetime.now(timezone.utc) - timedelta(days=120)
    det_id = ingest(client, world["c1"], plate="LEO3333", when=old).json()["id"]
    case = client.post("/api/v1/cases", headers=h_super, json={
        "title": "Old evidence", "case_type": "other", "description": "keep", "priority": "low",
        "zone_id": str(world["z1"])}).json()
    client.post(f"/api/v1/cases/{case['id']}/links", json={"target_type": "detection", "target_id": det_id},
                headers=h_super)
    client.post("/api/v1/settings/privacy/purge", headers=h_super)
    with SessionLocal() as db:
        assert db.get(Detection, uuid.UUID(det_id)) is not None


def test_citizen_export_is_anonymised(client, h_super, h_citizen):
    r = client.get("/api/v1/exports/citizens.csv", headers=h_super)
    assert r.status_code == 200
    rows = r.text.splitlines()[1:]
    assert rows and all("*" in row.split(",")[3] for row in rows)


# ------------------------------------------------------------------ FR-19 edge sync
def test_edge_sync_is_idempotent(client, world, h_super):
    t0 = datetime.now(timezone.utc) - timedelta(minutes=30)
    events = [{"camera_id": str(world["c3"]), "detected_at": (t0 + timedelta(seconds=i)).isoformat(),
               "plate": f"EDG{100 + i}", "plate_confidence": 0.9, "vehicle_confidence": 0.9,
               "client_event_id": f"edge-{world['c3']}-{i}"} for i in range(5)]
    body = {"camera_id": str(world["c3"]), "offline_from": t0.isoformat(), "events": events}
    r = client.post("/api/v1/edge/sync", json=body, headers=INGEST)
    assert r.status_code == 200 and r.json()["inserted"] == 5 and r.json()["duplicates"] == 0
    r = client.post("/api/v1/edge/sync", json=body, headers=INGEST)            # replay after reconnect
    assert r.json()["inserted"] == 0 and r.json()["duplicates"] == 5
    found = client.get("/api/v1/detections", params={"plate": "EDG10"}, headers=h_super).json()
    assert found["total"] == 5 and all(d["source"] == "edge" for d in found["items"])
    batches = client.get("/api/v1/edge/batches", headers=h_super).json()
    assert batches[0]["received"] == 5
    assert client.post("/api/v1/edge/sync", json=body).status_code == 401


# ------------------------------------------------------------------ NFR-09 rate limiting
def test_rate_limiter_unit():
    rl = RateLimiter(limit=3, window_s=60)
    assert [rl.check("1.2.3.4")[0] for _ in range(4)] == [True, True, True, False]
    assert rl.check("5.6.7.8")[0] is True


def test_rate_limit_middleware_returns_429(client, monkeypatch):
    import ivvsp.main as m
    monkeypatch.setattr(m, "limiter", RateLimiter(limit=2, window_s=60))
    # CORS preflights are not counted
    pre = [client.options("/api/v1/auth/me", headers={"Origin": "http://localhost:5173",
                                                     "Access-Control-Request-Method": "GET"}).status_code for _ in range(3)]
    assert 429 not in pre
    last = [client.get("/api/v1/auth/me", headers={"Origin": "http://localhost:5173"}) for _ in range(3)][-1]
    assert last.status_code == 429
    # without this header the browser hides the answer, and the page says "cannot reach the server"
    assert last.headers.get("access-control-allow-origin")


# ------------------------------------------------------------------ analytics & health
def test_stats_and_health(client, h_super, h_zadmin_a):
    ov = client.get("/api/v1/stats/overview", headers=h_super).json()
    assert ov["detections_today"] >= 1 and ov["cameras_total"] >= 3
    # the viewer's own day start (e.g. Lahore midnight); a day starting in the future counts nothing
    future = client.get("/api/v1/stats/overview", params={"day_start": "2999-01-01T00:00:00+05:00"}, headers=h_super).json()
    assert future["detections_today"] == 0 and future["cameras_total"] == ov["cameras_total"]
    assert client.get("/api/v1/stats/detections-timeseries", headers=h_super).status_code == 200
    br = client.get("/api/v1/stats/breakdown", params={"field": "vehicle_type"}, headers=h_super).json()
    assert any(b["label"] == "car" for b in br)
    assert client.get("/api/v1/stats/hotspots", headers=h_super).status_code == 200
    h = client.get("/api/v1/system/health", headers=h_super).json()
    assert h["database"] == "ok" and "online" in h["cameras"]
    assert client.get("/api/v1/system/health", headers=h_zadmin_a).status_code == 403


def test_security_headers(client):
    r = client.get("/")
    assert r.headers["x-content-type-options"] == "nosniff" and r.headers["x-frame-options"] == "DENY"


def test_openapi_documents_all_routes(client):
    spec = client.get("/openapi.json").json()
    assert spec["openapi"].startswith("3.")
    assert len(spec["paths"]) >= 60


# ------------------------------------------------------------------ NFR-12 backups
def test_backup_written_and_pruned(tmp_path):
    from ivvsp.config import get_settings
    from ivvsp.jobs import backup_due, run_backup

    s = get_settings().model_copy(update={"backup_dir": tmp_path, "backup_keep": 2, "backup_interval_hours": 24})
    assert backup_due(s)                                   # nothing yet
    for i in range(3):
        (tmp_path / f"ivvsp_2000010{i}_000000.dump").write_bytes(b"old")
    info = run_backup(s)
    files = sorted(p.name for p in tmp_path.glob("ivvsp_*.dump"))
    assert info["file"] in files and len(files) == 2 and info["pruned"] == 2
    assert (tmp_path / info["file"]).read_bytes()[:5] == b"PGDMP"     # pg_dump custom format
    assert not backup_due(s)


def test_purge_preview_and_consents(client, world, h_super, h_zadmin_a):
    old = datetime.now(timezone.utc) - timedelta(days=200)
    ingest(client, world["c1"], plate="LEP4242", when=old)
    assert client.get("/api/v1/settings/privacy/purge/preview", headers=h_zadmin_a).status_code == 403
    n = client.get("/api/v1/settings/privacy/purge/preview", headers=h_super).json()["detections"]
    assert n >= 1
    removed = client.post("/api/v1/settings/privacy/purge", headers=h_super).json()["detections_deleted"]
    assert removed == n
    assert client.get("/api/v1/settings/privacy/purge/preview", headers=h_super).json()["detections"] == 0
    # consent records are visible to the super admin only, read-only
    assert client.get("/api/v1/consents", headers=h_zadmin_a).status_code == 403
    items = client.get("/api/v1/consents", headers=h_super).json()["items"]
    assert items and {"citizen_name", "consent_type", "granted"} <= set(items[0])


def test_audit_hash_chain_detects_tampering(client, h_super, h_officer_a):
    assert client.get("/api/v1/audit-logs/verify", headers=h_officer_a).status_code == 403
    ok = client.get("/api/v1/audit-logs/verify", headers=h_super).json()
    assert ok["ok"] is True and ok["checked"] > 5 and ok["broken_at_id"] is None
    with SessionLocal() as db:                       # entries link to each other
        a, b = db.execute(text("SELECT hash, prev_hash FROM audit_logs ORDER BY chain_seq DESC LIMIT 2")).all()
        assert a.prev_hash == b.hash and len(a.hash) == 64
    # simulate an attacker with database owner rights: bypass the append-only trigger and edit one entry
    def edit(entry_id, details_json):
        with SessionLocal() as db:
            db.execute(text("ALTER TABLE audit_logs DISABLE TRIGGER audit_logs_no_update"))
            db.execute(text("UPDATE audit_logs SET details = CAST(:d AS jsonb) WHERE id = :i"),
                       {"d": details_json, "i": entry_id})
            db.execute(text("ALTER TABLE audit_logs ENABLE TRIGGER audit_logs_no_update"))
            db.commit()

    with SessionLocal() as db:
        victim, original = db.execute(text(
            "SELECT id, details::text FROM audit_logs ORDER BY chain_seq LIMIT 1 OFFSET 2")).one()
    edit(victim, '{"tampered": true}')
    try:
        bad = client.get("/api/v1/audit-logs/verify", headers=h_super).json()
        assert bad["ok"] is False and bad["broken_at_id"] == victim
    finally:
        edit(victim, original)                       # later tests expect an intact chain
    assert client.get("/api/v1/audit-logs/verify", headers=h_super).json()["ok"] is True
