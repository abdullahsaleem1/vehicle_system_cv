/**
 * Multipart upload handling.
 *
 * The mobile app compresses evidence before it leaves the device (NFR-13:
 * mobile data is expensive), so the practical risk is not huge files but the
 * opposite — a submission that dies part-way through on a 3G connection. Two
 * decisions follow:
 *
 *   * Files are written to disk before the route handler runs, so a 120-second
 *     client timeout does not strand a partially-read request.
 *   * Limits are enforced HERE rather than in the handler, because multer's
 *     abort produces a clean 400 with an actionable message ("each file must be
 *     10 MB or smaller") instead of an OOM or a hung socket.
 */

import crypto from 'node:crypto';
import fs from 'node:fs';
import path from 'node:path';
import multer from 'multer';

import { env } from '../config/env.js';

/** Field names the app sends. Declared explicitly so anything else is a 400. */
export const UPLOAD_FIELDS = {
  photos: 'photos',
  videos: 'videos',
  ownershipProof: 'ownershipProof',
  voiceNote: 'voiceNote',
  vehiclePhoto: 'vehiclePhoto',
} as const;

const ALLOWED_MIME = new Set([
  'image/jpeg',
  'image/png',
  'image/webp',
  'image/heic',
  'video/mp4',
  'video/quicktime',
  'audio/mp4',
  'audio/mpeg',
  'audio/aac',
  'audio/wav',
  'audio/x-wav',
  'audio/3gpp',
  'application/pdf',
]);

fs.mkdirSync(env.uploads.dir, { recursive: true });

const storage = multer.diskStorage({
  destination(_req, _file, cb) {
    fs.mkdirSync(env.uploads.dir, { recursive: true });
    cb(null, env.uploads.dir);
  },
  /**
   * Filenames are generated, never derived from the client's. A name like
   * `../../.bashrc` or one 300 characters long must not reach the filesystem.
   */
  filename(_req, file, cb) {
    const extension = path.extname(file.originalname).slice(0, 10).replace(/[^.a-zA-Z0-9]/g, '');
    cb(null, `${Date.now()}-${crypto.randomBytes(8).toString('hex')}${extension}`);
  },
});

export const upload = multer({
  storage,
  limits: {
    fileSize: env.uploads.maxFileSizeBytes,
    // Generous, but finite: the app's photo budget is 5 and the video budget
    // is 2, so this only ever trips on a malformed or hostile request.
    files: 10,
    fields: 40,
  },
  fileFilter(_req, file, cb) {
    if (!ALLOWED_MIME.has(file.mimetype)) {
      // A plain `Error` here surfaces as a 500, because only `MulterError` is
      // mapped to a client error in the error middleware. A citizen who picked
      // the wrong file type should be told so, not shown an internal failure.
      cb(
        new multer.MulterError(
          'LIMIT_UNEXPECTED_FILE',
          `Unsupported file type: ${file.mimetype}`,
        ),
      );
      return;
    }
    cb(null, true);
  },
});

/**
 * Accepts every evidence field the app might send on a given endpoint. Using a
 * single `.any()`-style configuration keeps the route definitions readable;
 * `LIMIT_UNEXPECTED_FILE` then rejects anything genuinely unexpected because
 * each upload middleware lists exactly the fields that endpoint accepts.
 */
export function evidenceUpload(...fields: string[]) {
  return upload.fields(fields.map((name) => ({ name, maxCount: 10 })));
}

export interface StoredFile {
  url: string;
  mimeType: string;
  byteSize: number;
  originalName: string;
}

/**
 * Normalise multer's `req.files` union into a flat, typed array per field.
 *
 * `@types/multer` declares `File` inside the global `Express.Multer` namespace
 * rather than on the `multer` export, hence the qualified name here.
 */
export function filesFor(req: { files?: unknown }, field: string): Express.Multer.File[] {
  const files = req.files as Record<string, Express.Multer.File[]> | undefined;
  return files?.[field] ?? [];
}

export function toStoredFile(file: Express.Multer.File): StoredFile {
  return {
    url: `${env.uploads.publicPath}/${file.filename}`,
    mimeType: file.mimetype,
    byteSize: file.size,
    originalName: file.originalname,
  };
}

/**
 * The columns to insert for an evidence row.
 *
 * `toStoredFile` is deliberately a superset of the schema — `originalName` is
 * useful in the API response but is not a column on `ReportMedia` /
 * `ComplaintMedia`. Spreading it into a `create` would be a runtime
 * PrismaValidationError, so writes go through here and drop it.
 */
export function toMediaRow(
  file: Express.Multer.File,
  type: string,
): { url: string; mimeType: string; byteSize: number; type: string } {
  const stored = toStoredFile(file);
  return { url: stored.url, mimeType: stored.mimeType, byteSize: stored.byteSize, type };
}