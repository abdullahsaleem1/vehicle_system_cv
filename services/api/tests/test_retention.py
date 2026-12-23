"""NFR-25: closed cases are archived 180 days after closing, and old finished reports are deleted."""
from __future__ import annotations

import io
import json
import uuid
import zipfile
from datetime import datetime, timedelta, timezone

from conftest import jpeg_file
from sqlalchemy import update
from test_operations import ingest

from ivvsp.db import SessionLocal
from ivvsp.models import Case, Detection, Evidence, Report

PURGE = "/api/v1/settings/privacy/purge"


def ago(days: int) -> datetime:
    return datetime.now(timezone.utc) - timedelta(days=days)


def report(client, headers, plate: str) -> dict:
    r = client.post("/api/v1/citizen/reports", headers=headers, data={
        "report_type": "suspicious_vehicle", "plate": plate, "lat": "31.515", "lng": "74.345", "description": "Parked at the corner for three days"},
        files=[("files", jpeg_file())])
    assert r.status_code == 201, r.text
    return r.json()


def closed_case(client, world, headers, days: int, links: list[tuple[str, str]]) -> dict:
    case = client.post("/api/v1/cases", headers=headers, json={
        "title": "Finished", "case_type": "other", "description": "For the retention test", "priority": "low", "zone_id": str(world["z1"])}).json()
    for kind, target in links:
        assert client.post(f"/api/v1/cases/{case['id']}/links", headers=headers,
                           json={"target_type": kind, "target_id": target}).status_code == 201
    client.post(f"/api/v1/cases/{case['id']}/notes", headers=headers, json={"body": "Owner called"})
    r = client.post(f"/api/v1/cases/{case['id']}/status", headers=headers,
                    json={"status": "closed", "resolution_notes": "Returned to the owner"})
    assert r.status_code == 200, r.text
    with SessionLocal() as db:
        db.execute(update(Case).where(Case.id == uuid.UUID(case["id"])).values(closed_at=ago(days)))
        db.commit()
    return case


def test_case_moves_to_the_archive(client, world, h_super, h_officer_a):
    det = ingest(client, world["c1"], plate="LEO4444", when=ago(200)).json()["id"]
    recent_det = ingest(client, world["c1"], plate="LEO5555", when=ago(200)).json()["id"]
    old = closed_case(client, world, h_super, 181, [("detection", det)])
    recent = closed_case(client, world, h_super, 179, [("detection", recent_det)])

    assert client.get(PURGE + "/preview", headers=h_super).json()["cases"] == 1
    assert client.post(PURGE, headers=h_super).json()["cases_archived"] == 1
    with SessionLocal() as db:
        assert db.get(Detection, uuid.UUID(det)) is None                 # in the archive now
        assert db.get(Detection, uuid.UUID(recent_det)) is not None      # its case is not old enough

    url = f"/api/v1/cases/{old['id']}"
    r = client.get(url + "/archive", headers=h_super)
    assert r.status_code == 200
    with zipfile.ZipFile(io.BytesIO(r.content)) as z:
        data = json.loads(z.read("case.json"))
        assert len([n for n in z.namelist() if n.startswith("files/")]) >= 1
    assert data["detections"][0]["plate"] == "LEO4444" and data["missing_files"] == []
    assert "Owner called" in [n["body"] for n in data["timeline"]]
    assert client.get(url + "/archive", headers=h_officer_a).status_code == 403      # not their case
    assert client.get(f"/api/v1/cases/{recent['id']}/archive", headers=h_super).status_code == 404

    # It can still be read, but no longer changed
    assert client.get(url, headers=h_super).json()["archived_at"]
    assert client.post(url + "/status", headers=h_super, json={"status": "in_progress"}).status_code == 409
    assert client.post(url + "/notes", headers=h_super, json={"body": "late"}).status_code == 409
    assert client.post(PURGE, headers=h_super).json()["cases_archived"] == 0


def test_old_finished_reports_are_deleted(client, world, h_super, h_citizen):
    done, linked, waiting = (report(client, h_citizen, p) for p in ("LEO6661", "LEO6662", "LEO6663"))
    case = client.post("/api/v1/cases", headers=h_super, json={
        "title": "Open", "case_type": "other", "description": "For the retention test", "priority": "low", "zone_id": str(world["z1"]),
        "report_ids": [linked["id"]]})
    assert case.status_code == 201, case.text
    with SessionLocal() as db:
        ids = [uuid.UUID(r["id"]) for r in (done, linked, waiting)]
        db.execute(update(Report).where(Report.id.in_(ids[:2])).values(status="resolved"))
        db.execute(update(Report).where(Report.id.in_(ids)).values(updated_at=ago(366)))
        db.commit()
    assert client.post(PURGE, headers=h_super).json()["reports_deleted"] == 1
    with SessionLocal() as db:
        assert db.get(Report, ids[0]) is None
        assert db.query(Evidence).filter(Evidence.report_id == ids[0]).count() == 0
        assert db.get(Report, ids[1]) is not None        # linked to an open case
        assert db.get(Report, ids[2]) is not None        # nobody has answered it yet


def test_names_can_be_masked_in_the_export(client, h_super, h_citizen):
    p = client.get("/api/v1/settings/privacy", headers=h_super).json()
    full = client.get("/api/v1/exports/citizens.csv", headers=h_super).text
    p["anonymize"]["citizen_name"] = True
    client.put("/api/v1/settings/privacy", json=p, headers=h_super)
    masked = client.get("/api/v1/exports/citizens.csv", headers=h_super).text
    p["anonymize"]["citizen_name"] = False
    client.put("/api/v1/settings/privacy", json=p, headers=h_super)
    assert "***" in masked.splitlines()[1].split(",")[1] and "***" not in full.splitlines()[1].split(",")[1]
