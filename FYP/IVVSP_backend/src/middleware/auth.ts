/**
 * Access-token authentication.
 *
 * The only protection on every citizen route. A token that fails to verify
 * produces 401 with an envelope the client's refresh interceptor understands:
 * `services/api.js` treats any 401 on a non-auth path as a signal to refresh
 * once, then signs the citizen out if that also fails. Returning a bare string
 * or a redirect here would leave the app stuck on a spinner.
 */

import type { NextFunction, Request, Response } from 'express';

import { ApiError } from '../lib/http.js';
import { verifyAccessToken } from '../lib/crypto.js';

declare global {
  // eslint-disable-next-line @typescript-eslint/no-namespace
  namespace Express {
    interface Request {
      userId?: string;
    }
  }
}

export function requireAuth(req: Request, _res: Response, next: NextFunction): void {
  const header = req.headers.authorization;
  if (!header?.startsWith('Bearer ')) {
    next(ApiError.unauthorized('Sign in to continue.'));
    return;
  }

  try {
    const payload = verifyAccessToken(header.slice('Bearer '.length).trim());
    req.userId = payload.sub;
    next();
  } catch {
    // Do not distinguish "expired" from "malformed" — the client refreshes on
    // any 401 and a precise reason here would leak nothing useful anyway.
    next(ApiError.unauthorized('Your session has expired. Please sign in again.'));
  }
}

/** Narrow `req.userId` to a string, or throw. Use inside route handlers. */
export function currentUserId(req: Request): string {
  if (!req.userId) throw ApiError.unauthorized();
  return req.userId;
}