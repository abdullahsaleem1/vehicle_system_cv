"""The parked lock, the owner's answer and the one-tap theft report."""
from __future__ import annotations

import uuid
from datetime import datetime, timedelta, timezone

import pytest
from conftest import box, jpeg_file, login, register_citizen
from sqlalchemy import select
from test_incidents import see

from ivvsp import crypto
from ivvsp.db import SessionLocal
from ivvsp.models import (Alert, AlertStatus, AlertType, Camera, CitizenVehicle, Gate, GateDirection, Incident, Notification,
                          RegistryVehicle, Role, Society, StaffGate, User, WatchlistEntry, WatchStatus, Zone)
from ivvsp.protection import locked_since
from ivvsp.security import hash_password

NOW = datetime.now(timezone.utc)


@pytest.fixture(scope="module")
def town(client, world):
    with SessionLocal() as db:
        s = Society(name="Lock Town", city="Lahore")
        db.add(s)
        db.flush()
        z = Zone(name="Lock Zone", city="Lahore", society_id=s.id, boundary=box(31.20, 74.20, 31.22, 74.22), center_lat=31.21,
                 center_lng=74.21, alert_thresholds={"min_plate_confidence": 0.4})
        db.add(z)
        db.flush()
        g = Gate(zone_id=z.id, name="South Gate")
        db.add(g)
        db.flush()
        street = Camera(name="Lock Street", zone_id=z.id, stream_url="rtsp://x/l1", lat=31.2100, lng=74.2100)
        park = Camera(name="Lock Park", zone_id=z.id, stream_url="rtsp://x/l2", lat=31.2110, lng=74.2100)
        out = Camera(name="South Exit", zone_id=z.id, stream_url="rtsp://x/l3", lat=31.2120, lng=74.2100, gate_id=g.id,
                     gate_direction=GateDirection.EXIT)
        way_in = Camera(name="South Entry", zone_id=z.id, stream_url="rtsp://x/l4", lat=31.2120, lng=74.2101, gate_id=g.id,
                        gate_direction=GateDirection.ENTRY)
        guard = User(name="lock guard", email="lock_guard@test.example.com", password_hash=hash_password("Passw0rd!test"),
                     role=Role.GUARD, society_id=s.id, is_verified=True)
        boss = User(name="lock boss", email="lock_boss@test.example.com", password_hash=hash_password("Passw0rd!test"),
                    role=Role.ZONE_ADMIN, zone_id=z.id, is_verified=True)
        db.add_all([street, park, out, way_in, guard, boss])
        db.flush()
        db.add(StaffGate(user_id=guard.id, gate_id=g.id))
        db.commit()
        ids = {"zone": z.id, "street": street.id, "park": park.id, "out": out.id, "in": way_in.id, "guard": guard.id, "boss_id": boss.id}
    return {**ids, "boss": login(client, "lock_boss@test.example.com")}


@pytest.fixture
def car(client):
    """A new citizen with one vehicle whose papers match the registry."""
    n = uuid.uuid4().int
    cnic, plate = f"35202-{n % 10**7:07d}-3", f"LK{chr(65 + n % 26)}{n // 100 % 10**4:04d}"
    with SessionLocal() as db:
        db.add(RegistryVehicle(plate=plate, make="Toyota", model="Corolla", color="White", year=2020, body_type="Sedan",
                               province="Punjab", owner_name_enc=crypto.encrypt("Lock Owner"), owner_cnic_enc=crypto.encrypt(cnic),
                               owner_cnic_index=crypto.blind_index(cnic), registered_on=datetime(2020, 1, 1).date()))
        db.commit()
    headers, uid = register_citizen(client, cnic=cnic)
    r = client.post("/api/v1/citizen/vehicles", headers=headers, data={"plate": plate, "year": "2020"}, files={"document": jpeg_file()})
    assert r.status_code == 201 and r.json()["verification"] == "verified", r.text
    return {"h": headers, "uid": uuid.UUID(uid), "plate": plate, "url": f"/api/v1/citizen/vehicles/{r.json()['id']}"}


def patch(client, car, code=200, **body):
    r = client.patch(car["url"], headers=car["h"], json=body)
    assert r.status_code == code, r.text
    return r.json()


def mine(client, car):
    return client.get("/api/v1/citizen/vehicles", headers=car["h"]).json()[0]


def lock(client, car, ago=timedelta(hours=2)):
    assert patch(client, car, locked=True)["locked"]
    with SessionLocal() as db:
        db.scalar(select(CitizenVehicle).where(CitizenVehicle.plate == car["plate"])).locked_at = NOW - ago
        db.commit()


def alerts(car, kind=AlertType.PARKED_VEHICLE_MOVED):
    with SessionLocal() as db:
        return db.scalars(select(Alert).where(Alert.plate == car["plate"], Alert.alert_type == kind)).all()


def messages(user, kind):
    with SessionLocal() as db:
        return db.scalars(select(Notification).where(Notification.user_id == user, Notification.kind == kind)).all()


def test_unlocked_vehicle_only_reports_its_sighting(client, town, car):
    see(client, town["street"], NOW, car["plate"])
    assert not alerts(car) and len(messages(car["uid"], "vehicle_sighting")) == 1


def test_locked_vehicle_asks_the_owner_who_answers(client, town, car):
    lock(client, car)
    see(client, town["street"], NOW, car["plate"])
    [a] = alerts(car)
    assert a.severity.value == "medium" and a.details["owner_answer"] == "waiting"
    assert "Is it you" in messages(car["uid"], "parked_vehicle_moved")[0].title and not messages(car["uid"], "vehicle_sighting")
    assert mine(client, car)["moved"]["camera_name"] == "Lock Street"
    v = patch(client, car, locked=False)                                          # "it is me"
    assert not v["locked"] and v["moved"] is None
    [a] = alerts(car)
    assert a.status == AlertStatus.CLOSED and "owner says it is them" in a.admin_action
    see(client, town["park"], NOW + timedelta(seconds=30), car["plate"])
    assert len(alerts(car)) == 1


def test_leaving_the_town_is_urgent_and_the_gate_guard_hears_of_it(client, town, car):
    lock(client, car)
    see(client, town["street"], NOW - timedelta(minutes=3), car["plate"])
    see(client, town["out"], NOW, car["plate"])
    [a] = alerts(car)
    assert a.severity.value == "high" and a.details["leaving"] and a.details["sightings"] == 2
    assert len(messages(car["uid"], "parked_vehicle_moved")) == 2
    assert [m for m in messages(town["guard"], "stop_vehicle") if car["plate"][3:] in m.title]


def test_a_car_parked_in_view_of_a_camera_does_not_count(client, town, car):
    spot = {"x1": 100, "y1": 100, "x2": 300, "y2": 220}
    see(client, town["street"], NOW - timedelta(hours=3), car["plate"], vehicle_bbox=spot)
    lock(client, car)
    see(client, town["street"], NOW - timedelta(hours=1), car["plate"], vehicle_bbox={**spot, "x2": 304})
    assert not alerts(car)
    see(client, town["street"], NOW, car["plate"], vehicle_bbox={"x1": 500, "y1": 100, "x2": 700, "y2": 220})
    assert len(alerts(car)) == 1


def test_nightly_lock(client, town, car):
    patch(client, car, 422, night_lock_from="23:00")
    patch(client, car, 422, night_lock_from="25:00", night_lock_to="06:00")
    patch(client, car, night_lock_from="23:00", night_lock_to="06:00")
    with SessionLocal() as db:
        v = db.scalar(select(CitizenVehicle).where(CitizenVehicle.plate == car["plate"]))
        at = lambda day, hour: datetime(2026, 3, day, hour, 30, tzinfo=timezone.utc) - timedelta(hours=5)   # noqa: E731
        start = datetime(2026, 3, 1, 18, 0, tzinfo=timezone.utc)
        assert locked_since(v, at(1, 23)) == (start, False) == locked_since(v, at(2, 5))      # one night, two dates
        assert locked_since(v, at(1, 22))[0] is None and locked_since(v, at(2, 6))[0] is None
        v.unlocked_at = at(2, 1)
        assert locked_since(v, at(2, 5))[0] is None and locked_since(v, at(2, 23))[0] is not None   # only this night
        db.rollback()


def test_coming_home_late_is_not_a_theft(client, town, car):
    local = (NOW + timedelta(hours=5))
    patch(client, car, night_lock_from=(local - timedelta(hours=2)).strftime("%H:%M"),
          night_lock_to=(local + timedelta(hours=2)).strftime("%H:%M"))
    see(client, town["in"], NOW - timedelta(minutes=50), car["plate"])            # drives in
    see(client, town["street"], NOW - timedelta(minutes=48), car["plate"])        # and on to the house
    assert not alerts(car)
    see(client, town["park"], NOW, car["plate"])                                  # 48 minutes later it moves again
    assert len(alerts(car)) == 1


def test_stolen_goes_on_the_watchlist_at_once_and_found_takes_it_off(client, town, car):
    see(client, town["street"], NOW - timedelta(minutes=20), car["plate"])
    lock(client, car, ago=timedelta(minutes=10))
    see(client, town["park"], NOW - timedelta(minutes=5), car["plate"])
    r = client.post(car["url"] + "/stolen", headers=car["h"], json={"note": "It was outside my house."})
    assert r.status_code == 200 and r.json()["reported_stolen"] and not r.json()["locked"] and r.json()["moved"] is None
    assert client.post(car["url"] + "/stolen", headers=car["h"], json={}).status_code == 409
    [moved] = alerts(car)
    [report] = alerts(car, AlertType.SUSPICIOUS_REPORT)
    assert moved.details["owner_answer"] == "stolen" and moved.severity.value == "high" == report.severity.value
    assert report.zone_id == town["zone"] and "Lock Park" in report.details["last_seen"]
    with SessionLocal() as db:
        i = db.scalar(select(Incident).where(Incident.created_by == car["uid"]))
        assert i.kind.value == "theft" and car["plate"][3:] in i.description          # staff can search around it
        incident = str(i.id)
    assert client.get(f"/api/v1/incidents/{incident}/vehicles", headers=town["boss"]).status_code == 200
    see(client, town["out"], NOW, car["plate"])
    assert len(alerts(car, AlertType.WATCHLIST_HIT)) == 1
    assert "reported stolen" in messages(town["guard"], "stop_vehicle")[-1].body or any(
        "reported stolen" in m.body for m in messages(town["guard"], "stop_vehicle"))
    [mine_report] = client.get("/api/v1/citizen/reports", headers=car["h"]).json()
    assert mine_report["status"] == "under_review"

    r = client.post(car["url"] + "/found", headers=car["h"])
    assert r.status_code == 200 and not r.json()["reported_stolen"]
    with SessionLocal() as db:
        assert db.scalar(select(WatchlistEntry).where(WatchlistEntry.plate == car["plate"])).status == WatchStatus.REMOVED
    assert client.get("/api/v1/citizen/reports", headers=car["h"]).json()[0]["status"] == "resolved"
    assert client.post(car["url"] + "/found", headers=car["h"]).status_code == 409


def test_only_a_verified_owner_can_lock_or_report(client, town, car):
    other, _ = register_citizen(client)
    assert client.patch(car["url"], headers=other, json={"locked": True}).status_code == 404
    assert client.post(car["url"] + "/stolen", headers=other, json={}).status_code == 404
    r = client.post("/api/v1/citizen/vehicles", headers=other, data={"plate": "LKZ9999", "year": "2019"}, files={"document": jpeg_file()})
    url = f"/api/v1/citizen/vehicles/{r.json()['id']}"
    assert r.json()["verification"] == "pending"
    assert client.patch(url, headers=other, json={"locked": True}).status_code == 403
    assert client.post(url + "/stolen", headers=other, json={}).status_code == 403
