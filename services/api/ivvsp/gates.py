"""Gate log: turns vehicles read at a society's gates into visits.

A visit belongs to the society, not to a gate, so a car that enters at Gate 1 and leaves at Gate 3 is one visit.
Events may arrive late (an offline edge device uploads them later), so each event is placed by its own time.
"""
from __future__ import annotations

import uuid
from datetime import datetime, timedelta, timezone

from fastapi import HTTPException, status
from sqlalchemy import and_, func, or_, select, text
from sqlalchemy.orm import Session

from . import outbox
from .common import display_plate
from .logic import LOCAL_TZ, _json, media_url, notify, raise_alert
from .models import (
    Alert,
    AlertStatus,
    AlertType,
    Camera,
    CitizenVehicle,
    Detection,
    Gate,
    GateDirection,
    GateEvent,
    MembershipStatus,
    PassStatus,
    Severity,
    Society,
    SocietyMembership,
    User,
    VehicleVerification,
    Visit,
    VisitorKind,
    VisitorPass,
    VisitStatus,
    Zone,
)
from .realtime import hub

# The same plate at the same society within this time is one passage: a waiting car is read several times
REPEAT_WINDOW = timedelta(minutes=2)
# An exit without an entry is joined to an entry that arrives later only if it is at most this much earlier
LATE_ENTRY_LIMIT = timedelta(hours=24)
# Circling: a non-resident's plate passes the same camera this many times within the window
CIRCLING_PASSES = 4
CIRCLING_WINDOW = timedelta(hours=1)


def lock_plate(db: Session, society_id: uuid.UUID, plate: str) -> None:
    """Two gates may report one plate at the same moment; they take turns until commit."""
    db.execute(text("SELECT pg_advisory_xact_lock(hashtextextended(:k, 0))"), {"k": f"gate:{society_id}:{plate}"})


def is_resident(db: Session, society_id: uuid.UUID, plate: str) -> bool:
    return db.scalar(select(CitizenVehicle.id).join(
        SocietyMembership, SocietyMembership.user_id == CitizenVehicle.owner_id).where(
        CitizenVehicle.plate == plate, CitizenVehicle.verification == VehicleVerification.VERIFIED,
        SocietyMembership.society_id == society_id,
        SocietyMembership.status == MembershipStatus.APPROVED).limit(1)) is not None


def find_pass(db: Session, society_id: uuid.UUID, plate: str, at: datetime, gate_id: uuid.UUID,
              ) -> tuple[VisitorPass | None, str | None]:
    """The pass that covers this moment and, if it does not cover this gate, why it is a problem."""
    passes = db.scalars(select(VisitorPass).where(
        VisitorPass.society_id == society_id, VisitorPass.plate == plate, VisitorPass.status == PassStatus.ACTIVE,
        VisitorPass.valid_from <= at, VisitorPass.valid_until >= at).order_by(VisitorPass.valid_until.desc())).all()
    for p in passes:
        if not p.gate_ids or str(gate_id) in p.gate_ids:
            return p, None
    return (passes[0], "wrong_gate") if passes else (None, None)


def record_passage(db: Session, *, gate: Gate, society: Society, plate: str, direction: GateDirection, at: datetime,
                   detection: Detection | None = None, recorded_by: User | None = None, note: str | None = None,
                   ) -> GateEvent | None:
    """Add one passage to the log and to its visit. Returns None if it repeats a passage already logged."""
    lock_plate(db, society.id, plate)
    of_plate = (Visit.society_id == society.id, Visit.plate == plate)
    near = select(GateEvent).join(Visit).where(
        *of_plate, GateEvent.occurred_at.between(at - REPEAT_WINDOW, at + REPEAT_WINDOW))
    if direction == GateDirection.BOTH:
        if db.scalar(near.limit(1)) is not None:
            return None
        latest = db.scalars(select(Visit).where(*of_plate, func.coalesce(Visit.entry_at, Visit.exit_at) <= at)
                            .order_by(func.coalesce(Visit.entry_at, Visit.exit_at).desc()).limit(1)).first()
        inside = latest is not None and latest.status == VisitStatus.INSIDE
        direction = GateDirection.EXIT if inside else GateDirection.ENTRY
    elif db.scalar(near.where(GateEvent.direction == direction).limit(1)) is not None:
        return None

    if direction == GateDirection.ENTRY:
        visit = _enter(db, society, gate, plate, at, of_plate)
    else:
        visit = _leave(db, society, gate, plate, at, of_plate)
    event = GateEvent(gate_id=gate.id, visit_id=visit.id, plate=plate, direction=direction,
                      detection_id=detection.id if detection else None,
                      recorded_by=recorded_by.id if recorded_by else None, note=note, occurred_at=at)
    db.add(event)
    db.flush()
    event.gate, event.visit, event.detection = gate, visit, detection
    outbox.emit(db, "gate.passage", {k: v for k, v in event_dict(event).items() if k != "snapshot_url"},
                zone_id=gate.zone_id)
    if direction == GateDirection.ENTRY:
        _after_entry(db, society, gate, visit, event)
    return event


def _enter(db: Session, society: Society, gate: Gate, plate: str, at: datetime, of_plate: tuple) -> Visit:
    # Readings that arrive late: this entry may complete a visit whose exit is already known
    after = db.scalars(select(Visit).where(*of_plate, func.coalesce(Visit.entry_at, Visit.exit_at) > at)
                       .order_by(func.coalesce(Visit.entry_at, Visit.exit_at)).limit(1)).first()
    if after is not None and after.entry_at is None and after.exit_at - at <= LATE_ENTRY_LIMIT:
        after.entry_at, after.entry_gate_id, after.status = at, gate.id, VisitStatus.LEFT
        _classify(db, society, gate, after, at)
        return after
    # The car cannot enter twice, so an earlier visit that is still open ended without being seen
    for old in db.scalars(select(Visit).where(*of_plate, Visit.status == VisitStatus.INSIDE, Visit.entry_at <= at)):
        old.status = VisitStatus.EXIT_NOT_SEEN
    db.flush()
    visit = Visit(society_id=society.id, plate=plate, entry_gate_id=gate.id, entry_at=at,
                  status=VisitStatus.INSIDE if after is None else VisitStatus.EXIT_NOT_SEEN)
    _classify(db, society, gate, visit, at)
    db.add(visit)
    db.flush()
    return visit


def _leave(db: Session, society: Society, gate: Gate, plate: str, at: datetime, of_plate: tuple) -> Visit:
    last = db.scalars(select(Visit).where(*of_plate, func.coalesce(Visit.entry_at, Visit.exit_at) <= at)
                      .order_by(func.coalesce(Visit.entry_at, Visit.exit_at).desc()).limit(1)).first()
    if last is not None and last.exit_at is None:
        last.exit_at, last.exit_gate_id, last.status = at, gate.id, VisitStatus.LEFT
        return last
    visit = Visit(society_id=society.id, plate=plate, exit_gate_id=gate.id, exit_at=at,
                  status=VisitStatus.ENTRY_NOT_SEEN)
    _classify(db, society, gate, visit, at)
    db.add(visit)
    db.flush()
    return visit


def _classify(db: Session, society: Society, gate: Gate, visit: Visit, at: datetime) -> None:
    if is_resident(db, society.id, visit.plate):
        visit.kind = VisitorKind.RESIDENT
        return
    found, problem = find_pass(db, society.id, visit.plate, at, gate.id)
    visit.kind = VisitorKind.VISITOR if found else VisitorKind.UNKNOWN
    visit.pass_id, visit.pass_problem = (found.id if found else None), problem
    visit.visitor_pass = found


def _is_night(society: Society, at: datetime) -> bool:
    start, end, hour = society.night_from_hour, society.night_to_hour, at.astimezone(LOCAL_TZ).hour
    if start == end:
        return False
    return start <= hour < end if start < end else hour >= start or hour < end


def _after_entry(db: Session, society: Society, gate: Gate, visit: Visit, event: GateEvent) -> None:
    if datetime.now(timezone.utc) - event.occurred_at > timedelta(hours=1):
        return                                             # an old reading: too late to tell anyone
    p = visit.visitor_pass
    if p is not None and p.host_id is not None:
        notify(db, {p.host_id}, kind="visitor_arrived", title=f"{p.visitor_name} has arrived",
               body=f"{display_plate(p.plate)} entered at {gate.name}.", ref_type="visitor_pass", ref_id=p.id)
    if visit.pass_problem == "wrong_gate":
        unusual_visit(db, gate.zone_id, visit.plate, "wrong_gate", f"The pass does not cover {gate.name}",
                      event.detection, {"gate": gate.name, "visit_id": str(visit.id)}, Severity.LOW)
    elif visit.kind == VisitorKind.UNKNOWN and _is_night(society, event.occurred_at):
        unusual_visit(db, gate.zone_id, visit.plate, "late_night",
                      f"Entered at {event.occurred_at.astimezone(LOCAL_TZ):%H:%M} without a pass", event.detection,
                      {"gate": gate.name, "visit_id": str(visit.id)}, Severity.MEDIUM)


def unusual_visit(db: Session, zone_id: uuid.UUID, plate: str, rule: str, reason: str, detection: Detection | None,
                  details: dict, severity: Severity) -> None:
    """One open alert per plate and rule, with the reason in words."""
    same = db.scalar(select(Alert.id).where(
        Alert.alert_type == AlertType.UNUSUAL_VISIT, Alert.plate == plate, Alert.status != AlertStatus.CLOSED,
        Alert.zone_id == zone_id, Alert.details["rule"].astext == rule).limit(1))
    if same is None:
        raise_alert(db, alert_type=AlertType.UNUSUAL_VISIT, severity=severity, zone_id=zone_id, plate=plate,
                    title=f"{display_plate(plate)}: {reason}"[:200], detection=detection,
                    details={"rule": rule, "reason": reason, **details})


# --------------------------------------------------------------------------- from cameras
def gate_rules(db: Session, det: Detection, camera: Camera, zone: Zone, trusted_plate: str | None) -> GateEvent | None:
    """Log a detection made by a gate camera. Runs before the other rules, so locks are always taken in one order."""
    if not trusted_plate or camera.gate_id is None or camera.gate_direction is None or zone.society_id is None:
        return None
    gate = db.get(Gate, camera.gate_id)
    if gate is None or not gate.active:
        return None
    return record_passage(db, gate=gate, society=db.get(Society, zone.society_id), plate=trusted_plate,
                          direction=camera.gate_direction, at=det.detected_at, detection=det)


def circling_rule(db: Session, det: Detection, camera: Camera, zone: Zone, plate: str) -> None:
    """A car that is not a resident's and keeps passing the same camera inside a society."""
    if zone.society_id is None or camera.gate_id is not None or is_resident(db, zone.society_id, plate):
        return
    times = db.scalars(select(Detection.detected_at).where(
        Detection.plate == plate, Detection.camera_id == camera.id,
        Detection.detected_at.between(det.detected_at - CIRCLING_WINDOW, det.detected_at))
        .order_by(Detection.detected_at)).all()
    passes, last = 0, None
    for t in times:
        if last is None or t - last > REPEAT_WINDOW:       # readings close together are one pass
            passes += 1
        last = t
    if passes >= CIRCLING_PASSES:
        unusual_visit(db, zone.id, plate, "circling", f"Passed {camera.name} {passes} times within an hour", det,
                      {"camera": camera.name, "passes": passes}, Severity.MEDIUM)


# --------------------------------------------------------------------------- time limits
def close_overdue(db: Session, now: datetime | None = None) -> tuple[int, int]:
    """Alert on visitors who stay past their pass, and stop counting cars whose exit was never read."""
    now = now or datetime.now(timezone.utc)
    late = db.execute(select(Visit, VisitorPass, Gate).join(VisitorPass, Visit.pass_id == VisitorPass.id)
                      .join(Gate, Gate.id == Visit.entry_gate_id).where(
        Visit.status == VisitStatus.INSIDE, Visit.overstay_alerted.is_(False), VisitorPass.valid_until < now)
        .with_for_update(of=Visit, skip_locked=True)).all()
    for visit, p, gate in late:
        visit.overstay_alerted = True
        unusual_visit(db, gate.zone_id, visit.plate, "overstay",
                      f"Still inside after the pass ended at {p.valid_until.astimezone(LOCAL_TZ):%d %b %H:%M}", None,
                      {"visit_id": str(visit.id), "unit": p.unit, "visitor": p.visitor_name}, Severity.MEDIUM)
    gone = db.execute(select(Visit, Society).join(Society).where(
        Visit.status == VisitStatus.INSIDE, or_(
            and_(Visit.kind == VisitorKind.RESIDENT,
                 Visit.entry_at < now - func.make_interval(0, 0, 0, Society.resident_timeout_days)),
            and_(Visit.kind != VisitorKind.RESIDENT,
                 Visit.entry_at < now - func.make_interval(0, 0, 0, 0, Society.visitor_timeout_hours))))
        .with_for_update(of=Visit, skip_locked=True)).all()
    for visit, _ in gone:
        visit.status = VisitStatus.EXIT_NOT_SEEN
    db.commit()
    return len(late), len(gone)


# --------------------------------------------------------------------------- output
def event_dict(e: GateEvent) -> dict:
    d, v = e.detection, e.visit
    return {"id": e.id, "gate_id": e.gate_id, "gate_name": e.gate.name, "zone_id": e.gate.zone_id, "visit_id": e.visit_id,
            "plate": e.plate, "plate_display": display_plate(e.plate), "direction": e.direction,
            "occurred_at": e.occurred_at, "manual": e.recorded_by is not None, "note": e.note,
            "kind": v.kind, "pass_problem": v.pass_problem,
            "visitor_name": v.visitor_pass.visitor_name if v.visitor_pass else None,
            "unit": v.visitor_pass.unit if v.visitor_pass else None,
            "vehicle_type": d.vehicle_type if d else None, "color": d.color if d else None,
            "make": d.make if d else None, "model": d.model if d else None,
            "snapshot_url": media_url(d.snapshot_path) if d else None}


def publish_event(e: GateEvent) -> None:
    """Call after commit."""
    hub.publish("gate.passage", _json(event_dict(e)), zone_id=e.gate.zone_id)
