/**
 * Liveness probe.
 *
 * `GET /api/health` is the one endpoint the app and the smoke test both rely on
 * to tell "the server is not running" apart from "the database is unreachable",
 * so it reports the database state explicitly rather than returning 200
 * unconditionally.
 */

import { Router } from 'express';

import { asyncHandler } from '../lib/http.js';
import { prisma } from '../lib/prisma.js';

export const healthRouter = Router();

const startedAt = Date.now();

healthRouter.get(
  '/',
  asyncHandler(async (_req, res) => {
    let database = 'down';
    try {
      await prisma.$queryRaw`SELECT 1`;
      database = 'up';
    } catch {
      database = 'down';
    }

    // 503 when the database is unreachable: an orchestrator needs to stop
    // routing traffic here, and a 200 would keep it doing so.
    res.status(database === 'up' ? 200 : 503).json({
      success: database === 'up',
      data: {
        status: database === 'up' ? 'ok' : 'degraded',
        service: 'ivvsp-backend',
        database,
        uptimeSeconds: Math.round((Date.now() - startedAt) / 1000),
        timestamp: new Date().toISOString(),
      },
    });
  }),
);