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

import numpy as np
from sqlalchemy import and_, func, not_, or_, select
from sqlalchemy.orm import Session

from .common import display_plate, haversine_km
from .logic import (COLOUR_GROUPS, LOCAL_TZ, _json, alert_dict, detection_dict, media_url, notify, raise_alert, trusted_plate_of,
                    zone_managers)
from .models import (Alert, AlertStatus, AlertType, Camera, Detection, RegistryVehicle, Role, Severity, StaffZone, User,
                     WatchlistEntry, WatchReason, WatchStatus, Zone)
from .realtime import hub

JOIN_WINDOW = timedelta(minutes=10)       # a worker counts its tracks from 1 again after a restart
SAME_ACCIDENT = timedelta(seconds=90)     # a second report from the same camera within this is the same accident
BEFORE, AFTER = timedelta(minutes=2), timedelta(minutes=10)      # the vehicles shown with an accident
NEARBY_KM = 1.5
REMEMBER_FALSE = timedelta(days=30)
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


def false_accidents(db: Session, camera_ids: list[uuid.UUID]) -> dict[str, list[list[float]]]:
    """Places where staff said 'no accident' in the last weeks. The camera is stricter there, so that one odd corner, such
    as a wet road that mirrors the headlights, does not raise the same false alarm every night."""
    out: dict[str, list[list[float]]] = defaultdict(list)
    for d in db.scalars(select(Alert.details).where(
            Alert.alert_type == AlertType.ACCIDENT, Alert.created_at > datetime.now(timezone.utc) - REMEMBER_FALSE,
            Alert.details["response"]["outcome"].astext == "false_alarm",
            Alert.details["camera_id"].astext.in_([str(i) for i in camera_ids])).order_by(Alert.created_at.desc()).limit(500)):
        if d.get("place_share") and d.get("confidence"):
            out[d["camera_id"]].append([*d["place_share"], d["confidence"]])
    return out


# An alert that staff dismissed was not an offence, unless they wrote that it was verified
_dismissed = and_(Alert.status == AlertStatus.CLOSED, func.coalesce(Alert.admin_action, "").like("dismiss%"),
                  not_(func.coalesce(Alert.admin_action, "").ilike("%: verified%")))


# --------------------------------------------------------------------------- vehicles without a readable plate
# On two street cameras, 71% of the pictures of one vehicle score this or more, and 0.11% of the pictures of two
# different vehicles (docs/report/results/vehicle_details.json). Several vehicles are compared here at once, so the limit
# is higher than for a search made by a person.
ALIKE = 0.6
LOOK_BACK = timedelta(days=30)            # how old a picture of a stolen vehicle may be
FOLLOW = timedelta(hours=24)              # how long a vehicle that left an accident is looked for
SAME_LOOK = timedelta(hours=1)


def _alike(a: Detection, b: Detection) -> float:
    """How much two sightings look like one vehicle: 0 when their kind, make or colour clearly differs."""
    if not a.embedding or not b.embedding or a.embedding_version != b.embedding_version:
        return 0.0
    if a.vehicle_type and b.vehicle_type and (a.vehicle_type == "motorcycle") != (b.vehicle_type == "motorcycle"):
        return 0.0
    if a.make and b.make and (a.make, a.model) != (b.make, b.model):
        return 0.0
    names, mine, theirs = set().union(*COLOUR_GROUPS), (a.color or "").lower(), (b.color or "").lower()
    if mine in names and theirs in names and mine != theirs and not any({mine, theirs} <= g for g in COLOUR_GROUPS):
        return 0.0
    return float(np.dot(a.embedding, b.embedding))


def _best(det: Detection, others: list[Detection]) -> tuple[float, Detection | None]:
    return max(((_alike(det, o), o) for o in others), key=lambda x: x[0], default=(0.0, None))


def look_rules(db: Session, det: Detection, camera: Camera, zone: Zone, plate: str | None) -> None:
    """Follow a vehicle by its looks when its plate cannot be read: a stolen one whose plate was taken off or covered,
    and one that drove away from an accident. Both are leads for a person to check, and the alert says so."""
    if not det.embedding:
        return
    if plate is None:
        _stolen_look(db, det, camera, zone)
    _left_accident(db, det, camera, zone, plate)


def _stolen_look(db: Session, det: Detection, camera: Camera, zone: Zone) -> None:
    today = det.detected_at.astimezone(LOCAL_TZ).date()
    wanted = set(db.scalars(select(WatchlistEntry.plate).where(
        WatchlistEntry.status == WatchStatus.ACTIVE, WatchlistEntry.reason == WatchReason.STOLEN,
        or_(WatchlistEntry.expiry_date.is_(None), WatchlistEntry.expiry_date >= today))))
    if not wanted:
        return
    known = db.scalars(select(Detection).where(
        Detection.plate.in_(wanted), Detection.embedding.is_not(None), Detection.embedding_version == det.embedding_version,
        Detection.detected_at.between(det.detected_at - LOOK_BACK, det.detected_at))
        .order_by(Detection.detected_at.desc()).limit(500)).all()
    score, match = _best(det, known)
    if score < ALIKE:
        return
    recent = db.scalar(select(Alert.id).where(
        Alert.alert_type == AlertType.WATCHLIST_HIT, Alert.zone_id == zone.id, Alert.plate == match.plate,
        Alert.created_at > datetime.now(timezone.utc) - SAME_LOOK, Alert.details["by_looks"].astext == "true").limit(1))
    if recent is None:
        raise_alert(db, alert_type=AlertType.WATCHLIST_HIT, severity=Severity.MEDIUM, zone_id=zone.id, plate=match.plate,
                    title=f"Looks like the stolen {display_plate(match.plate)}, with no readable plate"[:200],
                    detection=det, related_detection_id=match.id,
                    details={"camera": camera.name, "zone": zone.name, "reason": "stolen", "by_looks": True,
                             "unconfirmed": True, "similarity": round(score, 2)})


def _left_accident(db: Session, det: Detection, camera: Camera, zone: Zone, plate: str | None) -> None:
    rows = db.scalars(select(Alert).where(
        Alert.alert_type == AlertType.ACCIDENT, not_(_dismissed), Alert.created_at > datetime.now(timezone.utc) - FOLLOW,
        Alert.details["vehicles"].contains([{"left_scene": True, "plate": None}])).with_for_update(of=Alert)).all()
    for a in rows:
        if det.detected_at <= occurred(a) or (det.camera_id == camera.id and det.track_id in a.details["track_ids"]
                                              and str(camera.id) == a.details["camera_id"]):
            continue
        ids = [uuid.UUID(v["detection_id"]) for v in a.details["vehicles"]
               if v.get("left_scene") and not v.get("plate") and v.get("detection_id")]
        score, match = _best(det, list(db.scalars(select(Detection).where(Detection.id.in_(ids)))))
        if score < ALIKE or db.scalar(select(Zone.society_id).where(Zone.id == a.zone_id)) != zone.society_id:
            continue
        leads = a.details.get("leads", [])
        if any(x["camera_id"] == str(camera.id) and abs(datetime.fromisoformat(x["at"]) - det.detected_at) < JOIN_WINDOW for x in leads):
            continue
        a.details = {**a.details, "leads": (leads + [{
            "detection_id": str(det.id), "track_id": match.track_id, "camera_id": str(camera.id), "camera": camera.name,
            "plate": plate, "at": det.detected_at.isoformat(), "similarity": round(score, 2)}])[-20:]}
        db.flush()
        hub.publish("alert.updated", _json(alert_dict(a)), zone_id=a.zone_id)
        notify(db, zone_managers(db, a.zone_id), kind="alert", title=f"May be the vehicle that left: {a.title}"[:200],
               body=f"Seen at {camera.name}" + (f" with plate {display_plate(plate)}" if plate else "") + ". Please check the pictures.",
               ref_type="alert", ref_id=a.id)


# --------------------------------------------------------------------------- what staff see
def _seen(d: Detection, *, km: float | None = None) -> dict:
    return {**detection_dict(d), "distance_km": round(km, 2) if km is not None else None}


def accident_view(db: Session, a: Alert, scope: frozenset | None) -> dict:
    """An accident with its vehicles, where they were seen next, and who else was there."""
    when = occurred(a)
    camera = db.get(Camera, uuid.UUID(a.details["camera_id"])) if a.details.get("camera_id") else None
    data = {**alert_dict(a), "occurred_at": when, "pictures": [media_url(p) for p in a.details.get("pictures", [])],
            "lat": camera.lat if camera else None, "lng": camera.lng if camera else None, "witnesses": [], "seen_after": []}
    leads = {x["detection_id"]: x for x in a.details.get("leads", [])}
    stmt = select(Detection).where(Detection.id.in_([uuid.UUID(i) for i in leads]))
    if scope is not None:
        stmt = stmt.where(Detection.zone_id.in_(scope))
    data["leads"] = [{**_seen(d), "similarity": leads[str(d.id)]["similarity"]}
                     for d in db.scalars(stmt.order_by(Detection.detected_at))] if leads else []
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
