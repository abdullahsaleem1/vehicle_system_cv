"""Black-box test design: each test below is one row of a table in Chapter 5 of the final report.

Equivalence partitioning and boundary values (plates, passwords, sign-in codes, uploads, text, years, lockout),
the case-closing decision table, and state transition testing of the case life cycle (every from/to pair).
"""
import io
import uuid

import pytest
from conftest import jpeg_file, register_citizen

from ivvsp import mfa
from ivvsp.config import get_settings

API = "/api/v1"


# ------------------------------------------------------------------ EP + BVA: plate format (FR-10)
@pytest.mark.parametrize("plate, ok", [
    ("L1", True),                 # lower bound: 1 letter, 1 digit
    ("LEA1856", True),            # typical
    ("lea-1856", True),           # lower case and dash are normalised
    ("ABCD123456", True),         # upper bound: 4 letters, 6 digits
    ("ABCDE1", False),            # 5 letters: above the letter bound
    ("A1234567", False),          # 7 digits: above the digit bound
    ("LEA", False),               # letters only
    ("1856", False),              # digits only
    ("1856LEA", False),           # digits before letters
])
def test_ep_bva_plate_format(client, h_citizen, plate, ok):
    r = client.get(f"{API}/citizen/vehicle-status/{plate}", headers=h_citizen)
    assert r.status_code == (200 if ok else 422), r.text


# ------------------------------------------------------------------ EP + BVA: password rule (FR-01)
def _register(client, password):
    n = uuid.uuid4().int
    return client.post(f"{API}/auth/register", json={
        "name": "Boundary Test", "email": f"bva{n % 10**9}@test.example.com", "password": password,
        "cnic": f"35201-{n % 10**7:07d}-3", "phone": f"0301{n % 10**7:07d}", "consent": True})


@pytest.mark.parametrize("password, ok", [
    ("Abcdef1", False),           # 7 characters: just below the minimum
    ("Abcdefg1", True),           # 8 characters: the minimum
    ("A1" + "b" * 126, True),     # 128 characters: the maximum
    ("A1" + "b" * 127, False),    # 129 characters: just above the maximum
    ("Abcdefgh", False),          # no digit
    ("12345678", False),          # no letter
])
def test_ep_bva_password(client, world, password, ok):
    assert _register(client, password).status_code == (201 if ok else 422)


# ------------------------------------------------------------------ BVA: authenticator code (FR-01)
def test_bva_totp_code_length_and_clock_drift():
    secret = mfa.new_secret()
    now = 1_800_000_000.0
    step = mfa.current_step(now)
    code = mfa.code_at(secret, now)
    assert mfa.verify(secret, code[:5], now=now) is None                       # 5 digits
    assert mfa.verify(secret, code, now=now) == step                           # 6 digits
    assert mfa.verify(secret, code + "0", now=now) is None                     # 7 digits
    assert mfa.verify(secret, mfa.code_at(secret, now - 30), now=now) == step - 1   # one step old: accepted
    assert mfa.verify(secret, mfa.code_at(secret, now - 60), now=now) is None       # two steps old: refused
    assert mfa.verify(secret, code, last_step=step, now=now) is None           # replay of a used code
    # basis paths of mfa.verify (report Table "Basis paths of mfa.verify")
    assert mfa.verify(secret, "", now=now) is None                             # B1 empty
    assert mfa.verify(secret, "12a45", now=now) is None                        # B2 non-digit removed, too short
    assert mfa.verify(secret, code, last_step=step - 1, now=now) == step       # B7 earlier step skipped, later matches
    assert mfa.verify(secret, mfa.code_at(secret, now - 30), last_step=step - 5, now=now) == step - 1   # B8


# ------------------------------------------------------------------ BVA: lockout threshold (FR-01)
def test_bva_lockout_threshold(client, world, h_super):
    limit = get_settings().login_max_failures
    email = f"lock{uuid.uuid4().hex[:8]}@test.example.com"
    assert client.post(f"{API}/users", headers=h_super, json={
        "name": "Lockout Test", "email": email, "password": "Officer123", "role": "officer",
        "zone_id": str(world["z1"])}).status_code == 201
    sign_in = lambda pw: client.post(f"{API}/auth/login", json={"email": email, "password": pw})  # noqa: E731
    for _ in range(limit - 2):
        assert sign_in("Wrong1234").status_code == 401
    assert sign_in("Wrong1234").status_code == 401               # failure limit-1: still allowed to try
    assert sign_in("Officer123").status_code == 200              # a correct password resets the counter
    for _ in range(limit - 1):
        assert sign_in("Wrong1234").status_code == 401
    assert sign_in("Wrong1234").status_code == 429               # failure number `limit`: locked


# ------------------------------------------------------------------ BVA: report evidence count and text (FR-12)
def _report(client, h, n_files, description="White car circling the market for an hour"):
    files = [("files", jpeg_file(f"p{i}.jpg")) for i in range(n_files)]
    return client.post(f"{API}/citizen/reports", headers=h, files=files or None, data={
        "report_type": "suspicious_vehicle", "plate": "LEC7001", "description": description,
        "lat": "31.515", "lng": "74.345"})


@pytest.mark.parametrize("n_files, ok", [(0, True), (1, True), (5, True), (6, False)])
def test_bva_report_file_count(client, h_citizen, n_files, ok):
    assert _report(client, h_citizen, n_files).status_code == (201 if ok else 422)


@pytest.mark.parametrize("description, ok", [("abcd", False), ("abcde", True)])
def test_bva_report_description_length(client, h_citizen, description, ok):
    assert _report(client, h_citizen, 1, description).status_code == (201 if ok else 422)


def test_ep_report_file_type(client, h_citizen):
    r = client.post(f"{API}/citizen/reports", headers=h_citizen,
                    files=[("files", ("tool.exe", io.BytesIO(b"MZ\x90\x00"), "application/octet-stream"))],
                    data={"report_type": "suspicious_vehicle", "plate": "LEC7002", "description": "Executable upload",
                          "lat": "31.515", "lng": "74.345"})
    assert r.status_code == 415


# ------------------------------------------------------------------ BVA: vehicle year (FR-14)
@pytest.mark.parametrize("year, ok", [(1949, False), (1950, True), (2100, True), (2101, False)])
def test_bva_vehicle_year(client, world, year, ok):
    h, _ = register_citizen(client)
    r = client.post(f"{API}/citizen/vehicles", headers=h, data={"plate": f"LED{year}", "year": str(year)},
                    files={"document": jpeg_file("reg.jpg")})
    assert r.status_code == (201 if ok else 422), r.text


# ------------------------------------------------------------------ case helpers
def _new_case(client, h_zadmin, officer_id):
    r = client.post(f"{API}/cases", headers=h_zadmin, json={
        "title": "Test design case", "case_type": "other", "description": "Created by the test design suite",
        "priority": "low", "assigned_to": officer_id})
    assert r.status_code == 201, r.text
    return r.json()["id"]


def _move(client, h, cid, status, notes="Closed by the test design suite"):
    body = {"status": status}
    if status == "closed":
        body["resolution_notes"] = notes
    return client.post(f"{API}/cases/{cid}/status", headers=h, json=body)


PATH_TO = {"open": [], "in_progress": ["in_progress"], "under_review": ["in_progress", "under_review"],
           "closed": ["closed"]}


def _case_in(client, h, officer_id, state):
    cid = _new_case(client, h, officer_id)
    for st in PATH_TO[state]:
        assert _move(client, h, cid, st).status_code == 200
    return cid


# ------------------------------------------------------------------ state transition testing (FR-05)
ALLOWED = {("open", "in_progress"), ("open", "closed"), ("in_progress", "under_review"),
           ("under_review", "in_progress"), ("under_review", "closed"), ("closed", "in_progress")}
STATES = ["open", "in_progress", "under_review", "closed"]


@pytest.mark.parametrize("src", STATES)
@pytest.mark.parametrize("dst", STATES)
def test_state_transitions_of_a_case(client, world, h_zadmin_a, src, dst):
    cid = _case_in(client, h_zadmin_a, str(world["users"]["officer_a"]), src)
    r = _move(client, h_zadmin_a, cid, dst)
    assert r.status_code == (200 if (src, dst) in ALLOWED else 409), r.text


# ------------------------------------------------------------------ decision table: closing a case (FR-05)
@pytest.mark.parametrize("rule, from_state, role, notes, expected", [
    ("R1", "under_review", "admin", True, 200),
    ("R2", "under_review", "admin", False, 422),
    ("R3", "under_review", "officer", True, 403),
    ("R4", "under_review", "officer", False, 403),
    ("R5", "in_progress", "admin", True, 409),
    ("R6", "in_progress", "officer", True, 409),
])
def test_decision_table_close_case(client, world, h_zadmin_a, h_officer_a, rule, from_state, role, notes, expected):
    cid = _case_in(client, h_zadmin_a, str(world["users"]["officer_a"]), from_state)
    h = h_zadmin_a if role == "admin" else h_officer_a
    body = {"status": "closed"}
    if notes:
        body["resolution_notes"] = "Vehicle recovered"
    r = client.post(f"{API}/cases/{cid}/status", headers=h, json=body)
    assert r.status_code == expected, (rule, r.text)
