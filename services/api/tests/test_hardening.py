"""Device keys, live-view links, file access by zone, unconfirmed reports, repeat alerts and zone settings."""
from __future__ import annotations

import sys
import uuid
from datetime import datetime, timedelta, timezone
from pathlib import Path

import pytest
from conftest import INGEST, TINY_JPEG, jpeg_b64, jpeg_file, login, register_citizen

from ivvsp.config import Settings, get_settings
from ivvsp.db import SessionLocal
from ivvsp.models import Alert, AlertType, Camera, Zone

API = "/api/v1"


def ingest(client, camera_id, plate, at=None, headers=INGEST, **extra):
    body = {"camera_id": str(camera_id), "plate": plate, "plate_confidence": 0.9, "vehicle_confidence": 0.9,
            "detected_at": (at or datetime.now(timezone.utc)).isoformat(), "client_event_id": uuid.uuid4().hex, **extra}
    return client.post(f"{API}/ingest/detections", json=body, headers=headers)


def alerts(client, h, plate, kind):
    return client.get(f"{API}/alerts", params={"plate": plate, "alert_type": kind}, headers=h).json()["items"]


# ------------------------------------------------------------------ device keys
@pytest.fixture
def device(client, world, h_super):
    r = client.post(f"{API}/cameras/{world['c1']}/device-keys", json={"label": "Gate box"}, headers=h_super)
    assert r.status_code == 201
    return r.json()


def test_device_key_works_for_its_camera_only(client, world, h_super, device):
    h = {"X-Ingest-Token": device["key"]}
    assert ingest(client, world["c1"], "KEY1001", headers=h).status_code == 201
    assert ingest(client, world["c2"], "KEY1001", headers=h).status_code == 403
    assert client.post(f"{API}/cameras/{world['c2']}/heartbeat", json={}, headers=h).status_code == 403
    now = datetime.now(timezone.utc).isoformat()
    r = client.post(f"{API}/ingest/anomalies", headers=h, json={
        "camera_id": str(world["c2"]), "event_type": "wrong_way", "severity": "high", "occurred_at": now})
    assert r.status_code == 403
    r = client.post(f"{API}/edge/sync", headers=h, json={"camera_id": str(world["c2"]), "events": [
        {"camera_id": str(world["c2"]), "vehicle_confidence": 0.9, "detected_at": now, "client_event_id": "x-1"}]})
    assert r.status_code == 403
    assert [c["id"] for c in client.get(f"{API}/ingest/cameras", headers=h).json()] == [str(world["c1"])]


def test_device_key_is_hidden_and_revocable(client, world, h_super, h_zadmin_a, device):
    url = f"{API}/cameras/{world['c1']}/device-keys"
    assert client.get(url, headers=h_zadmin_a).status_code == 403
    assert device["key"] not in client.get(url, headers=h_super).text
    assert client.delete(f"{url}/{device['id']}", headers=h_super).json()["revoked_at"]
    assert ingest(client, world["c1"], "KEY1002", headers={"X-Ingest-Token": device["key"]}).status_code == 401


def test_shared_token_refused_in_production(client, world, monkeypatch):
    assert Settings(_env_file=None, environment="production").shared_ingest_allowed is False
    assert Settings(_env_file=None, environment="development").shared_ingest_allowed is True
    monkeypatch.setattr(get_settings(), "allow_shared_ingest_token", False)
    assert ingest(client, world["c1"], "KEY1003").status_code == 401


def test_disabled_camera_is_refused(client, world, h_super):
    cid = client.post(f"{API}/cameras", headers=h_super, json={
        "name": "Off Cam", "zone_id": str(world["z1"]), "stream_url": "rtsp://x/9", "lat": 31.51, "lng": 74.34,
        "enabled": False}).json()["id"]
    assert ingest(client, cid, "KEY1004").status_code == 403


# ------------------------------------------------------------------ live view
def test_preview_link_is_signed_and_zone_scoped(client, world, h_super, h_zadmin_a, h_zadmin_b, h_citizen):
    url = f"{API}/cameras/{world['c1']}/preview"
    client.post(f"{API}/cameras/{world['c1']}/heartbeat", json={"status": "offline"}, headers=INGEST)
    assert client.get(url, headers=h_zadmin_a).status_code == 404
    key = "k" * 43
    client.post(f"{API}/cameras/{world['c1']}/heartbeat", headers=INGEST,
                json={"status": "online", "preview_port": 8090, "preview_key": key})
    link = client.get(url, headers=h_zadmin_a).json()
    assert link["port"] == 8090
    assert client.get(url, headers=h_zadmin_b).status_code == 403
    assert client.get(url, headers=h_citizen).status_code == 403
    assert client.get(url).status_code == 401
    assert key not in client.get(f"{API}/cameras", headers=h_super).text
    # the worker accepts exactly what the API signs
    vision = str(Path(__file__).resolve().parents[2] / "vision")
    sys.path.insert(0, vision)
    try:
        worker = pytest.importorskip("ivvsp_vision.worker")
    finally:
        sys.path.remove(vision)
    query = link["path"].split("?", 1)[1]
    assert worker.preview_allowed(key, query)
    assert not worker.preview_allowed("other-key", query)
    assert not worker.preview_allowed(key, query, now=4e9)


# ------------------------------------------------------------------ files
def test_snapshot_only_for_its_zone(client, world, h_super, h_zadmin_a, h_zadmin_b, h_officer_a):
    d = ingest(client, world["c1"], "MED1001", snapshot_b64=jpeg_b64(), plate_crop_b64=jpeg_b64()).json()
    for url in (d["snapshot_url"], d["plate_crop_url"]):
        assert client.get(url, headers=h_zadmin_a).content == TINY_JPEG
        assert client.get(url, headers=h_officer_a).status_code == 200
        assert client.get(url, headers=h_super).status_code == 200
        assert client.get(url, headers=h_zadmin_b).status_code == 404


def test_anomaly_snapshot_only_for_its_zone(client, world, h_zadmin_a, h_zadmin_b):
    aid = client.post(f"{API}/ingest/anomalies", headers=INGEST, json={
        "camera_id": str(world["c1"]), "event_type": "wrong_way", "severity": "high",
        "occurred_at": datetime.now(timezone.utc).isoformat(), "snapshot_b64": jpeg_b64()}).json()["alert_id"]
    url = client.get(f"{API}/alerts/{aid}", headers=h_zadmin_a).json()["snapshot_url"]
    assert client.get(url, headers=h_zadmin_a).status_code == 200
    assert client.get(url, headers=h_zadmin_b).status_code == 404


def test_report_file_follows_the_case(client, world, h_super, h_zadmin_a, h_zadmin_b, h_citizen):
    r = client.post(f"{API}/citizen/reports", headers=h_citizen, files=[("files", jpeg_file())], data={
        "report_type": "suspicious_vehicle", "description": "Parked for days", "lat": "31.51", "lng": "74.34"}).json()
    url = r["media"][0]["url"]
    assert client.get(url, headers=h_citizen).status_code == 200
    assert client.get(url, headers=h_zadmin_a).status_code == 200
    assert client.get(url, headers=h_zadmin_b).status_code == 404
    # zone B may open it once it is linked to one of its cases; an officer only when the case is theirs
    case = client.post(f"{API}/cases", headers=h_super, json={
        "title": "Shared case", "case_type": "other", "description": "Across two zones", "priority": "low",
        "zone_id": str(world["z2"]), "report_ids": [r["id"]]})
    assert case.status_code == 201, case.text
    assert client.get(url, headers=h_zadmin_b).status_code == 200
    officer = login(client, "officer_b@test.example.com")
    assert client.get(url, headers=officer).status_code == 404
    client.post(f"{API}/cases/{case.json()['id']}/assign", headers=h_super,
                json={"officer_id": str(world["users"]["officer_b"])})
    assert client.get(url, headers=officer).status_code == 200


# ------------------------------------------------------------------ unconfirmed reports
def test_unconfirmed_stolen_report_raises_only_a_low_alert(client, world, h_super):
    h, _ = register_citizen(client)
    r = client.post(f"{API}/citizen/reports", headers=h, files=[("files", jpeg_file())], data={
        "report_type": "stolen_plate", "description": "Plate stolen", "plate": "PEN1001"})
    assert ingest(client, world["c1"], "PEN1001").json()["watchlist_hit"] is False
    assert alerts(client, h_super, "PEN1001", "watchlist_hit") == []
    low = alerts(client, h_super, "PEN1001", "suspicious_report")
    assert len(low) == 1 and low[0]["severity"] == "low" and low[0]["details"]["unconfirmed"]
    client.post(f"{API}/review/reports/{r.json()['id']}", headers=h_super,
                json={"status": "resolved", "confirm_watchlist": True})
    assert ingest(client, world["c1"], "PEN1001").json()["watchlist_hit"] is True


# ------------------------------------------------------------------ repeat alerts
def test_repeat_sightings_stay_one_alert(client, world, h_super, h_zadmin_a):
    client.post(f"{API}/watchlist", json={"plate": "REP1001", "reason": "wanted"}, headers=h_super)
    start = datetime.now(timezone.utc) - timedelta(hours=3)

    def told():
        items = client.get(f"{API}/notifications", params={"limit": 200}, headers=h_zadmin_a).json()
        items = items["items"] if isinstance(items, dict) else items
        return len([n for n in items if "REP" in n["title"] and "1001" in n["title"]])

    for minutes in (0, 10, 20):
        ingest(client, world["c1"], "REP1001", at=start + timedelta(minutes=minutes))
    a = alerts(client, h_super, "REP1001", "watchlist_hit")
    assert len(a) == 1 and a[0]["details"]["sightings"] == 3 and told() == 1
    ingest(client, world["c1"], "REP1001", at=start + timedelta(hours=2))       # back after a long gap: told again
    # an older sighting delivered late counts, but does not move the last-seen time back
    ingest(client, world["c1"], "REP1001", at=start + timedelta(minutes=5))
    a = alerts(client, h_super, "REP1001", "watchlist_hit")
    assert len(a) == 1 and a[0]["details"]["sightings"] == 5 and told() == 2
    assert datetime.fromisoformat(a[0]["details"]["last_seen_at"]) == start + timedelta(hours=2)
    # once closed, the next sighting is a new alert
    client.post(f"{API}/alerts/{a[0]['id']}/actions", json={"action": "close"}, headers=h_super)
    ingest(client, world["c1"], "REP1001")
    assert len(alerts(client, h_super, "REP1001", "watchlist_hit")) == 2


# ------------------------------------------------------------------ zone settings
@pytest.fixture(scope="module")
def road(world):
    """Two cameras 1.11 km apart in a zone with a 40 km/h limit and a 10-minute clone window."""
    with SessionLocal() as db:
        z = Zone(name="Speed Zone", boundary={"type": "Polygon", "coordinates": []}, center_lat=31.40, center_lng=74.20,
                 alert_thresholds={"min_plate_confidence": 0.4, "speed_limit_kmh": 40, "clone_window_min": 10})
        db.add(z)
        db.flush()
        a = Camera(name="Gate 1", zone_id=z.id, stream_url="rtsp://x/s1", lat=31.400, lng=74.200)
        b = Camera(name="Gate 2", zone_id=z.id, stream_url="rtsp://x/s2", lat=31.410, lng=74.200)
        db.add_all([a, b])
        db.commit()
        return a.id, b.id


@pytest.mark.parametrize("plate,seconds,speeding", [
    ("SPD1001", 60, True),        # 67 km/h
    ("SPD1002", 95, False),       # 42 km/h: over the limit, but within the 10% tolerance
    ("SPD1003", 200, False),      # 20 km/h
])
def test_average_speed_alert(client, h_super, road, plate, seconds, speeding):
    now = datetime.now(timezone.utc)
    ingest(client, road[0], plate, at=now - timedelta(seconds=seconds))
    ingest(client, road[1], plate, at=now)
    found = alerts(client, h_super, plate, "speed")
    assert bool(found) is speeding
    if speeding:
        assert found[0]["severity"] == "medium" and found[0]["details"]["limit_kmh"] == 40
        assert found[0]["details"]["speed_kmh"] == pytest.approx(66.7, abs=0.5)
    assert alerts(client, h_super, plate, "clone") == []


def test_no_speed_alert_without_a_limit(client, world, h_super):
    now = datetime.now(timezone.utc)
    ingest(client, world["c1"], "SPD2001", at=now - timedelta(minutes=5))      # about 7 km: 87 km/h, no limit set
    ingest(client, world["c2"], "SPD2001", at=now)
    assert alerts(client, h_super, "SPD2001", "speed") == []


def test_zone_clone_window_is_used(client, world, h_super, road):
    now = datetime.now(timezone.utc)
    for plate, minutes in (("CLN1001", 5), ("CLN1002", 15)):                   # Islamabad to Lahore
        ingest(client, world["c3"], plate, at=now - timedelta(minutes=minutes))
        ingest(client, road[0], plate, at=now)
    assert len(alerts(client, h_super, "CLN1001", "clone")) == 1
    assert alerts(client, h_super, "CLN1002", "clone") == []                   # outside this zone's 10 minutes


def test_every_alert_type_can_be_stored():
    with SessionLocal() as db:
        for t in AlertType:
            db.add(Alert(alert_type=t, severity="low", title=t.value, details={}))
        db.flush()
        db.rollback()
