"""Incident search: the vehicles near a place and time, and why each one is worth a look."""
from __future__ import annotations

from datetime import datetime, timedelta, timezone

import numpy as np
import pytest
from conftest import INGEST, box, login
from sqlalchemy import select

from ivvsp.db import SessionLocal
from ivvsp.jobs import run_purge
from ivvsp.models import AuditLog, Camera, CaseLink, Detection, Incident, Role, User, Zone
from ivvsp.security import hash_password

AT = datetime.now(timezone.utc).replace(microsecond=0) - timedelta(hours=5)
RNG = np.random.default_rng(7)


def look() -> list[float]:
    v = RNG.normal(size=64)
    return (v / np.linalg.norm(v)).tolist()


def nearly(v: list[float]) -> list[float]:
    w = np.asarray(v) + RNG.normal(size=64) * 0.03
    return (w / np.linalg.norm(w)).tolist()


@pytest.fixture(scope="module")
def street(client, world):
    """A town without gates: two street cameras 300 m apart, and one 3 km away."""
    with SessionLocal() as db:
        z = Zone(name="Open Town", city="Lahore", boundary=box(31.40, 74.20, 31.45, 74.25), center_lat=31.425, center_lng=74.225,
                 alert_thresholds={"min_plate_confidence": 0.4})
        db.add(z)
        db.flush()
        cams = [Camera(name=n, zone_id=z.id, stream_url="rtsp://x/i", lat=lat, lng=74.22) for n, lat in
                (("Street 1", 31.4200), ("Street 2", 31.4227), ("Park Road", 31.4470))]
        db.add_all(cams)
        for name, role in (("op", Role.OPERATOR), ("boss", Role.ZONE_ADMIN)):
            db.add(User(name=f"open {name}", email=f"open_{name}@test.example.com", password_hash=hash_password("Passw0rd!test"),
                        role=role, zone_id=z.id, is_verified=True))
        db.commit()
        ids = {"zone": z.id, **{f"c{n + 1}": c.id for n, c in enumerate(cams)}}
    return {**ids, "op": login(client, "open_op@test.example.com"), "boss": login(client, "open_boss@test.example.com")}


def see(client, camera, at, plate=None, **more):
    body = {"camera_id": str(camera), "plate": plate, "plate_confidence": 0.95 if plate else None, "vehicle_confidence": 0.9,
            "vehicle_type": "car", "detected_at": at.isoformat(), **more}
    if "embedding" in more:
        body["embedding_version"] = "t1"
    r = client.post("/api/v1/ingest/detections", json=body, headers=INGEST)
    assert r.status_code == 201, r.text
    return r.json()["id"]


def record(client, headers, at=AT, code=201, **more):
    r = client.post("/api/v1/incidents", headers=headers, json={
        "kind": "robbery", "occurred_at": at.isoformat(), "lat": 31.4201, "lng": 74.2201, "address": "House 5, Street 1",
        "description": "Four men robbed a house", **more})
    assert r.status_code == code, r.text
    return r.json()


def vehicles(client, headers, incident, **params):
    r = client.get(f"/api/v1/incidents/{incident['id']}/vehicles", params=params, headers=headers)
    assert r.status_code == 200, r.text
    return r.json()


def by_plate(found):
    return {v["plate"]: v for v in found["vehicles"]}


def codes(v):
    return {r["code"] for r in v["reasons"]}


def test_only_the_place_and_time_count(client, street):
    see(client, street["c1"], AT, "INA100")
    see(client, street["c2"], AT + timedelta(minutes=4), "INA100")
    see(client, street["c3"], AT, "INA101")                              # 3 km away
    see(client, street["c1"], AT - timedelta(hours=2), "INA102")         # too early
    i = record(client, street["op"])
    assert i["zone_id"] == str(street["zone"])
    found = vehicles(client, street["op"], i)
    assert set(by_plate(found)) == {"INA100"}
    v = by_plate(found)["INA100"]
    assert v["times_seen"] == 2 and v["level"] == "low" and v["closest_m"] < 50
    assert v["last_seen"]["camera_name"] == "Street 2"
    assert [c["name"] for c in found["cameras"]] == ["Street 1", "Street 2"]
    wide = vehicles(client, street["op"], i, radius_m=5000, minutes_before=180)
    assert set(by_plate(wide)) == {"INA100", "INA101", "INA102"}


def test_no_camera_near_names_the_nearest(client, street):
    i = record(client, street["op"], lat=31.4340, lng=74.2201)
    found = vehicles(client, street["op"], i, radius_m=300)
    assert found["cameras"] == [] and found["vehicles"] == []
    assert found["nearest_camera"]["name"] in ("Street 2", "Park Road") and found["nearest_camera"]["distance_m"] > 1000


def test_same_car_with_another_plate_near_two_incidents(client, street):
    """The DHA case: one car, a new false plate at each robbery."""
    car, first, second = look(), AT - timedelta(days=6), AT - timedelta(days=3)
    civic = {"make": "Honda", "model": "Civic", "model_confidence": 0.95, "color": "white", "color_confidence": 0.9}
    see(client, street["c3"], first, "INB201", embedding=car, **civic)
    see(client, street["c1"], second, "INB202", embedding=nearly(car), **civic)
    see(client, street["c1"], second, "INB300", embedding=look(), **civic)      # another white Civic
    one = record(client, street["boss"], first, lat=31.4470)
    two = record(client, street["boss"], second)
    found = vehicles(client, street["boss"], two)
    top = found["vehicles"][0]
    assert top["plate"] == "INB202" and top["level"] == "medium" and "repeat_other_plate" in codes(top)
    text = next(r["text"] for r in top["reasons"] if r["code"] == "repeat_other_plate")
    assert one["reference"] in text and "INB-201" in text
    assert "repeat_other_plate" not in codes(by_plate(found)["INB300"])


def test_a_different_colour_is_not_the_same_car(client, street):
    car, at = look(), AT - timedelta(days=9)
    see(client, street["c3"], at - timedelta(days=1), "INC1", embedding=car, color="red")
    see(client, street["c1"], at, "INC2", embedding=nearly(car), color="white")
    record(client, street["boss"], at - timedelta(days=1), lat=31.4470)
    v = by_plate(vehicles(client, street["boss"], record(client, street["boss"], at)))["INC2"]
    assert not codes(v) & {"repeat_other_plate", "repeat_look"}


def test_someone_who_is_always_here_is_not_suspicious(client, street):
    at = AT - timedelta(days=12)
    for day in range(1, 11):
        see(client, street["c1"], at - timedelta(days=day), "IND400")
    for when in (at, at - timedelta(days=1)):
        see(client, street["c1"], when, "IND400")
        see(client, street["c1"], when, "IND401")
    record(client, street["boss"], at - timedelta(days=1))
    found = by_plate(vehicles(client, street["boss"], record(client, street["boss"], at)))
    assert found["IND400"]["often_here"] and found["IND400"]["level"] == "low"
    assert not found["IND401"]["often_here"] and found["IND401"]["level"] == "medium"


def test_watchlist_mismatch_and_description(client, street, h_super):
    at = AT - timedelta(days=25)
    r = client.post("/api/v1/watchlist", json={"plate": "INE500", "reason": "stolen"}, headers=h_super)
    assert r.status_code == 201, r.text
    see(client, street["c1"], at, "INE500", color="black")
    see(client, street["c1"], at, "INE501", color="red", make="Suzuki", model="Mehran", body_type="hatchback")
    see(client, street["c1"], at, "INE502", color="blue")
    see(client, street["c1"], at, "LEB2000", vehicle_type="motorcycle", vehicle_type_confidence=0.95)   # a red Alto's plate
    found = by_plate(vehicles(client, street["boss"], record(client, street["boss"], at), looks="red mehran qwerty"))
    assert found["INE500"]["level"] == "high" and "watchlist" in codes(found["INE500"])
    assert "description" in codes(found["INE501"]) and "description" not in codes(found["INE502"])
    assert "plate_mismatch" in codes(found["LEB2000"])
    assert list(found)[0] == "INE500"


def test_unread_plates_are_grouped_by_look(client, street):
    car, at = look(), AT - timedelta(days=27)
    see(client, street["c1"], at, embedding=car, color="grey")
    see(client, street["c2"], at + timedelta(minutes=2), embedding=nearly(car), color="silver")
    see(client, street["c2"], at + timedelta(minutes=3), embedding=look(), color="grey")
    found = vehicles(client, street["boss"], record(client, street["boss"], at))
    assert sorted(v["times_seen"] for v in found["vehicles"]) == [1, 2]
    assert all("no_plate" in codes(v) for v in found["vehicles"])


def test_case_from_an_incident(client, street):
    d = see(client, street["c1"], AT - timedelta(days=22), "INF600")
    i = record(client, street["boss"], AT - timedelta(days=22))
    assert client.post(f"/api/v1/incidents/{i['id']}/case", json={"detection_ids": [d]}, headers=street["op"]).status_code == 403
    bad = client.post(f"/api/v1/incidents/{i['id']}/case", headers=street["boss"],
                      json={"detection_ids": ["00000000-0000-0000-0000-000000000001"]})
    assert bad.status_code == 404
    case = client.post(f"/api/v1/incidents/{i['id']}/case", json={"detection_ids": [d]}, headers=street["boss"])
    assert case.status_code == 201, case.text
    again = client.post(f"/api/v1/incidents/{i['id']}/case", json={"detection_ids": [d]}, headers=street["boss"]).json()
    assert again["id"] == case.json()["id"]
    with SessionLocal() as db:
        assert [str(x) for x in db.scalars(select(CaseLink.target_id).where(CaseLink.case_id == case.json()["id"]))] == [d]
    assert client.get(f"/api/v1/incidents/{i['id']}", headers=street["boss"]).json()["case_number"] == case.json()["case_number"]


def test_zones_and_roles(client, street, h_zadmin_a, h_citizen):
    i = record(client, street["op"])
    assert client.get(f"/api/v1/incidents/{i['id']}/vehicles", headers=h_zadmin_a).status_code == 403
    assert i["id"] not in {x["id"] for x in client.get("/api/v1/incidents", headers=h_zadmin_a).json()["items"]}
    record(client, h_zadmin_a, code=403)
    assert client.get("/api/v1/incidents", headers=h_citizen).status_code == 403


def test_input_and_correction(client, street):
    record(client, street["op"], datetime.now(timezone.utc) + timedelta(hours=1), code=422)
    record(client, street["op"], description="abc", code=422)
    i = record(client, street["op"])
    r = client.patch(f"/api/v1/incidents/{i['id']}", json={"kind": "theft"}, headers=street["op"])
    assert r.status_code == 200 and r.json()["kind"] == "theft" and r.json()["description"] == i["description"]
    assert client.patch(f"/api/v1/incidents/{i['id']}", json={"lat": 31.51, "lng": 74.34}, headers=street["op"]).status_code == 403


def test_searches_are_audited_and_old_incidents_deleted(client, street):
    i = record(client, street["op"])
    vehicles(client, street["op"], i)
    with SessionLocal() as db:
        assert db.scalar(select(AuditLog.id).where(AuditLog.action == "incident.searched", AuditLog.resource_id == i["id"]))
        db.get(Incident, __import__("uuid").UUID(i["id"])).created_at = datetime.now(timezone.utc) - timedelta(days=800)
        db.commit()
        run_purge(db)
        assert db.scalar(select(Incident.id).where(Incident.id == i["id"])) is None
        assert db.scalar(select(Detection.id).limit(1))
