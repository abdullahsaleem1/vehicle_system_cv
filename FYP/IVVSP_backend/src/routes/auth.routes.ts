/**
 * Authentication (FR-01, NFR-22).
 *
 * The contract that matters:
 *
 *   POST /auth/login       -> { challengeId, maskedDestination, devOtp? }
 *   POST /auth/verify-otp  -> { user, accessToken, refreshToken }
 *
 * A successful login deliberately does NOT return tokens. Tokens are minted
 * only by `verify-otp`, which is what makes the mandatory-2FA requirement real
 * rather than decorative: there is no code path where a password alone produces
 * a session.
 */

import { Router } from 'express';
import { z } from 'zod';

import { env } from '../config/env.js';
import { ApiError, asyncHandler, created, ok } from '../lib/http.js';
import { prisma } from '../lib/prisma.js';
import { serializeUser } from '../lib/serialize.js';
import {
  generateOtp,
  hashPassword,
  maskDestination,
  randomToken,
  safeEqual,
  sha256,
  signAccessToken,
  signRefreshToken,
  verifyPassword,
  verifyRefreshToken,
} from '../lib/crypto.js';
import { currentUserId, requireAuth } from '../middleware/auth.js';
import {
  cnicSchema,
  otpSchema,
  parseBody,
  phoneSchema,
} from '../middleware/validate.js';
import { redeemPhoneVerificationToken } from './phone-verification.routes.js';

export const authRouter = Router();

// ---------------------------------------------------------------------------
// Schemas
// ---------------------------------------------------------------------------

const registerSchema = z.object({
  fullName: z
    .string()
    .trim()
    .min(3, 'Full name must be at least 3 characters.')
    .refine((v) => /\s/.test(v), 'Enter your full name as it appears on your CNIC.'),
  email: z.string().trim().toLowerCase().email('Enter a valid email address.'),
  cnic: cnicSchema,
  phone: phoneSchema,
  password: z
    .string()
    .min(8, 'Password must be at least 8 characters.')
    .regex(/[a-zA-Z]/, 'Password must contain at least one letter.')
    .regex(/\d/, 'Password must contain at least one number.'),
  /** From POST /auth/verify-code. Required when REQUIRE_PHONE_VERIFICATION=true. */
  phoneVerificationToken: z.string().min(1).optional(),
});

const loginSchema = z.object({
  email: z.string().trim().toLowerCase().email('Enter a valid email address.'),
  password: z.string().min(1, 'Password is required.'),
});

const verifyOtpSchema = z.object({
  challengeId: z.string().min(1, 'Verification challenge is missing.'),
  otp: otpSchema,
});

const refreshSchema = z.object({
  refreshToken: z.string().min(1, 'Refresh token is required.'),
});

// ---------------------------------------------------------------------------
// Routes
// ---------------------------------------------------------------------------

/**
 * POST /auth/register
 *
 * Does NOT issue a session or send an OTP: the app shows a success panel and
 * sends the citizen to the sign-in screen, which is where 2FA begins. Register
 * and authenticate being separate also means a typo at registration cannot lock
 * a working session.
 */
authRouter.post(
  '/register',
  asyncHandler(async (req, res) => {
    const body = parseBody(registerSchema, req.body);

    const existing = await prisma.user.findFirst({
      where: { OR: [{ email: body.email }, { cnic: body.cnic }] },
      select: { email: true, cnic: true },
    });

    if (existing) {
      const field = existing.email === body.email ? 'email' : 'cnic';
      throw ApiError.conflict(
        'An account already exists with those details.',
        [
          {
            field,
            message:
              field === 'email'
                ? 'That email address is already registered.'
                : 'That CNIC is already registered.',
          },
        ],
      );
    }

    if (env.phoneVerification.requiredForRegistration && !body.phoneVerificationToken) {
      throw ApiError.badRequest('Verify your phone number on WhatsApp before registering.', [
        { field: 'phoneVerificationToken', message: 'Phone verification is required.' },
      ]);
    }

    const passwordHash = await hashPassword(body.password);

    // Token redemption and account creation commit together: a failed create
    // does not burn the token, and a token cannot be redeemed twice.
    const user = await prisma.$transaction(async (tx) => {
      if (body.phoneVerificationToken) {
        await redeemPhoneVerificationToken(tx, body.phoneVerificationToken, body.phone);
      }
      return tx.user.create({
        data: {
          fullName: body.fullName,
          email: body.email,
          cnic: body.cnic,
          phone: body.phone,
          passwordHash,
          phoneVerifiedAt: body.phoneVerificationToken ? new Date() : null,
        },
      });
    });

    created(res, {
      user: serializeUser(user),
      message: 'Account created. Sign in to continue.',
    });
  }),
);

/**
 * POST /auth/login
 *
 * Password check only — returns an OTP challenge, never tokens. The challenge
 * carries the user's PHONE number rather than the email they typed, because the
 * code is sent to the registered number; `maskedDestination` tells the citizen
 * which one without disclosing it.
 */
authRouter.post(
  '/login',
  asyncHandler(async (req, res) => {
    const body = parseBody(loginSchema, req.body);

    const user = await prisma.user.findUnique({ where: { email: body.email } });

    // One message for "no such account" and "wrong password", and a compare
    // against a dummy hash so a missing account is not detectably faster than a
    // wrong password. Distinguishing them would let an attacker enumerate
    // which citizens hold IVVSP accounts.
    const hash = user?.passwordHash ?? '$2a$10$invalidinvalidinvalidinvalidinvalidinvalidinvalidinvalidiu';
    const passwordMatches = await verifyPassword(body.password, hash);

    if (!user || !passwordMatches) {
      throw ApiError.unauthorized('Email or password is incorrect.');
    }

    const otp = generateOtp();

    const challenge = await prisma.otpChallenge.create({
      data: {
        userId: user.id,
        destination: maskDestination(user.phone),
        // Only the digest is persisted. A database dump therefore contains no
        // live sign-in code.
        codeHash: sha256(otp),
        maxAttempts: env.otp.maxAttempts,
        expiresAt: new Date(Date.now() + env.otp.ttlSeconds * 1000),
      },
    });

    // A real deployment hands `otp` to an SMS gateway at this point. Outside
    // production it is returned in the response instead, so the demo flow is
    // usable without an SMS provider. Production never includes it.
    ok(res, {
      challengeId: challenge.id,
      maskedDestination: challenge.destination,
      expiresInSeconds: env.otp.ttlSeconds,
      ...(env.exposeDevOtp ? { devOtp: otp } : {}),
    });
  }),
);

/**
 * POST /auth/verify-otp
 *
 * The only endpoint that mints a session. 423 is returned for a locked or
 * exhausted challenge — `verify-otp.jsx` watches for 423 and 429 specifically to
 * force a resend, which is why those codes are chosen rather than a generic 400.
 */
authRouter.post(
  '/verify-otp',
  asyncHandler(async (req, res) => {
    const body = parseBody(verifyOtpSchema, req.body);

    const challenge = await prisma.otpChallenge.findUnique({
      where: { id: body.challengeId },
      include: { user: true },
    });

    if (!challenge || challenge.consumedAt) {
      throw ApiError.badRequest('This verification request is no longer valid. Sign in again.');
    }
    if (challenge.expiresAt.getTime() < Date.now()) {
      throw ApiError.locked('This code has expired. Request a new one.');
    }
    if (challenge.attempts >= challenge.maxAttempts) {
      throw ApiError.locked('Too many incorrect attempts. Request a new code.');
    }

    if (!matchesOtp(body.otp, challenge.codeHash)) {
      const updated = await prisma.otpChallenge.update({
        where: { id: challenge.id },
        data: { attempts: { increment: 1 } },
      });
      const remaining = Math.max(0, challenge.maxAttempts - updated.attempts);
      throw new ApiError(
        remaining === 0 ? 423 : 400,
        remaining === 0
          ? 'Too many incorrect attempts. Request a new code.'
          : `That code is not correct. ${remaining} attempt${remaining === 1 ? '' : 's'} remaining.`,
        { code: remaining === 0 ? 'CHALLENGE_LOCKED' : 'INVALID_OTP' },
      );
    }

    const { accessToken, refreshToken } = await issueSession(
      challenge.user,
      req.get('user-agent') ?? undefined,
      req.ip,
    );

    // Single use: consuming the challenge is what stops a replayed code from
    // minting a second session.
    await prisma.otpChallenge.update({
      where: { id: challenge.id },
      data: { consumedAt: new Date() },
    });

    ok(res, {
      user: serializeUser(challenge.user),
      accessToken,
      refreshToken,
    });
  }),
);

/**
 * POST /auth/refresh
 *
 * Rotates: the presented token is revoked and a new pair issued. The client
 * queues concurrent 401s behind a single refresh (see `services/api.js`), so a
 * screen firing three parallel requests rotates exactly once. Presenting an
 * already-rotated token therefore revokes the whole family — a stolen token
 * replayed after the legitimate client refreshed is caught rather than granted
 * a fresh session.
 */
authRouter.post(
  '/refresh',
  asyncHandler(async (req, res) => {
    const body = parseBody(refreshSchema, req.body);

    let payload: { sub: string; jti: string };
    try {
      payload = verifyRefreshToken(body.refreshToken);
    } catch {
      throw ApiError.unauthorized('Your session has expired. Please sign in again.');
    }

    const stored = await prisma.refreshToken.findUnique({
      where: { tokenHash: sha256(body.refreshToken) },
      include: { user: true },
    });

    if (!stored || stored.revokedAt) {
      // The signature verified but the token is revoked: it has been replayed.
      // Revoke the family so the attacker and the victim both sign out rather
      // than leaving one usable session.
      await prisma.refreshToken.updateMany({
        where: { userId: payload.sub, revokedAt: null },
        data: { revokedAt: new Date() },
      });
      throw ApiError.unauthorized('Your session has expired. Please sign in again.');
    }

    if (stored.expiresAt.getTime() < Date.now()) {
      throw ApiError.unauthorized('Your session has expired. Please sign in again.');
    }

    const next = await issueSession(stored.user, req.get('user-agent') ?? undefined, req.ip);

    await prisma.refreshToken.update({
      where: { id: stored.id },
      data: { revokedAt: new Date() },
    });

    ok(res, {
      accessToken: next.accessToken,
      refreshToken: next.refreshToken,
      user: serializeUser(stored.user),
    });
  }),
);

/**
 * POST /auth/logout
 *
 * Idempotent: revoking an already-revoked token is a success, not an error,
 * because the client calls this from a cleanup path that may run twice.
 */
authRouter.post(
  '/logout',
  asyncHandler(async (req, res) => {
    const token = (req.body as { refreshToken?: string } | undefined)?.refreshToken;

    if (token) {
      await prisma.refreshToken.updateMany({
        where: { tokenHash: sha256(token), revokedAt: null },
        data: { revokedAt: new Date() },
      });
    }

    ok(res, { loggedOut: true });
  }),
);

/** GET /auth/me — the session-hydration call made on every cold start. */
authRouter.get(
  '/me',
  requireAuth,
  asyncHandler(async (req, res) => {
    const user = await prisma.user.findUnique({ where: { id: currentUserId(req) } });
    if (!user) throw ApiError.unauthorized('Your session has expired. Please sign in again.');
    ok(res, serializeUser(user));
  }),
);

// ---------------------------------------------------------------------------
// Helpers
// ---------------------------------------------------------------------------

async function issueSession(
  user: { id: string; email: string },
  userAgent?: string,
  ipAddress?: string,
): Promise<{ accessToken: string; refreshToken: string }> {
  const refreshJti = randomToken(16);
  const refreshToken = signRefreshToken(user.id, refreshJti);

  await prisma.refreshToken.create({
    data: {
      userId: user.id,
      // Only the digest is stored; a database leak yields no usable session.
      tokenHash: sha256(refreshToken),
      userAgent: userAgent?.slice(0, 255),
      ipAddress: ipAddress?.slice(0, 64),
      expiresAt: new Date(Date.now() + parseTtlMs(env.jwt.refreshTtl)),
    },
  });

  return { accessToken: signAccessToken(user), refreshToken };
}

/**
 * Compare the submitted OTP against the stored digest.
 *
 * Identical in every environment — the plaintext only exists inside the login
 * handler long enough to be sent by SMS, so there is no dev-only comparison
 * path that could behave differently in production.
 */
function matchesOtp(otp: string, codeHash: string): boolean {
  return safeEqual(sha256(otp), codeHash);
}

/** `30d` / `15m` / `3600` -> milliseconds. */
function parseTtlMs(ttl: string): number {
  const match = ttl.match(/^(\d+)([smhd])?$/);
  if (!match) return 7 * 24 * 60 * 60 * 1000;
  const amount = Number(match[1]);
  const unit = match[2] ?? 's';
  const multipliers: Record<string, number> = {
    s: 1000,
    m: 60_000,
    h: 3_600_000,
    d: 86_400_000,
  };
  return amount * multipliers[unit];
}