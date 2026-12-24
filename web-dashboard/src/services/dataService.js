// Domain services: the ONLY way page components change data.
// Every function returns a Promise, so pages are written once and work in both modes (USE_MOCK_DATA in config.js):
//  * demo    : runs the business rules in src/store/dataStore.js (unchanged demo engine, audit chain, notifications)
//  * backend : calls the IVVSP API (routes in config.ENDPOINTS), maps the response with services/backend.js and
//              reconciles it into the same store, so every screen keeps reading from one place.
import useDataStore from '../store/dataStore';
import useAuthStore from '../store/authStore';
import { http, path, ApiError } from './api';
import * as B from './backend';
import { save } from '../utils/export';
import { USE_MOCK_DATA, ENDPOINTS as E } from '../config';

const store = () => useDataStore.getState();
const me = () => useAuthStore.getState().user;

// Run the demo action, turning `{ ok: false, error }` results into a rejected ApiError like a backend 422 would.
const demo = async (fn) => {
  const r = fn();
  if (r && typeof r === 'object' && r.ok === false) throw new ApiError(r.error, { code: 'VALIDATION', status: 422 });
  return r;
};
const pick = (mockFn, realFn) => (USE_MOCK_DATA ? demo(mockFn) : realFn());
const upsert = (collection, record) => { if (record?.id != null) store().upsertItem(collection, record); return record; };
const notSupported = (what) => Promise.reject(new ApiError(what, { code: 'NOT_AVAILABLE', status: 400 }));
const items = (body) => (Array.isArray(body) ? body : body?.items ?? []);
// paged lists: newest first, up to `max` records (the API caps a page at 200)
const fetchPaged = async (url, max = 200, params = {}) => {
  const out = [];
  for (let page = 1; out.length < max; page += 1) {
    const body = await http.get(url, { ...params, page, page_size: Math.min(200, max - out.length) });
    const got = items(body);
    out.push(...got);
    if (!got.length || out.length >= (body?.total ?? 0)) break;
  }
  return out;
};

// ------------------------------------------------------------------ initial load (backend mode only)
// The case list has no links, notes or evidence. Load those for the most recent open cases now (dashboards and alert
// links use them) and for any other case when it is opened (CaseDetail calls caseService.refresh).
const CASE_DETAIL_PRELOAD = 20;
const loadCases = async () => {
  const list = await fetchPaged(E.cases, 400);
  const open = new Set(list.filter((c) => c.status !== 'closed').slice(0, CASE_DETAIL_PRELOAD).map((c) => c.id));
  const full = await Promise.all(list.map((c) => (open.has(c.id) ? http.get(path(E.case, { id: c.id })).catch(() => c) : c)));
  return full.map(B.toDashCase);
};
const LOADERS = {
  zones: async () => items(await http.get(E.zones)).map(B.toDashZone),
  cameras: async () => B.toDashCameras(items(await http.get(E.cameras))),
  detections: async () => (await fetchPaged(E.detections, 200)).map(B.toDashDetection),
  alerts: async () => (await fetchPaged(E.alerts, 400)).map(B.toDashAlert),
  cases: loadCases,
  reports: async () => {
    const [reports, complaints] = await Promise.all([fetchPaged(E.reports, 200), fetchPaged(E.complaints, 200)]);
    return [...reports.map(B.toDashReport), ...complaints.map(B.toDashComplaint)].sort((a, b) => b.ts - a.ts);
  },
  watchlist: async () => (await fetchPaged(E.watchlist, 400)).map(B.toDashWatch),
  users: async () => {
    // people who manage accounts: every staff account in reach; others: the officers they can assign
    const list = me()?.can?.includes('users.manage') ? await fetchPaged(E.users, 600) : items(await http.get(E.officers));
    return list.filter((u) => u.role !== 'citizen').map(B.toDashUser);
  },
  auditLogs: async () => (await fetchPaged(E.auditLogs, 400)).map((l) => B.toDashAudit(l, me())),
  consents: async () => (await fetchPaged(E.consents, 200)).map(B.toDashConsent),
  notifications: async () => items(await http.get(E.notifications, { limit: 100 })).map((n) => B.toDashNotification(n, me()?.id)),
};
// Records are shown by short codes (CAM-07, ALT-1A2B3C, CASE-..., report references) that are learnt as each collection
// loads, so a collection loads after the ones it refers to: cameras before detections and alerts; alerts and reports
// before the cases that link them; cases before the notifications and audit entries that point at them.
const ORDER = [
  ['zones', 'cameras', 'users'],
  ['detections', 'alerts', 'reports', 'watchlist', 'consents'],
  ['cases'],
  ['auditLogs', 'notifications'],
];

// What a person needs to read each collection. The rest are not asked for, so guards do not fill the server log with
// refused requests. A permission taken away during a session still comes back as 403 below.
const NEEDS = {
  cameras: 'live.view', detections: 'live.view', alerts: 'alerts.view', reports: 'reports.view', watchlist: 'watchlist.view',
  cases: 'cases.view', auditLogs: 'audit.view', consents: 'privacy.manage',
};
const mayLoad = (key) => (key === 'users' ? ['users.view', 'users.manage', 'cases.manage'].some((p) => me()?.can?.includes(p)) : !NEEDS[key] || !!me()?.can?.includes(NEEDS[key]));

export const loadAllData = async () => {
  if (USE_MOCK_DATA) return;
  store().setSync({ status: 'loading', error: null });
  const failures = [];
  for (const group of ORDER) {
    await Promise.all(group.map(async (key) => {
      if (!mayLoad(key)) { store().replaceCollection(key, []); return; }
      try { store().replaceCollection(key, await LOADERS[key]()); }
      catch (e) {
        // a collection this role may not read comes back 403: it simply stays empty
        if (e?.status === 403) store().replaceCollection(key, []);
        else failures.push(e);
      }
    }));
  }
  if (me()?.can?.includes('privacy.manage')) {
    const settings = await http.get(E.privacy).catch(() => null);
    if (settings) store().setSettings(B.toDashSettings(settings));
  }
  store().setSync(failures.length ? { status: 'error', error: failures[0].message } : { status: 'ready', error: null, at: Date.now() });
};
export const reloadCollection = async (key) => {
  if (USE_MOCK_DATA) return;
  store().replaceCollection(key, await LOADERS[key]());
};

// ------------------------------------------------------------------ alerts (FR-04)
const alertAction = (id, action, extra = {}) => http.post(path(E.alertAction, { id: B.idOf(id) }), { action, ...extra })
  .then((a) => upsert('alerts', B.toDashAlert(a)));
export const alertService = {
  acknowledge: (id) => pick(() => store().ackAlert(id), () => alertAction(id, 'acknowledge')),
  escalate: (id) => pick(() => store().escalateAlert(id), () => alertAction(id, 'escalate')),
  dismiss: (id, reason) => pick(() => store().dismissAlert(id, reason), () => alertAction(id, 'dismiss', { note: reason || null })),
  close: (id, note) => pick(() => store().dismissAlert(id, note), () => alertAction(id, 'close', { note })),
  linkToCase: (id, caseId) => pick(() => store().linkAlertToCase(id, caseId), async () => {
    const a = await alertAction(id, 'link_case', { case_id: B.idOf(caseId) });
    await refreshCase(caseId);
    return a;
  }),
};

// ------------------------------------------------------------------ cases (FR-05, FR-06)
const refreshCase = async (code) => upsert('cases', B.toDashCase(await http.get(path(E.case, { id: B.idOf(code) }))));
const setCaseStatus = async (id, status, extra = {}) => {
  await http.post(path(E.caseStatus, { id: B.idOf(id) }), { status, ...extra });
  return refreshCase(id);
};
export const caseService = {
  // API mode only: the ZIP of a case whose retention is over
  downloadArchive: async (id) => save(await http.file(path(E.caseArchive, { id: B.idOf(id) })), `${id}.zip`),
  // API mode: re-read one case in full (no-op in demo mode, where the store already holds everything)
  refresh: (id) => (USE_MOCK_DATA ? Promise.resolve(null) : refreshCase(id)),
  create: (data) => pick(() => store().createCase(data), async () => {
    const zoneId = data.zoneId || me()?.zoneId || null;
    const c = await http.post(E.cases, B.toApiCase({ ...data, zoneId }));
    const full = await refreshCase(c.id);
    // alerts linked at creation now point to this case
    (data.linkedAlertIds || []).forEach((aid) => {
      const a = store().alerts.find((x) => x.id === aid);
      if (a) upsert('alerts', { ...a, caseId: full.id, status: a.status === 'New' ? 'Acknowledged' : a.status });
    });
    return full.id;
  }),
  assign: (id, officerId) => pick(() => store().assignCase(id, officerId), async () => {
    await http.post(path(E.caseAssign, { id: B.idOf(id) }), { officer_id: officerId });
    return refreshCase(id);
  }),
  start: (id) => pick(() => store().startCase(id), () => setCaseStatus(id, 'in_progress')),
  submitForReview: (id) => pick(() => store().submitReview(id), () => setCaseStatus(id, 'under_review')),
  close: (id, resolution, toCitizen) => pick(() => store().closeCase(id, resolution), () => setCaseStatus(id, 'closed', { resolution_notes: resolution, note: resolution, message_to_citizen: toCitizen || null })),
  returnForRework: (id, reason) => pick(() => store().rejectCase(id, reason), () => setCaseStatus(id, 'in_progress', { note: reason })),
  reopen: (id, reason) => pick(() => store().reopenCase(id, reason), () => setCaseStatus(id, 'in_progress', { note: reason })),
  addNote: (id, text) => pick(() => store().addCaseNote(id, text), async () => {
    await http.post(path(E.caseNotes, { id: B.idOf(id) }), { body: text });
    return refreshCase(id);
  }),
  // evidence: { refType: 'file'|'detection'|'report', ... }. Files go up as multipart; detections/reports become case links.
  addEvidence: (id, evidence, file, onProgress) => pick(() => store().addEvidence(id, evidence), async () => {
    if (evidence.refType === 'file') {
      if (!file) throw new ApiError('Choose a file to upload.', { code: 'VALIDATION', status: 422 });
      const form = new FormData();
      form.append('file', file);
      if (evidence.note) form.append('description', evidence.note);
      await http.upload(path(E.caseEvidence, { id: B.idOf(id) }), form, onProgress);
    } else {
      const report = evidence.refType === 'report' ? store().reports.find((r) => r.id === evidence.refId) : null;
      await http.post(path(E.caseLinks, { id: B.idOf(id) }), {
        target_type: report ? report.source : evidence.refType, target_id: B.idOf(evidence.refId), note: evidence.note || null,
      });
    }
    return refreshCase(id);
  }),
  annotateEvidence: (id, evidenceId, note) => pick(() => store().annotateEvidence(id, evidenceId, note),
    () => notSupported('Evidence is immutable once stored (its SHA-256 is recorded). Add a case note instead.')),
};

// ------------------------------------------------------------------ citizen reports and complaints (FR-12, 13, 15)
export const reportService = {
  // API mode only: what the cameras saw, the full vehicle search, and how many answers came in time
  cameras: async (r) => {
    const e = await http.get(path(E.reportCameras, { source: `${r.source}s`, id: r.uuid }), undefined, { timeout: 30000 });
    return { ...e, plate_seen: e.plate_seen.map(B.toDashDetection), vehicles: e.vehicles.map((v) => ({ ...v, detection: B.toDashDetection(v.detection) })) };
  },
  openSearch: (r) => http.post(path(E.reportSearch, { source: `${r.source}s`, id: r.uuid })),
  deadlines: () => http.get(E.deadlines),
  // `note` stays with staff; `toCitizen` is what the citizen reads in their timeline
  setStatus: (id, status, note, toCitizen) => pick(() => store().setReportStatus(id, status, note), async () => {
    const r = store().reports.find((x) => x.id === id);
    if (!r) throw new ApiError('Report not found.', { status: 404 });
    const body = { status: B.reportStatusApi[status] || 'under_review', admin_notes: note || null, message_to_citizen: toCitizen || null };
    if (r.kind === 'lost_stolen' && ['Resolved', 'Rejected'].includes(status)) body.confirm_watchlist = status === 'Resolved';
    const url = path(r.source === 'complaint' ? E.complaintReview : E.reportReview, { id: r.uuid });
    const out = await http.post(url, body);
    const mapped = r.source === 'complaint' ? B.toDashComplaint(out) : B.toDashReport(out);
    if (r.kind === 'lost_stolen') reloadCollection('watchlist').catch(() => null);
    return upsert('reports', { ...mapped, citizen: r.citizen });
  }),
};

// ------------------------------------------------------------------ watchlist (FR-09)
export const watchlistService = {
  add: (data) => pick(() => store().addWatch(data), async () => upsert('watchlist', B.toDashWatch(await http.post(E.watchlist, B.toApiWatch(data))))),
  update: (id, patch) => pick(() => store().updateWatch(id, patch), async () => upsert('watchlist', B.toDashWatch(await http.patch(path(E.watchItem, { id: B.idOf(id) }), B.toApiWatch(patch))))),
  remove: (id) => pick(() => store().removeWatch(id), async () => upsert('watchlist', B.toDashWatch(await http.del(path(E.watchItem, { id: B.idOf(id) }))))),
};

// ------------------------------------------------------------------ zones & cameras (FR-03, FR-19)
export const zoneService = {
  create: (zone) => pick(() => store().addZone(zone), async () => {
    const z = await http.post(E.zones, B.toApiZone(zone));
    return upsert('zones', B.toDashZone(z, store().zones.length)).id;
  }),
  update: (id, patch) => pick(() => store().updateZone(id, patch), async () => {
    const z = await http.patch(path(E.zone, { id }), B.toApiZone(patch));
    return upsert('zones', B.toDashZone(z, store().zones.findIndex((x) => x.id === id)));
  }),
  remove: (id) => pick(() => store().deleteZone(id), async () => { await http.del(path(E.zone, { id })); store().removeItem('zones', id); }),
};
const camUuid = (code) => store().cameras.find((c) => c.id === code)?.uuid || B.idOf(code);
export const cameraService = {
  create: (cam) => pick(() => store().addCamera(cam), async () => upsert('cameras', B.toDashCamera(await http.post(E.cameras, B.toApiCamera(cam))))),
  update: (id, patch) => pick(() => store().updateCamera(id, patch), async () => upsert('cameras', B.toDashCamera(await http.patch(path(E.camera, { id: camUuid(id) }), B.toApiCamera(patch))))),
  remove: (id) => pick(() => store().removeCamera(id), async () => { await http.del(path(E.camera, { id: camUuid(id) })); store().removeItem('cameras', id); }),
  // the switch on the Zones page enables or disables a camera; its health comes from the worker's heartbeats
  setStatus: (id, status) => pick(() => store().setCameraStatus(id, status), async () => upsert('cameras', B.toDashCamera(
    await http.patch(path(E.camera, { id: camUuid(id) }), { enabled: status !== 'offline' })))),
  // live video: the link is signed for this user and must be opened within a minute
  previewUrl: async (id) => B.previewUrl(await http.get(path(E.cameraPreview, { id: camUuid(id) }))),
  lastPicture: async (id) => (await http.get(E.detections, { camera_id: camUuid(id), page_size: 10 })).items.find((d) => d.snapshot_url)?.snapshot_url || null,
  // device keys: what a camera's worker or edge box signs in with
  deviceKeys: (id) => http.get(path(E.deviceKeys, { id: camUuid(id) })),
  createDeviceKey: (id, label) => http.post(path(E.deviceKeys, { id: camUuid(id) }), { label }),
  revokeDeviceKey: (id, keyId) => http.del(path(E.deviceKey, { id: camUuid(id), keyId })),
  // UC-03: verify the stream before saving. Existing camera: by id; new camera: by URL.
  verify: ({ id, streamUrl }) => (USE_MOCK_DATA ? Promise.resolve(null)
    // the server tries the stream for up to 15 s, so wait longer than that for its answer
    : http.post(id ? path(E.cameraCheck, { id: camUuid(id) }) : E.cameraCheckUrl, id ? undefined : { stream_url: streamUrl }, { timeout: 30000 })),
};

// ------------------------------------------------------------------ societies, gates, visits and passes (API mode only)
export const gateService = {
  societies: () => http.get(E.societies),
  createSociety: (d) => http.post(E.societies, d),
  updateSociety: (id, d) => http.patch(path(E.society, { id }), d),
  gates: () => http.get(E.gates),
  createGate: (d) => http.post(E.gates, d),
  updateGate: (id, d) => http.patch(path(E.gate, { id }), d),
  events: (params) => http.get(E.gateEvents, params),
  addPassage: (gateId, d) => http.post(path(E.gatePassages, { id: gateId }), d),
  visits: (params) => http.get(E.visits, params),
  inside: () => http.get(E.visitSummary),
  passes: (params) => http.get(E.passes, params),
  createPass: (d) => http.post(E.passes, d),
  cancelPass: (id) => http.post(path(E.passCancel, { id })),
  residents: (params) => http.get(E.residents, params),
  decideResident: (id, approve) => http.post(`${path(E.resident, { id })}?approve=${approve}`),
};

// ------------------------------------------------------------------ users (UC-01 provisioning)
export const userService = {
  create: (u) => pick(() => store().addUser(u), async () => upsert('users', B.toDashUser(await http.post(E.users, B.toApiUserCreate(u))))),
  update: (id, patch) => pick(() => store().updateUser(id, patch), async () => upsert('users', B.toDashUser(await http.patch(path(E.user, { id }), B.toApiUserUpdate(patch))))),
  toggleActive: (id) => pick(() => store().toggleUser(id), async () => {
    const u = store().users.find((x) => x.id === id);
    return upsert('users', B.toDashUser(await http.patch(path(E.user, { id }), { is_active: !(u?.active) })));
  }),
  resetPassword: (id, password) => pick(() => store().resetPassword(id, password), () => http.post(path(E.userPassword, { id }), { password })),
  // API mode only: the demo has no two-factor or lockout state
  resetMfa: async (id) => upsert('users', B.toDashUser(await http.post(path(E.userResetMfa, { id })))),
  unlock: async (id) => upsert('users', B.toDashUser(await http.post(path(E.userUnlock, { id })))),
};

// ------------------------------------------------------------------ privacy & compliance (FR-07, NFR-25)
const saveSettings = async (next) => {
  const res = await http.put(E.privacy, B.toApiSettings(next));
  store().setSettings(B.toDashSettings(res));
};
export const settingsService = {
  update: (section, patch, label) => pick(() => store().updateSettings(section, patch, label),
    () => saveSettings({ ...store().settings, [section]: { ...store().settings[section], ...patch } })),
  roles: () => http.get(E.roles),
  saveRole: (role, permissions) => http.put(E.roles, { role, permissions }),
  setPermission: (role, module, value) => pick(() => store().setPermission(role, module, value),
    () => notSupported('Use the Roles page to change permissions.')),
  resetPermissions: (defaults) => pick(() => store().resetPermissions(defaults),
    () => notSupported('Use the Roles page to change permissions.')),
  purgePreview: () => pick(() => store().purgePreview(), () => http.get(E.purgePreview)),
  runPurge: () => pick(() => store().runPurge(), async () => {
    const res = await http.post(E.purge);
    const removed = res.detections_deleted + res.reports_deleted;
    store().setSettings({ lastPurge: { at: Date.now(), removed } });
    await Promise.all(['detections', 'reports', 'cases'].map(reloadCollection));
    return `Records deleted: ${removed}. Cases archived: ${res.cases_archived}`;
  }),
  setConsentStatus: (id, status) => pick(() => store().setConsentStatus(id, status),
    () => notSupported('Consent is granted or withdrawn by the citizen in the mobile app.')),
  // demo only: restore the seeded demo data
  resetDemo: () => pick(() => store().resetDemo(), () => notSupported('Demo reset is only available in demo mode.')),
};

// ------------------------------------------------------------------ audit & notifications (FR-08)
export const governanceService = { readiness: (params) => http.get(E.readiness, params) }; // API mode only: the security report
export const auditService = {
  // the API writes its own audit entries for every change; a dashboard-side export has no server record
  logExport: (what, count) => pick(() => store().logExport(what, count), () => Promise.resolve(null)),
  // API mode only: the server re-computes the audit hash chain
  verifyChain: () => http.get(E.auditVerify),
};
export const notificationService = {
  markRead: (ids, userId) => pick(() => store().markRead(ids, userId), async () => {
    store().markRead(ids, userId); // optimistic
    await Promise.all(ids.map((id) => http.post(path(E.notificationRead, { id })).catch(() => null)));
  }),
};

// ------------------------------------------------------------------ backend-only lookups
// Re-ID (FR-18): detections that look like this vehicle, by appearance embedding.
export const detectionService = {
  correctPlate: async (id, plate) => upsert('detections', B.toDashDetection(await http.post(path(E.detectionPlate, { id }), { plate }))),
};
export const vehicleService = {
  summary: async (plate, { reason, hours }) => B.toDashVehicle(await http.get(path(E.vehicle, { plate: B.apiPlate(plate) }), { hours, ...(reason ? { reason } : {}) })),
};
export const describeService = {
  search: async (text) => B.toDashDescription(await http.get(E.describe, { text })),
};
export const incidentService = {
  list: (params) => http.get(E.incidents, params),
  get: (id) => http.get(path(E.incident, { id })),
  create: (d) => http.post(E.incidents, d),
  update: (id, d) => http.patch(path(E.incident, { id }), d),
  vehicles: async (id, { looks, ...params }) => {
    const r = await http.get(path(E.incidentVehicles, { id }), { ...params, ...(looks ? { looks } : {}) }, { timeout: 30000 });
    return { ...r, vehicles: r.vehicles.map((v) => ({ ...v, detection: B.toDashDetection(v.detection) })) };
  },
  openCase: async (id, detectionIds) => {
    const c = await http.post(path(E.incidentCase, { id }), { detection_ids: detectionIds });
    upsert('cases', B.toDashCase(await http.get(path(E.case, { id: c.id }))));
    return c;
  },
};
export const safetyService = {
  accident: async (id) => B.toDashAccident(await http.get(path(E.accident, { id: B.idOf(id) }))),
  respond: async (id, d) => {
    const a = await http.post(path(E.accidentResponse, { id: B.idOf(id) }), d);
    upsert('alerts', B.toDashAlert(a));
    return a;
  },
  drivers: (days) => http.get(E.repeatDrivers, { days }),
  warn: (plate, message) => http.post(path(E.driverWarning, { plate: B.apiPlate(plate) }), { message: message || null }),
  roads: (days) => http.get(E.dangerousRoads, { days }),
};
export const sosService = {
  get: (id) => http.get(path(E.sos, { id })),
  incident: (id) => http.post(path(E.sosIncident, { id })),
};
export const contactService = {
  list: () => http.get(E.contacts),
  update: (id, d) => http.patch(path(E.contact, { id }), d),
};
export const webhookService = {
  list: () => http.get(E.webhooks),
  events: () => http.get(E.webhookEvents),
  create: (d) => http.post(E.webhooks, d),
  update: (id, d) => http.patch(path(E.webhook, { id }), d),
  remove: (id) => http.del(path(E.webhook, { id })),
  test: (id) => http.post(path(E.webhookTest, { id })),
  deliveries: (id) => http.get(path(E.webhookDeliveries, { id })),
};
export const reidService = {
  similar: async (detectionId, limit = 8) => {
    if (USE_MOCK_DATA) return [];
    const res = await http.get(path(E.similar, { id: detectionId }), { limit, hours: 720 });
    return (res || []).map((m) => ({ ...B.toDashDetection(m.detection), similarity: m.similarity }));
  },
  path: async (plate, hours = 720) => {
    if (USE_MOCK_DATA) return [];
    return http.get(path(E.vehiclePath, { plate: B.apiPlate(plate) }), { hours });
  },
};
