import axios from 'axios';
import { Platform } from 'react-native';
import { API_BASE_URL, REQUEST_TIMEOUT_MS, UPLOAD_TIMEOUT_MS } from '../constants/config';
import { CITIES } from '../constants/colors';
import { authStore } from '../store/authStore';

/**
 * HTTP client and the IVVSP platform API adapter (FastAPI, /api/v1).
 *
 * The screens were written against the team's first prototype backend; the platform API names things
 * differently (snake_case, lower-case enums, other routes). Instead of rewriting every screen, the
 * `endpoints` below call the platform API and return the shapes the screens already read. Each
 * endpoint resolves to `{ data: payload }`, so `unwrap(response)` keeps working unchanged.
 *
 * Two behaviours matter in the client itself:
 * 1. Token attachment: the access token is read from the auth store at request time.
 * 2. Single-flight refresh: on a 401 one refresh runs and every other 401 waits for it; the API
 *    rotates refresh tokens, so parallel refreshes would sign the citizen out.
 */

export const api = axios.create({
  baseURL: API_BASE_URL,
  timeout: REQUEST_TIMEOUT_MS,
  headers: { 'Content-Type': 'application/json' },
  validateStatus: (status) => status >= 200 && status < 300,
});

api.interceptors.request.use((config) => {
  const token = authStore.getAccessToken();
  if (token) {
    config.headers = config.headers ?? {};
    config.headers.Authorization = `Bearer ${token}`;
  }
  return config;
});

let refreshPromise = null;

/** Endpoints that must never trigger a refresh loop. */
const AUTH_FREE_PATHS = [
  '/auth/login', '/auth/register', '/auth/verify-otp', '/auth/resend-otp', '/auth/mfa/',
  '/auth/refresh', '/auth/logout', '/auth/forgot-password', '/auth/reset-password',
];

async function refreshAccessToken() {
  const refreshToken = authStore.getRefreshToken();
  if (!refreshToken) throw new Error('No refresh token available');
  // Bare axios, not `api`: must bypass the interceptor.
  const { data } = await axios.post(
    `${API_BASE_URL}/auth/refresh`,
    { refresh_token: refreshToken },
    { headers: { 'Content-Type': 'application/json' }, timeout: REQUEST_TIMEOUT_MS },
  );
  if (!data?.access_token) throw new Error('Refresh response missing access_token');
  await authStore.setTokens({
    accessToken: data.access_token,
    refreshToken: data.refresh_token,
    mediaToken: data.media_token,
  });
  return data.access_token;
}

/**
 * Images and voice notes are opened with the media-only token, which lives in memory. After the app
 * restarts it is missing until the next refresh, so screens that show media call this first.
 */
export async function ensureMediaToken() {
  if (authStore.getMediaToken() || !authStore.getRefreshToken()) return;
  try {
    refreshPromise = refreshPromise ?? refreshAccessToken();
    await refreshPromise;
  } catch {
    // the next API call's 401 handling decides whether the session is over
  } finally {
    refreshPromise = null;
  }
}

api.interceptors.response.use(
  (response) => response,
  async (error) => {
    const { response, config } = error ?? {};
    const status = response?.status;
    const originalUrl = config?.url ?? '';
    const isAuthFree = AUTH_FREE_PATHS.some((path) => originalUrl.includes(path));

    if (status === 401 && config && !config._retry && !isAuthFree) {
      config._retry = true;
      try {
        refreshPromise = refreshPromise ?? refreshAccessToken();
        const freshToken = await refreshPromise;
        config.headers = config.headers ?? {};
        config.headers.Authorization = `Bearer ${freshToken}`;
        return await api.request(config);
      } catch (refreshError) {
        refreshPromise = null;
        await authStore.clearSession();
        return Promise.reject(
          normalizeError(
            refreshError?.code === 'ECONNABORTED'
              ? { response: { status: 408, data: { message: 'Request timed out.' } } }
              : { response: { status: 401, data: { message: 'Your session has expired. Please sign in again.' } } },
          ),
        );
      } finally {
        refreshPromise = null;
      }
    }
    return Promise.reject(normalizeError(error));
  },
);

/** API field names -> the form field names the screens show errors on. */
const FIELD_ALIASES = { name: 'fullName', year: 'yearOfManufacture', new_password: 'password' };

/**
 * Collapse error shapes into one object. The platform API answers `{detail: "text"}`, or for
 * validation `{detail: [{loc: [..., "field"], msg}]}`, or `{detail: {message, ...}}`.
 */
export function normalizeError(error) {
  if (error && error.isNormalized) return error;
  const status = error?.response?.status ?? error?.status ?? 0;
  const data = error?.response?.data;

  let message = 'Something went wrong. Please try again.';
  let fields = null;

  if (data && typeof data === 'object') {
    const { detail } = data;
    if (typeof detail === 'string' && detail) message = detail;
    else if (Array.isArray(detail) && detail.length) {
      fields = detail.map((d) => {
        const raw = Array.isArray(d.loc) ? d.loc[d.loc.length - 1] : undefined;
        return { field: FIELD_ALIASES[raw] ?? raw, message: String(d.msg ?? '').replace(/^Value error, /, '') };
      });
      message = fields[0].message || 'Some fields are not valid.';
    } else if (detail && typeof detail === 'object' && detail.message) message = detail.message;
    else if (typeof data.message === 'string' && data.message) message = data.message;
  }

  if (!error?.response) {
    if (error?.code === 'ECONNABORTED') message = 'The request timed out. Check your connection.';
    else if (error?.code === 'ERR_NETWORK' || /Network Error/i.test(error?.message ?? '')) {
      message = 'Cannot reach the IVVSP server. Check your internet connection.';
    }
  }
  if (status === 429 && !data?.detail) message = 'Too many attempts. Please wait a moment and try again.';

  return {
    isNormalized: true,
    status,
    message,
    fields,
    isNetworkError: !error?.response,
    isUnauthorized: status === 401,
    isValidationError: status === 400 || status === 422,
    original: error,
  };
}

/** A client-side error in the same shape, for checks made before calling the API. */
function clientError(message, status = 422) {
  return { isNormalized: true, status, message, fields: null, isNetworkError: false, isUnauthorized: false,
    isValidationError: true, original: null };
}

/** Unwrap `{ data }` so callers work with payloads directly. */
export function unwrap(response) {
  return response?.data?.data ?? response?.data ?? response;
}

// ---------------------------------------------------------------------------
// Mapping helpers
// ---------------------------------------------------------------------------
const ok = (payload) => ({ data: payload });
const cityLabel = (code) => CITIES.find((c) => c.code === code)?.label ?? code;
const humanize = (v) => String(v ?? '').toLowerCase().replace(/_/g, ' ');
const sentence = (v) => { const s = humanize(v); return s.charAt(0).toUpperCase() + s.slice(1); };

const STATUS = { pending: 'SUBMITTED', under_review: 'UNDER_REVIEW', resolved: 'RESOLVED', dismissed: 'REJECTED' };
const REPORT_TYPE = { suspicious_vehicle: 'SUSPICIOUS_ACTIVITY', lost_plate: 'LOST_STOLEN_PLATE', stolen_plate: 'LOST_STOLEN_PLATE' };
const VEHICLE_STATUS = { registered: 'REGISTERED', unregistered: 'UNREGISTERED', reported_stolen: 'STOLEN' };
const LEVEL = { low: 'LOW', moderate: 'MEDIUM', high: 'HIGH' };

/** Sightings are shared only after an officer has verified ownership. */
function monitoring(v) {
  if (v.verification === 'pending') return 'Pending';
  if (v.verification === 'rejected') return 'Rejected';
  return v.monitoring_enabled ? 'ACTIVE' : 'Paused';
}

export function mapUser(u) {
  if (!u) return null;
  return {
    id: String(u.id), fullName: u.name, email: u.email, cnic: u.cnic ?? null, phone: u.phone ?? null,
    city: null, role: u.role, isVerified: !!u.is_verified, createdAt: u.created_at,
  };
}

function toSession(tp) {
  if (tp?.user?.role && tp.user.role !== 'citizen') {
    throw clientError('This app is for citizens. Staff sign in on the IVVSP dashboard.', 403);
  }
  return { user: mapUser(tp.user), accessToken: tp.access_token, refreshToken: tp.refresh_token, mediaToken: tp.media_token };
}

function mediaKind(mime = '', name = '') {
  if (mime.startsWith('video/')) return 'VIDEO';
  if (mime.startsWith('audio/')) return 'VOICE';
  if (mime === 'application/pdf' || /registration|document/i.test(name)) return 'DOCUMENT';
  return 'PHOTO';
}

function trackedItem(item, type) {
  return {
    id: String(item.id),
    reportId: item.reference,
    type,
    status: STATUS[item.status] ?? 'SUBMITTED',
    plate: item.plate ?? undefined,
    description: item.description || item.transcript || undefined,
    zone: undefined,
    timeline: item.timeline ?? [],
    evidence: (item.media ?? []).filter((m) => m.url).map((m) => ({
      id: m.url, url: m.url, type: mediaKind(m.mime_type, m.original_name),
    })),
    createdAt: item.created_at,
    updatedAt: item.updated_at,
    dueAt: item.due_at,
    late: item.late,
    canReopen: item.can_reopen,
  };
}

/** Read the parts of a FormData on React Native (`_parts`) and on the web (`entries()`). */
function formParts(form) {
  if (Array.isArray(form?._parts)) return form._parts;
  if (typeof form?.entries === 'function') return [...form.entries()];
  return [];
}

function readForm(form) {
  const fields = {};
  const files = {};
  for (const [key, value] of [...formParts(form), ...(form?._webFiles ?? [])]) {
    const isFile = value && typeof value === 'object' && (value.uri || (typeof Blob !== 'undefined' && value instanceof Blob));
    if (isFile) (files[key] = files[key] ?? []).push(value);
    else fields[key] = value;
  }
  return { fields, files };
}

const num = (v) => (v === undefined || v === null || v === '' || Number.isNaN(Number(v)) ? null : Number(v));

async function buildForm(fields, files) {
  const form = new FormData();
  for (const [key, value] of Object.entries(fields)) {
    if (value !== undefined && value !== null && value !== '') form.append(key, String(value));
  }
  for (const [key, list] of Object.entries(files)) {
    for (const f of list ?? []) {
      if (Platform.OS === 'web' && f?.uri) {
        // Web preview: read the picked blob:/data: URI into a real file
        const blob = await (await fetch(f.uri)).blob();
        form.append(key, new File([blob], f.name ?? 'upload', { type: f.type || blob.type }));
      } else {
        form.append(key, f);
      }
    }
  }
  return form;
}

const upload = (url, form) => api.post(url, form, {
  headers: { 'Content-Type': 'multipart/form-data' }, timeout: UPLOAD_TIMEOUT_MS,
});

let zonesCache = null;
async function publicZones() {
  if (!zonesCache) zonesCache = api.get('/citizen/zones').then((r) => r.data).catch((e) => { zonesCache = null; throw e; });
  return zonesCache;
}
const sameName = (a, b) => String(a ?? '').trim().toLowerCase() === String(b ?? '').trim().toLowerCase();

/** GPS from the form, else the centre of the chosen zone (the API needs a point to route the report). */
async function pointFor(lat, lng, zoneName) {
  if (lat !== null && lng !== null) return { lat, lng, approximate: false };
  if (!zoneName) return null;
  const zone = (await publicZones()).find((z) => sameName(z.name, zoneName));
  return zone ? { lat: zone.center_lat, lng: zone.center_lng, approximate: true } : null;
}

const ack = (r, type, extra = {}) => ({
  reportId: r.reference, id: r.reference, type, status: STATUS[r.status] ?? 'SUBMITTED',
  plate: r.plate ?? undefined, submittedAt: r.created_at, ...extra,
});

// ---------------------------------------------------------------------------
// Endpoint surface used by the screens and hooks/queries.js
// ---------------------------------------------------------------------------
export const endpoints = {
  auth: {
    /** { fullName, email, cnic, phone, password } -> { userId, maskedDestination, devOtp } (code emailed) */
    register: async (p) => {
      const { data } = await api.post('/auth/register', {
        name: p.fullName, email: p.email, password: p.password, cnic: p.cnic, phone: p.phone, consent: p.consent !== false,
      });
      return ok({ userId: data.user_id, maskedDestination: data.otp_sent_to, devOtp: data.dev_otp ?? null });
    },
    /**
     * Password step. Citizens then confirm a 6-digit code emailed to them:
     * -> { challengeId, maskedDestination, devOtp } or, if the server skips the code, { session }.
     */
    login: async ({ email, password }) => {
      const { data } = await api.post('/auth/login', { email, password });
      if (data.access_token) return ok({ session: toSession(data) });
      if (data.method !== 'email') throw clientError('This app is for citizens. Staff sign in on the IVVSP dashboard.', 403);
      return ok({ challengeId: data.mfa_token, maskedDestination: data.sent_to, devOtp: data.dev_otp ?? null });
    },
    /** { challengeId, otp } after login, or { userId, otp } right after registration -> session */
    verifyOtp: async ({ challengeId, userId, otp }) => {
      const { data } = userId
        ? await api.post('/auth/verify-otp', { user_id: userId, code: otp })
        : await api.post('/auth/mfa/verify', { mfa_token: challengeId, code: otp });
      return ok(toSession(data));
    },
    resendOtp: async ({ challengeId, userId }) => {
      const { data } = userId
        ? await api.post('/auth/resend-otp', { user_id: userId })
        : await api.post('/auth/mfa/resend', { mfa_token: challengeId });
      return ok({ maskedDestination: data.otp_sent_to ?? data.sent_to, devOtp: data.dev_otp ?? null });
    },
    forgotPassword: async ({ email }) => ok((await api.post('/auth/forgot-password', { email })).data),
    resetPassword: async ({ email, code, password }) =>
      ok((await api.post('/auth/reset-password', { email, code, new_password: password })).data),
    changePassword: async ({ currentPassword, newPassword }) => {
      const { data } = await api.post('/auth/change-password', { current_password: currentPassword, new_password: newPassword });
      if (data.session) {
        await authStore.setTokens({ accessToken: data.session.access_token, refreshToken: data.session.refresh_token,
          mediaToken: data.session.media_token });
      }
      return ok(data);
    },
    logout: async ({ refreshToken = authStore.getRefreshToken() } = {}) =>
      ok((await api.post('/auth/logout', refreshToken ? { refresh_token: refreshToken } : {})).data),
    me: async () => ok(mapUser((await api.get('/auth/me')).data)),
    savePushToken: async (pushToken) => ok((await api.put('/auth/push-token', { push_token: pushToken })).data),
  },

  // FR-10: vehicle status check
  vehicle: {
    status: async (plate) => {
      const { data } = await api.get(`/citizen/vehicle-status/${encodeURIComponent(plate)}`);
      const status = VEHICLE_STATUS[data.registration_status] ?? 'UNREGISTERED';
      return ok({
        status, plate: data.plate_display ?? data.plate, checkedAt: new Date().toISOString(),
        make: data.make ?? undefined, model: data.model ?? undefined, color: data.color ?? undefined,
        yearOfManufacture: data.year ?? undefined, verifiedAt: data.last_verified_at ?? undefined,
        watchlistReason: status === 'STOLEN' ? data.message : undefined,
        suspicious: data.public_flag === 'suspicious', message: data.message,
      });
    },
  },

  // SOS: { id, reference, kind, status: sent | unanswered | accepted | closed, covered, located, safe }
  sos: {
    open: async () => ok((await api.get('/citizen/sos')).data),
    get: async (id) => ok((await api.get(`/citizen/sos/${id}`)).data),
    call: async ({ kind, point }) => ok((await api.post('/citizen/sos', { kind, ...point })).data),
    location: async ({ id, point }) => ok((await api.post(`/citizen/sos/${id}/location`, point)).data),
    safe: async (id) => ok((await api.post(`/citizen/sos/${id}/safe`)).data),
  },

  // FR-14: personal vehicle monitoring
  vehicles: {
    mine: async () => {
      const { data } = await api.get('/citizen/vehicles');
      const since = Date.now() - 30 * 86400_000;
      const vehicles = await Promise.all(data.map(async (v, i) => {
        let sightings = [];
        try { sightings = (await api.get(`/citizen/vehicles/${v.id}/sightings`, { params: { days: 30 } })).data; } catch { /* counts stay 0 */ }
        const recent = sightings.filter((s) => new Date(s.detected_at).getTime() >= since);
        return {
          id: String(v.id), plate: v.plate_display ?? v.plate, make: v.make, model: v.model, color: v.color,
          yearOfManufacture: v.year, isPrimary: i === 0,
          monitoringStatus: monitoring(v),
          verification: String(v.verification ?? 'pending').toUpperCase(),
          detectionCount: recent.length, alertCount: v.moved || v.reported_stolen ? 1 : 0,
          lastDetectedAt: recent[0]?.detected_at ?? null, createdAt: v.created_at,
          lock: {
            on: v.locked, from: v.night_lock_from, to: v.night_lock_to, stolen: v.reported_stolen,
            moved: v.moved ? { at: v.moved.seen_at, camera: v.moved.camera_name } : null,
          },
        };
      }));
      return ok({ vehicles });
    },
    /** Add-vehicle form -> API. The first photo is the registration document (proof of ownership). */
    create: async (form) => {
      const { fields, files } = readForm(form);
      const document = (files.document ?? files.ownershipProof ?? files.photos ?? [])[0];
      if (!document) throw clientError('Add a photo of the vehicle registration document as proof of ownership.');
      const { data } = await upload('/citizen/vehicles', await buildForm({
        plate: fields.plate, make: fields.make, model: fields.model, color: fields.color,
        year: fields.yearOfManufacture ?? fields.year, notify_pref: 'push',
      }, { document: [document] }));
      return ok({
        id: String(data.id), plate: data.plate_display ?? data.plate, make: data.make, model: data.model,
        color: data.color, yearOfManufacture: data.year, monitoringStatus: monitoring(data),
        verification: String(data.verification).toUpperCase(), createdAt: data.created_at,
      });
    },
    /** One change to the protection of a vehicle: `locked`, the nightly hours `from` and `to`, `stolen` or `found`. */
    protect: async ({ id, locked, from, to, stolen, found, note }) => {
      const url = `/citizen/vehicles/${id}`;
      if (stolen) return ok((await api.post(`${url}/stolen`, { note: note?.trim() || null })).data);
      if (found) return ok((await api.post(`${url}/found`)).data);
      const changes = locked === undefined ? { night_lock_from: from, night_lock_to: to } : { locked };
      return ok((await api.patch(url, changes)).data);
    },
    /** Sightings of one of my vehicles (last 90 days; the API shares camera and zone only). */
    detections: async ({ vehicleId, plate, page = 1 } = {}) => {
      let id = vehicleId;
      if (!id && plate) {
        const mine = (await api.get('/citizen/vehicles')).data;
        id = mine.find((v) => [v.plate, v.plate_display].some((p) => sameName(String(p).replace(/-/g, ''), String(plate).replace(/-/g, ''))))?.id;
      }
      if (!id || Number(page) > 1) return ok({ detections: [], total: 0, page: Number(page), hasMore: false });
      let data;
      try {
        ({ data } = await api.get(`/citizen/vehicles/${id}/sightings`, { params: { days: 90 } }));
      } catch (error) {
        // 403 until an officer has checked the registration document: a waiting state, not a failure
        if (error?.status === 403) return ok({ detections: [], total: 0, page: 1, hasMore: false, pendingVerification: true });
        throw error;
      }
      const detections = data.map((s, i) => ({
        id: `${s.detected_at}-${i}`, plate, camera: { name: s.camera_name, zone: s.zone_name ?? undefined },
        cameraName: s.camera_name, zone: s.zone_name ?? undefined, city: 'Lahore',
        isAlert: false, capturedAt: s.detected_at, detectedAt: s.detected_at,
      }));
      return ok({ detections, total: detections.length, page: 1, hasMore: false });
    },
  },

  // FR-11: advisories and zone incident summaries
  advisories: {
    list: async ({ city, zone } = {}) => {
      const zones = await publicZones();
      const label = cityLabel(city);
      const inCity = zones.filter((z) => !city || sameName(z.city, label));
      if (city && !inCity.length) return ok({ advisories: [] });   // no IVVSP coverage in that city yet
      const chosen = zone ? inCity.find((z) => sameName(z.name, zone)) : null;
      if (zone && !chosen) return ok({ advisories: [] });
      const { data } = await api.get('/citizen/advisories', { params: chosen ? { zone_id: chosen.id } : undefined });
      const byId = Object.fromEntries(zones.map((z) => [z.id, z]));
      return ok({
        advisories: data.map((a) => ({
          id: String(a.id), title: a.title, body: a.body, severity: 'MEDIUM',
          city: byId[a.zone_id]?.city ?? label ?? 'Lahore', zone: byId[a.zone_id]?.name ?? undefined,
          area: byId[a.zone_id] ? undefined : 'All zones', publishedAt: a.created_at, expiresAt: null,
        })),
      });
    },
    incidentSummary: async ({ city, zone } = {}) => {
      const label = cityLabel(city);
      const { data } = await api.get('/citizen/safety-summary', { params: label ? { city: label } : undefined });
      const rows = zone ? data.filter((z) => sameName(z.zone_name, zone)) : data;
      if (!rows.length) return ok(null);
      const week = rows.reduce((n, z) => n + z.incidents_last_7_days, 0);
      const month = rows.reduce((n, z) => n + z.incidents_last_30_days, 0);
      const earlierWeekly = Math.max(0, month - week) / 3.3;
      const trend = week > earlierWeekly * 1.2 + 1 ? 'RISING' : week < earlierWeekly * 0.8 - 1 ? 'FALLING' : 'STABLE';
      const worst = rows.map((z) => z.level).includes('high') ? 'high' : rows.map((z) => z.level).includes('moderate') ? 'moderate' : 'low';
      return ok({
        city: label, zone: zone ?? null, totalIncidents: week, level: LEVEL[worst], periodLabel: 'Last 7 days',
        trend, topCategory: null, snapshotDate: new Date().toISOString(),
      });
    },
  },

  reports: {
    /** "It is not solved": open an answered report again. */
    reopen: async ({ report, message }) => ok((await api.post(`/citizen/${report.type === 'TRAFFIC_COMPLAINT' ? 'complaints' : 'reports'}/${report.id}/reopen`, { message })).data),
    /** Reports and complaints in one list, newest first. */
    mine: async () => {
      await ensureMediaToken();
      const [reports, complaints] = await Promise.all([api.get('/citizen/reports'), api.get('/citizen/complaints')]);
      const list = [
        ...reports.data.map((r) => trackedItem(r, REPORT_TYPE[r.report_type] ?? 'SUSPICIOUS_ACTIVITY')),
        ...complaints.data.map((c) => ({ ...trackedItem(c, 'TRAFFIC_COMPLAINT'), category: String(c.category).toUpperCase() })),
      ].sort((a, b) => new Date(b.createdAt) - new Date(a.createdAt));
      return ok({ reports: list });
    },
    // FR-12: suspicious vehicle
    createSuspicious: async (form) => {
      const { fields, files } = readForm(form);
      const point = await pointFor(num(fields.latitude), num(fields.longitude), fields.zone);
      if (!point) throw clientError('Attach your GPS location, or choose the zone where you saw the vehicle.');
      const details = [
        fields.reason && `Reason: ${sentence(fields.reason)}.`,
        fields.observation && `The vehicle was ${humanize(fields.observation)}.`,
        point.approximate && 'No GPS: location is the centre of the chosen zone.',
      ].filter(Boolean).join(' ');
      const { data } = await upload('/citizen/reports', await buildForm({
        report_type: 'suspicious_vehicle', plate: fields.plate,
        description: [fields.description, details].filter(Boolean).join('\n\n'),
        address: [fields.landmark, fields.zone, cityLabel(fields.city)].filter(Boolean).join(', '),
        lat: point.lat, lng: point.lng, occurred_at: fields.occurredAt, time_margin_min: fields.timeMargin,
      }, { files: [...(files.photos ?? []), ...(files.videos ?? [])].slice(0, 5) }));
      return ok(ack(data, 'SUSPICIOUS_ACTIVITY', data.cross_reference?.on_watchlist ? { watchlistFlagged: true } : {}));
    },
    // FR-13: lost or stolen number plate
    createLostPlate: async (form) => {
      const { fields, files } = readForm(form);
      const stolen = fields.incident === 'VEHICLE_STOLEN';
      const attachments = [...(files.ownershipProof ?? []), ...(files.photos ?? [])].slice(0, 5);
      if (!attachments.length) throw clientError('Attach the vehicle registration document (or a photo of it) as proof of ownership.');
      const point = await pointFor(num(fields.lastSeenLatitude), num(fields.lastSeenLongitude), fields.lastSeenZone);
      const details = [
        fields.incident && `Incident: ${humanize(fields.incident)}.`,
        (fields.lastSeenZone || fields.lastSeenCity) && `Last seen: ${[fields.lastSeenZone, cityLabel(fields.lastSeenCity)].filter(Boolean).join(', ')}.`,
        fields.policeStation && `Reported to police station: ${fields.policeStation}.`,
        fields.contactUrgent === 'true' && 'The citizen asked to be contacted urgently.',
      ].filter(Boolean).join(' ');
      const { data } = await upload('/citizen/reports', await buildForm({
        report_type: stolen ? 'stolen_plate' : 'lost_plate', plate: fields.plate,
        description: [fields.description, details].filter(Boolean).join('\n\n') || details,
        address: [fields.lastSeenZone, cityLabel(fields.lastSeenCity)].filter(Boolean).join(', '),
        lat: point?.lat, lng: point?.lng,
      }, { files: attachments }));
      return ok(ack(data, 'LOST_STOLEN_PLATE'));
    },
  },

  // FR-15: public traffic complaints (voice notes are transcribed on the server)
  complaints: {
    create: async (form) => {
      const { fields, files } = readForm(form);
      const point = await pointFor(num(fields.latitude), num(fields.longitude), fields.zone);
      const address = [fields.landmark, fields.zone, cityLabel(fields.city)].filter(Boolean).join(', ');
      if (!point && !address) throw clientError('Attach your GPS location or describe where it happened.');
      const description = [fields.description, fields.vehicleDetails && `Vehicle: ${fields.vehicleDetails}`].filter(Boolean).join('\n\n');
      const voice = (files.voiceNote ?? files.audio ?? [])[0];
      const { data } = await upload('/citizen/complaints', await buildForm({
        category: String(fields.category ?? 'other').toLowerCase(), plate: fields.plate, description,
        address, lat: point?.lat, lng: point?.lng, occurred_at: fields.occurredAt, time_margin_min: fields.timeMargin,
      }, { files: (files.photos ?? []).slice(0, 5), ...(voice ? { audio: [voice] } : {}) }));
      return ok(ack(data, 'TRAFFIC_COMPLAINT'));
    },
  },

  // Societies, the resident's home and visitor passes
  visitors: {
    societies: async () => ok((await api.get('/citizen/societies')).data),
    memberships: async () => ok((await api.get('/citizen/memberships')).data.map((m) => ({
      id: m.id, societyId: m.society_id, societyName: m.society_name, unit: m.unit, status: m.status,
    }))),
    join: async ({ societyId, unit }) => ok((await api.post('/citizen/memberships', { society_id: societyId, unit })).data),
    passes: async () => ok((await api.get('/citizen/passes')).data.map((p) => ({
      id: p.id, reference: p.reference, plate: p.plate_display ?? p.plate, visitorName: p.visitor_name, unit: p.unit, gateNames: p.gate_names,
      validFrom: p.valid_from, validUntil: p.valid_until, status: p.status,
    }))),
    createPass: async ({ societyId, visitorName, plate, gateIds, from, until }) => ok((await api.post('/citizen/passes', {
      society_id: societyId, visitor_name: visitorName, plate, gate_ids: gateIds, valid_from: from.toISOString(), valid_until: until.toISOString(),
    })).data),
    cancelPass: async (id) => ok((await api.post(`/citizen/passes/${id}/cancel`)).data),
  },
  zones: async () => ok(await publicZones()),
  requestDeletion: async () => ok((await api.post('/citizen/deletion-request')).data),

  notifications: {
    mine: async () => ok((await api.get('/notifications')).data.map((n) => ({
      id: String(n.id), kind: n.kind, title: n.title, body: n.body, refType: n.ref_type, read: n.read, createdAt: n.created_at,
    }))),
    markRead: async (id) => ok((await api.post(id ? `/notifications/${id}/read` : '/notifications/read-all')).data),
  },
  health: async () => ok((await api.get('/system/ping')).data),
};

export default api;
