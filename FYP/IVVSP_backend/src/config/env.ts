/**
 * Typed environment access.
 *
 * Every variable is read and validated ONCE at import time rather than being
 * `process.env.X` scattered across the codebase. A missing or malformed value
 * therefore fails at boot with a named error, instead of failing at 3am on the
 * first request that happens to touch it.
 */

import path from 'node:path';
import { fileURLToPath } from 'node:url';
import dotenv from 'dotenv';

const here = path.dirname(fileURLToPath(import.meta.url));
// src/config -> src -> repo root
export const ROOT_DIR = path.resolve(here, '..', '..');

dotenv.config({ path: path.join(ROOT_DIR, '.env') });

function required(name: string, fallback?: string): string {
  const value = process.env[name] ?? fallback;
  if (value === undefined || value === '') {
    throw new Error(
      `Missing required environment variable ${name}. Copy .env.example to .env and fill it in.`,
    );
  }
  return value;
}

function integer(name: string, fallback: number): number {
  const raw = process.env[name];
  if (raw === undefined || raw === '') return fallback;
  const parsed = Number.parseInt(raw, 10);
  if (!Number.isFinite(parsed)) {
    throw new Error(`Environment variable ${name} must be a whole number, got "${raw}".`);
  }
  return parsed;
}

/**
 * In development an obvious placeholder secret is tolerated but warned about;
 * in production it is fatal. A silently-shipped default signing key would let
 * anyone mint valid access tokens.
 */
function secret(name: string): string {
  const value = required(name);
  const isPlaceholder = /change-me/i.test(value);
  if (isPlaceholder) {
    if (process.env.NODE_ENV === 'production') {
      throw new Error(`${name} still has its placeholder value. Refusing to start in production.`);
    }
    console.warn(
      `[env] WARNING: ${name} is using the placeholder secret from .env.example. ` +
        'This is fine for local development and unsafe anywhere else.',
    );
  }
  if (value.length < 16) {
    throw new Error(`${name} must be at least 16 characters.`);
  }
  return value;
}

export const env = {
  nodeEnv: process.env.NODE_ENV ?? 'development',
  isProduction: process.env.NODE_ENV === 'production',
  port: integer('PORT', 5000),
  corsOrigin: process.env.CORS_ORIGIN ?? '*',

  databaseUrl: required('DATABASE_URL', 'file:./dev.db'),

  jwt: {
    accessSecret: secret('JWT_ACCESS_SECRET'),
    refreshSecret: secret('JWT_REFRESH_SECRET'),
    accessTtl: process.env.JWT_ACCESS_TTL ?? '15m',
    refreshTtl: process.env.JWT_REFRESH_TTL ?? '30d',
  },

  otp: {
    ttlSeconds: integer('OTP_TTL_SECONDS', 300),
    maxAttempts: integer('OTP_MAX_ATTEMPTS', 5),
  },

  /**
   * WhatsApp Cloud API (Meta) for registration phone verification.
   *
   * `enabled` is true only when the access token and phone number id are both
   * set. Outside production a disabled sender is tolerated: the code is
   * returned as `devOtp` instead of sent. In production a disabled sender makes
   * `send-code` answer 503 rather than silently returning a code.
   */
  whatsapp: {
    enabled: Boolean(process.env.WHATSAPP_ACCESS_TOKEN && process.env.WHATSAPP_PHONE_NUMBER_ID),
    accessToken: process.env.WHATSAPP_ACCESS_TOKEN ?? '',
    phoneNumberId: process.env.WHATSAPP_PHONE_NUMBER_ID ?? '',
    apiVersion: process.env.WHATSAPP_API_VERSION || 'v24.0',
    templateName: process.env.WHATSAPP_OTP_TEMPLATE_NAME || 'ivvsp_verification_code',
    templateLanguage: process.env.WHATSAPP_OTP_TEMPLATE_LANG || 'en_US',
    /** Country calling code used to turn 03XXXXXXXXX into E.164 (92 = Pakistan). */
    countryCode: process.env.WHATSAPP_COUNTRY_CODE || '92',
    requestTimeoutMs: integer('WHATSAPP_TIMEOUT_MS', 10_000),
  },

  phoneVerification: {
    /** HMAC key for code hashes. Falls back to a key derived from the JWT secret. */
    pepper: process.env.OTP_PEPPER ?? '',
    ttlSeconds: integer('OTP_TTL_SECONDS', 300),
    maxAttempts: integer('OTP_MAX_ATTEMPTS', 5),
    resendCooldownSeconds: integer('OTP_RESEND_COOLDOWN_SECONDS', 60),
    maxSendsPerPhonePerHour: integer('OTP_MAX_SENDS_PER_PHONE_PER_HOUR', 5),
    maxSendsPerIpPerHour: integer('OTP_MAX_SENDS_PER_IP_PER_HOUR', 20),
    /** How long the registration token from verify-code stays usable. */
    registrationTokenTtlSeconds: integer('PHONE_VERIFICATION_TOKEN_TTL_SECONDS', 900),
    /**
     * When true, POST /auth/register rejects a request without a valid
     * `phoneVerificationToken`. Off by default so the current app keeps working
     * until its register screen sends the token.
     */
    requiredForRegistration: process.env.REQUIRE_PHONE_VERIFICATION === 'true',
  },

  bcryptRounds: integer('BCRYPT_ROUNDS', 10),

  uploads: {
    dir: path.resolve(ROOT_DIR, process.env.UPLOAD_DIR ?? 'uploads'),
    /**
     * Multer's `fileSize` limit is global, not per-field, so this must be at
     * least as large as the biggest single file the app will send — a 40 MB
     * video (`UPLOAD_LIMITS.video` in `IVVSP/constants/config.js`). Setting it
     * lower would reject uploads the app considered valid, turning a passing
     * client-side check into a server-side failure on a metered connection.
     * The finer per-kind budgets stay enforced in the app, which knows which
     * field each asset is going into; this is only the outer ceiling.
     */
    maxFileSizeBytes: integer('MAX_FILE_SIZE_BYTES', 40 * 1024 * 1024),
    // Public base path served as static files. Kept in sync with `assetUrl()`
    // in the mobile app, which strips `/api` off the API base URL and appends
    // this path.
    publicPath: '/uploads',
  },

  /** The OTP is echoed back in the response only outside production. */
  exposeDevOtp: process.env.NODE_ENV !== 'production',
} as const;

export type Env = typeof env;