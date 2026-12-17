/**
 * Citizen reports — FR-12 (suspicious vehicle), FR-13 (lost/stolen plate),
 * FR-15 (traffic complaint), plus the combined tracking list.
 *
 *   GET  /reports/mine            every report AND complaint, one list
 *   POST /reports/suspicious      FR-12
 *   POST /plates/lost             FR-13
 *   POST /complaints              FR-15
 *
 * All three submissions are multipart because all three accept evidence. All
 * three return `{ reportId }`, which `report-confirmation.jsx` displays and the
 * citizen quotes to the police — so the reference is generated before the row is
 * written and is never reused.
 */

import { Router } from 'express';

import { ApiError, asyncHandler, created, ok } from '../lib/http.js';
import { prisma } from '../lib/prisma.js';
import {
  serializeComplaint,
  serializeReport,
  serializeSubmissionAck,
} from '../lib/serialize.js';
import { generateUniqueReference } from '../lib/ids.js';
import { displayPlate, optionalPlate, parsePlate } from '../lib/plate.js';
import {
  COMPLAINT_CATEGORY,
  COMPLAINT_REPORT_TYPE,
  INCIDENT,
  MEDIA_TYPE,
  OBSERVATION,
  REPORT_REASON,
  REPORT_TYPE,
  WORKFLOW_STATUS,
} from '../lib/enums.js';
import { currentUserId, requireAuth } from '../middleware/auth.js';
import { UPLOAD_FIELDS, evidenceUpload, filesFor, toMediaRow, toStoredFile } from '../middleware/upload.js';
import {
  optionalBoolean,
  optionalCoordinate,
  optionalLatitude,
  optionalLongitude,
  optionalText,
  requireDescription,
  requireOneOf,
  requireText,
} from '../middleware/validate.js';

export const reportsRouter = Router();
export const complaintsRouter = Router();
export const platesRouter = Router();

// ---------------------------------------------------------------------------
// GET /reports/mine
// ---------------------------------------------------------------------------

/**
 * Reports and complaints are merged here rather than in the client.
 *
 * The app renders one "Track reports" list, and it must be able to tell the
 * three flows apart — the home screen picks an icon from `report.type`. A
 * complaint is therefore given the synthetic type `TRAFFIC_COMPLAINT`, which is
 * not a value stored in the database but is what the app's `humanizeEnum()`
 * renders as "Traffic Complaint".
 */
reportsRouter.get(
  '/mine',
  requireAuth,
  asyncHandler(async (req, res) => {
    const userId = currentUserId(req);

    const [reports, complaints] = await Promise.all([
      prisma.report.findMany({
        where: { userId },
        include: { media: { orderBy: { createdAt: 'asc' } } },
        orderBy: { createdAt: 'desc' },
        take: 100,
      }),
      prisma.complaint.findMany({
        where: { userId },
        include: { media: { orderBy: { createdAt: 'asc' } } },
        orderBy: { createdAt: 'desc' },
        take: 100,
      }),
    ]);

    const merged = [
      ...reports.map(serializeReport),
      ...complaints.map(serializeComplaint),
    ].sort((a, b) => (a.createdAt < b.createdAt ? 1 : a.createdAt > b.createdAt ? -1 : 0));

    ok(res, { reports: merged, total: merged.length });
  }),
);

// ---------------------------------------------------------------------------
// POST /reports/suspicious — FR-12
// ---------------------------------------------------------------------------

reportsRouter.post(
  '/suspicious',
  requireAuth,
  evidenceUpload(UPLOAD_FIELDS.photos, UPLOAD_FIELDS.videos),
  asyncHandler(async (req, res) => {
    const userId = currentUserId(req);

    // The plate is mandatory for this flow: a sighting report without one has
    // nothing for the control room to act on.
    const { compact, display } = parsePlate(optionalText(req, 'plate'));

    const reason = requireOneOf(req, 'reason', Object.values(REPORT_REASON), 'Reason');
    const city = requireText(req, 'city', 'City');
    const description = requireDescription(req, 'description', 20);
    const observation = optionalText(req, 'observation');
    if (observation && !Object.values(OBSERVATION).includes(observation as never)) {
      throw ApiError.badRequest('That observation is not a recognised option.', [
        { field: 'observation', message: 'Choose a recognised observation.' },
      ]);
    }

    const photos = filesFor(req, UPLOAD_FIELDS.photos);
    const videos = filesFor(req, UPLOAD_FIELDS.videos);

    const reportId = await generateUniqueReference('RPT', async (candidate) => {
      const found = await prisma.report.findUnique({
        where: { reportId: candidate },
        select: { id: true },
      });
      return found !== null;
    });

    const report = await prisma.report.create({
      data: {
        reportId,
        type: REPORT_TYPE.SUSPICIOUS_ACTIVITY,
        userId,
        status: WORKFLOW_STATUS.SUBMITTED,
        plate: compact,
        displayPlate: display,
        description,
        city,
        zone: optionalText(req, 'zone'),
        landmark: optionalText(req, 'landmark'),
        latitude: optionalLatitude(req, 'latitude'),
        longitude: optionalLongitude(req, 'longitude'),
        accuracy: optionalCoordinate(req, 'accuracy'),
        reason,
        observation,
        media: {
          create: [
            ...photos.map((file) => toMediaRow(file, MEDIA_TYPE.PHOTO)),
            ...videos.map((file) => toMediaRow(file, MEDIA_TYPE.VIDEO)),
          ],
        },
      },
      include: { media: true },
    });

    created(
      res,
      serializeSubmissionAck({
        reference: report.reportId,
        type: REPORT_TYPE.SUSPICIOUS_ACTIVITY,
        status: report.status,
        plate: report.displayPlate,
        submittedAt: report.createdAt,
      }),
    );
  }),
);

// ---------------------------------------------------------------------------
// POST /plates/lost — FR-13
// ---------------------------------------------------------------------------

/**
 * FR-13 is the one flow that creates a watchlist entry, and that entry is what
 * makes the plate report STOLEN for everyone else. It is written in the SAME
 * transaction as the report: a report that says a plate is stolen without a
 * corresponding watchlist row would be accepted and then do nothing.
 */
platesRouter.post(
  '/lost',
  requireAuth,
  evidenceUpload(UPLOAD_FIELDS.photos, UPLOAD_FIELDS.ownershipProof),
  asyncHandler(async (req, res) => {
    const userId = currentUserId(req);

    const { compact, display } = parsePlate(optionalText(req, 'plate'));
    const incident = requireOneOf(req, 'incident', Object.values(INCIDENT), 'What happened');
    const description = requireDescription(req, 'description', 20);

    // Ownership proof is mandatory in the app; enforced here too, because
    // without it the watchlist becomes a way to flag anyone's plate.
    const documents = filesFor(req, UPLOAD_FIELDS.ownershipProof);
    if (documents.length === 0) {
      throw ApiError.badRequest('Attach a photo of your registration document.', [
        { field: 'ownershipProof', message: 'A photo of your registration document is required.' },
      ]);
    }

    const policeStation = optionalText(req, 'policeStation');
    const photos = filesFor(req, UPLOAD_FIELDS.photos);

    const reportId = await generateUniqueReference('RPT', async (candidate) => {
      const found = await prisma.report.findUnique({
        where: { reportId: candidate },
        select: { id: true },
      });
      return found !== null;
    });

    const report = await prisma.$transaction(async (tx) => {
      const created_ = await tx.report.create({
        data: {
          reportId,
          type: REPORT_TYPE.LOST_STOLEN_PLATE,
          userId,
          status: WORKFLOW_STATUS.SUBMITTED,
          plate: compact,
          displayPlate: display,
          description,
          incident,
          lastSeenCity: optionalText(req, 'lastSeenCity'),
          lastSeenZone: optionalText(req, 'lastSeenZone'),
          lastSeenLatitude: optionalLatitude(req, 'lastSeenLatitude'),
          lastSeenLongitude: optionalLongitude(req, 'lastSeenLongitude'),
          policeStation,
          contactUrgent: optionalBoolean(req, 'contactUrgent', false),
          documentUrl: toStoredFile(documents[0]).url,
          media: {
            create: [
              toMediaRow(documents[0], MEDIA_TYPE.DOCUMENT),
              ...photos.map((file) => toMediaRow(file, MEDIA_TYPE.PHOTO)),
            ],
          },
        },
      });

      // `upsert` rather than `create`: re-reporting a plate the citizen already
      // watchlisted should refresh the existing entry, not throw a 500 on the
      // composite unique index.
      await tx.plateWatchlist.upsert({
        where: { plate_userId: { plate: compact, userId } },
        create: {
          plate: compact,
          displayPlate: display,
          userId,
          reportId: created_.id,
          incident,
          reason: description.slice(0, 500),
          policeStation,
          isActive: true,
        },
        update: {
          isActive: true,
          reportId: created_.id,
          incident,
          reason: description.slice(0, 500),
          policeStation,
        },
      });

      return created_;
    });

    created(
      res,
      serializeSubmissionAck({
        reference: report.reportId,
        type: REPORT_TYPE.LOST_STOLEN_PLATE,
        status: report.status,
        plate: report.displayPlate,
        submittedAt: report.createdAt,
        watchlistFlagged: true,
      }),
    );
  }),
);

// ---------------------------------------------------------------------------
// POST /complaints — FR-15
// ---------------------------------------------------------------------------

/**
 * FR-15 accepts EITHER a typed description OR a voice note, never requiring
 * both. `new-complaint.jsx` skips its own description validation when audio is
 * attached, and this endpoint accepts that — a citizen filing from a moving
 * vehicle is exactly the person least able to type.
 */
complaintsRouter.post(
  '/',
  requireAuth,
  evidenceUpload(UPLOAD_FIELDS.photos, UPLOAD_FIELDS.videos, UPLOAD_FIELDS.voiceNote),
  asyncHandler(async (req, res) => {
    const userId = currentUserId(req);

    const category = requireOneOf(
      req,
      'category',
      Object.values(COMPLAINT_CATEGORY),
      'Complaint type',
    );
    const city = requireText(req, 'city', 'City');

    const voiceNotes = filesFor(req, UPLOAD_FIELDS.voiceNote);
    const description = optionalText(req, 'description');

    if (!description && voiceNotes.length === 0) {
      throw ApiError.badRequest(
        'Describe what happened, or record a voice note.',
        [
          {
            field: 'description',
            message: 'Either a description of at least 15 characters or a voice note is required.',
          },
        ],
      );
    }
    if (description && description.length < 15) {
      throw ApiError.badRequest('Description must be at least 15 characters.', [
        { field: 'description', message: 'Description must be at least 15 characters.' },
      ]);
    }

    const rawPlate = optionalText(req, 'plate');
    let compactPlateKey: string | null = null;
    let prettyPlate: string | null = null;
    if (rawPlate) {
      const parsed = optionalPlate(rawPlate);
      if (parsed) {
        compactPlateKey = parsed;
        prettyPlate = displayPlate(parsed);
      }
      // A plate on a complaint is optional context, not the subject, so an
      // unparseable one is dropped rather than rejected.
    }

    const photos = filesFor(req, UPLOAD_FIELDS.photos);
    const videos = filesFor(req, UPLOAD_FIELDS.videos);

    const complaintId = await generateUniqueReference('CMP', async (candidate) => {
      const found = await prisma.complaint.findUnique({
        where: { complaintId: candidate },
        select: { id: true },
      });
      return found !== null;
    });

    const complaint = await prisma.complaint.create({
      data: {
        complaintId,
        userId,
        status: WORKFLOW_STATUS.SUBMITTED,
        category,
        description,
        city,
        zone: optionalText(req, 'zone'),
        landmark: optionalText(req, 'landmark'),
        plate: compactPlateKey,
        displayPlate: prettyPlate,
        vehicleDetails: optionalText(req, 'vehicleDetails'),
        latitude: optionalLatitude(req, 'latitude'),
        longitude: optionalLongitude(req, 'longitude'),
        accuracy: optionalCoordinate(req, 'accuracy'),
        media: {
          create: [
            ...photos.map((file) => toMediaRow(file, MEDIA_TYPE.PHOTO)),
            ...videos.map((file) => toMediaRow(file, MEDIA_TYPE.VIDEO)),
            ...voiceNotes.map((file) => toMediaRow(file, MEDIA_TYPE.VOICE)),
          ],
        },
      },
      include: { media: true },
    });

    created(
      res,
      serializeSubmissionAck({
        reference: complaint.complaintId,
        type: COMPLAINT_REPORT_TYPE,
        status: complaint.status,
        plate: complaint.displayPlate,
        submittedAt: complaint.createdAt,
      }),
    );
  }),
);
