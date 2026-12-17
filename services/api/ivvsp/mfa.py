"""Two-factor sign-in for staff (NFR-06): time-based one-time codes (TOTP, RFC 6238).

Works with any authenticator app (Google Authenticator, Microsoft Authenticator, Authy, 2FAS):
the app and the server share a secret and both derive a 6-digit code from the current
30-second time step, so no SMS or internet connection is needed. Recovery codes cover a
lost phone; each works once.
"""
from __future__ import annotations

import base64
import hashlib
import hmac
import secrets
import struct
import time
from urllib.parse import quote

from .config import get_settings

DIGITS = 6
PERIOD = 30
DRIFT_STEPS = 1          # accept the previous and next code too (phone clocks drift)
RECOVERY_CODES = 8
_RECOVERY_ALPHABET = "ABCDEFGHJKLMNPQRSTUVWXYZ23456789"   # no 0/O or 1/I: read aloud or typed from paper


def new_secret() -> str:
    """160-bit shared secret, base32 as authenticator apps expect."""
    return base64.b32encode(secrets.token_bytes(20)).decode("ascii").rstrip("=")


def _code(secret: str, step: int) -> str:
    key = base64.b32decode(secret + "=" * (-len(secret) % 8), casefold=True)
    digest = hmac.new(key, struct.pack(">Q", step), hashlib.sha1).digest()
    offset = digest[-1] & 0x0F
    value = struct.unpack(">I", digest[offset:offset + 4])[0] & 0x7FFFFFFF
    return f"{value % 10 ** DIGITS:0{DIGITS}d}"


def current_step(now: float | None = None) -> int:
    return int((time.time() if now is None else now) // PERIOD)


def code_at(secret: str, now: float | None = None) -> str:
    return _code(secret, current_step(now))


def verify(secret: str, code: str, last_step: int | None = None, now: float | None = None) -> int | None:
    """Return the matched time step, or None. A step at or before ``last_step`` was already
    used and is refused, so a code seen over someone's shoulder cannot be replayed."""
    code = "".join(ch for ch in str(code) if ch.isdigit())
    if len(code) != DIGITS:
        return None
    step = current_step(now)
    for s in range(step - DRIFT_STEPS, step + DRIFT_STEPS + 1):
        if last_step is not None and s <= last_step:
            continue
        if hmac.compare_digest(_code(secret, s), code):
            return s
    return None


def provisioning_uri(secret: str, account: str, issuer: str = "IVVSP") -> str:
    """otpauth:// link that the dashboard shows as a QR code."""
    label = quote(f"{issuer}:{account}")
    return (f"otpauth://totp/{label}?secret={secret}&issuer={quote(issuer)}"
            f"&algorithm=SHA1&digits={DIGITS}&period={PERIOD}")


def _norm_recovery(code: str) -> str:
    return "".join(ch for ch in str(code).upper() if ch.isalnum())


def hash_recovery(code: str) -> str:
    return hmac.new(get_settings().jwt_secret.encode(), b"recovery:" + _norm_recovery(code).encode(),
                    hashlib.sha256).hexdigest()


def new_recovery_codes() -> tuple[list[str], list[str]]:
    """(codes shown to the user once, hashes stored)."""
    codes = []
    for _ in range(RECOVERY_CODES):
        raw = "".join(secrets.choice(_RECOVERY_ALPHABET) for _ in range(10))
        codes.append(f"{raw[:5]}-{raw[5:]}")
    return codes, [hash_recovery(c) for c in codes]


def use_recovery(stored: list[str] | None, code: str) -> list[str] | None:
    """If ``code`` matches a stored recovery code, return the list without it; otherwise None."""
    if not stored or len(_norm_recovery(code)) != 10:
        return None
    h = hash_recovery(code)
    for item in stored:
        if hmac.compare_digest(item, h):
            return [x for x in stored if x != item]
    return None
