/**
 * Terminal error handling.
 *
 * Every failure leaves this server as `{ success: false, message, errors? }`,
 * which is the only error shape `normalizeError()` in the mobile client
 * understands. Internal failures are logged with their stack but reported to the
 * device as a generic message — a Prisma constraint name or a stack frame is
 * not something a citizen can act on, and echoing it leaks the schema.
 */

import type { ErrorRequestHandler, RequestHandler } from 'express';
import { Prisma } from '@prisma/client';
import multer from 'multer';
import { ZodError } from 'zod';

import { env } from '../config/env.js';
import { ApiError, fieldErrorsFromZod } from '../lib/http.js';

/** 404 for any route that reached the router but matched nothing. */
export const notFoundHandler: RequestHandler = (req, res) => {
  res.status(404).json({
    success: false,
    message: `No route for ${req.method} ${req.originalUrl}`,
  });
};

export const errorHandler: ErrorRequestHandler = (error, _req, res, _next) => {
  if (error instanceof ApiError) {
    res.status(error.status).json({
      success: false,
      message: error.message,
      code: error.code,
      ...(error.errors?.length ? { errors: error.errors } : {}),
    });
    return;
  }

  if (error instanceof ZodError) {
    res.status(400).json({
      success: false,
      message: 'Some of the details you entered are not valid.',
      code: 'VALIDATION_FAILED',
      errors: fieldErrorsFromZod(error),
    });
    return;
  }

  if (error instanceof multer.MulterError) {
    res.status(400).json({
      success: false,
      message: describeMulterError(error),
      code: 'UPLOAD_REJECTED',
    });
    return;
  }

  if (error instanceof Prisma.PrismaClientKnownRequestError) {
    if (error.code === 'P2002') {
      res.status(409).json({
        success: false,
        message: 'That record already exists.',
        code: 'DUPLICATE',
      });
      return;
    }
    if (error.code === 'P2025') {
      res.status(404).json({ success: false, message: 'Not found.', code: 'NOT_FOUND' });
      return;
    }
    logInternal(error);
    res.status(500).json({
      success: false,
      message: 'The IVVSP service hit an unexpected error. Please try again.',
      code: 'INTERNAL_ERROR',
    });
    return;
  }

  logInternal(error);
  res.status(500).json({
    success: false,
    message: 'The IVVSP service hit an unexpected error. Please try again.',
    code: 'INTERNAL_ERROR',
  });
};

function describeMulterError(error: multer.MulterError): string {
  switch (error.code) {
    case 'LIMIT_FILE_SIZE':
      const mb = Math.round(env.uploads.maxFileSizeBytes / (1024 * 1024));
      return `Each file must be ${mb} MB or smaller. Try a lower-quality photo.`;
    case 'LIMIT_FILE_COUNT':
      return 'You have attached more files than this report allows.';
    case 'LIMIT_UNEXPECTED_FILE':
      // Carries the reason when it came from `fileFilter`, and nothing when it
      // came from an unexpected field name.
      return error.field
        ? `That file type is not accepted here (${error.field}).`
        : 'Unexpected file field in the upload.';
    default:
      return 'That file could not be uploaded.';
  }
}

function logInternal(error: unknown): void {
  const detail = error instanceof Error ? (error.stack ?? error.message) : String(error);
  console.error(`[error] ${detail}`);
  if (!env.isProduction) console.error(error);
}