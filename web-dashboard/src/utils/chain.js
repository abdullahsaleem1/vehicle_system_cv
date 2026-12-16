import { sha256 } from './sha256';

// Tamper-evident audit chain: each entry hashes its own content plus the previous entry's hash.
export const chainHash = (e) =>
  sha256([e.seq, e.ts, e.userId, e.role, e.zoneId, e.action, e.resource, e.details, e.prevHash].join('|')).slice(0, 24);

export const verifyChain = (logsNewestFirst) => {
  const logs = [...logsNewestFirst].sort((a, b) => a.seq - b.seq);
  let prev = 'GENESIS';
  for (const e of logs) {
    if (e.prevHash !== prev || chainHash(e) !== e.hash) return { ok: false, brokenAt: e.id };
    prev = e.hash;
  }
  return { ok: true, count: logs.length };
};
