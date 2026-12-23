"""Messages that leave the platform: phone notifications (FR-04, FR-14) and webhooks to other systems.

They are written to ``outbound_messages`` in the same transaction as the change they report, and sent afterwards by a
background loop. A rolled-back change sends nothing, a slow receiver delays nobody, and a message is not lost when the
receiver or this server is down. A message can arrive twice; webhook receivers should ignore an id they have seen.

Webhook requests are signed: ``X-IVVSP-Signature`` is the hex HMAC-SHA256 of ``<X-IVVSP-Timestamp>.<body>`` with the
webhook's secret. Receivers must check it, and refuse old timestamps.
"""
from __future__ import annotations

import hashlib
import hmac
import ipaddress
import json
import logging
import re
import socket
import time
import uuid
from collections.abc import Iterable
from concurrent.futures import ThreadPoolExecutor
from datetime import datetime, timedelta, timezone
from urllib.parse import urlsplit

import requests
from sqlalchemy import delete, or_, select, update
from sqlalchemy.orm import Session

from . import crypto
from .config import get_settings
from .models import OutboundMessage, Role, User, Webhook, Zone

log = logging.getLogger("ivvsp.outbox")

EVENTS = {
    "alert.created": "A new alert",
    "alert.escalated": "An alert was escalated",
    "complaint.created": "A citizen's traffic complaint",
    "gate.passage": "A vehicle entered or left through a gate",
}
PUSH_TOKEN = re.compile(r"^Expo(nent)?PushToken\[[^\[\]\s]+\]$")
RETRY_AFTER_S = (30, 120, 600, 3600, 6 * 3600)          # after the last one the message is given up
CLAIM_S = 120                                           # a claimed message is free again after this (server crash)
RECEIPT_AFTER = timedelta(minutes=15)
KEEP = timedelta(days=7)
TIMEOUT_S = 5
BATCH = 100                                             # Expo's limit for one request


# --------------------------------------------------------------------------- writing
def push(db: Session, user_ids: Iterable[uuid.UUID], *, title: str, body: str, data: dict) -> None:
    """To the phones of the citizens among these people. Staff use the dashboard, which is told over the WebSocket."""
    if not get_settings().push_enabled:
        return
    for uid, token in db.execute(select(User.id, User.push_token).where(
            User.id.in_(list(user_ids)), User.push_token.is_not(None), User.role == Role.CITIZEN)).all():
        db.add(OutboundMessage(kind="push", user_id=uid, event="notification", payload={
            "to": token, "title": title[:200], "body": body[:500], "data": data, "sound": "default",
            "channelId": "default"}))


def emit(db: Session, event: str, data: dict, *, zone_id: uuid.UUID | None) -> None:
    """To every active webhook that wants this event and covers this zone's society."""
    assert event in EVENTS, event
    society = select(Zone.society_id).where(Zone.id == zone_id).scalar_subquery()
    for hook_id in db.scalars(select(Webhook.id).where(
            Webhook.active.is_(True), Webhook.events.contains([event]),
            or_(Webhook.society_id.is_(None), Webhook.society_id == society))).all():
        queue(db, hook_id, event, data)


def queue(db: Session, hook_id: uuid.UUID, event: str, data: dict) -> OutboundMessage:
    message_id = uuid.uuid4()
    msg = OutboundMessage(id=message_id, kind="webhook", webhook_id=hook_id, event=event, payload=json.loads(json.dumps(
        {"id": message_id, "event": event, "created_at": datetime.now(timezone.utc).isoformat(), "data": data},
        default=lambda v: getattr(v, "value", None) or str(v))))
    db.add(msg)
    return msg


# --------------------------------------------------------------------------- where a webhook may point
def url_problem(url: str) -> str | None:
    """Why this address is refused, or None. Without this, a webhook could be used to reach the server's own network."""
    settings = get_settings()
    parts = urlsplit(url)
    if parts.scheme not in ("https", "http") or not parts.hostname:
        return "Enter a full address that starts with https://"
    if parts.username or parts.password:
        return "Do not put a user name or password in the address"
    if parts.scheme == "http" and not settings.webhook_allow_private:
        return "The address must start with https://"
    try:
        found = {i[4][0] for i in socket.getaddrinfo(parts.hostname, parts.port or 443, type=socket.SOCK_STREAM)}
    except (OSError, ValueError, UnicodeError):
        return "This host name was not found"
    if not settings.webhook_allow_private and any(not ipaddress.ip_address(a.split("%")[0]).is_global for a in found):
        return "This address is on a private network. IVVSP_WEBHOOK_ALLOW_PRIVATE=true allows that"
    return None


def signature(secret: str, timestamp: str, body: bytes) -> str:
    return hmac.new(secret.encode(), timestamp.encode() + b"." + body, hashlib.sha256).hexdigest()


# --------------------------------------------------------------------------- sending
def _post(url: str, **kwargs) -> requests.Response:
    return requests.post(url, timeout=TIMEOUT_S, allow_redirects=False, **kwargs)


def _send_webhook(url: str, secret: str, payload: dict) -> tuple[bool, bool, str]:
    """(delivered, worth retrying, what happened)"""
    problem = url_problem(url)
    if problem:
        return False, True, problem
    body, stamp = json.dumps(payload, ensure_ascii=False).encode(), str(int(time.time()))
    try:
        r = _post(url, data=body, headers={
            "Content-Type": "application/json", "User-Agent": "IVVSP-Webhook/1", "X-IVVSP-Event": payload["event"],
            "X-IVVSP-Delivery": payload["id"], "X-IVVSP-Timestamp": stamp,
            "X-IVVSP-Signature": signature(secret, stamp, body)})
    except requests.RequestException as exc:
        return False, True, type(exc).__name__
    return 200 <= r.status_code < 300, True, f"HTTP {r.status_code}"


def _expo_headers() -> dict:
    token = get_settings().expo_access_token
    return {"Accept": "application/json", **({"Authorization": f"Bearer {token}"} if token else {})}


def _send_pushes(payloads: list[dict]) -> list[tuple[bool, bool, str]]:
    """One result per message; for a delivered one the text is Expo's ticket id."""
    try:
        r = _post(get_settings().expo_push_url + "/send", json=payloads, headers=_expo_headers())
        if r.status_code != 200:
            return [(False, r.status_code == 429 or r.status_code >= 500, f"HTTP {r.status_code}")] * len(payloads)
        tickets = r.json()["data"]
        if len(tickets) != len(payloads):
            raise ValueError("wrong number of tickets")
    except (requests.RequestException, ValueError, KeyError, TypeError) as exc:
        return [(False, True, type(exc).__name__)] * len(payloads)
    out = []
    for t in tickets:
        error = (t.get("details") or {}).get("error") or t.get("message") or "error"
        out.append((True, False, t.get("id") or "") if t.get("status") == "ok"
                   else (False, error == "MessageRateExceeded", error))
    return out


def _forget_token(db: Session, token: str) -> None:
    db.execute(update(User).where(User.push_token == token).values(push_token=None))


def deliver_due(db: Session) -> int:
    """Send what is due. Several servers may run this at once: each message is claimed by one of them."""
    now = datetime.now(timezone.utc)
    claimed = db.scalars(select(OutboundMessage).where(
        OutboundMessage.status == "pending", OutboundMessage.next_attempt_at <= now)
        .order_by(OutboundMessage.next_attempt_at).limit(BATCH).with_for_update(skip_locked=True)).all()
    if not claimed:
        db.rollback()
        return 0
    for m in claimed:
        m.attempts += 1
        m.next_attempt_at = now + timedelta(seconds=CLAIM_S)
    hooks = {h.id: h for h in db.scalars(select(Webhook).where(Webhook.id.in_(
        {m.webhook_id for m in claimed if m.webhook_id}))).all()}
    db.commit()                                         # no lock and no connection is held while sending

    results: dict[uuid.UUID, tuple[bool, bool, str]] = {}
    pushes = [m for m in claimed if m.kind == "push"]
    if pushes:
        results.update(zip([m.id for m in pushes], _send_pushes([m.payload for m in pushes])))
    web = [m for m in claimed if m.kind == "webhook"]
    for m in web:
        if not hooks[m.webhook_id].active:
            results[m.id] = (False, False, "The webhook was turned off")
    web = [m for m in web if m.id not in results]
    if web:
        with ThreadPoolExecutor(max_workers=8) as pool:
            sent = pool.map(lambda m: _send_webhook(
                hooks[m.webhook_id].url, crypto.decrypt(hooks[m.webhook_id].secret_enc), m.payload), web)
            results.update(zip([m.id for m in web], sent))

    now = datetime.now(timezone.utc)
    for m in claimed:
        ok, retry, text = results[m.id]
        if ok:
            m.status, m.sent_at, m.last_error = "sent", now, None
            m.receipt_id = (text or None) if m.kind == "push" else None
        elif retry and m.attempts <= len(RETRY_AFTER_S):
            m.last_error, m.next_attempt_at = text[:300], now + timedelta(seconds=RETRY_AFTER_S[m.attempts - 1])
        else:
            m.status, m.last_error = "failed", text[:300]
            if text == "DeviceNotRegistered":
                _forget_token(db, m.payload["to"])
    db.commit()
    return len(claimed)


def check_receipts(db: Session) -> None:
    """Expo reports a phone that no longer has the app some minutes later. Stop sending to it."""
    rows = db.scalars(select(OutboundMessage).where(
        OutboundMessage.receipt_id.is_not(None), OutboundMessage.sent_at < datetime.now(timezone.utc) - RECEIPT_AFTER)
        .limit(300).with_for_update(skip_locked=True)).all()
    if not rows:
        return
    try:
        r = _post(get_settings().expo_push_url + "/getReceipts", json={"ids": [m.receipt_id for m in rows]},
                  headers=_expo_headers())
        receipts = r.json()["data"] if r.status_code == 200 else None
    except (requests.RequestException, ValueError, KeyError, TypeError):
        receipts = None
    if receipts is None:
        db.rollback()                                   # asked again on the next round
        return
    for m in rows:
        got = receipts.get(m.receipt_id) or {}
        m.receipt_id = None
        if got.get("status") == "error":
            m.status, m.last_error = "failed", str((got.get("details") or {}).get("error") or got.get("message"))[:300]
            if m.last_error == "DeviceNotRegistered":
                _forget_token(db, m.payload["to"])
    db.commit()


def purge(db: Session) -> None:
    db.execute(delete(OutboundMessage).where(OutboundMessage.created_at < datetime.now(timezone.utc) - KEEP))
