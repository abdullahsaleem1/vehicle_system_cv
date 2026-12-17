/**
 * Public reference numbers.
 *
 *   reports    IVVSP-RPT-<YYYYMMDD>-<6 alphanumerics>
 *   complaints IVVSP-CMP-<YYYYMMDD>-<6 alphanumerics>
 *
 * These are quoted over the phone and written on FIRs, so they must be short
 * enough to read aloud and must not be sequential — a sequential counter would
 * tell a caller how many reports exist and let someone enumerate them.
 *
 * Uniqueness is enforced by the database (`@unique`) rather than by the
 * generator; `generateReference` is retried on collision by the caller.
 */

// Crockford base32: no I, L, O, U, so a reference read aloud or copied off a
// screen cannot be mistyped into an invalid character.
const ALPHABET = '0123456789ABCDEFGHJKMNPQRSTVWXYZ';

export function randomSuffix(length = 6): string {
  const bytes = new Uint8Array(length);
  globalThis.crypto.getRandomValues(bytes);
  let out = '';
  for (let i = 0; i < length; i += 1) {
    // `% alphabet.length` is enough here: the bias is <1/256 and these are
    // reference numbers, not secrets.
    out += ALPHABET[bytes[i] % ALPHABET.length];
  }
  return out;
}

export function generateReference(prefix: 'RPT' | 'CMP', date = new Date()): string {
  const stamp = date.toISOString().slice(0, 10).replace(/-/g, '');
  return `IVVSP-${prefix}-${stamp}-${randomSuffix(6)}`;
}

/** Generate until one is not already taken, capped to bound the retry loop. */
export async function generateUniqueReference(
  prefix: 'RPT' | 'CMP',
  exists: (candidate: string) => Promise<boolean>,
  attempts = 5,
): Promise<string> {
  for (let i = 0; i < attempts; i += 1) {
    const candidate = generateReference(prefix);
    if (!(await exists(candidate))) return candidate;
  }
  throw new Error(
    `Could not generate a unique ${prefix} reference after ${attempts} attempts.`,
  );
}