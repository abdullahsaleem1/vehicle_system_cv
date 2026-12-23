"""Vehicle search by description (FR-17): "red Mehran near Gate 2 last night", without a plate.

A small word list turns the sentence into filters. Nothing is guessed: words that were not understood are returned, so
the person sees what the search did not use.
"""
from __future__ import annotations

import re
import uuid
from dataclasses import dataclass, field
from datetime import datetime, timedelta, timezone

from sqlalchemy import and_, case, func, or_, select
from sqlalchemy.orm import Session

from .logic import LOCAL_TZ
from .models import Camera, Detection, Gate, User, Zone

COLOURS = {
    "white": "white safed", "black": "black kala kali", "silver": "silver", "grey": "grey gray", "red": "red laal lal",
    "maroon": "maroon", "orange": "orange", "yellow": "yellow peela peeli", "green": "green hara hari",
    "blue": "blue neela neeli", "beige": "beige cream golden", "brown": "brown"}
# What people and the camera often call by the other name
NEAR = [{"silver", "grey"}, {"white", "silver"}, {"red", "maroon"}, {"maroon", "brown"}, {"black", "grey"},
        {"beige", "white"}, {"beige", "silver"}, {"beige", "brown"}, {"orange", "red"}, {"orange", "yellow"}, {"black", "blue"}]
BODIES = {"hatchback": "hatchback", "sedan": "sedan saloon", "suv": "suv jeep crossover", "van": "van wagon", "pickup": "pickup dala",
          "rickshaw": "rickshaw qingqi chingchi", "truck": "truck lorry", "bus": "bus coach",
          "motorcycle": "motorcycle motorbike bike"}
# Models the cameras can name (services/vision, trained on Karachi pictures): model -> (make, body type)
MODELS = {
    "Cuore": ("Daihatsu", "hatchback"), "Hijet": ("Daihatsu", "van"), "Mira": ("Daihatsu", "hatchback"),
    "V2": ("FAW", "hatchback"), "X-PV": ("FAW", "van"), "BR-V": ("Honda", "suv"), "City": ("Honda", "sedan"),
    "Civic": ("Honda", "sedan"), "Grace": ("Honda", "sedan"), "Vezel": ("Honda", "suv"), "Sportage": ("Kia", "suv"),
    "Alto": ("Suzuki", "hatchback"), "Bolan": ("Suzuki", "van"), "Carry": ("Suzuki", "pickup"),
    "Cultus": ("Suzuki", "hatchback"), "Every": ("Suzuki", "van"), "Khyber": ("Suzuki", "hatchback"),
    "Liana": ("Suzuki", "sedan"), "Margalla": ("Suzuki", "sedan"), "Mehran": ("Suzuki", "hatchback"),
    "Swift": ("Suzuki", "hatchback"), "Wagon R": ("Suzuki", "hatchback"), "Aqua": ("Toyota", "hatchback"),
    "Axio": ("Toyota", "sedan"), "Corolla": ("Toyota", "sedan"), "Fortuner": ("Toyota", "suv"),
    "Hiace": ("Toyota", "van"), "Hilux": ("Toyota", "pickup"), "Land Cruiser": ("Toyota", "suv"),
    "Passo": ("Toyota", "hatchback"), "Prado": ("Toyota", "suv"), "Premio": ("Toyota", "sedan"),
    "Prius": ("Toyota", "hatchback"), "Vitz": ("Toyota", "hatchback")}
ALIASES = {"suzuki every": "Every", "every van": "Every", "carry dabba": "Bolan", "hiroof": "Bolan", "high roof": "Bolan", "vigo": "Hilux", "revo": "Hilux", "wagonr": "Wagon R",
           "brv": "BR-V", "land cruiser": "Land Cruiser", "landcruiser": "Land Cruiser", "coure": "Cuore", "xpv": "X-PV"}
HOURS = {"morning": (5, 12), "subah": (5, 12), "afternoon": (12, 17), "evening": (17, 21), "shaam": (17, 21), "night": (21, 29), "raat": (21, 29)}
FILLER = set("a an the with and in at near on by of to from seen was car cars vehicle gaari gari wali wala colour color coloured "
             "please find show me or ya during around zone camera gate sector between is it that parked passing".split())


@dataclass
class Description:
    colors: list[str] = field(default_factory=list)
    make: str | None = None
    model: str | None = None
    body_types: list[str] = field(default_factory=list)
    plate_part: str | None = None
    since: datetime | None = None
    until: datetime | None = None
    places: list[str] = field(default_factory=list)
    zone_ids: list[uuid.UUID] = field(default_factory=list)
    camera_ids: list[uuid.UUID] = field(default_factory=list)
    unused: list[str] = field(default_factory=list)


def _plain(text: str) -> str:
    return re.sub(r"\s+", " ", re.sub(r"[^\w\s-]", " ", text.lower())).strip()


def _take(text: str, phrase: str) -> tuple[str, bool]:
    """Remove a whole phrase from the text and say whether it was there."""
    new = re.sub(rf"(?<![\w-]){re.escape(phrase)}(?![\w-])", " ", text)
    return new, new != text


def _day(now: datetime, back: int) -> datetime:
    return now.replace(hour=0, minute=0, second=0, microsecond=0) - timedelta(days=back)


def _times(d: Description, text: str, now: datetime) -> str:
    if m := re.search(r"\b(?:last|past) (\d{1,3}) ?(minute|min|hour|hr|day)s?\b", text):
        unit = {"m": "minutes", "h": "hours", "d": "days"}[m[2][0]]
        d.since, d.until = now - timedelta(**{unit: int(m[1])}), now
        return text.replace(m[0], " ")
    back = None
    for phrase, days in (("last night", 1), ("yesterday", 1), ("kal", 1), ("today", 0), ("aaj", 0), ("tonight", 0), ("this", 0)):
        text, found = _take(text, phrase)
        if found:
            back = days
            if phrase in ("last night", "tonight"):
                text += " night"
            break
    for word, (first, last) in HOURS.items():
        text, found = _take(text, word)
        if found:
            start = _day(now, back or 0)
            if back is None and start + timedelta(hours=first) > now:      # "in the evening", said in the morning
                start -= timedelta(days=1)
            d.since, d.until = start + timedelta(hours=first), start + timedelta(hours=last)
            return text
    if back is not None:
        d.since = _day(now, back)
        d.until = d.since + timedelta(days=1)
    return text


def _short(kind: str, name: str) -> str:
    """"gate 2" for "Gate 2 Commercial" and "sector a" for "Ravi Gardens Sector A": what people say."""
    if kind == "camera":                                      # "Airport Road Cam 2": the road, whichever camera
        return re.sub(r" cam(era)? \d+$", "", _plain(name))
    m = re.search(r"\b(gate|sector|zone|phase|block) [a-z0-9]{1,2}\b", _plain(name))
    return m[0] if m else _plain(name)


def _places(db: Session, d: Description, text: str, scope: list[uuid.UUID] | None) -> str:
    """Zones, gates and cameras this person can see, longest name first."""
    inside = (lambda col: col.in_(scope)) if scope is not None else (lambda col: col.is_not(None))
    names: list[tuple[str, str, uuid.UUID]] = [(z.name, "zone", z.id) for z in db.scalars(select(Zone).where(inside(Zone.id)))]
    names += [(g.name, "gate", g.id) for g in db.scalars(select(Gate).where(inside(Gate.zone_id)))]
    names += [(c.name, "camera", c.id) for c in db.scalars(select(Camera).where(inside(Camera.zone_id)))]
    for name, kind, key in sorted(names, key=lambda n: -len(n[0])):
        for phrase in dict.fromkeys((_plain(name), _short(kind, name))):
            if not re.search(rf"(?<![\w-]){re.escape(phrase)}(?![\w-])", text):
                continue
            same = [n for n in names if n[1] == kind and phrase in (_plain(n[0]), _short(kind, n[0]))]
            for other, _, ref in same:
                if kind == "zone":
                    d.zone_ids.append(ref)
                elif kind == "camera":
                    d.camera_ids.append(ref)
                else:
                    d.camera_ids += db.scalars(select(Camera.id).where(Camera.gate_id == ref)).all() or [uuid.UUID(int=0)]
                d.places.append(other)
            text, _ = _take(text, phrase)
            break
    return text


def understand(db: Session, text: str, scope: list[uuid.UUID] | None, now: datetime | None = None) -> Description:
    d, now = Description(), (now or datetime.now(timezone.utc)).astimezone(LOCAL_TZ)
    text = _places(db, d, _plain(text), scope)
    text = _times(d, text, now)
    if m := re.search(r"\bplate (?:has |with |starts with |starting |ending |like )?([a-z]{0,4}-?\d{0,4})\b", text):
        d.plate_part = re.sub(r"[^A-Z0-9]", "", m[1].upper()) or None
        text = text.replace(m[0], " ")
    for phrase, model in [*ALIASES.items(), *((m.lower(), m) for m in sorted(MODELS, key=len, reverse=True) if m != "Every")]:
        text, found = _take(text, phrase)
        if found and d.model is None:
            d.model, d.make = model, MODELS[model][0]
    for make in {m for m, _ in MODELS.values()}:
        text, found = _take(text, make.lower())
        if found and d.make is None:
            d.make = make
    for names, chosen in ((COLOURS, d.colors), (BODIES, d.body_types)):
        for value, words in names.items():
            for word in words.split():
                for form in (word, word + "s"):
                    text, found = _take(text, form)
                    if found and value not in chosen:
                        chosen.append(value)
    d.unused = [w for w in text.split() if w not in FILLER]
    return d


def search(db: Session, d: Description, scope: list[uuid.UUID] | None, limit: int) -> list[tuple[Detection, bool]]:
    """Newest first, full matches before possible ones. A possible match has a near colour, or a detail that the camera
    could not read: a third of the vehicles are too unclear, or of a model the camera does not know."""
    exact, possible = [], []

    def want(column, values: list[str], near: set[str] = frozenset(), instead=None) -> None:
        values = [v.lower() for v in values]
        exact.append(func.lower(column).in_(values))
        other = [column.is_(None) if instead is None else and_(column.is_(None), instead)]
        possible.append(or_(func.lower(column).in_({*values, *near}), *other))

    if d.colors:
        want(Detection.color, d.colors, set().union(*(g for g in NEAR if g & set(d.colors))))
    if d.body_types:
        want(Detection.body_type, d.body_types, instead=func.lower(Detection.vehicle_type).in_(
            {b if b in ("motorcycle", "bus", "truck") else "car" for b in d.body_types}))
    if d.make and not d.model:
        want(Detection.make, [d.make], instead=func.lower(Detection.vehicle_type).in_(["car", "truck"]))
    if d.model:
        body = MODELS[d.model][1]
        want(Detection.model, [d.model], instead=or_(func.lower(Detection.body_type) == body, and_(
            Detection.body_type.is_(None), func.lower(Detection.vehicle_type) == "car")))
    if not exact and not d.plate_part:
        return []
    full = and_(*exact) if exact else Detection.plate.is_not(None)
    stmt = select(Detection, case((full, 1), else_=0).label("full")).where(*possible)
    if d.plate_part:
        stmt = stmt.where(Detection.plate.like(f"%{d.plate_part}%"))
    if scope is not None:
        stmt = stmt.where(Detection.zone_id.in_(scope))
    if d.zone_ids or d.camera_ids:
        stmt = stmt.where(or_(Detection.zone_id.in_(d.zone_ids), Detection.camera_id.in_(d.camera_ids)))
    if d.since:
        stmt = stmt.where(Detection.detected_at >= d.since)
    if d.until:
        stmt = stmt.where(Detection.detected_at < d.until)
    rows = db.execute(stmt.order_by(case((full, 1), else_=0).desc(), Detection.detected_at.desc()).limit(limit)).all()
    return [(det, bool(ok)) for det, ok in rows]
