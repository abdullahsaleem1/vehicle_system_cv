"""FR-02/03/04/09/16/17/18: zones, cameras, detection ingest, rule engine, alerts, watchlist, Re-ID."""
from __future__ import annotations

from datetime import datetime, timedelta, timezone

import numpy as np
import pytest

from ivvsp.db import SessionLocal

from conftest import INGEST, box, jpeg_b64


def ingest(client, camera_id, plate=None, conf=0.9, when=None, **extra):
    body = {"camera_id": str(camera_id), "detected_at": (when or datetime.now(timezone.utc)).isoformat(),
            "plate": plate, "plate_confidence": conf if plate else None, "vehicle_confidence": 0.9,
            "vehicle_type": "car", "vehicle_type_confidence": 0.9, "color": "white", "color_confidence": 0.8,
            "snapshot_b64": jpeg_b64(), **extra}
    return client.post("/api/v1/ingest/detections", json=body, headers=INGEST)


# ------------------------------------------------------------------ FR-03 zones & cameras
def test_zone_crud_and_validation(client, h_super, h_zadmin_a):
    body = {"name": "Temp Zone", "city": "Lahore", "boundary": box(31.40, 74.20, 31.42, 74.22)}
    assert client.post("/api/v1/zones", json=body, headers=h_zadmin_a).status_code == 403
    r = client.post("/api/v1/zones", json=body, headers=h_super)
    assert r.status_code == 201
    zid = r.json()["id"]
    assert abs(r.json()["center_lat"] - 31.41) < 1e-6
    assert client.post("/api/v1/zones", json=body, headers=h_super).status_code == 409
    bad = {"name": "Bad", "boundary": {"type": "Point", "coordinates": [74.3, 31.5]}}
    assert client.post("/api/v1/zones", json=bad, headers=h_super).status_code == 422
    r = client.patch(f"/api/v1/zones/{zid}", json={"alert_thresholds": {"min_plate_confidence": 0.6}}, headers=h_super)
    assert r.json()["alert_thresholds"]["min_plate_confidence"] == 0.6
    assert client.delete(f"/api/v1/zones/{zid}", headers=h_super).status_code == 200


def test_camera_register_and_heartbeat(client, world, h_super):
    r = client.post("/api/v1/cameras", headers=h_super, json={
        "name": "New Cam", "zone_id": str(world["z1"]), "stream_url": "does/not/exist.mp4", "lat": 31.51, "lng": 74.34})
    assert r.status_code == 201 and r.json()["health_status"] == "offline"
    cid = r.json()["id"]
    chk = client.post(f"/api/v1/cameras/{cid}/check", headers=h_super).json()
    assert chk["reachable"] is False
    assert client.post(f"/api/v1/cameras/{cid}/heartbeat", json={"status": "online"}).status_code == 401
    r = client.post(f"/api/v1/cameras/{cid}/heartbeat", json={"status": "online", "fps": 12.5}, headers=INGEST)
    assert r.status_code == 200
    cam = client.get(f"/api/v1/cameras/{cid}", headers=h_super).json()
    assert cam["health_status"] == "online" and cam["fps"] == 12.5 and cam["preview_port"] is None
    # a worker with a live preview reports its port; stopping the worker clears it
    client.post(f"/api/v1/cameras/{cid}/heartbeat", json={"status": "online", "preview_port": 8090}, headers=INGEST)
    assert client.get(f"/api/v1/cameras/{cid}", headers=h_super).json()["preview_port"] == 8090
    client.post(f"/api/v1/cameras/{cid}/heartbeat", json={"status": "offline"}, headers=INGEST)
    assert client.get(f"/api/v1/cameras/{cid}", headers=h_super).json()["preview_port"] is None


def test_worker_camera_list(client, world):
    assert client.get("/api/v1/ingest/cameras").status_code == 401
    cams = client.get("/api/v1/ingest/cameras", headers=INGEST).json()
    assert {c["name"] for c in cams} >= {"Cam A1", "Cam B1", "Cam Far"}
    edge = client.get("/api/v1/ingest/cameras", params={"edge": "true"}, headers=INGEST).json()
    assert [c["name"] for c in edge] == ["Cam Far"]


def test_zone_scoping_of_cameras(client, world, h_zadmin_a):
    cams = client.get("/api/v1/cameras", headers=h_zadmin_a).json()
    assert cams and all(c["zone_id"] == str(world["z1"]) for c in cams)
    assert client.get(f"/api/v1/cameras/{world['c2']}", headers=h_zadmin_a).status_code == 403


# ------------------------------------------------------------------ FR-16/17 ingest
def test_ingest_requires_machine_token(client, world):
    body = {"camera_id": str(world["c1"]), "detected_at": datetime.now(timezone.utc).isoformat()}
    assert client.post("/api/v1/ingest/detections", json=body).status_code == 401


def test_ingest_normalises_plate_and_stores_attributes(client, world, h_super):
    r = ingest(client, world["c1"], plate="lea-1856")
    assert r.status_code == 201
    d = r.json()
    assert d["plate"] == "LEA1856" and d["plate_display"] == "LEA-1856"
    assert d["vehicle_type"] == "car" and d["color"] == "white"
    assert d["snapshot_url"].startswith("/media/detections/")
    found = client.get("/api/v1/detections", params={"plate": "LEA1856"}, headers=h_super).json()
    assert found["total"] >= 1


def test_ingest_rejects_non_jpeg(client, world):
    r = ingest(client, world["c1"], plate="LEA1856", snapshot_b64="aGVsbG8=")
    assert r.status_code == 422


def test_live_websocket_receives_detection(client, world, h_super):
    token = h_super["Authorization"].split()[1]
    with client.websocket_connect(f"/ws?token={token}") as ws:
        assert ws.receive_json()["event"] == "hello"
        ingest(client, world["c1"], plate="LED4321")
        for _ in range(10):
            msg = ws.receive_json()
            if msg["event"] == "detection.created":
                assert msg["data"]["plate"] == "LED4321"
                break
        else:
            raise AssertionError("no detection.created event")


def test_websocket_rejects_bad_token(client):
    import pytest
    from starlette.websockets import WebSocketDisconnect
    with pytest.raises(WebSocketDisconnect):
        with client.websocket_connect("/ws?token=bad") as ws:
            ws.receive_json()


# ------------------------------------------------------------------ FR-09 watchlist -> FR-04 alert
def test_watchlist_hit_raises_high_alert(client, world, h_super, h_zadmin_a):
    r = client.post("/api/v1/watchlist", json={"plate": "LEX-777", "reason": "stolen"}, headers=h_zadmin_a)
    assert r.status_code == 201
    assert client.post("/api/v1/watchlist", json={"plate": "LEX777", "reason": "wanted"},
                       headers=h_zadmin_a).status_code == 409
    d = ingest(client, world["c1"], plate="LEX777").json()
    assert d["watchlist_hit"] is True
    alerts = client.get("/api/v1/alerts", params={"plate": "LEX777", "alert_type": "watchlist_hit"},
                        headers=h_super).json()["items"]
    assert len(alerts) == 1 and alerts[0]["severity"] == "high" and alerts[0]["status"] == "new"
    assert alerts[0]["camera_id"] == str(world["c1"])            # where it happened, for the dashboard
    assert alerts[0]["camera_name"] and alerts[0]["vehicle_type"] == "car"
    # throttled: a second sighting within 5 minutes does not create a duplicate alert
    ingest(client, world["c1"], plate="LEX777")
    assert client.get("/api/v1/alerts", params={"plate": "LEX777", "alert_type": "watchlist_hit"},
                      headers=h_super).json()["total"] == 1


def test_low_confidence_plate_does_not_trigger(client, world, h_super, h_zadmin_a):
    client.post("/api/v1/watchlist", json={"plate": "LEY888", "reason": "wanted"}, headers=h_zadmin_a)
    d = ingest(client, world["c1"], plate="LEY888", conf=0.2).json()
    assert d["watchlist_hit"] is False


def test_invalid_plate_format_rejected(client, h_zadmin_a):
    assert client.post("/api/v1/watchlist", json={"plate": "12-ABC", "reason": "wanted"},
                       headers=h_zadmin_a).status_code == 422


def test_watchlist_remove_stops_alerts(client, world, h_super, h_zadmin_a):
    wid = client.post("/api/v1/watchlist", json={"plate": "LEZ999", "reason": "suspect"}, headers=h_zadmin_a).json()["id"]
    assert client.delete(f"/api/v1/watchlist/{wid}", headers=h_zadmin_a).json()["status"] == "removed"
    assert ingest(client, world["c1"], plate="LEZ999").json()["watchlist_hit"] is False


def test_expired_watchlist_entry_ignored(client, world, h_zadmin_a):
    from datetime import date
    r = client.post("/api/v1/watchlist", json={"plate": "LEQ123", "reason": "suspect",
                                               "expiry_date": (date.today() - timedelta(days=1)).isoformat()},
                    headers=h_zadmin_a)
    assert r.status_code == 422


# ------------------------------------------------------------------ clone detection (G-02)
def test_clone_detection_implausible_travel(client, world, h_super):
    t0 = datetime.now(timezone.utc) - timedelta(minutes=10)
    ingest(client, world["c1"], plate="LEK5050", when=t0)                     # Lahore
    ingest(client, world["c3"], plate="LEK5050", when=t0 + timedelta(minutes=5))  # Islamabad, 5 min later
    clones = client.get("/api/v1/alerts", params={"plate": "LEK5050", "alert_type": "clone"},
                        headers=h_super).json()["items"]
    assert len(clones) == 1
    det = clones[0]["details"]
    assert det["distance_km"] > 200 and det["implied_speed_kmh"] > 120


def test_no_clone_for_plausible_travel(client, world, h_super):
    t0 = datetime.now(timezone.utc) - timedelta(minutes=50)
    ingest(client, world["c1"], plate="LEM6060", when=t0)
    ingest(client, world["c2"], plate="LEM6060", when=t0 + timedelta(minutes=30))   # ~8 km in 30 min
    assert client.get("/api/v1/alerts", params={"plate": "LEM6060", "alert_type": "clone"},
                      headers=h_super).json()["total"] == 0


# ------------------------------------------------------------------ FR-04 alert lifecycle
def test_alert_lifecycle_and_zone_scope(client, world, h_super, h_zadmin_a, h_zadmin_b):
    client.post("/api/v1/watchlist", json={"plate": "LEW1212", "reason": "stolen"}, headers=h_super)
    ingest(client, world["c1"], plate="LEW1212")
    a = client.get("/api/v1/alerts", params={"plate": "LEW1212"}, headers=h_super).json()["items"][0]
    # zone B admin cannot see or act on a zone A alert
    assert client.get(f"/api/v1/alerts/{a['id']}", headers=h_zadmin_b).status_code == 403
    r = client.post(f"/api/v1/alerts/{a['id']}/actions", json={"action": "acknowledge"}, headers=h_zadmin_a)
    assert r.json()["status"] == "acknowledged"
    r = client.post(f"/api/v1/alerts/{a['id']}/actions", json={"action": "escalate", "note": "armed"},
                    headers=h_zadmin_a)
    assert r.json()["status"] == "escalated"
    r = client.post(f"/api/v1/alerts/{a['id']}/actions", json={"action": "dismiss"}, headers=h_zadmin_a)
    assert r.json()["status"] == "closed" and r.json()["resolved_at"]
    assert client.post(f"/api/v1/alerts/{a['id']}/actions", json={"action": "escalate"},
                       headers=h_zadmin_a).status_code == 409
    counts = client.get("/api/v1/alerts/counts", headers=h_zadmin_a).json()
    assert set(counts) >= {"high", "medium", "low", "total"}


def test_anomaly_ingest_creates_alert(client, world, h_super):
    r = client.post("/api/v1/ingest/anomalies", headers=INGEST, json={
        "camera_id": str(world["c2"]), "event_type": "wrong_way", "occurred_at": datetime.now(timezone.utc).isoformat(),
        "severity": "high", "track_id": 7, "confidence": 0.8})
    assert r.status_code == 201
    a = client.get(f"/api/v1/alerts/{r.json()['alert_id']}", headers=h_super).json()
    assert a["alert_type"] == "anomaly" and "Wrong-way" in a["title"]


# ------------------------------------------------------------------ FR-18 Re-ID
def test_reid_similarity_search(client, world, h_super):
    rng = np.random.default_rng(0)
    base = rng.normal(size=128)
    near = base + rng.normal(scale=0.05, size=128)
    far = rng.normal(size=128)
    q = ingest(client, world["c1"], plate=None, embedding=base.tolist(), track_id=1).json()
    m = ingest(client, world["c2"], plate=None, embedding=near.tolist(), track_id=2).json()
    ingest(client, world["c2"], plate=None, embedding=far.tolist(), track_id=3)
    res = client.get(f"/api/v1/detections/{q['id']}/similar", params={"threshold": 0.8}, headers=h_super).json()
    assert res and res[0]["detection"]["id"] == m["id"] and res[0]["similarity"] > 0.95
    assert all(x["similarity"] >= 0.8 for x in res)


def test_vehicle_path(client, world, h_super):
    t0 = datetime.now(timezone.utc) - timedelta(minutes=40)
    ingest(client, world["c1"], plate="LEP4444", when=t0)
    ingest(client, world["c2"], plate="LEP4444", when=t0 + timedelta(minutes=25))
    path = client.get("/api/v1/vehicles/LEP-4444/path", headers=h_super).json()
    assert [p["camera_name"] for p in path] == ["Cam A1", "Cam B1"]


def test_events_from_another_process_reach_websocket(client, h_super):
    """NFR-16: an event published by a different API process (via PostgreSQL NOTIFY)
    reaches clients connected to this process."""
    import json
    import time

    from sqlalchemy import text

    from ivvsp.db import engine
    from ivvsp.realtime import CHANNEL, hub

    for _ in range(50):                       # listener thread connects at startup
        if hub.bus_connected:
            break
        time.sleep(0.1)
    assert hub.bus_connected
    token = h_super["Authorization"].split()[1]
    with client.websocket_connect(f"/ws?token={token}") as ws:
        assert ws.receive_json()["event"] == "hello"
        msg = json.dumps({"event": "alert.created", "zone_id": None, "data": {"title": "from worker 2"},
                          "ts": "2026-12-16T00:00:00Z"})
        with engine.begin() as conn:          # a separate connection = "another process"
            conn.execute(text("SELECT pg_notify(:c, :p)"),
                         {"c": CHANNEL, "p": json.dumps({"m": msg, "z": None, "u": None})})
        got = ws.receive_json()
        assert got["event"] == "alert.created" and got["data"]["title"] == "from worker 2"


def test_check_stream_url_before_registering(client, h_super, h_zadmin_a):
    body = {"stream_url": "does/not/exist.mp4"}
    assert client.post("/api/v1/cameras/check-url", json=body, headers=h_zadmin_a).status_code == 403
    r = client.post("/api/v1/cameras/check-url", json=body, headers=h_super)
    assert r.status_code == 200 and r.json()["reachable"] is False


def test_first_admin_only_once(client, world):
    from scripts.create_admin import create

    with SessionLocal() as db, pytest.raises(SystemExit, match="super admin already"):
        create(db, "second@example.com", "Second", "Str0ngPass1")
