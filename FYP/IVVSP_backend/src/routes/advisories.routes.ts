/**
 * Traffic advisories and aggregated incident density (FR-11).
 *
 *   GET /advisories          list, filterable by city / zone / severity
 *   GET /incidents/summary   per-zone incident counts
 *
 * Both endpoints are unauthenticated: an advisory about flooding in Gulshan is
 * useful to anyone, signed in or not, and gating it would buy nothing.
 *
 * `IncidentSummary` is deliberately separate from `Advisory`. An advisory is a
 * statement IVVSP has made; the summary is an aggregate computed from report
 * data with no citizen identifiers in it. They have different lifetimes and
 * different provenance, so they are different resources.
 */

import { Router } from 'express';
import { Prisma } from '@prisma/client';

import { asyncHandler, ok } from '../lib/http.js';
import { prisma } from '../lib/prisma.js';
import { serializeAdvisory, serializeIncidentSummary } from '../lib/serialize.js';
import { SEVERITY } from '../lib/enums.js';

export const advisoriesRouter = Router();
export const incidentsRouter = Router();

/** Severities ordered most to least urgent, for `?minSeverity=`. */
const SEVERITY_RANK: Record<string, number> = {
  LOW: 1,
  MEDIUM: 2,
  HIGH: 3,
  CRITICAL: 4,
};

advisoriesRouter.get(
  '/',
  asyncHandler(async (req, res) => {
    const city = typeof req.query.city === 'string' ? req.query.city : undefined;
    const zone = typeof req.query.zone === 'string' ? req.query.zone : undefined;
    const severity = typeof req.query.severity === 'string' ? req.query.severity : undefined;
    const limit = Math.min(100, Math.max(1, Number(req.query.limit) || 50));

    const where: Prisma.AdvisoryWhereInput = {};

    if (city) where.city = city;
    if (zone) where.zone = zone;
    if (severity) where.severity = severity;

    // `minSeverity` is what the app's filter row actually needs — "show me
    // anything serious" — and expressing it as an enum comparison would be
    // provider-specific, so it is applied as a rank filter in memory after the
    // rows are fetched.
    const minSeverity = typeof req.query.minSeverity === 'string' ? req.query.minSeverity : undefined;
    if (minSeverity && SEVERITY_RANK[minSeverity]) {
      const floor = SEVERITY_RANK[minSeverity];
      where.severity = { in: Object.keys(SEVERITY_RANK).filter((s) => SEVERITY_RANK[s] >= floor) };
    }

    const advisories = await prisma.advisory.findMany({
      where,
      orderBy: [{ publishedAt: 'desc' }],
      take: limit,
    });

    // Expired advisories are hidden rather than deleted so the audit trail
    // survives, but a citizen must never be shown a flood warning from last year.
    const now = new Date();
    const active = advisories.filter(
      (advisory) => !advisory.expiresAt || advisory.expiresAt.getTime() > now.getTime(),
    );

    ok(res, {
      advisories: active.map(serializeAdvisory),
      total: active.length,
      filters: { city: city ?? null, zone: zone ?? null, severity: severity ?? null },
    });
  }),
);

incidentsRouter.get(
  '/summary',
  asyncHandler(async (req, res) => {
    const city = typeof req.query.city === 'string' ? req.query.city : undefined;
    const zone = typeof req.query.zone === 'string' ? req.query.zone : undefined;

    const where: Prisma.IncidentSummaryWhereInput = {};
    if (city) where.city = city;
    if (zone) where.zone = zone;

    const summaries = await prisma.incidentSummary.findMany({
      where,
      orderBy: { incidentCount: 'desc' },
      take: 50,
    });

    if (summaries.length === 0) {
      // An unknown zone is a normal outcome, not an error — the app renders the
      // summary block only when there is data, and its absence is not a failure.
      ok(res, {
        city: city ?? null,
        zone: zone ?? null,
        totalIncidents: 0,
        level: SEVERITY.LOW,
        periodLabel: 'Last 30 days',
        trend: 'STABLE',
        topCategory: null,
        snapshotDate: new Date().toISOString(),
        zones: [],
      });
      return;
    }

    // The headline figures come from the busiest zone so the summary block the
    // app renders is never an average of averages.
    const headline = summaries[0];

    ok(res, {
      ...serializeIncidentSummary(headline),
      zones: summaries.map(serializeIncidentSummary),
    });
  }),
);