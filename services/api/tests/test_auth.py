"""FR-01 registration & authentication; NFR-06 (bcrypt), NFR-08 (JWT TTL, deny-list), NFR-24 (PII at rest)."""
from __future__ import annotations

from datetime import datetime, timezone

from sqlalchemy import select

from conftest import login, register_citizen
from ivvsp.config import Settings
from ivvsp.db import SessionLocal
from ivvsp.models import User


def test_register_requires_consent(client, world):
    r = client.post("/api/v1/auth/register", json={
        "name": "No Consent", "email": "nc@test.example.com", "password": "Abcdefg1", "cnic": "35202-0000001-1",
        "phone": "03000000101", "consent": False})
    assert r.status_code == 422


def test_register_validates_cnic_and_phone(client, world):
    r = client.post("/api/v1/auth/register", json={
        "name": "Bad", "email": "bad@test.example.com", "password": "Abcdefg1", "cnic": "123", "phone": "12",
        "consent": True})
    assert r.status_code == 422


def test_register_otp_flow_and_login(client, world):
    body = {"name": "Ali", "email": "ali@test.example.com", "password": "Secret123", "cnic": "35202-7654321-3",
            "phone": "03001112223", "consent": True}
    r = client.post("/api/v1/auth/register", json=body)
    assert r.status_code == 201
    data = r.json()
    assert data["otp_sent_to"].endswith("@test.example.com") and "*" in data["otp_sent_to"]
    assert data["channel"] == "email"
    # Unverified citizens get an emailed code instead of tokens
    r = client.post("/api/v1/auth/login", json={"email": "ali@test.example.com", "password": "Secret123"})
    assert r.status_code == 200 and r.json()["method"] == "email" and "access_token" not in r.json()
    # that sent a new code, which replaces the one from registration
    stale, data["dev_otp"] = data["dev_otp"], r.json()["dev_otp"]
    if stale != data["dev_otp"]:
        assert client.post("/api/v1/auth/verify-otp", json={"user_id": data["user_id"], "code": stale}).status_code == 400
    # Wrong OTP is rejected
    wrong = "000000" if data["dev_otp"] != "000000" else "111111"
    assert client.post("/api/v1/auth/verify-otp", json={"user_id": data["user_id"], "code": wrong}).status_code == 400
    r = client.post("/api/v1/auth/verify-otp", json={"user_id": data["user_id"], "code": data["dev_otp"]})
    assert r.status_code == 200
    assert r.json()["user"]["role"] == "citizen"
    assert login(client, "ali@test.example.com", "Secret123")


def test_duplicate_email_and_phone_rejected(client, world):
    body = {"name": "Dup", "email": "dup@test.example.com", "password": "Secret123", "cnic": "35202-1010101-1",
            "phone": "03005556667", "consent": True}
    assert client.post("/api/v1/auth/register", json=body).status_code == 201
    assert client.post("/api/v1/auth/register", json=body).status_code == 409
    body2 = {**body, "email": "dup2@test.example.com", "cnic": "35202-2020202-2"}
    assert client.post("/api/v1/auth/register", json=body2).status_code == 409   # same phone


def test_wrong_password(client, world):
    r = client.post("/api/v1/auth/login", json={"email": "super@test.example.com", "password": "nope"})
    assert r.status_code == 401


def test_pii_encrypted_at_rest(client, world):
    _, uid = register_citizen(client, cnic="35202-3141592-6", phone="03123456789")
    with SessionLocal() as db:
        u = db.get(User, __import__("uuid").UUID(uid))
        assert u.cnic_enc.startswith("v1:") and "3141592" not in u.cnic_enc
        assert u.phone_enc.startswith("v1:") and "3456789" not in u.phone_enc
        assert u.password_hash.startswith("$2b$")


def test_bcrypt_cost_default_is_12():
    assert Settings.model_fields["bcrypt_rounds"].default == 12


def test_token_lifetimes(client, world):
    r = client.post("/api/v1/auth/login", json={"email": "super@test.example.com", "password": "Passw0rd!test"})
    data = r.json()
    now = datetime.now(timezone.utc)
    access_min = (datetime.fromisoformat(data["access_expires_at"]) - now).total_seconds() / 60
    refresh_days = (datetime.fromisoformat(data["refresh_expires_at"]) - now).total_seconds() / 86400
    assert 59 <= access_min <= 60.1
    assert 6.99 <= refresh_days <= 7.01


def test_logout_revokes_token(client, world):
    r = client.post("/api/v1/auth/login", json={"email": "officer_b@test.example.com", "password": "Passw0rd!test"})
    tokens = r.json()
    h = {"Authorization": f"Bearer {tokens['access_token']}"}
    assert client.get("/api/v1/auth/me", headers=h).status_code == 200
    assert client.post("/api/v1/auth/logout", json={"refresh_token": tokens["refresh_token"]}, headers=h).status_code == 200
    assert client.get("/api/v1/auth/me", headers=h).status_code == 401
    assert client.post("/api/v1/auth/refresh", json={"refresh_token": tokens["refresh_token"]}).status_code == 401


def test_refresh_rotates(client, world):
    r = client.post("/api/v1/auth/login", json={"email": "super@test.example.com", "password": "Passw0rd!test"})
    refresh = r.json()["refresh_token"]
    r2 = client.post("/api/v1/auth/refresh", json={"refresh_token": refresh})
    assert r2.status_code == 200
    assert client.post("/api/v1/auth/refresh", json={"refresh_token": refresh}).status_code == 401  # replay blocked
    # an access token cannot be used as a refresh token
    assert client.post("/api/v1/auth/refresh", json={"refresh_token": r2.json()["access_token"]}).status_code == 401


def test_no_token_and_garbage_token(client, world):
    assert client.get("/api/v1/auth/me").status_code == 401
    assert client.get("/api/v1/auth/me", headers={"Authorization": "Bearer abc.def.ghi"}).status_code == 401


def test_super_admin_provisions_staff(client, world, h_super, h_zadmin_a):
    body = {"name": "New Officer", "email": "newofficer@test.example.com", "password": "Officer123", "role": "officer",
            "zone_id": str(world["z1"])}
    assert client.post("/api/v1/users", json=body, headers=h_zadmin_a).status_code == 403
    r = client.post("/api/v1/users", json=body, headers=h_super)
    assert r.status_code == 201 and r.json()["role"] == "officer"
    assert client.post("/api/v1/users", json={**body, "email": "x@test.example.com", "zone_id": None},
                       headers=h_super).status_code == 422
    with SessionLocal() as db:
        assert db.scalar(select(User).where(User.email == "newofficer@test.example.com")).is_verified


def test_super_admin_resets_staff_password(client, world, h_super, h_zadmin_a):
    body = {"name": "Reset Me", "email": "resetme@test.example.com", "password": "Original123", "role": "officer",
            "zone_id": str(world["z1"])}
    uid = client.post("/api/v1/users", json=body, headers=h_super).json()["id"]
    url = f"/api/v1/users/{uid}/reset-password"
    assert client.post(url, json={"password": "Brandnew123"}, headers=h_zadmin_a).status_code == 403
    assert client.post(url, json={"password": "short"}, headers=h_super).status_code == 422
    assert client.post(url, json={"password": "Brandnew123"}, headers=h_super).status_code == 200
    assert client.post("/api/v1/auth/login", json={"email": body["email"], "password": "Original123"}).status_code == 401
    assert client.post("/api/v1/auth/login", json={"email": body["email"], "password": "Brandnew123"}).status_code == 200
