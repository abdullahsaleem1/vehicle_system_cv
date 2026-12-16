import { USE_MOCK_DATA } from '../config';

export const ROLES = { SUPER: 'super_admin', ZONE: 'zone_admin', OFFICER: 'officer' };
export const ROLE_LABEL = { super_admin: 'Super Admin', zone_admin: 'Zone Admin', officer: 'Field Officer' };
export const ROLE_BASE = { super_admin: '/super-admin', zone_admin: '/zone-admin', officer: '/officer' };

// FR-17: body types and colours the attribute CNN reports
export const VEHICLE_TYPES = ['Sedan', 'SUV', 'Motorcycle', 'Truck', 'Van', 'Bus'];
export const VEHICLE_COLORS = [
  { name: 'White', hex: '#F8FAFC' }, { name: 'Black', hex: '#1E293B' }, { name: 'Silver', hex: '#b8bec9' },
  { name: 'Grey', hex: '#6b7280' }, { name: 'Red', hex: '#e5484d' }, { name: 'Blue', hex: '#3b82f6' },
  { name: 'Green', hex: '#22a06b' }, { name: 'Yellow', hex: '#f5c542' },
];
export const colorHex = (name) => VEHICLE_COLORS.find((c) => c.name === name)?.hex || '#888';

export const ALERT_TYPES = {
  watchlist: 'Watchlist Hit', clone: 'Clone Plate', speed: 'Speed Anomaly', anomaly: 'Anomaly', stolen: 'Stolen Plate Report', report: 'Citizen Report',
};
// FR-04: colour coded severity (Red / Amber / Blue). Light-theme tones: text colour, tinted background, border.
export const SEVERITY = {
  high: { label: 'High', color: '#B91C1C', bg: '#FEF2F2', border: '#FECACA', solid: '#DC2626' },
  medium: { label: 'Medium', color: '#B45309', bg: '#FFFBEB', border: '#FDE68A', solid: '#D97706' },
  low: { label: 'Low', color: '#1D4ED8', bg: '#EFF6FF', border: '#BFDBFE', solid: '#2563EB' },
};
export const ALERT_STATUS_STYLE = {
  New: { color: '#B91C1C', bg: '#FEF2F2', border: '#FECACA', solid: '#DC2626' },
  Acknowledged: { color: '#1D4ED8', bg: '#EFF6FF', border: '#BFDBFE', solid: '#2563EB' },
  Escalated: { color: '#B45309', bg: '#FFFBEB', border: '#FDE68A', solid: '#D97706' },
  Closed: { color: '#475569', bg: '#F1F5F9', border: '#E2E8F0', solid: '#94A3B8' },
};

export const CASE_STATUSES = ['Open', 'In Progress', 'Under Review', 'Closed'];
export const CASE_STATUS_STYLE = {
  Open: { color: '#B45309', bg: '#FFFBEB', border: '#FDE68A', solid: '#D97706' },
  'Re-opened': { color: '#B91C1C', bg: '#FEF2F2', border: '#FECACA', solid: '#DC2626' },
  'In Progress': { color: '#1D4ED8', bg: '#EFF6FF', border: '#BFDBFE', solid: '#2563EB' },
  'Under Review': { color: '#6D28D9', bg: '#F5F3FF', border: '#DDD6FE', solid: '#7C3AED' },
  Closed: { color: '#15803D', bg: '#F0FDF4', border: '#BBF7D0', solid: '#16A34A' },
};
// API mode: the four case types the backend stores (see services/backend.js CASE_TYPE)
export const CASE_TYPES = USE_MOCK_DATA
  ? ['Stolen vehicle', 'Suspicious activity', 'Clone plate', 'Traffic violation', 'Citizen report', 'Other']
  : ['Stolen vehicle', 'Clone plate', 'Traffic violation', 'Other'];
export const PRIORITIES = ['Low', 'Medium', 'High', 'Critical'];
export const PRIORITY_STYLE = {
  Low: { color: '#475569', bg: '#F1F5F9', border: '#E2E8F0', solid: '#94A3B8' },
  Medium: { color: '#1D4ED8', bg: '#EFF6FF', border: '#BFDBFE', solid: '#2563EB' },
  High: { color: '#B45309', bg: '#FFFBEB', border: '#FDE68A', solid: '#D97706' },
  Critical: { color: '#B91C1C', bg: '#FEF2F2', border: '#FECACA', solid: '#DC2626' },
};
export const PRIORITY_COLOR = Object.fromEntries(Object.entries(PRIORITY_STYLE).map(([k, v]) => [k, v.solid]));
export const CAMERA_STATUS_STYLE = {
  online: { label: 'Online', color: '#15803D', bg: '#F0FDF4', border: '#BBF7D0', solid: '#16A34A' },
  degraded: { label: 'Degraded', color: '#B45309', bg: '#FFFBEB', border: '#FDE68A', solid: '#D97706' },
  offline: { label: 'Offline', color: '#B91C1C', bg: '#FEF2F2', border: '#FECACA', solid: '#DC2626' },
};

export const WATCH_REASONS = USE_MOCK_DATA ? ['Stolen', 'Wanted', 'Suspect'] : ['Stolen', 'Wanted', 'Suspect', 'Lost plate'];
export const REPORT_KINDS = { suspicious: 'Suspicious Vehicle', lost_stolen: 'Lost / Stolen Plate', complaint: 'Traffic Complaint' };
export const REPORT_STATUSES = ['New', 'Under Review', 'Linked to Case', 'Resolved', 'Rejected'];
export const COMPLAINT_CATEGORIES = ['Reckless driving', 'Illegal parking', 'Signal violation', 'Road hazard'];

export const ALLOWED_EVIDENCE = {
  'image/jpeg': 'JPEG', 'image/png': 'PNG', 'video/mp4': 'MP4', 'audio/mpeg': 'MP3', 'application/pdf': 'PDF',
};

// Modules that can be switched per role in Privacy & Compliance (FR-07 role-permission matrix)
export const MODULES = [
  { key: 'dashboard', label: 'Dashboard' },
  { key: 'live-monitor', label: 'Live Monitor' },
  { key: 'alerts', label: 'Alerts' },
  { key: 'cases', label: 'Cases' },
  { key: 'reports', label: 'Citizen Reports' },
  { key: 'watchlist', label: 'Watchlist' },
  { key: 'vehicle-tracking', label: 'Vehicle Tracking' },
  { key: 'zones', label: 'Zones & Devices' },
  { key: 'audit-logs', label: 'Audit Logs' },
  { key: 'privacy', label: 'Privacy & Compliance' },
  { key: 'users', label: 'User Management' },
  { key: 'help', label: 'Help & Guide' },
];
const all = (v) => Object.fromEntries(MODULES.map((m) => [m.key, v]));
export const DEFAULT_PERMISSIONS = {
  super_admin: all(true),
  zone_admin: { ...all(false), dashboard: true, 'live-monitor': true, alerts: true, cases: true, reports: true, watchlist: true, 'vehicle-tracking': true, 'audit-logs': true, help: true },
  officer: { ...all(false), dashboard: true, cases: true, help: true },
};
// these can never be switched off for the super admin (prevents lock-out)
export const LOCKED_SUPER = ['dashboard', 'zones', 'privacy', 'users', 'audit-logs', 'help'];
export const REPORT_STATUS_STYLE = {
  New: { color: '#B91C1C', bg: '#FEF2F2', border: '#FECACA', solid: '#DC2626' },
  'Under Review': { color: '#1D4ED8', bg: '#EFF6FF', border: '#BFDBFE', solid: '#2563EB' },
  'Linked to Case': { color: '#6D28D9', bg: '#F5F3FF', border: '#DDD6FE', solid: '#7C3AED' },
  Resolved: { color: '#15803D', bg: '#F0FDF4', border: '#BBF7D0', solid: '#16A34A' },
  Rejected: { color: '#475569', bg: '#F1F5F9', border: '#E2E8F0', solid: '#94A3B8' },
};
