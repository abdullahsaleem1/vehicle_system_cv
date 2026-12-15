"""Audit trail writer (FR-08). Rows are append-only; see sql/audit_append_only.sql."""
from __future__ import annotations

import uuid
from typing import Any

from fastapi import Request
from sqlalchemy.orm import Session

from .models import AuditLog, User


def client_ip(request: Request | None) -> str | None:
    if request is None:
        return None
    fwd = request.headers.get("x-forwarded-for")
    if fwd:
        return fwd.split(",")[0].strip()
    return request.client.host if request.client else None


def record(
    db: Session,
    action: str,
    *,
    actor: User | None = None,
    resource_type: str | None = None,
    resource_id: uuid.UUID | str | None = None,
    details: dict[str, Any] | None = None,
    request: Request | None = None,
    actor_role: str | None = None,
) -> AuditLog:
    """Add an audit entry to the current transaction (committed with the caller's change)."""
    entry = AuditLog(
        actor_id=actor.id if actor else None,
        actor_role=(actor.role.value if actor else actor_role),
        action=action,
        resource_type=resource_type,
        resource_id=str(resource_id) if resource_id is not None else None,
        details=_jsonable(details or {}),
        ip_address=client_ip(request),
    )
    db.add(entry)
    return entry


def _jsonable(value: Any) -> Any:
    if isinstance(value, dict):
        return {str(k): _jsonable(v) for k, v in value.items()}
    if isinstance(value, (list, tuple)):
        return [_jsonable(v) for v in value]
    if isinstance(value, (str, int, float, bool)) or value is None:
        return value
    if hasattr(value, "value"):          # enums
        return value.value
    return str(value)
