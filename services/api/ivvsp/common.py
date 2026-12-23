"""Shared helpers: plate normalisation, reference numbers, geography, pagination."""
from __future__ import annotations

import math
import re
import secrets
import uuid
from datetime import datetime, timezone
from typing import Generic, TypeVar

from fastapi import HTTPException, status
from pydantic import BaseModel
from shapely.geometry import Point, shape
from sqlalchemy import func, select
from sqlalchemy.orm import Session

from .models import Zone

# Pakistani plates after removing separators: 1-4 letters followed by 1-6 digits
# (covers e.g. LEA1856, LEB121234 with year digits, ICT123, BKH123).
PLATE_RE = re.compile(r"^[A-Z]{1,4}[0-9]{1,6}$")


def normalize_plate(raw: str | None) -> str | None:
    if raw is None:
        return None
    cleaned = re.sub(r"[^A-Za-z0-9]", "", raw).upper()
    return cleaned or None


def validate_plate(raw: str) -> str:
    plate = normalize_plate(raw)
    if not plate or not PLATE_RE.fullmatch(plate):
        raise HTTPException(
            status.HTTP_422_UNPROCESSABLE_CONTENT,
            "Invalid Pakistani plate format. Expected letters followed by digits, e.g. LEA-1856.",
        )
    return plate


def display_plate(plate: str | None) -> str | None:
    """LEA1856 -> LEA-1856, and with a year in it LEA211234 -> LEA-21-1234, for human-facing output."""
    if not plate:
        return plate
    m = re.match(r"^([A-Z]+)(?:(\d\d)(?=\d{3,4}$))?(\d+)$", plate)
    return "-".join(filter(None, m.groups())) if m else plate


def make_reference(prefix: str) -> str:
    now = datetime.now(timezone.utc)
    return f"{prefix}-{now:%Y%m%d}-{secrets.token_hex(3).upper()}"


def zone_for_point(db: Session, lat: float | None, lng: float | None) -> uuid.UUID | None:
    """Route a GPS point to the zone whose boundary contains it, else the nearest zone centre."""
    if lat is None or lng is None:
        return None
    zones = db.scalars(select(Zone)).all()
    pt = Point(lng, lat)
    for z in zones:
        try:
            if shape(z.boundary).contains(pt):
                return z.id
        except Exception:  # malformed boundary: ignore for routing
            continue
    if not zones:
        return None
    return min(zones, key=lambda z: haversine_km(lat, lng, z.center_lat, z.center_lng)).id


def haversine_km(lat1: float, lng1: float, lat2: float, lng2: float) -> float:
    r = 6371.0
    p1, p2 = math.radians(lat1), math.radians(lat2)
    dp, dl = math.radians(lat2 - lat1), math.radians(lng2 - lng1)
    a = math.sin(dp / 2) ** 2 + math.cos(p1) * math.cos(p2) * math.sin(dl / 2) ** 2
    return 2 * r * math.asin(math.sqrt(a))


def polygon_center(boundary: dict) -> tuple[float, float]:
    try:
        geom = shape(boundary)
    except Exception as exc:
        raise HTTPException(status.HTTP_422_UNPROCESSABLE_CONTENT, f"Invalid GeoJSON boundary: {exc}")
    if geom.geom_type != "Polygon" or not geom.is_valid or geom.area == 0:
        raise HTTPException(status.HTTP_422_UNPROCESSABLE_CONTENT, "Boundary must be a valid, non-empty GeoJSON Polygon")
    c = geom.centroid
    return c.y, c.x


T = TypeVar("T")


class Page(BaseModel, Generic[T]):
    items: list[T]
    total: int
    page: int
    page_size: int
    # True when `total` stopped at the count cap (show "10,000+"); counting every match
    # in a table with millions of rows would cost more than the page itself.
    total_capped: bool = False


def paginate(db: Session, stmt, page: int, page_size: int, mapper, count_cap: int | None = None) -> dict:
    page = max(page, 1)
    page_size = min(max(page_size, 1), 200)
    counted = stmt.order_by(None)
    if count_cap:
        counted = counted.limit(count_cap + 1)
    total = db.scalar(select(func.count()).select_from(counted.subquery())) or 0
    capped = bool(count_cap) and total > count_cap
    rows = db.scalars(stmt.offset((page - 1) * page_size).limit(page_size)).all()
    return {"items": [mapper(r) for r in rows], "total": min(total, count_cap) if capped else total,
            "page": page, "page_size": page_size, "total_capped": capped}
