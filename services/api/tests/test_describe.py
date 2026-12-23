"""Search by description: what the words mean, and what the search returns."""
from __future__ import annotations

from datetime import datetime, timedelta, timezone

import pytest

from ivvsp import describe
from ivvsp.db import SessionLocal
from ivvsp.logic import LOCAL_TZ, NAMED_MODELS

from conftest import INGEST
from test_operations import ingest

NOW = datetime(2026, 12, 23, 10, 0, tzinfo=LOCAL_TZ)


def read(text, scope=None):
    with SessionLocal() as db:
        return describe.understand(db, text, scope, NOW)


@pytest.mark.parametrize("text,want", [
    ("red Mehran", {"colors": ["red"], "make": "Suzuki", "model": "Mehran"}),
    ("laal gaari", {"colors": ["red"], "unused": []}),
    ("white Toyota vigo", {"colors": ["white"], "make": "Toyota", "model": "Hilux"}),
    ("a grey SUV with plate LEA", {"colors": ["grey"], "body_types": ["suv"], "plate_part": "LEA"}),
    ("black motorbike", {"colors": ["black"], "body_types": ["motorcycle"]}),
    ("blue Picanto", {"colors": ["blue"], "model": None, "unused": ["picanto"]}),
    ("carry dabba", {"model": "Bolan"}),
    ("white or silver suv or hatchback", {"colors": ["white", "silver"], "body_types": ["hatchback", "suv"], "unused": []}),
])
def test_words(client, text, want):
    d = read(text)
    assert {k: getattr(d, k) for k in want} == want


@pytest.mark.parametrize("text,since,until", [
    ("red car last night", (22, 21), (23, 5)),
    ("red car yesterday", (22, 0), (23, 0)),
    ("red car this morning", (23, 5), (23, 12)),
    ("red car yesterday evening", (22, 17), (22, 21)),
    ("red car in the evening", (22, 17), (22, 21)),
    ("red car last 3 hours", (23, 7), (23, 10)),
])
def test_times(client, text, since, until):
    d = read(text)
    assert [(t.day, t.hour) for t in (d.since, d.until)] == [since, until] and d.unused == [] and d.colors == ["red"]


def test_places_only_in_reach(client, world):
    assert read("red car at Cam A1").places == ["Cam A1"]
    assert read("red car at Cam A1", scope=[]).places == []


def test_short_place_names():
    assert describe._short("gate", "Gate 2 Commercial") == "gate 2"
    assert describe._short("zone", "Ravi Gardens Sector A") == "sector a"
    assert describe._short("camera", "Gate 2 Entry Cam") == "gate 2 entry cam"
    assert describe._short("camera", "Airport Road Cam 2") == "airport road"


def test_model_lists_agree():
    assert {m.lower() for m in describe.MODELS} == NAMED_MODELS


def test_search(client, world, h_super):
    t = datetime.now(timezone.utc) - timedelta(minutes=5)
    see = lambda cam, **kw: ingest(client, world[cam], plate=None, when=t, vehicle_type="car", **kw).json()["id"]  # noqa: E731
    full = see("c1", color="green", make="Suzuki", model="Khyber", model_confidence=0.9, body_type="hatchback")
    unread = see("c1", color="green", body_type="hatchback")
    see("c1", color="green", body_type="sedan")
    see("c1", color="green", make="Suzuki", model="Alto", model_confidence=0.9, body_type="hatchback")
    see("c1", color="white", make="Suzuki", model="Khyber", model_confidence=0.9, body_type="hatchback")
    ask = lambda text, h: client.get("/api/v1/detections/describe", params={"text": text}, headers=h)  # noqa: E731
    r = ask("green Khyber last 10 minutes at Cam A1", h_super).json()
    assert [(x["detection"]["id"], x["full_match"]) for x in r["items"]] == [(full, True), (unread, False)]
    assert r["understood"]["model"] == "Khyber" and r["understood"]["places"] == ["Cam A1"]
    assert ask("something strange", h_super).json()["items"] == []            # nothing understood: nothing returned
    log = client.get("/api/v1/audit-logs", params={"action": "vehicle.described"}, headers=h_super)
    assert log.status_code == 200 and "Khyber" in log.text


def test_similar_ignores_other_versions(client, world, h_super):
    v = [1.0] * 512
    a = ingest(client, world["c1"], plate=None, embedding=v, embedding_version="new", track_id=901).json()
    b = ingest(client, world["c2"], plate=None, embedding=v, embedding_version="new", track_id=902).json()
    ingest(client, world["c2"], plate=None, embedding=v, embedding_version="old", track_id=903)
    r = client.get(f"/api/v1/detections/{a['id']}/similar", headers=h_super).json()
    assert [x["detection"]["id"] for x in r] == [b["id"]]


# ------------------------------------------------------------------ lanes and behaviour alerts
LANE = {"name": "Exit", "polygon": [[0.1, 0.1], [0.9, 0.1], [0.9, 0.9]], "direction": [[0.5, 0.9], [0.5, 0.1]], "no_stopping": False}


def test_lanes_reach_the_camera_worker(client, world, h_super, h_officer_a):
    url = f"/api/v1/cameras/{world['c2']}"
    r = client.patch(url, json={"lanes": [LANE]}, headers=h_super)
    assert r.status_code == 200 and r.json()["lanes"] == [LANE]
    mine = next(c for c in client.get("/api/v1/ingest/cameras", headers=INGEST).json() if c["id"] == str(world["c2"]))
    assert mine["lanes"] == [LANE]
    assert client.patch(url, json={"lanes": []}, headers=h_officer_a).status_code == 403
    assert client.patch(url, json={"name": "Cam B1"}, headers=h_super).json()["lanes"] == [LANE]      # left as it was
    assert client.patch(url, json={"lanes": []}, headers=h_super).json()["lanes"] == []


@pytest.mark.parametrize("wrong", [
    {"polygon": [[0.1, 0.1], [0.9, 0.1]]}, {"polygon": [[0.1, 0.1], [0.9, 0.1], [2, 0.9]]},
    {"direction": None}, {"direction": [[0.5, 0.5], [0.5, 0.5]]}, {"name": ""}])
def test_bad_lanes_are_refused(client, world, h_super, wrong):
    r = client.patch(f"/api/v1/cameras/{world['c2']}", json={"lanes": [{**LANE, **wrong}]}, headers=h_super)
    assert r.status_code == 422


def test_behaviour_alert_names_the_plate_and_is_stored_once(client, world, h_super):
    body = {"camera_id": str(world["c2"]), "event_type": "wrong_way", "severity": "high", "plate": "LEW 4411",
            "occurred_at": datetime.now(timezone.utc).isoformat(), "client_event_id": "edge-b-1"}
    ids = [client.post("/api/v1/ingest/anomalies", json=body, headers=INGEST).json()["alert_id"] for _ in range(2)]
    assert ids[0] == ids[1]
    a = client.get(f"/api/v1/alerts/{ids[0]}", headers=h_super).json()
    assert a["plate"] == "LEW4411" and "Wrong-way" in a["title"]
