"""Field-level encryption for personally identifiable information (NFR-24).

* ``encrypt`` / ``decrypt``: AES-256-GCM, stored as ``v1:<base64(nonce|ciphertext)>``.
* ``blind_index``: keyed HMAC-SHA256 of a normalised value, so encrypted fields such as
  phone or CNIC can still be checked for uniqueness and looked up without decrypting.
* ``mask_*``: display helpers for field anonymisation (FR-07).
"""
from __future__ import annotations

import base64
import hashlib
import hmac
import os
import re
from functools import lru_cache

from cryptography.hazmat.primitives.ciphers.aead import AESGCM
from cryptography.hazmat.primitives.hashes import SHA256
from cryptography.hazmat.primitives.kdf.hkdf import HKDF

from .config import get_settings

_PREFIX = "v1:"


@lru_cache
def _keys() -> tuple[bytes, bytes]:
    raw = get_settings().pii_key
    if not raw:
        raise RuntimeError("IVVSP_PII_KEY is not set. Run scripts/init_env.py to create services/api/.env.")
    master = base64.b64decode(raw)
    if len(master) != 32:
        raise RuntimeError("IVVSP_PII_KEY must be base64 of exactly 32 bytes (AES-256).")
    enc = HKDF(algorithm=SHA256(), length=32, salt=None, info=b"ivvsp-pii-enc").derive(master)
    idx = HKDF(algorithm=SHA256(), length=32, salt=None, info=b"ivvsp-pii-index").derive(master)
    return enc, idx


def encrypt(value: str | None) -> str | None:
    if value is None:
        return None
    nonce = os.urandom(12)
    ct = AESGCM(_keys()[0]).encrypt(nonce, value.encode("utf-8"), None)
    return _PREFIX + base64.b64encode(nonce + ct).decode("ascii")


def decrypt(token: str | None) -> str | None:
    if token is None:
        return None
    if not token.startswith(_PREFIX):
        raise ValueError("Unknown ciphertext format")
    blob = base64.b64decode(token[len(_PREFIX):])
    return AESGCM(_keys()[0]).decrypt(blob[:12], blob[12:], None).decode("utf-8")


def normalise(value: str) -> str:
    return re.sub(r"[^0-9A-Za-z]", "", value).upper()


def blind_index(value: str | None) -> str | None:
    if value is None:
        return None
    return hmac.new(_keys()[1], normalise(value).encode("utf-8"), hashlib.sha256).hexdigest()


def mask_cnic(cnic: str | None) -> str | None:
    if not cnic:
        return cnic
    digits = normalise(cnic)
    return f"{digits[:5]}-*******-{digits[-1]}" if len(digits) == 13 else "*" * len(digits)


def mask_phone(phone: str | None) -> str | None:
    if not phone:
        return phone
    return phone[:4] + "*" * max(len(phone) - 6, 0) + phone[-2:]


def mask_name(name: str) -> str:
    """``Hira Tariq`` becomes ``H*** T.``, as the console shows it."""
    first, *rest = name.split() or [""]
    return " ".join([first[:1] + "***", *(w[0] + "." for w in rest)])
