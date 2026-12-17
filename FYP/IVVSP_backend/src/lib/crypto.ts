/**
 * Password and token primitives.
 *
 * Two rules this file exists to enforce:
 *
 *   1. Nothing secret is stored. OTPs and refresh tokens are persisted only as
 *      SHA-256 digests, so a database dump cannot be replayed against the API.
 *   2. Access and refresh tokens are signed with DIFFERENT secrets. Sharing one
 *      secret would let a stolen refresh token be presented as an access token.
 */

import bcrypt from 'bcryptjs';
import crypto from 'node:crypto';
import jwt from 'jsonwebtoken';

import { env } from '../config/env.js';

export interface AccessTokenPayload {
  sub: string;
  email: string;
  type: 'access';
}

export interface RefreshTokenPayload {
  sub: string;
  jti: string;
  type: 'refresh';
}

export function hashPassword(plain: string): Promise<string> {
  return bcrypt.hash(plain, env.bcryptRounds);
}

export function verifyPassword(plain: string, hash: string): Promise<boolean> {
  return bcrypt.compare(plain, hash);
}

/** Opaque random string for OTP codes and refresh tokens. */
export function randomToken(bytes = 32): string {
  return crypto.randomBytes(bytes).toString('base64url');
}

/**
 * Six digits, generated with rejection sampling.
 *
 * `randomInt` is used rather than `Math.floor(Math.random() * 1e6)` because the
 * latter is biased: modulo mapping of a uniform 2^32 leaves 0-75% of the range
 * twice as likely, which measurably shortens a brute-force window.
 */
export function generateOtp(): string {
  return String(crypto.randomInt(0, 1_000_000)).padStart(6, '0');
}

/**
 * SHA-256, not bcrypt, for OTP codes and refresh tokens.
 *
 * bcrypt is deliberately slow, which is right for passwords a human chose but
 * wrong here: the server must verify a refresh token on every single request.
 * Both values are high-entropy random strings rather than low-entropy secrets,
 * so a fast digest is safe — the token's entropy, not its hash, is the defence.
 */
export function sha256(value: string): string {
  return crypto.createHash('sha256').update(value).digest('hex');
}

/**
 * Keyed hash for low-entropy codes.
 *
 * A plain SHA-256 of a 6-digit code is reversible by trying all 10^6 values in
 * well under a second, so a leaked row would reveal the live code. HMAC with a
 * server-side key (OTP_PEPPER, never stored in the database) closes that. The
 * phone is mixed in so a hash cannot be replayed against another number.
 */
const otpKey = env.phoneVerification.pepper || sha256(`ivvsp-otp-pepper:${env.jwt.accessSecret}`);

export function hmacOtp(phone: string, code: string): string {
  return crypto.createHmac('sha256', otpKey).update(`${phone}:${code}`).digest('hex');
}

/** Constant-time compare so a timing side-channel cannot leak a prefix. */
export function safeEqual(a: string, b: string): boolean {
  const bufA = Buffer.from(a);
  const bufB = Buffer.from(b);
  if (bufA.length !== bufB.length) return false;
  return crypto.timingSafeEqual(bufA, bufB);
}

export function signAccessToken(user: { id: string; email: string }): string {
  const payload: AccessTokenPayload = { sub: user.id, email: user.email, type: 'access' };
  return jwt.sign(payload, env.jwt.accessSecret, {
    expiresIn: env.jwt.accessTtl,
    issuer: 'ivvsp',
  } as jwt.SignOptions);
}

export function signRefreshToken(userId: string, jti: string): string {
  const payload: RefreshTokenPayload = { sub: userId, jti, type: 'refresh' };
  return jwt.sign(payload, env.jwt.refreshSecret, {
    expiresIn: env.jwt.refreshTtl,
    issuer: 'ivvsp',
  } as jwt.SignOptions);
}

export function verifyAccessToken(token: string): AccessTokenPayload {
  const decoded = jwt.verify(token, env.jwt.accessSecret, { issuer: 'ivvsp' });
  if (typeof decoded === 'string') throw new Error('Malformed access token.');
  const payload = decoded as jwt.JwtPayload;
  if (payload.type !== 'access') throw new Error('Wrong token type for an access token.');
  if (typeof payload.sub !== 'string') throw new Error('Access token has no subject.');
  return { sub: payload.sub, email: String(payload.email ?? ''), type: 'access' };
}

export function verifyRefreshToken(token: string): RefreshTokenPayload {
  const decoded = jwt.verify(token, env.jwt.refreshSecret, { issuer: 'ivvsp' });
  if (typeof decoded === 'string') throw new Error('Malformed refresh token.');
  const payload = decoded as jwt.JwtPayload;
  if (payload.type !== 'refresh') throw new Error('Wrong token type for a refresh token.');
  if (typeof payload.sub !== 'string' || typeof payload.jti !== 'string') {
    throw new Error('Refresh token is missing its subject or id.');
  }
  return { sub: payload.sub, jti: payload.jti, type: 'refresh' };
}

/**
 * Mask an email or phone for display in an OTP challenge.
 *   citizen@example.com -> c***@e.com
 *   03001234567         -> 0300****4567
 *
 * The full destination is never echoed back: it would let anyone holding a
 * challenge id enumerate which numbers are registered.
 */
export function maskDestination(value: string): string {
  const email = value.match(/^(.)[^@]*(@.*)$/);
  if (email) return `${email[1]}***${email[2]}`;

  const digits = value.replace(/\D/g, '');
  if (digits.length >= 7) {
    return `${digits.slice(0, 4)}${'*'.repeat(Math.max(0, digits.length - 7))}${digits.slice(-4)}`;
  }
  return '*'.repeat(Math.max(0, value.length));
}