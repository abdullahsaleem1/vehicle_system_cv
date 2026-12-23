"""Test fixtures. Tests run against a separate PostgreSQL database (``ivvsp_test``).

The real database URL is read from services/api/.env and its database name is swapped
for ``ivvsp_test``, so test runs never touch demo data.
"""
from __future__ import annotations

import base64
import io
import os
import re
import sys
import uuid
from pathlib import Path

import pytest

API_DIR = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(API_DIR))


def _env_value(key: str) -> str | None:
    env = API_DIR / ".env"
    if env.exists():
        for line in env.read_text(encoding="utf-8").splitlines():
            if line.startswith(key + "="):
                return line.split("=", 1)[1].strip()
    return os.environ.get(key)


_base = _env_value("IVVSP_DATABASE_URL") or "postgresql+psycopg://ivvsp:ivvsp@127.0.0.1:5433/ivvsp"
os.environ["IVVSP_DATABASE_URL"] = re.sub(r"/[^/]+$", "/ivvsp_test", _base)
os.environ["IVVSP_BCRYPT_ROUNDS"] = "4"            # fast hashing in tests (production default is 12)
os.environ["IVVSP_RATE_LIMIT_PER_MINUTE"] = "100000"
os.environ["IVVSP_INGEST_TOKEN"] = "test-ingest-token"
os.environ["IVVSP_MEDIA_DIR"] = str(API_DIR / "media_test")
os.environ["IVVSP_OTP_DEV_MODE"] = "true"
os.environ["IVVSP_MFA_REQUIRED_ROLES"] = ""
os.environ["IVVSP_CITIZEN_LOGIN_CODE"] = "false"       # citizen sign-in codes: test_security.py          # two-factor is tested on its own in test_security.py
os.environ["IVVSP_SMTP_HOST"] = ""                   # never send real email from tests
os.environ["IVVSP_OUTBOX_INTERVAL_S"] = "0"           # tests send queued messages themselves
os.environ["IVVSP_MAINTENANCE"] = "false"           # tests run these jobs themselves
os.environ["IVVSP_ENVIRONMENT"] = "test"
os.environ["IVVSP_BACKUP_INTERVAL_HOURS"] = "0"     # no background backups during tests

from fastapi.testclient import TestClient  # noqa: E402
from sqlalchemy import text  # noqa: E402

from ivvsp import crypto  # noqa: E402
from ivvsp.db import Base, SessionLocal, engine  # noqa: E402
from ivvsp.main import app  # noqa: E402
from ivvsp.models import Camera, CameraHealth, RegistryVehicle, Role, User, Zone  # noqa: E402
from ivvsp.security import hash_password  # noqa: E402

sys.path.insert(0, str(API_DIR / "scripts"))
from init_db import AUDIT_SQL  # noqa: E402

INGEST = {"X-Ingest-Token": "test-ingest-token"}
PASSWORD = "Passw0rd!test"
# 1x1 white JPEG
TINY_JPEG = base64.b64decode(
    "/9j/4AAQSkZJRgABAQAAAQABAAD/2wBDAAgGBgcGBQgHBwcJCQgKDBQNDAsLDBkSEw8UHRofHh0aHBwgJC4nICIsIxwcKDcpLDAxNDQ0Hyc5"
    "PTgyPC4zNDL/wAALCAABAAEBAREA/8QAFAABAAAAAAAAAAAAAAAAAAAACf/EABQQAQAAAAAAAAAAAAAAAAAAAAD/2gAIAQEAAD8AKp//2Q==")


@pytest.fixture(scope="session", autouse=True)
def database():
    with engine.begin() as conn:
        conn.execute(text("DROP TRIGGER IF EXISTS audit_logs_no_update ON audit_logs"))
        conn.execute(text("DROP TRIGGER IF EXISTS audit_logs_no_truncate ON audit_logs"))
        conn.execute(text("DROP FUNCTION IF EXISTS ivvsp_audit_hash(audit_logs) CASCADE"))
    Base.metadata.drop_all(engine)
    Base.metadata.create_all(engine)
    with engine.begin() as conn:
        conn.execute(text(AUDIT_SQL))
    yield
    engine.dispose()


@pytest.fixture(scope="session")
def client(database):
    with TestClient(app) as c:
        yield c


def box(lat1, lng1, lat2, lng2):
    return {"type": "Polygon", "coordinates": [[[lng1, lat1], [lng2, lat1], [lng2, lat2], [lng1, lat2], [lng1, lat1]]]}


@pytest.fixture(scope="session")
def world(database):
    """Two zones, three cameras (two far apart), staff accounts and two registry vehicles."""
    with SessionLocal() as db:
        z1 = Zone(name="Zone A", city="Lahore", boundary=box(31.50, 74.33, 31.53, 74.36), center_lat=31.515,
                  center_lng=74.345, alert_thresholds={"min_plate_confidence": 0.4})
        z2 = Zone(name="Zone B", city="Lahore", boundary=box(31.55, 74.29, 31.59, 74.33), center_lat=31.57,
                  center_lng=74.31, alert_thresholds={"min_plate_confidence": 0.4})
        db.add_all([z1, z2])
        db.flush()
        c1 = Camera(name="Cam A1", zone_id=z1.id, stream_url="rtsp://x/1", lat=31.51, lng=74.34,
                    health_status=CameraHealth.OFFLINE)
        c2 = Camera(name="Cam B1", zone_id=z2.id, stream_url="rtsp://x/2", lat=31.57, lng=74.31,
                    health_status=CameraHealth.OFFLINE)
        c3 = Camera(name="Cam Far", zone_id=z2.id, stream_url="rtsp://x/3", lat=33.70, lng=73.05,   # Islamabad
                    health_status=CameraHealth.OFFLINE, is_edge=True)
        db.add_all([c1, c2, c3])
        users = {}
        for key, role, zone in [("super", Role.SUPER_ADMIN, None), ("zadmin_a", Role.ZONE_ADMIN, z1),
                                ("zadmin_b", Role.ZONE_ADMIN, z2), ("officer_a", Role.OFFICER, z1),
                                ("officer_b", Role.OFFICER, z2)]:
            u = User(name=key, email=f"{key}@test.example.com", password_hash=hash_password(PASSWORD), role=role,
                     zone_id=zone.id if zone else None, is_verified=True)
            db.add(u)
            users[key] = u
        cnic = "35202-9999999-9"
        db.add(RegistryVehicle(plate="LEA1856", make="Toyota", model="Corolla", color="White", year=2020,
                               body_type="Sedan", province="Punjab", owner_name_enc=crypto.encrypt("Owner One"),
                               owner_cnic_enc=crypto.encrypt(cnic), owner_cnic_index=crypto.blind_index(cnic),
                               registered_on=__import__("datetime").date(2020, 1, 1)))
        db.add(RegistryVehicle(plate="LEB2000", make="Suzuki", model="Alto", color="Red", year=2019,
                               body_type="Hatchback", province="Punjab", owner_name_enc=crypto.encrypt("Owner Two"),
                               owner_cnic_enc=crypto.encrypt("35202-1234567-1"),
                               owner_cnic_index=crypto.blind_index("35202-1234567-1"),
                               registered_on=__import__("datetime").date(2019, 1, 1)))
        db.commit()
        return {"z1": z1.id, "z2": z2.id, "c1": c1.id, "c2": c2.id, "c3": c3.id,
                "users": {k: u.id for k, u in users.items()}, "owner_cnic": cnic}


def login(client, email, password=PASSWORD) -> dict:
    r = client.post("/api/v1/auth/login", json={"email": email, "password": password})
    assert r.status_code == 200, r.text
    return {"Authorization": f"Bearer {r.json()['access_token']}"}


@pytest.fixture(scope="session")
def h_super(client, world):
    return login(client, "super@test.example.com")


@pytest.fixture(scope="session")
def h_zadmin_a(client, world):
    return login(client, "zadmin_a@test.example.com")


@pytest.fixture(scope="session")
def h_zadmin_b(client, world):
    return login(client, "zadmin_b@test.example.com")


@pytest.fixture(scope="session")
def h_officer_a(client, world):
    return login(client, "officer_a@test.example.com")


def register_citizen(client, cnic=None, phone=None, email=None) -> tuple[dict, str]:
    n = uuid.uuid4().int
    body = {"name": "Test Citizen", "email": email or f"cit{n % 10**8}@test.example.com", "password": "Citizen123",
            "cnic": cnic or f"35202-{n % 10**7:07d}-1", "phone": phone or f"0300{n % 10**7:07d}", "consent": True}
    r = client.post("/api/v1/auth/register", json=body)
    assert r.status_code == 201, r.text
    data = r.json()
    r = client.post("/api/v1/auth/verify-otp", json={"user_id": data["user_id"], "code": data["dev_otp"]})
    assert r.status_code == 200, r.text
    return {"Authorization": f"Bearer {r.json()['access_token']}"}, data["user_id"]


@pytest.fixture(scope="session")
def h_citizen(client, world):
    headers, _ = register_citizen(client, cnic=world["owner_cnic"])
    return headers


def jpeg_b64() -> str:
    return base64.b64encode(TINY_JPEG).decode()


def jpeg_file(name="photo.jpg"):
    return (name, io.BytesIO(TINY_JPEG), "image/jpeg")
