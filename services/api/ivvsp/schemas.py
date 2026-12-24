"""Pydantic request/response models. These define the public API contract."""
from __future__ import annotations

import uuid
from datetime import date, datetime
from typing import Annotated, Any, Literal

from pydantic import BaseModel, ConfigDict, EmailStr, Field, field_validator, model_validator

from .models import (
    AlertStatus,
    AlertType,
    CameraHealth,
    CaseStatus,
    CaseType,
    ComplaintCategory,
    ContactKind,
    GateDirection,
    IncidentKind,
    MembershipStatus,
    NotifyPref,
    PassStatus,
    Priority,
    RegistrationStatus,
    ReportStatus,
    ReportType,
    Role,
    Severity,
    VehicleVerification,
    VisitorKind,
    VisitStatus,
    WatchReason,
    WatchStatus,
    SosKind,
)

CNIC_PATTERN = r"^\d{5}-?\d{7}-?\d$"
PHONE_PATTERN = r"^(\+92|0)3\d{2}-?\d{7}$"


class ORM(BaseModel):
    model_config = ConfigDict(from_attributes=True)


class Message(BaseModel):
    detail: str


# ------------------------------------------------------------------ auth
class CitizenRegister(BaseModel):
    name: str = Field(min_length=2, max_length=100)
    email: EmailStr
    password: str = Field(min_length=8, max_length=128)
    cnic: str = Field(pattern=CNIC_PATTERN, examples=["35202-1234567-1"])
    phone: str = Field(pattern=PHONE_PATTERN, examples=["03001234567"])
    consent: bool = Field(description="Citizen accepts the privacy policy (stored as a consent record)")

    @field_validator("password")
    @classmethod
    def strong_password(cls, v: str) -> str:
        if not any(c.isdigit() for c in v) or not any(c.isalpha() for c in v):
            raise ValueError("Password must contain letters and digits")
        return v


class RegisterResponse(BaseModel):
    user_id: uuid.UUID
    otp_sent_to: str = Field(description="Masked address the code was sent to, e.g. a***@gmail.com")
    channel: str = Field("email", description="How the code was delivered")
    dev_otp: str | None = Field(None, description="Only present in development mode")


class OtpVerify(BaseModel):
    user_id: uuid.UUID
    code: str = Field(pattern=r"^\d{6}$")


class OtpResend(BaseModel):
    user_id: uuid.UUID


class LoginRequest(BaseModel):
    email: EmailStr
    password: str


class RefreshRequest(BaseModel):
    refresh_token: str


class LogoutRequest(BaseModel):
    refresh_token: str | None = None


class TokenPair(BaseModel):
    access_token: str
    refresh_token: str
    token_type: str = "bearer"
    access_expires_at: datetime
    refresh_expires_at: datetime
    user: UserOut
    media_token: str | None = Field(None, description="Put in /media/...?token= for images and audio; opens media only")


def _strong(v: str) -> str:
    if not any(c.isdigit() for c in v) or not any(c.isalpha() for c in v):
        raise ValueError("Password must contain letters and digits")
    return v


class ChangePassword(BaseModel):
    current_password: str
    new_password: str = Field(min_length=8, max_length=128)

    @field_validator("new_password")
    @classmethod
    def _strong_password(cls, v: str) -> str:
        return _strong(v)


class AdminPasswordReset(BaseModel):
    password: str = Field(min_length=8, max_length=128)

    @field_validator("password")
    @classmethod
    def _strong_password(cls, v: str) -> str:
        return _strong(v)


class PasswordChanged(BaseModel):
    detail: str
    session: TokenPair | None = Field(None, description="Fresh tokens for this device; other devices are signed out")


class ForgotPassword(BaseModel):
    email: EmailStr


class ForgotPasswordOut(BaseModel):
    detail: str
    dev_otp: str | None = Field(None, description="Only present in development mode")


class ResetPasswordWithCode(BaseModel):
    email: EmailStr
    code: str = Field(pattern=r"^\d{6}$")
    new_password: str = Field(min_length=8, max_length=128)

    @field_validator("new_password")
    @classmethod
    def _strong_password(cls, v: str) -> str:
        return _strong(v)


# ------------------------------------------------------------------ two-factor sign-in (staff)
class MfaChallenge(BaseModel):
    """Returned by /auth/login instead of tokens when a second step is needed."""
    mfa_required: bool = True
    mfa_setup: bool = Field(description="True: the account must first add an authenticator app (/auth/mfa/setup)")
    mfa_token: str = Field(description="Short-lived token for /auth/mfa/setup, /auth/mfa/enable or /auth/mfa/verify")
    expires_at: datetime
    name: str
    method: str = Field("totp", description="totp: authenticator app (staff); email: a code was emailed (citizens)")
    sent_to: str | None = Field(None, description="Masked email the code went to (method email)")
    dev_otp: str | None = Field(None, description="Only present in development mode (method email)")


class MfaResendOut(BaseModel):
    sent_to: str
    dev_otp: str | None = Field(None, description="Only present in development mode")


class MfaTokenIn(BaseModel):
    mfa_token: str | None = Field(None, description="From /auth/login; omit when signed in (Authorization header)")


class MfaSetupOut(BaseModel):
    secret: str = Field(description="For typing into the app by hand")
    otpauth_uri: str = Field(description="Show as a QR code")
    account: str
    issuer: str


class MfaCodeIn(BaseModel):
    mfa_token: str | None = None
    code: str = Field(min_length=6, max_length=12, description="6-digit app code, or a recovery code (XXXXX-XXXXX)")


class MfaEnabledOut(BaseModel):
    recovery_codes: list[str] = Field(description="Shown once. Each works one time if the phone is lost")
    session: TokenPair | None = Field(None, description="Present when this finished a sign-in")


class MfaDisableIn(BaseModel):
    password: str
    code: str = Field(min_length=6, max_length=12)


class PushTokenIn(BaseModel):
    push_token: str | None = Field(None, max_length=255, pattern=r"^Expo(nent)?PushToken\[[^\[\]\s]+\]$")


# ------------------------------------------------------------------ users
class UserOut(ORM):
    id: uuid.UUID
    name: str
    email: str
    role: Role
    zone_id: uuid.UUID | None
    society_id: uuid.UUID | None = None
    zone_ids: list[uuid.UUID] | None = Field(None, description="Zones a staff account works in; null: every zone")
    gate_ids: list[uuid.UUID] | None = Field(None, description="Guards only: the gates they work at")
    permissions: list[str] = Field(default_factory=list, description="What the role may do, for showing menus")
    is_active: bool
    is_verified: bool
    phone: str | None = None
    cnic: str | None = None
    created_at: datetime
    last_login_at: datetime | None = None
    mfa_enabled: bool = False
    mfa_required: bool = False
    locked_until: datetime | None = None


class AdminCreate(BaseModel):
    name: str = Field(min_length=2, max_length=100)
    email: EmailStr
    password: str = Field(min_length=8, max_length=128)
    role: Role
    phone: str | None = Field(None, pattern=PHONE_PATTERN)

    @field_validator("password")
    @classmethod
    def _strong_password(cls, v: str) -> str:
        return _strong(v)
    zone_id: uuid.UUID | None = Field(None, description="Main zone (zone supervisor, operator, officer)")
    zone_ids: list[uuid.UUID] = Field(default_factory=list, max_length=100, description="Further zones")
    gate_ids: list[uuid.UUID] = Field(default_factory=list, max_length=100, description="Gate guards: their gates")
    society_id: uuid.UUID | None = Field(None, description="Society admins and auditors")


class UserUpdate(BaseModel):
    name: str | None = Field(None, min_length=2, max_length=100)
    role: Role | None = None
    zone_id: uuid.UUID | None = None
    zone_ids: list[uuid.UUID] | None = Field(None, max_length=100)
    gate_ids: list[uuid.UUID] | None = Field(None, max_length=100)
    society_id: uuid.UUID | None = None
    is_active: bool | None = None


# ------------------------------------------------------------------ zones / cameras
class ZoneIn(BaseModel):
    name: str = Field(min_length=2, max_length=100)
    society_id: uuid.UUID | None = None
    description: str | None = None
    city: str | None = None
    boundary: dict = Field(description="GeoJSON Polygon, coordinates as [lng, lat]")
    alert_thresholds: dict = Field(default_factory=lambda: {"min_plate_confidence": 0.4})


class ZoneUpdate(BaseModel):
    name: str | None = None
    society_id: uuid.UUID | None = None
    description: str | None = None
    city: str | None = None
    boundary: dict | None = None
    alert_thresholds: dict | None = None


class ZoneOut(ORM):
    id: uuid.UUID
    name: str
    society_id: uuid.UUID | None
    description: str | None
    city: str | None
    boundary: dict
    center_lat: float
    center_lng: float
    alert_thresholds: dict
    created_at: datetime
    camera_count: int = 0


Share = Annotated[float, Field(ge=0, le=1)]


class CameraLane(BaseModel):
    """A part of the camera's picture. Points are shares of its width and height."""
    name: str = Field(min_length=1, max_length=60)
    polygon: list[tuple[Share, Share]] = Field(min_length=3, max_length=12)
    direction: tuple[tuple[Share, Share], tuple[Share, Share]] | None = Field(None, description="Allowed direction, from and to")
    no_stopping: bool = Field(False, description="Raise an alert when a vehicle stops here")

    @model_validator(mode="after")
    def useful(self):
        if self.direction is None and not self.no_stopping:
            raise ValueError("A lane needs a direction, no stopping, or both")
        if self.direction and abs(self.direction[0][0] - self.direction[1][0]) + abs(self.direction[0][1] - self.direction[1][1]) < 0.02:
            raise ValueError("The two points of the direction are too close together")
        return self


class CameraIn(BaseModel):
    name: str = Field(min_length=2, max_length=100)
    zone_id: uuid.UUID
    gate_id: uuid.UUID | None = Field(None, description="The gate this camera watches, if any")
    gate_direction: GateDirection | None = Field(None, description="What a gate camera records")
    ip_address: str | None = None
    stream_url: str = Field(description="rtsp://..., http(s)://... or a local video file path for demos")
    lat: float = Field(ge=-90, le=90)
    lng: float = Field(ge=-180, le=180)
    is_edge: bool = False
    enabled: bool = True


class CameraUpdate(BaseModel):
    name: str | None = None
    zone_id: uuid.UUID | None = None
    gate_id: uuid.UUID | None = None
    gate_direction: GateDirection | None = None
    ip_address: str | None = None
    stream_url: str | None = None
    lat: float | None = None
    lng: float | None = None
    is_edge: bool | None = None
    enabled: bool | None = None
    lanes: list[CameraLane] | None = Field(None, max_length=12)


class CameraOut(ORM):
    id: uuid.UUID
    name: str
    zone_id: uuid.UUID
    gate_id: uuid.UUID | None
    gate_direction: GateDirection | None
    ip_address: str | None
    stream_url: str
    lat: float
    lng: float
    is_edge: bool
    enabled: bool
    health_status: CameraHealth
    last_seen_at: datetime | None
    fps: float | None
    preview_port: int | None = None
    lanes: list[CameraLane] = []
    created_at: datetime


class WatchedCamera(CameraOut):
    """What the camera program needs to know about its camera."""
    false_accidents: list[list[float]] = Field([], description="Where staff said 'no accident' lately: x and y as shares of "
                                                               "the picture, and the confidence of that alarm")


class StreamUrlCheck(BaseModel):
    stream_url: str = Field(min_length=3, max_length=500)


class StreamCheck(BaseModel):
    reachable: bool
    detail: str
    width: int | None = None
    height: int | None = None
    fps: float | None = None


class Heartbeat(BaseModel):
    status: CameraHealth = CameraHealth.ONLINE
    fps: float | None = None
    detail: str | None = None
    preview_port: int | None = Field(None, ge=1, le=65535, description="worker's MJPEG preview port, if any")
    preview_key: str | None = Field(None, min_length=32, max_length=64,
                                    description="secret the worker checks viewing links with (new at each start)")


class PreviewLink(BaseModel):
    port: int
    path: str = Field(description="path and signed query on the worker's host")
    expires_in: int


class DeviceKeyIn(BaseModel):
    label: str = Field(min_length=2, max_length=100, description="e.g. the edge box or worker that will use it")


class DeviceKeyOut(ORM):
    id: uuid.UUID
    camera_id: uuid.UUID
    label: str
    created_at: datetime
    last_used_at: datetime | None
    revoked_at: datetime | None


class DeviceKeyCreated(DeviceKeyOut):
    key: str = Field(description="shown once; only its hash is stored")


# ------------------------------------------------------------------ detections
class BBox(BaseModel):
    x1: float
    y1: float
    x2: float
    y2: float


class DetectionIngest(BaseModel):
    camera_id: uuid.UUID
    detected_at: datetime
    plate: str | None = None
    plate_confidence: float | None = Field(None, ge=0, le=1)
    vehicle_confidence: float = Field(0.0, ge=0, le=1)
    vehicle_type: str | None = None
    vehicle_type_confidence: float | None = Field(None, ge=0, le=1)
    color: str | None = None
    color_confidence: float | None = Field(None, ge=0, le=1)
    make: str | None = Field(None, max_length=50)
    model: str | None = Field(None, max_length=50)
    model_confidence: float | None = Field(None, ge=0, le=1)
    body_type: str | None = Field(None, max_length=30)
    body_type_confidence: float | None = Field(None, ge=0, le=1)
    vehicle_bbox: BBox | None = None
    plate_bbox: BBox | None = None
    snapshot_b64: str | None = Field(None, description="JPEG, base64 (no data: prefix)")
    plate_crop_b64: str | None = None
    embedding: list[float] | None = None
    embedding_version: str | None = Field(None, max_length=32, description="Which model made the embedding")
    track_id: int | None = None
    client_event_id: str | None = Field(None, max_length=80)
    source: str = "live"


class DetectionOut(ORM):
    id: uuid.UUID
    camera_id: uuid.UUID
    camera_name: str | None = None
    zone_id: uuid.UUID
    zone_name: str | None = None
    plate: str | None
    plate_display: str | None = None
    plate_confidence: float | None
    vehicle_confidence: float
    vehicle_type: str | None
    vehicle_type_confidence: float | None
    color: str | None
    color_confidence: float | None
    make: str | None = None
    model: str | None = None
    model_confidence: float | None = None
    body_type: str | None = None
    body_type_confidence: float | None = None
    vehicle_bbox: dict | None
    plate_bbox: dict | None
    snapshot_url: str | None = None
    plate_crop_url: str | None = None
    track_id: int | None
    source: str
    detected_at: datetime
    watchlist_hit: bool = False
    corrected_at: datetime | None = None
    plate_as_read: str | None = Field(None, description="What the camera read, if staff corrected the plate")


class RegistryRecord(ORM):
    """From the simulated registry. The owner is left out: staff do not need it to recognise a vehicle."""
    make: str
    model: str
    color: str
    year: int
    body_type: str
    province: str
    status: RegistrationStatus


class Sighting(DetectionOut):
    lat: float
    lng: float


class VehicleSummary(BaseModel):
    plate: str
    plate_display: str
    registry: RegistryRecord | None = Field(description="None: the plate is not in the registry")
    registry_is_demo: bool = True
    watchlist_reason: WatchReason | None
    sightings: list[Sighting]


class PlateCorrection(BaseModel):
    plate: str


class SimilarDetection(BaseModel):
    detection: DetectionOut
    similarity: float


class DescriptionUnderstood(BaseModel):
    colors: list[str]
    make: str | None
    model: str | None
    body_types: list[str]
    plate_part: str | None
    since: datetime | None
    until: datetime | None
    places: list[str]
    unused: list[str] = Field(description="Words the search did not understand")


class DescribedDetection(BaseModel):
    detection: DetectionOut
    full_match: bool = Field(description="False: a near colour, or a detail the camera could not read")


class DescriptionSearch(BaseModel):
    understood: DescriptionUnderstood
    items: list[DescribedDetection]


class AnomalyIngest(BaseModel):
    """Event from Model 2: ``accident``, ``wrong_way``, ``stopped_vehicle``, ``sudden_decel`` or ``collision_proxy``.

    ``accident_update`` tells which vehicles of an earlier accident drove away: ``details.accident`` is the
    ``client_event_id`` of that accident, ``details.vehicles`` lists track_id, left_scene and left_after_s.
    """
    camera_id: uuid.UUID
    event_type: str
    occurred_at: datetime
    severity: Severity = Severity.MEDIUM
    track_id: int | None = None
    confidence: float | None = None
    plate: str | None = Field(None, max_length=20, description="The vehicle's plate, if it was read")
    client_event_id: str | None = Field(None, max_length=80, description="Sent again after an outage: stored once")
    details: dict = Field(default_factory=dict)
    snapshot_b64: str | None = None
    pictures_b64: list[str] = Field(default_factory=list, max_length=4, description="An accident, before to after, then close-ups")


class AccidentResponse(BaseModel):
    outcome: Literal["confirmed", "false_alarm"] | None = None
    called_1122: bool = False
    injured: int | None = Field(None, ge=0, le=100)
    note: str | None = Field(None, max_length=1000)


class DriverWarning(BaseModel):
    message: str | None = Field(None, max_length=500)


# ------------------------------------------------------------------ alerts
class AlertOut(ORM):
    id: uuid.UUID
    alert_type: AlertType
    severity: Severity
    status: AlertStatus
    title: str
    plate: str | None
    details: dict
    detection_id: uuid.UUID | None
    related_detection_id: uuid.UUID | None
    report_id: uuid.UUID | None
    watchlist_id: uuid.UUID | None
    zone_id: uuid.UUID | None
    assigned_to: uuid.UUID | None
    case_id: uuid.UUID | None
    admin_action: str | None
    created_at: datetime
    updated_at: datetime
    resolved_at: datetime | None
    snapshot_url: str | None = None
    camera_id: uuid.UUID | None = None
    camera_name: str | None = None
    vehicle_type: str | None = None
    vehicle_color: str | None = None
    vehicle_make: str | None = None
    vehicle_model: str | None = None


class AlertAction(BaseModel):
    action: str = Field(pattern="^(acknowledge|escalate|dismiss|close|assign|link_case)$")
    note: str | None = None
    assigned_to: uuid.UUID | None = None
    case_id: uuid.UUID | None = None


# ------------------------------------------------------------------ watchlist
class WatchlistIn(BaseModel):
    plate: str
    reason: WatchReason
    notes: str | None = None
    expiry_date: date | None = None
    responsible_officer_id: uuid.UUID | None = None


class WatchlistUpdate(BaseModel):
    reason: WatchReason | None = None
    notes: str | None = None
    expiry_date: date | None = None
    responsible_officer_id: uuid.UUID | None = None
    status: WatchStatus | None = None


class WatchlistOut(ORM):
    id: uuid.UUID
    plate: str
    plate_display: str | None = None
    reason: WatchReason
    status: WatchStatus
    notes: str | None
    expiry_date: date | None
    added_by: uuid.UUID | None
    responsible_officer_id: uuid.UUID | None
    source_report_id: uuid.UUID | None
    created_at: datetime
    updated_at: datetime


# ------------------------------------------------------------------ incidents
class IncidentIn(BaseModel):
    kind: IncidentKind
    occurred_at: datetime
    lat: float = Field(ge=-90, le=90)
    lng: float = Field(ge=-180, le=180)
    address: str | None = Field(None, max_length=300)
    description: str = Field(min_length=5, max_length=2000)


class IncidentUpdate(BaseModel):
    kind: IncidentKind | None = None
    occurred_at: datetime | None = None
    lat: float | None = Field(None, ge=-90, le=90)
    lng: float | None = Field(None, ge=-180, le=180)
    address: str | None = Field(None, max_length=300)
    description: str | None = Field(None, min_length=5, max_length=2000)


class IncidentOut(ORM):
    id: uuid.UUID
    reference: str
    kind: IncidentKind
    occurred_at: datetime
    lat: float
    lng: float
    address: str | None
    description: str
    zone_id: uuid.UUID | None
    case_id: uuid.UUID | None
    case_number: str | None = None
    created_by_name: str | None = None
    created_at: datetime


class SosLocation(BaseModel):
    lat: float = Field(ge=-90, le=90)
    lng: float = Field(ge=-180, le=180)
    accuracy_m: float | None = Field(None, ge=0)


class SosIn(BaseModel):
    kind: SosKind = SosKind.OTHER
    lat: float | None = Field(None, ge=-90, le=90, description="Leave lat and lng out if the phone gives no location")
    lng: float | None = Field(None, ge=-180, le=180)
    accuracy_m: float | None = Field(None, ge=0)
    note: str | None = Field(None, max_length=500)

    @model_validator(mode="after")
    def _both(self):
        if (self.lat is None) != (self.lng is None):
            raise ValueError("Give both lat and lng, or neither")
        return self


class SosOut(BaseModel):
    id: uuid.UUID
    reference: str
    kind: SosKind
    status: str = Field(description="sent, unanswered (after 2 minutes), accepted or closed")
    covered: bool = Field(description="False: the caller is outside the area that this system covers")
    located: bool
    safe: bool
    created_at: datetime
    accepted_at: datetime | None


class SosStaffOut(SosOut):
    caller_name: str
    caller_phone: str | None
    caller_home: str | None
    lat: float | None
    lng: float | None
    accuracy_m: float | None
    located_at: datetime | None
    note: str | None
    place: str
    zone_id: uuid.UUID | None
    alert_id: uuid.UUID
    alert_status: AlertStatus
    accepted_by_name: str | None
    closed_at: datetime | None
    outcome: str | None
    incident_id: uuid.UUID | None


class IncidentCaseIn(BaseModel):
    detection_ids: list[uuid.UUID] = Field(default_factory=list, max_length=20)
    priority: Priority = Priority.HIGH
    assigned_to: uuid.UUID | None = None


class IncidentCamera(BaseModel):
    id: uuid.UUID
    name: str
    lat: float
    lng: float
    distance_m: int
    health: CameraHealth


class NearestCamera(BaseModel):
    name: str
    distance_m: int


class IncidentReason(BaseModel):
    code: str
    text: str


class LastSeen(BaseModel):
    at: datetime
    camera_name: str
    zone_name: str


class IncidentVehicle(BaseModel):
    plate: str | None = Field(description="Only when it was read well enough")
    plate_display: str | None
    level: str = Field(description="high, medium or low: where to look first, not who did it")
    reasons: list[IncidentReason]
    resident: bool
    often_here: bool = Field(description="Seen near this place on many earlier days")
    whereabouts: str | None = Field(description="inside or left, from the gate log if the town has one")
    first_at: datetime
    last_at: datetime
    times_seen: int
    closest_m: int
    detection: DetectionOut
    last_seen: LastSeen | None


class IncidentVehicles(BaseModel):
    since: datetime
    until: datetime
    radius_m: int
    cameras: list[IncidentCamera]
    nearest_camera: NearestCamera | None = Field(description="When no camera is within the radius")
    sightings: int
    capped: bool = Field(description="True: too many sightings, the last ones are missing")
    vehicles_found: int
    vehicles: list[IncidentVehicle]
    not_understood: list[str]


# ------------------------------------------------------------------ cases
class CaseIn(BaseModel):
    title: str = Field(min_length=3, max_length=200)
    case_type: CaseType
    description: str = Field(min_length=3)
    priority: Priority
    zone_id: uuid.UUID | None = None
    assigned_to: uuid.UUID | None = None
    alert_ids: list[uuid.UUID] = Field(default_factory=list)
    report_ids: list[uuid.UUID] = Field(default_factory=list)


class CaseUpdate(BaseModel):
    title: str | None = Field(None, min_length=3, max_length=200)
    description: str | None = None
    priority: Priority | None = None
    case_type: CaseType | None = None


class CaseStatusChange(BaseModel):
    status: CaseStatus
    note: str | None = None
    resolution_notes: str | None = None
    message_to_citizen: str | None = Field(None, max_length=1000, description="Shown to the citizen, unlike the notes")


class CaseAssign(BaseModel):
    officer_id: uuid.UUID
    note: str | None = None


class CaseLinkIn(BaseModel):
    target_type: str = Field(pattern="^(alert|report|complaint|detection)$")
    target_id: uuid.UUID
    note: str | None = None


class CaseNoteIn(BaseModel):
    body: str = Field(min_length=1)


class CaseNoteOut(ORM):
    id: uuid.UUID
    author_id: uuid.UUID
    author_name: str | None = None
    kind: str
    body: str
    from_status: str | None
    to_status: str | None
    created_at: datetime


class EvidenceOut(ORM):
    id: uuid.UUID
    case_id: uuid.UUID | None
    report_id: uuid.UUID | None
    complaint_id: uuid.UUID | None
    original_name: str
    mime_type: str
    size_bytes: int
    sha256: str
    description: str | None
    uploaded_by: uuid.UUID
    created_at: datetime
    url: str | None = None
    uploaded_by_name: str | None = None


class CaseLinkOut(ORM):
    id: uuid.UUID
    target_type: str
    target_id: uuid.UUID
    note: str | None
    linked_by: uuid.UUID
    linked_by_name: str | None = None
    created_at: datetime


class CaseOut(ORM):
    id: uuid.UUID
    case_number: str
    title: str
    case_type: CaseType
    description: str
    priority: Priority
    status: CaseStatus
    zone_id: uuid.UUID | None
    created_by: uuid.UUID
    assigned_to: uuid.UUID | None
    assigned_to_name: str | None = None
    created_by_name: str | None = None
    resolution_notes: str | None
    summary: dict | None
    created_at: datetime
    updated_at: datetime
    closed_at: datetime | None
    archived_at: datetime | None = Field(None, description="Set when the case moved to the archive; it can then only be read")


class CaseDetail(CaseOut):
    links: list[CaseLinkOut] = []
    timeline: list[CaseNoteOut] = []
    evidence: list[EvidenceOut] = []


# ------------------------------------------------------------------ citizen
class VehicleStatusOut(BaseModel):
    plate: str
    plate_display: str
    registration_status: str = Field(description="registered | unregistered | reported_stolen")
    public_flag: str = Field(description="clear | suspicious")
    indicator: str = Field(description="green | amber | red")
    make: str | None = None
    model: str | None = None
    color: str | None = None
    year: int | None = None
    last_verified_at: datetime | None = None
    message: str


class CitizenStep(BaseModel):
    step: str = Field(description="received, under_review, assigned, investigating, late, reopened, resolved or dismissed")
    message: str | None = Field(None, description="Written by staff for the citizen")
    at: datetime


class ReportOut(ORM):
    id: uuid.UUID
    reference: str
    report_type: ReportType
    citizen_id: uuid.UUID
    plate: str | None
    description: str
    lat: float | None
    lng: float | None
    address: str | None
    incident_date: date | None
    zone_id: uuid.UUID | None
    status: ReportStatus
    cross_reference: dict | None = None
    admin_notes: str | None = None
    created_at: datetime
    updated_at: datetime
    occurred_at: datetime | None = None
    due_at: datetime | None = Field(None, description="Staff promise to have dealt with it by then")
    late: bool = False
    can_reopen: bool = False
    media: list[EvidenceOut] = []
    timeline: list[CitizenStep] = []


class ReopenIn(BaseModel):
    message: str = Field(min_length=5, max_length=1000, description="What is still wrong")


class AnswerFigures(BaseModel):
    open: int
    late: int
    answered: int
    answered_in_time: int
    median_hours: float | None
    days: int


class ReportReview(BaseModel):
    status: ReportStatus
    admin_notes: str | None = None
    message_to_citizen: str | None = Field(None, max_length=1000, description="Shown to the citizen, unlike the notes")
    confirm_watchlist: bool | None = Field(None, description="For lost/stolen plates: confirm or reject the auto-flag")


class ComplaintOut(ORM):
    id: uuid.UUID
    reference: str
    citizen_id: uuid.UUID
    category: ComplaintCategory
    plate: str | None
    description: str
    transcript: str | None
    transcript_language: str | None
    lat: float | None
    lng: float | None
    address: str | None
    zone_id: uuid.UUID | None
    status: ReportStatus
    admin_notes: str | None = None
    created_at: datetime
    updated_at: datetime
    occurred_at: datetime | None = None
    due_at: datetime | None = Field(None, description="Staff promise to have dealt with it by then")
    late: bool = False
    can_reopen: bool = False
    has_audio: bool = False
    media: list[EvidenceOut] = []
    timeline: list[CitizenStep] = []


class ComplaintReview(BaseModel):
    status: ReportStatus
    admin_notes: str | None = None
    message_to_citizen: str | None = Field(None, max_length=1000, description="Shown to the citizen, unlike the notes")


class TranscriptionOut(BaseModel):
    text: str
    language: str | None
    duration_s: float | None
    suggested_category: ComplaintCategory | None


class CitizenVehicleOut(ORM):
    id: uuid.UUID
    plate: str
    plate_display: str | None = None
    make: str
    model: str
    color: str
    year: int
    notify_pref: NotifyPref
    verification: VehicleVerification
    monitoring_enabled: bool
    created_at: datetime
    locked: bool = Field(False, description="Now: locked by hand, or inside the nightly hours")
    locked_since: datetime | None = None
    locked_by_hand: bool = False
    night_lock_from: str | None = None
    night_lock_to: str | None = None
    reported_stolen: bool = False
    moved: "VehicleMoved | None" = Field(None, description="Set while the owner has not answered whether it is them")


class VehicleMoved(BaseModel):
    seen_at: datetime
    camera_name: str | None


LocalTime = Annotated[str, Field(pattern=r"^([01]\d|2[0-3]):[0-5]\d$", description="Pakistan time, such as 23:00")]


class CitizenVehicleUpdate(BaseModel):
    notify_pref: NotifyPref | None = None
    monitoring_enabled: bool | None = None
    locked: bool | None = Field(None, description="false also answers \"it is me\" to a movement alert")
    night_lock_from: LocalTime | None = None
    night_lock_to: LocalTime | None = None

    @model_validator(mode="after")
    def _both_times(self):
        given = {"night_lock_from", "night_lock_to"} & self.model_fields_set
        if given and (len(given) == 1 or (self.night_lock_from is None) != (self.night_lock_to is None)):
            raise ValueError("Give both night_lock_from and night_lock_to, or null for both")
        return self


class StolenIn(BaseModel):
    note: str | None = Field(None, max_length=1000, description="When and where, in the owner's words")


class VehicleSighting(BaseModel):
    detected_at: datetime
    zone_name: str | None
    camera_name: str | None


class AdvisoryIn(BaseModel):
    title: str = Field(min_length=3, max_length=200)
    body: str
    zone_id: uuid.UUID | None = None
    active: bool = True


class AdvisoryOut(ORM):
    id: uuid.UUID
    title: str
    body: str
    zone_id: uuid.UUID | None
    active: bool
    created_at: datetime


class ZoneSafetySummary(BaseModel):
    zone_id: uuid.UUID
    zone_name: str
    city: str | None
    incidents_last_7_days: int
    incidents_last_30_days: int
    level: str = Field(description="low | moderate | high")


class NotificationOut(ORM):
    id: uuid.UUID
    kind: str
    title: str
    body: str
    ref_type: str | None
    ref_id: uuid.UUID | None
    read: bool
    created_at: datetime


# ------------------------------------------------------------------ governance
class AuditOut(ORM):
    id: int
    actor_id: uuid.UUID | None
    actor_role: str | None
    actor_name: str | None = None
    action: str
    resource_type: str | None
    resource_id: str | None
    details: dict
    ip_address: str | None
    created_at: datetime
    chain_seq: int | None = None
    prev_hash: str | None = None
    hash: str | None = None


class PrivacySettings(BaseModel):
    retention_days: dict[str, int] = Field(
        default_factory=lambda: {"detections_unlinked": 90, "case_linked_after_close": 180,
                                 "reports": 365, "notifications": 90,
                                 "gate_log": 90})
    anonymize: dict[str, bool] = Field(
        default_factory=lambda: {"cnic_in_exports": True, "phone_in_exports": True, "citizen_name": False,
                                 "plates_in_public_stats": True})


class PurgeResult(BaseModel):
    detections_deleted: int
    snapshots_deleted: int
    notifications_deleted: int
    visits_deleted: int = 0
    reports_deleted: int = Field(0, description="Finished citizen reports and complaints past their period")
    cases_archived: int = 0
    watchlist_expired: int
    ran_at: datetime


class EdgeEvent(DetectionIngest):
    client_event_id: str = Field(max_length=80)


class EdgeSyncIn(BaseModel):
    camera_id: uuid.UUID
    offline_from: datetime | None = None
    offline_to: datetime | None = None
    events: list[EdgeEvent] = Field(max_length=1000)


class EdgeSyncOut(BaseModel):
    batch_id: uuid.UUID
    received: int
    inserted: int
    duplicates: int
    errors: int
    error_details: list[str] = []


class StatsOverview(BaseModel):
    detections_today: int
    detections_last_hour: int
    plates_read_today: int
    open_alerts: int
    high_alerts_open: int
    open_cases: int
    pending_reports: int
    pending_complaints: int
    cameras_online: int
    cameras_total: int
    watchlist_active: int


class TimeBucket(BaseModel):
    bucket: datetime
    count: int


class LabelCount(BaseModel):
    label: str
    count: int


class SystemHealth(BaseModel):
    status: str
    version: str
    database: str
    cpu_percent: float | None
    memory_percent: float | None
    memory_used_mb: float | None
    gpu: dict | None
    api_latency_ms_p50: float | None
    api_latency_ms_p95: float | None
    requests_last_minute: int
    websocket_clients: int
    cameras: dict[str, int]
    uptime_s: float
    checked_at: datetime


# ------------------------------------------------------------------ societies, gates, visits and passes
class SocietyIn(BaseModel):
    name: str = Field(min_length=2, max_length=100)
    city: str | None = Field(None, max_length=80)
    visitor_timeout_hours: int = Field(24, ge=1, le=24 * 14)
    resident_timeout_days: int = Field(30, ge=1, le=365)
    night_from_hour: int = Field(23, ge=0, le=23)
    night_to_hour: int = Field(5, ge=0, le=23)


class SocietyUpdate(BaseModel):
    name: str | None = Field(None, min_length=2, max_length=100)
    city: str | None = Field(None, max_length=80)
    visitor_timeout_hours: int | None = Field(None, ge=1, le=24 * 14)
    resident_timeout_days: int | None = Field(None, ge=1, le=365)
    night_from_hour: int | None = Field(None, ge=0, le=23)
    night_to_hour: int | None = Field(None, ge=0, le=23)


class SocietyOut(ORM):
    id: uuid.UUID
    name: str
    city: str | None
    visitor_timeout_hours: int
    resident_timeout_days: int
    night_from_hour: int
    night_to_hour: int


class GateIn(BaseModel):
    name: str = Field(min_length=2, max_length=100)
    zone_id: uuid.UUID


class GateUpdate(BaseModel):
    name: str | None = Field(None, min_length=2, max_length=100)
    active: bool | None = None


class GateOut(BaseModel):
    id: uuid.UUID
    name: str
    zone_id: uuid.UUID
    zone_name: str
    society_id: uuid.UUID | None
    active: bool
    cameras: int = 0


class PassageIn(BaseModel):
    plate: str = Field(max_length=20)
    direction: GateDirection
    note: str | None = Field(None, max_length=300)
    occurred_at: datetime | None = Field(None, description="Default: now")

    @field_validator("direction")
    @classmethod
    def _one_way(cls, v: GateDirection) -> GateDirection:
        if v == GateDirection.BOTH:
            raise ValueError("Choose entry or exit")
        return v


class GateEventOut(BaseModel):
    id: uuid.UUID
    gate_id: uuid.UUID
    gate_name: str
    zone_id: uuid.UUID
    visit_id: uuid.UUID
    plate: str
    plate_display: str | None
    direction: GateDirection
    occurred_at: datetime
    manual: bool
    note: str | None
    kind: VisitorKind
    pass_problem: str | None
    visitor_name: str | None
    unit: str | None
    vehicle_type: str | None
    color: str | None = None
    make: str | None = None
    model: str | None = None
    snapshot_url: str | None


class VisitOut(BaseModel):
    id: uuid.UUID
    society_id: uuid.UUID
    plate: str
    plate_display: str | None
    kind: VisitorKind
    status: VisitStatus
    entry_gate: str | None
    entry_at: datetime | None
    exit_gate: str | None
    exit_at: datetime | None
    visitor_name: str | None
    unit: str | None
    pass_until: datetime | None


class PassIn(BaseModel):
    society_id: uuid.UUID
    plate: str = Field(max_length=20)
    visitor_name: str = Field(min_length=2, max_length=100)
    unit: str | None = Field(None, min_length=1, max_length=100, description="House being visited (residents: own house)")
    gate_ids: list[uuid.UUID] = Field(default_factory=list, max_length=100, description="Empty: every gate")
    valid_from: datetime
    valid_until: datetime


class PassOut(BaseModel):
    id: uuid.UUID
    reference: str
    society_id: uuid.UUID
    plate: str
    plate_display: str | None
    visitor_name: str
    unit: str
    gate_ids: list[uuid.UUID]
    gate_names: list[str]
    valid_from: datetime
    valid_until: datetime
    status: PassStatus
    by_resident: bool
    created_at: datetime


class MembershipIn(BaseModel):
    society_id: uuid.UUID
    unit: str = Field(min_length=1, max_length=100)


class MembershipOut(BaseModel):
    id: uuid.UUID
    user_id: uuid.UUID
    citizen_name: str
    society_id: uuid.UUID
    society_name: str
    unit: str
    status: MembershipStatus
    created_at: datetime


class RolePermissionsIn(BaseModel):
    role: Role
    permissions: list[str]


TokenPair.model_rebuild()

AnyDict = dict[str, Any]


# ------------------------------------------------------------------ public site
class TransparencyOut(BaseModel):
    societies: int
    gates: int
    cameras: int
    sightings_last_30_days: int
    reports_last_30_days: int
    reports_answered_last_30_days: int
    sightings_kept_days: int
    gate_log_kept_days: int
    as_of: datetime


class DemoRequestIn(BaseModel):
    model_config = ConfigDict(str_strip_whitespace=True)
    name: str = Field(min_length=2, max_length=100)
    email: EmailStr
    phone: str | None = Field(None, max_length=30)
    organisation: str | None = Field(None, max_length=150)
    message: str | None = Field(None, max_length=2000)
    website: str | None = Field(None, max_length=200, description="Leave empty (spam trap)")


class ContactRequestOut(ORM):
    id: uuid.UUID
    kind: ContactKind
    name: str
    email: str
    phone: str | None
    organisation: str | None
    message: str | None
    note: str | None
    handled_at: datetime | None
    created_at: datetime


class ContactRequestUpdate(BaseModel):
    handled: bool
    note: str | None = Field(None, max_length=1000)


# ------------------------------------------------------------------ webhooks
class WebhookIn(BaseModel):
    name: str = Field(min_length=2, max_length=100)
    url: str = Field(max_length=500)
    events: list[str] = Field(min_length=1)
    society_id: uuid.UUID | None = Field(None, description="Only events in this society; empty means everywhere")


class WebhookUpdate(BaseModel):
    name: str | None = Field(None, min_length=2, max_length=100)
    url: str | None = Field(None, max_length=500)
    events: list[str] | None = Field(None, min_length=1)
    society_id: uuid.UUID | None = None
    active: bool | None = None


class WebhookOut(ORM):
    id: uuid.UUID
    name: str
    url: str
    events: list[str]
    society_id: uuid.UUID | None
    active: bool
    created_at: datetime
    sent: int = 0
    failed: int = 0
    waiting: int = 0


class WebhookCreated(WebhookOut):
    secret: str = Field(description="Shown only now. The receiver uses it to check X-IVVSP-Signature")


class WebhookDelivery(ORM):
    id: uuid.UUID
    event: str
    status: str
    attempts: int
    last_error: str | None
    created_at: datetime
    sent_at: datetime | None


class CameraEvidence(BaseModel):
    occurred_at: datetime
    time_given: bool = Field(description="False: the citizen gave no time, so the time of sending is used")
    margin_min: int = Field(description="Searched this many minutes before and after")
    located: bool
    cameras: list[IncidentCamera]
    plate_seen: list[DetectionOut] = Field(description="Sightings of the plate that the citizen named, at any camera")
    vehicles: list[IncidentVehicle]
    vehicles_found: int
    events: list[AlertOut] = Field(description="Dangerous-driving alerts from these cameras at that time")


class ReadinessCheck(BaseModel):
    key: str
    title: str
    status: Literal["ok", "attention", "problem", "none"] = Field(description="none: nothing to judge in this period")
    finding: str
    action: str | None


class ReadinessCamera(BaseModel):
    id: uuid.UUID
    name: str
    zone_id: uuid.UUID
    gate: str | None
    status: CameraHealth
    working: bool
    uptime: float = Field(description="Percent of the period with a recording")
    hours_down: float
    times_down: int
    last_seen_at: datetime | None
    last_vehicle_at: datetime | None
    silent: bool = Field(description="Connected, but no vehicle for 24 hours")


class ReadinessGate(BaseModel):
    id: uuid.UUID
    name: str
    entry_camera: bool
    exit_camera: bool
    guards: int
    entries: int
    exits: int
    days_without_record: list[date]


class ReadinessPeople(BaseModel):
    visits: int
    visitors_with_pass: int
    without_pass: int
    exit_not_seen: int
    passes_made: int


class AnswerTimes(BaseModel):
    total: int
    answered: int
    in_time: int
    median_minutes: float | None
    limit_minutes: int


class ReadinessReport(BaseModel):
    society: SocietyOut | None
    since: datetime
    until: datetime
    days: int
    zones: list[str]
    checks: list[ReadinessCheck]
    cameras: list[ReadinessCamera]
    gates: list[ReadinessGate]
    people: ReadinessPeople | None = Field(description="None: this place has no gates")
    residents: int
    applications_waiting: int
    staff: dict[str, int] = Field(description="Active staff accounts by role")
    response: dict[Literal["alerts", "sos"], AnswerTimes]
    complaints: AnswerFigures
