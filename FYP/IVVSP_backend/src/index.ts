/**
 * Process entry point.
 *
 * Shutdown is explicit rather than left to the default SIGINT behaviour: an
 * unclosed Prisma connection leaves the SQLite file locked, and the next `npm
 * run dev` fails with "database is locked" until the stale handle is released.
 */

import { createApp, uploadsPath } from './app.js';
import { env } from './config/env.js';
import { prisma } from './lib/prisma.js';

const app = createApp();

const server = app.listen(env.port, () => {
  console.log(`\n  IVVSP backend listening on http://localhost:${env.port}`);
  console.log(`  API base      http://localhost:${env.port}/api`);
  console.log(`  Health        http://localhost:${env.port}/api/health`);
  console.log(`  Uploads       ${uploadsPath()} (served at ${env.uploads.publicPath})`);
  console.log(`  Environment   ${env.nodeEnv}`);
  if (!env.isProduction && env.exposeDevOtp) {
    console.log('\n  NOTE: OTP codes are returned in the login response (development only).');
  }
  console.log('');
});

/** Close the listener, then the database, then exit. */
async function shutdown(signal: string): Promise<void> {
  console.log(`\n[${signal}] shutting down…`);
  const forceExit = setTimeout(() => {
    console.error('[shutdown] took too long — forcing exit');
    process.exit(1);
  }, 10_000);
  forceExit.unref();

  try {
    await new Promise<void>((resolve) => server.close(() => resolve()));
    await prisma.$disconnect();
    clearTimeout(forceExit);
    console.log('[shutdown] complete');
    process.exit(0);
  } catch (error) {
    console.error('[shutdown] failed', error);
    process.exit(1);
  }
}

process.on('SIGINT', () => void shutdown('SIGINT'));
process.on('SIGTERM', () => void shutdown('SIGTERM'));

process.on('unhandledRejection', (reason) => {
  // Log loudly but keep serving: one bad request must not take the API down.
  console.error('[unhandledRejection]', reason);
});

process.on('uncaughtException', (error) => {
  // An uncaught exception leaves the process in an unknown state. Log it and
  // shut down cleanly so the supervisor restarts a healthy instance.
  console.error('[uncaughtException]', error);
  void shutdown('uncaughtException');
});