"""Escalation, plate mismatch, plate correction, reasoned searches, phone notifications and webhooks."""
from __future__ import annotations

import json
import uuid
from datetime import datetime, timedelta, timezone

import pytest
import requests
from conftest import INGEST, PASSWORD, box, login, register_citizen
from sqlalchemy import select

from ivvsp import crypto, outbox
from ivvsp.config import get_settings
from ivvsp.db import SessionLocal
from ivvsp.jobs import escalate_unacknowledged
from ivvsp.models import (Alert, AlertStatus, Detection, GateEvent, Notification, OutboundMessage, RegistryVehicle, User,
                          Visit, WatchlistEntry, WatchReason, Webhook)

NOW = datetime.now(timezone.utc)
_n = iter(range(100, 999))


def plate() -> str:
    return f"RGP{next(_n)}"


def see(client, cam, p, at=None, **kw):
    body = {"camera_id": str(cam), "plate": p, "plate_confidence": 0.95, "vehicle_confidence": 0.9,
            "detected_at": (at or datetime.now(timezone.utc)).isoformat(), **kw}
    r = client.post("/api/v1/ingest/detections", json=body, headers=INGEST)
    assert r.status_code == 201, r.text
    return r.json()


def alerts(p, kind=None):
    with SessionLocal() as db:
        return [a for a in db.scalars(select(Alert).where(Alert.plate == p).order_by(Alert.created_at)) if kind in (None, a.alert_type.value)]


def watch(p):
    with SessionLocal() as db:
        db.add(WatchlistEntry(plate=p, reason=WatchReason.STOLEN))
        db.commit()


def register(p, body="Sedan", color="White"):
    with SessionLocal() as db:
        db.add(RegistryVehicle(plate=p, make="Toyota", model="Corolla", color=color, year=2020, body_type=body,
                               province="Punjab", owner_name_enc=crypto.encrypt("x"), owner_cnic_enc=crypto.encrypt("y"),
                               owner_cnic_index="z", registered_on=NOW.date()))
        db.commit()


@pytest.fixture(scope="module")
def town(client, world, h_super):
    soc = client.post("/api/v1/societies", headers=h_super, json={"name": "Gap Town", "city": "Lahore", "night_from_hour": 0, "night_to_hour": 0}).json()["id"]
    zone = client.post("/api/v1/zones", headers=h_super, json={
        "name": "Gap Zone", "boundary": box(31.2, 74.0, 31.21, 74.01), "society_id": soc}).json()["id"]
    out = {"soc": soc, "zone": zone}
    for g in ("g1", "g2"):
        gate = client.post("/api/v1/gates", headers=h_super, json={"name": f"Gap {g}", "zone_id": zone}).json()["id"]
        for way in ("entry", "exit"):
            r = client.post("/api/v1/cameras", headers=h_super, json={
                "name": f"Gap {g} {way}", "zone_id": zone, "stream_url": "rtsp://x/1", "lat": 31.205, "lng": 74.005,
                "gate_id": gate, "gate_direction": way})
            assert r.status_code == 201, r.text
            out[f"{g}_{way}"] = r.json()["id"]
    for role, extra in (("society_admin", {"society_id": soc}), ("operator", {"zone_id": zone}), ("officer", {"zone_id": zone})):
        r = client.post("/api/v1/users", headers=h_super, json={
            "name": f"Gap {role}", "email": f"{role}@gap.example.com", "password": PASSWORD, "role": role, **extra})
        assert r.status_code == 201, r.text
        out["id_" + role] = uuid.UUID(r.json()["id"])
        out[role] = login(client, f"{role}@gap.example.com")
    return out


# ------------------------------------------------------------------ escalation
def age(p, minutes):
    with SessionLocal() as db:
        for a in db.scalars(select(Alert).where(Alert.plate == p)):
            a.created_at = datetime.now(timezone.utc) - timedelta(minutes=minutes)
        db.commit()


def told(user_id, kind="alert_escalated"):
    with SessionLocal() as db:
        return db.scalars(select(Notification).where(Notification.user_id == user_id, Notification.kind == kind)
                          .order_by(Notification.created_at)).all()


def test_only_late_unacknowledged_alerts_escalate(client, world, town):
    late, fresh, handled = plate(), plate(), plate()
    for p in (late, fresh, handled):
        watch(p)
        see(client, town["g1_entry"], p)
    age(late, 31), age(handled, 31), age(fresh, 29)
    [a] = alerts(handled, "watchlist_hit")
    client.post(f"/api/v1/alerts/{a.id}/actions", json={"action": "acknowledge"}, headers=town["operator"])
    with SessionLocal() as db:
        # other tests' alerts are fresh
        escalate_unacknowledged(db, 30)
    assert [alerts(p, "watchlist_hit")[0].status.value for p in (late, fresh, handled)] == ["escalated", "new", "acknowledged"]
    assert "nobody acknowledged it within 30 minutes" in alerts(late, "watchlist_hit")[0].admin_action
    # senior staff only: the society's admin and the owner, not the operator, who had already been told
    assert len(told(town["id_society_admin"])) == 1 and told(world["users"]["super"]) and not told(town["id_operator"])
    with SessionLocal() as db:
        assert escalate_unacknowledged(db, 30) == 0                                   # once


def test_many_late_alerts_make_one_message(client, town):
    before = len(told(town["id_society_admin"]))
    ps = [plate() for _ in range(4)]
    for p in ps:
        watch(p)
        see(client, town["g1_entry"], p)
        age(p, 45)
    with SessionLocal() as db:
        assert escalate_unacknowledged(db, 30) >= 4
    new = told(town["id_society_admin"])[before:]
    assert len(new) == 1 and "alerts were escalated" in new[0].title


def test_manual_escalation_tells_senior_staff(client, town):
    p = plate()
    watch(p)
    see(client, town["g1_entry"], p)
    before = len(told(town["id_society_admin"]))
    [a] = alerts(p, "watchlist_hit")
    r = client.post(f"/api/v1/alerts/{a.id}/actions", json={"action": "escalate", "note": "armed"}, headers=town["operator"])
    assert r.json()["status"] == "escalated" and r.json()["admin_action"] == "escalate by Gap operator: armed"
    assert len(told(town["id_society_admin"])) == before + 1


# ------------------------------------------------------------------ plate mismatch
@pytest.mark.parametrize("record,seen,differs", [
    (("Sedan", "White"), {"vehicle_type": "motorcycle", "vehicle_type_confidence": 0.9}, ["type"]),
    (("Motorcycle", "Red"), {"vehicle_type": "car", "vehicle_type_confidence": 0.9, "color": "blue", "color_confidence": 0.9}, ["type", "colour"]),
    (("Sedan", "White"), {"vehicle_type": "car", "vehicle_type_confidence": 0.9, "color": "red", "color_confidence": 0.9}, ["colour"]),
    (("Sedan", "White"), {"vehicle_type": "car", "make": "Suzuki", "model": "Mehran", "model_confidence": 0.95}, ["make"]),
    (("Sedan", "White"), {"vehicle_type": "car", "make": "Suzuki", "model": "Mehran", "model_confidence": 0.85}, None),
    (("Sedan", "White"), {"vehicle_type": "car", "vehicle_type_confidence": 0.9, "color": "silver", "color_confidence": 0.9}, None),
    (("Sedan", "White"), {"vehicle_type": "truck", "vehicle_type_confidence": 0.9}, None),
    (("Sedan", "White"), {"vehicle_type": "car", "color": "red", "color_confidence": 0.5}, None),
    (("Sedan", "White"), {"vehicle_type": "motorcycle", "vehicle_type_confidence": 0.5}, None),
    (("Sedan", "White"), {"vehicle_type": "motorcycle", "vehicle_type_confidence": 0.9, "plate_confidence": 0.6}, None),
])
def test_mismatch_alert(client, world, town, record, seen, differs):
    p = plate()
    register(p, *record)
    see(client, town["g1_entry"], p, **seen)
    got = alerts(p, "plate_mismatch")
    if differs is None:
        assert got == []
    else:
        assert got[0].details["differs"] == differs
        assert got[0].severity.value == ("medium" if {"type", "make"} & set(differs) else "low")


def test_unknown_plate_is_no_mismatch(client, world, town):
    p = plate()
    see(client, town["g1_entry"], p, vehicle_type="motorcycle", vehicle_type_confidence=0.9)
    assert alerts(p, "plate_mismatch") == []


# ------------------------------------------------------------------ correction
def correct(client, det, p, headers):
    return client.post(f"/api/v1/detections/{det['id']}/plate", json={"plate": p}, headers=headers)


def visits(p):
    with SessionLocal() as db:
        return [v.status.value for v in db.scalars(select(Visit).where(Visit.plate == p).order_by(Visit.created_at))]


def test_correction_moves_alerts_and_gate_log(client, town):
    wrong, right = plate(), plate()
    watch(wrong), watch(right)
    see(client, town["g1_entry"], right, NOW - timedelta(hours=3))
    det = see(client, town["g2_exit"], wrong, NOW - timedelta(minutes=30))
    assert visits(right) == ["inside"] and visits(wrong) == ["entry_not_seen"]
    r = correct(client, det, right.lower(), town["operator"])
    assert r.status_code == 200, r.text
    d = r.json()
    assert d["plate"] == right and d["plate_as_read"] == wrong and d["watchlist_hit"] and d["corrected_at"]
    assert visits(right) == ["left"] and visits(wrong) == []
    [old] = alerts(wrong, "watchlist_hit")
    assert old.status == AlertStatus.CLOSED and "misread" in old.admin_action
    assert alerts(right, "watchlist_hit")[0].details["sightings"] == 2
    log = client.get("/api/v1/audit-logs?action=detection.plate_corrected", headers=town["society_admin"]).json()["items"]
    assert log[0]["details"]["from"] == wrong and log[0]["details"]["to"] == right


def test_correction_keeps_an_alert_with_other_sightings(client, world, town):
    p, right = plate(), plate()
    watch(p)
    first = see(client, town["g1_entry"], p, NOW - timedelta(minutes=50))
    see(client, town["g1_exit"], p, NOW - timedelta(minutes=20))
    assert correct(client, first, right, town["operator"]).status_code == 200
    [a] = alerts(p, "watchlist_hit")
    assert a.status == AlertStatus.NEW and a.details["sightings"] == 1
    assert visits(right) == ["inside"] and visits(p) == ["entry_not_seen"]


def test_correcting_an_exit_reopens_the_visit(client, town):
    p, right = plate(), plate()
    see(client, town["g1_entry"], p, NOW - timedelta(minutes=50))
    out = see(client, town["g1_exit"], p, NOW - timedelta(minutes=20))
    assert visits(p) == ["left"]
    correct(client, out, right, town["operator"])
    assert visits(p) == ["inside"] and visits(right) == ["entry_not_seen"]


def test_correction_of_an_unread_or_unsure_plate(client, world, town):
    p = plate()
    watch(p)
    det = see(client, town["g1_entry"], None, plate_confidence=None)
    assert correct(client, det, p, town["operator"]).json()["plate_as_read"] is None
    assert visits(p) == ["inside"] and len(alerts(p, "watchlist_hit")) == 1          # a person's reading is trusted


def test_correction_rules(client, world, town, h_officer_a, h_zadmin_a):
    det = see(client, town["g1_entry"], p := plate())
    assert correct(client, det, p, town["operator"]).status_code == 409
    assert correct(client, det, "???", town["operator"]).status_code == 422
    assert correct(client, det, plate(), town["officer"]).status_code == 403         # no permission
    assert correct(client, det, plate(), h_zadmin_a).status_code == 403              # another zone
    assert correct(client, {"id": uuid.uuid4()}, plate(), town["operator"]).status_code == 404


# ------------------------------------------------------------------ searches
def test_operator_must_say_why(client, town):
    p = plate()
    see(client, town["g1_entry"], p)
    for url in (f"/api/v1/vehicles/{p}/path", f"/api/v1/detections?plate={p}"):
        assert client.get(url, headers=town["operator"]).status_code == 422
        assert client.get(url, headers=town["operator"], params={"reason": "  a "} if "?" not in url else None).status_code == 422
        r = client.get(url + ("&" if "?" in url else "?") + "reason=Lost child in this car", headers=town["operator"])
        assert r.status_code == 200, r.text
        assert client.get(url, headers=town["officer"]).status_code == 200            # recorded, but no reason needed
    assert client.get("/api/v1/detections", headers=town["operator"]).status_code == 200
    log = client.get("/api/v1/audit-logs?action=vehicle.searched&page_size=200", headers=town["society_admin"]).json()["items"]
    mine = [x["details"]["reason"] for x in log if x["resource_id"] == p]
    assert sorted(mine, key=str) == ["Lost child in this car"] * 2 + [None] * 2


# ------------------------------------------------------------------ outbox
class Answer:
    def __init__(self, status, body=None):
        self.status_code, self._body = status, body

    def json(self):
        return self._body


@pytest.fixture()
def wire(monkeypatch):
    """Records what would be sent; ``wire.answer`` decides what comes back."""
    class Wire:
        calls: list = []
        answer = staticmethod(lambda url, kw: Answer(200, {"data": [{"status": "ok", "id": "t"} for _ in kw.get("json", [])]}))
    w = Wire()
    w.calls = []

    def post(url, **kw):
        w.calls.append((url, kw))
        return w.answer(url, kw)
    monkeypatch.setattr(outbox, "_post", post)
    with SessionLocal() as db:
        for m in db.scalars(select(OutboundMessage)):
            db.delete(m)
        db.commit()
    return w


def send(later_s=0):
    with SessionLocal() as db:
        if later_s:
            for m in db.scalars(select(OutboundMessage).where(OutboundMessage.status == "pending")):
                m.next_attempt_at = datetime.now(timezone.utc)
            db.commit()
        n = outbox.deliver_due(db)
        return n


def queued():
    with SessionLocal() as db:
        return db.scalars(select(OutboundMessage).order_by(OutboundMessage.created_at)).all()


TOKEN = "ExponentPushToken[abc-123]"


def test_push_reaches_the_owners_phone(client, world, wire):
    h1, id1 = register_citizen(client)
    h2, id2 = register_citizen(client)
    assert client.put("/api/v1/auth/push-token", json={"push_token": "nonsense"}, headers=h1).status_code == 422
    for h in (h1, h2):                                     # one phone, two accounts: the last one signed in keeps it
        assert client.put("/api/v1/auth/push-token", json={"push_token": TOKEN}, headers=h).status_code == 200
    from ivvsp.logic import notify
    with SessionLocal() as db:
        notify(db, {uuid.UUID(id1), uuid.UUID(id2), world["users"]["super"]}, kind="vehicle_sighting", title="Seen", body="At the gate")
        db.rollback()
        assert queued() == []                              # nothing leaves for a change that did not happen
        notify(db, {uuid.UUID(id1), uuid.UUID(id2), world["users"]["super"]}, kind="vehicle_sighting", title="Seen", body="At the gate")
        db.commit()
    assert send() == 1 and send() == 0
    [(url, kw)] = wire.calls
    assert url == "https://exp.host/--/api/v2/push/send" and [m["to"] for m in kw["json"]] == [TOKEN]
    # the phone removed the app: Expo says so in the receipt, 15 minutes later
    with SessionLocal() as db:
        db.get(OutboundMessage, queued()[0].id).sent_at = datetime.now(timezone.utc) - timedelta(minutes=16)
        db.commit()
        wire.answer = lambda url, kw: Answer(200, {"data": {"t": {"status": "error", "details": {"error": "DeviceNotRegistered"}}}})
        outbox.check_receipts(db)
    assert queued()[0].last_error == "DeviceNotRegistered"
    with SessionLocal() as db:
        assert db.get(User, uuid.UUID(id2)).push_token is None


def test_push_stops_after_sign_out(client, world, wire):
    h, uid = register_citizen(client)
    client.put("/api/v1/auth/push-token", json={"push_token": TOKEN}, headers=h)
    client.post("/api/v1/auth/logout", json={}, headers=h)
    with SessionLocal() as db:
        assert db.get(User, uuid.UUID(uid)).push_token is None


@pytest.fixture()
def hook(client, world, h_super, town, wire, monkeypatch):
    monkeypatch.setattr(outbox.socket, "getaddrinfo", lambda *a, **k: [(0, 0, 0, "", ("93.184.216.34", 443))])
    r = client.post("/api/v1/webhooks", headers=h_super, json={
        "name": "Portal", "url": "https://portal.example.com/in", "events": ["alert.created", "gate.passage", "complaint.created"],
        "society_id": town["soc"]})
    assert r.status_code == 201, r.text
    yield r.json()
    client.delete(f"/api/v1/webhooks/{r.json()['id']}", headers=h_super)


def test_webhook_is_signed_and_scoped(client, world, town, hook, wire):
    p = plate()
    watch(p)
    see(client, world["c1"], p, NOW - timedelta(days=1))   # another zone, outside this society
    assert queued() == []
    see(client, town["g1_entry"], p)
    assert sorted(m.event for m in queued()) == ["alert.created", "gate.passage"] and send() == 2
    for url, kw in wire.calls:
        h, body = kw["headers"], json.loads(kw["data"])
        assert url == "https://portal.example.com/in" and h["X-IVVSP-Delivery"] == body["id"]
        assert h["X-IVVSP-Signature"] == outbox.signature(hook["secret"], h["X-IVVSP-Timestamp"], kw["data"])
        assert body["data"]["plate"] == p and "snapshot" not in kw["data"].decode()
    assert {m.status for m in queued()} == {"sent"}


def test_webhook_retries_then_gives_up(client, town, hook, wire, h_super):
    wire.answer = lambda url, kw: Answer(503)
    see(client, town["g1_entry"], plate())
    assert send() == 1 and send() == 0                     # not again straight away
    for _ in outbox.RETRY_AFTER_S:
        assert send(later_s=1) == 1
    [m] = queued()
    assert (m.status, m.attempts, m.last_error) == ("failed", 6, "HTTP 503") and send(later_s=1) == 0

    def down(url, kw):
        raise requests.ConnectionError("x")
    wire.answer = down
    client.post(f"/api/v1/webhooks/{hook['id']}/test", headers=h_super)
    send()
    row = client.get(f"/api/v1/webhooks/{hook['id']}/deliveries", headers=h_super).json()[0]
    assert row["event"] == "test" and row["last_error"] == "ConnectionError" and row["status"] == "pending"


def test_complaint_webhook_has_no_citizen_details(client, world, h_super, town, wire, hook):
    headers, _ = register_citizen(client)
    r = client.post("/api/v1/citizen/complaints", headers=headers, data={
        "category": "road_hazard", "description": "Pothole", "lat": 31.205, "lng": 74.005})
    assert r.status_code == 201, r.text
    [m] = [m for m in queued() if m.kind == "webhook"]
    assert m.payload["data"]["reference"] == r.json()["reference"] and "Test Citizen" not in json.dumps(m.payload)


@pytest.mark.parametrize("url,address", [
    ("http://portal.example.com", "93.184.216.34"), ("https://intranet.example.com", "10.0.0.5"),
    ("https://meta.example.com", "169.254.169.254"), ("https://me.example.com", "127.0.0.1"), ("https://six.example.com", "::1"),
    ("ftp://x.example.com", "93.184.216.34"), ("https://a:b@x.example.com", "93.184.216.34")])
def test_webhook_cannot_reach_inside(client, h_super, monkeypatch, url, address):
    monkeypatch.setattr(outbox.socket, "getaddrinfo", lambda *a, **k: [(0, 0, 0, "", (address, 443))])
    r = client.post("/api/v1/webhooks", headers=h_super, json={"name": "Bad", "url": url, "events": ["alert.created"]})
    assert r.status_code == 422


def test_private_webhooks_can_be_allowed(monkeypatch):
    monkeypatch.setattr(get_settings(), "webhook_allow_private", True)
    assert outbox.url_problem("http://127.0.0.1:9000/barrier") is None


def test_only_the_owner_manages_webhooks(client, town, hook, h_super):
    assert client.get("/api/v1/webhooks", headers=town["society_admin"]).status_code == 403
    assert client.get("/api/v1/webhooks", headers=h_super).json()[-1]["name"] == "Portal"
    assert "secret" not in client.get("/api/v1/webhooks", headers=h_super).text
    bad = client.patch(f"/api/v1/webhooks/{hook['id']}", headers=h_super, json={"events": ["nope"]})
    assert bad.status_code == 422
    with SessionLocal() as db:
        assert hook["secret"] not in db.get(Webhook, uuid.UUID(hook["id"])).secret_enc


def test_vehicle_summary(client, world, town):
    p = plate()
    register(p, "Motorcycle", "Red")
    watch(p)
    see(client, town["g1_entry"], p, NOW - timedelta(hours=2), vehicle_type="motorcycle")
    see(client, town["g2_exit"], p, NOW - timedelta(hours=1))
    see(client, world["c2"], p, NOW - timedelta(days=2))                                # outside the officer's zone
    r = client.get(f"/api/v1/vehicles/{p}", headers=town["officer"])
    d = r.json()
    assert d["registry"]["body_type"] == "Motorcycle" and d["registry_is_demo"] and d["watchlist_reason"] == "stolen"
    assert [s["camera_name"] for s in d["sightings"]] == ["Gap g1 entry", "Gap g2 exit"] and "owner" not in r.text
    assert client.get(f"/api/v1/vehicles/{p}", headers=town["operator"]).status_code == 422
    assert client.get(f"/api/v1/vehicles/{plate()}", headers=town["officer"]).json()["registry"] is None


def test_voice_scoring_ignores_urdu_spelling_variants():
    from eval_voice import wer, words
    assert words("\u06af\u0627\u0691\u0650\u06cc \u06a9\u06be\u0691\u06cc \u06c1\u06d2\u06d4") == words("\u06af\u0627\u0691\u064a \u0643\u06be\u0691\u064a \u06c1\u06d2")
    assert wer(words("a b c"), words("a c")) == (1, 3)
