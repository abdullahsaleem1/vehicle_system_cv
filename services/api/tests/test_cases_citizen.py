"""FR-05/06 cases & evidence; FR-10..15 citizen features and the admin review queue."""
from __future__ import annotations

import io

from conftest import INGEST, PASSWORD, jpeg_file, register_citizen
from test_operations import ingest


# ------------------------------------------------------------------ FR-05 / FR-06
def _make_alert(client, world, h_super, plate):
    client.post("/api/v1/watchlist", json={"plate": plate, "reason": "stolen"}, headers=h_super)
    ingest(client, world["c1"], plate=plate)
    return client.get("/api/v1/alerts", params={"plate": plate}, headers=h_super).json()["items"][0]


def test_case_full_lifecycle(client, world, h_super, h_zadmin_a, h_officer_a):
    alert = _make_alert(client, world, h_super, "LEC3030")
    r = client.post("/api/v1/cases", headers=h_zadmin_a, json={
        "title": "Stolen Corolla sighting", "case_type": "vehicle_theft", "description": "Watchlist hit at Liberty",
        "priority": "high", "alert_ids": [alert["id"]]})
    assert r.status_code == 201
    case = r.json()
    assert case["status"] == "open" and case["case_number"].startswith("CASE-")
    assert client.get(f"/api/v1/alerts/{alert['id']}", headers=h_super).json()["case_id"] == case["id"]

    # officer cannot see an unassigned case
    assert client.get(f"/api/v1/cases/{case['id']}", headers=h_officer_a).status_code == 403
    r = client.post(f"/api/v1/cases/{case['id']}/assign", json={"officer_id": str(world["users"]["officer_a"])},
                    headers=h_zadmin_a)
    assert r.json()["assigned_to"] == str(world["users"]["officer_a"])
    # cross-zone officer cannot be assigned
    assert client.post(f"/api/v1/cases/{case['id']}/assign", json={"officer_id": str(world["users"]["officer_b"])},
                       headers=h_super).status_code == 422

    s = lambda st, h, **kw: client.post(f"/api/v1/cases/{case['id']}/status", json={"status": st, **kw}, headers=h)  # noqa: E731
    assert s("under_review", h_officer_a).status_code == 409          # must go through in_progress
    assert s("in_progress", h_officer_a).json()["status"] == "in_progress"
    assert client.post(f"/api/v1/cases/{case['id']}/notes", json={"body": "Checked CCTV"},
                       headers=h_officer_a).status_code == 201
    r = client.post(f"/api/v1/cases/{case['id']}/evidence", headers=h_officer_a,
                    files={"file": jpeg_file("scene.jpg")}, data={"description": "Scene photo"})
    assert r.status_code == 201 and len(r.json()["sha256"]) == 64
    assert client.post(f"/api/v1/cases/{case['id']}/evidence", headers=h_officer_a,
                       files={"file": ("x.exe", io.BytesIO(b"MZ"), "application/octet-stream")}).status_code == 415
    assert s("under_review", h_officer_a).json()["status"] == "under_review"
    assert s("closed", h_officer_a, resolution_notes="Recovered").status_code == 403   # senior approval needed
    assert s("closed", h_zadmin_a).status_code == 422                                   # notes required
    r = s("closed", h_zadmin_a, resolution_notes="Vehicle recovered and returned to owner")
    assert r.json()["status"] == "closed" and r.json()["summary"]["evidence_items"] == 1

    detail = client.get(f"/api/v1/cases/{case['id']}", headers=h_zadmin_a).json()
    kinds = [t["kind"] for t in detail["timeline"]]
    assert {"status", "assignment", "note", "evidence", "link"} <= set(kinds)
    # names travel with the case, so an officer (who cannot list users) still sees who is involved
    officer_view = client.get(f"/api/v1/cases/{case['id']}", headers=h_officer_a).json()
    assert officer_view["created_by_name"] and officer_view["assigned_to_name"]
    assert officer_view["evidence"][0]["uploaded_by_name"] == officer_view["assigned_to_name"]
    assert client.get(f"/api/v1/alerts/{alert['id']}", headers=h_super).json()["status"] == "closed"


def test_case_link_report_and_zone_isolation(client, world, h_super, h_zadmin_b, h_citizen):
    r = client.post("/api/v1/citizen/reports", headers=h_citizen, data={
        "report_type": "suspicious_vehicle", "description": "Car circling the school", "plate": "LEG-4545",
        "lat": "31.515", "lng": "74.345"}, files=[("files", jpeg_file())])
    report_id = r.json()["id"]
    case = client.post("/api/v1/cases", headers=h_super, json={
        "title": "School area", "case_type": "other", "description": "Follow up", "priority": "medium",
        "zone_id": str(world["z1"])}).json()
    r = client.post(f"/api/v1/cases/{case['id']}/links", json={"target_type": "report", "target_id": report_id},
                    headers=h_super)
    assert r.status_code == 201
    assert client.get(f"/api/v1/cases/{case['id']}", headers=h_zadmin_b).status_code == 403


# ------------------------------------------------------------------ FR-10 vehicle status
def test_vehicle_status_public_fields_only(client, h_citizen):
    r = client.get("/api/v1/citizen/vehicle-status/LEB-2000", headers=h_citizen)
    data = r.json()
    assert r.status_code == 200 and data["indicator"] == "green" and data["make"] == "Suzuki"
    assert "owner" not in str(data).lower() and "cnic" not in str(data).lower()
    assert client.get("/api/v1/citizen/vehicle-status/ZZZ9999", headers=h_citizen).json()["indicator"] == "amber"
    assert client.get("/api/v1/citizen/vehicle-status/@@", headers=h_citizen).status_code == 422


def test_citizen_cannot_use_admin_api(client, h_citizen):
    for path in ("/api/v1/alerts", "/api/v1/cases", "/api/v1/zones", "/api/v1/detections", "/api/v1/audit-logs"):
        assert client.get(path, headers=h_citizen).status_code == 403, path


def test_admin_cannot_use_citizen_api(client, h_super):
    assert client.get("/api/v1/citizen/reports", headers=h_super).status_code == 403


# ------------------------------------------------------------------ FR-12 / FR-13
def test_suspicious_report_cross_references(client, world, h_super, h_citizen):
    client.post("/api/v1/watchlist", json={"plate": "LEN7070", "reason": "wanted"}, headers=h_super)
    r = client.post("/api/v1/citizen/reports", headers=h_citizen, data={
        "report_type": "suspicious_vehicle", "description": "Same car seen at night", "plate": "LEN7070",
        "lat": "31.515", "lng": "74.345"})
    assert r.status_code == 201
    rep = r.json()
    assert rep["zone_id"] == str(world["z1"])             # routed by GPS
    assert rep["reference"].startswith("RPT-")
    admin_view = client.get(f"/api/v1/review/reports/{rep['id']}", headers=h_super).json()
    assert admin_view["cross_reference"]["on_watchlist"] is True
    alerts = client.get("/api/v1/alerts", params={"plate": "LEN7070", "alert_type": "suspicious_report"},
                        headers=h_super).json()["items"]
    assert alerts and alerts[0]["severity"] == "high"
    mine = client.get("/api/v1/citizen/reports", headers=h_citizen).json()
    assert any(m["id"] == rep["id"] for m in mine) and all(m["cross_reference"] is None for m in mine)


def test_stolen_plate_report_waits_for_staff(client, world, h_super, h_citizen):
    r = client.post("/api/v1/citizen/reports", headers=h_citizen, data={
        "report_type": "stolen_plate", "description": "Front plate stolen overnight", "plate": "LEB2000"})
    assert r.status_code == 422                                   # registration document required
    r = client.post("/api/v1/citizen/reports", headers=h_citizen, data={
        "report_type": "stolen_plate", "description": "Front plate stolen overnight", "plate": "LEB2000"},
        files=[("files", jpeg_file("registration.jpg"))])
    assert r.status_code == 201
    wl = client.get("/api/v1/watchlist", params={"plate": "LEB2000"}, headers=h_super).json()["items"]
    assert wl and wl[0]["status"] == "pending_verification" and wl[0]["reason"] == "stolen"
    st = client.get("/api/v1/citizen/vehicle-status/LEB2000", headers=h_citizen).json()
    assert st["indicator"] == "green"                             # one unchecked report cannot mark a car as stolen
    client.post(f"/api/v1/review/reports/{r.json()['id']}", headers=h_super,
                json={"status": "resolved", "confirm_watchlist": True})
    wl = client.get("/api/v1/watchlist", params={"plate": "LEB2000"}, headers=h_super).json()["items"]
    assert wl[0]["status"] == "active"
    st = client.get("/api/v1/citizen/vehicle-status/LEB2000", headers=h_citizen).json()
    assert st["indicator"] == "red" and st["registration_status"] == "reported_stolen"
    # admin rejects the claim after the ownership check -> flag removed
    r = client.post(f"/api/v1/review/reports/{r.json()['id']}", headers=h_super,
                    json={"status": "dismissed", "confirm_watchlist": False})
    assert r.status_code == 200
    assert client.get("/api/v1/citizen/vehicle-status/LEB2000", headers=h_citizen).json()["indicator"] == "green"


def test_report_requires_location(client, h_citizen):
    r = client.post("/api/v1/citizen/reports", headers=h_citizen,
                    data={"report_type": "suspicious_vehicle", "description": "No location given"})
    assert r.status_code == 422


# ------------------------------------------------------------------ FR-14 my vehicles
def test_register_own_vehicle_and_sighting_notification(client, world, h_citizen):
    r = client.post("/api/v1/citizen/vehicles", headers=h_citizen, data={
        "plate": "LEA-1856", "make": "Toyota", "model": "Corolla", "color": "White", "year": "2020"},
        files={"document": jpeg_file("reg.jpg")})
    assert r.status_code == 201
    v = r.json()
    assert v["verification"] == "verified"          # CNIC matches the simulated registry owner
    assert client.post("/api/v1/citizen/vehicles", headers=h_citizen, data={
        "plate": "LEA1856", "make": "Toyota", "model": "Corolla", "color": "White", "year": "2020"},
        files={"document": jpeg_file()}).status_code == 409
    ingest(client, world["c2"], plate="LEA1856")
    notes = client.get("/api/v1/notifications", headers=h_citizen).json()
    assert any(n["kind"] == "vehicle_sighting" for n in notes)
    sightings = client.get(f"/api/v1/citizen/vehicles/{v['id']}/sightings", headers=h_citizen).json()
    assert sightings and sightings[0]["zone_name"]


def test_unverified_vehicle_needs_admin(client, world, h_super):
    h, _ = register_citizen(client)
    r = client.post("/api/v1/citizen/vehicles", headers=h, data={
        "plate": "LEB2000", "make": "Suzuki", "model": "Alto", "color": "Red", "year": "2019"},
        files={"document": jpeg_file()})
    v = r.json()
    assert v["verification"] == "pending"
    assert client.get(f"/api/v1/citizen/vehicles/{v['id']}/sightings", headers=h).status_code == 403
    pending = client.get("/api/v1/review/vehicles", headers=h_super).json()
    assert any(p["id"] == v["id"] for p in pending)
    r = client.post(f"/api/v1/review/vehicles/{v['id']}", params={"approve": "true"}, headers=h_super)
    assert r.json()["verification"] == "verified"


def test_vehicle_details_optional(client, world):
    """The mobile app asks only for plate, year and a photo; gaps are filled from the registry or marked."""
    h, _ = register_citizen(client)
    r = client.post("/api/v1/citizen/vehicles", headers=h, data={"plate": "LEB2001", "year": "2018"},
                    files={"document": jpeg_file()})
    assert r.status_code == 201, r.text
    assert r.json()["make"] == "Not given"


# ------------------------------------------------------------------ FR-15 complaints
def test_text_complaint_and_review(client, world, h_super, h_citizen):
    assert client.post("/api/v1/citizen/complaints", headers=h_citizen,
                       data={"category": "illegal_parking", "lat": "31.57", "lng": "74.31"}).status_code == 422
    r = client.post("/api/v1/citizen/complaints", headers=h_citizen, data={
        "category": "illegal_parking", "description": "Car double parked outside the hospital gate",
        "plate": "LEB-2000", "lat": "31.57", "lng": "74.31"}, files=[("files", jpeg_file())])
    assert r.status_code == 201
    c = r.json()
    assert c["zone_id"] == str(world["z2"]) and c["reference"].startswith("CMP-") and len(c["media"]) == 1
    r = client.post(f"/api/v1/review/complaints/{c['id']}", headers=h_super,
                    json={"status": "resolved", "admin_notes": "Challan issued"})
    assert r.json()["status"] == "resolved"
    mine = client.get("/api/v1/citizen/complaints", headers=h_citizen).json()
    assert any(m["id"] == c["id"] and m["status"] == "resolved" and m["admin_notes"] is None for m in mine)


def test_voice_complaint_stored(client, h_citizen):
    wav = io.BytesIO(b"RIFF$\x00\x00\x00WAVEfmt \x10\x00\x00\x00\x01\x00\x01\x00\x40\x1f\x00\x00\x80>\x00\x00"
                     b"\x02\x00\x10\x00data\x00\x00\x00\x00")
    r = client.post("/api/v1/citizen/complaints", headers=h_citizen, data={
        "category": "reckless_driving", "address": "Canal Road"}, files={"audio": ("note.wav", wav, "audio/wav")})
    assert r.status_code == 201 and r.json()["has_audio"] is True


# ------------------------------------------------------------------ FR-11 safety info
def test_safety_information(client, h_super, h_citizen):
    client.post("/api/v1/review/advisories", headers=h_super, json={"title": "Fog on Ring Road", "body": "Drive slow"})
    adv = client.get("/api/v1/citizen/advisories", headers=h_citizen).json()
    assert any(a["title"] == "Fog on Ring Road" for a in adv)
    summary = client.get("/api/v1/citizen/safety-summary", headers=h_citizen).json()
    assert summary and {"zone_name", "incidents_last_7_days", "level"} <= set(summary[0])
    assert "plate" not in str(summary).lower()


def test_citizen_media_access_is_restricted(client, world, h_super, h_citizen):
    d = ingest(client, world["c1"], plate="LEV1001").json()
    url = d["snapshot_url"]
    assert client.get(url, headers=h_super).status_code == 200
    assert client.get(url, headers=h_citizen).status_code == 404
    assert client.get(url).status_code == 401
    access = h_super["Authorization"].split()[1]
    assert client.get(f"{url}?token={access}").status_code == 401      # API tokens are refused in URLs
    media_token = client.post("/api/v1/auth/login", json={"email": "super@test.example.com",
                                                          "password": PASSWORD}).json()["media_token"]
    assert client.get(f"{url}?token={media_token}").status_code == 200
    # and a media token cannot call the API
    assert client.get("/api/v1/auth/me", headers={"Authorization": f"Bearer {media_token}"}).status_code == 401
    assert client.get("/media/../.env", headers=h_super).status_code in (404, 400)


def test_ingest_token_unused_by_people(client, h_citizen):
    r = client.post("/api/v1/ingest/detections", headers={**h_citizen, **{"X-Ingest-Token": "wrong"}}, json={})
    assert r.status_code in (401, 422)
    assert INGEST


# ------------------------------------------------------------------ FR-15 voice helpers
def test_voice_decode_and_category(tmp_path):
    import wave

    import numpy as np

    from ivvsp import voice
    p = tmp_path / "tone.wav"
    with wave.open(str(p), "wb") as w:
        w.setnchannels(1)
        w.setsampwidth(2)
        w.setframerate(8000)                    # resampled to 16 kHz by decode_audio
        w.writeframes((np.sin(np.arange(8000) / 3) * 3000).astype(np.int16).tobytes())
    audio = voice.decode_audio(p)
    assert audio.dtype == np.float32 and abs(len(audio) - 16000) < 200 and np.abs(audio).max() <= 1.0
    assert voice.suggest_category("He jumped the red light").value == "signal_violation"
    assert voice.suggest_category("گاڑی پارکنگ میں کھڑی تھی").value == "illegal_parking"
    assert voice.suggest_category("nothing relevant here") is None
