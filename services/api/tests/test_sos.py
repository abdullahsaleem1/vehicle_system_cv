"""SOS calls: the caller, the control room, and what happens when nobody answers."""
from __future__ import annotations

import uuid
from datetime import datetime, timedelta, timezone

import pytest
from conftest import box, login, register_citizen
from sqlalchemy import select

from ivvsp.db import SessionLocal
from ivvsp.models import (Alert, AlertStatus, AuditLog, Camera, Gate, MembershipStatus, Notification, Role, Society, SocietyMembership,
                          StaffGate, User, Zone)
from ivvsp.security import hash_password
from ivvsp.sos import escalate_unanswered

HERE = {"lat": 31.1000, "lng": 74.1000, "accuracy_m": 12}


@pytest.fixture(scope="module")
def town(client, world):
    with SessionLocal() as db:
        s = Society(name="Help Town", city="Lahore")
        db.add(s)
        db.flush()
        z = Zone(name="Help Zone", city="Lahore", society_id=s.id, boundary=box(31.09, 74.09, 31.11, 74.11), center_lat=31.10,
                 center_lng=74.10)
        db.add(z)
        db.flush()
        g = Gate(zone_id=z.id, name="Help Gate")
        cam = Camera(name="Help Corner", zone_id=z.id, stream_url="rtsp://x/h", lat=31.1009, lng=74.1000)
        people = {k: User(name=f"help {k}", email=f"help_{k}@test.example.com", password_hash=hash_password("Passw0rd!test"), role=r,
                          zone_id=z.id if r != Role.GUARD else None, society_id=s.id, is_verified=True)
                  for k, r in (("op", Role.OPERATOR), ("officer", Role.OFFICER), ("guard", Role.GUARD))}
        db.add_all([g, cam, *people.values()])
        db.flush()
        db.add(StaffGate(user_id=people["guard"].id, gate_id=g.id))
        db.commit()
        ids = {"society": s.id, "zone": z.id, **{f"{k}_id": u.id for k, u in people.items()}}
    return {**ids, **{k: login(client, f"help_{k}@test.example.com") for k in ("op", "officer")}}


@pytest.fixture
def caller(client):
    phone = f"0301{uuid.uuid4().int % 10**7:07d}"
    headers, uid = register_citizen(client, phone=phone)
    return {"h": headers, "id": uuid.UUID(uid), "phone": phone}


def call(client, caller, code=201, **body):
    r = client.post("/api/v1/citizen/sos", headers=caller["h"], json={"kind": "robbery", **HERE, **body})
    assert r.status_code == code, r.text
    return r.json()


def alert_of(c):
    with SessionLocal() as db:
        return db.scalar(select(Alert).where(Alert.details["sos_id"].astext == c["id"]))


def kinds(user):
    with SessionLocal() as db:
        return [n.kind for n in db.scalars(select(Notification).where(Notification.user_id == user))]


def test_call_is_answered_and_closed(client, town, caller):
    c = call(client, caller, note="Two men on a motorcycle")
    assert c["status"] == "sent" and c["covered"] and c["located"]
    assert call(client, caller)["id"] == c["id"]                                 # pressed again: the same call
    a = alert_of(c)
    assert a.severity.value == "high" and "100 m from Help Corner" in a.title
    assert "alert" in kinds(town["officer_id"]) and "alert" in kinds(town["op_id"]) and "sos" in kinds(town["guard_id"])

    staff = client.get(f"/api/v1/sos/{c['id']}", headers=town["officer"]).json()
    assert staff["caller_phone"][-10:] == caller["phone"][-10:]
    assert staff["note"] == "Two men on a motorcycle" and staff["lat"] == HERE["lat"]
    client.get(f"/api/v1/sos/{c['id']}", headers=town["officer"])
    with SessionLocal() as db:
        assert len(db.scalars(select(AuditLog).where(AuditLog.action == "sos.opened", AuditLog.resource_id == c["id"])).all()) == 1

    act = lambda action, **b: client.post(f"/api/v1/alerts/{a.id}/actions", headers=town["officer"], json={"action": action, **b})  # noqa: E731
    assert act("acknowledge").status_code == 200
    mine = f"/api/v1/citizen/sos/{c['id']}"
    assert client.get(mine, headers=caller["h"]).json()["status"] == "accepted" and "sos_accepted" in kinds(caller["id"])
    client.post(mine + "/location", headers=caller["h"], json={"lat": 31.1009, "lng": 74.1})
    assert alert_of(c).details["place"] == "0 m from Help Corner"
    assert client.post(mine + "/safe", headers=caller["h"]).json()["safe"]
    assert alert_of(c).status == AlertStatus.ACKNOWLEDGED                        # staff still check
    assert act("close", note="Officer met the caller").status_code == 200
    assert client.get(mine, headers=caller["h"]).json()["status"] == "closed"
    assert client.get("/api/v1/citizen/sos", headers=caller["h"]).json() is None
    assert client.get(f"/api/v1/sos/{c['id']}", headers=town["officer"]).json()["outcome"] == "Officer met the caller"


def test_nobody_answers(client, town, caller):
    c = call(client, caller)
    with SessionLocal() as db:
        assert escalate_unanswered(db) == 0
        assert escalate_unanswered(db, datetime.now(timezone.utc) + timedelta(minutes=3)) >= 1
    assert alert_of(c).status == AlertStatus.ESCALATED and "sos_unanswered" in kinds(caller["id"])
    r = client.post(f"/api/v1/alerts/{alert_of(c).id}/actions", headers=town["op"], json={"action": "acknowledge"})
    assert r.status_code == 200 and client.get(f"/api/v1/citizen/sos/{c['id']}", headers=caller["h"]).json()["status"] == "accepted"


def test_a_phone_without_location_uses_the_callers_society(client, town, caller):
    with SessionLocal() as db:
        db.add(SocietyMembership(user_id=caller["id"], society_id=town["society"], unit="House 9", status=MembershipStatus.APPROVED))
        db.commit()
    c = call(client, caller, lat=None, lng=None, accuracy_m=None, kind="medical")
    assert not c["located"] and c["covered"]
    a = alert_of(c)
    assert a.zone_id == town["zone"] and "House 9" in a.title
    assert client.post(f"/api/v1/sos/{c['id']}/incident", headers=town["op"]).status_code == 409


def test_outside_the_town_the_caller_is_told(client, town, caller):
    assert call(client, caller, lat=25.0, lng=67.0)["covered"] is False


def test_vehicles_around_a_call(client, town, caller):
    c = call(client, caller)
    i = client.post(f"/api/v1/sos/{c['id']}/incident", headers=town["op"]).json()
    assert i["kind"] == "robbery" and client.post(f"/api/v1/sos/{c['id']}/incident", headers=town["op"]).json()["id"] == i["id"]
    assert client.get(f"/api/v1/incidents/{i['id']}/vehicles", headers=town["op"]).status_code == 200


def test_others_cannot_read_a_call(client, town, caller, h_zadmin_a):
    c = call(client, caller)
    other, _ = register_citizen(client)
    assert client.get(f"/api/v1/citizen/sos/{c['id']}", headers=other).status_code == 404
    assert client.get(f"/api/v1/sos/{c['id']}", headers=other).status_code == 403
    assert client.get(f"/api/v1/sos/{c['id']}", headers=h_zadmin_a).status_code == 403      # another zone
