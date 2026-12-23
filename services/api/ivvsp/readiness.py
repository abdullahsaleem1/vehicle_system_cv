"""Is the town's security working? The figures that a police audit of a housing society asks for.

Everything comes from what the system recorded by itself. What it cannot know, such as the number of trained guards or
the state of a wall, is left for staff to write on the printed report.
"""
from __future__ import annotations

from collections import defaultdict
from datetime import datetime, timedelta, timezone
from statistics import median

from sqlalchemy import String, cast, func, or_, select
from sqlalchemy.orm import Session

from . import followup
from .config import get_settings
from .logic import LOCAL_TZ
from .models import (Alert, AlertType, AuditLog, Camera, CameraHealth, Detection, EdgeSyncBatch, Gate, GateDirection, GateEvent, MembershipStatus, Role,
                     Severity, Society, SocietyMembership, SosCall, StaffGate, StaffZone, User, VisitorPass, Visit, VisitorKind, VisitStatus,
                     Zone)

GOOD_UPTIME = 95.0                      # percent of the period that a camera must have worked
SILENT = timedelta(hours=24)            # a connected camera that sees no vehicle for this long may be covered or turned away
ALERT_MINUTES, SOS_MINUTES = 5, 2       # the longest that a high alert and an SOS call should wait for an answer
WAITING = timedelta(days=3)             # an application to be a resident
DOWN = (CameraHealth.OFFLINE.value, CameraHealth.OFFLINE_CACHING.value)


def _hours(delta: timedelta) -> float:
    return delta.total_seconds() / 3600


def _count(db: Session, *conds) -> int:
    return db.scalar(select(func.count()).where(*conds)) or 0


def _down_hours(events: list[tuple[datetime, str]], start: datetime, end: datetime, saved: list[tuple[datetime, datetime]],
                first: str) -> tuple[float, int]:
    """Hours without a recording, and how often that began. ``events`` are the status changes, oldest first."""
    hours, times, state, since = 0.0, 0, first, start
    for at, status in [*[(max(a, start), s) for a, s in events if a > start], (end, "end")]:
        if status in DOWN and state in DOWN:
            continue
        if state in DOWN and at > since:
            lost = _hours(at - since)
            for a, b in saved:                       # an edge device kept recording and sent it later
                lost -= max(0.0, _hours(min(at, b) - max(since, a)))
            if lost > 0:
                hours, times = hours + lost, times + 1
        since, state = at, status
    return hours, times


def _cameras(db: Session, zones, start: datetime, now: datetime) -> list[dict]:
    cams = db.scalars(select(Camera).where(Camera.enabled.is_(True), Camera.zone_id.in_(zones)).order_by(Camera.name)).all()
    ids = [c.id for c in cams]
    changes, saved = defaultdict(list), defaultdict(list)
    for cam, at, details in db.execute(select(AuditLog.resource_id, AuditLog.created_at, AuditLog.details).where(
            AuditLog.action == "camera.health_changed", AuditLog.resource_type == "camera",
            AuditLog.resource_id.in_([str(i) for i in ids])).order_by(AuditLog.id)):
        changes[cam].append((at, details.get("status", "")))
    for cam, a, b in db.execute(select(EdgeSyncBatch.camera_id, EdgeSyncBatch.offline_from, EdgeSyncBatch.offline_to).where(
            EdgeSyncBatch.camera_id.in_(ids), EdgeSyncBatch.offline_to > start, EdgeSyncBatch.offline_from.is_not(None))):
        saved[cam].append((a, b))
    seen = dict(db.execute(select(Detection.camera_id, func.max(Detection.detected_at)).where(
        Detection.camera_id.in_(ids), Detection.detected_at > start).group_by(Detection.camera_id)).all())
    names = dict(db.execute(select(Gate.id, Gate.name)).all())
    out = []
    for c in cams:
        events, begin = changes[str(c.id)], max(start, c.created_at)
        before = [s for a, s in events if a <= begin]
        # No change on record: a camera that never worked is off, and any other has been as it is now
        first = before[-1] if before else CameraHealth.OFFLINE.value if events or not c.last_seen_at else c.health_status.value
        hours, times = _down_hours(events, begin, now, saved[c.id], first)
        whole = max(_hours(now - begin), 0.01)
        works = c.health_status.value not in DOWN
        out.append({"id": c.id, "name": c.name, "zone_id": c.zone_id, "gate": names.get(c.gate_id), "status": c.health_status,
                    "working": works, "uptime": round(100 * max(0.0, 1 - hours / whole), 1), "hours_down": round(hours, 1),
                    "times_down": times, "last_seen_at": c.last_seen_at, "last_vehicle_at": seen.get(c.id),
                    "silent": works and (seen.get(c.id) or begin) < now - SILENT})
    return out


def _gates(db: Session, zones, start: datetime, now: datetime) -> list[dict]:
    gates = db.scalars(select(Gate).where(Gate.active.is_(True), Gate.zone_id.in_(zones)).order_by(Gate.name)).all()
    cams = {(g, x) for g, w in db.execute(select(Camera.gate_id, Camera.gate_direction).where(Camera.enabled.is_(True), Camera.gate_id.is_not(None)))
            for x in ((GateDirection.ENTRY, GateDirection.EXIT) if w == GateDirection.BOTH else (w,))}
    guards = dict(db.execute(select(StaffGate.gate_id, func.count()).join(User, User.id == StaffGate.user_id).where(
        User.is_active.is_(True), User.role == Role.GUARD).group_by(StaffGate.gate_id)).all())
    day = func.date(func.timezone(str(LOCAL_TZ), GateEvent.occurred_at))
    rows = defaultdict(dict)
    for gate, way, d, n in db.execute(select(GateEvent.gate_id, GateEvent.direction, day, func.count()).where(
            GateEvent.gate_id.in_([g.id for g in gates]), GateEvent.occurred_at > start).group_by(GateEvent.gate_id, GateEvent.direction, day)):
        rows[gate][way, d] = n
    out = []
    for g in gates:
        found = rows[g.id]
        # Whole days only, and none from before the gate was in use
        begun = db.scalar(select(func.min(GateEvent.occurred_at)).where(GateEvent.gate_id == g.id))
        d, days = max(start, begun or now).astimezone(LOCAL_TZ).date() + timedelta(days=1), []
        while d < now.astimezone(LOCAL_TZ).date():
            days.append(d)
            d += timedelta(days=1)
        with_record = {k[1] for k in found}
        out.append({"id": g.id, "name": g.name, "entry_camera": (g.id, GateDirection.ENTRY) in cams, "exit_camera": (g.id, GateDirection.EXIT) in cams,
                    "guards": guards.get(g.id, 0), "entries": sum(n for (w, _), n in found.items() if w == GateDirection.ENTRY),
                    "exits": sum(n for (w, _), n in found.items() if w == GateDirection.EXIT),
                    "days_without_record": [x for x in days if x not in with_record]})
    return out


def _response(db: Session, zones, start: datetime, now: datetime) -> dict:
    first = (select(AuditLog.resource_id.label("alert"), func.min(AuditLog.created_at).label("at")).where(
        AuditLog.resource_type == "alert", AuditLog.actor_id.is_not(None), AuditLog.created_at > start).group_by(AuditLog.resource_id).subquery())
    alerts = db.execute(select(Alert.created_at, first.c.at).join(first, first.c.alert == cast(Alert.id, String), isouter=True).where(
        Alert.severity == Severity.HIGH, Alert.alert_type != AlertType.SOS, Alert.created_at > start, Alert.zone_id.in_(zones))).all()
    calls = db.execute(select(SosCall.created_at, func.coalesce(SosCall.accepted_at, SosCall.closed_at)).where(
        SosCall.created_at > start, SosCall.zone_id.in_(zones))).all()

    def answers(rows, limit):
        waiting = sum(b is None and now - a > timedelta(minutes=limit) for a, b in rows)      # a new one is not late yet
        minutes = [(b - a).total_seconds() / 60 for a, b in rows if b]
        return {"total": len(minutes) + waiting, "answered": len(minutes), "in_time": sum(m <= limit for m in minutes),
                "median_minutes": round(median(minutes), 1) if minutes else None, "limit_minutes": limit}
    return {"alerts": answers(alerts, ALERT_MINUTES), "sos": answers(calls, SOS_MINUTES)}


def _check(key: str, title: str, status: str, finding: str, action: str | None = None) -> dict:
    return {"key": key, "title": title, "status": status, "finding": finding, "action": action if status not in ("ok", "none") else None}


def _names(items: list[str]) -> str:
    return ", ".join(items[:4]) + (f" and {len(items) - 4} more" if len(items) > 4 else "")


def _n(count: int, one: str) -> str:
    return f"{count} {one}" + ("" if count == 1 else "s")


def _camera_checks(cams: list[dict], places) -> list[dict]:
    checks = []
    off = [c for c in cams if not c["working"]]
    checks.append(_check(
        "cameras_working", "Cameras working now", "problem" if off or not cams else "ok",
        f"{len(cams) - len(off)} of {len(cams)} cameras work." + (f" Not working: {_names([c['name'] for c in off])}." if off else "") if cams
        else "There are no cameras.", "Repair or reconnect these cameras." if cams else "Add cameras under Zones & Devices."))
    if cams:
        weak = [c for c in cams if c["uptime"] < GOOD_UPTIME]
        checks.append(_check("camera_uptime", "Cameras during the period", "attention" if weak else "ok",
                             f"On average the cameras worked {sum(c['uptime'] for c in cams) / len(cams):.1f}% of the time."
                             + (f" Below {GOOD_UPTIME:.0f}%: {_names([c['name'] for c in weak])}." if weak else ""),
                             "Check the power and the network of these cameras."))
        silent = [c["name"] for c in cams if c["silent"]]
        checks.append(_check("camera_view", "Cameras that see traffic", "none" if len(off) == len(cams) else "attention" if silent else "ok",
                             "No camera works now." if len(off) == len(cams) else
                             f"Connected, but no vehicle for 24 hours: {_names(silent)}." if silent else "Every working camera saw a vehicle in the last 24 hours.",
                             "Check that the camera is not covered, dirty or turned away."))
    bare = [z.name for z in places if z.id not in {c["zone_id"] for c in cams}]
    checks.append(_check("coverage", "Every zone has a camera", "problem" if bare else "ok",
                         f"No camera in {_names(bare)}." if bare else f"All {_n(len(places), 'zone')} have cameras.", "Place at least one camera in each zone."))
    return checks


def _gate_checks(db: Session, gates: list[dict], societies: list, start: datetime) -> tuple[list[dict], dict]:
    checks = []
    half = [g["name"] for g in gates if not (g["entry_camera"] and g["exit_camera"])]
    checks.append(_check("gate_cameras", "Cameras at every gate", "problem" if half else "ok",
                         f"An entry or an exit camera is missing at {_names(half)}." if half else f"All {_n(len(gates), 'gate')} have an entry and an exit camera.",
                         "Without both, the record of who is inside has holes."))
    gaps = [g for g in gates if g["days_without_record"]]
    never = [g["name"] for g in gates if not g["entries"] + g["exits"]]
    total = sum(g["entries"] + g["exits"] for g in gates)
    text = f"{total:,} entries and exits were recorded."
    text += f" No record at all at {_names(never)}." if never else ""
    text += f" Days with no record: {_names([g['name'] + ' (' + str(len(g['days_without_record'])) + ')' for g in gaps])}." if gaps else ""
    checks.append(_check("gate_records", "Entry and exit records", "problem" if never or gaps else "ok", text,
                         "Find out what happened at the gate on these days."))
    visit = [Visit.society_id.in_(societies), Visit.created_at > start]
    people = {"visits": _count(db, *visit), "visitors_with_pass": _count(db, *visit, Visit.kind == VisitorKind.VISITOR),
              "without_pass": _count(db, *visit, Visit.kind == VisitorKind.UNKNOWN), "exit_not_seen": _count(db, *visit, Visit.status == VisitStatus.EXIT_NOT_SEEN),
              "passes_made": _count(db, VisitorPass.society_id.in_(societies), VisitorPass.created_at > start)}
    share = people["without_pass"] / people["visits"] if people["visits"] else 0
    checks.append(_check("visitor_records", "Visitor records", "attention" if share > 0.1 else "ok",
                         f"{people['visitors_with_pass']} of {_n(people['visits'], 'visit')} had a visitor pass, and {people['without_pass']} "
                         f"({share:.0%}) were neither a resident nor a visitor with a pass.", "Ask residents to make a pass for each visitor, or make it at the gate."))
    bare = [g["name"] for g in gates if not g["guards"]]
    checks.append(_check("gate_guards", "Guards at every gate", "attention" if bare else "ok",
                         f"No guard account is assigned to {_names(bare)}." if bare else "Every gate has a guard account.",
                         "Assign a guard under User Management."))
    return checks, people


def _people_checks(db: Session, zones: list, societies: list, now: datetime) -> tuple[list[dict], dict]:
    checks = []
    residents = waiting = 0
    if societies:
        mine = SocietyMembership.society_id.in_(societies)
        residents = _count(db, mine, SocietyMembership.status == MembershipStatus.APPROVED)
        waiting = _count(db, mine, SocietyMembership.status == MembershipStatus.PENDING, SocietyMembership.created_at < now - WAITING)
        checks.append(_check("resident_records", "Resident records", "attention" if waiting or not residents else "ok",
                             f"{_n(residents, 'resident')} on record." + (f" {_n(waiting, 'application')} waited longer than {WAITING.days} days." if waiting else ""),
                             "Answer the waiting applications under Residents." if waiting else "Ask residents to join in the app."))
    staff = db.scalars(select(User).where(User.role != Role.CITIZEN, User.is_active.is_(True), or_(
        User.zone_id.in_(zones), User.society_id.in_(societies), User.id.in_(select(StaffZone.user_id).where(StaffZone.zone_id.in_(zones)))))).all()
    roles = defaultdict(int)
    for u in staff:
        roles[u.role.value] += 1
    open_doors = [u.name for u in staff if u.role.value in get_settings().mfa_roles and not u.totp_enabled]
    checks.append(_check("staff_accounts", "Staff accounts", "attention" if open_doors else "ok",
                         f"{_n(len(staff), 'staff account')}." + (f" Two-step login is not set up for {_names(open_doors)}." if open_doors else
                                                                 " Every administrator uses two-step login."),
                         "These people set it up the next time they sign in. Switch off accounts that nobody uses."))
    return checks, {"residents": residents, "applications_waiting": waiting, "staff": dict(roles)}


def _response_checks(response: dict, c: dict) -> list[dict]:
    """``c``: the figures of the residents' reports and complaints."""
    checks = []
    for key, title, what, action in (("alerts", "Answers to high alerts", "high alert", "Make sure that someone watches the alerts at every hour."),
                                     ("sos", "Answers to SOS calls", "SOS call", "Look at each late call with the control room.")):
        r = response[key]
        late = r["total"] - r["in_time"]
        status = "none" if not r["total"] else "ok" if not late else "problem" if key == "sos" or late > r["total"] / 4 else "attention"
        checks.append(_check(f"response_{key}", title, status, f"No {what}s in this period." if not r["total"] else
                             f"Answered within {r['limit_minutes']} minutes: {r['in_time']} of {r['total']}."
                             + (f" A typical answer took {r['median_minutes']:g} minutes." if r["median_minutes"] is not None else "")
                             + (f" Nobody answered {r['total'] - r['answered']}." if r["total"] > r["answered"] else ""), action))
    checks.append(_check("complaints", "Residents' reports and complaints", "attention" if c["late"] or c["answered_in_time"] < c["answered"] else "ok" if c["answered"] or c["open"] else "none",
                         f"{c['open']} open, {c['late']} late. {c['answered_in_time']} of {c['answered']} answers came in time." if c["answered"] or c["open"]
                         else "No reports in this period.", "Answer the late reports first."))
    return checks


def report(db: Session, scope, society: Society | None, days: int = 30, now: datetime | None = None) -> dict:
    """``scope``: the zones the account may see. Without a society: every zone in reach, also those of no society."""
    now = now or datetime.now(timezone.utc)
    start = now - timedelta(days=days)
    stmt = select(Zone).order_by(Zone.name)
    if scope is not None:
        stmt = stmt.where(Zone.id.in_(scope))
    if society is not None:
        stmt = stmt.where(Zone.society_id == society.id)
    places = db.scalars(stmt).all()
    zones = [z.id for z in places]
    societies = [society.id] if society else list({z.society_id for z in places if z.society_id})
    cams, gates, response = _cameras(db, zones, start, now), _gates(db, zones, start, now), _response(db, zones, start, now)
    complaints = followup.figures(db, frozenset(zones), days, now)
    # A town without gates is watched by its street cameras alone
    gate_checks, people = _gate_checks(db, gates, societies, start) if gates else ([], None)
    staff_checks, staff = _people_checks(db, zones, societies, now)
    return {"society": society, "since": start, "until": now, "days": days, "zones": [z.name for z in places],
            "checks": _camera_checks(cams, places) + gate_checks + staff_checks + _response_checks(response, complaints), "cameras": cams,
            "gates": gates, "people": people, **staff, "response": response, "complaints": complaints}
