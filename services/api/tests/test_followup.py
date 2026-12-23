"""Citizens' reports: the deadline, what the cameras saw, and opening a report again."""
from __future__ import annotations

import uuid
from datetime import datetime, timedelta, timezone

import pytest
from conftest import box, jpeg_file, login, register_citizen
from sqlalchemy import select
from test_incidents import see

from ivvsp.db import SessionLocal
from ivvsp.followup import mark_late
from ivvsp.models import Camera, Complaint, Notification, Role, User, Zone
from ivvsp.security import hash_password

AT = datetime.now(timezone.utc).replace(microsecond=0) - timedelta(hours=3)
HERE = {"lat": "31.3001", "lng": "74.4001"}


@pytest.fixture(scope="module")
def street(client, world):
    with SessionLocal() as db:
        z = Zone(name="Follow Zone", city="Lahore", boundary=box(31.29, 74.39, 31.31, 74.41), center_lat=31.30, center_lng=74.40,
                 alert_thresholds={"min_plate_confidence": 0.4})
        db.add(z)
        db.flush()
        cams = [Camera(name=n, zone_id=z.id, stream_url="rtsp://x/f", lat=lat, lng=74.40) for n, lat in
                (("Follow Corner", 31.3000), ("Follow Far", 31.3080))]
        boss = User(name="follow boss", email="follow_boss@test.example.com", password_hash=hash_password("Passw0rd!test"),
                    role=Role.ZONE_ADMIN, zone_id=z.id, is_verified=True)
        db.add_all([*cams, boss])
        db.commit()
        ids = {"zone": z.id, "near": cams[0].id, "far": cams[1].id, "boss_id": boss.id}
    return {**ids, "boss": login(client, "follow_boss@test.example.com")}


@pytest.fixture(scope="module")
def citizen(client, world):
    headers, uid = register_citizen(client)
    return {"h": headers, "id": uuid.UUID(uid)}


def complain(client, citizen, **data):
    r = client.post("/api/v1/citizen/complaints", headers=citizen["h"],
                    data={"category": "reckless_driving", "description": "A car raced past the school", **HERE, **data})
    assert r.status_code == 201, r.text
    return r.json()


def cameras(client, street, c, source="complaints"):
    r = client.get(f"/api/v1/review/{source}/{c['id']}/cameras", headers=street["boss"])
    assert r.status_code == 200, r.text
    return r.json()


def said(user, kind):
    with SessionLocal() as db:
        return db.scalars(select(Notification).where(Notification.user_id == user, Notification.kind == kind)
                          .order_by(Notification.created_at)).all()


def test_cameras_at_the_time_that_the_citizen_gave(client, street, citizen):
    see(client, street["near"], AT, "FLW1001", color="White")
    see(client, street["near"], AT + timedelta(minutes=10), "FLW1002")
    see(client, street["near"], AT + timedelta(hours=2), "FLW1003")               # much later
    see(client, street["far"], AT + timedelta(minutes=40), "FLW1002")             # the named plate, further on
    c = complain(client, citizen, plate="FLW-1002", occurred_at=AT.isoformat(), time_margin_min="0")
    assert "was seen at Follow Corner" in said(street["boss_id"], "complaint")[-1].body
    e = cameras(client, street, c)
    assert e["time_given"] and [x["name"] for x in e["cameras"]] == ["Follow Corner"]
    assert [v["plate"] for v in e["vehicles"]] == ["FLW1002", "FLW1001"]           # the named plate first
    assert [d["camera_name"] for d in e["plate_seen"]] == ["Follow Corner", "Follow Far"]


def test_dangerous_driving_seen_by_the_camera_is_shown(client, street, citizen):
    from conftest import INGEST
    r = client.post("/api/v1/ingest/anomalies", headers=INGEST, json={
        "camera_id": str(street["near"]), "event_type": "wrong_way", "confidence": 0.9, "occurred_at": datetime.now(timezone.utc).isoformat()})
    assert r.status_code in (200, 201), r.text
    e = cameras(client, street, complain(client, citizen))
    assert not e["time_given"] and "wrong_way" in [x["details"].get("event_type") for x in e["events"]]


def test_without_a_place_only_the_plate_is_looked_up(client, street, citizen):
    c = complain(client, citizen, lat="", lng="", address="Near the school", plate="FLW1001", occurred_at=AT.isoformat())
    r = client.get(f"/api/v1/review/complaints/{c['id']}/cameras", headers=street["boss"])
    assert r.status_code == 403                                                   # no zone: the platform owner routes it


def test_report_to_incident(client, street, citizen):
    c = complain(client, citizen, occurred_at=AT.isoformat())
    url = f"/api/v1/review/complaints/{c['id']}/incident"
    i = client.post(url, headers=street["boss"]).json()
    assert c["reference"] in i["description"] and client.post(url, headers=street["boss"]).json()["id"] == i["id"]
    assert client.get(f"/api/v1/incidents/{i['id']}/vehicles", headers=street["boss"]).json()["vehicles_found"] >= 2


def test_late_answer_is_told_to_senior_staff_and_the_citizen(client, street, citizen):
    c = complain(client, citizen, category="illegal_parking")
    due = datetime.fromisoformat(c["due_at"])
    assert timedelta(hours=23) < due - datetime.now(timezone.utc) <= timedelta(hours=24) and not c["late"]
    with SessionLocal() as db:
        row = db.get(Complaint, uuid.UUID(c["id"]))
        row.created_at, row.due_at = row.created_at - timedelta(hours=25), row.due_at - timedelta(hours=25)
        db.commit()
        assert mark_late(db) == 1 and mark_late(db) == 0
    assert said(street["boss_id"], "complaint_late")
    mine = next(x for x in client.get("/api/v1/citizen/complaints", headers=citizen["h"]).json() if x["id"] == c["id"])
    assert mine["late"] and mine["timeline"][-1]["step"] == "late"
    before = client.get("/api/v1/review/deadlines", headers=street["boss"]).json()
    assert before["late"] == 1
    client.post(f"/api/v1/review/complaints/{c['id']}", headers=street["boss"], json={"status": "resolved"})
    after = client.get("/api/v1/review/deadlines", headers=street["boss"]).json()
    assert after["late"] == 0 and after["answered"] == before["answered"] + 1 and after["answered_in_time"] == before["answered_in_time"]
    client.post(f"/api/v1/citizen/complaints/{c['id']}/reopen", headers=citizen["h"], json={"message": "It is still there"})
    again = client.get("/api/v1/review/deadlines", headers=street["boss"]).json()
    assert again["late"] == 0 and again["answered_in_time"] == after["answered_in_time"]   # a new deadline hides nothing


def test_not_solved_opens_it_again_once(client, street, citizen):
    c = complain(client, citizen, category="road_hazard")
    url = f"/api/v1/citizen/complaints/{c['id']}/reopen"
    body = {"message": "The hole is still there"}
    assert client.post(url, headers=citizen["h"], json=body).status_code == 409     # nobody answered it yet
    client.post(f"/api/v1/review/complaints/{c['id']}", headers=street["boss"], json={"status": "resolved"})
    assert client.post(url, headers=register_citizen(client)[0], json=body).status_code == 404
    r = client.post(url, headers=citizen["h"], json=body)
    assert r.status_code == 200 and r.json()["status"] == "under_review" and r.json()["timeline"][-1]["message"] == body["message"]
    assert said(street["boss_id"], "complaint_reopened")
    client.post(f"/api/v1/review/complaints/{c['id']}", headers=street["boss"], json={"status": "resolved"})
    assert client.post(url, headers=citizen["h"], json=body).status_code == 409     # once


def test_reports_have_a_deadline_too(client, street, citizen):
    r = client.post("/api/v1/citizen/reports", headers=citizen["h"], data={
        "report_type": "suspicious_vehicle", "description": "The same van every night", "plate": "FLW1001", **HERE,
        "occurred_at": AT.isoformat(), "time_margin_min": "30"}, files={"files": jpeg_file()})
    assert r.status_code == 201 and r.json()["due_at"], r.text
    e = cameras(client, street, r.json(), "reports")
    assert e["margin_min"] == 45 and e["vehicles"][0]["plate"] == "FLW1001"
