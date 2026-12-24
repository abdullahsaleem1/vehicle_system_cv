"""Relational data model for IVVSP (PostgreSQL).

Enumerations are stored as constrained VARCHARs (``native_enum=False``) so new values
need no type migration. All primary keys are UUIDs except the audit log, which uses a
monotonic BIGSERIAL so its order is tamper-evident.
"""
from __future__ import annotations

import enum
import uuid
from datetime import date, datetime, timezone

from sqlalchemy import (
    text,
    BigInteger,
    Boolean,
    Date,
    DateTime,
    Enum,
    Float,
    ForeignKey,
    Index,
    Integer,
    String,
    Text,
    UniqueConstraint,
    Uuid,
)
from sqlalchemy.dialects.postgresql import ARRAY, JSONB
from sqlalchemy.orm import Mapped, mapped_column, relationship

from .db import Base


def utcnow() -> datetime:
    return datetime.now(timezone.utc)


def _enum(e: type[enum.Enum], name: str) -> Enum:
    return Enum(e, name=name, native_enum=False, validate_strings=True,
                values_callable=lambda x: [m.value for m in x], length=32)


# --------------------------------------------------------------------------- enums
class Role(str, enum.Enum):
    SUPER_ADMIN = "super_admin"        # platform owner
    SOCIETY_ADMIN = "society_admin"
    ZONE_ADMIN = "zone_admin"          # zone supervisor
    OPERATOR = "operator"              # control room
    GUARD = "guard"                    # gate guard
    OFFICER = "officer"
    AUDITOR = "auditor"
    CITIZEN = "citizen"


class CameraHealth(str, enum.Enum):
    ONLINE = "online"
    OFFLINE = "offline"
    DEGRADED = "degraded"
    OFFLINE_CACHING = "offline_caching"


class AlertType(str, enum.Enum):
    WATCHLIST_HIT = "watchlist_hit"
    CLONE = "clone"
    ANOMALY = "anomaly"
    ACCIDENT = "accident"
    SPEED = "speed"
    SUSPICIOUS_REPORT = "suspicious_report"
    UNUSUAL_VISIT = "unusual_visit"
    SOS = "sos"                            # a citizen called for help (sos.py)
    PARKED_VEHICLE_MOVED = "parked_vehicle_moved"      # its owner had locked it in the app
    PLATE_MISMATCH = "plate_mismatch"      # the vehicle does not look like the one the plate belongs to


class Severity(str, enum.Enum):
    HIGH = "high"
    MEDIUM = "medium"
    LOW = "low"


class AlertStatus(str, enum.Enum):
    NEW = "new"
    ACKNOWLEDGED = "acknowledged"
    ESCALATED = "escalated"
    CLOSED = "closed"


class WatchReason(str, enum.Enum):
    STOLEN = "stolen"
    WANTED = "wanted"
    SUSPECT = "suspect"
    LOST_PLATE = "lost_plate"


class WatchStatus(str, enum.Enum):
    ACTIVE = "active"
    EXPIRED = "expired"
    REMOVED = "removed"
    PENDING_VERIFICATION = "pending_verification"


class CaseType(str, enum.Enum):
    VEHICLE_THEFT = "vehicle_theft"
    PLATE_CLONE = "plate_clone"
    TRAFFIC_OFFENCE = "traffic_offence"
    OTHER = "other"


class Priority(str, enum.Enum):
    CRITICAL = "critical"
    HIGH = "high"
    MEDIUM = "medium"
    LOW = "low"


class CaseStatus(str, enum.Enum):
    OPEN = "open"
    IN_PROGRESS = "in_progress"
    UNDER_REVIEW = "under_review"
    CLOSED = "closed"


class ReportType(str, enum.Enum):
    SUSPICIOUS_VEHICLE = "suspicious_vehicle"
    LOST_PLATE = "lost_plate"
    STOLEN_PLATE = "stolen_plate"


class ReportStatus(str, enum.Enum):
    PENDING = "pending"
    UNDER_REVIEW = "under_review"
    RESOLVED = "resolved"
    DISMISSED = "dismissed"


class ComplaintCategory(str, enum.Enum):
    RECKLESS_DRIVING = "reckless_driving"
    ILLEGAL_PARKING = "illegal_parking"
    SIGNAL_VIOLATION = "signal_violation"
    ROAD_HAZARD = "road_hazard"
    OTHER = "other"


class RegistrationStatus(str, enum.Enum):
    REGISTERED = "registered"
    UNREGISTERED = "unregistered"
    REPORTED_STOLEN = "reported_stolen"


class NotifyPref(str, enum.Enum):
    PUSH = "push"
    SMS = "sms"
    BOTH = "both"


class VehicleVerification(str, enum.Enum):
    PENDING = "pending"
    VERIFIED = "verified"
    REJECTED = "rejected"


class GateDirection(str, enum.Enum):
    ENTRY = "entry"
    EXIT = "exit"
    BOTH = "both"


class VisitStatus(str, enum.Enum):
    INSIDE = "inside"
    LEFT = "left"
    EXIT_NOT_SEEN = "exit_not_seen"
    ENTRY_NOT_SEEN = "entry_not_seen"


class VisitorKind(str, enum.Enum):
    RESIDENT = "resident"
    VISITOR = "visitor"          # has a pass
    UNKNOWN = "unknown"


class PassStatus(str, enum.Enum):
    ACTIVE = "active"
    CANCELLED = "cancelled"


class MembershipStatus(str, enum.Enum):
    PENDING = "pending"
    APPROVED = "approved"
    REJECTED = "rejected"


# --------------------------------------------------------------------------- societies, zones & devices
class Society(Base):
    """A gated town. It has zones, zones have gates, and gates have cameras."""
    __tablename__ = "societies"
    id: Mapped[uuid.UUID] = mapped_column(Uuid, primary_key=True, default=uuid.uuid4)
    name: Mapped[str] = mapped_column(String(100), unique=True)
    city: Mapped[str | None] = mapped_column(String(80))
    # A car still "inside" after this long is marked "exit not seen". Residents may stay parked for much longer.
    visitor_timeout_hours: Mapped[int] = mapped_column(Integer, default=24)
    resident_timeout_days: Mapped[int] = mapped_column(Integer, default=30)
    # Cars without a pass that enter in these local hours raise an alert; equal values turn the rule off
    night_from_hour: Mapped[int] = mapped_column(Integer, default=23)
    night_to_hour: Mapped[int] = mapped_column(Integer, default=5)
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=utcnow)


class Zone(Base):
    __tablename__ = "zones"
    id: Mapped[uuid.UUID] = mapped_column(Uuid, primary_key=True, default=uuid.uuid4)
    name: Mapped[str] = mapped_column(String(100), unique=True)
    society_id: Mapped[uuid.UUID | None] = mapped_column(ForeignKey("societies.id"), index=True)
    description: Mapped[str | None] = mapped_column(Text)
    city: Mapped[str | None] = mapped_column(String(80))
    # GeoJSON Polygon geometry: {"type": "Polygon", "coordinates": [[[lng, lat], ...]]}
    boundary: Mapped[dict] = mapped_column(JSONB)
    center_lat: Mapped[float] = mapped_column(Float)
    center_lng: Mapped[float] = mapped_column(Float)
    # Per-zone alert thresholds (FR-03), e.g. {"min_plate_confidence": 0.5}
    alert_thresholds: Mapped[dict] = mapped_column(JSONB, default=dict)
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=utcnow)

    cameras: Mapped[list[Camera]] = relationship(back_populates="zone")


class Gate(Base):
    __tablename__ = "gates"
    __table_args__ = (UniqueConstraint("zone_id", "name", name="uq_gate_zone_name"),)
    id: Mapped[uuid.UUID] = mapped_column(Uuid, primary_key=True, default=uuid.uuid4)
    zone_id: Mapped[uuid.UUID] = mapped_column(ForeignKey("zones.id"), index=True)
    name: Mapped[str] = mapped_column(String(100))
    active: Mapped[bool] = mapped_column(Boolean, default=True)
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=utcnow)

    zone: Mapped[Zone] = relationship()


class Camera(Base):
    __tablename__ = "cameras"
    id: Mapped[uuid.UUID] = mapped_column(Uuid, primary_key=True, default=uuid.uuid4)
    name: Mapped[str] = mapped_column(String(100))
    zone_id: Mapped[uuid.UUID] = mapped_column(ForeignKey("zones.id"), index=True)
    # A gate camera records entries, exits or both; other cameras have neither value
    gate_id: Mapped[uuid.UUID | None] = mapped_column(ForeignKey("gates.id"), index=True)
    gate_direction: Mapped[GateDirection | None] = mapped_column(_enum(GateDirection, "gate_direction"))
    ip_address: Mapped[str | None] = mapped_column(String(64))
    stream_url: Mapped[str] = mapped_column(String(500))
    lat: Mapped[float] = mapped_column(Float)
    lng: Mapped[float] = mapped_column(Float)
    is_edge: Mapped[bool] = mapped_column(Boolean, default=False)
    enabled: Mapped[bool] = mapped_column(Boolean, default=True)
    health_status: Mapped[CameraHealth] = mapped_column(_enum(CameraHealth, "camera_health"),
                                                       default=CameraHealth.OFFLINE, index=True)
    last_seen_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    fps: Mapped[float | None] = mapped_column(Float)
    # port of the vision worker's annotated MJPEG preview (http://<worker-host>:<port>/stream.mjpg), from heartbeats
    preview_port: Mapped[int | None] = mapped_column(Integer)
    # secret of the running worker's preview: the API signs short-lived viewing links with it, never returns it
    preview_key: Mapped[str | None] = mapped_column(String(64))
    # Lanes drawn on the camera's picture, for the behaviour rules (schemas.CameraLane)
    lanes: Mapped[list] = mapped_column(JSONB, default=list, server_default="[]")
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=utcnow)

    zone: Mapped[Zone] = relationship(back_populates="cameras")


class DeviceKey(Base):
    """A camera's own ingest key, so one stolen device cannot report for another camera. Only the hash is stored."""
    __tablename__ = "device_keys"
    id: Mapped[uuid.UUID] = mapped_column(Uuid, primary_key=True, default=uuid.uuid4)
    camera_id: Mapped[uuid.UUID] = mapped_column(ForeignKey("cameras.id", ondelete="CASCADE"), index=True)
    label: Mapped[str] = mapped_column(String(100))
    key_hash: Mapped[str] = mapped_column(String(64), unique=True)
    created_by: Mapped[uuid.UUID | None] = mapped_column(ForeignKey("users.id"))
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=utcnow)
    last_used_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    revoked_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))


# --------------------------------------------------------------------------- identity
class User(Base):
    __tablename__ = "users"
    id: Mapped[uuid.UUID] = mapped_column(Uuid, primary_key=True, default=uuid.uuid4)
    name: Mapped[str] = mapped_column(String(100))
    email: Mapped[str] = mapped_column(String(255), unique=True)
    password_hash: Mapped[str] = mapped_column(String(100))
    role: Mapped[Role] = mapped_column(_enum(Role, "user_role"), index=True)
    # PII, AES-256-GCM encrypted (NFR-24) + keyed blind index for uniqueness/lookup
    cnic_enc: Mapped[str | None] = mapped_column(Text)
    cnic_index: Mapped[str | None] = mapped_column(String(64), unique=True)
    phone_enc: Mapped[str | None] = mapped_column(Text)
    phone_index: Mapped[str | None] = mapped_column(String(64), unique=True)
    # Zone staff have a main zone and may have more (StaffZone); guards have gates (StaffGate). Society-wide staff
    # have only a society.
    zone_id: Mapped[uuid.UUID | None] = mapped_column(ForeignKey("zones.id"), index=True)
    society_id: Mapped[uuid.UUID | None] = mapped_column(ForeignKey("societies.id"), index=True)
    is_active: Mapped[bool] = mapped_column(Boolean, default=True)
    is_verified: Mapped[bool] = mapped_column(Boolean, default=False)
    push_token: Mapped[str | None] = mapped_column(String(255))
    last_login_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=utcnow)
    # Two-factor sign-in (TOTP). The secret is AES-GCM encrypted like other secrets at rest; it is kept
    # (with totp_enabled false) between setup and the first correct code.
    totp_secret_enc: Mapped[str | None] = mapped_column(Text)
    totp_enabled: Mapped[bool] = mapped_column(Boolean, default=False, server_default=text("false"))
    totp_last_step: Mapped[int | None] = mapped_column(BigInteger)   # refuses a code being used twice
    recovery_codes: Mapped[list] = mapped_column(JSONB, default=list, server_default=text("'[]'::jsonb"))
    # Lockout after repeated wrong passwords or codes
    failed_logins: Mapped[int] = mapped_column(Integer, default=0, server_default=text("0"))
    locked_until: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    # Tokens issued before this moment are refused: set on password change/reset, 2FA reset, deactivation
    tokens_valid_after: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))

    zone: Mapped[Zone | None] = relationship()


class StaffZone(Base):
    """A further zone of a zone supervisor, operator or officer."""
    __tablename__ = "staff_zones"
    user_id: Mapped[uuid.UUID] = mapped_column(ForeignKey("users.id", ondelete="CASCADE"), primary_key=True)
    zone_id: Mapped[uuid.UUID] = mapped_column(ForeignKey("zones.id", ondelete="CASCADE"), primary_key=True, index=True)


class StaffGate(Base):
    """A gate that a guard works at."""
    __tablename__ = "staff_gates"
    user_id: Mapped[uuid.UUID] = mapped_column(ForeignKey("users.id", ondelete="CASCADE"), primary_key=True)
    gate_id: Mapped[uuid.UUID] = mapped_column(ForeignKey("gates.id", ondelete="CASCADE"), primary_key=True, index=True)


class SocietyMembership(Base):
    """A citizen who lives in a society. Approved members' verified vehicles count as residents' vehicles."""
    __tablename__ = "society_memberships"
    __table_args__ = (UniqueConstraint("user_id", "society_id", name="uq_membership"),)
    id: Mapped[uuid.UUID] = mapped_column(Uuid, primary_key=True, default=uuid.uuid4)
    user_id: Mapped[uuid.UUID] = mapped_column(ForeignKey("users.id", ondelete="CASCADE"), index=True)
    society_id: Mapped[uuid.UUID] = mapped_column(ForeignKey("societies.id"), index=True)
    unit: Mapped[str] = mapped_column(String(100))          # house or flat, e.g. "House 12, Street 4, Sector C"
    status: Mapped[MembershipStatus] = mapped_column(_enum(MembershipStatus, "membership_status"),
                                                     default=MembershipStatus.PENDING)
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=utcnow)


class OtpCode(Base):
    __tablename__ = "otp_codes"
    id: Mapped[uuid.UUID] = mapped_column(Uuid, primary_key=True, default=uuid.uuid4)
    user_id: Mapped[uuid.UUID] = mapped_column(ForeignKey("users.id", ondelete="CASCADE"), index=True)
    code_hash: Mapped[str] = mapped_column(String(64))
    purpose: Mapped[str] = mapped_column(String(32), default="verify_phone")
    attempts: Mapped[int] = mapped_column(Integer, default=0)
    used: Mapped[bool] = mapped_column(Boolean, default=False)
    expires_at: Mapped[datetime] = mapped_column(DateTime(timezone=True))
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=utcnow)


class RevokedToken(Base):
    """Server-side deny-list for logged-out tokens (NFR-08)."""
    __tablename__ = "revoked_tokens"
    jti: Mapped[str] = mapped_column(String(64), primary_key=True)
    expires_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), index=True)


class ConsentRecord(Base):
    __tablename__ = "consent_records"
    id: Mapped[uuid.UUID] = mapped_column(Uuid, primary_key=True, default=uuid.uuid4)
    user_id: Mapped[uuid.UUID] = mapped_column(ForeignKey("users.id", ondelete="CASCADE"), index=True)
    consent_type: Mapped[str] = mapped_column(String(64))
    granted: Mapped[bool] = mapped_column(Boolean)
    policy_version: Mapped[str] = mapped_column(String(16), default="1.0")
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=utcnow)


# --------------------------------------------------------------------------- vehicles
class RegistryVehicle(Base):
    """Simulated excise/NADRA vehicle registration record (no live NADRA access)."""
    __tablename__ = "registry_vehicles"
    id: Mapped[uuid.UUID] = mapped_column(Uuid, primary_key=True, default=uuid.uuid4)
    plate: Mapped[str] = mapped_column(String(20), unique=True)
    make: Mapped[str] = mapped_column(String(50))
    model: Mapped[str] = mapped_column(String(50))
    color: Mapped[str] = mapped_column(String(30))
    year: Mapped[int] = mapped_column(Integer)
    body_type: Mapped[str] = mapped_column(String(30))
    province: Mapped[str] = mapped_column(String(40))
    owner_name_enc: Mapped[str] = mapped_column(Text)
    owner_cnic_enc: Mapped[str] = mapped_column(Text)
    owner_cnic_index: Mapped[str] = mapped_column(String(64), index=True)
    status: Mapped[RegistrationStatus] = mapped_column(_enum(RegistrationStatus, "registration_status"),
                                                      default=RegistrationStatus.REGISTERED)
    registered_on: Mapped[date] = mapped_column(Date)
    last_verified_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=utcnow)


class CitizenVehicle(Base):
    """A citizen's own vehicle registered for monitoring notifications (FR-14)."""
    __tablename__ = "citizen_vehicles"
    __table_args__ = (UniqueConstraint("owner_id", "plate", name="uq_citizen_vehicle_owner_plate"),)
    id: Mapped[uuid.UUID] = mapped_column(Uuid, primary_key=True, default=uuid.uuid4)
    owner_id: Mapped[uuid.UUID] = mapped_column(ForeignKey("users.id", ondelete="CASCADE"), index=True)
    plate: Mapped[str] = mapped_column(String(20), index=True)
    make: Mapped[str] = mapped_column(String(50))
    model: Mapped[str] = mapped_column(String(50))
    color: Mapped[str] = mapped_column(String(30))
    year: Mapped[int] = mapped_column(Integer)
    document_path: Mapped[str | None] = mapped_column(String(500))
    notify_pref: Mapped[NotifyPref] = mapped_column(_enum(NotifyPref, "notify_pref"), default=NotifyPref.PUSH)
    verification: Mapped[VehicleVerification] = mapped_column(
        _enum(VehicleVerification, "vehicle_verification"), default=VehicleVerification.PENDING)
    monitoring_enabled: Mapped[bool] = mapped_column(Boolean, default=True)
    # The parked lock (protection.py): by hand, and every night between two local times ("23:00")
    locked_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    unlocked_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    night_lock_from: Mapped[str | None] = mapped_column(String(5))
    night_lock_to: Mapped[str | None] = mapped_column(String(5))
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=utcnow)


# --------------------------------------------------------------------------- AI events
class Detection(Base):
    __tablename__ = "detections"
    __table_args__ = (
        Index("ix_detections_plate_ts", "plate", "detected_at"),
        Index("ix_detections_zone_ts", "zone_id", "detected_at"),
        Index("ix_detections_camera_ts", "camera_id", "detected_at"),
    )
    id: Mapped[uuid.UUID] = mapped_column(Uuid, primary_key=True, default=uuid.uuid4)
    camera_id: Mapped[uuid.UUID] = mapped_column(ForeignKey("cameras.id"))
    zone_id: Mapped[uuid.UUID] = mapped_column(ForeignKey("zones.id"))
    plate: Mapped[str | None] = mapped_column(String(20))
    plate_raw: Mapped[str | None] = mapped_column(String(40))
    plate_confidence: Mapped[float | None] = mapped_column(Float)
    vehicle_confidence: Mapped[float] = mapped_column(Float, default=0.0)
    vehicle_type: Mapped[str | None] = mapped_column(String(30))
    vehicle_type_confidence: Mapped[float | None] = mapped_column(Float)
    color: Mapped[str | None] = mapped_column(String(30))
    color_confidence: Mapped[float | None] = mapped_column(Float)
    make: Mapped[str | None] = mapped_column(String(50))
    model: Mapped[str | None] = mapped_column(String(50))
    model_confidence: Mapped[float | None] = mapped_column(Float)
    body_type: Mapped[str | None] = mapped_column(String(30))
    body_type_confidence: Mapped[float | None] = mapped_column(Float)
    vehicle_bbox: Mapped[dict | None] = mapped_column(JSONB)
    plate_bbox: Mapped[dict | None] = mapped_column(JSONB)
    snapshot_path: Mapped[str | None] = mapped_column(String(500))
    plate_crop_path: Mapped[str | None] = mapped_column(String(500))
    # Re-ID appearance embedding (L2-normalised float vector)
    embedding: Mapped[list[float] | None] = mapped_column(ARRAY(Float(precision=24)))
    embedding_version: Mapped[str | None] = mapped_column(String(32))     # only equal versions can be compared
    track_id: Mapped[int | None] = mapped_column(Integer)
    source: Mapped[str] = mapped_column(String(16), default="live")      # live | edge
    # Idempotency key from edge devices, used to deduplicate synced batches (FR-19)
    client_event_id: Mapped[str | None] = mapped_column(String(80), unique=True)
    detected_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), index=True)
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=utcnow)
    # Set when staff typed the plate from the picture; plate_raw keeps what the camera read
    corrected_by: Mapped[uuid.UUID | None] = mapped_column(ForeignKey("users.id"))
    corrected_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))

    camera: Mapped[Camera] = relationship()
    zone: Mapped[Zone] = relationship()


class VisitorPass(Base):
    __tablename__ = "visitor_passes"
    __table_args__ = (Index("ix_visitor_passes_society_plate", "society_id", "plate"),)
    id: Mapped[uuid.UUID] = mapped_column(Uuid, primary_key=True, default=uuid.uuid4)
    reference: Mapped[str] = mapped_column(String(32), unique=True)
    society_id: Mapped[uuid.UUID] = mapped_column(ForeignKey("societies.id"))
    plate: Mapped[str] = mapped_column(String(20))
    visitor_name: Mapped[str] = mapped_column(String(100))
    unit: Mapped[str] = mapped_column(String(100))          # the house being visited
    host_id: Mapped[uuid.UUID | None] = mapped_column(ForeignKey("users.id"), index=True)   # resident, if they made it
    created_by: Mapped[uuid.UUID] = mapped_column(ForeignKey("users.id"))
    gate_ids: Mapped[list] = mapped_column(JSONB, default=list)      # gate ids as text; empty means every gate
    valid_from: Mapped[datetime] = mapped_column(DateTime(timezone=True))
    valid_until: Mapped[datetime] = mapped_column(DateTime(timezone=True))
    status: Mapped[PassStatus] = mapped_column(_enum(PassStatus, "pass_status"), default=PassStatus.ACTIVE)
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=utcnow)


class Visit(Base):
    """One stay in a society, whichever gates it started and ended at."""
    __tablename__ = "visits"
    __table_args__ = (Index("ix_visits_society_plate", "society_id", "plate"),
                      Index("ix_visits_society_entry", "society_id", "entry_at"))
    id: Mapped[uuid.UUID] = mapped_column(Uuid, primary_key=True, default=uuid.uuid4)
    society_id: Mapped[uuid.UUID] = mapped_column(ForeignKey("societies.id"))
    plate: Mapped[str] = mapped_column(String(20))
    kind: Mapped[VisitorKind] = mapped_column(_enum(VisitorKind, "visitor_kind"), default=VisitorKind.UNKNOWN)
    status: Mapped[VisitStatus] = mapped_column(_enum(VisitStatus, "visit_status"), index=True)
    pass_id: Mapped[uuid.UUID | None] = mapped_column(ForeignKey("visitor_passes.id"), index=True)
    pass_problem: Mapped[str | None] = mapped_column(String(40))     # e.g. "wrong_gate"
    entry_gate_id: Mapped[uuid.UUID | None] = mapped_column(ForeignKey("gates.id"))
    entry_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    exit_gate_id: Mapped[uuid.UUID | None] = mapped_column(ForeignKey("gates.id"))
    exit_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    overstay_alerted: Mapped[bool] = mapped_column(Boolean, default=False)
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=utcnow)

    visitor_pass: Mapped[VisitorPass | None] = relationship()


class GateEvent(Base):
    """One vehicle through one gate: read by a camera, or typed in by a guard."""
    __tablename__ = "gate_events"
    __table_args__ = (Index("ix_gate_events_gate_at", "gate_id", "occurred_at"),
                      Index("ix_gate_events_plate_at", "plate", "occurred_at"))
    id: Mapped[uuid.UUID] = mapped_column(Uuid, primary_key=True, default=uuid.uuid4)
    gate_id: Mapped[uuid.UUID] = mapped_column(ForeignKey("gates.id"))
    visit_id: Mapped[uuid.UUID] = mapped_column(ForeignKey("visits.id", ondelete="CASCADE"), index=True)
    plate: Mapped[str] = mapped_column(String(20))
    direction: Mapped[GateDirection] = mapped_column(_enum(GateDirection, "gate_event_direction"))   # entry | exit
    detection_id: Mapped[uuid.UUID | None] = mapped_column(ForeignKey("detections.id", ondelete="SET NULL"), index=True)
    recorded_by: Mapped[uuid.UUID | None] = mapped_column(ForeignKey("users.id"))     # set for manual entries
    note: Mapped[str | None] = mapped_column(String(300))
    occurred_at: Mapped[datetime] = mapped_column(DateTime(timezone=True))
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=utcnow)

    gate: Mapped[Gate] = relationship()
    visit: Mapped[Visit] = relationship()
    detection: Mapped[Detection | None] = relationship()


class Alert(Base):
    __tablename__ = "alerts"
    id: Mapped[uuid.UUID] = mapped_column(Uuid, primary_key=True, default=uuid.uuid4)
    alert_type: Mapped[AlertType] = mapped_column(_enum(AlertType, "alert_type"), index=True)
    severity: Mapped[Severity] = mapped_column(_enum(Severity, "severity"))
    status: Mapped[AlertStatus] = mapped_column(_enum(AlertStatus, "alert_status"),
                                                default=AlertStatus.NEW, index=True)
    title: Mapped[str] = mapped_column(String(200))
    plate: Mapped[str | None] = mapped_column(String(20), index=True)
    details: Mapped[dict] = mapped_column(JSONB, default=dict)
    detection_id: Mapped[uuid.UUID | None] = mapped_column(ForeignKey("detections.id"), index=True)
    related_detection_id: Mapped[uuid.UUID | None] = mapped_column(ForeignKey("detections.id"))
    report_id: Mapped[uuid.UUID | None] = mapped_column(ForeignKey("reports.id"))
    watchlist_id: Mapped[uuid.UUID | None] = mapped_column(ForeignKey("watchlist.id"))
    zone_id: Mapped[uuid.UUID | None] = mapped_column(ForeignKey("zones.id"), index=True)
    assigned_to: Mapped[uuid.UUID | None] = mapped_column(ForeignKey("users.id"))
    case_id: Mapped[uuid.UUID | None] = mapped_column(ForeignKey("cases.id"), index=True)
    admin_action: Mapped[str | None] = mapped_column(Text)
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=utcnow, index=True)
    updated_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=utcnow, onupdate=utcnow)
    resolved_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))

    detection: Mapped[Detection | None] = relationship(foreign_keys=[detection_id])


class WatchlistEntry(Base):
    __tablename__ = "watchlist"
    __table_args__ = (Index("ix_watchlist_plate_status", "plate", "status"),)
    id: Mapped[uuid.UUID] = mapped_column(Uuid, primary_key=True, default=uuid.uuid4)
    plate: Mapped[str] = mapped_column(String(20))
    reason: Mapped[WatchReason] = mapped_column(_enum(WatchReason, "watch_reason"))
    status: Mapped[WatchStatus] = mapped_column(_enum(WatchStatus, "watch_status"), default=WatchStatus.ACTIVE)
    notes: Mapped[str | None] = mapped_column(Text)
    expiry_date: Mapped[date | None] = mapped_column(Date)
    added_by: Mapped[uuid.UUID | None] = mapped_column(ForeignKey("users.id"))
    responsible_officer_id: Mapped[uuid.UUID | None] = mapped_column(ForeignKey("users.id"))
    source_report_id: Mapped[uuid.UUID | None] = mapped_column(ForeignKey("reports.id"))
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=utcnow)
    updated_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=utcnow, onupdate=utcnow)


# --------------------------------------------------------------------------- incidents
class IncidentKind(str, enum.Enum):
    ROBBERY = "robbery"
    THEFT = "theft"
    HIT_AND_RUN = "hit_and_run"
    ACCIDENT = "accident"
    HARASSMENT = "harassment"
    OTHER = "other"


class Incident(Base):
    """Something that happened at a place and a time. Staff look for the vehicles that were there (incidents.py)."""
    __tablename__ = "incidents"
    __table_args__ = (Index("ix_incidents_zone_at", "zone_id", "occurred_at"),)
    id: Mapped[uuid.UUID] = mapped_column(Uuid, primary_key=True, default=uuid.uuid4)
    reference: Mapped[str] = mapped_column(String(32), unique=True)
    kind: Mapped[IncidentKind] = mapped_column(_enum(IncidentKind, "incident_kind"))
    occurred_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), index=True)
    lat: Mapped[float] = mapped_column(Float)
    lng: Mapped[float] = mapped_column(Float)
    address: Mapped[str | None] = mapped_column(String(300))
    description: Mapped[str] = mapped_column(Text)
    zone_id: Mapped[uuid.UUID | None] = mapped_column(ForeignKey("zones.id"))
    created_by: Mapped[uuid.UUID | None] = mapped_column(ForeignKey("users.id"))
    case_id: Mapped[uuid.UUID | None] = mapped_column(ForeignKey("cases.id", ondelete="SET NULL"), index=True)
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=utcnow)


class SosKind(str, enum.Enum):
    ROBBERY = "robbery"
    ACCIDENT = "accident"
    MEDICAL = "medical"
    FIRE = "fire"
    HARASSMENT = "harassment"
    OTHER = "other"


class SosCall(Base):
    """A citizen's call for help. Its alert carries the staff side of the work."""
    __tablename__ = "sos_calls"
    id: Mapped[uuid.UUID] = mapped_column(Uuid, primary_key=True, default=uuid.uuid4)
    reference: Mapped[str] = mapped_column(String(32), unique=True)
    citizen_id: Mapped[uuid.UUID] = mapped_column(ForeignKey("users.id"), index=True)
    kind: Mapped[SosKind] = mapped_column(_enum(SosKind, "sos_kind"))
    lat: Mapped[float | None] = mapped_column(Float)
    lng: Mapped[float | None] = mapped_column(Float)
    accuracy_m: Mapped[float | None] = mapped_column(Float)
    located_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    covered: Mapped[bool] = mapped_column(Boolean, default=True)      # False: the caller is outside every zone
    note: Mapped[str | None] = mapped_column(Text)
    zone_id: Mapped[uuid.UUID | None] = mapped_column(ForeignKey("zones.id"), index=True)
    alert_id: Mapped[uuid.UUID | None] = mapped_column(ForeignKey("alerts.id", ondelete="SET NULL"), index=True)
    incident_id: Mapped[uuid.UUID | None] = mapped_column(ForeignKey("incidents.id", ondelete="SET NULL"))
    accepted_by: Mapped[uuid.UUID | None] = mapped_column(ForeignKey("users.id"))
    accepted_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    safe_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    closed_by: Mapped[uuid.UUID | None] = mapped_column(ForeignKey("users.id"))
    closed_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    outcome: Mapped[str | None] = mapped_column(Text)
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=utcnow, index=True)


# --------------------------------------------------------------------------- cases & evidence
class Case(Base):
    __tablename__ = "cases"
    id: Mapped[uuid.UUID] = mapped_column(Uuid, primary_key=True, default=uuid.uuid4)
    case_number: Mapped[str] = mapped_column(String(32), unique=True)
    title: Mapped[str] = mapped_column(String(200))
    case_type: Mapped[CaseType] = mapped_column(_enum(CaseType, "case_type"))
    description: Mapped[str] = mapped_column(Text)
    priority: Mapped[Priority] = mapped_column(_enum(Priority, "priority"))
    status: Mapped[CaseStatus] = mapped_column(_enum(CaseStatus, "case_status"), default=CaseStatus.OPEN, index=True)
    zone_id: Mapped[uuid.UUID | None] = mapped_column(ForeignKey("zones.id"), index=True)
    created_by: Mapped[uuid.UUID] = mapped_column(ForeignKey("users.id"))
    assigned_to: Mapped[uuid.UUID | None] = mapped_column(ForeignKey("users.id"), index=True)
    resolution_notes: Mapped[str | None] = mapped_column(Text)
    summary: Mapped[dict | None] = mapped_column(JSONB)
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=utcnow, index=True)
    updated_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=utcnow, onupdate=utcnow)
    closed_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    # Set when the extra retention after closing is over (ivvsp/archive.py); the case can then only be read
    archived_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    archive_path: Mapped[str | None] = mapped_column(String(500))
    archive_sha256: Mapped[str | None] = mapped_column(String(64))


class CaseLink(Base):
    """Links a case to an alert, citizen report, complaint or detection (FR-05/06)."""
    __tablename__ = "case_links"
    __table_args__ = (UniqueConstraint("case_id", "target_type", "target_id", name="uq_case_link"),)
    id: Mapped[uuid.UUID] = mapped_column(Uuid, primary_key=True, default=uuid.uuid4)
    case_id: Mapped[uuid.UUID] = mapped_column(ForeignKey("cases.id", ondelete="CASCADE"), index=True)
    target_type: Mapped[str] = mapped_column(String(20))   # alert | report | complaint | detection
    target_id: Mapped[uuid.UUID] = mapped_column(Uuid, index=True)
    linked_by: Mapped[uuid.UUID] = mapped_column(ForeignKey("users.id"))
    note: Mapped[str | None] = mapped_column(Text)
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=utcnow)


class CaseNote(Base):
    """Case timeline: notes and stage transitions."""
    __tablename__ = "case_notes"
    id: Mapped[uuid.UUID] = mapped_column(Uuid, primary_key=True, default=uuid.uuid4)
    case_id: Mapped[uuid.UUID] = mapped_column(ForeignKey("cases.id", ondelete="CASCADE"), index=True)
    author_id: Mapped[uuid.UUID] = mapped_column(ForeignKey("users.id"))
    kind: Mapped[str] = mapped_column(String(20), default="note")    # note | status | assignment | link | evidence
    body: Mapped[str] = mapped_column(Text)
    from_status: Mapped[str | None] = mapped_column(String(20))
    to_status: Mapped[str | None] = mapped_column(String(20))
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=utcnow)


class Evidence(Base):
    __tablename__ = "evidence"
    id: Mapped[uuid.UUID] = mapped_column(Uuid, primary_key=True, default=uuid.uuid4)
    case_id: Mapped[uuid.UUID | None] = mapped_column(ForeignKey("cases.id", ondelete="CASCADE"), index=True)
    report_id: Mapped[uuid.UUID | None] = mapped_column(ForeignKey("reports.id"), index=True)
    complaint_id: Mapped[uuid.UUID | None] = mapped_column(ForeignKey("complaints.id"), index=True)
    file_path: Mapped[str] = mapped_column(String(500))
    original_name: Mapped[str] = mapped_column(String(255))
    mime_type: Mapped[str] = mapped_column(String(100))
    size_bytes: Mapped[int] = mapped_column(BigInteger)
    sha256: Mapped[str] = mapped_column(String(64))
    description: Mapped[str | None] = mapped_column(Text)
    uploaded_by: Mapped[uuid.UUID] = mapped_column(ForeignKey("users.id"))
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=utcnow)


# --------------------------------------------------------------------------- citizen input
class Report(Base):
    __tablename__ = "reports"
    id: Mapped[uuid.UUID] = mapped_column(Uuid, primary_key=True, default=uuid.uuid4)
    reference: Mapped[str] = mapped_column(String(32), unique=True)
    report_type: Mapped[ReportType] = mapped_column(_enum(ReportType, "report_type"), index=True)
    citizen_id: Mapped[uuid.UUID] = mapped_column(ForeignKey("users.id"), index=True)
    plate: Mapped[str | None] = mapped_column(String(20), index=True)
    description: Mapped[str] = mapped_column(Text)
    lat: Mapped[float | None] = mapped_column(Float)
    lng: Mapped[float | None] = mapped_column(Float)
    address: Mapped[str | None] = mapped_column(String(300))
    incident_date: Mapped[date | None] = mapped_column(Date)
    zone_id: Mapped[uuid.UUID | None] = mapped_column(ForeignKey("zones.id"), index=True)
    status: Mapped[ReportStatus] = mapped_column(_enum(ReportStatus, "report_status"), default=ReportStatus.PENDING)
    # Follow-up (followup.py): when it happened as the citizen said, and the promise to answer
    occurred_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    time_margin_min: Mapped[int | None] = mapped_column(Integer)
    due_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    late_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    reopened_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    cross_reference: Mapped[dict | None] = mapped_column(JSONB)
    admin_notes: Mapped[str | None] = mapped_column(Text)
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=utcnow, index=True)
    updated_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=utcnow, onupdate=utcnow)


class CitizenUpdate(Base):
    """One step of a report or complaint, as its citizen sees it. Only messages written for them are stored here."""
    __tablename__ = "citizen_updates"
    id: Mapped[uuid.UUID] = mapped_column(Uuid, primary_key=True, default=uuid.uuid4)
    report_id: Mapped[uuid.UUID | None] = mapped_column(ForeignKey("reports.id", ondelete="CASCADE"), index=True)
    complaint_id: Mapped[uuid.UUID | None] = mapped_column(ForeignKey("complaints.id", ondelete="CASCADE"), index=True)
    step: Mapped[str] = mapped_column(String(20))
    message: Mapped[str | None] = mapped_column(Text)
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=utcnow)


class ContactKind(str, enum.Enum):
    DEMO = "demo"
    DELETION = "deletion"


class ContactRequest(Base):
    """A demo request from the marketing site, or a citizen asking for their data to be deleted."""
    __tablename__ = "contact_requests"
    id: Mapped[uuid.UUID] = mapped_column(Uuid, primary_key=True, default=uuid.uuid4)
    kind: Mapped[ContactKind] = mapped_column(_enum(ContactKind, "contact_kind"))
    name: Mapped[str] = mapped_column(String(100))
    email: Mapped[str] = mapped_column(String(255))
    phone: Mapped[str | None] = mapped_column(String(30))
    organisation: Mapped[str | None] = mapped_column(String(150))
    message: Mapped[str | None] = mapped_column(Text)
    user_id: Mapped[uuid.UUID | None] = mapped_column(ForeignKey("users.id"), index=True)
    note: Mapped[str | None] = mapped_column(Text)
    handled_by: Mapped[uuid.UUID | None] = mapped_column(ForeignKey("users.id"))
    handled_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=utcnow)


class Complaint(Base):
    __tablename__ = "complaints"
    id: Mapped[uuid.UUID] = mapped_column(Uuid, primary_key=True, default=uuid.uuid4)
    reference: Mapped[str] = mapped_column(String(32), unique=True)
    citizen_id: Mapped[uuid.UUID] = mapped_column(ForeignKey("users.id"), index=True)
    category: Mapped[ComplaintCategory] = mapped_column(_enum(ComplaintCategory, "complaint_category"))
    plate: Mapped[str | None] = mapped_column(String(20))
    description: Mapped[str] = mapped_column(Text)
    transcript: Mapped[str | None] = mapped_column(Text)
    transcript_language: Mapped[str | None] = mapped_column(String(8))
    audio_path: Mapped[str | None] = mapped_column(String(500))
    lat: Mapped[float | None] = mapped_column(Float)
    lng: Mapped[float | None] = mapped_column(Float)
    address: Mapped[str | None] = mapped_column(String(300))
    zone_id: Mapped[uuid.UUID | None] = mapped_column(ForeignKey("zones.id"), index=True)
    status: Mapped[ReportStatus] = mapped_column(_enum(ReportStatus, "complaint_status"), default=ReportStatus.PENDING)
    # Follow-up (followup.py): when it happened as the citizen said, and the promise to answer
    occurred_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    time_margin_min: Mapped[int | None] = mapped_column(Integer)
    due_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    late_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    reopened_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    admin_notes: Mapped[str | None] = mapped_column(Text)
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=utcnow, index=True)
    updated_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=utcnow, onupdate=utcnow)


class Advisory(Base):
    """Public traffic advisories shown to citizens (FR-11)."""
    __tablename__ = "advisories"
    id: Mapped[uuid.UUID] = mapped_column(Uuid, primary_key=True, default=uuid.uuid4)
    title: Mapped[str] = mapped_column(String(200))
    body: Mapped[str] = mapped_column(Text)
    zone_id: Mapped[uuid.UUID | None] = mapped_column(ForeignKey("zones.id"))
    active: Mapped[bool] = mapped_column(Boolean, default=True)
    created_by: Mapped[uuid.UUID] = mapped_column(ForeignKey("users.id"))
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=utcnow)


class Notification(Base):
    __tablename__ = "notifications"
    id: Mapped[uuid.UUID] = mapped_column(Uuid, primary_key=True, default=uuid.uuid4)
    user_id: Mapped[uuid.UUID] = mapped_column(ForeignKey("users.id", ondelete="CASCADE"), index=True)
    kind: Mapped[str] = mapped_column(String(40))
    title: Mapped[str] = mapped_column(String(200))
    body: Mapped[str] = mapped_column(Text)
    ref_type: Mapped[str | None] = mapped_column(String(20))
    ref_id: Mapped[uuid.UUID | None] = mapped_column(Uuid)
    read: Mapped[bool] = mapped_column(Boolean, default=False)
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=utcnow, index=True)


# --------------------------------------------------------------------------- governance
class AuditLog(Base):
    """Append-only audit trail (FR-08). UPDATE/DELETE are blocked by a database trigger."""
    __tablename__ = "audit_logs"
    id: Mapped[int] = mapped_column(BigInteger, primary_key=True, autoincrement=True)
    actor_id: Mapped[uuid.UUID | None] = mapped_column(Uuid, index=True)
    actor_role: Mapped[str | None] = mapped_column(String(20))
    action: Mapped[str] = mapped_column(String(60), index=True)
    resource_type: Mapped[str | None] = mapped_column(String(40), index=True)
    resource_id: Mapped[str | None] = mapped_column(String(64))
    details: Mapped[dict] = mapped_column(JSONB, default=dict)
    ip_address: Mapped[str | None] = mapped_column(String(64))
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=utcnow, index=True)
    # Hash chain, filled by the audit_logs_chain trigger (scripts/init_db.py): each entry's hash covers its content
    # and the previous entry's hash, so changing or removing any entry breaks every hash after it.
    chain_seq: Mapped[int | None] = mapped_column(BigInteger, unique=True)
    prev_hash: Mapped[str | None] = mapped_column(String(64))
    hash: Mapped[str | None] = mapped_column(String(64))


class Webhook(Base):
    """Another system that is told about events, e.g. a traffic authority's portal or a society's own software."""
    __tablename__ = "webhooks"
    id: Mapped[uuid.UUID] = mapped_column(Uuid, primary_key=True, default=uuid.uuid4)
    name: Mapped[str] = mapped_column(String(100))
    url: Mapped[str] = mapped_column(String(500))
    secret_enc: Mapped[str] = mapped_column(Text)
    events: Mapped[list] = mapped_column(JSONB)
    society_id: Mapped[uuid.UUID | None] = mapped_column(ForeignKey("societies.id"))    # None: every zone
    active: Mapped[bool] = mapped_column(Boolean, default=True)
    created_by: Mapped[uuid.UUID] = mapped_column(ForeignKey("users.id"))
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=utcnow)


class OutboundMessage(Base):
    """A phone notification or webhook call waiting to be sent, or its result (see outbox.py)."""
    __tablename__ = "outbound_messages"
    __table_args__ = (Index("ix_outbound_due", "status", "next_attempt_at"),
                      Index("ix_outbound_webhook", "webhook_id", "created_at"))
    id: Mapped[uuid.UUID] = mapped_column(Uuid, primary_key=True, default=uuid.uuid4)
    kind: Mapped[str] = mapped_column(String(16))                       # push | webhook
    webhook_id: Mapped[uuid.UUID | None] = mapped_column(ForeignKey("webhooks.id", ondelete="CASCADE"))
    user_id: Mapped[uuid.UUID | None] = mapped_column(ForeignKey("users.id", ondelete="CASCADE"))
    event: Mapped[str] = mapped_column(String(40))
    payload: Mapped[dict] = mapped_column(JSONB)
    status: Mapped[str] = mapped_column(String(16), default="pending")  # pending | sent | failed
    attempts: Mapped[int] = mapped_column(Integer, default=0)
    next_attempt_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=utcnow)
    receipt_id: Mapped[str | None] = mapped_column(String(100))         # push: still to be asked about
    last_error: Mapped[str | None] = mapped_column(String(300))
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=utcnow, index=True)
    sent_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))


class SystemSetting(Base):
    """Key/value configuration, e.g. privacy & retention policy (FR-07)."""
    __tablename__ = "system_settings"
    key: Mapped[str] = mapped_column(String(64), primary_key=True)
    value: Mapped[dict] = mapped_column(JSONB)
    updated_by: Mapped[uuid.UUID | None] = mapped_column(ForeignKey("users.id"))
    updated_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=utcnow, onupdate=utcnow)


class EdgeSyncBatch(Base):
    """One synchronisation handshake from an offline edge device (FR-19)."""
    __tablename__ = "edge_sync_batches"
    id: Mapped[uuid.UUID] = mapped_column(Uuid, primary_key=True, default=uuid.uuid4)
    camera_id: Mapped[uuid.UUID] = mapped_column(ForeignKey("cameras.id"), index=True)
    received: Mapped[int] = mapped_column(Integer)
    inserted: Mapped[int] = mapped_column(Integer)
    duplicates: Mapped[int] = mapped_column(Integer)
    errors: Mapped[int] = mapped_column(Integer)
    offline_from: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    offline_to: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=utcnow)
