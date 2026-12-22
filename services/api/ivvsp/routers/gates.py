"""Societies, gates, the gate log, visitor passes, residents and editable role permissions."""
from __future__ import annotations

import uuid
from datetime import datetime, timedelta, timezone

from fastapi import APIRouter, Depends, HTTPException, Query, Request, status
from sqlalchemy import func, or_, select
from sqlalchemy.orm import Session, aliased, selectinload

from .. import audit
from ..common import display_plate, make_reference, normalize_plate, paginate, validate_plate
from ..db import DB
from ..deps import ensure_zone_access, require, require_citizen, require_staff, zone_scope
from ..gates import event_dict, publish_event, record_passage
from ..logic import notify
from ..models import (
    Camera,
    Gate,
    GateDirection,
    GateEvent,
    MembershipStatus,
    PassStatus,
    Role,
    Society,
    SocietyMembership,
    SystemSetting,
    User,
    Visit,
    VisitorKind,
    VisitorPass,
    VisitStatus,
    Zone,
)
from ..permissions import DEFAULTS, LOCKED, OWNER_ONLY, PERMISSIONS, SETTING_KEY, role_permissions
from ..schemas import (
    GateEventOut,
    GateIn,
    GateOut,
    GateUpdate,
    MembershipIn,
    MembershipOut,
    Message,
    PassageIn,
    PassIn,
    PassOut,
    RolePermissionsIn,
    SocietyIn,
    SocietyOut,
    SocietyUpdate,
    VisitOut,
)

router = APIRouter(prefix="/api/v1", tags=["Societies & Gates"])
MAX_PASS_DAYS = 31


def _get(db: Session, model, item_id: uuid.UUID, label: str):
    item = db.get(model, item_id)
    if item is None:
        raise HTTPException(status.HTTP_404_NOT_FOUND, f"{label} not found")
    return item


def reachable_societies(user: User):
    """Ids of the societies that a staff account works in, or None for all of them."""
    scope = zone_scope(user)
    if scope is None:
        return None
    if user.society_id is not None and user.role in (Role.SOCIETY_ADMIN, Role.AUDITOR):
        return select(Society.id).where(Society.id == user.society_id)      # also before it has any zone
    return select(Zone.society_id).where(Zone.id.in_(scope), Zone.society_id.is_not(None))


def _ensure_society(db: Session, user: User, society_id: uuid.UUID) -> Society:
    society = _get(db, Society, society_id, "Society")
    reach = reachable_societies(user)
    if reach is not None and society_id not in set(db.scalars(reach)):
        raise HTTPException(status.HTTP_403_FORBIDDEN, "This society is outside your assignment")
    return society


def _gate_filter(user: User):
    """Condition on Gate for what this account may see."""
    if user.gate_ids is not None:
        return Gate.id.in_(user.gate_ids)
    scope = zone_scope(user)
    return Gate.zone_id.in_(scope) if scope is not None else Gate.id.is_not(None)


def _ensure_gate(db: Session, user: User, gate_id: uuid.UUID) -> Gate:
    gate = _get(db, Gate, gate_id, "Gate")
    ensure_zone_access(user, gate.zone_id)
    if user.gate_ids is not None and gate.id not in user.gate_ids:
        raise HTTPException(status.HTTP_403_FORBIDDEN, "You are not assigned to this gate")
    return gate


# ------------------------------------------------------------------ societies
@router.get("/societies", response_model=list[SocietyOut])
def list_societies(user: User = Depends(require_staff), db: Session = DB):
    stmt = select(Society).order_by(Society.name)
    reach = reachable_societies(user)
    return db.scalars(stmt if reach is None else stmt.where(Society.id.in_(reach))).all()


@router.post("/societies", response_model=SocietyOut, status_code=201, summary="Add a society (platform owner)")
def create_society(body: SocietyIn, request: Request, actor: User = Depends(require("sites.manage")), db: Session = DB):
    if actor.role != Role.SUPER_ADMIN:
        raise HTTPException(status.HTTP_403_FORBIDDEN, "Only the platform owner can add a society")
    if db.scalar(select(Society.id).where(func.lower(Society.name) == body.name.lower())):
        raise HTTPException(status.HTTP_409_CONFLICT, "A society with this name already exists")
    s = Society(**body.model_dump())
    db.add(s)
    db.flush()
    audit.record(db, "society.created", actor=actor, resource_type="society", resource_id=s.id,
                 details={"name": s.name}, request=request)
    db.commit()
    return s


@router.patch("/societies/{society_id}", response_model=SocietyOut)
def update_society(society_id: uuid.UUID, body: SocietyUpdate, request: Request,
                   actor: User = Depends(require("sites.manage")), db: Session = DB):
    s = _ensure_society(db, actor, society_id)
    changes = {k: v for k, v in body.model_dump(exclude_unset=True).items() if v is not None}
    if "name" in changes and db.scalar(select(Society.id).where(
            func.lower(Society.name) == changes["name"].lower(), Society.id != s.id)):
        raise HTTPException(status.HTTP_409_CONFLICT, "A society with this name already exists")
    for k, v in changes.items():
        setattr(s, k, v)
    audit.record(db, "society.updated", actor=actor, resource_type="society", resource_id=s.id, details=changes,
                 request=request)
    db.commit()
    return s


# ------------------------------------------------------------------ gates
def _gate_out(db: Session, g: Gate) -> GateOut:
    n = db.scalar(select(func.count()).select_from(Camera).where(Camera.gate_id == g.id, Camera.enabled.is_(True)))
    return GateOut(id=g.id, name=g.name, zone_id=g.zone_id, zone_name=g.zone.name, society_id=g.zone.society_id,
                   active=g.active, cameras=n or 0)


@router.get("/gates", response_model=list[GateOut], summary="Gates this account may see (guards: their own)")
def list_gates(user: User = Depends(require_staff), db: Session = DB):
    return [_gate_out(db, g) for g in db.scalars(select(Gate).where(_gate_filter(user)).order_by(Gate.name))]


@router.post("/gates", response_model=GateOut, status_code=201)
def create_gate(body: GateIn, request: Request, actor: User = Depends(require("sites.manage")), db: Session = DB):
    zone = _get(db, Zone, body.zone_id, "Zone")
    ensure_zone_access(actor, zone.id)
    if zone.society_id is None:
        raise HTTPException(status.HTTP_409_CONFLICT, "Put this zone in a society first")
    if db.scalar(select(Gate.id).join(Zone).where(Zone.society_id == zone.society_id,
                                                  func.lower(Gate.name) == body.name.lower())):
        raise HTTPException(status.HTTP_409_CONFLICT, "This society already has a gate with this name")
    g = Gate(name=body.name, zone_id=zone.id)
    db.add(g)
    db.flush()
    audit.record(db, "gate.created", actor=actor, resource_type="gate", resource_id=g.id,
                 details={"name": g.name, "zone_id": g.zone_id}, request=request)
    db.commit()
    return _gate_out(db, g)


@router.patch("/gates/{gate_id}", response_model=GateOut, summary="Rename a gate, or stop and restart its log")
def update_gate(gate_id: uuid.UUID, body: GateUpdate, request: Request,
                actor: User = Depends(require("sites.manage")), db: Session = DB):
    g = _ensure_gate(db, actor, gate_id)
    changes = {k: v for k, v in body.model_dump(exclude_unset=True).items() if v is not None}
    if "name" in changes and db.scalar(select(Gate.id).join(Zone).where(
            Zone.society_id == g.zone.society_id, func.lower(Gate.name) == changes["name"].lower(), Gate.id != g.id)):
        raise HTTPException(status.HTTP_409_CONFLICT, "This society already has a gate with this name")
    for k, v in changes.items():
        setattr(g, k, v)
    audit.record(db, "gate.updated", actor=actor, resource_type="gate", resource_id=g.id, details=changes,
                 request=request)
    db.commit()
    return _gate_out(db, g)


# ------------------------------------------------------------------ gate log
@router.get("/gate-events", summary="Entries and exits, newest first")
def list_events(gate_id: uuid.UUID | None = None, plate: str | None = None, direction: GateDirection | None = None,
                since: datetime | None = None, until: datetime | None = None, page: int = 1,
                page_size: int = Query(50, le=200), user: User = Depends(require("gatelog.view")), db: Session = DB):
    stmt = (select(GateEvent).join(Gate, Gate.id == GateEvent.gate_id).where(_gate_filter(user))
            .options(selectinload(GateEvent.visit).selectinload(Visit.visitor_pass),
                     selectinload(GateEvent.detection), selectinload(GateEvent.gate))
            .order_by(GateEvent.occurred_at.desc()))
    if gate_id:
        stmt = stmt.where(GateEvent.gate_id == gate_id)
    if plate and normalize_plate(plate):
        stmt = stmt.where(GateEvent.plate.contains(normalize_plate(plate), autoescape=True))
    if direction:
        stmt = stmt.where(GateEvent.direction == direction)
    if since:
        stmt = stmt.where(GateEvent.occurred_at >= since)
    if until:
        stmt = stmt.where(GateEvent.occurred_at <= until)
    return paginate(db, stmt, page, page_size, event_dict, count_cap=10_000)


@router.post("/gates/{gate_id}/passages", response_model=GateEventOut, status_code=201,
             summary="Add an entry or exit by hand (plate not read, or camera down)")
def add_passage(gate_id: uuid.UUID, body: PassageIn, request: Request,
                user: User = Depends(require("gatelog.record")), db: Session = DB):
    gate = _ensure_gate(db, user, gate_id)
    if not gate.active:
        raise HTTPException(status.HTTP_409_CONFLICT, "This gate is closed")
    now = datetime.now(timezone.utc)
    at = body.occurred_at or now
    at = at if at.tzinfo else at.replace(tzinfo=timezone.utc)
    if at > now + timedelta(minutes=1) or at < now - timedelta(hours=24):
        raise HTTPException(status.HTTP_422_UNPROCESSABLE_CONTENT, "The time must be within the last 24 hours")
    event = record_passage(db, gate=gate, society=db.get(Society, gate.zone.society_id),
                           plate=validate_plate(body.plate), direction=body.direction, at=at, recorded_by=user,
                           note=body.note)
    if event is None:
        raise HTTPException(status.HTTP_409_CONFLICT, "This passage is already in the log")
    audit.record(db, "gate.passage_added", actor=user, resource_type="gate_event", resource_id=event.id,
                 details={"gate": gate.name, "plate": event.plate, "direction": event.direction.value, "at": at},
                 request=request)
    db.commit()
    publish_event(event)
    return event_dict(event)


def _visits(user: User):
    """Visits this account may see. People who work in a whole zone see the society's visits, so that a car that
    left by another gate is not shown as inside. Guards see visits that used one of their gates, or are still inside."""
    stmt = select(Visit)
    reach = reachable_societies(user)
    if reach is not None:
        stmt = stmt.where(Visit.society_id.in_(reach))
    if user.gate_ids is not None:
        stmt = stmt.where(or_(Visit.status == VisitStatus.INSIDE, Visit.entry_gate_id.in_(user.gate_ids),
                              Visit.exit_gate_id.in_(user.gate_ids)))
    return stmt


@router.get("/visits", summary="Visits across all gates of a society (status=inside: who is inside now)")
def list_visits(society_id: uuid.UUID | None = None, status_: VisitStatus | None = Query(None, alias="status"),
                kind: VisitorKind | None = None, plate: str | None = None, page: int = 1,
                page_size: int = Query(50, le=200), user: User = Depends(require("gatelog.view")), db: Session = DB):
    names = dict(db.execute(select(Gate.id, Gate.name)).all())
    stmt = (_visits(user).options(selectinload(Visit.visitor_pass))
            .order_by(func.coalesce(Visit.exit_at, Visit.entry_at).desc()))
    if society_id:
        stmt = stmt.where(Visit.society_id == society_id)
    if status_:
        stmt = stmt.where(Visit.status == status_)
    if kind:
        stmt = stmt.where(Visit.kind == kind)
    if plate and normalize_plate(plate):
        stmt = stmt.where(Visit.plate.contains(normalize_plate(plate), autoescape=True))

    def out(v: Visit) -> VisitOut:
        p = v.visitor_pass
        return VisitOut(id=v.id, society_id=v.society_id, plate=v.plate, plate_display=display_plate(v.plate),
                        kind=v.kind, status=v.status, entry_gate=names.get(v.entry_gate_id), entry_at=v.entry_at,
                        exit_gate=names.get(v.exit_gate_id), exit_at=v.exit_at,
                        visitor_name=p.visitor_name if p else None, unit=p.unit if p else None,
                        pass_until=p.valid_until if p else None)
    return paginate(db, stmt, page, page_size, out, count_cap=10_000)


@router.get("/visits/summary", summary="How many vehicles are inside now, by kind")
def visit_summary(society_id: uuid.UUID | None = None, user: User = Depends(require("gatelog.view")),
                  db: Session = DB):
    v = aliased(Visit, _visits(user).where(Visit.status == VisitStatus.INSIDE).subquery())
    stmt = select(v.kind, func.count()).group_by(v.kind)
    if society_id:
        stmt = stmt.where(v.society_id == society_id)
    counts = {k.value: 0 for k in VisitorKind}
    counts.update({k.value: n for k, n in db.execute(stmt)})
    return {"inside": sum(counts.values()), **counts}


# ------------------------------------------------------------------ visitor passes
def _pass_out(p: VisitorPass, names: dict) -> PassOut:
    ids = [uuid.UUID(g) for g in p.gate_ids]
    return PassOut(id=p.id, reference=p.reference, society_id=p.society_id, plate=p.plate,
                   plate_display=display_plate(p.plate), visitor_name=p.visitor_name, unit=p.unit, gate_ids=ids,
                   gate_names=[names[g] for g in ids if g in names], valid_from=p.valid_from,
                   valid_until=p.valid_until, status=p.status, by_resident=p.host_id is not None,
                   created_at=p.created_at)


def _gate_names(db: Session, society_id: uuid.UUID | None = None) -> dict:
    stmt = select(Gate.id, Gate.name).join(Zone)
    return dict(db.execute(stmt.where(Zone.society_id == society_id) if society_id else stmt).all())


def _new_pass(db: Session, body: PassIn, actor: User, unit: str, host: User | None, request: Request) -> PassOut:
    start = body.valid_from if body.valid_from.tzinfo else body.valid_from.replace(tzinfo=timezone.utc)
    end = body.valid_until if body.valid_until.tzinfo else body.valid_until.replace(tzinfo=timezone.utc)
    if end <= start or end <= datetime.now(timezone.utc):
        raise HTTPException(status.HTTP_422_UNPROCESSABLE_CONTENT, "The pass must end after it starts, in the future")
    if end - start > timedelta(days=MAX_PASS_DAYS):
        raise HTTPException(status.HTTP_422_UNPROCESSABLE_CONTENT, f"A pass can last {MAX_PASS_DAYS} days at most")
    names = _gate_names(db, body.society_id)
    if any(g not in names for g in body.gate_ids):
        raise HTTPException(status.HTTP_422_UNPROCESSABLE_CONTENT, "A chosen gate is not in this society")
    p = VisitorPass(reference=make_reference("PASS"), society_id=body.society_id, plate=validate_plate(body.plate),
                    visitor_name=body.visitor_name.strip(), unit=unit, host_id=host.id if host else None,
                    created_by=actor.id, gate_ids=[str(g) for g in dict.fromkeys(body.gate_ids)], valid_from=start,
                    valid_until=end)
    db.add(p)
    db.flush()
    audit.record(db, "pass.created", actor=actor, resource_type="visitor_pass", resource_id=p.id,
                 details={"plate": p.plate, "until": end}, request=request)
    db.commit()
    return _pass_out(p, names)


def _cancel(db: Session, p: VisitorPass, actor: User, request: Request) -> PassOut:
    p.status = PassStatus.CANCELLED
    audit.record(db, "pass.cancelled", actor=actor, resource_type="visitor_pass", resource_id=p.id, request=request)
    db.commit()
    return _pass_out(p, _gate_names(db, p.society_id))


@router.get("/passes", summary="Visitor passes")
def list_passes(society_id: uuid.UUID | None = None, plate: str | None = None, current: bool = False, page: int = 1,
                page_size: int = Query(50, le=200), user: User = Depends(require("passes.view")), db: Session = DB):
    stmt = select(VisitorPass).order_by(VisitorPass.valid_from.desc())
    reach = reachable_societies(user)
    if reach is not None:
        stmt = stmt.where(VisitorPass.society_id.in_(reach))
    if user.gate_ids is not None:                          # a guard sees passes that can be used at one of their gates
        stmt = stmt.where(or_(func.jsonb_array_length(VisitorPass.gate_ids) == 0,
                              *[VisitorPass.gate_ids.contains([str(g)]) for g in user.gate_ids]))
    if society_id:
        stmt = stmt.where(VisitorPass.society_id == society_id)
    if plate and normalize_plate(plate):
        stmt = stmt.where(VisitorPass.plate.contains(normalize_plate(plate), autoescape=True))
    if current:
        stmt = stmt.where(VisitorPass.status == PassStatus.ACTIVE,
                          VisitorPass.valid_until >= datetime.now(timezone.utc))
    names = _gate_names(db)
    return paginate(db, stmt, page, page_size, lambda p: _pass_out(p, names))


@router.post("/passes", response_model=PassOut, status_code=201, summary="Make a pass at the gate or office")
def create_pass(body: PassIn, request: Request, user: User = Depends(require("passes.manage")), db: Session = DB):
    _ensure_society(db, user, body.society_id)
    if not body.unit:
        raise HTTPException(status.HTTP_422_UNPROCESSABLE_CONTENT, "Say which house is being visited")
    if user.gate_ids is not None and (not body.gate_ids or not set(body.gate_ids) <= user.gate_ids):
        raise HTTPException(status.HTTP_403_FORBIDDEN, "Guards can make passes only for their own gates")
    return _new_pass(db, body, user, body.unit.strip(), None, request)


@router.post("/passes/{pass_id}/cancel", response_model=PassOut)
def cancel_pass(pass_id: uuid.UUID, request: Request, user: User = Depends(require("passes.manage")),
                db: Session = DB):
    p = _get(db, VisitorPass, pass_id, "Pass")
    _ensure_society(db, user, p.society_id)
    if user.gate_ids is not None and p.created_by != user.id:
        raise HTTPException(status.HTTP_403_FORBIDDEN, "Guards can cancel only the passes they made")
    return _cancel(db, p, user, request)


# ------------------------------------------------------------------ residents
def _member_out(m: SocietyMembership, citizen: str, society: str) -> MembershipOut:
    return MembershipOut(id=m.id, user_id=m.user_id, citizen_name=citizen, society_id=m.society_id,
                         society_name=society, unit=m.unit, status=m.status, created_at=m.created_at)


@router.get("/residents", response_model=list[MembershipOut], summary="Residents and people asking to be one")
def list_residents(status_: MembershipStatus | None = Query(None, alias="status"),
                   user: User = Depends(require("residents.manage")), db: Session = DB):
    stmt = (select(SocietyMembership, User.name, Society.name).join(User, User.id == SocietyMembership.user_id)
            .join(Society, Society.id == SocietyMembership.society_id).order_by(SocietyMembership.created_at.desc()).limit(500))
    reach = reachable_societies(user)
    if reach is not None:
        stmt = stmt.where(SocietyMembership.society_id.in_(reach))
    if status_:
        stmt = stmt.where(SocietyMembership.status == status_)
    return [_member_out(*row) for row in db.execute(stmt)]


@router.post("/residents/{membership_id}", response_model=MembershipOut, summary="Approve or reject a resident")
def decide_resident(membership_id: uuid.UUID, approve: bool, request: Request,
                    user: User = Depends(require("residents.manage")), db: Session = DB):
    m = _get(db, SocietyMembership, membership_id, "Request")
    society = _ensure_society(db, user, m.society_id)
    m.status = MembershipStatus.APPROVED if approve else MembershipStatus.REJECTED
    notify(db, {m.user_id}, kind="membership", title=f"{society.name}: {'approved' if approve else 'not approved'}",
           body="You can now make visitor passes." if approve else "Your request to join was not approved.",
           ref_type="society", ref_id=society.id)
    audit.record(db, "resident.approved" if approve else "resident.rejected", actor=user,
                 resource_type="society_membership", resource_id=m.id, request=request)
    db.commit()
    return _member_out(m, db.get(User, m.user_id).name, society.name)


# ------------------------------------------------------------------ citizens
@router.get("/citizen/societies", tags=["Citizen"], summary="Societies, with their gates, for joining and passes")
def citizen_societies(user: User = Depends(require_citizen), db: Session = DB):
    member_of = set(db.scalars(select(SocietyMembership.society_id).where(
        SocietyMembership.user_id == user.id, SocietyMembership.status == MembershipStatus.APPROVED)))
    # gate names are shown only to approved residents
    return [{"id": s.id, "name": s.name, "city": s.city,
             "gates": [{"id": g, "name": n} for g, n in _gate_names(db, s.id).items()] if s.id in member_of else []}
            for s in db.scalars(select(Society).order_by(Society.name))]


@router.get("/citizen/memberships", response_model=list[MembershipOut], tags=["Citizen"])
def my_memberships(user: User = Depends(require_citizen), db: Session = DB):
    return [_member_out(m, user.name, name) for m, name in db.execute(
        select(SocietyMembership, Society.name).join(Society).where(SocietyMembership.user_id == user.id))]


@router.post("/citizen/memberships", response_model=MembershipOut, status_code=201, tags=["Citizen"],
             summary="Ask to be listed as a resident; staff approve it")
def join_society(body: MembershipIn, request: Request, user: User = Depends(require_citizen), db: Session = DB):
    society = _get(db, Society, body.society_id, "Society")
    m = db.scalar(select(SocietyMembership).where(SocietyMembership.user_id == user.id,
                                                  SocietyMembership.society_id == society.id))
    if m is not None and m.status != MembershipStatus.REJECTED:
        raise HTTPException(status.HTTP_409_CONFLICT, "You have already asked to join this society")
    if m is None:
        m = SocietyMembership(user_id=user.id, society_id=society.id)
        db.add(m)
    m.unit, m.status = body.unit.strip(), MembershipStatus.PENDING
    db.flush()
    audit.record(db, "citizen.membership_requested", actor=user, resource_type="society_membership",
                 resource_id=m.id, request=request)
    db.commit()
    return _member_out(m, user.name, society.name)


@router.get("/citizen/passes", response_model=list[PassOut], tags=["Citizen"], summary="Passes I made")
def my_passes(user: User = Depends(require_citizen), db: Session = DB):
    names = _gate_names(db)
    return [_pass_out(p, names) for p in db.scalars(select(VisitorPass).where(VisitorPass.host_id == user.id)
                                                    .order_by(VisitorPass.valid_from.desc()).limit(200))]


@router.post("/citizen/passes", response_model=PassOut, status_code=201, tags=["Citizen"],
             summary="Expect a visitor: approved residents only")
def make_my_pass(body: PassIn, request: Request, user: User = Depends(require_citizen), db: Session = DB):
    m = db.scalar(select(SocietyMembership).where(
        SocietyMembership.user_id == user.id, SocietyMembership.society_id == body.society_id,
        SocietyMembership.status == MembershipStatus.APPROVED))
    if m is None:
        raise HTTPException(status.HTTP_403_FORBIDDEN, "Only approved residents can make passes")
    return _new_pass(db, body, user, m.unit, user, request)       # always for the resident's own house


@router.post("/citizen/passes/{pass_id}/cancel", response_model=PassOut, tags=["Citizen"])
def cancel_my_pass(pass_id: uuid.UUID, request: Request, user: User = Depends(require_citizen), db: Session = DB):
    p = db.get(VisitorPass, pass_id)
    if p is None or p.host_id != user.id:
        raise HTTPException(status.HTTP_404_NOT_FOUND, "Pass not found")
    return _cancel(db, p, user, request)


# ------------------------------------------------------------------ role permissions
@router.get("/roles", summary="What each staff role may do")
def list_roles(user: User = Depends(require("users.view")), db: Session = DB):
    return {"permissions": [{"key": k, "label": v, "owner_only": k in OWNER_ONLY} for k, v in PERMISSIONS.items()],
            "roles": [{"role": r.value, "permissions": sorted(role_permissions(db, r)),
                       "defaults": sorted(DEFAULTS[r]), "locked": sorted(LOCKED.get(r, ()))} for r in DEFAULTS]}


@router.put("/roles", response_model=Message, summary="Change a role; it applies from each person's next request")
def set_role(body: RolePermissionsIn, request: Request, user: User = Depends(require("roles.manage")),
             db: Session = DB):
    unknown = set(body.permissions) - set(PERMISSIONS)
    if body.role == Role.CITIZEN or unknown:
        raise HTTPException(status.HTTP_422_UNPROCESSABLE_CONTENT, f"Unknown role or permission: {sorted(unknown)}")
    if body.role != Role.SUPER_ADMIN and OWNER_ONLY & set(body.permissions):
        raise HTTPException(status.HTTP_422_UNPROCESSABLE_CONTENT, "Only the platform owner can have this permission")
    before = role_permissions(db, body.role)
    row = db.get(SystemSetting, SETTING_KEY, with_for_update=True)
    if row is None:
        row = SystemSetting(key=SETTING_KEY, value={})
        db.add(row)
    row.value = {**row.value, body.role.value: sorted(set(body.permissions))}
    row.updated_by = user.id
    db.flush()
    after = role_permissions(db, body.role)
    audit.record(db, "role.permissions_changed", actor=user, resource_type="settings", resource_id=body.role.value,
                 details={"added": sorted(after - before), "removed": sorted(before - after)}, request=request)
    db.commit()
    return Message(detail="Permissions saved")
