/**
 * Registration phone verification over WhatsApp (Meta Cloud API).
 *
 *   POST /auth/send-code    { phone }
 *     -> { verificationId, maskedDestination, channel, expiresInSeconds,
 *          resendAfterSeconds, devOtp? }
 *   POST /auth/verify-code  { verificationId, code }
 *     -> { phoneVerified, maskedDestination, phoneVerificationToken, expiresInSeconds }
 *
 * The token from verify-code is then sent as `phoneVerificationToken` with
 * POST /auth/register, which redeems it via `redeemPhoneVerificationToken`.
 *
 * Guarantees:
 *   - 6-digit code from crypto.randomInt; only an HMAC of it is stored.
 *   - Code expires after OTP_TTL_SECONDS (default 300 = 5 min).
 *   - At most OTP_MAX_ATTEMPTS (default 5) guesses per code; the counter is
 *     incremented atomically BEFORE comparing, so parallel guesses cannot
 *     exceed it.
 *   - Single use: a correct code is consumed with a conditional update, so two
 *     concurrent correct submissions yield exactly one token. The registration
 *     token is single-use as well.
 *   - Rate limited per phone (cooldown + hourly cap) and per IP (hourly cap),
 *     using this table as the ledger so limits survive restarts.
 *   - Requesting a new code invalidates any earlier open code for that phone.
 */

import { Router } from 'express';
import type { Prisma } from '@prisma/client';
import { z } from 'zod';

import { env } from '../config/env.js';
import { hmacOtp, generateOtp, maskDestination, randomToken, safeEqual, sha256 } from '../lib/crypto.js';
import { ApiError, asyncHandler, ok } from '../lib/http.js';
import { prisma } from '../lib/prisma.js';
import { sendWhatsAppOtp, WhatsAppSendError } from '../lib/whatsapp.js';
import { otpSchema, parseBody, phoneSchema } from '../middleware/validate.js';

export const phoneVerificationRouter = Router();

const cfg = env.phoneVerification;

const sendCodeSchema = z.object({
  phone: z.string().trim().pipe(phoneSchema),
});

const verifyCodeSchema = z.object({
  verificationId: z.string().min(1, 'Verification request is missing.'),
  code: otpSchema,
});

/** Meta error codes worth turning into something the citizen can act on. */
const META_NOT_ON_WHATSAPP = 131026; // receiver is not a WhatsApp user / cannot receive
const META_NOT_IN_ALLOWED_LIST = 131030; // test number: recipient not added in App Dashboard

phoneVerificationRouter.post(
  '/send-code',
  asyncHandler(async (req, res) => {
    const { phone } = parseBody(sendCodeSchema, req.body);
    const ip = req.ip?.slice(0, 64);

    if (!env.whatsapp.enabled && env.isProduction) {
      throw new ApiError(503, 'Phone verification is temporarily unavailable. Please try again later.', {
        code: 'OTP_UNAVAILABLE',
      });
    }

    await enforceSendLimits(res, phone, ip);

    // Any earlier open code for this phone stops working: only the newest
    // code is valid, so resends do not multiply the guessable codes.
    await prisma.phoneVerification.updateMany({
      where: { phone, consumedAt: null },
      data: { consumedAt: new Date() },
    });

    const code = generateOtp();
    const record = await prisma.phoneVerification.create({
      data: {
        phone,
        codeHash: hmacOtp(phone, code),
        maxAttempts: cfg.maxAttempts,
        expiresAt: new Date(Date.now() + cfg.ttlSeconds * 1000),
        ipAddress: ip,
      },
    });

    if (env.whatsapp.enabled) {
      try {
        const messageId = await sendWhatsAppOtp(phone, code);
        if (messageId) {
          await prisma.phoneVerification.update({
            where: { id: record.id },
            data: { providerMessageId: messageId },
          });
        }
      } catch (error) {
        // Invalidate rather than delete: the row still counts toward the rate
        // limit, so a failing number cannot be used to hammer the Meta API.
        await prisma.phoneVerification.update({
          where: { id: record.id },
          data: { consumedAt: new Date() },
        });
        throw toClientError(error);
      }
    }

    ok(res, {
      verificationId: record.id,
      maskedDestination: maskDestination(phone),
      channel: env.whatsapp.enabled ? 'whatsapp' : 'dev',
      expiresInSeconds: cfg.ttlSeconds,
      resendAfterSeconds: cfg.resendCooldownSeconds,
      // Only when nothing was actually sent (WhatsApp not configured, non-production).
      ...(!env.whatsapp.enabled && env.exposeDevOtp ? { devOtp: code } : {}),
    });
  }),
);

phoneVerificationRouter.post(
  '/verify-code',
  asyncHandler(async (req, res) => {
    const body = parseBody(verifyCodeSchema, req.body);

    const record = await prisma.phoneVerification.findUnique({ where: { id: body.verificationId } });

    if (!record || record.consumedAt) {
      throw ApiError.badRequest('This code is no longer valid. Request a new one.');
    }
    if (record.expiresAt.getTime() < Date.now()) {
      throw ApiError.locked('This code has expired. Request a new one.');
    }

    // Count the attempt first, atomically. If the counter is already at the
    // limit (or another request consumed the code), nothing is updated.
    const counted = await prisma.phoneVerification.updateMany({
      where: { id: record.id, consumedAt: null, attempts: { lt: record.maxAttempts } },
      data: { attempts: { increment: 1 } },
    });
    if (counted.count === 0) {
      throw ApiError.locked('Too many incorrect attempts. Request a new code.');
    }

    if (!safeEqual(hmacOtp(record.phone, body.code), record.codeHash)) {
      const remaining = Math.max(0, record.maxAttempts - (record.attempts + 1));
      throw new ApiError(
        remaining === 0 ? 423 : 400,
        remaining === 0
          ? 'Too many incorrect attempts. Request a new code.'
          : `That code is not correct. ${remaining} attempt${remaining === 1 ? '' : 's'} remaining.`,
        { code: remaining === 0 ? 'CHALLENGE_LOCKED' : 'INVALID_OTP' },
      );
    }

    const token = randomToken(32);
    const consumed = await prisma.phoneVerification.updateMany({
      where: { id: record.id, consumedAt: null },
      data: {
        consumedAt: new Date(),
        tokenHash: sha256(token),
        tokenExpiresAt: new Date(Date.now() + cfg.registrationTokenTtlSeconds * 1000),
      },
    });
    if (consumed.count === 0) {
      throw ApiError.badRequest('This code has already been used. Request a new one.');
    }

    ok(res, {
      phoneVerified: true,
      maskedDestination: maskDestination(record.phone),
      phoneVerificationToken: token,
      expiresInSeconds: cfg.registrationTokenTtlSeconds,
    });
  }),
);

/**
 * Redeem a token from verify-code inside the register transaction.
 * Throws a 400 on the `phoneVerificationToken` field if it is missing,
 * expired, already used, or was issued for a different phone number.
 */
export async function redeemPhoneVerificationToken(
  tx: Prisma.TransactionClient,
  token: string,
  phone: string,
): Promise<void> {
  const invalid = () =>
    ApiError.badRequest('Verify your phone number again before registering.', [
      { field: 'phoneVerificationToken', message: 'Phone verification is missing or has expired.' },
    ]);

  const record = await tx.phoneVerification.findUnique({ where: { tokenHash: sha256(token) } });
  if (!record || record.phone !== phone || record.tokenUsedAt || !record.tokenExpiresAt) throw invalid();
  if (record.tokenExpiresAt.getTime() < Date.now()) throw invalid();

  const used = await tx.phoneVerification.updateMany({
    where: { id: record.id, tokenUsedAt: null },
    data: { tokenUsedAt: new Date() },
  });
  if (used.count === 0) throw invalid();
}

// ---------------------------------------------------------------------------
// Helpers
// ---------------------------------------------------------------------------

async function enforceSendLimits(
  res: import('express').Response,
  phone: string,
  ip: string | undefined,
): Promise<void> {
  const now = Date.now();
  const hourAgo = new Date(now - 60 * 60 * 1000);

  const last = await prisma.phoneVerification.findFirst({
    where: { phone },
    orderBy: { createdAt: 'desc' },
    select: { createdAt: true },
  });
  if (last) {
    const waitMs = last.createdAt.getTime() + cfg.resendCooldownSeconds * 1000 - now;
    if (waitMs > 0) {
      const seconds = Math.ceil(waitMs / 1000);
      res.set('Retry-After', String(seconds));
      throw ApiError.tooMany(`Please wait ${seconds} seconds before requesting another code.`);
    }
  }

  const [phoneCount, ipCount] = await Promise.all([
    prisma.phoneVerification.count({ where: { phone, createdAt: { gte: hourAgo } } }),
    ip
      ? prisma.phoneVerification.count({ where: { ipAddress: ip, createdAt: { gte: hourAgo } } })
      : Promise.resolve(0),
  ]);

  if (phoneCount >= cfg.maxSendsPerPhonePerHour || ipCount >= cfg.maxSendsPerIpPerHour) {
    res.set('Retry-After', '3600');
    throw ApiError.tooMany('Too many verification codes requested. Please try again later.');
  }
}

function toClientError(error: unknown): ApiError {
  if (error instanceof WhatsAppSendError) {
    console.error(`[whatsapp] ${error.message}`);
    if (error.metaCode === META_NOT_ON_WHATSAPP) {
      return ApiError.badRequest('We could not send a WhatsApp message to this number.', [
        { field: 'phone', message: 'Make sure this number is registered on WhatsApp.' },
      ]);
    }
    if (error.metaCode === META_NOT_IN_ALLOWED_LIST) {
      return ApiError.badRequest(
        'This number is not in the WhatsApp test recipient list. Add it in the Meta App Dashboard.',
        [{ field: 'phone', message: 'Not an allowed test recipient.' }],
      );
    }
  } else {
    console.error('[whatsapp] unexpected error', error);
  }
  return new ApiError(502, 'We could not send your verification code. Please try again shortly.', {
    code: 'OTP_SEND_FAILED',
  });
}
