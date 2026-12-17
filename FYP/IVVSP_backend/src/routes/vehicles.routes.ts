/**
 * Vehicles — FR-10 status lookup and FR-14 personal monitoring.
 *
 *   GET  /vehicles/status?plate=      FR-10, open (no sign-in required)
 *   GET  /vehicles/mine               FR-14
 *   POST /vehicles                    FR-14 (multipart)
 *   GET  /vehicles/detections         FR-14
 *
 * Why `/vehicles/status` is unauthenticated while everything else here is not:
 * a citizen must be able to check a stranger's plate before agreeing to buy a
 * vehicle, and the fields it exposes (make, model, owner name, expiry) are
 * already public on a physical number plate.
 */

import { Router } from 'express';

import { ApiError, asyncHandler, created, ok } from '../lib/http.js';
import { prisma } from '../lib/prisma.js';
import {
  buildVehicleStatus,
  serializeDetection,
  serializeVehicle,
} from '../lib/serialize.js';
import { displayPlate, optionalPlate, parsePlate } from '../lib/plate.js';
import { MEDIA_TYPE, MONITORING_STATUS, VEHICLE_STATUS } from '../lib/enums.js';
import { currentUserId, requireAuth } from '../middleware/auth.js';
import { UPLOAD_FIELDS, evidenceUpload, filesFor, toMediaRow, toStoredFile } from '../middleware/upload.js';
import { optionalText, optionalYear } from '../middleware/validate.js';

export const vehiclesRouter = Router();

// ---------------------------------------------------------------------------
// FR-10 — status lookup
// ---------------------------------------------------------------------------

vehiclesRouter.get(
  '/status',
  asyncHandler(async (req, res) => {
    const compact = optionalPlate(req.query.plate);
    if (!compact) {
      throw ApiError.badRequest('Enter a valid Pakistani number plate, for example LHR-1234.', [
        { field: 'plate', message: 'Enter a valid Pakistani number plate.' },
      ]);
    }

    // Two parallel lookups rather than a join: the watchlist is authoritative
    // for STOLEN and the registry for everything else, so a citizen report must
    // win even while the registry still shows the plate as registered.
    const [registry, watchlist] = await Promise.all([
      prisma.vehicleRegistry.findUnique({ where: { plate: compact } }),
      prisma.plateWatchlist.findFirst({
        where: { plate: compact, isActive: true },
        orderBy: { createdAt: 'desc' },
      }),
    ]);

    ok(
      res,
      buildVehicleStatus({
        display: displayPlate(compact) ?? compact,
        registry,
        watchlist,
      }),
    );
  }),
);

// ---------------------------------------------------------------------------
// FR-14 — monitored vehicles
// ---------------------------------------------------------------------------

/**
 * Aggregate per-plate detection counts in three grouped queries regardless of
 * how many vehicles the citizen has registered.
 */
async function detectionStatsFor(plates: string[]) {
  const empty = { counts: new Map<string, number>(), alerts: new Map<string, number>(), last: new Map<string, Date>() };
  if (plates.length === 0) return empty;

  const [counts, alerts, latest] = await Promise.all([
    prisma.detection.groupBy({
      by: ['plate'],
      where: { plate: { in: plates } },
      _count: { _all: true },
    }),
    prisma.detection.groupBy({
      by: ['plate'],
      where: { plate: { in: plates }, isAlert: true },
      _count: { _all: true },
    }),
    prisma.detection.groupBy({
      by: ['plate'],
      where: { plate: { in: plates } },
      _max: { capturedAt: true },
    }),
  ]);

  return {
    counts: new Map(counts.map((row) => [row.plate, row._count._all])),
    alerts: new Map(alerts.map((row) => [row.plate, row._count._all])),
    last: new Map(
      latest
        .filter((row): row is typeof row & { _max: { capturedAt: Date } } => row._max.capturedAt !== null)
        .map((row) => [row.plate, row._max.capturedAt]),
    ),
  };
}

vehiclesRouter.get(
  '/mine',
  requireAuth,
  asyncHandler(async (req, res) => {
    const userId = currentUserId(req);

    const vehicles = await prisma.vehicle.findMany({
      where: { userId },
      orderBy: [{ isPrimary: 'desc' }, { createdAt: 'desc' }],
    });

    const stats = await detectionStatsFor(vehicles.map((v) => v.plate));

    ok(res, {
      vehicles: vehicles.map((vehicle) =>
        serializeVehicle({
          ...vehicle,
          detectionCount: stats.counts.get(vehicle.plate) ?? 0,
          alertCount: stats.alerts.get(vehicle.plate) ?? 0,
          lastDetectedAt: stats.last.get(vehicle.plate) ?? null,
        }),
      ),
      total: vehicles.length,
    });
  }),
);

/**
 * POST /vehicles — register a vehicle for ANPR monitoring.
 *
 * Only the plate is required; everything else is optional in the app and here,
 * because an incomplete record still gets matched by cameras and a record the
 * citizen could not complete is useless.
 *
 * The response nests the vehicle under `vehicle` as well as exposing it flat —
 * `add-vehicle.jsx` reads `vehicle?.vehicle?.id ?? vehicle?.id`.
 */
vehiclesRouter.post(
  '/',
  requireAuth,
  evidenceUpload(UPLOAD_FIELDS.photos, UPLOAD_FIELDS.vehiclePhoto),
  asyncHandler(async (req, res) => {
    const userId = currentUserId(req);
    const { compact, display } = parsePlate(optionalText(req, 'plate'));

    const duplicate = await prisma.vehicle.findUnique({
      where: { userId_plate: { userId, plate: compact } },
      select: { id: true },
    });
    if (duplicate) {
      throw ApiError.conflict('That vehicle is already on your monitoring list.', [
        { field: 'plate', message: 'You are already monitoring this plate.' },
      ]);
    }

    const wantsPrimary = optionalText(req, 'isPrimary')?.toLowerCase() === 'true';
    const existingCount = await prisma.vehicle.count({ where: { userId } });
    // The first vehicle a citizen adds is primary whether they asked or not;
    // otherwise the list has no obvious default.
    const makePrimary = wantsPrimary || existingCount === 0;

    const photos = [
      ...filesFor(req, UPLOAD_FIELDS.photos),
      ...filesFor(req, UPLOAD_FIELDS.vehiclePhoto),
    ];

    // Demoting the incumbent inside the transaction is what stops two concurrent
    // requests from both ending up primary.
    const vehicle = await prisma.$transaction(async (tx) => {
      if (makePrimary) {
        await tx.vehicle.updateMany({
          where: { userId, isPrimary: true },
          data: { isPrimary: false },
        });
      }
      return tx.vehicle.create({
        data: {
          userId,
          plate: compact,
          displayPlate: display,
          make: optionalText(req, 'make'),
          model: optionalText(req, 'model'),
          color: optionalText(req, 'color'),
          year: optionalYear(req, 'yearOfManufacture'),
          chassisNumber: optionalText(req, 'chassisNumber')?.toUpperCase(),
          nickname: optionalText(req, 'nickname'),
          isPrimary: makePrimary,
          monitoringStatus: MONITORING_STATUS.ACTIVE,
          photoUrl: photos[0] ? toStoredFile(photos[0]).url : null,
        },
      });
    });

    // The app shows this note immediately after registering, so it reflects the
    // real watchlist state rather than assuming the plate is clear.
    const flagged = await prisma.plateWatchlist.findFirst({
      where: { plate: compact, isActive: true },
      select: { id: true },
    });

    created(res, {
      vehicle: serializeVehicle(vehicle),
      monitoring: {
        status: vehicle.monitoringStatus,
        plate: vehicle.displayPlate,
        plateStatus: flagged ? VEHICLE_STATUS.STOLEN : VEHICLE_STATUS.REGISTERED,
        note: flagged
          ? 'This plate is on the IVVSP watchlist. Every sighting will raise an alert.'
          : 'We will notify you whenever this plate is read by an IVVSP camera.',
      },
      media: photos.map((file) => toMediaRow(file, MEDIA_TYPE.PHOTO)),
    });
  }),
);

/**
 * GET /vehicles/detections — ANPR history for one monitored vehicle.
 *
 * Addressable by `vehicleId` or by `plate`: `add-vehicle.jsx` navigates here
 * straight after creating a vehicle and has the new row's id, while the vehicles
 * tab always has both.
 */
vehiclesRouter.get(
  '/detections',
  requireAuth,
  asyncHandler(async (req, res) => {
    const userId = currentUserId(req);

    // Query string, not `optionalText(req, ...)` — that helper reads
    // `req.body`, which is always undefined on a GET, so a `vehicleId` passed as
    // a query parameter would silently resolve to nothing and every lookup would
    // 400 with "specify which vehicle".
    const vehicleId = typeof req.query.vehicleId === 'string' ? req.query.vehicleId.trim() : undefined;

    let plate = optionalPlate(req.query.plate);

    if (vehicleId) {
      const vehicle = await prisma.vehicle.findFirst({
        // Scoped to `userId` on purpose: a guessed vehicle id must not expose
        // another citizen's monitored plate.
        where: { id: vehicleId, userId },
        select: { plate: true, displayPlate: true },
      });
      if (!vehicle) throw ApiError.notFound('That vehicle is not on your list.');
      plate = vehicle.plate;
    }

    if (!plate) {
      throw ApiError.badRequest('Specify which vehicle to show detections for.');
    }

    // The plate path is scoped too, for the same reason: `Detection` rows are
    // ANPR surveillance records (exact coordinates, timestamps, snapshot
    // images) and must only be readable for a plate the citizen is actually
    // monitoring. Without this, any signed-in account could enumerate sightings
    // of any vehicle in the country by stepping through plates.
    const monitored = await prisma.vehicle.count({ where: { userId, plate } });
    if (monitored === 0) {
      throw ApiError.notFound('You are not monitoring that vehicle.');
    }

    const compact = plate;

    const page = Math.max(1, Number(req.query.page) || 1);
    const limit = Math.min(100, Math.max(1, Number(req.query.limit) || 25));

    const [detections, total] = await Promise.all([
      prisma.detection.findMany({
        where: { plate: compact },
        orderBy: { capturedAt: 'desc' },
        skip: (page - 1) * limit,
        take: limit,
      }),
      prisma.detection.count({ where: { plate: compact } }),
    ]);

    ok(res, {
      detections: detections.map(serializeDetection),
      total,
      page,
      limit,
      hasMore: page * limit < total,
    });
  }),
);
