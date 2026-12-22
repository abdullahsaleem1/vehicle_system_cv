"""Societies with several gates: the gate log, visits, visitor passes, residents and staff roles."""
from __future__ import annotations

import uuid
from datetime import datetime, timedelta, timezone

import pytest
from conftest import INGEST, PASSWORD, box, jpeg_b64, login, register_citizen
from sqlalchemy import select

from ivvsp.db import SessionLocal
from ivvsp.gates import _is_night, close_overdue
from ivvsp.models import (CitizenVehicle, Gate, Notification, Society, VehicleVerification, Visit, VisitorPass)
from ivvsp.realtime import Client, Hub

NOW = datetime.now(timezone.utc)
N = iter(range(1000, 9999))


def plate() -> str:
    return f"GTE{next(N)}"


@pytest.fixture(scope="module")
def town(client, world, h_super):
    """One society: zone North with gates 1 and 2, zone South with gate 3. A second society with one gate."""
    def post(path, body, code=201):
        r = client.post(f"/api/v1{path}", json=body, headers=h_super)
        assert r.status_code == code, r.text
        return r.json()["id"]

    t = {"soc": post("/societies", {"name": "Demo Town", "city": "Lahore", "night_from_hour": 0, "night_to_hour": 0}),
         "other": post("/societies", {"name": "Other Town", "night_from_hour": 0, "night_to_hour": 0})}
    for key, soc, lat in (("north", "soc", 31.40), ("south", "soc", 31.41), ("away", "other", 31.42)):
        t[key] = post("/zones", {"name": f"Zone {key}", "society_id": t[soc],
                                 "boundary": box(lat, 74.1, lat + 0.005, 74.11)})
    for key, zone in (("g1", "north"), ("g2", "north"), ("g3", "south"), ("gx", "away")):
        t[key] = post("/gates", {"name": f"Gate {key}", "zone_id": t[zone]})
        lat = {"north": 31.402, "south": 31.402, "away": 31.402}[zone]
        for d in ("entry", "exit", "both"):
            t[f"{key}_{d}"] = post("/cameras", {"name": f"{key} {d}", "zone_id": t[zone], "stream_url": "rtsp://u:pw@x/1",
                                                "lat": lat, "lng": 74.102, "gate_id": t[key], "gate_direction": d})
    t["inner"] = post("/cameras", {"name": "Inner road", "zone_id": t["north"], "stream_url": "rtsp://x/2",
                                   "lat": 31.402, "lng": 74.102})

    def staff(key, role, **place):
        email = f"{key}@town.example.com"
        r = client.post("/api/v1/users", headers=h_super, json={
            "name": key, "email": email, "password": PASSWORD, "role": role, **place})
        assert r.status_code == 201, r.text
        t[f"id_{key}"] = r.json()["id"]
        t[key] = login(client, email)

    staff("socadmin", "society_admin", society_id=t["soc"])
    staff("auditor", "auditor", society_id=t["soc"])
    staff("operator", "operator", zone_id=t["north"])
    staff("supervisor", "zone_admin", zone_id=t["north"])
    staff("wide", "zone_admin", zone_id=t["north"], zone_ids=[t["south"]])
    staff("guard1", "guard", gate_ids=[t["g1"]])
    staff("guard23", "guard", gate_ids=[t["g2"], t["g3"]])
    staff("awayadmin", "society_admin", society_id=t["other"])
    return t


def seen(client, camera, p, at, **extra):
    r = client.post("/api/v1/ingest/detections", headers=INGEST, json={
        "camera_id": camera, "plate": p, "plate_confidence": 0.95, "vehicle_confidence": 0.9, "vehicle_type": "car",
        "color": "white", "detected_at": at.isoformat(), **extra})
    assert r.status_code == 201, r.text
    return r.json()


def visits(p):
    with SessionLocal() as db:
        rows = db.scalars(select(Visit).where(Visit.plate == p).order_by(Visit.created_at)).all()
        names = dict(db.execute(select(Gate.id, Gate.name)).all())
        return [(v.status.value, names.get(v.entry_gate_id), names.get(v.exit_gate_id)) for v in rows]


# ------------------------------------------------------------------ visits
def test_in_by_one_gate_out_by_another_is_one_visit(client, town):
    p = plate()
    seen(client, town["g1_entry"], p, NOW - timedelta(minutes=50))
    assert visits(p) == [("inside", "Gate g1", None)]
    seen(client, town["g3_exit"], p, NOW - timedelta(minutes=5))
    assert visits(p) == [("left", "Gate g1", "Gate g3")]


def test_waiting_car_is_logged_once(client, town):
    p = plate()
    for s in (0, 20, 70):
        seen(client, town["g1_entry"], p, NOW - timedelta(minutes=30) + timedelta(seconds=s))
    r = client.get(f"/api/v1/gate-events?plate={p}", headers=town["socadmin"]).json()
    assert r["total"] == 1 and visits(p) == [("inside", "Gate g1", None)]


def test_missed_exit_and_missed_entry(client, town):
    p = plate()
    seen(client, town["g1_entry"], p, NOW - timedelta(hours=5))
    seen(client, town["g2_entry"], p, NOW - timedelta(hours=1))
    assert visits(p) == [("exit_not_seen", "Gate g1", None), ("inside", "Gate g2", None)]
    q = plate()
    seen(client, town["g2_exit"], q, NOW - timedelta(hours=1))
    assert visits(q) == [("entry_not_seen", None, "Gate g2")]


def test_two_way_camera_alternates(client, town):
    p = plate()
    for minutes in (60, 40, 20):
        seen(client, town["g2_both"], p, NOW - timedelta(minutes=minutes))
    assert visits(p) == [("left", "Gate g2", "Gate g2"), ("inside", "Gate g2", None)]


def test_late_readings_from_an_offline_gate_complete_the_visit(client, town):
    p = plate()
    seen(client, town["g3_exit"], p, NOW - timedelta(minutes=10))
    r = client.post("/api/v1/edge/sync", headers=INGEST, json={"camera_id": town["g1_entry"], "events": [{
        "camera_id": town["g1_entry"], "plate": p, "plate_confidence": 0.9, "vehicle_confidence": 0.9,
        "detected_at": (NOW - timedelta(hours=2)).isoformat(), "client_event_id": f"late-{p}"}]})
    assert r.json()["inserted"] == 1, r.text
    assert visits(p) == [("left", "Gate g1", "Gate g3")]
    # and the other way round: the exit arrives after a newer visit has begun
    q = plate()
    seen(client, town["g1_entry"], q, NOW - timedelta(hours=4))
    seen(client, town["g1_entry"], q, NOW - timedelta(hours=1))
    seen(client, town["g2_exit"], q, NOW - timedelta(hours=3))
    assert visits(q) == [("left", "Gate g1", "Gate g2"), ("inside", "Gate g1", None)]


def test_weak_plate_reading_and_closed_gate_are_not_logged(client, town, h_super):
    p = plate()
    seen(client, town["g1_entry"], p, NOW, plate_confidence=0.1)
    assert visits(p) == []
    client.patch(f"/api/v1/gates/{town['gx']}", json={"active": False}, headers=h_super)
    seen(client, town["gx_entry"], p, NOW)
    client.patch(f"/api/v1/gates/{town['gx']}", json={"active": True}, headers=h_super)
    assert visits(p) == []


def test_societies_do_not_share_visits(client, town):
    p = plate()
    seen(client, town["g1_entry"], p, NOW - timedelta(minutes=30))
    seen(client, town["gx_exit"], p, NOW - timedelta(minutes=10))
    assert visits(p) == [("inside", "Gate g1", None), ("entry_not_seen", None, "Gate gx")]
    r = client.get(f"/api/v1/visits?plate={p}", headers=town["awayadmin"]).json()
    assert [v["entry_gate"] for v in r["items"]] == [None]


# ------------------------------------------------------------------ passes, residents and unusual visits
def make_pass(client, headers, town, p, path="/passes", **kw):
    return client.post(f"/api/v1{path}", headers=headers, json={
        "society_id": town["soc"], "plate": p, "visitor_name": "Test Visitor", "unit": "House 1",
        "valid_from": (NOW - timedelta(hours=3)).isoformat(), "valid_until": (NOW + timedelta(hours=3)).isoformat(),
        **kw})


def alerts_for(client, headers, p):
    r = client.get(f"/api/v1/alerts?plate={p}&alert_type=unusual_visit", headers=headers)
    return [a["details"]["rule"] for a in r.json()["items"]]


def test_resident_pass_notifies_host_and_overstay_alerts(client, town):
    host, host_id = register_citizen(client)
    p = plate()
    assert make_pass(client, host, town, p, "/citizen/passes").status_code == 403           # not a resident yet
    r = client.post("/api/v1/citizen/memberships", headers=host, json={"society_id": town["soc"], "unit": "House 9"})
    assert r.status_code == 201, r.text
    mid = r.json()["id"]
    assert make_pass(client, host, town, p, "/citizen/passes").status_code == 403           # still waiting
    assert client.post(f"/api/v1/residents/{mid}?approve=true", headers=town["awayadmin"]).status_code == 403
    listed = client.get("/api/v1/residents", headers=town["socadmin"]).json()
    assert [(m["unit"], m["status"], m["society_name"]) for m in listed if m["id"] == mid] == [("House 9", "pending", "Demo Town")]
    assert all(m["id"] != mid for m in client.get("/api/v1/residents", headers=town["awayadmin"]).json())
    assert client.post(f"/api/v1/residents/{mid}?approve=true", headers=town["supervisor"]).status_code == 200
    r = make_pass(client, host, town, p, "/citizen/passes", unit="Somebody else's house")
    assert r.status_code == 201 and r.json()["unit"] == "House 9"
    seen(client, town["g1_entry"], p, NOW - timedelta(minutes=10))
    with SessionLocal() as db:
        kinds = db.scalars(select(Notification.kind).where(Notification.user_id == uuid.UUID(host_id))).all()
        assert "visitor_arrived" in kinds
        assert db.scalar(select(Visit).where(Visit.plate == p)).kind.value == "visitor"
        close_overdue(db)
    assert alerts_for(client, town["supervisor"], p) == []
    with SessionLocal() as db:
        close_overdue(db, NOW + timedelta(hours=4))
        close_overdue(db, NOW + timedelta(hours=5))
    assert alerts_for(client, town["supervisor"], p) == ["overstay"]


def test_pass_for_another_gate(client, town):
    p = plate()
    assert make_pass(client, town["supervisor"], town, p, gate_ids=[town["g2"]]).status_code == 201
    seen(client, town["g1_entry"], p, NOW - timedelta(minutes=5))
    assert alerts_for(client, town["supervisor"], p) == ["wrong_gate"]
    assert make_pass(client, town["supervisor"], town, p, gate_ids=[town["gx"]]).status_code == 422


def test_cancelled_and_expired_passes_do_not_count(client, town):
    p = plate()
    pid = make_pass(client, town["supervisor"], town, p).json()["id"]
    assert client.post(f"/api/v1/passes/{pid}/cancel", headers=town["supervisor"]).json()["status"] == "cancelled"
    seen(client, town["g1_entry"], p, NOW)
    with SessionLocal() as db:
        assert db.scalar(select(Visit).where(Visit.plate == p)).kind.value == "unknown"
    r = make_pass(client, town["supervisor"], town, p, valid_until=(NOW - timedelta(hours=1)).isoformat())
    assert r.status_code == 422


def test_exit_not_seen_after_the_limit_but_later_for_residents(client, town):
    citizen, uid = register_citizen(client)
    mid = client.post("/api/v1/citizen/memberships", headers=citizen,
                      json={"society_id": town["soc"], "unit": "House 3"}).json()["id"]
    client.post(f"/api/v1/residents/{mid}?approve=true", headers=town["socadmin"])
    mine, theirs = plate(), plate()
    with SessionLocal() as db:
        db.add(CitizenVehicle(owner_id=uuid.UUID(uid), plate=mine, make="a", model="b", color="c", year=2020,
                              verification=VehicleVerification.VERIFIED))
        db.commit()
    for p in (mine, theirs):
        seen(client, town["g1_entry"], p, NOW - timedelta(hours=30))
    with SessionLocal() as db:
        close_overdue(db)
    assert visits(mine) == [("inside", "Gate g1", None)]
    assert visits(theirs) == [("exit_not_seen", "Gate g1", None)]
    seen(client, town["g2_exit"], theirs, NOW - timedelta(minutes=5))       # seen after all
    assert visits(theirs) == [("left", "Gate g1", "Gate g2")]


def test_night_hours_wrap_past_midnight():
    s = Society(night_from_hour=23, night_to_hour=5)
    at = lambda h: datetime(2026, 12, 22, h, 30, tzinfo=timezone(timedelta(hours=5)))  # noqa: E731
    assert [_is_night(s, at(h)) for h in (22, 23, 2, 5)] == [False, True, True, False]
    s.night_from_hour = s.night_to_hour = 0
    assert not _is_night(s, at(0))


def test_late_night_and_circling_alerts(client, town):
    p = plate()
    hour = (NOW + timedelta(hours=5)).hour
    limits = {"night_from_hour": hour, "night_to_hour": (hour + 2) % 24}
    assert client.patch(f"/api/v1/societies/{town['soc']}", json=limits, headers=town["socadmin"]).status_code == 200
    seen(client, town["g1_entry"], p, NOW)
    client.patch(f"/api/v1/societies/{town['soc']}", json={"night_from_hour": 0, "night_to_hour": 0},
                 headers=town["socadmin"])
    assert alerts_for(client, town["supervisor"], p) == ["late_night"]
    q = plate()
    for minutes in (50, 49, 48, 47):                        # standing in view is not circling
        seen(client, town["inner"], q, NOW - timedelta(minutes=minutes))
    assert alerts_for(client, town["supervisor"], q) == []
    for minutes in (35, 20, 5):
        seen(client, town["inner"], q, NOW - timedelta(minutes=minutes))
    assert alerts_for(client, town["supervisor"], q) == ["circling"]


# ------------------------------------------------------------------ guards and other roles
def test_guard_sees_and_records_only_own_gates(client, town):
    p = plate()
    assert [g["id"] for g in client.get("/api/v1/gates", headers=town["guard1"]).json()] == [town["g1"]]
    body = {"plate": p, "direction": "entry", "note": "Plate covered in mud"}
    assert client.post(f"/api/v1/gates/{town['g2']}/passages", json=body, headers=town["guard1"]).status_code == 403
    r = client.post(f"/api/v1/gates/{town['g1']}/passages", json=body, headers=town["guard1"])
    assert r.status_code == 201 and r.json()["manual"] is True
    assert client.post(f"/api/v1/gates/{town['g1']}/passages", json=body, headers=town["guard1"]).status_code == 409
    assert client.post(f"/api/v1/gates/{town['g1']}/passages", json={"plate": p, "direction": "both"},
                       headers=town["guard1"]).status_code == 422
    assert client.get(f"/api/v1/gate-events?plate={p}", headers=town["guard1"]).json()["total"] == 1
    assert client.get(f"/api/v1/gate-events?plate={p}", headers=town["guard23"]).json()["total"] == 0
    # another gate's guard can still see that the car is inside, to let it out
    assert client.get(f"/api/v1/visits?plate={p}&status=inside", headers=town["guard23"]).json()["total"] == 1
    r = client.post(f"/api/v1/gates/{town['g3']}/passages", json={"plate": p, "direction": "exit"},
                    headers=town["guard23"])
    assert r.status_code == 201 and visits(p) == [("left", "Gate g1", "Gate g3")]
    for path in ("/detections", "/cameras", "/alerts", "/cases", "/watchlist", "/users", "/review/reports", "/audit-logs",
                 "/stats/overview", "/residents", "/vehicles/LEA1856/path"):
        assert client.get(f"/api/v1{path}", headers=town["guard1"]).status_code == 403, path


def test_guard_photo_access_follows_the_gate(client, town):
    url = seen(client, town["g1_entry"], plate(), NOW, snapshot_b64=jpeg_b64())["snapshot_url"]
    inner = seen(client, town["inner"], plate(), NOW, snapshot_b64=jpeg_b64())["snapshot_url"]
    assert client.get(url, headers=town["guard1"]).status_code == 200
    assert client.get(url, headers=town["guard23"]).status_code == 404
    assert client.get(inner, headers=town["guard1"]).status_code == 404
    assert client.get(inner, headers=town["operator"]).status_code == 200


def test_guard_passes_are_limited_to_own_gates(client, town):
    assert make_pass(client, town["guard1"], town, plate()).status_code == 403
    assert make_pass(client, town["guard1"], town, plate(), gate_ids=[town["g2"]]).status_code == 403
    assert make_pass(client, town["guard1"], town, plate(), gate_ids=[town["g1"]]).status_code == 201
    p = plate()
    pid = make_pass(client, town["supervisor"], town, p, gate_ids=[town["g2"]]).json()["id"]
    assert client.get(f"/api/v1/passes?plate={p}", headers=town["guard1"]).json()["total"] == 0
    assert client.get(f"/api/v1/passes?plate={p}", headers=town["guard23"]).json()["total"] == 1
    assert client.post(f"/api/v1/passes/{pid}/cancel", headers=town["guard23"]).status_code == 403


def test_zone_scope_of_new_roles(client, town, world):
    names = lambda h: {z["name"] for z in client.get("/api/v1/zones", headers=h).json()}  # noqa: E731
    assert names(town["socadmin"]) == names(town["wide"]) == names(town["auditor"]) == {"Zone north", "Zone south"}
    assert names(town["operator"]) == {"Zone north"}
    assert client.get(f"/api/v1/zones/{world['z1']}", headers=town["socadmin"]).status_code == 403
    assert client.get("/api/v1/audit-logs", headers=town["auditor"]).status_code == 200
    assert client.get("/api/v1/detections", headers=town["auditor"]).status_code == 403
    assert client.post("/api/v1/watchlist", headers=town["operator"],
                       json={"plate": plate(), "reason": "stolen"}).status_code == 403
    r = client.post("/api/v1/cases", headers=town["socadmin"], json={
        "title": "Outside", "case_type": "other", "description": "Other society", "priority": "low",
        "zone_id": str(world["z1"])})
    assert r.status_code == 403


def test_camera_passwords_are_hidden_from_operators(client, town):
    path = f"/api/v1/cameras/{town['g1_entry']}"
    assert client.get(path, headers=town["operator"]).json()["stream_url"] == "rtsp://x/1"
    assert client.get(path, headers=town["socadmin"]).json()["stream_url"] == "rtsp://u:pw@x/1"


def test_society_admin_manages_only_own_society(client, town, world, h_super):
    h = town["socadmin"]
    def add(role, **kw):
        return client.post("/api/v1/users", headers=h, json={
            "name": "New", "email": f"n{next(N)}@town.example.com", "password": PASSWORD, "role": role, **kw})
    r = add("guard", gate_ids=[town["g1"], town["g3"]])
    assert r.status_code == 201 and len(r.json()["gate_ids"]) == 2 and r.json()["society_id"] == town["soc"]
    uid = r.json()["id"]
    assert add("guard").status_code == 422
    assert add("guard", gate_ids=[town["gx"]]).status_code == 403
    assert add("operator", zone_id=str(world["z1"])).status_code == 403
    assert add("society_admin", society_id=town["soc"]).status_code == 403
    assert add("super_admin").status_code == 403
    # raising an account above their own is refused too
    assert client.patch(f"/api/v1/users/{uid}", headers=h, json={"role": "super_admin"}).status_code == 403
    for victim in (world["users"]["super"], world["users"]["officer_a"], town["id_awayadmin"], town["id_socadmin"]):
        r = client.post(f"/api/v1/users/{victim}/reset-password", headers=h, json={"password": "Hacked1234"})
        assert r.status_code == 403
    assert client.post("/api/v1/societies", headers=h, json={"name": "Mine too"}).status_code == 403
    assert client.post("/api/v1/gates", headers=h, json={"name": "X gate", "zone_id": town["away"]}).status_code == 403
    assert client.get(f"/api/v1/cameras/{town['gx_entry']}/device-keys", headers=h).status_code == 403
    assert client.patch(f"/api/v1/zones/{town['north']}", headers=h, json={"society_id": town["other"]}).status_code == 403
    r = client.patch(f"/api/v1/users/{uid}", headers=h, json={"role": "operator", "zone_id": town["south"]})
    assert r.status_code == 200 and r.json()["gate_ids"] is None and r.json()["zone_ids"] == [town["south"]]


def test_gate_camera_rules(client, town, h_super):
    path = f"/api/v1/cameras/{town['inner']}"
    assert client.patch(path, json={"gate_id": town["g1"]}, headers=h_super).status_code == 422
    assert client.patch(path, json={"gate_id": town["g3"], "gate_direction": "entry"}, headers=h_super).status_code == 422
    r = client.patch(path, json={"gate_id": town["g1"], "gate_direction": "entry"}, headers=h_super)
    assert r.status_code == 200
    r = client.patch(path, json={"gate_id": None}, headers=h_super)
    assert r.json()["gate_id"] is None and r.json()["gate_direction"] is None


def test_permissions_can_be_edited_and_are_enforced(client, town, h_super):
    path = "/api/v1/gate-events"
    roles = client.get("/api/v1/roles", headers=h_super).json()
    auditor = next(r for r in roles["roles"] if r["role"] == "auditor")
    def save(role, perms, h=h_super):
        return client.put("/api/v1/roles", headers=h, json={"role": role, "permissions": perms})
    assert client.get(path, headers=town["auditor"]).status_code == 200
    assert save("auditor", ["audit.view"], town["socadmin"]).status_code == 403
    assert save("auditor", ["audit.view"]).status_code == 200
    assert client.get(path, headers=town["auditor"]).status_code == 403           # at once, without signing in again
    assert save("auditor", auditor["defaults"]).status_code == 200
    assert client.get(path, headers=town["auditor"]).status_code == 200
    assert save("guard", ["no.such"]).status_code == 422
    assert save("society_admin", ["roles.manage"]).status_code == 422
    # the platform owner cannot lock themselves out
    owner = next(r for r in roles["roles"] if r["role"] == "super_admin")
    assert save("super_admin", []).status_code == 200
    assert client.get("/api/v1/detections", headers=h_super).status_code == 403
    assert save("super_admin", owner["defaults"]).status_code == 200
    assert client.get("/api/v1/detections", headers=h_super).status_code == 200


def test_live_events_follow_permission_zone_and_gate():
    import json
    msg = lambda event, **data: json.dumps({"event": event, "data": data})  # noqa: E731
    guard = Client(ws=None, user_id=uuid.uuid4(), role="guard", permissions=frozenset({"gatelog.view"}),
                   zone_ids=frozenset({"z"}), gate_ids=frozenset({"g1"}))
    assert Hub._wants(guard, msg("gate.passage", gate_id="g1"), "z", None)
    assert not Hub._wants(guard, msg("gate.passage", gate_id="g2"), "z", None)
    assert not Hub._wants(guard, msg("detection.created"), "z", None)
    assert not Hub._wants(guard, msg("alert.created"), "z", None)
    op = Client(ws=None, user_id=uuid.uuid4(), role="operator", permissions=frozenset({"live.view"}),
                zone_ids=frozenset({"z"}))
    assert Hub._wants(op, msg("detection.created"), "z", None) and not Hub._wants(op, msg("detection.created"), "y", None)


def test_old_visits_and_passes_are_purged(client, town, h_super):
    old, recent = plate(), plate()
    for p, days in ((old, 100), (recent, 10)):
        seen(client, town["g1_entry"], p, NOW - timedelta(days=days))
        seen(client, town["g1_exit"], p, NOW - timedelta(days=days) + timedelta(hours=1))
    with SessionLocal() as db:
        db.add(VisitorPass(reference="PASS-OLD", society_id=uuid.UUID(town["soc"]), plate=old, visitor_name="x",
                           unit="y", created_by=uuid.UUID(town["id_guard1"]), valid_from=NOW - timedelta(days=101),
                           valid_until=NOW - timedelta(days=100)))
        db.commit()
    assert client.post("/api/v1/settings/privacy/purge", headers=h_super).json()["visits_deleted"] >= 1
    assert visits(old) == [] and visits(recent) == [("left", "Gate g1", "Gate g1")]
    with SessionLocal() as db:
        assert db.scalar(select(VisitorPass).where(VisitorPass.reference == "PASS-OLD")) is None


def test_staff_of_a_zone_that_joins_a_society_later(client, town, h_super):
    zone = client.post("/api/v1/zones", headers=h_super, json={"name": "Zone late", "boundary": box(31.45, 74.1, 31.455, 74.11)}).json()["id"]
    r = client.post("/api/v1/users", headers=h_super, json={
        "name": "Early", "email": "early@town.example.com", "password": PASSWORD, "role": "officer", "zone_id": zone})
    assert r.status_code == 201, r.text

    def seen():
        return "early@town.example.com" in [u["email"] for u in client.get(
            "/api/v1/users?page_size=200", headers=town["socadmin"]).json()["items"]]
    assert not seen()
    assert client.patch(f"/api/v1/zones/{zone}", headers=h_super, json={"society_id": town["soc"]}).status_code == 200
    assert seen()
