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
    SUPER_ADMIN = "super_admin"
    ZONE_ADMIN = "zone_admin"
    OFFICER = "officer"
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
    SPEED = "speed"
    SUSPICIOUS_REPORT = "suspicious_report"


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


# --------------------------------------------------------------------------- zones & devices
class Zone(Base):
    __tablename__ = "zones"
    id: Mapped[uuid.UUID] = mapped_column(Uuid, primary_key=True, default=uuid.uuid4)
    name: Mapped[str] = mapped_column(String(100), unique=True)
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


class Camera(Base):
    __tablename__ = "cameras"
    id: Mapped[uuid.UUID] = mapped_column(Uuid, primary_key=True, default=uuid.uuid4)
    name: Mapped[str] = mapped_column(String(100))
    zone_id: Mapped[uuid.UUID] = mapped_column(ForeignKey("zones.id"), index=True)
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
    zone_id: Mapped[uuid.UUID | None] = mapped_column(ForeignKey("zones.id"), index=True)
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
    vehicle_bbox: Mapped[dict | None] = mapped_column(JSONB)
    plate_bbox: Mapped[dict | None] = mapped_column(JSONB)
    snapshot_path: Mapped[str | None] = mapped_column(String(500))
    plate_crop_path: Mapped[str | None] = mapped_column(String(500))
    # Re-ID appearance embedding (L2-normalised float vector)
    embedding: Mapped[list[float] | None] = mapped_column(ARRAY(Float(precision=24)))
    track_id: Mapped[int | None] = mapped_column(Integer)
    source: Mapped[str] = mapped_column(String(16), default="live")      # live | edge
    # Idempotency key from edge devices, used to deduplicate synced batches (FR-19)
    client_event_id: Mapped[str | None] = mapped_column(String(80), unique=True)
    detected_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), index=True)
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=utcnow)

    camera: Mapped[Camera] = relationship()
    zone: Mapped[Zone] = relationship()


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
    cross_reference: Mapped[dict | None] = mapped_column(JSONB)
    admin_notes: Mapped[str | None] = mapped_column(Text)
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=utcnow, index=True)
    updated_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=utcnow, onupdate=utcnow)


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
