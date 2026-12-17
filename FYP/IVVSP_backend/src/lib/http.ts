/**
 * Response envelope and error primitives.
 *
 * The mobile client has exactly one unwrapping path — `unwrap()` in
 * `IVVSP/services/api.js` reads `response.data.data` — and one error path,
 * `normalizeError()`, which reads `message` and `errors`. Every response this
 * server sends therefore conforms to one of two shapes and no others:
 *
 *   success -> { success: true,  data: <payload> }
 *   failure -> { success: false, message: string, errors?: [{ field, message }] }
 *
 * Handlers that build a response any other way will render as an empty screen
 * on the device with no indication of why.
 */

import type { NextFunction, Request, RequestHandler, Response } from 'express';
import { ZodError } from 'zod';

export class ApiError extends Error {
  readonly status: number;
  readonly code: string;
  readonly errors?: { field: string; message: string }[];

  constructor(
    status: number,
    message: string,
    options: { code?: string; errors?: { field: string; message: string }[] } = {},
  ) {
    super(message);
    this.name = 'ApiError';
    this.status = status;
    this.code = options.code ?? defaultCode(status);
    this.errors = options.errors;
  }

  static badRequest(message: string, errors?: { field: string; message: string }[]) {
    return new ApiError(400, message, { code: 'BAD_REQUEST', errors });
  }
  static unauthorized(message = 'You must sign in to continue.') {
    return new ApiError(401, message, { code: 'UNAUTHORIZED' });
  }
  /** 423 is what the OTP screen watches for to force a resend. */
  static locked(message: string) {
    return new ApiError(423, message, { code: 'CHALLENGE_LOCKED' });
  }
  static notFound(message = 'Not found.') {
    return new ApiError(404, message, { code: 'NOT_FOUND' });
  }
  static conflict(message: string, errors?: { field: string; message: string }[]) {
    return new ApiError(409, message, { code: 'CONFLICT', errors });
  }
  static tooMany(message: string) {
    return new ApiError(429, message, { code: 'RATE_LIMITED' });
  }
}

function defaultCode(status: number): string {
  switch (status) {
    case 400:
      return 'BAD_REQUEST';
    case 401:
      return 'UNAUTHORIZED';
    case 403:
      return 'FORBIDDEN';
    case 404:
      return 'NOT_FOUND';
    case 409:
      return 'CONFLICT';
    case 423:
      return 'LOCKED';
    case 429:
      return 'RATE_LIMITED';
    default:
      return status >= 500 ? 'INTERNAL_ERROR' : 'REQUEST_FAILED';
  }
}

export function ok<T>(res: Response, data: T, status = 200): Response {
  return res.status(status).json({ success: true, data });
}

export function created<T>(res: Response, data: T): Response {
  return ok(res, data, 201);
}

/**
 * Wraps an async handler so a rejected promise reaches the error middleware.
 * Express 5 does this itself for handlers it recognises, but being explicit
 * costs nothing and keeps behaviour identical if the router is ever mounted
 * outside Express's promise-aware dispatch.
 */
export function asyncHandler(
  handler: (req: Request, res: Response, next: NextFunction) => unknown | Promise<unknown>,
): RequestHandler {
  return (req, res, next) => {
    void Promise.resolve(handler(req, res, next)).catch(next);
  };
}

/** Flatten a Zod error into the `{ field, message }[]` the client expects. */
export function fieldErrorsFromZod(error: ZodError): { field: string; message: string }[] {
  return error.issues.map((issue) => ({
    field: issue.path.join('.') || '_',
    message: issue.message,
  }));
}