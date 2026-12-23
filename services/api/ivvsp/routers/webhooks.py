"""Webhooks: signed event messages to other systems, such as a traffic authority's portal."""
from __future__ import annotations

import secrets
import uuid

from fastapi import APIRouter, Depends, HTTPException, Request, status
from sqlalchemy import func, select
from sqlalchemy.orm import Session

from .. import audit, crypto, outbox
from ..db import DB
from ..deps import require
from ..models import OutboundMessage, Society, User, Webhook
from ..schemas import Message, WebhookCreated, WebhookDelivery, WebhookIn, WebhookOut, WebhookUpdate

router = APIRouter(prefix="/api/v1/webhooks", tags=["Webhooks"])
manager = require("webhooks.manage")


def _check(db: Session, fields: dict) -> None:
    unknown = set(fields.get("events") or []) - set(outbox.EVENTS)
    if unknown:
        raise HTTPException(status.HTTP_422_UNPROCESSABLE_CONTENT, f"Unknown events: {', '.join(sorted(unknown))}")
    if fields.get("society_id") and db.get(Society, fields["society_id"]) is None:
        raise HTTPException(status.HTTP_404_NOT_FOUND, "Society not found")
    problem = outbox.url_problem(fields["url"]) if fields.get("url") else None
    if problem:
        raise HTTPException(status.HTTP_422_UNPROCESSABLE_CONTENT, problem)


def _get(db: Session, hook_id: uuid.UUID) -> Webhook:
    hook = db.get(Webhook, hook_id)
    if hook is None:
        raise HTTPException(status.HTTP_404_NOT_FOUND, "Webhook not found")
    return hook


def _out(db: Session, hook: Webhook) -> WebhookOut:
    out = WebhookOut.model_validate(hook)
    counts = dict(db.execute(select(OutboundMessage.status, func.count()).where(
        OutboundMessage.webhook_id == hook.id).group_by(OutboundMessage.status)).all())
    out.sent, out.failed, out.waiting = (counts.get(k, 0) for k in ("sent", "failed", "pending"))
    return out


@router.get("/events", summary="Events a webhook can receive")
def list_events(_: User = Depends(manager)) -> dict[str, str]:
    return outbox.EVENTS


@router.get("", response_model=list[WebhookOut])
def list_webhooks(_: User = Depends(manager), db: Session = DB):
    return [_out(db, h) for h in db.scalars(select(Webhook).order_by(Webhook.created_at)).all()]


@router.post("", response_model=WebhookCreated, status_code=201, summary="Add a webhook (the secret is shown once)")
def create_webhook(body: WebhookIn, request: Request, user: User = Depends(manager), db: Session = DB):
    fields = body.model_dump()
    _check(db, fields)
    secret = secrets.token_urlsafe(32)
    hook = Webhook(**fields, secret_enc=crypto.encrypt(secret), created_by=user.id)
    db.add(hook)
    db.flush()
    audit.record(db, "webhook.created", actor=user, resource_type="webhook", resource_id=hook.id,
                 details={"name": hook.name, "url": hook.url, "events": hook.events}, request=request)
    db.commit()
    return WebhookCreated(**_out(db, hook).model_dump(), secret=secret)


@router.patch("/{hook_id}", response_model=WebhookOut)
def update_webhook(hook_id: uuid.UUID, body: WebhookUpdate, request: Request, user: User = Depends(manager),
                   db: Session = DB):
    hook, fields = _get(db, hook_id), body.model_dump(exclude_unset=True)
    if any(fields.get(k, "") is None for k in ("name", "url", "events", "active")):
        raise HTTPException(status.HTTP_422_UNPROCESSABLE_CONTENT, "Only the society may be empty")
    _check(db, fields)
    for k, v in fields.items():
        setattr(hook, k, v)
    audit.record(db, "webhook.updated", actor=user, resource_type="webhook", resource_id=hook.id, details=fields,
                 request=request)
    db.commit()
    return _out(db, hook)


@router.delete("/{hook_id}", response_model=Message)
def delete_webhook(hook_id: uuid.UUID, request: Request, user: User = Depends(manager), db: Session = DB):
    hook = _get(db, hook_id)
    audit.record(db, "webhook.deleted", actor=user, resource_type="webhook", resource_id=hook.id,
                 details={"name": hook.name, "url": hook.url}, request=request)
    db.delete(hook)
    db.commit()
    return Message(detail="Webhook deleted")


@router.post("/{hook_id}/test", response_model=WebhookDelivery, summary="Queue a test message")
def test_webhook(hook_id: uuid.UUID, user: User = Depends(manager), db: Session = DB):
    hook = _get(db, hook_id)
    if not hook.active:
        raise HTTPException(status.HTTP_409_CONFLICT, "Turn the webhook on first")
    msg = outbox.queue(db, hook.id, "test", {"message": "Test from IVVSP", "sent_by": user.name})
    db.commit()
    return msg


@router.get("/{hook_id}/deliveries", response_model=list[WebhookDelivery], summary="Latest messages and their results")
def deliveries(hook_id: uuid.UUID, _: User = Depends(manager), db: Session = DB):
    _get(db, hook_id)
    return db.scalars(select(OutboundMessage).where(OutboundMessage.webhook_id == hook_id)
                      .order_by(OutboundMessage.created_at.desc()).limit(50)).all()
