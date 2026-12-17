"""Production hardening: two-factor sign-in, lockout, password reset by email, session cut-off,
media tokens, production settings and security headers."""
import time
import uuid

import pytest
from conftest import PASSWORD, login, register_citizen

from ivvsp import mailer, mfa
from ivvsp.config import Settings, get_settings

API = "/api/v1"


def new_staff(client, h_super, world, role="officer", password="Officer123"):
    email = f"staff{uuid.uuid4().hex[:8]}@test.example.com"
    r = client.post(f"{API}/users", headers=h_super, json={
        "name": "Staff Member", "email": email, "password": password, "role": role,
        "zone_id": str(world["z1"])})
    assert r.status_code == 201, r.text
    return email, r.json()["id"]


def sign_in(client, email, password="Officer123"):
    return client.post(f"{API}/auth/login", json={"email": email, "password": password})


@pytest.fixture
def mfa_for_zone_admins():
    s = get_settings()
    old = s.mfa_required_roles
    s.mfa_required_roles = "super_admin,zone_admin"
    yield
    s.mfa_required_roles = old


# ------------------------------------------------------------------ TOTP algorithm
def test_totp_matches_rfc6238_vector():
    # RFC 6238 appendix B, SHA-1 secret "12345678901234567890" at T=59 s -> 94287082 (6 digits: 287082)
    secret = "GEZDGNBVGY3TQOJQGEZDGNBVGY3TQOJQ"
    assert mfa.code_at(secret, now=59) == "287082"
    assert mfa.verify(secret, "287082", now=59) == 1
    assert mfa.verify(secret, "287082", last_step=1, now=59) is None      # already used
    assert mfa.verify(secret, "28708", now=59) is None


def test_recovery_codes_work_once():
    codes, hashes = mfa.new_recovery_codes()
    assert len(codes) == 8 and len(set(codes)) == 8
    left = mfa.use_recovery(hashes, codes[3].lower().replace("-", " "))
    assert left is not None and len(left) == 7
    assert mfa.use_recovery(left, codes[3]) is None


# ------------------------------------------------------------------ two-factor sign-in
def test_required_two_factor_setup_and_sign_in(client, world, h_super, mfa_for_zone_admins):
    email, _ = new_staff(client, h_super, world, role="zone_admin")
    r = sign_in(client, email)
    assert r.status_code == 200
    ch = r.json()
    assert ch["mfa_required"] and ch["mfa_setup"] and "access_token" not in ch
    # the challenge token is not an API token
    assert client.get(f"{API}/auth/me", headers={"Authorization": f"Bearer {ch['mfa_token']}"}).status_code == 401
    # verify is not allowed before setup
    assert client.post(f"{API}/auth/mfa/verify", json={"mfa_token": ch["mfa_token"], "code": "123456"}).status_code == 400

    setup = client.post(f"{API}/auth/mfa/setup", json={"mfa_token": ch["mfa_token"]}).json()
    assert setup["otpauth_uri"].startswith("otpauth://totp/IVVSP") and setup["secret"] in setup["otpauth_uri"]
    secret = setup["secret"]
    wrong = "000000" if mfa.code_at(secret) != "000000" else "111111"
    assert client.post(f"{API}/auth/mfa/enable", json={"mfa_token": ch["mfa_token"], "code": wrong}).status_code == 400
    r = client.post(f"{API}/auth/mfa/enable", json={"mfa_token": ch["mfa_token"], "code": mfa.code_at(secret)})
    assert r.status_code == 200, r.text
    enabled = r.json()
    assert len(enabled["recovery_codes"]) == 8 and enabled["session"]["access_token"]
    me = client.get(f"{API}/auth/me", headers={"Authorization": f"Bearer {enabled['session']['access_token']}"}).json()
    assert me["mfa_enabled"] and me["mfa_required"]
    # the setup token was used up
    assert client.post(f"{API}/auth/mfa/enable",
                       json={"mfa_token": ch["mfa_token"], "code": mfa.code_at(secret)}).status_code in (401, 409)

    # next sign-in asks for the code
    ch2 = sign_in(client, email).json()
    assert ch2["mfa_required"] and not ch2["mfa_setup"]
    # the code just used cannot be replayed
    assert client.post(f"{API}/auth/mfa/verify",
                       json={"mfa_token": ch2["mfa_token"], "code": mfa.code_at(secret)}).status_code == 400
    # a recovery code works once
    rc = enabled["recovery_codes"][0]
    r = client.post(f"{API}/auth/mfa/verify", json={"mfa_token": ch2["mfa_token"], "code": rc})
    assert r.status_code == 200 and r.json()["access_token"]
    ch3 = sign_in(client, email).json()
    assert client.post(f"{API}/auth/mfa/verify", json={"mfa_token": ch3["mfa_token"], "code": rc}).status_code == 400
    # the next time step's code is accepted (phone clock slightly ahead)
    r = client.post(f"{API}/auth/mfa/verify",
                    json={"mfa_token": ch3["mfa_token"], "code": mfa.code_at(secret, time.time() + 30)})
    assert r.status_code == 200
    # a challenge token works once
    assert client.post(f"{API}/auth/mfa/verify", json={"mfa_token": ch3["mfa_token"], "code": rc}).status_code == 401
    # a zone admin cannot switch it off
    h = {"Authorization": f"Bearer {r.json()['access_token']}"}
    assert client.post(f"{API}/auth/mfa/disable", headers=h,
                       json={"password": "Officer123", "code": enabled["recovery_codes"][1]}).status_code == 403


def test_super_admin_resets_lost_authenticator(client, world, h_super, mfa_for_zone_admins):
    email, uid = new_staff(client, h_super, world, role="zone_admin")
    ch = sign_in(client, email).json()
    secret = client.post(f"{API}/auth/mfa/setup", json={"mfa_token": ch["mfa_token"]}).json()["secret"]
    session = client.post(f"{API}/auth/mfa/enable",
                          json={"mfa_token": ch["mfa_token"], "code": mfa.code_at(secret)}).json()["session"]
    h = {"Authorization": f"Bearer {session['access_token']}"}
    time.sleep(1.05)      # the cut-off has one-second resolution
    r = client.post(f"{API}/users/{uid}/reset-mfa", headers=h_super)
    assert r.status_code == 200 and not r.json()["mfa_enabled"]
    assert client.get(f"{API}/auth/me", headers=h).status_code == 401           # signed out everywhere
    assert sign_in(client, email).json()["mfa_setup"] is True                   # sets the app up again
    # only the super admin can reset it
    assert client.post(f"{API}/users/{uid}/reset-mfa", headers=login(client, "officer_a@test.example.com")).status_code == 403


def test_officer_turns_optional_two_factor_on_and_off(client, world, h_super):
    email, _ = new_staff(client, h_super, world, role="officer")
    tokens = sign_in(client, email).json()
    assert "access_token" in tokens                                             # not required for officers
    h = {"Authorization": f"Bearer {tokens['access_token']}"}
    secret = client.post(f"{API}/auth/mfa/setup", headers=h, json={}).json()["secret"]
    r = client.post(f"{API}/auth/mfa/enable", headers=h, json={"code": mfa.code_at(secret)})
    assert r.status_code == 200 and r.json()["session"] is None
    assert sign_in(client, email).json()["mfa_required"] is True
    later = mfa.code_at(secret, time.time() + 30)
    assert client.post(f"{API}/auth/mfa/disable", headers=h, json={"password": "wrong", "code": later}).status_code == 400
    assert client.post(f"{API}/auth/mfa/disable", headers=h, json={"password": "Officer123", "code": later}).status_code == 200
    assert "access_token" in sign_in(client, email).json()


def test_citizens_cannot_add_authenticator(client, world):
    h, _ = register_citizen(client)
    assert client.post(f"{API}/auth/mfa/setup", headers=h, json={}).status_code == 403


# ------------------------------------------------------------------ lockout
def test_lockout_after_repeated_wrong_passwords(client, world, h_super):
    email, uid = new_staff(client, h_super, world)
    limit = get_settings().login_max_failures
    for _ in range(limit - 1):
        assert sign_in(client, email, "Wrong1234").status_code == 401
    r = sign_in(client, email, "Wrong1234")
    assert r.status_code == 429 and "locked" in r.json()["detail"].lower() and int(r.headers["Retry-After"]) > 0
    assert sign_in(client, email).status_code == 429                    # even the right password waits
    users = client.get(f"{API}/users", headers=h_super, params={"q": email}).json()
    rows = users["items"] if isinstance(users, dict) else users
    assert any(u["email"] == email and u["locked_until"] for u in rows)
    assert client.post(f"{API}/users/{uid}/unlock", headers=h_super).status_code == 200
    assert sign_in(client, email).status_code == 200


def test_unknown_email_gives_same_answer(client, world):
    r = sign_in(client, "nobody-here@test.example.com", "Whatever123")
    assert r.status_code == 401 and r.json()["detail"] == "Invalid email or password"


# ------------------------------------------------------------------ passwords
def test_password_change_signs_out_other_devices(client, world, h_super):
    email, _ = new_staff(client, h_super, world)
    old = {"Authorization": f"Bearer {sign_in(client, email).json()['access_token']}"}
    time.sleep(1.05)
    assert client.post(f"{API}/auth/change-password", headers=old,
                       json={"current_password": "Officer123", "new_password": "lettersonly"}).status_code == 422
    r = client.post(f"{API}/auth/change-password", headers=old,
                    json={"current_password": "Officer123", "new_password": "Changed456"})
    assert r.status_code == 200
    new = {"Authorization": f"Bearer {r.json()['session']['access_token']}"}
    assert client.get(f"{API}/auth/me", headers=old).status_code == 401
    assert client.get(f"{API}/auth/me", headers=new).status_code == 200


def test_forgot_and_reset_password_by_email(client, world, h_super, monkeypatch):
    sent = []
    monkeypatch.setattr(mailer, "send_mail", lambda to, subject, text, html=None: sent.append((to, subject, text)))
    email, _ = new_staff(client, h_super, world)
    old = {"Authorization": f"Bearer {sign_in(client, email).json()['access_token']}"}

    unknown = client.post(f"{API}/auth/forgot-password", json={"email": "ghost@test.example.com"}).json()
    known = client.post(f"{API}/auth/forgot-password", json={"email": email}).json()
    assert unknown["detail"] == known["detail"] and unknown.get("dev_otp") is None
    code = known["dev_otp"]
    assert len(sent) == 1 and sent[0][0] == email and code in sent[0][2]
    # asking again within a minute sends nothing new
    assert client.post(f"{API}/auth/forgot-password", json={"email": email}).json().get("dev_otp") is None
    wrong = "000000" if code != "000000" else "111111"
    assert client.post(f"{API}/auth/reset-password",
                       json={"email": email, "code": wrong, "new_password": "Reset789x"}).status_code == 400
    time.sleep(1.05)
    assert client.post(f"{API}/auth/reset-password",
                       json={"email": email, "code": code, "new_password": "Reset789x"}).status_code == 200
    assert client.post(f"{API}/auth/reset-password",
                       json={"email": email, "code": code, "new_password": "Again789x"}).status_code == 400   # used
    assert client.get(f"{API}/auth/me", headers=old).status_code == 401
    assert sign_in(client, email, "Reset789x").status_code == 200


def test_registration_emails_the_code(client, world, monkeypatch):
    sent = []
    monkeypatch.setattr(mailer, "send_mail", lambda to, subject, text, html=None: sent.append((to, subject, text)))
    n = uuid.uuid4().int
    body = {"name": "Mail Test", "email": f"mail{n % 10**8}@test.example.com", "password": "Citizen123",
            "cnic": f"35202-{n % 10**7:07d}-3", "phone": f"0301{n % 10**7:07d}", "consent": True}
    data = client.post(f"{API}/auth/register", json=body).json()
    assert sent and sent[0][0] == body["email"] and data["dev_otp"] in sent[0][2]


def test_registration_fails_cleanly_when_email_cannot_be_sent(client, world, monkeypatch):
    def broken(*a, **k):
        raise mailer.MailError("down")
    monkeypatch.setattr(mailer, "send_mail", broken)
    n = uuid.uuid4().int
    body = {"name": "No Mail", "email": f"nomail{n % 10**8}@test.example.com", "password": "Citizen123",
            "cnic": f"35202-{n % 10**7:07d}-5", "phone": f"0302{n % 10**7:07d}", "consent": True}
    assert client.post(f"{API}/auth/register", json=body).status_code == 503
    monkeypatch.undo()
    assert client.post(f"{API}/auth/register", json=body).status_code == 201    # nothing half-created


def test_deactivated_account_is_signed_out(client, world, h_super):
    email, uid = new_staff(client, h_super, world)
    h = {"Authorization": f"Bearer {sign_in(client, email).json()['access_token']}"}
    time.sleep(1.05)
    assert client.patch(f"{API}/users/{uid}", headers=h_super, json={"is_active": False}).status_code == 200
    assert client.patch(f"{API}/users/{uid}", headers=h_super, json={"is_active": True}).status_code == 200
    assert client.get(f"{API}/auth/me", headers=h).status_code == 401           # re-enabling does not revive tokens


def test_weak_staff_password_rejected(client, world, h_super):
    r = client.post(f"{API}/users", headers=h_super, json={
        "name": "Weak", "email": "weak@test.example.com", "password": "onlyletters", "role": "officer",
        "zone_id": str(world["z1"])})
    assert r.status_code == 422


# ------------------------------------------------------------------ production settings and headers
def test_production_refuses_unsafe_settings():
    unsafe = Settings(_env_file=None, environment="production")
    problems = " ".join(unsafe.production_problems())
    for name in ("JWT_SECRET", "INGEST_TOKEN", "PII_KEY", "OTP_DEV_MODE", "SMTP_HOST", "CORS_ORIGINS"):
        assert name in problems
    assert unsafe.docs_enabled is False
    safe = Settings(_env_file=None, environment="production", jwt_secret="x" * 48, ingest_token="y" * 32,
                    pii_key="k" * 44, otp_dev_mode=False, smtp_host="smtp.example.com",
                    cors_origins="https://ivvsp.example.com")
    assert safe.production_problems() == []
    assert Settings(_env_file=None, environment="development").docs_enabled is True


def test_security_headers(client, world, h_super):
    r = client.get(f"{API}/auth/me", headers=h_super)
    assert r.headers["Content-Security-Policy"].startswith("default-src 'none'")
    assert r.headers["Cache-Control"] == "no-store"
    assert r.headers["X-Frame-Options"] == "DENY" and r.headers["X-Content-Type-Options"] == "nosniff"
    assert "Strict-Transport-Security" not in r.headers                           # only sent over HTTPS
    r = client.get(f"{API}/auth/me", headers={**h_super, "X-Forwarded-Proto": "https"})
    assert r.headers["Strict-Transport-Security"].startswith("max-age=")


def test_login_response_carries_media_token(client, world):
    data = sign_in(client, "officer_a@test.example.com", PASSWORD).json()
    assert data["media_token"] and data["media_token"] != data["access_token"]


# ------------------------------------------------------------------ citizen two-step sign-in by email
@pytest.fixture
def citizen_codes():
    s = get_settings()
    old = s.citizen_login_code
    s.citizen_login_code = True
    yield
    s.citizen_login_code = old


def test_citizen_sign_in_needs_emailed_code(client, world, citizen_codes, monkeypatch):
    sent = []
    monkeypatch.setattr(mailer, "send_mail", lambda to, subject, text, html=None: sent.append((to, subject, text)))
    n = uuid.uuid4().int
    email = f"code{n % 10**8}@test.example.com"
    body = {"name": "Code Citizen", "email": email, "password": "Citizen123",
            "cnic": f"35202-{n % 10**7:07d}-7", "phone": f"0303{n % 10**7:07d}", "consent": True}
    assert client.post(f"{API}/auth/register", json=body).status_code == 201
    # unverified: signing in emails a code, and the code verifies the account
    ch = sign_in(client, email, "Citizen123").json()
    assert ch["mfa_required"] and ch["method"] == "email" and ch["sent_to"].endswith("@test.example.com")
    assert sent[-1][0] == email and ch["dev_otp"] in sent[-1][2]
    assert client.post(f"{API}/auth/mfa/verify", json={"mfa_token": ch["mfa_token"], "code": "000000" if ch["dev_otp"] != "000000" else "111111"}).status_code == 400
    r = client.post(f"{API}/auth/mfa/verify", json={"mfa_token": ch["mfa_token"], "code": ch["dev_otp"]})
    assert r.status_code == 200 and r.json()["user"]["is_verified"]
    # the challenge and the code each work once
    assert client.post(f"{API}/auth/mfa/verify", json={"mfa_token": ch["mfa_token"], "code": ch["dev_otp"]}).status_code == 401
    # verified: every sign-in still asks for a fresh code
    ch2 = sign_in(client, email, "Citizen123").json()
    assert ch2["method"] == "email" and "sign-in code" in sent[-1][1]
    assert client.post(f"{API}/auth/mfa/resend", json={"mfa_token": ch2["mfa_token"]}).status_code == 429   # 30 s wait
    r = client.post(f"{API}/auth/mfa/verify", json={"mfa_token": ch2["mfa_token"], "code": ch2["dev_otp"]})
    assert r.status_code == 200
    # an emailed-code challenge cannot be used to add an authenticator app
    ch3 = sign_in(client, email, "Citizen123").json()
    assert client.post(f"{API}/auth/mfa/setup", json={"mfa_token": ch3["mfa_token"]}).status_code == 400


def test_sign_in_code_email_failure_is_reported(client, world, citizen_codes, monkeypatch):
    h, uid = register_citizen(client)
    def broken(*a, **k):
        raise mailer.MailError("down")
    monkeypatch.setattr(mailer, "send_mail", broken)
    with __import__("ivvsp.db", fromlist=["SessionLocal"]).SessionLocal() as db:
        from ivvsp.models import User
        email = db.get(User, uuid.UUID(uid)).email
    assert sign_in(client, email, "Citizen123").status_code == 503


def test_iphone_media_types_accepted(client, world, h_citizen):
    files = [("files", ("clip.mov", b"\x00\x00\x00\x14ftypqt  ", "video/quicktime"))]
    r = client.post(f"{API}/citizen/reports", headers=h_citizen, files=files,
                    data={"report_type": "suspicious_vehicle", "description": "Car parked for days", "plate": "LEA1856",
                          "lat": "31.51", "lng": "74.34"})
    assert r.status_code == 201, r.text
