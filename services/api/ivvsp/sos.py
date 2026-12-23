"""SOS calls: a citizen presses one button, and the staff of that place see where they are and how to reach them.

A call is an alert as well, so it stands in the same queue, escalates and is audited like the others. The difference is
the caller: they see whether someone has answered, and after two minutes without an answer they are told to ring 15.
"""
from __future__ import annotations

from datetime import datetime, timedelta, timezone

from shapely.geometry import Point, shape
from sqlalchemy import or_, select
from sqlalchemy.orm import Session

from . import audit, crypto
from .common import haversine_km, make_reference, zone_for_point
from .logic import _json, alert_dict, escalate, notify, raise_alert
from .models import (Alert, AlertStatus, AlertType, Camera, Incident, IncidentKind, MembershipStatus, Role, Severity,
                     SocietyMembership, SosCall, SosKind, StaffGate, StaffZone, User, Zone)
from .realtime import hub

ANSWER_WITHIN = timedelta(minutes=2)
NEAR_CAMERA_KM = 0.5
WORDS = {SosKind.ROBBERY: "Robbery", SosKind.ACCIDENT: "Accident", SosKind.MEDICAL: "Medical emergency", SosKind.FIRE: "Fire",
         SosKind.HARASSMENT: "Harassment", SosKind.OTHER: "Emergency"}
INCIDENT_KIND = {SosKind.ROBBERY: IncidentKind.ROBBERY, SosKind.ACCIDENT: IncidentKind.ACCIDENT,
                 SosKind.HARASSMENT: IncidentKind.HARASSMENT}


def _now() -> datetime:
    return datetime.now(timezone.utc)


def open_call(db: Session, citizen: User) -> SosCall | None:
    return db.scalars(select(SosCall).where(SosCall.citizen_id == citizen.id, SosCall.closed_at.is_(None))
                      .order_by(SosCall.created_at.desc()).limit(1)).first()


def _home(db: Session, citizen: User) -> tuple[SocietyMembership | None, Zone | None]:
    m = db.scalars(select(SocietyMembership).where(SocietyMembership.user_id == citizen.id,
                                                   SocietyMembership.status == MembershipStatus.APPROVED).limit(1)).first()
    return m, db.scalars(select(Zone).where(Zone.society_id == m.society_id).order_by(Zone.name).limit(1)).first() if m else None


def _inside(zone: Zone | None, lat: float | None, lng: float | None) -> bool:
    if zone is None or lat is None or lng is None:
        return False
    try:
        return bool(shape(zone.boundary).contains(Point(lng, lat)))
    except Exception:  # a malformed boundary
        return False


def place_of(db: Session, call: SosCall) -> str:
    """The place in words: the nearest camera, or the caller's own address when the phone gave no location."""
    if call.lat is None:
        home, _ = _home(db, db.get(User, call.citizen_id))
        return f"no location, lives at {home.unit}" if home else "no location"
    cams = [(haversine_km(call.lat, call.lng, c.lat, c.lng), c.name) for c in db.scalars(select(Camera))]
    km, name = min(cams, default=(99, ""))
    if km <= NEAR_CAMERA_KM:
        return f"{round(km * 1000)} m from {name}"
    zone = db.get(Zone, call.zone_id) if call.zone_id else None
    return f"in {zone.name}" if zone and call.covered else f"outside the covered area, nearest is {zone.name}" if zone else "unknown place"


def responders(db: Session, zone_id) -> tuple[set, set]:
    """Officers of the zone, who can answer a call, and guards of its society, who can only be told."""
    if zone_id is None:
        return set(), set()
    officers = set(db.scalars(select(User.id).where(User.role == Role.OFFICER, User.is_active.is_(True), or_(
        User.zone_id == zone_id, User.id.in_(select(StaffZone.user_id).where(StaffZone.zone_id == zone_id))))))
    society = select(Zone.society_id).where(Zone.id == zone_id, Zone.society_id.is_not(None)).scalar_subquery()
    guards = set(db.scalars(select(User.id).where(User.role == Role.GUARD, User.is_active.is_(True), User.society_id == society,
                                                  User.id.in_(select(StaffGate.user_id)))))
    return officers, guards


def start(db: Session, citizen: User, *, kind: SosKind, lat: float | None, lng: float | None, accuracy_m: float | None,
          note: str | None) -> SosCall:
    zone_id = zone_for_point(db, lat, lng)
    covered = _inside(db.get(Zone, zone_id) if zone_id else None, lat, lng)
    if lat is None:                                        # no location: the caller's own society
        _, zone = _home(db, citizen)
        zone_id, covered = (zone.id, True) if zone else (None, False)
    call = SosCall(reference=make_reference("SOS"), citizen_id=citizen.id, kind=kind, lat=lat, lng=lng, accuracy_m=accuracy_m,
                   located_at=_now() if lat is not None else None, note=(note or "").strip() or None, zone_id=zone_id, covered=covered)
    db.add(call)
    db.flush()
    place = place_of(db, call)
    officers, guards = responders(db, zone_id)
    alert = raise_alert(db, alert_type=AlertType.SOS, severity=Severity.HIGH, zone_id=zone_id, extra_recipients=officers,
                        title=f"SOS: {WORDS[kind]}, {place}"[:200],
                        details={"sos_id": str(call.id), "reference": call.reference, "kind": kind.value, "place": place,
                                 "camera": place, "lat": lat, "lng": lng})
    call.alert_id = alert.id
    notify(db, guards, kind="sos", title=f"SOS: {WORDS[kind]}"[:200],
           body=f"{place[:1].upper()}{place[1:]}. The control room has the caller's number."
                + (" Watch cars that leave in a hurry." if kind in (SosKind.ROBBERY, SosKind.HARASSMENT) else ""))
    audit.record(db, "sos.started", actor=citizen, resource_type="sos", resource_id=call.id,
                 details={"kind": kind.value, "zone": str(zone_id) if zone_id else None})
    return call


def locate(db: Session, call: SosCall, lat: float, lng: float, accuracy_m: float | None) -> None:
    call.lat, call.lng, call.accuracy_m, call.located_at = lat, lng, accuracy_m, _now()
    alert = db.get(Alert, call.alert_id)
    alert.details = {**alert.details, "lat": lat, "lng": lng, "place": place_of(db, call)}
    db.flush()
    hub.publish("alert.updated", _json(alert_dict(alert)), zone_id=alert.zone_id)


def say_safe(db: Session, call: SosCall, citizen: User) -> None:
    """The caller says that they are safe. Staff still close the call: someone else may be holding the phone."""
    call.safe_at = _now()
    alert = db.get(Alert, call.alert_id)
    alert.details = {**alert.details, "caller_safe": True}
    audit.record(db, "sos.caller_safe", actor=citizen, resource_type="sos", resource_id=call.id)
    db.flush()
    hub.publish("alert.updated", _json(alert_dict(alert)), zone_id=alert.zone_id)


def follow_alert(db: Session, alert: Alert, actor: User, note: str | None = None) -> None:
    """Pass what staff did with the alert on to the caller. Called for every action on an SOS alert."""
    call = db.scalar(select(SosCall).where(SosCall.alert_id == alert.id))
    if call is None or call.closed_at is not None:
        return
    if alert.status == AlertStatus.ACKNOWLEDGED and call.accepted_at is None:
        call.accepted_at, call.accepted_by = _now(), actor.id
        notify(db, {call.citizen_id}, kind="sos_accepted", title="Security has your SOS call",
               body="They can see where you are. Keep your phone on, because they may ring you.", ref_type="sos", ref_id=call.id)
    elif alert.status == AlertStatus.CLOSED:
        call.closed_at, call.closed_by, call.outcome = _now(), actor.id, note
        notify(db, {call.citizen_id}, kind="sos_closed", title="Your SOS call is closed",
               body="If you still need help, call again or ring 15.", ref_type="sos", ref_id=call.id)


def escalate_unanswered(db: Session, now: datetime | None = None) -> int:
    """Two minutes without an answer: senior staff are told, and so is the caller."""
    late = db.scalars(select(Alert).where(Alert.alert_type == AlertType.SOS, Alert.status == AlertStatus.NEW,
                                          Alert.created_at < (now or _now()) - ANSWER_WITHIN)
                      .with_for_update(skip_locked=True, of=Alert)).all()
    for alert in late:
        escalate(db, [alert], note="nobody answered the SOS call within 2 minutes")
        call = db.scalar(select(SosCall).where(SosCall.alert_id == alert.id))
        if call is not None:
            notify(db, {call.citizen_id}, kind="sos_unanswered", title="Nobody has answered yet. Ring 15 now.",
                   body="We have told senior staff as well.", ref_type="sos", ref_id=call.id)
    if late:
        db.commit()
        for alert in late:
            hub.publish("alert.updated", _json(alert_dict(alert)), zone_id=alert.zone_id)
    return len(late)


def make_incident(db: Session, call: SosCall, actor: User) -> Incident:
    """An incident at the place and time of the call, to search the vehicles around it."""
    if call.incident_id is None:
        i = Incident(reference=make_reference("INC"), kind=INCIDENT_KIND.get(call.kind, IncidentKind.OTHER), occurred_at=call.created_at,
                     lat=call.lat, lng=call.lng, address=place_of(db, call)[:300], zone_id=call.zone_id, created_by=actor.id,
                     description=f"SOS call {call.reference}: {WORDS[call.kind]}." + (f" {call.note}" if call.note else ""))
        db.add(i)
        db.flush()
        call.incident_id = i.id
        audit.record(db, "incident.created", actor=actor, resource_type="incident", resource_id=i.id,
                     details={"reference": i.reference, "sos": call.reference})
    return db.get(Incident, call.incident_id)


def caller_view(call: SosCall) -> dict:
    status = ("closed" if call.closed_at else "accepted" if call.accepted_at
              else "unanswered" if _now() - call.created_at > ANSWER_WITHIN else "sent")
    return {"id": call.id, "reference": call.reference, "kind": call.kind, "status": status, "covered": call.covered,
            "located": call.lat is not None, "safe": call.safe_at is not None, "created_at": call.created_at,
            "accepted_at": call.accepted_at}


def staff_view(db: Session, call: SosCall) -> dict:
    caller = db.get(User, call.citizen_id)
    home, _ = _home(db, caller)
    alert = db.get(Alert, call.alert_id)
    name = lambda uid: db.scalar(select(User.name).where(User.id == uid)) if uid else None  # noqa: E731
    return {**caller_view(call), "caller_name": caller.name, "caller_phone": crypto.decrypt(caller.phone_enc) if caller.phone_enc else None,
            "caller_home": home.unit if home else None, "lat": call.lat, "lng": call.lng, "accuracy_m": call.accuracy_m,
            "located_at": call.located_at, "note": call.note, "place": place_of(db, call), "zone_id": call.zone_id, "alert_id": alert.id,
            "alert_status": alert.status, "accepted_by_name": name(call.accepted_by), "closed_at": call.closed_at, "outcome": call.outcome,
            "incident_id": call.incident_id}
