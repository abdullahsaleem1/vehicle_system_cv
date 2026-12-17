/**
 * Body validation helpers.
 *
 * zod schemas validate the JSON bodies. Multipart bodies are validated field by
 * field instead, because multer gives strings and empty strings for every
 * field the client omitted (`appendIfPresent` skips empty values, so "absent"
 * and "empty" are indistinguishable on the wire). `optionalText` is what keeps
 * an untouched optional field from failing a `.min(1)` rule.
 */

import type { Request } from 'express';
import { z } from 'zod';

import { ApiError } from '../lib/http.js';

/**
 * Read a multipart field as an optional trimmed string.
 * Returns undefined for absent values, '' and the literal 'undefined'.
 */
export function optionalText(req: Request, field: string): string | undefined {
  const raw = req.body?.[field];
  if (typeof raw !== 'string') return undefined;
  const trimmed = raw.trim();
  if (!trimmed || trimmed === 'undefined' || trimmed === 'null') return undefined;
  return trimmed;
}

/**
 * Multipart booleans arrive as the strings 'true'/'false'. Only an explicit
 * 'true' is true — a checkbox that was never submitted must not default to on.
 */
export function optionalBoolean(req: Request, field: string, fallback = false): boolean {
  const raw = optionalText(req, field);
  if (raw === undefined) return fallback;
  return raw.toLowerCase() === 'true';
}

/**
 * Coordinates are optional throughout: the app treats location as enrichment,
 * never a submission blocker, so a refusal is a normal outcome rather than a
 * 400. Out-of-range values are treated as absent for the same reason.
 */
export function optionalCoordinate(req: Request, field: string): number | undefined {
  const raw = optionalText(req, field);
  if (raw === undefined) return undefined;
  const value = Number(raw);
  return Number.isFinite(value) ? value : undefined;
}

export function optionalLatitude(req: Request, field: string): number | undefined {
  const value = optionalCoordinate(req, field);
  if (value === undefined) return undefined;
  if (value < -90 || value > 90) return undefined;
  return value;
}

export function optionalLongitude(req: Request, field: string): number | undefined {
  const value = optionalCoordinate(req, field);
  if (value === undefined) return undefined;
  if (value < -180 || value > 180) return undefined;
  return value;
}

/** Year of manufacture, bounded to something a vehicle plausibly is. */
export function optionalYear(req: Request, field: string): number | undefined {
  const raw = optionalText(req, field);
  if (raw === undefined) return undefined;
  const year = Number(raw);
  if (!Number.isInteger(year) || year < 1900 || year > new Date().getFullYear() + 1) {
    throw ApiError.badRequest('Enter a valid year of manufacture.', [
      { field, message: 'Enter a valid year, for example 2022.' },
    ]);
  }
  return year;
}

export function requireText(req: Request, field: string, label: string): string {
  const value = optionalText(req, field);
  if (!value) {
    throw ApiError.badRequest(`${label} is required.`, [
      { field, message: `${label} is required.` },
    ]);
  }
  return value;
}

/**
 * Descriptions have a server-enforced minimum even though the app also checks
 * it. The client check exists for fast feedback; this one is the control, and
 * it is the reason a request crafted outside the app cannot file a report with
 * the word "stolen" as its description.
 */
export function requireDescription(req: Request, field: string, min: number): string {
  const value = requireText(req, field, 'Description');
  if (value.length < min) {
    throw ApiError.badRequest(`Description must be at least ${min} characters.`, [
      { field, message: `Description must be at least ${min} characters.` },
    ]);
  }
  if (value.length > 2000) {
    throw ApiError.badRequest('Description must be 2000 characters or fewer.', [
      { field, message: 'Description must be 2000 characters or fewer.' },
    ]);
  }
  return value;
}

export function requireOneOf<T extends readonly string[]>(
  req: Request,
  field: string,
  allowed: T,
  label: string,
): T[number] {
  const value = requireText(req, field, label);
  if (!allowed.includes(value)) {
    throw ApiError.badRequest(`${label} is not a recognised option.`, [
      { field, message: `${label} is not a recognised option.` },
    ]);
  }
  return value as T[number];
}

/** Validate a JSON body, converting a Zod failure into the standard envelope. */
export function parseBody<S extends z.ZodType>(schema: S, body: unknown): z.infer<S> {
  return schema.parse(body);
}

export const CNIC_RE = /^\d{5}-\d{7}-\d$/;
export const PHONE_RE = /^03\d{9}$/;
export const OTP_RE = /^\d{6}$/;

/** The client's own rules, repeated so the server is not dependent on it. */
export const cnicSchema = z
  .string()
  .regex(CNIC_RE, 'Enter a valid 13-digit CNIC, for example 42101-1234567-9.');

export const phoneSchema = z
  .string()
  .regex(PHONE_RE, 'Enter an 11-digit mobile number, for example 03001234567.');

export const otpSchema = z
  .string()
  .regex(OTP_RE, 'The code must be exactly 6 digits.');