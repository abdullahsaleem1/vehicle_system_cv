/**
 * Pakistani number plate normalisation.
 *
 * The canonical lookup key is the plate with every separator removed:
 *   "lhr 1234" -> "LHR1234"  (stored) / "LHR-1234"  (displayed)
 *
 * Doing this server-side rather than trusting the client matters: the same plate
 * typed as "LHR-1234", "LHR 1234" and "lhr1234" must resolve to one watchlist
 * row, or a stolen vehicle is one typo away from being invisible.
 *
 * The mobile app already normalises with the same rules before it sends
 * anything (`IVVSP/utils/plate.js`), so this is a guard, not a transformation
 * the app depends on.
 */

import { ApiError } from './http.js';

const COMPACT_RE = /^[A-Z0-9]{5,8}$/;

/** Shapes accepted, mirroring the four Pakistani plate formats. */
const SHAPES: { re: RegExp; format: (m: RegExpMatchArray) => string }[] = [
  { re: /^([A-Z]{2,3})(\d{3,4})$/, format: (m) => `${m[1]}-${m[2]}` }, // ABC1234 / AB1234
  { re: /^(\d{3,4})([A-Z]{2,3})$/, format: (m) => `${m[2]}-${m[1]}` }, // 1234ABC
];

/** Extract the letters and digits, e.g. "Number plate: lhr-1234" -> "LHR1234". */
export function compactPlate(raw: unknown): string | null {
  if (typeof raw !== 'string') return null;
  const compact = raw.toUpperCase().replace(/[^A-Z0-9]/g, '');
  if (!COMPACT_RE.test(compact)) return null;
  if (!/[A-Z]/.test(compact) || !/[0-9]/.test(compact)) return null;
  return compact;
}

/** `LHR1234` -> `LHR-1234`. Returns null when the shape is unrecognisable. */
export function displayPlate(compact: string): string | null {
  for (const shape of SHAPES) {
    const match = compact.match(shape.re);
    if (match) return shape.format(match);
  }
  return null;
}

/** Lookup key + display form, or a 400 explaining why the plate is unusable. */
export function parsePlate(raw: unknown): { compact: string; display: string } {
  const compact = compactPlate(raw);
  if (!compact) {
    throw ApiError.badRequest(
      'Enter a valid Pakistani number plate, for example LHR-1234 or KHI-789.',
      [{ field: 'plate', message: 'Invalid number plate.' }],
    );
  }
  const display = displayPlate(compact);
  if (!display) {
    throw ApiError.badRequest(
      'Enter a valid Pakistani number plate, for example LHR-1234 or KHI-789.',
      [{ field: 'plate', message: 'Unrecognised plate format.' }],
    );
  }
  return { compact, display };
}

/** Non-throwing variant, for query parameters that may legitimately be absent. */
export function optionalPlate(raw: unknown): string | null {
  const compact = compactPlate(raw);
  return compact && displayPlate(compact) ? compact : null;
}