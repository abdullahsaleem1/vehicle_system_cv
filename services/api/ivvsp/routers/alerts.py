"""FR-04: alert listing and lifecycle actions (acknowledge, escalate, dismiss, assign, link to case)."""
from __future__ import annotations

import uuid
from datetime import datetime, timezone

from fastapi import APIRouter, Depends, HTTPException, Query, Request, status
from sqlalchemy import func, select
from sqlalchemy.orm import Session

from .. import audit, sos
from ..common import normalize_plate, paginate
from ..db import DB
from ..deps import ASSIGNABLE_ROLES, can, ensure_assignee_zone, ensure_zone_access, load_access, require, zone_scope
from ..logic import _json, alert_dict, escalate, notify
from ..models import (
    Alert,
    AlertStatus,
    AlertType,
    Case,
    CaseLink,
    CaseNote,
    Severity,
    User,
)
from ..realtime import hub
from ..schemas import AlertAction, AlertOut

router = APIRouter(prefix="/api/v1/alerts", tags=["Alerts"])

TRANSITIONS = {
    "acknowledge": ({AlertStatus.NEW, AlertStatus.ESCALATED}, AlertStatus.ACKNOWLEDGED),
    "escalate": ({AlertStatus.NEW, AlertStatus.ACKNOWLEDGED}, AlertStatus.ESCALATED),
    "dismiss": ({AlertStatus.NEW, AlertStatus.ACKNOWLEDGED, AlertStatus.ESCALATED}, AlertStatus.CLOSED),
    "close": ({AlertStatus.NEW, AlertStatus.ACKNOWLEDGED, AlertStatus.ESCALATED}, AlertStatus.CLOSED),
}


@router.get("", summary="List alerts with filters")
def list_alerts(
    status_: AlertStatus | None = Query(None, alias="status"), alert_type: AlertType | None = None,
    severity: Severity | None = None, plate: str | None = None, zone_id: uuid.UUID | None = None,
    open_only: bool = False, page: int = 1, page_size: int = Query(25, le=200),
    user: User = Depends(require("alerts.view")), db: Session = DB,
):
    stmt = select(Alert).order_by(Alert.created_at.desc())
    scope = zone_scope(user)
    if scope is not None:
        stmt = stmt.where(Alert.zone_id.in_(scope))
    if status_:
        stmt = stmt.where(Alert.status == status_)
    if open_only:
        stmt = stmt.where(Alert.status != AlertStatus.CLOSED)
    if alert_type:
        stmt = stmt.where(Alert.alert_type == alert_type)
    if severity:
        stmt = stmt.where(Alert.severity == severity)
    if plate:
        stmt = stmt.where(Alert.plate == normalize_plate(plate))
    if zone_id:
        stmt = stmt.where(Alert.zone_id == zone_id)
    return paginate(db, stmt, page, page_size, alert_dict)


@router.get("/counts", summary="Open alert counts by severity (for the badge)")
def alert_counts(user: User = Depends(require("alerts.view")), db: Session = DB):
    stmt = select(Alert.severity, func.count()).where(Alert.status != AlertStatus.CLOSED).group_by(Alert.severity)
    scope = zone_scope(user)
    if scope is not None:
        stmt = stmt.where(Alert.zone_id.in_(scope))
    counts = {s.value: 0 for s in Severity}
    for sev, n in db.execute(stmt).all():
        counts[sev.value] = n
    counts["total"] = sum(counts.values())
    return counts


@router.get("/{alert_id}", response_model=AlertOut)
def get_alert(alert_id: uuid.UUID, user: User = Depends(require("alerts.view")), db: Session = DB):
    a = db.get(Alert, alert_id)
    if a is None:
        raise HTTPException(status.HTTP_404_NOT_FOUND, "Alert not found")
    ensure_zone_access(user, a.zone_id)
    return alert_dict(a)


@router.post("/{alert_id}/actions", response_model=AlertOut, summary="Apply an action to an alert")
def act_on_alert(alert_id: uuid.UUID, body: AlertAction, request: Request, user: User = Depends(require("alerts.act")),
                 db: Session = DB):
    a = db.get(Alert, alert_id)
    if a is None:
        raise HTTPException(status.HTTP_404_NOT_FOUND, "Alert not found")
    ensure_zone_access(user, a.zone_id)
    before = a.status
    if body.action in TRANSITIONS:
        allowed, target = TRANSITIONS[body.action]
        if a.status not in allowed:
            raise HTTPException(status.HTTP_409_CONFLICT, f"Cannot {body.action} an alert that is {a.status.value}")
        if target == AlertStatus.ESCALATED:
            escalate(db, [a], note=body.note, actor=user)
        a.status = target
        if target == AlertStatus.CLOSED:
            a.resolved_at = datetime.now(timezone.utc)
    elif body.action == "assign":
        if not can(user, "cases.manage"):
            raise HTTPException(status.HTTP_403_FORBIDDEN, "Your role cannot assign alerts")
        officer = db.get(User, body.assigned_to) if body.assigned_to else None
        if officer is None or officer.role not in ASSIGNABLE_ROLES:
            raise HTTPException(status.HTTP_422_UNPROCESSABLE_CONTENT, "assigned_to must be an officer or zone admin")
        load_access(db, officer)
        if a.zone_id is not None:
            ensure_assignee_zone(officer, a.zone_id)
        a.assigned_to = officer.id
        notify(db, {officer.id}, kind="alert_assigned", title=f"Alert assigned to you: {a.title}",
               body=a.title, ref_type="alert", ref_id=a.id)
    elif body.action == "link_case":
        case = db.get(Case, body.case_id) if body.case_id else None
        if case is None:
            raise HTTPException(status.HTTP_404_NOT_FOUND, "Case not found")
        ensure_zone_access(user, case.zone_id)
        a.case_id = case.id
        if a.status == AlertStatus.NEW:
            a.status = AlertStatus.ACKNOWLEDGED
        if db.scalar(select(CaseLink.id).where(CaseLink.case_id == case.id, CaseLink.target_type == "alert",
                                               CaseLink.target_id == a.id)) is None:
            db.add(CaseLink(case_id=case.id, target_type="alert", target_id=a.id, linked_by=user.id, note=body.note))
            db.add(CaseNote(case_id=case.id, author_id=user.id, kind="link", body=f"Linked alert: {a.title}"))
    if a.alert_type == AlertType.SOS:
        sos.follow_alert(db, a, user, body.note)
    a.admin_action = f"{body.action} by {user.name}" + (f": {body.note}" if body.note else "")
    audit.record(db, f"alert.{body.action}", actor=user, resource_type="alert", resource_id=a.id,
                 details={"from": before.value, "to": a.status.value, "note": body.note,
                          "case_id": body.case_id, "assigned_to": body.assigned_to}, request=request)
    db.commit()
    data = alert_dict(a)
    hub.publish("alert.updated", _json(data), zone_id=a.zone_id)
    return data
