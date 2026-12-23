/**
 * Field-level validation for the citizen identity fields (FR-01).
 * Every validator returns a human-readable message, or `null` when valid,
 * so screens can render errors inline without extra mapping code.
 */

import { t } from '../i18n';

const EMAIL_RE = /^[^\s@]+@[^\s@]+\.[^\s@]{2,}$/;

/** CNIC is 13 digits: 5 - 7 - 1 (the trailing digit is a check character). */
export const CNIC_RE = /^\d{5}-\d{7}-\d{1}$/;

/** Mobile numbers are 11 digits starting 03 (all Pakistani operators). */
export const PHONE_RE = /^03\d{9}$/;

/** 6-digit OTP challenge entry. */
export const OTP_RE = /^\d{6}$/;

/** Strip formatting characters the citizen may paste in. */
export function stripSeparators(value) {
  return (value ?? '').toString().replace(/[\s\-()]/g, '');
}

/** Normalise a CNIC to `XXXXX-XXXXXXX-X`. Returns `null` if unparseable. */
export function normalizeCnic(raw) {
  const digits = stripSeparators(raw).replace(/\D/g, '');
  if (digits.length !== 13) return null;
  return `${digits.slice(0, 5)}-${digits.slice(5, 12)}-${digits.slice(12)}`;
}

export function validateCnic(raw) {
  const value = (raw ?? '').toString().trim();
  if (!value) return 'CNIC is required.';
  const normalized = normalizeCnic(value);
  if (!normalized) return 'Enter a valid 13-digit CNIC, for example 42101-1234567-9.';
  if (!CNIC_RE.test(normalized)) return 'Enter a valid 13-digit CNIC.';
  return null;
}

/**
 * Normalise a mobile number to `03XXXXXXXXX`.
 * Accepts `0300…`, `+92300…`, `92300…`, `300…`.
 */
export function normalizePhone(raw) {
  let digits = stripSeparators(raw).replace(/\D/g, '');
  if (digits.startsWith('0092')) digits = digits.slice(4);
  else if (digits.startsWith('92') && digits.length === 12) digits = digits.slice(2);
  if (digits.startsWith('0')) digits = digits.slice(1);
  // What remains is the 10-digit subscriber part, which must start with 3
  // (e.g. 3424508645). Prefix a single 0 to get 03XXXXXXXXX.
  if (!/^3\d{9}$/.test(digits)) return null;
  return `0${digits}`;
}

export function validatePhone(raw) {
  const value = (raw ?? '').toString().trim();
  if (!value) return 'Phone number is required.';
  const normalized = normalizePhone(value);
  if (!normalized) return 'Enter a valid 11-digit mobile number, for example 03001234567.';
  if (!PHONE_RE.test(normalized)) return 'Enter a valid 11-digit mobile number starting with 03.';
  return null;
}

export function validateEmail(raw) {
  const value = (raw ?? '').toString().trim();
  if (!value) return 'Email is required.';
  if (!EMAIL_RE.test(value)) return 'Enter a valid email address.';
  return null;
}

export function validateFullName(raw) {
  const value = (raw ?? '').toString().trim();
  if (!value) return 'Full name is required.';
  if (value.length < 3) return 'Full name must be at least 3 characters.';
  if (!/\s/.test(value)) return 'Enter your full name as it appears on your CNIC.';
  return null;
}

/**
 * Password policy for a citizen account handling police-verification data.
 * Length + character-class checks only; we deliberately avoid forcing symbol
 * rules that push citizens toward predictable substitutions.
 */
export function validatePassword(raw) {
  const value = (raw ?? '').toString();
  if (!value) return 'Password is required.';
  if (value.length < 8) return 'Password must be at least 8 characters.';
  if (!/[a-zA-Z]/.test(value)) return 'Password must contain at least one letter.';
  if (!/\d/.test(value)) return 'Password must contain at least one number.';
  return null;
}

/** Simple strength score 0..4 for the meter on the register screen. */
export function passwordStrength(raw) {
  const value = (raw ?? '').toString();
  if (!value) return 0;
  let score = 0;
  if (value.length >= 8) score += 1;
  if (value.length >= 12) score += 1;
  if (/[a-z]/.test(value) && /[A-Z]/.test(value)) score += 1;
  if (/\d/.test(value) && /[^A-Za-z0-9]/.test(value)) score += 1;
  return Math.min(score, 4);
}

export function validateOtp(raw) {
  const value = (raw ?? '').toString().replace(/\D/g, '');
  if (!value) return 'Enter the 6-digit code.';
  if (value.length !== 6) return 'The code must be exactly 6 digits.';
  return null;
}

/** Vehicle year for the FR-14 add-vehicle form. */
export function validateVehicleYear(raw) {
  const value = (raw ?? '').toString().trim();
  if (!value) return 'Year of manufacture is required.';
  const year = Number(value);
  const max = new Date().getFullYear() + 1;
  if (!Number.isInteger(year)) return 'Enter a valid year, for example 2022.';
  if (year < 1900) return 'Enter a valid year.';
  if (year > max) return t('Year cannot be later than {year}.', { year: max });
  return null;
}

/** Description length guard used across FR-12 / FR-13 / FR-15. */
export function validateDescription(raw, { required = true, min = 10, label = 'Description' } = {}) {
  const value = (raw ?? '').toString().trim();
  if (!value) return required ? t('{label} is required.', { label: t(label) }) : null;
  if (value.length < min) return t('{label} must be at least {count} characters.', { label: t(label), count: min });
  if (value.length > 2000) return t('{label} must be 2000 characters or fewer.', { label: t(label) });
  return null;
}

/** Run a map of `{ fieldName: value }` through validators, returning errors. */
export function validateFields(fields, validators) {
  const errors = {};
  for (const [name, validator] of Object.entries(validators)) {
    const message = validator(fields[name]);
    if (message) errors[name] = message;
  }
  return errors;
}
