"""Staff correct a plate the camera misread. Everything that followed from the wrong plate is put right with it."""
from __future__ import annotations

from datetime import datetime, timezone

from sqlalchemy import or_, select
from sqlalchemy.orm import Session

from .gates import circling_rule, gate_rules, lock_plate
from .logic import run_detection_rules
from .models import Alert, AlertStatus, Detection, GateDirection, GateEvent, User, Visit, VisitStatus


def correct_plate(db: Session, det: Detection, plate: str, actor: User) -> tuple[list[Alert], bool]:
    """Returns the alerts that changed, and whether the new plate is on the watchlist. The caller commits."""
    old, zone, camera = det.plate, det.zone, det.camera
    if zone.society_id is not None:                        # in a fixed order, as another correction may swap the two
        for p in sorted({p for p in (old, plate) if p}):
            lock_plate(db, zone.society_id, p)
    changed = _withdraw_alerts(db, det, actor) if old else []
    event = db.scalar(select(GateEvent).where(GateEvent.detection_id == det.id))
    if event is not None:
        _undo_passage(db, event)
    det.plate_raw = det.plate_raw or old                   # what the camera read stays on record
    det.plate, det.corrected_by, det.corrected_at = plate, actor.id, datetime.now(timezone.utc)
    db.flush()
    # The same rules, in the same order, as when a camera reports a vehicle
    det.gate_event = gate_rules(db, det, camera, zone, plate)
    hit = run_detection_rules(db, det, camera, zone)
    circling_rule(db, det, camera, zone, plate)
    return changed, hit


def _withdraw_alerts(db: Session, det: Detection, actor: User) -> list[Alert]:
    """Close alerts that rest only on this reading. An alert with other sightings stays open without this one."""
    me = str(det.id)
    rows = db.scalars(select(Alert).where(
        Alert.plate == det.plate, Alert.status != AlertStatus.CLOSED,
        or_(Alert.detection_id == det.id, Alert.related_detection_id == det.id, Alert.details["seen_in"].contains([me])),
    ).with_for_update(of=Alert)).all()
    for a in rows:
        others = [i for i in a.details.get("seen_in", []) if i != me]
        if others and a.related_detection_id != det.id:
            a.details = {**a.details, "seen_in": others, "sightings": max(1, a.details.get("sightings", 1) - 1)}
        else:
            a.status, a.resolved_at = AlertStatus.CLOSED, datetime.now(timezone.utc)
            a.admin_action = f"close by {actor.name}: the plate was misread"
    db.flush()
    return list(rows)


def _undo_passage(db: Session, event: GateEvent) -> None:
    visit = event.visit
    entry = event.direction == GateDirection.ENTRY
    db.delete(event)
    db.flush()
    if (visit.exit_at if entry else visit.entry_at) is None:
        db.delete(visit)                                   # nothing else is known about this visit
    elif entry:
        visit.entry_at, visit.entry_gate_id, visit.status = None, None, VisitStatus.ENTRY_NOT_SEEN
    else:
        visit.exit_at, visit.exit_gate_id = None, None
        came_back = db.scalar(select(Visit.id).where(
            Visit.society_id == visit.society_id, Visit.plate == visit.plate, Visit.id != visit.id,
            or_(Visit.entry_at > visit.entry_at, Visit.exit_at > visit.entry_at)).limit(1))
        visit.status = VisitStatus.EXIT_NOT_SEEN if came_back else VisitStatus.INSIDE
    db.flush()
