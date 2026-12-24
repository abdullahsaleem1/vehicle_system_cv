"""Accidents, repeat dangerous drivers and dangerous roads."""
import base64
import uuid
from datetime import datetime, timedelta, timezone

import pytest
from conftest import INGEST, TINY_JPEG, login

from ivvsp.db import SessionLocal
from ivvsp.jobs import escalate_unacknowledged
from ivvsp.models import AlertType, Camera, CitizenVehicle, Role, User, VehicleVerification, Zone
from ivvsp.security import hash_password

API = "/api/v1"
PIC = base64.b64encode(TINY_JPEG).decode()


@pytest.fixture(scope="module")
def town(client, world):
    """A zone of its own, so the counts here do not depend on the other tests."""
    with SessionLocal() as db:
        z = Zone(name="Safety Zone", city="Lahore", boundary={"type": "Polygon", "coordinates": [[[74.40, 31.40], [74.42, 31.40], [74.42, 31.42], [74.40, 31.42], [74.40, 31.40]]]},
                 center_lat=31.41, center_lng=74.41, alert_thresholds={"min_plate_confidence": 0.4})
        db.add(z)
        db.flush()
        cams = [Camera(name=f"Road {n}", zone_id=z.id, stream_url="rtsp://x/r", lat=31.41 + n * 0.004, lng=74.41) for n in range(2)]
        people = [User(name=n, email=f"{n}@test.example.com", password_hash=hash_password("Passw0rd!test"), role=r, zone_id=z.id, is_verified=True)
                  for n, r in (("s_admin", Role.ZONE_ADMIN), ("s_operator", Role.OPERATOR), ("s_officer", Role.OFFICER))]
        db.add_all(cams + people)
        db.commit()
        ids = {"zone": z.id, "a": cams[0].id, "b": cams[1].id}
    return {**ids, **{n: login(client, f"{n}@test.example.com") for n in ("s_admin", "s_operator", "s_officer")}}


def incident(client, camera, kind, tracks, *, at=None, ref=None, plate=None, pictures=0, **details):
    r = client.post(f"{API}/ingest/anomalies", headers=INGEST, json={
        "camera_id": str(camera), "event_type": kind, "occurred_at": (at or datetime.now(timezone.utc)).isoformat(), "plate": plate,
        "track_id": tracks[0] if tracks else None, "confidence": 0.8, "client_event_id": ref or uuid.uuid4().hex,
        "details": {"track_ids": tracks, **details}, "snapshot_b64": PIC, "pictures_b64": [PIC] * pictures})
    assert r.status_code == 201, r.text
    return r.json()["alert_id"]


def sighting(client, camera, track, plate, *, at=None, **more):
    r = client.post(f"{API}/ingest/detections", headers=INGEST, json={
        "camera_id": str(camera), "detected_at": (at or datetime.now(timezone.utc)).isoformat(), "plate": plate,
        "plate_confidence": 0.95 if plate else None, "vehicle_confidence": 0.9, "vehicle_type": "car", "track_id": track, **more})
    assert r.status_code == 201, r.text
    return r.json()


def test_accident_reaches_the_zone_with_vehicles_and_pictures(client, town, world, h_super):
    now = datetime.now(timezone.utc)
    sighting(client, town["a"], 501, "AAA5011", at=now - timedelta(seconds=5), color="White")     # reported before the crash
    ref = uuid.uuid4().hex
    aid = incident(client, town["a"], "accident", [501, 502], at=now, ref=ref, pictures=3)
    sighting(client, town["a"], 502, "AAA5022", at=now + timedelta(seconds=4))                     # and after it
    sighting(client, town["a"], 503, None, at=now + timedelta(seconds=6))                          # somebody who saw it
    sighting(client, town["b"], 9, "AAA5022", at=now + timedelta(seconds=90))                      # where the second car went
    assert incident(client, town["a"], "accident", [501, 502], at=now, ref=ref) == aid             # sent twice, kept once

    # the camera kept watching: the second car drove off
    client.post(f"{API}/ingest/anomalies", headers=INGEST, json={
        "camera_id": str(town["a"]), "event_type": "accident_update", "occurred_at": now.isoformat(),
        "details": {"accident": ref, "vehicles": [{"track_id": 501, "left_scene": False}, {"track_id": 502, "left_scene": True, "left_after_s": 11}]}})

    a = client.get(f"{API}/safety/accidents/{aid}", headers=town["s_operator"]).json()
    assert (a["alert_type"], a["severity"], a["title"]) == ("accident", "high", "Possible accident at Road 0")
    vehicles = {v["track_id"]: v for v in a["details"]["vehicles"]}
    assert (vehicles[501]["plate"], vehicles[501]["color"], vehicles[501]["left_scene"]) == ("AAA5011", "White", False)
    assert (vehicles[502]["plate"], vehicles[502]["left_scene"], vehicles[502]["left_after_s"]) == ("AAA5022", True, 11)
    assert [w["track_id"] for w in a["witnesses"]] == [503]
    assert [(s["plate"], s["involved"], s["camera_name"]) for s in a["seen_after"]] == [("AAA5022", True, "Road 1")]

    # everyone who works in this zone is told, and nobody in another zone
    for who in ("s_admin", "s_operator", "s_officer"):
        notes = client.get(f"{API}/notifications", headers=town[who]).json()
        assert any(n["ref_id"] == aid for n in notes), who
    other = login(client, "officer_b@test.example.com")
    assert client.get(f"{API}/safety/accidents/{aid}", headers=other).status_code == 403

    # the pictures open for the zone's staff only
    assert len(a["pictures"]) == 3
    media = client.get(f"{API}/auth/me", headers=town["s_operator"])
    assert media.status_code == 200
    with SessionLocal() as db:
        from ivvsp.deps import load_access
        from ivvsp.logic import staff_may_open
        path = a["pictures"][1].removeprefix("/media/")
        for email, may in (("s_officer", True), ("officer_b", False)):
            u = db.query(User).filter_by(email=f"{email}@test.example.com").one()
            load_access(db, u)
            assert staff_may_open(db, u, path) is may


def test_two_reports_of_one_accident_are_one_alarm(client, town):
    at = datetime.now(timezone.utc) + timedelta(minutes=5)
    first = incident(client, town["b"], "accident", [21, 22], at=at, pictures=2)
    ref = uuid.uuid4().hex
    assert incident(client, town["b"], "accident", [22, 23], at=at + timedelta(seconds=20), ref=ref, pictures=2) == first
    assert incident(client, town["b"], "accident", [22, 23], at=at + timedelta(seconds=20), ref=ref, pictures=2) == first
    a = client.get(f"{API}/safety/accidents/{first}", headers=town["s_admin"]).json()
    assert [v["track_id"] for v in a["details"]["vehicles"]] == [21, 22, 23] and len(a["pictures"]) == 4
    assert incident(client, town["b"], "accident", [30], at=at + timedelta(minutes=4)) != first


def test_response_is_recorded(client, town):
    aid = incident(client, town["a"], "accident", [61], at=datetime.now(timezone.utc) + timedelta(minutes=20))
    url = f"{API}/safety/accidents/{aid}/response"
    a = client.post(url, headers=town["s_operator"], json={"called_1122": True}).json()
    called = a["details"]["response"]["called_1122_at"]
    assert a["status"] == "acknowledged" and a["details"]["response"]["called_1122_by"] == "s_operator"
    a = client.post(url, headers=town["s_officer"], json={"called_1122": True, "outcome": "confirmed", "injured": 2}).json()
    assert a["title"] == "Accident at Road 0"
    r = a["details"]["response"]
    assert (r["called_1122_at"], r["called_1122_by"], r["injured"], r["outcome"], r["decided_by"]) == (
        called, "s_operator", 2, "confirmed", "s_officer")

    wrong = incident(client, town["a"], "accident", [62], at=datetime.now(timezone.utc) + timedelta(minutes=30))
    a = client.post(f"{API}/safety/accidents/{wrong}/response", headers=town["s_operator"], json={"outcome": "false_alarm"}).json()
    assert a["status"] == "closed"
    assert client.post(f"{API}/safety/accidents/{wrong}/response", headers=town["s_operator"], json={"outcome": "confirmed"}).status_code == 409
    # the camera learns the place of a false alarm, and forgets nothing else
    odd = incident(client, town["a"], "accident", [64], at=datetime.now(timezone.utc) + timedelta(minutes=40), place_share=[0.4, 0.6])
    client.post(f"{API}/safety/accidents/{odd}/response", headers=town["s_operator"], json={"outcome": "false_alarm"})
    cams = {c["id"]: c["false_accidents"] for c in client.get(f"{API}/ingest/cameras", headers=INGEST).json()}
    assert cams[str(town["a"])] == [[0.4, 0.6, 0.8]] and cams[str(town["b"])] == []
    # other alerts have no accident page
    other = incident(client, town["a"], "wrong_way", [63])
    assert client.get(f"{API}/safety/accidents/{other}", headers=town["s_operator"]).status_code == 404


def test_an_unanswered_accident_is_escalated_before_other_alerts(client, town):
    acc = incident(client, town["a"], "accident", [71], at=datetime.now(timezone.utc) + timedelta(minutes=40))
    odd = incident(client, town["a"], "wrong_way", [72])
    with SessionLocal() as db:
        escalate_unacknowledged(db, 3, datetime.now(timezone.utc) + timedelta(minutes=4), AlertType.ACCIDENT)
    state = {i: client.get(f"{API}/alerts/{i}", headers=town["s_admin"]).json()["status"] for i in (acc, odd)}
    assert state == {acc: "escalated", odd: "new"}


def test_repeat_drivers_and_a_warning(client, town):
    first = incident(client, town["a"], "wrong_way", [81], plate="BAD8181")
    incident(client, town["b"], "wrong_way", [82])
    sighting(client, town["b"], 82, "BAD8181")                 # the plate was read only later
    incident(client, town["b"], "stopped_vehicle", [83], plate="BAD8181")          # parking is not dangerous driving
    incident(client, town["a"], "accident", [84], at=datetime.now(timezone.utc) + timedelta(minutes=50))
    sighting(client, town["a"], 84, "BAD8181", at=datetime.now(timezone.utc) + timedelta(minutes=50))
    incident(client, town["a"], "wrong_way", [85], plate="ONE8585")

    rows = client.get(f"{API}/safety/drivers", headers=town["s_admin"]).json()
    row = next(r for r in rows if r["plate"] == "BAD8181")
    assert (row["offences"], row["accidents"], row["kinds"], len(row["events"])) == (2, 1, {"wrong_way": 2}, 3)
    assert "ONE8585" not in [r["plate"] for r in rows]

    url = f"{API}/safety/drivers/BAD-8181/warning"
    assert client.post(url, headers=town["s_admin"], json={}).status_code == 409              # not a resident
    with SessionLocal() as db:
        owner = User(name="s_owner", email="s_owner@test.example.com", password_hash=hash_password("Passw0rd!test"), role=Role.CITIZEN, is_verified=True)
        db.add(owner)
        db.flush()
        db.add(CitizenVehicle(owner_id=owner.id, plate="BAD8181", make="Honda", model="City", color="White", year=2020,
                              verification=VehicleVerification.VERIFIED))
        db.commit()
    assert client.post(url, headers=town["s_operator"], json={}).status_code == 403
    assert client.post(url, headers=town["s_admin"], json={}).json() == {"sent_to": 1}
    note = client.get(f"{API}/notifications", headers=login(client, "s_owner@test.example.com")).json()[0]
    assert note["kind"] == "driving_warning" and "wrong-way driving (2)" in note["body"]
    row = next(r for r in client.get(f"{API}/safety/drivers", headers=town["s_admin"]).json() if r["plate"] == "BAD8181")
    assert row["last_warned_at"] and row["is_resident"]

    # a dismissed alert was not an offence, unless it was checked and found right
    client.post(f"{API}/alerts/{first}/actions", headers=town["s_admin"], json={"action": "dismiss", "note": "Verified, no action needed"})
    assert "BAD8181" in [r["plate"] for r in client.get(f"{API}/safety/drivers", headers=town["s_admin"]).json()]
    first = next(e["alert_id"] for e in row["events"] if e["kind"] == "wrong_way" and e["alert_id"] != first)
    client.post(f"{API}/alerts/{first}/actions", headers=town["s_admin"], json={"action": "dismiss"})
    assert "BAD8181" not in [r["plate"] for r in client.get(f"{API}/safety/drivers", headers=town["s_admin"]).json()]


def test_dangerous_roads(client, town):
    before = {r["camera_name"]: r for r in client.get(f"{API}/safety/roads", headers=town["s_operator"]).json()}
    incident(client, town["b"], "wrong_way", [91])
    after = client.get(f"{API}/safety/roads", headers=town["s_operator"]).json()
    row = next(r for r in after if r["camera_name"] == "Road 1")
    assert row["wrong_way"] == before.get("Road 1", {"wrong_way": 0})["wrong_way"] + 1
    assert {r["zone_name"] for r in after} == {"Safety Zone"} and row["lat"] == pytest.approx(31.414)
    assert [r["accidents"] for r in after] == sorted((r["accidents"] for r in after), reverse=True)


def look(*mix):
    """A signature: the same mix looks the same."""
    v = [0.0] * 512
    for i, x in mix:
        v[i] = x
    return {"embedding": v, "embedding_version": "test-1"}


def test_a_stolen_car_without_its_plate_is_found_by_its_looks(client, town):
    sighting(client, town["a"], 201, "STL2010", color="Red", **look((0, 1.0)))
    client.post(f"{API}/watchlist", headers=town["s_admin"], json={"plate": "STL-2010", "reason": "stolen"}).raise_for_status()

    def found():
        rows = client.get(f"{API}/alerts", params={"alert_type": "watchlist_hit", "plate": "STL2010"}, headers=town["s_operator"]).json()["items"]
        return [a for a in rows if a["details"].get("by_looks")]
    sighting(client, town["b"], 202, None, color="White", **look((0, 0.9), (1, 0.4)))      # alike, but another colour
    sighting(client, town["b"], 203, None, color="Red", **look((0, 0.4), (1, 0.9)))        # a red car, not alike
    sighting(client, town["b"], 204, "OTH2040", color="Red", **look((0, 0.9), (1, 0.4)))   # alike, but its plate was read
    assert found() == []
    sighting(client, town["b"], 205, None, color="Red", **look((0, 0.9), (1, 0.4)))
    sighting(client, town["b"], 206, None, color="Red", **look((0, 0.9), (1, 0.4)))        # told once an hour
    (a,) = found()
    assert a["severity"] == "medium" and a["title"] == "Looks like the stolen STL-2010, with no readable plate" and a["details"]["unconfirmed"]


def test_a_vehicle_that_left_an_accident_is_followed(client, town):
    now = datetime.now(timezone.utc) + timedelta(minutes=70)
    ref = uuid.uuid4().hex
    aid = incident(client, town["a"], "accident", [301, 302], at=now, ref=ref)
    sighting(client, town["a"], 301, None, at=now + timedelta(seconds=2), color="Blue", **look((7, 1.0)))
    sighting(client, town["b"], 11, "LFT3011", at=now + timedelta(minutes=2), color="Blue", **look((7, 1.0)))     # not known yet that it left
    client.post(f"{API}/ingest/anomalies", headers=INGEST, json={
        "camera_id": str(town["a"]), "event_type": "accident_update", "occurred_at": now.isoformat(),
        "details": {"accident": ref, "vehicles": [{"track_id": 301, "left_scene": True, "left_after_s": 5}]}})
    sighting(client, town["b"], 12, "LFT3011", at=now + timedelta(minutes=14), color="Blue", **look((7, 0.9), (8, 0.3)))
    sighting(client, town["b"], 13, "XXX3013", at=now + timedelta(minutes=15), color="Blue", **look((9, 1.0)))
    a = client.get(f"{API}/safety/accidents/{aid}", headers=town["s_operator"]).json()
    assert [(d["plate"], d["camera_name"]) for d in a["leads"]] == [("LFT3011", "Road 1")]
    notes = client.get(f"{API}/notifications", headers=town["s_admin"]).json()
    assert any(n["title"].startswith("May be the vehicle that left") and "LFT-3011" in n["body"] for n in notes)
