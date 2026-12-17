/**
 * Pakistani vehicle plate validation (FR-10, FR-12, FR-13).
 *
 * Pakistani plates follow one of these shapes:
 *   - ABC-1234   3 letters + 4 digits          (Karachi, Lahore, Islamabad...)
 *   - AB-1234    2 letters + 4 digits          (older Sindh / small series)
 *   - 1234-ABC   4 digits + 3 letters          (Islamabad numeric-lead style)
 *   - ABC-123    3 letters + 3 digits          (govt / official fleet)
 *   - ST-1234    2 letters + 4 digits          (Gilgit-Baltistan style)
 *
 * The API is the single source of truth for plate shape. UI validation runs
 * BEFORE any network call so the citizen gets instant feedback and we never
 * waste a status-check request on a malformed plate.
 */

/** Province / issuing-authority codes seen at the front of a plate. */
export const PLATE_PREFIXES = [
  'LHR', 'LHE', 'KHI', 'ISB', 'RWP', 'FSD', 'MUL', 'PSH', 'QTM', 'GRW',
  'BHV', 'ABT', 'SUI', 'GIL', 'BAH', 'CJL', 'HYD', 'SUK', 'SHN', 'ORL',
  'GJR', 'AAW', 'BGM', 'DFT', 'HRD', 'BWP', 'MUC', 'NWH', 'SWA',
];

/**
 * Accepts plates with or without hyphens and normalises to `ABC-1234`.
 * Returns `null` when the input is not a recognisable Pakistani plate.
 */
export function normalizePlate(raw) {
  if (typeof raw !== 'string') return null;

  // Uppercase and strip every separator/space.
  const compact = raw.toUpperCase().replace(/[\s\-_.]/g, '');

  // Reject anything that is not [A-Z0-9] at this point.
  if (!/^[A-Z0-9]+$/.test(compact)) return null;
  if (compact.length < 5 || compact.length > 8) return null;

  // OCR / typing confusions (O→0, I→1) are corrected ONLY inside the numeric
  // group. Applying them to the whole string turned `ISB-1234` into
  // `1SB-1234` and `KHI-789` into `KH1-789`, rejecting real city codes.
  const toDigits = (group) => group.replace(/O/g, '0').replace(/I/g, '1');

  // Shape 1: letters then digits  (ABC1234 / AB1234 / ABC123)
  const lead = compact.match(/^([A-Z]{2,3})([0-9OI]{3,4})$/);
  if (lead && /\d/.test(lead[2])) return `${lead[1]}-${toDigits(lead[2])}`;

  // Shape 2: digits then letters  (1234ABC)
  const trail = compact.match(/^([0-9OI]{3,4})([A-Z]{2,3})$/);
  if (trail && /\d/.test(trail[1])) return `${trail[2]}-${toDigits(trail[1])}`;

  // Shape 3: interleaved, e.g. AB1-CD 234 — fall back to a single group.
  return null;
}

/** Human-facing validation message, or `null` when the plate is valid. */
export function validatePlate(raw) {
  const value = (raw ?? '').toString().trim();
  if (!value) return 'Plate number is required.';
  if (value.length < 5) return 'Plate number is too short.';
  if (!normalizePlate(value)) {
    return 'Enter a valid Pakistani plate, for example LHR-1234 or KHI-789.';
  }
  return null;
}

/** `true` when the plate parses. */
export function isValidPlate(raw) {
  return validatePlate(raw) === null;
}

/** Split a normalised plate into the display groups used on badges. */
export function splitPlate(plate) {
  if (typeof plate !== 'string') return { prefix: '', number: '' };
  const [prefix, number] = plate.split('-');
  return { prefix: prefix ?? '', number: number ?? '' };
}
