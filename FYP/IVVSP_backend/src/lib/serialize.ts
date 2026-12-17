/**
 * Row -> API shape mappers.
 *
 * THIS FILE IS THE CONTRACT. Each function's return type is what a screen in
 * `IVVSP/app/` destructures, and each field is named exactly as that screen
 * expects it. Renaming anything here breaks a screen with no type error to
 * catch it, because the mobile app is plain JavaScript.
 *
 * Two naming decisions worth knowing about, because they look inconsistent:
 *
 *   * `Vehicle.year` is exposed as `yearOfManufacture`, and `Detection.imageUrl`
 *     as `snapshotUrl`. Both names come from the app's display code, not from
 *     the column. Keep the aliases; renaming the columns is what causes drift.
 *   * `GET /reports/mine` merges reports and complaints into one list, giving a
 *     complaint the synthetic type `TRAFFIC_COMPLAINT`. The app renders that
 *     with `humanizeEnum()` and must be able to tell all three apart.
 */

import type {
  Advisory,
  Complaint,
  ComplaintMedia,
  Detection,
  IncidentSummary,
  Report,
  ReportMedia,
  User,
  Vehicle,
  VehicleRegistry,
} from '@prisma/client';

import {
  COMPLAINT_REPORT_TYPE,
  MEDIA_TYPE,
  VEHICLE_STATUS,
  WORKFLOW_STATUS,
} from './enums.js';

// ---------------------------------------------------------------------------
// Auth
// ---------------------------------------------------------------------------

/**
 * Everything the app reads off a user: `fullName` on the home greeting,
 * `cnic`/`phone` on the profile screen (masked client-side), `city` when set.
 * The password hash is deliberately absent.
 */
export function serializeUser(user: User) {
  return {
    id: user.id,
    fullName: user.fullName,
    email: user.email,
    cnic: user.cnic,
    phone: user.phone,
    city: user.city,
    createdAt: user.createdAt.toISOString(),
  };
}

// ---------------------------------------------------------------------------
// FR-10 — vehicle status
// ---------------------------------------------------------------------------

export interface VehicleStatusResponse {
  status: string;
  plate: string;
  checkedAt: string;
  ownerName?: string;
  make?: string;
  model?: string;
  yearOfManufacture?: number;
  registrationExpiry?: string;
  verifiedAt?: string;
  watchlistReason?: string;
  reportedAt?: string;
  policeStation?: string;
  lastSeen?: { location: string; at: string };
}

/**
 * Precedence is deliberate and is the whole point of the endpoint:
 *
 *   1. an ACTIVE watchlist entry  -> STOLEN  (a citizen report outranks the
 *      registry, because the registry can lag a theft by hours)
 *   2. a registry row, registered -> REGISTERED
 *   3. anything else               -> UNREGISTERED
 *
 * An unknown plate is NOT an error. Returning 404 would make the check screen
 * show a failure state for the most common real-world outcome — nobody has
 * registered that plate — so it returns `UNREGISTERED` with no details.
 */
export function buildVehicleStatus(args: {
  display: string;
  registry: VehicleRegistry | null;
  watchlist: {
    reason: string | null;
    incident: string | null;
    policeStation: string | null;
    createdAt: Date;
  } | null;
}): VehicleStatusResponse {
  const { display, registry, watchlist } = args;
  const checkedAt = new Date().toISOString();

  if (watchlist) {
    return {
      status: VEHICLE_STATUS.STOLEN,
      plate: display,
      checkedAt,
      watchlistReason: watchlist.reason ?? defaultWatchlistReason(watchlist.incident),
      reportedAt: watchlist.createdAt.toISOString(),
      policeStation: watchlist.policeStation ?? undefined,
    };
  }

  if (registry?.isRegistered) {
    return {
      status: VEHICLE_STATUS.REGISTERED,
      plate: registry.displayPlate,
      checkedAt,
      ownerName: registry.ownerName ?? undefined,
      make: registry.make ?? undefined,
      model: registry.model ?? undefined,
      yearOfManufacture: registry.year ?? undefined,
      registrationExpiry: registry.registrationExpiry?.toISOString(),
      verifiedAt: registry.updatedAt.toISOString(),
      policeStation: registry.policeStation ?? undefined,
      lastSeen:
        registry.lastSeenLocation && registry.lastSeenAt
          ? { location: registry.lastSeenLocation, at: registry.lastSeenAt.toISOString() }
          : undefined,
    };
  }

  return { status: VEHICLE_STATUS.UNREGISTERED, plate: display, checkedAt };
}

function defaultWatchlistReason(incident: string | null): string {
  switch (incident) {
    case 'VEHICLE_STOLEN':
      return 'Reported stolen by the registered owner.';
    case 'PLATE_REMOVED':
      return 'Plate reported removed or swapped.';
    case 'PLATE_DAMAGED':
      return 'Plate reported damaged and no longer readable.';
    case 'PLATE_MISPLACED':
      return 'Plate reported lost or misplaced.';
    default:
      return 'Flagged on the IVVSP watchlist.';
  }
}

// ---------------------------------------------------------------------------
// FR-14 — monitored vehicles
// ---------------------------------------------------------------------------

type VehicleWithCounts = Vehicle & {
  _count?: { detections: number };
  detectionCount?: number;
  alertCount?: number;
  lastDetectedAt?: Date | null;
};

export function serializeVehicle(vehicle: VehicleWithCounts) {
  return {
    id: vehicle.id,
    plate: vehicle.displayPlate,
    make: vehicle.make ?? undefined,
    model: vehicle.model ?? undefined,
    color: vehicle.color ?? undefined,
    yearOfManufacture: vehicle.year ?? undefined,
    chassisNumber: vehicle.chassisNumber ?? undefined,
    nickname: vehicle.nickname ?? undefined,
    photoUrl: vehicle.photoUrl ?? undefined,
    isPrimary: vehicle.isPrimary,
    monitoringStatus: vehicle.monitoringStatus,
    detectionCount: vehicle.detectionCount ?? 0,
    alertCount: vehicle.alertCount ?? 0,
    lastDetectedAt: vehicle.lastDetectedAt?.toISOString() ?? null,
    createdAt: vehicle.createdAt.toISOString(),
  };
}

/**
 * `GET /vehicles/detections`.
 *
 * `camera` is emitted as a nested object as well as the flat `cameraName`, so
 * the screen works whether it reads `detection.camera.name` or
 * `detection.cameraName` — the app's list and its zone breakdown each pick a
 * different one. `confidence` is already an Int 0-100 in the database.
 */
export function serializeDetection(detection: Detection) {
  return {
    id: detection.id,
    plate: detection.displayPlate,
    camera: {
      id: detection.cameraId,
      name: detection.cameraName,
      zone: detection.zone ?? undefined,
    },
    cameraName: detection.cameraName,
    city: detection.city ?? undefined,
    zone: detection.zone ?? undefined,
    address: detection.address ?? undefined,
    latitude: detection.latitude ?? undefined,
    longitude: detection.longitude ?? undefined,
    speed: detection.speed ?? undefined,
    confidence: detection.confidence,
    isAlert: detection.isAlert,
    alertType: detection.alertType ?? undefined,
    snapshotUrl: detection.imageUrl ?? undefined,
    imageUrl: detection.imageUrl ?? undefined,
    reference: detection.reference ?? undefined,
    capturedAt: detection.capturedAt.toISOString(),
    detectedAt: detection.capturedAt.toISOString(),
  };
}

// ---------------------------------------------------------------------------
// FR-11 — advisories & incident summaries
// ---------------------------------------------------------------------------

export function serializeAdvisory(advisory: Advisory) {
  return {
    id: advisory.id,
    title: advisory.title,
    body: advisory.body,
    category: advisory.category ?? undefined,
    severity: advisory.severity,
    city: advisory.city,
    zone: advisory.zone ?? undefined,
    area: advisory.area ?? undefined,
    publishedAt: advisory.publishedAt.toISOString(),
    expiresAt: advisory.expiresAt?.toISOString() ?? null,
  };
}

/**
 * `level` is what the app renders as a severity badge. It is stored on the row
 * rather than derived from a count, because a single day with 40 accidents in a
 * zone is not the same risk as 40 accidents spread over 30 days, and the server
 * is the only place that knows the timeframe.
 */
export function serializeIncidentSummary(summary: IncidentSummary) {
  let topCategory: string | null = null;
  try {
    const breakdown = JSON.parse(summary.breakdownJson) as Record<string, number>;
    const entries = Object.entries(breakdown).filter(([, count]) => count > 0);
    if (entries.length) {
      entries.sort((a, b) => b[1] - a[1]);
      topCategory = entries[0][0];
    }
  } catch {
    // A malformed breakdown must not fail the whole summary; the app handles a
    // null topCategory by omitting the clause.
    topCategory = null;
  }

  return {
    city: summary.city,
    zone: summary.zone,
    totalIncidents: summary.incidentCount,
    level: summary.level,
    periodLabel: summary.periodLabel,
    trend: summary.trend,
    topCategory,
    snapshotDate: summary.snapshotDate.toISOString(),
  };
}

// ---------------------------------------------------------------------------
// Reports & complaints
// ---------------------------------------------------------------------------

/**
 * One row shape for `GET /reports/mine`.
 *
 * The app renders `report.type`, `report.reportId`, `report.status`,
 * `report.plate`, `report.createdAt`, `report.updatedAt`, `report.reviewerNote`
 * and `report.evidence[]` from either a report or a complaint — so both are
 * projected into this one shape here rather than in the client.
 *
 * Evidence `id` is the URL, not the row id: the app keys its image cache by
 * it, and two rows pointing at the same uploaded file should not render twice.
 */
function serializeTrackedItem(args: {
  id: string;
  reference: string;
  type: string;
  status: string;
  plate: string | null;
  description: string | null;
  city: string | null;
  zone: string | null;
  reviewerNote: string | null;
  createdAt: Date;
  updatedAt: Date;
  media: { url: string; mimeType: string | null; type: string }[];
}) {
  return {
    id: args.id,
    reportId: args.reference,
    type: args.type,
    status: args.status,
    plate: args.plate ?? undefined,
    description: args.description ?? undefined,
    city: args.city ?? undefined,
    zone: args.zone ?? undefined,
    reviewerNote: args.reviewerNote ?? undefined,
    evidence: args.media.map((item) => ({
      id: item.url,
      url: item.url,
      type: mediaTypeFor(item),
    })),
    createdAt: args.createdAt.toISOString(),
    updatedAt: args.updatedAt.toISOString(),
  };
}

type ReportWithMedia = Report & { media: ReportMedia[] };

export function serializeReport(report: ReportWithMedia) {
  return serializeTrackedItem({
    id: report.id,
    reference: report.reportId,
    type: report.type,
    status: report.status,
    plate: report.displayPlate,
    description: report.description,
    city: report.city,
    zone: report.zone,
    reviewerNote: report.reviewerNote,
    createdAt: report.createdAt,
    updatedAt: report.updatedAt,
    media: report.media,
  });
}

type ComplaintWithMedia = Complaint & { media: ComplaintMedia[] };

export function serializeComplaint(complaint: ComplaintWithMedia) {
  return {
    ...serializeTrackedItem({
      id: complaint.id,
      reference: complaint.complaintId,
      type: COMPLAINT_REPORT_TYPE,
      status: complaint.status,
      plate: complaint.displayPlate,
      description: complaint.description,
      city: complaint.city,
      zone: complaint.zone,
      reviewerNote: complaint.reviewerNote,
      createdAt: complaint.createdAt,
      updatedAt: complaint.updatedAt,
      media: complaint.media,
    }),
    category: complaint.category,
    landmark: complaint.landmark ?? undefined,
    vehicleDetails: complaint.vehicleDetails ?? undefined,
  };
}

/**
 * Media kind for the evidence strip's icon.
 *
 * The stored `type` column wins, because it records which FIELD the file
 * arrived in: a registration document uploaded through `ownershipProof` is a
 * JPEG, and mime-sniffing alone would label it PHOTO. Sniffing is only the
 * fallback for rows written before the column existed or by an external writer.
 */
function mediaTypeFor(media: { type: string; url: string; mimeType: string | null }): string {
  if (media.type in MEDIA_TYPE) return media.type;

  if (media.mimeType?.startsWith('video/')) return MEDIA_TYPE.VIDEO;
  if (media.mimeType?.startsWith('audio/')) return MEDIA_TYPE.VOICE;
  if (media.mimeType === 'application/pdf' || /document|ownership/i.test(media.url)) {
    return MEDIA_TYPE.DOCUMENT;
  }
  return MEDIA_TYPE.PHOTO;
}

/** The acknowledgement returned by every submission endpoint. */
export function serializeSubmissionAck(args: {
  reference: string;
  type: string;
  status: string;
  plate?: string | null;
  submittedAt: Date;
  watchlistFlagged?: boolean;
}) {
  return {
    reportId: args.reference,
    id: args.reference,
    type: args.type,
    status: args.status,
    plate: args.plate ?? undefined,
    submittedAt: args.submittedAt.toISOString(),
    ...(args.watchlistFlagged ? { watchlistFlagged: true } : {}),
  };
}

export const DEFAULT_WORKFLOW_STATUS = WORKFLOW_STATUS.SUBMITTED;