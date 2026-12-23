"""Citizen timeline, and what the marketing site can read or send without an account."""
from __future__ import annotations

import pytest
from conftest import register_citizen

from ivvsp.routers import public

PLACE = {"lat": 31.515, "lng": 74.345}


@pytest.fixture()
def citizen(client, world):
    return register_citizen(client)[0]


def complain(client, h, **kw):
    r = client.post("/api/v1/citizen/complaints", headers=h, data={"category": "illegal_parking", "description": "Van on the footpath", **PLACE, **kw})
    assert r.status_code == 201, r.text
    return r.json()


def mine(client, h, i=0):
    return client.get("/api/v1/citizen/complaints", headers=h).json()[i]


def steps(c):
    return [s["step"] for s in c["timeline"]]


def test_timeline_follows_the_case_and_hides_staff_notes(client, world, citizen, h_zadmin_a, h_officer_a):
    c = complain(client, citizen)
    assert steps(c) == ["received"]
    case = client.post("/api/v1/cases", headers=h_zadmin_a, json={
        "title": "Footpath parking", "case_type": "other", "description": "From a complaint", "priority": "low", "zone_id": c["zone_id"]}).json()
    client.post(f"/api/v1/cases/{case['id']}/links", headers=h_zadmin_a, json={"target_type": "complaint", "target_id": c["id"], "note": "private"})
    client.post(f"/api/v1/cases/{case['id']}/assign", headers=h_zadmin_a, json={"officer_id": str(world["users"]["officer_a"]), "note": "secret note"})

    def move(status, h, **kw):
        r = client.post(f"/api/v1/cases/{case['id']}/status", headers=h, json={"status": status, **kw})
        assert r.status_code == 200, r.text
    move("in_progress", h_officer_a)
    move("under_review", h_officer_a)
    move("in_progress", h_zadmin_a, note="look again")         # back to the officer: nothing new for the citizen
    move("under_review", h_officer_a)
    move("closed", h_zadmin_a, resolution_notes="owner warned, internal", message_to_citizen="The van was moved. Thank you.")
    got = mine(client, citizen)
    assert steps(got) == ["received", "under_review", "assigned", "investigating", "resolved"]
    assert got["status"] == "resolved" and got["timeline"][-1]["message"] == "The van was moved. Thank you."
    assert got["admin_notes"] is None
    seen = str(got) + str(client.get("/api/v1/notifications", headers=citizen).json())
    for private in ("secret note", "internal", "look again", "private"):
        assert private not in seen
    assert "The van was moved" in seen
    move("in_progress", h_zadmin_a, note="new information")
    got = mine(client, citizen)
    assert got["status"] == "under_review" and steps(got)[-1] == "investigating"


def test_a_case_opened_with_an_officer_sends_one_message(client, world, citizen, h_zadmin_a):
    r = client.post("/api/v1/citizen/reports", headers=citizen, data={"report_type": "suspicious_vehicle", "description": "Parked for days", **PLACE}).json()
    client.post("/api/v1/cases", headers=h_zadmin_a, json={
        "title": "Parked car", "case_type": "other", "description": "From a report", "priority": "low", "zone_id": r["zone_id"],
        "report_ids": [r["id"]], "assigned_to": str(world["users"]["officer_a"])})
    got = client.get(f"/api/v1/citizen/reports/{r['id']}", headers=citizen).json()
    assert steps(got) == ["received", "assigned"]
    assert len([n for n in client.get("/api/v1/notifications", headers=citizen).json() if n["kind"] == "report_status"]) == 1


def test_a_decision_stands_when_the_case_closes_later(client, world, citizen, h_zadmin_a):
    c = complain(client, citizen)
    case = client.post("/api/v1/cases", headers=h_zadmin_a, json={
        "title": "Duplicate", "case_type": "other", "description": "Duplicate", "priority": "low", "zone_id": c["zone_id"]}).json()
    client.post(f"/api/v1/cases/{case['id']}/links", headers=h_zadmin_a, json={"target_type": "complaint", "target_id": c["id"]})
    client.post(f"/api/v1/review/complaints/{c['id']}", headers=h_zadmin_a, json={
        "status": "dismissed", "admin_notes": "time waster", "message_to_citizen": "We already have this report."})
    client.post(f"/api/v1/cases/{case['id']}/status", headers=h_zadmin_a, json={"status": "closed", "resolution_notes": "done"})
    got = mine(client, citizen)
    assert got["status"] == "dismissed" and steps(got) == ["received", "under_review", "dismissed"]
    assert "time waster" not in str(got)


def test_transparency_needs_no_account_and_names_nothing(client, world):
    public._cache["value"] = None
    r = client.get("/api/v1/public/transparency")
    assert r.status_code == 200
    body = r.json()
    assert body["cameras"] >= 1 and body["sightings_kept_days"] > 0
    assert all(isinstance(v, int) for k, v in body.items() if k != "as_of")


def test_demo_request_reaches_the_owner_only(client, world, h_super, h_zadmin_a):
    public.form_limit.hits.clear()
    form = {"name": "Sana Tariq", "email": "sana@example.com", "organisation": "Green Town", "message": "We have three gates"}
    assert client.post("/api/v1/public/demo-requests", json={**form, "website": "http://spam"}).status_code == 201
    assert client.post("/api/v1/public/demo-requests", json=form).status_code == 201
    assert client.get("/api/v1/contact-requests").status_code == 401
    assert client.get("/api/v1/contact-requests", headers=h_zadmin_a).status_code == 403
    rows = client.get("/api/v1/contact-requests", headers=h_super).json()
    assert [r["organisation"] for r in rows if r["kind"] == "demo"] == ["Green Town"]          # the bot's was dropped
    r = client.patch(f"/api/v1/contact-requests/{rows[0]['id']}", headers=h_super, json={"handled": True, "note": "called"})
    assert r.json()["handled_at"]
    assert client.post("/api/v1/public/demo-requests", json={**form, "email": "no"}).status_code == 422
    codes = [client.post("/api/v1/public/demo-requests", json=form).status_code for _ in range(6)]
    assert codes[-1] == 429


def test_deletion_request_once(client, world, citizen, h_super):
    assert client.post("/api/v1/citizen/deletion-request").status_code == 401
    assert client.post("/api/v1/citizen/deletion-request", headers=citizen).status_code == 201
    assert client.post("/api/v1/citizen/deletion-request", headers=citizen).status_code == 409
    assert [r for r in client.get("/api/v1/contact-requests", headers=h_super).json() if r["kind"] == "deletion"]
