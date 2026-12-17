/**
 * Express application.
 *
 * Kept separate from `index.ts` so tests and the smoke script can mount the app
 * without opening a listening socket.
 */

import path from 'node:path';
import cors from 'cors';
import express, { type Express } from 'express';
import morgan from 'morgan';

import { env } from './config/env.js';
import { errorHandler, notFoundHandler } from './middleware/error.js';
import { advisoriesRouter, incidentsRouter } from './routes/advisories.routes.js';
import { authRouter } from './routes/auth.routes.js';
import { healthRouter } from './routes/health.routes.js';
import { phoneVerificationRouter } from './routes/phone-verification.routes.js';
import { complaintsRouter, platesRouter, reportsRouter } from './routes/reports.routes.js';
import { vehiclesRouter } from './routes/vehicles.routes.js';

export function createApp(): Express {
  const app = express();

  // Behind a reverse proxy in production, `req.ip` must come from
  // X-Forwarded-For or every audit row records the proxy's address.
  app.set('trust proxy', 1);
  app.disable('x-powered-by');

  app.use(
    cors({
      origin: env.corsOrigin === '*' ? true : env.corsOrigin.split(',').map((o) => o.trim()),
      credentials: true,
    }),
  );

  if (env.nodeEnv !== 'test') {
    app.use(morgan(env.nodeEnv === 'production' ? 'combined' : 'dev'));
  }

  // Uploads are multipart and are parsed by their own route-level middleware,
  // so this JSON limit only applies to the small auth/JSON bodies.
  app.use(express.json({ limit: '256kb' }));
  app.use(express.urlencoded({ extended: true, limit: '256kb' }));

  // Uploaded evidence. Immutable, one year, and deliberately not indexable —
  // these are citizen documents that must not end up in a search engine.
  app.use(
    env.uploads.publicPath,
    express.static(env.uploads.dir, {
      index: false,
      dotfiles: 'deny',
      maxAge: '1y',
      immutable: true,
      fallthrough: true,
    }),
  );

  app.use('/api/health', healthRouter);
  app.use('/api/auth', phoneVerificationRouter); // send-code, verify-code
  app.use('/api/auth', authRouter);

  // Everything past this point handles citizen data and requires a token,
  // except the two open FR-10/FR-11 lookups mounted inside their routers.
  app.use('/api/vehicles', vehiclesRouter);
  app.use('/api/advisories', advisoriesRouter);
  app.use('/api/incidents', incidentsRouter);
  app.use('/api/reports', reportsRouter);
  app.use('/api/plates', platesRouter);
  app.use('/api/complaints', complaintsRouter);

  app.use(notFoundHandler);
  app.use(errorHandler);

  return app;
}

/** Static-path helper so `index.ts` can log where uploads land. */
export function uploadsPath(): string {
  return path.resolve(env.uploads.dir);
}