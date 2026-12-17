/**
 * Enum values, in one place.
 *
 * SQLite has no native enums, so these are plain string constants rather than
 * Prisma enums. Every status the app can receive is listed here because the app
 * switches on them: `VEHICLE_STATUS_META[status]` in
 * `IVVSP/constants/colors.js` falls back to "Unregistered" for an unknown value,
 * which silently mislabels a STOLEN plate if the server invents a new string.
 */

export const REPORT_TYPE = {
  SUSPICIOUS_ACTIVITY: 'SUSPICIOUS_ACTIVITY',
  LOST_STOLEN_PLATE: 'LOST_STOLEN_PLATE',
} as const;
export type ReportType = (typeof REPORT_TYPE)[keyof typeof REPORT_TYPE];

/** Traffic complaints are surfaced in the same list with this synthetic type. */
export const COMPLAINT_REPORT_TYPE = 'TRAFFIC_COMPLAINT';

export const WORKFLOW_STATUS = {
  SUBMITTED: 'SUBMITTED',
  UNDER_REVIEW: 'UNDER_REVIEW',
  RESOLVED: 'RESOLVED',
  REJECTED: 'REJECTED',
} as const;
export type WorkflowStatus = (typeof WORKFLOW_STATUS)[keyof typeof WORKFLOW_STATUS];

export const VEHICLE_STATUS = {
  REGISTERED: 'REGISTERED',
  UNREGISTERED: 'UNREGISTERED',
  STOLEN: 'STOLEN',
} as const;
export type VehicleStatus = (typeof VEHICLE_STATUS)[keyof typeof VEHICLE_STATUS];

export const SEVERITY = {
  LOW: 'LOW',
  MEDIUM: 'MEDIUM',
  HIGH: 'HIGH',
  CRITICAL: 'CRITICAL',
} as const;
export type Severity = (typeof SEVERITY)[keyof typeof SEVERITY];

export const COMPLAINT_CATEGORY = {
  RECKLESS_DRIVING: 'RECKLESS_DRIVING',
  ILLEGAL_PARKING: 'ILLEGAL_PARKING',
  SIGNAL_VIOLATION: 'SIGNAL_VIOLATION',
  ROAD_HAZARD: 'ROAD_HAZARD',
} as const;
export type ComplaintCategory = (typeof COMPLAINT_CATEGORY)[keyof typeof COMPLAINT_CATEGORY];

export const MEDIA_TYPE = {
  PHOTO: 'PHOTO',
  VIDEO: 'VIDEO',
  DOCUMENT: 'DOCUMENT',
  VOICE: 'VOICE',
} as const;
export type MediaType = (typeof MEDIA_TYPE)[keyof typeof MEDIA_TYPE];

/** FR-12 — why the citizen is reporting the vehicle. */
export const REPORT_REASON = {
  BELIEVED_STOLEN: 'BELIEVED_STOLEN',
  DANGEROUS_DRIVING: 'DANGEROUS_DRIVING',
  SUSPECTED_FRAUD: 'SUSPECTED_FRAUD',
  OVERLOADED: 'OVERLOADED',
  OTHER: 'OTHER',
} as const;

/** FR-12 — what the citizen observed the vehicle doing. */
export const OBSERVATION = {
  MOVING: 'MOVING',
  PARKED: 'PARKED',
  ABANDONED: 'ABANDONED',
  FLEEING: 'FLEEING',
} as const;

/** FR-13 — what happened to the plate. Decides whether a police case is opened. */
export const INCIDENT = {
  PLATE_REMOVED: 'PLATE_REMOVED',
  VEHICLE_STOLEN: 'VEHICLE_STOLEN',
  PLATE_MISPLACED: 'PLATE_MISPLACED',
  PLATE_DAMAGED: 'PLATE_DAMAGED',
} as const;

export const MONITORING_STATUS = {
  ACTIVE: 'ACTIVE',
  PAUSED: 'PAUSED',
} as const;

export const INCIDENT_TREND = {
  RISING: 'RISING',
  STABLE: 'STABLE',
  FALLING: 'FALLING',
} as const;

export function isOneOf<T extends Record<string, string>>(
  source: T,
  value: unknown,
): value is T[keyof T] {
  return typeof value === 'string' && Object.values(source).includes(value as T[keyof T]);
}