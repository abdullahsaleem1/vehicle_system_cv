import { dateLocale, isolate, t } from '../i18n';

/**
 * Presentation helpers.
 *
 * Everything here is pure so it can be unit-tested without a renderer and
 * reused by list rows, detail headers and confirmation screens alike.
 */

/**
 * Human-friendly timestamp: `2 Mar 2026, 4:15 PM`.
 * Returns `'—'` for missing or unparseable input rather than `Invalid Date`,
 * which is what a raw `new Date(undefined).toLocaleString()` would produce.
 */
export function formatDateTime(value) {
  const date = toDate(value);
  if (!date) return '—';
  return `${formatDate(date)}${t(', ')}${formatTime(date)}`;
}

/** Date only: `2 Mar 2026`. */
export function formatDate(value) {
  const date = toDate(value);
  if (!date) return '—';
  return date.toLocaleDateString(dateLocale(), {
    day: '2-digit',
    month: 'short',
    year: 'numeric',
  });
}

/** Time only: `4:15 PM`. */
export function formatTime(value) {
  const date = toDate(value);
  if (!date) return '—';
  return isolate(date.toLocaleTimeString(dateLocale(), { hour: 'numeric', minute: '2-digit' }));
}

/**
 * Relative phrasing for list rows: `just now`, `12m ago`, `3h ago`, `2d ago`.
 * Absolute dates beyond a week, where relative phrasing stops being useful.
 */
export function formatRelative(value) {
  const date = toDate(value);
  if (!date) return '—';

  const seconds = Math.floor((Date.now() - date.getTime()) / 1000);
  if (seconds < 0) return formatDate(date); // clock skew / future-dated record
  if (seconds < 60) return t('just now');

  const minutes = Math.floor(seconds / 60);
  if (minutes < 60) return t('{count}m ago', { count: minutes });

  const hours = Math.floor(minutes / 60);
  if (hours < 24) return t('{count}h ago', { count: hours });

  const days = Math.floor(hours / 24);
  if (days < 7) return t('{count}d ago', { count: days });

  return formatDate(date);
}

/** `03:24` for a recorded clip, or `1:02:11` past an hour. */
export function formatDuration(millis) {
  const total = Math.max(0, Math.floor((Number(millis) || 0) / 1000));
  const hours = Math.floor(total / 3600);
  const minutes = Math.floor((total % 3600) / 60);
  const seconds = total % 60;
  const pad = (n) => String(n).padStart(2, '0');
  return hours > 0
    ? `${hours}:${pad(minutes)}:${pad(seconds)}`
    : `${minutes}:${pad(seconds)}`;
}

/** File size for the media grid captions: `1.4 MB`. */
export function formatFileSize(bytes) {
  const value = Number(bytes);
  if (!Number.isFinite(value) || value <= 0) return null;
  if (value < 1024) return `${value} B`;
  if (value < 1024 * 1024) return `${(value / 1024).toFixed(0)} KB`;
  return `${(value / (1024 * 1024)).toFixed(1)} MB`;
}

/** Coordinates trimmed to ~5 decimal places (roughly 1 m) for display. */
export function formatCoordinates(latitude, longitude) {
  if (!Number.isFinite(latitude) || !Number.isFinite(longitude)) return null;
  return `${latitude.toFixed(5)}, ${longitude.toFixed(5)}`;
}

/** Mask a CNIC for display: `42101-*****-9`. */
export function maskCnic(cnic) {
  const digits = (cnic ?? '').toString().replace(/\D/g, '');
  if (digits.length !== 13) return cnic ?? '—';
  return `${digits.slice(0, 5)}-*****-${digits.slice(12)}`;
}

/** `+92 300 1234567` from `923001234567` or `03001234567`. */
export function formatPhone(phone) {
  const digits = (phone ?? '').toString().replace(/\D/g, '');
  const local = digits.startsWith('92') ? digits.slice(2) : digits;
  if (local.length !== 10) return phone ?? '—';
  return `+92 ${local.slice(0, 3)} ${local.slice(3)}`;
}

/** First name for the greeting, tolerating a missing/odd full name. */
export function firstName(fullName) {
  const parts = (fullName ?? '').toString().trim().split(/\s+/);
  return parts[0] || 'there';
}

/**
 * Title Case for enum values the API returns in SCREAMING_SNAKE_CASE
 * (`ROAD_HAZARD` -> `Road Hazard`). Values that already contain spaces are
 * returned untouched so hand-written labels are never mangled.
 */
export function humanizeEnum(value) {
  const raw = (value ?? '').toString();
  if (!raw) return '';
  if (/\s/.test(raw)) return raw;
  return t(raw
    .toLowerCase()
    .split('_')
    .filter(Boolean)
    .map((word) => word.charAt(0).toUpperCase() + word.slice(1))
    .join(' '));
}

function toDate(value) {
  if (!value) return null;
  const date = value instanceof Date ? value : new Date(value);
  return Number.isNaN(date.getTime()) ? null : date;
}
