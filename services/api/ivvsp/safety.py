"""Accidents and dangerous driving: the vehicles involved, the staff's response, repeat drivers and dangerous roads.

Everything about an incident is kept in its alert, so no table is added:

    details = {"event_type": "accident", "occurred_at": ..., "camera_id": ..., "track_ids": [7, 9],
               "pictures": [stored pictures, before to after],
               "vehicles": [{"track_id": 7, "plate": "LEA1856", "detection_id": ..., "type": "car", "color": "White",
                             "make": "Toyota", "model": "Corolla", "left_scene": true, "left_after_s": 11.0}, ...],
               "response": {"outcome": "confirmed", "called_1122_at": ..., "called_1122_by": ..., "injured": 1, "note": ...}}

The camera reports an incident at once, usually before or after it has read the plates, so a vehicle and its incident
are joined here by the camera's track number (:func:`join_vehicle` and :func:`known_vehicles`).
"""
from __future__ import annotations

import uuid
from collections import defaultdict
from datetime import datetime, timedelta, timezone

from sqlalchemy import and_, func, not_, or_, select
from sqlalchemy.orm import Session

from .common import display_plate, haversine_km
from .logic import (LOCAL_TZ, _json, alert_dict, detection_dict, media_url, raise_alert, trusted_plate_of, zone_managers)
from .models import (Alert, AlertStatus, AlertType, Camera, Detection, RegistryVehicle, Role, Severity, StaffZone, User, Zone)
from .realtime import hub

JOIN_WINDOW = timedelta(minutes=10)       # a worker counts its tracks from 1 again after a restart
SAME_ACCIDENT = timedelta(seconds=90)     # a second report from the same camera within this is the same accident
BEFORE, AFTER = timedelta(minutes=2), timedelta(minutes=10)      # the vehicles shown with an accident
NEARBY_KM = 1.5
DRIVING = {"wrong_way": "Wrong-way driving", "sudden_decel": "Sudden hard braking", "speed": "Speeding"}
INCIDENTS = (AlertType.ACCIDENT, AlertType.ANOMALY)


def occurred(a: Alert) -> datetime:
    at = a.details.get("occurred_at")
    when = datetime.fromisoformat(at) if at else a.created_at
    return when if when.tzinfo else when.replace(tzinfo=timezone.utc)


def _vehicle(det: Detection, zone: Zone) -> dict:
    return {"plate": trusted_plate_of(det, zone), "detection_id": str(det.id), "type": det.vehicle_type, "color": det.color,
            "make": det.make, "model": det.model}


def known_vehicles(db: Session, camera: Camera, zone: Zone, track_ids: list[int], when: datetime) -> list[dict]:
    """One entry for each track of an incident, filled in for the vehicles the camera has already reported."""
    seen = {}
    for d in db.scalars(select(Detection).where(
            Detection.camera_id == camera.id, Detection.track_id.in_(track_ids),
            Detection.detected_at.between(when - JOIN_WINDOW, when + JOIN_WINDOW)).order_by(Detection.detected_at)):
        seen[d.track_id] = _vehicle(d, zone)
    return [{"track_id": t, "plate": None, **seen.get(t, {})} for t in track_ids]


def join_vehicle(db: Session, det: Detection, camera: Camera, zone: Zone) -> None:
    """The camera has just reported a vehicle: add it to the incidents that name its track."""
    if det.track_id is None:
        return
    rows = db.scalars(select(Alert).where(
        Alert.zone_id == zone.id, Alert.alert_type.in_(INCIDENTS), Alert.created_at > datetime.now(timezone.utc) - timedelta(hours=1),
        Alert.details["camera_id"].astext == str(camera.id), Alert.details["track_ids"].contains([det.track_id]),
    ).with_for_update(of=Alert)).all()
    for a in rows:
        if abs(occurred(a) - det.detected_at) > JOIN_WINDOW:
            continue
        mine = _vehicle(det, zone)
        a.details = {**a.details, "vehicles": [{**v, **mine} if v["track_id"] == det.track_id else v
                                               for v in a.details.get("vehicles", [])]}
        if a.plate is None and len(a.details["vehicles"]) == 1:
            a.plate = mine["plate"]
        db.flush()
        hub.publish("alert.updated", _json(alert_dict(a)), zone_id=a.zone_id)


def zone_officers(db: Session, zone_id: uuid.UUID) -> set[uuid.UUID]:
    extra = select(StaffZone.user_id).where(StaffZone.zone_id == zone_id)
    return set(db.scalars(select(User.id).where(User.is_active.is_(True), User.role == Role.OFFICER,
                                                or_(User.zone_id == zone_id, User.id.in_(extra)))).all())


def open_accident(db: Session, camera: Camera, when: datetime) -> Alert | None:
    rows = db.scalars(select(Alert).where(
        Alert.alert_type == AlertType.ACCIDENT, Alert.zone_id == camera.zone_id, Alert.status != AlertStatus.CLOSED,
        Alert.details["camera_id"].astext == str(camera.id)).order_by(Alert.created_at.desc()).limit(5).with_for_update()).all()
    return next((a for a in rows if abs(occurred(a) - when) <= SAME_ACCIDENT), None)


def report_accident(db: Session, camera: Camera, zone: Zone, when: datetime, details: dict) -> Alert:
    """Raise the alarm for the zone's supervisors, control room and officers, or add to the alarm that is already open."""
    tracks = details["track_ids"]
    vehicles = known_vehicles(db, camera, zone, tracks, when)
    same = open_accident(db, camera, when)
    if same is not None:
        d = same.details
        d = {**d, "track_ids": d["track_ids"] + [t for t in tracks if t not in d["track_ids"]],
             "vehicles": d["vehicles"] + [v for v in vehicles if v["track_id"] not in d["track_ids"]],
             "reports": d.get("reports", []) + details.get("reports", []),
             "pictures": (d.get("pictures", []) + details.get("pictures", []))[:8],
             "confidence": max(d.get("confidence") or 0, details.get("confidence") or 0)}
        same.details = d
        db.flush()
        hub.publish("alert.updated", _json(alert_dict(same)), zone_id=same.zone_id)
        return same
    return raise_alert(db, alert_type=AlertType.ACCIDENT, severity=Severity.HIGH, title=f"Possible accident at {camera.name}",
                       zone_id=zone.id, details={**details, "vehicles": vehicles},
                       extra_recipients=zone_officers(db, zone.id))


def update_accident(db: Session, camera: Camera, reference: str, vehicles: list[dict]) -> Alert | None:
    """The camera kept watching the vehicles of an accident, and now says which of them drove away."""
    a = db.scalars(select(Alert).where(
        Alert.alert_type == AlertType.ACCIDENT, Alert.zone_id == camera.zone_id,
        Alert.details["camera_id"].astext == str(camera.id),
        or_(Alert.details["client_event_id"].astext == reference,
            Alert.details["reports"].contains([reference]))).with_for_update(of=Alert)).first()
    if a is None:
        return None
    news = {v["track_id"]: {"left_scene": bool(v.get("left_scene")), "left_after_s": v.get("left_after_s")}
            for v in vehicles if v.get("track_id") is not None}
    a.details = {**a.details, "vehicles": [{**v, **news.get(v["track_id"], {})} for v in a.details["vehicles"]]}
    db.flush()
    hub.publish("alert.updated", _json(alert_dict(a)), zone_id=a.zone_id)
    return a


# --------------------------------------------------------------------------- what staff see
def _seen(d: Detection, *, km: float | None = None) -> dict:
    return {**detection_dict(d), "distance_km": round(km, 2) if km is not None else None}


def accident_view(db: Session, a: Alert, scope: frozenset | None) -> dict:
    """An accident with its vehicles, where they were seen next, and who else was there."""
    when = occurred(a)
    camera = db.get(Camera, uuid.UUID(a.details["camera_id"])) if a.details.get("camera_id") else None
    data = {**alert_dict(a), "occurred_at": when, "pictures": [media_url(p) for p in a.details.get("pictures", [])],
            "lat": camera.lat if camera else None, "lng": camera.lng if camera else None, "witnesses": [], "seen_after": []}
    if camera is None:
        return data
    involved = {v["track_id"] for v in a.details.get("vehicles", [])}
    plates = {v["plate"] for v in a.details.get("vehicles", []) if v.get("plate")}

    here = db.scalars(select(Detection).where(
        Detection.camera_id == camera.id, Detection.detected_at.between(when - BEFORE, when + AFTER))
        .order_by(Detection.detected_at).limit(100)).all()
    data["witnesses"] = [_seen(d) for d in here if d.track_id not in involved and (d.plate is None or d.plate not in plates)]

    stmt = select(Camera).where(Camera.id != camera.id)
    if scope is not None:
        stmt = stmt.where(Camera.zone_id.in_(scope))
    around = {c.id: km for c in db.scalars(stmt)
              if (km := haversine_km(camera.lat, camera.lng, c.lat, c.lng)) <= NEARBY_KM}
    if around or plates:
        reach = or_(Detection.camera_id.in_(around), Detection.plate.in_(plates))
        later = select(Detection).where(Detection.camera_id != camera.id, reach,
                                        Detection.detected_at.between(when, when + AFTER))
        if scope is not None:
            later = later.where(Detection.zone_id.in_(scope))
        data["seen_after"] = [{**_seen(d, km=around.get(d.camera_id)), "involved": bool(d.plate and d.plate in plates)}
                              for d in db.scalars(later.order_by(Detection.detected_at).limit(100))]
        data["seen_after"].sort(key=lambda x: not x["involved"])
    return data


# An alert that staff dismissed was not an offence
_dismissed = and_(Alert.status == AlertStatus.CLOSED, func.coalesce(Alert.admin_action, "").like("dismiss%"))


def _incident_rows(db: Session, scope: frozenset | None, since: datetime) -> list[Alert]:
    stmt = select(Alert).where(Alert.alert_type.in_((*INCIDENTS, AlertType.SPEED)), Alert.created_at >= since, not_(_dismissed))
    if scope is not None:
        stmt = stmt.where(Alert.zone_id.in_(scope))
    return list(db.scalars(stmt.order_by(Alert.created_at.desc())).all())


def _kind(a: Alert) -> str:
    return "speed" if a.alert_type == AlertType.SPEED else a.details.get("event_type", a.alert_type.value)


def _place(a: Alert) -> str | None:
    return a.details.get("camera") or a.details.get("last_camera") or a.details.get("camera_b")


def drivers(db: Session, scope: frozenset | None, days: int, at_least: int, plate: str | None = None) -> list[dict]:
    """Plates with several dangerous-driving alerts. Being in an accident is listed, but it is not counted as an offence:
    a camera cannot tell whose fault it was."""
    found: dict[str, dict] = defaultdict(lambda: {"offences": 0, "accidents": 0, "kinds": defaultdict(int), "events": []})
    for a in _incident_rows(db, scope, datetime.now(timezone.utc) - timedelta(days=days)):
        kind = _kind(a)
        if a.alert_type == AlertType.ACCIDENT:
            plates, times = {v["plate"] for v in a.details.get("vehicles", []) if v.get("plate")}, 1
        elif kind in DRIVING and a.plate:
            plates, times = {a.plate}, max(1, int(a.details.get("sightings") or 1))
        else:
            continue
        for p in plates:
            row = found[p]
            if kind == "accident":
                row["accidents"] += 1
            else:
                row["offences"] += times
                row["kinds"][kind] += times
            row["events"].append({"alert_id": a.id, "kind": kind, "title": a.title, "at": occurred(a), "times": times,
                                  "place": _place(a), "status": a.status, "zone_id": a.zone_id})
    keep = {p: r for p, r in found.items() if (p == plate if plate else r["offences"] >= at_least)}
    known = {v.plate: v for v in db.scalars(select(RegistryVehicle).where(RegistryVehicle.plate.in_(keep)))}
    return sorted(({"plate": p, "plate_display": display_plate(p), **r, "kinds": dict(r["kinds"]),
                    "last_at": max(e["at"] for e in r["events"]),
                    "vehicle": f"{known[p].color} {known[p].make} {known[p].model}" if p in known else None}
                   for p, r in keep.items()), key=lambda r: (-r["offences"], -r["accidents"], r["plate"]))


def roads(db: Session, scope: frozenset | None, days: int) -> list[dict]:
    """Incidents at each camera, worst place first."""
    stmt = select(Camera, Zone.name).join(Zone, Zone.id == Camera.zone_id)
    if scope is not None:
        stmt = stmt.where(Camera.zone_id.in_(scope))
    places = {str(c.id): {"camera_id": c.id, "camera_name": c.name, "zone_id": c.zone_id, "zone_name": zone, "lat": c.lat,
                          "lng": c.lng, "accidents": 0, "wrong_way": 0, "speeding": 0, "stopped": 0, "other": 0,
                          "hours": [0] * 24}
              for c, zone in db.execute(stmt).all()}
    by_name = {(p["zone_id"], p["camera_name"]): p for p in places.values()}
    column = {"accident": "accidents", "wrong_way": "wrong_way", "speed": "speeding", "stopped_vehicle": "stopped"}
    for a in _incident_rows(db, scope, datetime.now(timezone.utc) - timedelta(days=days)):
        p = places.get(a.details.get("camera_id")) or by_name.get((a.zone_id, _place(a)))
        if p is not None:
            p[column.get(_kind(a), "other")] += max(1, int(a.details.get("sightings") or 1))
            p["hours"][occurred(a).astimezone(LOCAL_TZ).hour] += 1
    rows = [{**p, "total": sum(p[k] for k in (*column.values(), "other")),
             "worst_hour": max(range(24), key=p["hours"].__getitem__) if any(p["hours"]) else None} for p in places.values()]
    return sorted((r for r in rows if r["total"]), key=lambda r: (-r["accidents"], -r["total"], r["camera_name"]))
