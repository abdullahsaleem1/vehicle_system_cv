"""Incidents: what happened, where and when, and the vehicles that were near."""
from __future__ import annotations

import uuid
from datetime import datetime, timedelta, timezone

from fastapi import APIRouter, Depends, HTTPException, Query, Request, status
from sqlalchemy import select
from sqlalchemy.orm import Session

from .. import audit, incidents
from ..common import make_reference, paginate, zone_for_point
from ..db import DB
from ..deps import can, ensure_zone_access, require, zone_scope
from ..models import Case, CaseType, Detection, Incident, IncidentKind, User
from ..schemas import CaseIn, CaseOut, IncidentCaseIn, IncidentIn, IncidentOut, IncidentUpdate, IncidentVehicles
from .cases import _case_out, _link, create_case

router = APIRouter(prefix="/api/v1/incidents", tags=["Incidents"])

CASE_TYPES = {IncidentKind.THEFT: CaseType.VEHICLE_THEFT, IncidentKind.HIT_AND_RUN: CaseType.TRAFFIC_OFFENCE,
              IncidentKind.ACCIDENT: CaseType.TRAFFIC_OFFENCE}


def _out(db: Session, i: Incident) -> dict:
    data = IncidentOut.model_validate(i).model_dump()
    data["created_by_name"] = db.scalar(select(User.name).where(User.id == i.created_by)) if i.created_by else None
    data["case_number"] = db.scalar(select(Case.case_number).where(Case.id == i.case_id)) if i.case_id else None
    return data


def _get(db: Session, user: User, incident_id: uuid.UUID) -> Incident:
    i = db.get(Incident, incident_id)
    if i is None:
        raise HTTPException(status.HTTP_404_NOT_FOUND, "Incident not found")
    ensure_zone_access(user, i.zone_id)
    return i


def _past(when: datetime) -> datetime:
    when = when if when.tzinfo else when.replace(tzinfo=timezone.utc)
    if when > datetime.now(timezone.utc) + timedelta(minutes=2):
        raise HTTPException(status.HTTP_422_UNPROCESSABLE_CONTENT, "The time of the incident is in the future")
    return when


@router.get("", summary="Incidents, newest first")
def list_incidents(page: int = 1, page_size: int = Query(25, le=200), kind: IncidentKind | None = None,
                   user: User = Depends(require("vehicles.search")), db: Session = DB):
    stmt = select(Incident).order_by(Incident.occurred_at.desc())
    scope = zone_scope(user)
    if scope is not None:
        stmt = stmt.where(Incident.zone_id.in_(scope))
    if kind:
        stmt = stmt.where(Incident.kind == kind)
    return paginate(db, stmt, page, page_size, lambda i: _out(db, i))


@router.post("", response_model=IncidentOut, status_code=201, summary="Record an incident")
def create_incident(body: IncidentIn, request: Request, user: User = Depends(require("vehicles.search")), db: Session = DB):
    zone_id = zone_for_point(db, body.lat, body.lng)
    ensure_zone_access(user, zone_id)
    i = Incident(reference=make_reference("INC"), kind=body.kind, occurred_at=_past(body.occurred_at), lat=body.lat,
                 lng=body.lng, address=body.address, description=body.description.strip(), zone_id=zone_id, created_by=user.id)
    db.add(i)
    db.flush()
    audit.record(db, "incident.created", actor=user, resource_type="incident", resource_id=i.id,
                 details={"reference": i.reference, "kind": i.kind.value}, request=request)
    db.commit()
    return _out(db, i)


@router.get("/{incident_id}", response_model=IncidentOut)
def get_incident(incident_id: uuid.UUID, user: User = Depends(require("vehicles.search")), db: Session = DB):
    return _out(db, _get(db, user, incident_id))


@router.patch("/{incident_id}", response_model=IncidentOut, summary="Correct the place, the time or the text")
def update_incident(incident_id: uuid.UUID, body: IncidentUpdate, request: Request,
                    user: User = Depends(require("vehicles.search")), db: Session = DB):
    i = _get(db, user, incident_id)
    changes = {k: v for k, v in body.model_dump(exclude_unset=True).items() if v is not None or k == "address"}
    if "occurred_at" in changes:
        changes["occurred_at"] = _past(changes["occurred_at"])
    for k, v in changes.items():
        setattr(i, k, v)
    if {"lat", "lng"} & set(changes):
        i.zone_id = zone_for_point(db, i.lat, i.lng)
        ensure_zone_access(user, i.zone_id)
    audit.record(db, "incident.updated", actor=user, resource_type="incident", resource_id=i.id,
                 details={"reference": i.reference, "changed": sorted(changes)}, request=request)
    db.commit()
    return _out(db, i)


@router.get("/{incident_id}/vehicles", response_model=IncidentVehicles,
            summary="Vehicles that were near, the ones to look at first on top")
def incident_vehicles(incident_id: uuid.UUID, request: Request,
                      radius_m: int = Query(500, ge=50, le=5000), minutes_before: int = Query(30, ge=0, le=720),
                      minutes_after: int = Query(30, ge=0, le=720),
                      looks: str | None = Query(None, max_length=200, description='What a witness saw, such as "white Civic"'),
                      user: User = Depends(require("vehicles.search")), db: Session = DB):
    i = _get(db, user, incident_id)
    found = incidents.search(db, i, radius_m=radius_m, before=timedelta(minutes=minutes_before),
                             after=timedelta(minutes=minutes_after), looks=looks, scope=zone_scope(user))
    audit.record(db, "incident.searched", actor=user, resource_type="incident", resource_id=i.id,
                 details={"reference": i.reference, "radius_m": radius_m, "minutes": [minutes_before, minutes_after],
                          "looks": looks, "vehicles": found["vehicles_found"]}, request=request)
    db.commit()
    return found


@router.post("/{incident_id}/case", response_model=CaseOut, status_code=201,
             summary="Open a case with the chosen vehicles, or add them to the incident's open case")
def open_case(incident_id: uuid.UUID, body: IncidentCaseIn, request: Request, user: User = Depends(require("cases.manage")),
              db: Session = DB):
    if not can(user, "vehicles.search"):
        raise HTTPException(status.HTTP_403_FORBIDDEN, "Your role is not allowed to perform this action")
    i = _get(db, user, incident_id)
    for d in body.detection_ids:                             # before the case exists, so that a bad id leaves nothing behind
        det = db.get(Detection, d)
        if det is None:
            raise HTTPException(status.HTTP_404_NOT_FOUND, f"Detection {d} not found")
        ensure_zone_access(user, det.zone_id)
    case = db.get(Case, i.case_id) if i.case_id else None
    if case is None or case.closed_at is not None or case.archived_at is not None:
        where = f" at {i.address}" if i.address else ""
        made = create_case(CaseIn(title=f"{i.kind.value.replace('_', ' ').capitalize()}{where}"[:200],
                                  case_type=CASE_TYPES.get(i.kind, CaseType.OTHER), priority=body.priority,
                                  description=f"{i.reference}: {i.description}", zone_id=i.zone_id,
                                  assigned_to=body.assigned_to), request, user, db)
        case = db.get(Case, made["id"])
        i.case_id = case.id
    for d in body.detection_ids:
        _link(db, user, case, "detection", d, f"Near {i.reference}")
    audit.record(db, "incident.case", actor=user, resource_type="incident", resource_id=i.id,
                 details={"reference": i.reference, "case": case.case_number, "vehicles": len(body.detection_ids)}, request=request)
    db.commit()
    return _case_out(db, case)
