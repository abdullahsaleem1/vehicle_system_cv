// In-browser "backend": all domain data + business rules. Persisted to localStorage so the demo survives refreshes.
// Every mutating action writes to the tamper-evident audit chain (FR-08) and raises notifications where relevant.
import { create } from 'zustand';
import { persist } from 'zustand/middleware';
import { buildSeed } from '../data/seed';
import { generateDetection, VEHICLES } from '../data/detectionGen';
import { chainHash } from '../utils/chain';
import { hashPassword } from '../utils/sha256';
import { ALERT_ESCALATION_MIN, USE_MOCK_DATA } from '../config';
import { DEFAULT_PERMISSIONS } from '../data/constants';
import { normalizePlate, isValidPlate } from '../utils/format';
import useAuthStore from './authStore';

const pad = (n, w) => String(n).padStart(w, '0');
const DAY = 86400000;

const actor = () => {
  const u = useAuthStore.getState().user;
  return u ? { id: u.id, name: u.name, role: u.role, zoneId: u.zoneId || null } : { id: 'system', name: 'System', role: 'system', zoneId: null };
};

// Small helper that batches id generation, audit entries and notifications for one state update.
const ctx = (s) => {
  const seq = { ...s.seq };
  let logs = s.auditLogs;
  let notifs = s.notifications;
  const nid = (k) => { seq[k] = (seq[k] || 0) + 1; return seq[k]; };
  const log = (action, resource, details, zoneId, by) => {
    const a = by || actor();
    const n = nid('audit');
    const e = {
      id: `LOG-${pad(n, 5)}`, seq: n, ts: Date.now(), userId: a.id, userName: a.name, role: a.role,
      zoneId: zoneId ?? a.zoneId ?? null, action, resource, details, ip: `10.0.${(n % 7) + 1}.${(n * 13) % 250 + 2}`,
      prevHash: logs[0]?.hash || 'GENESIS',
    };
    e.hash = chainHash(e);
    logs = [e, ...logs].slice(0, 3000);
  };
  const notify = (n) => {
    notifs = [{ id: `NT-${nid('notif')}`, ts: Date.now(), readBy: [], ...n }, ...notifs].slice(0, 200);
  };
  const done = (patch) => ({ ...patch, seq, auditLogs: logs, notifications: notifs });
  return { nid, log, notify, done };
};

const userName = (s, id) => s.users.find((u) => u.id === id)?.name || id || 'Unassigned';
const tlEntry = (by, action, detail = '') => ({ id: `${Date.now()}-${Math.random().toString(36).slice(2, 6)}`, at: Date.now(), by, action, detail });

// ---- core ingestion rules (alerts from detections). Used by the mock engine and by edge-cache sync. ----
const applyDetection = (s, c, det) => {
  const zone = s.zones.find((z) => z.id === det.zoneId);
  const watch = det.plate
    ? s.watchlist.find((w) => w.plate === det.plate && w.status === 'Active' && (!w.expiresAt || w.expiresAt > Date.now()))
    : null;
  const candidates = [];
  if (watch) candidates.push(watch.reason === 'Stolen'
    ? { type: 'stolen', severity: 'high', reason: 'Reported stolen' }
    : { type: 'watchlist', severity: 'high', reason: `Watchlist hit (${watch.reason})` });
  if (det.clone) candidates.push({ type: 'clone', severity: 'high', reason: 'Clone plate suspected: colour/body type differs from earlier sighting' });
  if (zone && det.speed > zone.thresholds.speedLimit * 1.25) candidates.push({ type: 'speed', severity: 'medium', reason: `Speed anomaly: ${det.speed} km/h in a ${zone.thresholds.speedLimit} km/h zone` });
  if (det.anomaly) candidates.push({ type: 'anomaly', severity: 'low', reason: det.anomaly });

  let alerts = s.alerts;
  let alertId = null;
  candidates.forEach((cd) => {
    const dup = alerts.find((a) => a.plate === det.plate && a.type === cd.type && Date.now() - a.ts < 3 * 60000);
    if (dup) return;
    const n = c.nid('alert');
    const id = `ALT-${pad(n, 4)}`;
    alertId = alertId || id;
    alerts = [{
      id, ts: det.ts, type: cd.type, severity: cd.severity, status: 'New', plate: det.plate, zoneId: det.zoneId, cameraId: det.cameraId,
      reason: cd.reason, detectionId: det.id, color: det.color, vehicleType: det.type, caseId: null,
      history: [{ at: det.ts, by: 'System', action: 'Alert raised' }],
    }, ...alerts];
    if (cd.severity !== 'low') {
      c.notify({
        type: 'alert', title: `${cd.severity === 'high' ? 'High-severity alert' : 'Alert'}: ${det.plate}`,
        body: `${cd.reason} (${det.cameraId}, ${zone?.name || det.zoneId})`, link: 'alerts',
        audience: { roles: ['super_admin', 'zone_admin'], zoneId: det.zoneId },
      });
    }
    if (watch?.officerId && cd.severity === 'high') {
      c.notify({ type: 'alert', title: `Watchlist plate detected: ${det.plate}`, body: `${det.cameraId}, ${zone?.name}`, link: 'cases', audience: { roles: ['officer'], userId: watch.officerId } });
    }
  });
  const detection = { ...det, watchlistHit: !!watch, alertId };
  return { detection, alerts: alerts.slice(0, 1500) };
};

// Backend mode starts empty: everything comes from the API after sign-in (services/dataService.loadAllData).
const emptyState = () => ({
  zones: [], cameras: [], users: [], watchlist: [], alerts: [], detections: [], cases: [], reports: [], auditLogs: [],
  consents: [], notifications: [], edgeBuffer: {}, seq: {},
  settings: {
    retention: { detections: 90, caseExtraDays: 180, reports: 365 },
    anonymization: { cnic: true, phone: true, citizenName: false },
    permissions: JSON.parse(JSON.stringify(DEFAULT_PERMISSIONS)), lastPurge: null,
  },
});

// Demo starting state: the seed plus some older records so the 90-day purge (NFR-25) has something real to act on.
const initial = () => {
  if (!USE_MOCK_DATA) return emptyState();
  const seed = buildSeed();
  const old = Array.from({ length: 14 }, (_, i) => {
    const cam = seed.cameras[i % 11];
    const zone = seed.zones.find((z) => z.id === cam.zoneId);
    const d = generateDetection(cam, zone, { ts: Date.now() - (95 + i * 3) * DAY });
    d.clone = false; d.anomaly = null; d.confidence = Math.max(0.8, d.confidence);
    return d;
  });
  old.slice(0, 3).forEach((d) => seed.cases[2].linkedDetectionIds.push(d.id));
  seed.detections = [...seed.detections, ...old];
  return seed;
};

// Collections that can be loaded from / reconciled with the backend (USE_MOCK_DATA = false).
export const COLLECTIONS = ['zones', 'cameras', 'detections', 'alerts', 'cases', 'reports', 'watchlist', 'users', 'auditLogs', 'consents', 'notifications'];
const LIMITS = { detections: 700, alerts: 1500, auditLogs: 3000, notifications: 200 };

const useDataStore = create(
  persist(
    (set, get) => ({
      ...initial(),
      sync: { status: 'idle', error: null, at: null }, // backend load state (not persisted)

      // ------------------------------------------------------------------ backend reconciliation (raw setters)
      setSync: (patch) => set((s) => ({ sync: { ...s.sync, ...patch } })),
      replaceCollection: (key, items) => set({ [key]: Array.isArray(items) ? items.slice(0, LIMITS[key] || items.length) : items }),
      setSettings: (settings) => set((s) => ({ settings: { ...s.settings, ...settings } })),
      upsertItem: (key, item) => set((s) => {
        if (!item || item.id == null) return {};
        const exists = s[key].some((x) => x.id === item.id);
        const list = exists ? s[key].map((x) => (x.id === item.id ? { ...x, ...item } : x)) : [item, ...s[key]];
        return { [key]: list.slice(0, LIMITS[key] || list.length) };
      }),
      removeItem: (key, id) => set((s) => ({ [key]: s[key].filter((x) => x.id !== id) })),

      // Socket.io intake: the backend has already applied the business rules; raise the in-app notification only.
      receiveAlert: (a) => set((s) => {
        const c = ctx(s);
        const exists = s.alerts.some((x) => x.id === a.id);
        if (!exists && a.severity !== 'low') {
          const zone = s.zones.find((z) => z.id === a.zoneId);
          c.notify({ type: 'alert', title: `${a.severity === 'high' ? 'High-severity alert' : 'Alert'}: ${a.plate || 'unknown plate'}`, body: `${a.reason} (${a.cameraId || ''}${zone ? `, ${zone.name}` : ''})`, link: 'alerts', audience: { roles: ['super_admin', 'zone_admin'], zoneId: a.zoneId } });
        }
        const alerts = exists ? s.alerts.map((x) => (x.id === a.id ? { ...x, ...a } : x)) : [a, ...s.alerts];
        return c.done({ alerts: alerts.slice(0, 1500) });
      }),
      receiveCameraStatus: (id, patch) => set((s) => {
        const cam = s.cameras.find((x) => x.id === id);
        if (!cam) return {};
        const c = ctx(s);
        if (patch.status === 'offline' && cam.status !== 'offline') {
          c.notify({ type: 'device', title: `Camera offline: ${cam.name}`, body: cam.isEdge ? `${id}: edge AI is caching detections locally` : `${id}: no detections until it reconnects`, link: 'live-monitor', audience: { roles: ['super_admin', 'zone_admin'], zoneId: cam.zoneId } });
        }
        return c.done({ cameras: s.cameras.map((x) => (x.id === id ? { ...x, ...patch } : x)) });
      }),

      // ------------------------------------------------------------------ detections
      addDetection: (det) => set((s) => ({
        detections: [det, ...s.detections].slice(0, 700),
        cameras: s.cameras.map((c) => (c.id === det.cameraId ? { ...c, lastSeen: Date.now() } : c)),
      })),
      ingestDetection: (det) => set((s) => {
        const c = ctx(s);
        const { detection, alerts } = applyDetection(s, c, det);
        return c.done({
          detections: [detection, ...s.detections].slice(0, 700),
          alerts,
          cameras: s.cameras.map((cam) => (cam.id === det.cameraId ? { ...cam, lastSeen: Date.now() } : cam)),
        });
      }),
      bufferEdgeDetection: (camId, det) => set((s) => {
        const buf = [...(s.edgeBuffer[camId] || []), det].slice(-100);
        return {
          edgeBuffer: { ...s.edgeBuffer, [camId]: buf },
          cameras: s.cameras.map((c) => (c.id === camId ? { ...c, edgeCache: buf.length } : c)),
        };
      }),
      addAlertRaw: (a) => set((s) => ({ alerts: [a, ...s.alerts].slice(0, 1500) })),
      updateCameraRaw: (id, patch) => set((s) => ({ cameras: s.cameras.map((c) => (c.id === id ? { ...c, ...patch } : c)) })),

      // ------------------------------------------------------------------ alerts
      patchAlert: (id, fn, logSpec, extra) => set((s) => {
        const c = ctx(s);
        const a = s.alerts.find((x) => x.id === id);
        if (!a) return {};
        const next = fn(a);
        if (logSpec) c.log(logSpec[0], id, logSpec[1], a.zoneId);
        if (extra) extra(c, a);
        return c.done({ alerts: s.alerts.map((x) => (x.id === id ? next : x)) });
      }),
      ackAlert: (id) => {
        const me = actor();
        get().patchAlert(id, (a) => ({ ...a, status: 'Acknowledged', ackBy: me.id, ackAt: Date.now(), history: [...a.history, { at: Date.now(), by: me.name, action: 'Acknowledged' }] }), ['ALERT_ACK', 'Alert acknowledged']);
      },
      escalateAlert: (id, auto = false) => {
        const me = auto ? { id: 'system', name: 'System' } : actor();
        get().patchAlert(id, (a) => ({ ...a, status: 'Escalated', escalatedAt: Date.now(), history: [...a.history, { at: Date.now(), by: me.name, action: auto ? `Auto-escalated (unacknowledged > ${ALERT_ESCALATION_MIN} min)` : 'Escalated to senior admin' }] }),
          ['ALERT_ESCALATE', auto ? `Auto-escalated after ${ALERT_ESCALATION_MIN} min` : 'Escalated manually'],
          (c, a) => c.notify({ type: 'alert', title: `Escalated alert: ${a.plate}`, body: `${a.reason} (${a.zoneId})`, link: 'alerts', audience: { roles: ['super_admin'] } }));
      },
      dismissAlert: (id, reason) => {
        const me = actor();
        get().patchAlert(id, (a) => ({ ...a, status: 'Closed', closedReason: reason, history: [...a.history, { at: Date.now(), by: me.name, action: `Dismissed: ${reason}` }] }), ['ALERT_DISMISS', `Dismissed (${reason})`]);
      },
      autoEscalate: () => {
        const due = get().alerts.filter((a) => a.status === 'New' && Date.now() - a.ts > ALERT_ESCALATION_MIN * 60000);
        due.forEach((a) => get().escalateAlert(a.id, true));
      },

      // ------------------------------------------------------------------ cases
      createCase: (data) => {
        let id;
        set((s) => {
          const c = ctx(s);
          const n = c.nid('case');
          id = `CASE-${pad(n, 3)}`;
          const me = actor();
          const assigned = data.assignedTo || null;
          const tl = [tlEntry(me.name, 'Case created', data.source || '')];
          if (assigned) tl.push(tlEntry(me.name, 'Assigned', `Assigned to ${userName(s, assigned)}`));
          const nc = {
            id, title: data.title, type: data.type, description: data.description || '', priority: data.priority || 'Medium', status: 'Open',
            zoneId: data.zoneId, createdBy: me.id, createdAt: Date.now(), assignedTo: assigned,
            linkedAlertIds: data.linkedAlertIds || [], linkedReportIds: data.linkedReportIds || [], linkedDetectionIds: data.linkedDetectionIds || [],
            evidence: [], notes: [], timeline: tl, resolution: '',
          };
          c.log('CASE_CREATE', id, `Created case "${data.title}"`, data.zoneId);
          if (assigned) {
            c.log('CASE_ASSIGN', id, `Assigned to ${userName(s, assigned)}`, data.zoneId);
            c.notify({ type: 'case', title: `New case assigned: ${id}`, body: data.title, link: `cases/${id}`, audience: { roles: ['officer'], userId: assigned } });
          }
          const alerts = s.alerts.map((a) => (nc.linkedAlertIds.includes(a.id) ? { ...a, caseId: id, history: [...a.history, { at: Date.now(), by: me.name, action: `Linked to ${id}` }] } : a));
          const reports = s.reports.map((r) => (nc.linkedReportIds.includes(r.id) ? { ...r, status: 'Linked to Case', caseId: id } : r));
          return c.done({ cases: [nc, ...s.cases], alerts, reports });
        });
        return id;
      },
      patchCase: (id, fn, logSpec, extra) => set((s) => {
        const c = ctx(s);
        const cs = s.cases.find((x) => x.id === id);
        if (!cs) return {};
        const next = fn(cs, s);
        if (logSpec) c.log(logSpec[0], id, logSpec[1], cs.zoneId);
        if (extra) extra(c, cs, s);
        return c.done({ cases: s.cases.map((x) => (x.id === id ? next : x)) });
      }),
      assignCase: (id, officerId) => {
        const me = actor();
        get().patchCase(id, (cs, s) => ({ ...cs, assignedTo: officerId, status: cs.status === 'Re-opened' ? 'Open' : cs.status, timeline: [...cs.timeline, tlEntry(me.name, 'Assigned', `Assigned to ${userName(s, officerId)}`)] }),
          ['CASE_ASSIGN', `Assigned to ${userName(get(), officerId)}`],
          (c, cs) => c.notify({ type: 'case', title: `New case assigned: ${id}`, body: cs.title, link: `cases/${id}`, audience: { roles: ['officer'], userId: officerId } }));
      },
      startCase: (id) => {
        const me = actor();
        get().patchCase(id, (cs) => ({ ...cs, status: 'In Progress', timeline: [...cs.timeline, tlEntry(me.name, 'Status changed', `${cs.status} -> In Progress`)] }), ['CASE_STATUS', 'Open -> In Progress']);
      },
      submitReview: (id) => {
        const me = actor();
        get().patchCase(id, (cs) => ({ ...cs, status: 'Under Review', timeline: [...cs.timeline, tlEntry(me.name, 'Submitted for review')] }), ['CASE_STATUS', 'In Progress -> Under Review'],
          (c, cs) => c.notify({ type: 'case', title: `Case ready for review: ${id}`, body: cs.title, link: `cases/${id}`, audience: { roles: ['super_admin'] } }));
      },
      closeCase: (id, resolution) => {
        const me = actor();
        get().patchCase(id, (cs) => ({ ...cs, status: 'Closed', resolution, closedAt: Date.now(), timeline: [...cs.timeline, tlEntry(me.name, 'Closed', resolution)] }), ['CASE_CLOSE', 'Closed with resolution notes'],
          (c, cs) => c.notify({ type: 'case', title: `Case closed: ${id}`, body: cs.title, link: `cases/${id}`, audience: { roles: ['zone_admin'], zoneId: cs.zoneId } }));
        set((s) => ({ alerts: s.alerts.map((a) => (a.caseId === id && a.status !== 'Closed' ? { ...a, status: 'Closed', closedReason: 'Case closed' } : a)) }));
      },
      rejectCase: (id, reason) => {
        const me = actor();
        get().patchCase(id, (cs) => ({ ...cs, status: 'Open', timeline: [...cs.timeline, tlEntry(me.name, 'Returned for rework', reason)] }), ['CASE_REJECT', `Returned for rework: ${reason}`],
          (c, cs) => cs.assignedTo && c.notify({ type: 'case', title: `Case returned: ${id}`, body: reason, link: `cases/${id}`, audience: { roles: ['officer'], userId: cs.assignedTo } }));
      },
      reopenCase: (id, reason) => {
        const me = actor();
        get().patchCase(id, (cs) => ({ ...cs, status: 'Re-opened', timeline: [...cs.timeline, tlEntry(me.name, 'Re-opened', reason)] }), ['CASE_REOPEN', `Re-opened: ${reason}`]);
      },
      addCaseNote: (id, text) => {
        const me = actor();
        set((s) => {
          const c = ctx(s);
          const cs = s.cases.find((x) => x.id === id);
          if (!cs) return {};
          c.log('CASE_NOTE', id, 'Added investigation note', cs.zoneId);
          return c.done({ cases: s.cases.map((x) => (x.id === id ? { ...x, notes: [...x.notes, { id: `n${c.nid('note')}`, by: me.id, at: Date.now(), text }] } : x)) });
        });
      },
      addEvidence: (id, ev) => {
        const me = actor();
        set((s) => {
          const c = ctx(s);
          const cs = s.cases.find((x) => x.id === id);
          if (!cs) return {};
          const e = { ...ev, id: `EV-${pad(c.nid('evidence'), 3)}`, addedBy: me.id, addedAt: Date.now() };
          c.log('EVIDENCE_ADD', id, `Added evidence ${e.name || e.refId} (${e.refType})`, cs.zoneId);
          return c.done({ cases: s.cases.map((x) => (x.id === id ? {
            ...x, evidence: [...x.evidence, e],
            linkedDetectionIds: e.refType === 'detection' ? [...new Set([...x.linkedDetectionIds, e.refId])] : x.linkedDetectionIds,
            linkedReportIds: e.refType === 'report' ? [...new Set([...x.linkedReportIds, e.refId])] : x.linkedReportIds,
            timeline: [...x.timeline, tlEntry(me.name, 'Evidence added', e.name || `${e.refType} ${e.refId}`)],
          } : x)),
          reports: e.refType === 'report' ? s.reports.map((r) => (r.id === e.refId ? { ...r, status: 'Linked to Case', caseId: id } : r)) : s.reports });
        });
      },
      annotateEvidence: (caseId, evId, note) => get().patchCase(caseId, (cs) => ({ ...cs, evidence: cs.evidence.map((e) => (e.id === evId ? { ...e, note } : e)) }), ['EVIDENCE_ANNOTATE', `Annotated ${evId}`]),
      linkAlertToCase: (alertId, caseId) => {
        const me = actor();
        set((s) => {
          const c = ctx(s);
          c.log('ALERT_LINK', alertId, `Linked to ${caseId}`);
          return c.done({
            alerts: s.alerts.map((a) => (a.id === alertId ? { ...a, caseId, history: [...a.history, { at: Date.now(), by: me.name, action: `Linked to ${caseId}` }] } : a)),
            cases: s.cases.map((x) => (x.id === caseId ? { ...x, linkedAlertIds: [...new Set([...x.linkedAlertIds, alertId])], timeline: [...x.timeline, tlEntry(me.name, 'Alert linked', alertId)] } : x)),
          });
        });
      },

      // ------------------------------------------------------------------ citizen reports (mobile app -> zone admin queue)
      addReport: (r) => set((s) => {
        const c = ctx(s);
        const id = `RPT-${pad(c.nid('report'), 3)}`;
        const report = { ...r, id, ts: Date.now(), status: 'New', caseId: null };
        let watchlist = s.watchlist;
        if (r.kind === 'lost_stolen' && r.plate && !s.watchlist.some((w) => w.plate === r.plate && w.status === 'Active')) {
          watchlist = [{ id: `WL-${pad(c.nid('watch'), 3)}`, plate: r.plate, reason: 'Stolen', notes: `Auto-flagged from citizen report ${id}`, officerId: null, expiresAt: null, status: 'Active', createdBy: 'system', createdAt: Date.now(), source: 'report' }, ...s.watchlist];
        }
        c.notify({ type: 'report', title: `New citizen report: ${r.kind.replace('_', ' ')}`, body: `${r.plate || r.category || ''} ${r.location || ''}`.trim(), link: 'reports', audience: { roles: ['zone_admin', 'super_admin'], zoneId: r.zoneId } });
        return c.done({ reports: [report, ...s.reports], watchlist });
      }),
      setReportStatus: (id, status, note) => set((s) => {
        const c = ctx(s);
        const r = s.reports.find((x) => x.id === id);
        if (!r) return {};
        c.log('REPORT_STATUS', id, `${r.status} -> ${status}${note ? ` (${note})` : ''}`, r.zoneId);
        let watchlist = s.watchlist;
        // rejecting a lost/stolen claim removes the automatic watchlist flag
        if (status === 'Rejected' && r.kind === 'lost_stolen') {
          watchlist = s.watchlist.map((w) => (w.plate === r.plate && w.source === 'report' && w.status === 'Active' ? { ...w, status: 'Removed' } : w));
          c.log('WATCHLIST_REMOVE', r.plate, `Auto-flag removed after rejected report ${id}`, r.zoneId);
        }
        return c.done({ reports: s.reports.map((x) => (x.id === id ? { ...x, status, reviewNote: note || x.reviewNote } : x)), watchlist });
      }),

      // ------------------------------------------------------------------ watchlist
      addWatch: (data) => {
        const plate = normalizePlate(data.plate);
        if (!isValidPlate(plate)) return { ok: false, error: 'Enter a valid plate, for example LHR-1234 or LEA-21-1234.' };
        const dup = get().watchlist.find((w) => w.plate === plate && w.status === 'Active');
        if (dup) return { ok: false, error: `${plate} is already on the active watchlist (${dup.id}).` };
        set((s) => {
          const c = ctx(s);
          const id = `WL-${pad(c.nid('watch'), 3)}`;
          const me = actor();
          c.log('WATCHLIST_ADD', id, `Added ${plate} (${data.reason})`, me.zoneId);
          return c.done({ watchlist: [{ id, plate, reason: data.reason, notes: data.notes || '', officerId: data.officerId || null, expiresAt: data.expiresAt || null, status: 'Active', createdBy: me.id, createdAt: Date.now(), source: 'manual' }, ...s.watchlist] });
        });
        return { ok: true };
      },
      updateWatch: (id, patch) => set((s) => {
        const c = ctx(s);
        const w = s.watchlist.find((x) => x.id === id);
        if (!w) return {};
        c.log('WATCHLIST_UPDATE', id, `Updated ${w.plate}`);
        return c.done({ watchlist: s.watchlist.map((x) => (x.id === id ? { ...x, ...patch } : x)) });
      }),
      removeWatch: (id) => set((s) => {
        const c = ctx(s);
        const w = s.watchlist.find((x) => x.id === id);
        if (!w) return {};
        c.log('WATCHLIST_REMOVE', id, `Removed ${w.plate}`);
        return c.done({ watchlist: s.watchlist.map((x) => (x.id === id ? { ...x, status: 'Removed' } : x)) });
      }),
      expireWatchlist: () => set((s) => {
        const due = s.watchlist.filter((w) => w.status === 'Active' && w.expiresAt && w.expiresAt < Date.now());
        if (!due.length) return {};
        const c = ctx(s);
        due.forEach((w) => c.log('WATCHLIST_EXPIRE', w.id, `${w.plate} expired automatically`, null, { id: 'system', name: 'System', role: 'system' }));
        return c.done({ watchlist: s.watchlist.map((w) => (due.includes(w) ? { ...w, status: 'Expired' } : w)) });
      }),

      // ------------------------------------------------------------------ zones & devices (FR-03)
      addZone: (z) => {
        let id;
        set((s) => {
          const c = ctx(s);
          id = `zone-${c.nid('zone')}`;
          c.log('ZONE_CREATE', id, `Created zone "${z.name}"`, id);
          return c.done({ zones: [...s.zones, { ...z, id }] });
        });
        return id;
      },
      updateZone: (id, patch) => set((s) => {
        const c = ctx(s);
        c.log('ZONE_UPDATE', id, `Updated zone ${patch.name || ''}`.trim(), id);
        return c.done({ zones: s.zones.map((z) => (z.id === id ? { ...z, ...patch } : z)) });
      }),
      deleteZone: (id) => {
        if (get().cameras.some((c) => c.zoneId === id)) return { ok: false, error: 'Move or remove the cameras in this zone first.' };
        set((s) => { const c = ctx(s); c.log('ZONE_DELETE', id, 'Deleted zone', id); return c.done({ zones: s.zones.filter((z) => z.id !== id) }); });
        return { ok: true };
      },
      addCamera: (cam) => set((s) => {
        const c = ctx(s);
        const id = `CAM-${pad(c.nid('camera'), 2)}`;
        c.log('CAMERA_ADD', id, `Registered camera "${cam.name}" in ${cam.zoneId}`, cam.zoneId);
        return c.done({ cameras: [...s.cameras, { ...cam, id, status: 'online', fps: 25, lastSeen: Date.now(), edgeCache: 0, installedAt: Date.now() }] });
      }),
      updateCamera: (id, patch) => set((s) => {
        const c = ctx(s);
        const cam = s.cameras.find((x) => x.id === id);
        c.log('CAMERA_UPDATE', id, `Updated camera ${cam?.name || ''}`, patch.zoneId || cam?.zoneId);
        return c.done({ cameras: s.cameras.map((x) => (x.id === id ? { ...x, ...patch } : x)) });
      }),
      removeCamera: (id) => set((s) => {
        const c = ctx(s);
        const cam = s.cameras.find((x) => x.id === id);
        c.log('CAMERA_REMOVE', id, `Removed camera ${cam?.name}`, cam?.zoneId);
        return c.done({ cameras: s.cameras.filter((x) => x.id !== id) });
      }),
      // offline -> online triggers the edge-cache sync (FR-19)
      setCameraStatus: (id, status, byUser = true) => set((s) => {
        const c = ctx(s);
        const cam = s.cameras.find((x) => x.id === id);
        if (!cam || cam.status === status) return {};
        let detections = s.detections;
        let alerts = s.alerts;
        let edgeBuffer = s.edgeBuffer;
        let synced = 0;
        if (cam.status === 'offline' && status !== 'offline') {
          const buffered = s.edgeBuffer[id] || [];
          buffered.forEach((d) => {
            const r = applyDetection({ ...s, alerts }, c, { ...d, synced: true, cached: true });
            detections = [r.detection, ...detections];
            alerts = r.alerts;
          });
          synced = buffered.length;
          edgeBuffer = { ...s.edgeBuffer, [id]: [] };
          detections = detections.slice(0, 700);
        }
        c.log(byUser ? 'CAMERA_STATUS' : 'CAMERA_HEALTH', id, `${cam.name}: ${cam.status} -> ${status}${synced ? `; synced ${synced} cached events` : ''}`, cam.zoneId, byUser ? undefined : { id: 'system', name: 'System', role: 'system' });
        if (status === 'offline') c.notify({ type: 'device', title: `Camera offline: ${cam.name}`, body: `${id}: edge AI is caching detections locally`, link: 'live-monitor', audience: { roles: ['super_admin', 'zone_admin'], zoneId: cam.zoneId } });
        return c.done({
          cameras: s.cameras.map((x) => (x.id === id ? { ...x, status, fps: status === 'online' ? 25 : status === 'degraded' ? 11 : 0, edgeCache: status === 'offline' ? x.edgeCache : 0, lastSeen: status === 'offline' ? x.lastSeen : Date.now() } : x)),
          detections, alerts, edgeBuffer,
        });
      }),

      // ------------------------------------------------------------------ users (UC-01 provisioning)
      addUser: (u) => {
        const email = u.email.trim().toLowerCase();
        if (get().users.some((x) => x.email === email)) return { ok: false, error: 'An account with this email already exists.' };
        set((s) => {
          const c = ctx(s);
          const id = `u-${c.nid('user')}`;
          c.log('USER_CREATE', id, `Provisioned ${u.role} account for ${email}`, u.zoneId || null);
          return c.done({ users: [...s.users, { id, name: u.name, email, phone: u.phone, role: u.role, zoneId: u.zoneId || null, active: true, createdAt: Date.now(), passHash: hashPassword(email, u.password) }] });
        });
        return { ok: true };
      },
      updateUser: (id, patch) => set((s) => {
        const c = ctx(s);
        c.log('USER_UPDATE', id, 'Updated account details');
        return c.done({ users: s.users.map((u) => (u.id === id ? { ...u, ...patch } : u)) });
      }),
      toggleUser: (id) => set((s) => {
        const c = ctx(s);
        const u = s.users.find((x) => x.id === id);
        c.log(u.active ? 'USER_DEACTIVATE' : 'USER_ACTIVATE', id, `${u.active ? 'Deactivated' : 'Reactivated'} ${u.email}`, u.zoneId);
        return c.done({ users: s.users.map((x) => (x.id === id ? { ...x, active: !x.active } : x)) });
      }),
      resetPassword: (id, password) => set((s) => {
        const c = ctx(s);
        const u = s.users.find((x) => x.id === id);
        c.log('USER_PASSWORD_RESET', id, `Reset password for ${u.email}`, u.zoneId);
        return c.done({ users: s.users.map((x) => (x.id === id ? { ...x, passHash: hashPassword(x.email, password) } : x)) });
      }),

      // ------------------------------------------------------------------ privacy & compliance (FR-07)
      updateSettings: (section, patch, label) => set((s) => {
        const c = ctx(s);
        c.log('SETTINGS_UPDATE', section, label || `Updated ${section}`);
        return c.done({ settings: { ...s.settings, [section]: { ...s.settings[section], ...patch } } });
      }),
      setPermission: (role, module, value) => set((s) => {
        const c = ctx(s);
        c.log('PERMISSION_CHANGE', `${role}:${module}`, `${value ? 'Granted' : 'Revoked'} ${module} for ${role}`);
        return c.done({ settings: { ...s.settings, permissions: { ...s.settings.permissions, [role]: { ...s.settings.permissions[role], [module]: value } } } });
      }),
      resetPermissions: (defaults) => set((s) => {
        const c = ctx(s);
        c.log('PERMISSION_RESET', 'permissions', 'Restored default role permissions');
        return c.done({ settings: { ...s.settings, permissions: JSON.parse(JSON.stringify(defaults)) } });
      }),
      purgePreview: () => {
        const s = get();
        const cutoff = Date.now() - s.settings.retention.detections * DAY;
        const linked = new Set(s.cases.flatMap((cs) => cs.linkedDetectionIds));
        return { detections: s.detections.filter((d) => d.ts < cutoff && !linked.has(d.id)).length, reports: 0, cases: 0 };
      },
      runPurge: () => {
        let removed = 0;
        set((s) => {
          const c = ctx(s);
          const cutoff = Date.now() - s.settings.retention.detections * DAY;
          const linked = new Set(s.cases.flatMap((cs) => cs.linkedDetectionIds));
          const keep = s.detections.filter((d) => !(d.ts < cutoff && !linked.has(d.id)));
          removed = s.detections.length - keep.length;
          c.log('DATA_PURGE', 'detections', `Purged ${removed} unlinked detection records older than ${s.settings.retention.detections} days`);
          return c.done({ detections: keep, settings: { ...s.settings, lastPurge: { at: Date.now(), removed } } });
        });
        return `${removed} records deleted`;
      },
      setConsentStatus: (id, status) => set((s) => {
        const c = ctx(s);
        c.log('CONSENT_CHANGE', id, `Consent ${status.toLowerCase()}`);
        return c.done({ consents: s.consents.map((x) => (x.id === id ? { ...x, status } : x)) });
      }),

      // ------------------------------------------------------------------ audit helpers
      logEvent: (action, resource, details, zoneId, by) => set((s) => { const c = ctx(s); c.log(action, resource, details, zoneId, by); return c.done({}); }),
      logExport: (what, count) => set((s) => { const c = ctx(s); c.log('DATA_EXPORT', what, `Exported ${count} rows`); return c.done({}); }),

      // ------------------------------------------------------------------ notifications
      markRead: (ids, userId) => set((s) => ({ notifications: s.notifications.map((n) => (ids.includes(n.id) && !n.readBy.includes(userId) ? { ...n, readBy: [...n.readBy, userId] } : n)) })),

      resetDemo: () => {
        set({ ...initial() });
      },
    }),
    {
      // separate keys so demo data and API data never mix in one browser
      name: USE_MOCK_DATA ? 'ivvsp-data-v1' : 'ivvsp-data-api',
      version: 1,
      // API mode keeps nothing in localStorage: data is reloaded from the server after sign-in (and stays on the server)
      partialize: (s) => {
        if (!USE_MOCK_DATA) return {};
        const { detections, sync: _sync, ...rest } = s; // eslint-disable-line no-unused-vars
        const fns = Object.fromEntries(Object.entries(rest).filter(([, v]) => typeof v !== 'function'));
        return { ...fns, detections: detections.slice(0, 700) };
      },
    }
  )
);

export { VEHICLES };
export default useDataStore;
