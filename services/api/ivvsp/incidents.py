"""Incident search: which vehicles were near a place at a time, and which of them deserve a closer look first.

Every vehicle keeps the reasons for its place in the list. The points only order the list: they say where to look
first, not who did it, and staff read the reasons, not a number.
"""
from __future__ import annotations

import uuid
from dataclasses import dataclass, field
from datetime import datetime, timedelta

import numpy as np
from sqlalchemy import Date, cast, func, or_, select
from sqlalchemy.dialects.postgresql import distinct_on
from sqlalchemy.orm import Session, joinedload

from .common import display_plate, haversine_km
from .describe import NEAR, Description, understand
from .gates import is_resident
from .logic import LOCAL_TZ, active_watch_entry, detection_dict, trusted_plate_of
from .models import (Alert, AlertType, Camera, Detection, Incident, RegistrationStatus, RegistryVehicle, Visit, VisitorKind,
                     VisitStatus, Zone)

MAX_DETECTIONS = 3000            # of one search; a busy street has a few hundred in half an hour
MAX_VEHICLES = 100
OTHER_INCIDENTS = 20             # the nearest in time are compared
OTHER_DAYS = 30
OFTEN_DAYS = 8                   # seen here on this many of the last 30 days: someone who lives or works here
LEFT_WITHIN = timedelta(minutes=20)
# Pictures of two different vehicles reach this 1 time in 900, of one vehicle 7 times in 10
# (docs/report/results/vehicle_details.json). Stricter than the similar-vehicle search, because one search here makes
# thousands of comparisons.
SAME_LOOK = 0.6
HIGH, MEDIUM = 50, 25

PROBLEM_ALERTS = {
    AlertType.PLATE_MISMATCH: (35, ""),
    AlertType.CLONE: (35, "The same plate was seen in two distant places"),
}
DRIVING_ALERTS = {AlertType.ACCIDENT, AlertType.ANOMALY, AlertType.SPEED, AlertType.UNUSUAL_VISIT}


@dataclass
class Reason:
    code: str
    text: str
    points: int


@dataclass
class Vehicle:
    sightings: list[Detection]
    plate: str | None                    # only when it was read well enough
    reasons: list[Reason] = field(default_factory=list)
    resident: bool = False
    often_here: bool = False
    last_seen: Detection | None = None
    whereabouts: str | None = None       # inside | left

    @property
    def best(self) -> Detection:
        return max(self.sightings, key=lambda d: (d.snapshot_path is not None, d.vehicle_confidence))

    @property
    def score(self) -> int:
        return sum(r.points for r in self.reasons)

    @property
    def level(self) -> str:
        return "high" if self.score >= HIGH else "medium" if self.score >= MEDIUM else "low"

    def add(self, code: str, text: str, points: int) -> None:
        self.reasons.append(Reason(code, text, points))


# --------------------------------------------------------------------------- appearance
def _is_motorcycle(d: Detection) -> bool:
    return (d.vehicle_type or "").lower() == "motorcycle"


def could_be_same(a: Detection, b: Detection) -> bool:
    """No detail that both pictures show speaks against it. Motorcycles are left out: their pictures show the rider."""
    if _is_motorcycle(a) or _is_motorcycle(b):
        return False
    for x, y in ((a.make, b.make), (a.model, b.model)):
        if x and y and x.lower() != y.lower():
            return False
    x, y = (a.color or "").lower(), (b.color or "").lower()
    return not x or not y or x == y or any({x, y} <= g for g in NEAR)


def _look(a: Detection, b: Detection) -> float:
    if not a.embedding or not b.embedding or a.embedding_version != b.embedding_version or len(a.embedding) != len(b.embedding):
        return 0.0
    return float(np.dot(a.embedding, b.embedding))           # both have length 1


def same_look(a: Detection, b: Detection) -> bool:
    return could_be_same(a, b) and _look(a, b) >= SAME_LOOK


def fits(d: Description, det: Detection) -> str | None:
    """"full", "possible" (a near colour, or a detail that was not read) or None (something does not fit)."""
    full = True
    colour, body, kind = (det.color or "").lower(), (det.body_type or "").lower(), (det.vehicle_type or "").lower()
    if d.colors:
        near = set().union(*(g for g in NEAR if g & set(d.colors))) if d.colors else set()
        if colour and colour not in d.colors and colour not in near:
            return None
        full &= colour in d.colors
    if d.body_types:
        allowed = {b if b in ("motorcycle", "bus", "truck") else "car" for b in d.body_types}
        if (body and body not in d.body_types) or (not body and kind and kind not in allowed):
            return None
        full &= body in d.body_types or kind in d.body_types
    for wanted, seen in ((d.make, det.make), (d.model, det.model)):
        if wanted:
            if seen and seen.lower() != wanted.lower():
                return None
            full &= bool(seen)
    if d.plate_part:
        if det.plate and d.plate_part not in det.plate:
            return None
        full &= bool(det.plate)
    return "full" if full else "possible"


# --------------------------------------------------------------------------- the search
def cameras_near(db: Session, lat: float, lng: float, radius_m: int, scope) -> list[tuple[Camera, int]]:
    stmt = select(Camera)
    if scope is not None:
        stmt = stmt.where(Camera.zone_id.in_(scope))
    found = [(c, round(haversine_km(lat, lng, c.lat, c.lng) * 1000)) for c in db.scalars(stmt)]
    return sorted([x for x in found if x[1] <= radius_m], key=lambda x: x[1])


def _sightings(db: Session, camera_ids: list[uuid.UUID], since: datetime, until: datetime) -> list[Detection]:
    if not camera_ids:
        return []
    return list(db.scalars(select(Detection).options(joinedload(Detection.camera), joinedload(Detection.zone)).where(
        Detection.camera_id.in_(camera_ids), Detection.detected_at.between(since, until))
        .order_by(Detection.detected_at).limit(MAX_DETECTIONS)))


def group(dets: list[Detection]) -> list[Vehicle]:
    """One entry per vehicle: by plate, and without a readable plate by appearance."""
    by_plate: dict[str, Vehicle] = {}
    unread: list[Vehicle] = []
    for d in dets:
        plate = trusted_plate_of(d, d.zone)
        if plate:
            by_plate.setdefault(plate, Vehicle([], plate)).sightings.append(d)
            continue
        same = next((v for v in unread if same_look(v.sightings[0], d)), None)
        if same:
            same.sightings.append(d)
        else:
            unread.append(Vehicle([d], None))
    return [*by_plate.values(), *unread]


def _minutes(delta: timedelta) -> int:
    return max(1, round(abs(delta.total_seconds()) / 60))


def _plate_reasons(db: Session, vehicles: list[Vehicle], incident: Incident, camera_ids: list[uuid.UUID], scope) -> None:
    known = {v.plate: v for v in vehicles if v.plate}
    if not known:
        return
    at = incident.occurred_at
    # Often seen here: distinct days before the incident
    day = cast(func.timezone(LOCAL_TZ.key, Detection.detected_at), Date)
    days = dict(db.execute(select(Detection.plate, func.count(func.distinct(day))).where(
        Detection.plate.in_(known), Detection.camera_id.in_(camera_ids),
        Detection.detected_at.between(at - timedelta(days=OTHER_DAYS), at - timedelta(hours=1)))
        .group_by(Detection.plate)).all())
    stolen = set(db.scalars(select(RegistryVehicle.plate).where(
        RegistryVehicle.plate.in_(known), RegistryVehicle.status == RegistrationStatus.REPORTED_STOLEN)))
    alerts = select(Alert.plate, Alert.alert_type, Alert.title, Alert.created_at).where(
        Alert.plate.in_(known), Alert.alert_type.in_({*PROBLEM_ALERTS, *DRIVING_ALERTS}),
        Alert.created_at.between(at - timedelta(days=OTHER_DAYS), at + timedelta(days=OTHER_DAYS)))
    if scope is not None:
        alerts = alerts.where(Alert.zone_id.in_(scope))
    by_plate: dict[str, list] = {}
    for row in db.execute(alerts.order_by(Alert.created_at)):
        by_plate.setdefault(row.plate, []).append(row)
    society = db.scalar(select(Zone.society_id).where(Zone.id == incident.zone_id)) if incident.zone_id else None
    visits: dict[str, Visit] = {}
    if society:
        for v in db.scalars(select(Visit).where(
                Visit.society_id == society, Visit.plate.in_(known),
                or_(Visit.entry_at.is_(None), Visit.entry_at <= at + timedelta(hours=1)),
                or_(Visit.exit_at.is_(None), Visit.exit_at >= at - timedelta(hours=1))).order_by(Visit.created_at)):
            visits[v.plate] = v
    last = select(Detection).options(joinedload(Detection.camera), joinedload(Detection.zone)).ext(distinct_on(Detection.plate)).where(
        Detection.plate.in_(known), Detection.detected_at >= at)
    if scope is not None:
        last = last.where(Detection.zone_id.in_(scope))
    latest = {d.plate: d for d in db.scalars(last.order_by(Detection.plate, Detection.detected_at.desc()))}

    for plate, v in known.items():
        v.last_seen = latest.get(plate)
        v.often_here = days.get(plate, 0) >= OFTEN_DAYS
        v.resident = society is not None and is_resident(db, society, plate)
        entry = active_watch_entry(db, plate)
        if entry is not None:
            v.add("watchlist", f"On the watchlist: {entry.reason.value.replace('_', ' ')}", 50)
        elif plate in stolen:
            v.add("stolen", "Registered as stolen", 50)
        mine = by_plate.get(plate, [])
        for kind, (points, text) in PROBLEM_ALERTS.items():
            alert = next((a for a in reversed(mine) if a.alert_type == kind), None)
            if alert:                                    # the mismatch alert says what differs
                v.add(kind.value, alert.title if kind == AlertType.PLATE_MISMATCH else text, points)
        near = [a for a in mine if a.alert_type in DRIVING_ALERTS and abs(a.created_at - at) <= timedelta(hours=2)]
        if near:
            v.add("behaviour", f"Alert around that time: {near[-1].title}", 20)
        visit = visits.get(plate)
        if visit is not None:
            v.whereabouts = "inside" if visit.status == VisitStatus.INSIDE else "left" if visit.exit_at else None
            if visit.kind == VisitorKind.UNKNOWN and not v.resident:
                v.add("no_pass", "Not a resident, and had no visitor pass", 10)
            if visit.exit_at and timedelta(0) <= visit.exit_at - at <= LEFT_WITHIN:
                v.add("left", f"Left through a gate {_minutes(visit.exit_at - at)} min afterwards", 15)


def _other_incidents(db: Session, incident: Incident, scope) -> list[Incident]:
    gap = func.abs(func.extract("epoch", Incident.occurred_at) - incident.occurred_at.timestamp())
    stmt = select(Incident).where(Incident.id != incident.id, Incident.occurred_at.between(
        incident.occurred_at - timedelta(days=OTHER_DAYS), incident.occurred_at + timedelta(days=OTHER_DAYS)))
    if scope is not None:
        stmt = stmt.where(Incident.zone_id.in_(scope))
    return list(db.scalars(stmt.order_by(gap).limit(OTHER_INCIDENTS)))


def _repeat_reasons(db: Session, vehicles: list[Vehicle], incident: Incident, before: timedelta, after: timedelta,
                    radius_m: int, scope) -> None:
    """The same vehicle near other incidents, under the same plate or another one."""
    hits: dict[int, int] = {}
    for other in _other_incidents(db, incident, scope):
        cams = [c.id for c, _ in cameras_near(db, other.lat, other.lng, radius_m, scope)]
        there = _sightings(db, cams, other.occurred_at - before, other.occurred_at + after)
        if not there:
            continue
        plates = {p: d for d in there if (p := trusted_plate_of(d, d.zone))}
        # one matrix instead of a Python loop over every pair
        looks = [d for d in there if d.embedding and not _is_motorcycle(d)]
        when = f"{other.occurred_at.astimezone(LOCAL_TZ):%d %b, %H:%M}"
        name = f"{other.reference} ({other.kind.value.replace('_', ' ')}, {when})"
        for n, v in enumerate(vehicles):
            weight = 5 if v.often_here else 30 if hits.get(n, 0) < 2 else 0
            if v.plate in plates:
                v.add("repeat", f"Also near {name}" + (". It is often in this area" if v.often_here else ""), weight)
                hits[n] = hits.get(n, 0) + 1
                continue
            if v.often_here:
                continue
            mine = [d for d in v.sightings if d.embedding][:3]
            match = _best_look(mine, looks)
            if match is None:
                continue
            plate = trusted_plate_of(match, match.zone)
            if v.plate and plate:
                v.add("repeat_other_plate", f"Looks like the vehicle near {name}, which had the plate {display_plate(plate)}", weight)
            else:
                v.add("repeat_look", f"Looks like a vehicle near {name}", round(weight * 2 / 3))
            hits[n] = hits.get(n, 0) + 1


def _best_look(mine: list[Detection], others: list[Detection]) -> Detection | None:
    best, found = SAME_LOOK, None
    for d in mine:
        if _is_motorcycle(d):
            return None
        same = [o for o in others if o.embedding_version == d.embedding_version and len(o.embedding) == len(d.embedding)]
        if not same:
            continue
        scores = np.asarray([o.embedding for o in same], dtype=np.float32) @ np.asarray(d.embedding, dtype=np.float32)
        for i in np.argsort(-scores):
            if scores[i] < best:
                break
            if could_be_same(d, same[i]):
                best, found = float(scores[i]), same[i]
                break
    return found


def search(db: Session, incident: Incident, *, radius_m: int, before: timedelta, after: timedelta, looks: str | None, scope) -> dict:
    cams = cameras_near(db, incident.lat, incident.lng, radius_m, scope)
    distance = {c.id: m for c, m in cams}
    since, until = incident.occurred_at - before, incident.occurred_at + after
    dets = _sightings(db, list(distance), since, until)
    vehicles = group(dets)
    _plate_reasons(db, vehicles, incident, list(distance), scope)
    _repeat_reasons(db, vehicles, incident, before, after, radius_m, scope)
    wanted = understand(db, looks, scope) if looks and looks.strip() else None
    if wanted is not None and (wanted.colors or wanted.body_types or wanted.make or wanted.plate_part):
        for v in vehicles:
            answers = [fits(wanted, d) for d in v.sightings]
            if "full" in answers:
                v.add("description", "Fits the description", 30)
            elif "possible" in answers:
                v.add("description_possible", "May fit the description: a detail was not read or is close", 10)
    for v in vehicles:
        if v.plate is None and not any(_is_motorcycle(d) for d in v.sightings):
            v.add("no_plate", "The plate was missing or could not be read", 5)
    closest = {id(v): min(abs(d.detected_at - incident.occurred_at) for d in v.sightings) for v in vehicles}
    vehicles.sort(key=lambda v: (-v.score, closest[id(v)]))
    nearest = None
    if not cams:
        every = cameras_near(db, incident.lat, incident.lng, 50_000, scope)
        nearest = {"name": every[0][0].name, "distance_m": every[0][1]} if every else None
    return {
        "since": since, "until": until, "radius_m": radius_m,
        "cameras": [{"id": c.id, "name": c.name, "lat": c.lat, "lng": c.lng, "distance_m": m, "health": c.health_status}
                    for c, m in cams],
        "nearest_camera": nearest, "sightings": len(dets), "capped": len(dets) == MAX_DETECTIONS,
        "vehicles_found": len(vehicles), "not_understood": wanted.unused if wanted else [],
        "vehicles": [{
            "plate": v.plate, "plate_display": display_plate(v.plate), "level": v.level,
            "reasons": [{"code": r.code, "text": r.text} for r in sorted(v.reasons, key=lambda r: -r.points)],
            "resident": v.resident, "often_here": v.often_here, "whereabouts": v.whereabouts,
            "first_at": v.sightings[0].detected_at, "last_at": v.sightings[-1].detected_at, "times_seen": len(v.sightings),
            "closest_m": min(distance[d.camera_id] for d in v.sightings), "detection": detection_dict(v.best),
            "last_seen": {"at": v.last_seen.detected_at, "camera_name": v.last_seen.camera.name,
                          "zone_name": v.last_seen.zone.name} if v.last_seen else None,
        } for v in vehicles[:MAX_VEHICLES]],
    }
