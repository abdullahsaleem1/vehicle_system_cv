/**
 * Prisma client singleton.
 *
 * `tsx watch` re-imports modules on every save. Without caching the client on
 * `globalThis`, each reload would open a new connection pool and SQLite would
 * eventually refuse to open a file, with an error that points nowhere near the
 * cause.
 */

import { PrismaClient } from '@prisma/client';
import { env } from '../config/env.js';

const globalForPrisma = globalThis as unknown as { prisma?: PrismaClient };

export const prisma =
  globalForPrisma.prisma ??
  new PrismaClient({
    log: env.nodeEnv === 'development' ? ['warn', 'error'] : ['error'],
  });

if (env.nodeEnv !== 'production') {
  globalForPrisma.prisma = prisma;
}