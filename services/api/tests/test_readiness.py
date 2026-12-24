"""The security readiness report: camera downtime, holes in the gate record, answer times, and who may read it."""
from __future__ import annotations

from datetime import datetime, timedelta, timezone

import pytest
from conftest import box, login
from sqlalchemy import select

from ivvsp import audit
from ivvsp.db import SessionLocal
from ivvsp.models import (Alert, AlertType, AuditLog, Camera, CameraHealth, Detection, EdgeSyncBatch, Gate, GateDirection, GateEvent, Role, Severity,
                          Society, SosCall, SosKind, User, Visit, VisitorKind, VisitStatus, Zone)
from ivvsp.readiness import _down_hours, report
from ivvsp.security import hash_password

NOW = datetime.now(timezone.utc)


def ago(**k):
    return NOW - timedelta(**k)


@pytest.fixture(scope="module")
def town(client, world):
    with SessionLocal() as db:
        s = Society(name="Ready Town", city="Lahore")
        db.add(s)
        db.flush()
        zones = [Zone(name=f"Ready {n}", city="Lahore", society_id=s.id, boundary=box(31.2, 74.6 + i / 10, 31.21, 74.61 + i / 10),
                      center_lat=31.2, center_lng=74.6 + i / 10) for i, n in enumerate(("North", "South"))]
        db.add_all(zones)
        db.flush()
        gate = Gate(name="Ready Gate", zone_id=zones[0].id)
        db.add(gate)
        db.flush()

        def cam(name, health=CameraHealth.ONLINE, **k):
            c = Camera(name=name, zone_id=zones[0].id, stream_url="rtsp://x/r", lat=31.2, lng=74.6, health_status=health, last_seen_at=NOW,
                       created_at=ago(days=60), **k)
            db.add(c)
            db.flush()
            return c
        good, bad, edge = cam("Good", gate_id=gate.id, gate_direction=GateDirection.ENTRY), cam("Bad", CameraHealth.OFFLINE), cam("Edge", is_edge=True)

        def change(c, status, **when):
            db.add(AuditLog(action="camera.health_changed", resource_type="camera", resource_id=str(c.id), details={"status": status}, created_at=ago(**when)))
            db.flush()
        change(bad, "online", days=50)
        change(bad, "offline", hours=24)
        change(edge, "online", days=50)
        change(edge, "offline_caching", hours=50)
        change(edge, "online", hours=40)
        db.add(EdgeSyncBatch(camera_id=edge.id, received=1, inserted=1, duplicates=0, errors=0, offline_from=ago(hours=51), offline_to=ago(hours=39)))
        db.add(Detection(camera_id=good.id, zone_id=zones[0].id, plate="RDY1001", source="live", detected_at=ago(hours=1)))

        for days in (5, 1):                                             # nothing on the days between
            v = Visit(society_id=s.id, plate="RDY1001", kind=VisitorKind.UNKNOWN, status=VisitStatus.LEFT, entry_gate_id=gate.id, created_at=ago(days=days))
            db.add(v)
            db.flush()
            db.add(GateEvent(gate_id=gate.id, visit_id=v.id, plate="RDY1001", direction=GateDirection.ENTRY, occurred_at=ago(days=days)))
        boss = User(name="Ready Boss", email="ready_boss@test.example.com", password_hash=hash_password("Passw0rd!test"), role=Role.SOCIETY_ADMIN,
                    society_id=s.id, is_verified=True)
        auditor = User(name="Ready Auditor", email="ready_auditor@test.example.com", password_hash=hash_password("Passw0rd!test"), role=Role.AUDITOR,
                       society_id=s.id, is_verified=True)
        db.add_all([boss, auditor])
        db.flush()
        alerts = [Alert(alert_type=AlertType.WATCHLIST_HIT, severity=Severity.HIGH, title="t", zone_id=zones[0].id, created_at=ago(minutes=m)) for m in (90, 60, 1)]
        db.add_all(alerts)
        db.flush()
        e = audit.record(db, "alert.acknowledge", actor=boss, resource_type="alert", resource_id=alerts[0].id)
        e.created_at = ago(minutes=88)
        db.add(SosCall(reference="SOS-READY", citizen_id=boss.id, kind=SosKind.MEDICAL, zone_id=zones[0].id, created_at=ago(hours=2),
                       accepted_at=ago(hours=2) + timedelta(minutes=10)))
        db.commit()
        out = {"id": str(s.id), "gate": gate.id}
    return {**out, "boss": login(client, "ready_boss@test.example.com"), "auditor": login(client, "ready_auditor@test.example.com")}


def read(client, headers, **q):
    r = client.get("/api/v1/readiness", headers=headers, params=q)
    assert r.status_code == 200, r.text
    return r.json(), {c["key"]: c for c in r.json()["checks"]}


def test_report(client, town):
    r, checks = read(client, town["auditor"], society_id=town["id"])
    cams = {c["name"]: c for c in r["cameras"]}
    assert cams["Good"]["uptime"] == 100 and not cams["Good"]["silent"]
    assert cams["Bad"]["hours_down"] == pytest.approx(24, abs=0.2) and cams["Bad"]["times_down"] == 1 and cams["Bad"]["uptime"] == pytest.approx(96.7, abs=0.1)
    assert cams["Edge"]["hours_down"] == 0 and cams["Edge"]["silent"]             # it kept its records and sent them later
    assert checks["cameras_working"]["status"] == "problem" and "Bad" in checks["cameras_working"]["finding"]
    assert "Ready South" in checks["coverage"]["finding"] and checks["gate_cameras"]["status"] == "problem"      # no exit camera
    assert len(r["gates"][0]["days_without_record"]) == 3 and checks["gate_records"]["status"] == "problem"
    assert checks["visitor_records"]["status"] == checks["gate_guards"]["status"] == checks["resident_records"]["status"] == "attention"
    assert r["response"]["alerts"] == {"total": 2, "answered": 1, "in_time": 1, "median_minutes": 2.0, "limit_minutes": 5}    # the third is new
    assert r["response"]["sos"]["in_time"] == 0 and checks["response_sos"]["status"] == "problem"
    assert checks["complaints"]["status"] == "none" and r["staff"] == {"society_admin": 1, "auditor": 1}


def test_only_the_own_society(client, world, town):
    with SessionLocal() as db:
        other = db.scalar(select(Society.id).where(Society.name != "Ready Town")) or Society(name="Other Ready Town")
        if isinstance(other, Society):
            db.add(other)
            db.commit()
            other = other.id
    assert client.get("/api/v1/readiness", headers=town["boss"], params={"society_id": str(other)}).status_code == 403
    r, _ = read(client, town["boss"])
    assert r["zones"] == ["Ready North", "Ready South"]


def test_a_place_without_gates_or_cameras_still_has_a_report():
    with SessionLocal() as db:
        r = report(db, frozenset(), None)
    keys = {c["key"]: c["status"] for c in r["checks"]}
    assert "gate_records" not in keys and r["people"] is None and keys["cameras_working"] == "problem"


def test_down_hours():
    t = [NOW + timedelta(hours=h) for h in range(11)]
    assert _down_hours([], t[0], t[10], [], "offline") == (10, 1)
    assert _down_hours([(t[2], "offline"), (t[3], "offline_caching"), (t[5], "online"), (t[8], "offline")], t[0], t[10], [], "online") == (5, 2)
    assert _down_hours([(t[2], "offline_caching"), (t[6], "online")], t[0], t[10], [(t[3], t[6])], "online") == (1, 1)
