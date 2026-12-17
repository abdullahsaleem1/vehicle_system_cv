import axios from 'axios';
import { API_BASE_URL, REQUEST_TIMEOUT_MS } from '../constants/config';
import { authStore } from '../store/authStore';

/**
 * HTTP client (NFR-22: authenticated session integrity).
 *
 * Two behaviours matter here:
 *
 * 1. Token attachment — the access token is read non-reactively from the
 *    auth store at request time, never captured in a closure.
 *
 * 2. Single-flight refresh — on a 401 we refresh once and queue every other
 *    in-flight 401 behind that same refresh. Without the queue, a screen
 *    firing three parallel requests produces three concurrent refreshes, the
 *    API rotates the refresh token each time, and all but the last one fail —
 *    logging the citizen out during ordinary use.
 */

export const api = axios.create({
  baseURL: API_BASE_URL,
  timeout: REQUEST_TIMEOUT_MS,
  headers: { 'Content-Type': 'application/json' },
  // 2xx only; anything else is handled by the response interceptor.
  validateStatus: (status) => status >= 200 && status < 300,
});

// ---------------------------------------------------------------------------
// Request: attach the bearer token.
// ---------------------------------------------------------------------------
api.interceptors.request.use((config) => {
  const token = authStore.getAccessToken();
  if (token) {
    config.headers = config.headers ?? {};
    config.headers.Authorization = `Bearer ${token}`;
  }
  return config;
});

// ---------------------------------------------------------------------------
// Single-flight refresh bookkeeping (module scope, not per-instance).
// ---------------------------------------------------------------------------
let refreshPromise = null;

/** Endpoints that must never trigger a refresh loop. */
const AUTH_FREE_PATHS = [
  '/auth/login',
  '/auth/register',
  '/auth/verify-otp',
  '/auth/refresh',
  '/auth/logout',
];

async function refreshAccessToken() {
  const refreshToken = authStore.getRefreshToken();
  if (!refreshToken) throw new Error('No refresh token available');

  // Bare axios, not `api` — must bypass this interceptor entirely.
  const { data } = await axios.post(
    `${API_BASE_URL}/auth/refresh`,
    { refreshToken },
    { headers: { 'Content-Type': 'application/json' }, timeout: REQUEST_TIMEOUT_MS },
  );

  const payload = data?.data ?? data;
  if (!payload?.accessToken) throw new Error('Refresh response missing accessToken');

  await authStore.setTokens({
    accessToken: payload.accessToken,
    refreshToken: payload.refreshToken,
  });

  return payload.accessToken;
}

// ---------------------------------------------------------------------------
// Response: normalise errors, transparently refresh once on 401.
// ---------------------------------------------------------------------------
api.interceptors.response.use(
  (response) => response,
  async (error) => {
    const { response, config } = error ?? {};

    const status = response?.status;
    const originalUrl = config?.url ?? '';
    const isAuthFree = AUTH_FREE_PATHS.some((path) => originalUrl.includes(path));

    // Retry exactly once — `_retry` prevents an infinite loop if the new
    // token is also rejected.
    if (status === 401 && config && !config._retry && !isAuthFree) {
      config._retry = true;

      try {
        // Reuse an in-flight refresh rather than starting a second one.
        refreshPromise = refreshPromise ?? refreshAccessToken();
        const freshToken = await refreshPromise;

        config.headers = config.headers ?? {};
        config.headers.Authorization = `Bearer ${freshToken}`;
        return await api.request(config);
      } catch (refreshError) {
        // Refresh token is dead: tear the session down. Stack.Protected in
        // app/_layout.jsx observes this and routes back to login.
        refreshPromise = null;
        await authStore.clearSession();
        return Promise.reject(
          normalizeError(
            refreshError?.code === 'ECONNABORTED'
              ? { response: { status: 408, data: { message: 'Request timed out.' } } }
              : {
                  response: {
                    status: 401,
                    data: { message: 'Your session has expired. Please sign in again.' },
                  },
                },
          ),
        );
      } finally {
        refreshPromise = null;
      }
    }

    return Promise.reject(normalizeError(error));
  },
);

/**
 * Collapse the many shapes axios can produce into one predictable object so
 * screens never dig through `err.response?.data?.data?.errors`.
 */
export function normalizeError(error) {
  const status = error?.response?.status ?? error?.status ?? 0;
  const data = error?.response?.data;

  let message = 'Something went wrong. Please try again.';
  let fields = null;

  if (data && typeof data === 'object') {
    if (typeof data.message === 'string' && data.message) message = data.message;
    else if (Array.isArray(data.errors) && data.errors[0]?.message) {
      message = data.errors[0].message;
    } else if (typeof data.error === 'string' && data.error) message = data.error;

    fields = data.errors ?? null;
  }

  // Network / connectivity fallbacks.
  if (!error?.response) {
    if (error?.code === 'ECONNABORTED') message = 'The request timed out. Check your connection.';
    else if (error?.code === 'ERR_NETWORK' || /Network Error/i.test(error?.message ?? '')) {
      message = 'Cannot reach the IVVSP server. Check your internet connection.';
    }
  }

  return {
    status,
    message,
    fields,
    isNetworkError: !error?.response,
    isUnauthorized: status === 401,
    isValidationError: status === 400 || status === 422,
    original: error,
  };
}

/** Unwrap `{ success, data }` so callers work with payloads directly. */
export function unwrap(response) {
  return response?.data?.data ?? response?.data ?? response;
}

// ---------------------------------------------------------------------------
// Endpoint surface. Mirrors the IVVSP_backend contract exactly — if you
// change a path here, change it there.
// ---------------------------------------------------------------------------
export const endpoints = {
  auth: {
    register: (payload) => api.post('/auth/register', payload),
    login: (payload) => api.post('/auth/login', payload),
    verifyOtp: (payload) => api.post('/auth/verify-otp', payload),
    logout: (payload) => api.post('/auth/logout', payload),
    me: () => api.get('/auth/me'),
  },
  // FR-10 — vehicle status check
  vehicle: {
    status: (plate) => api.get('/vehicles/status', { params: { plate } }),
  },
  // FR-14 — personal vehicle monitoring
  vehicles: {
    mine: () => api.get('/vehicles/mine'),
    create: (formData) =>
      api.post('/vehicles', formData, {
        headers: { 'Content-Type': 'multipart/form-data' },
        timeout: 120000,
      }),
    detections: (params) => api.get('/vehicles/detections', { params }),
  },
  // FR-11 — advisories + zone incident summaries
  advisories: {
    list: (params) => api.get('/advisories', { params }),
    incidentSummary: (params) => api.get('/incidents/summary', { params }),
  },
  reports: {
    mine: () => api.get('/reports/mine'),
    // FR-12 — suspicious vehicle
    createSuspicious: (formData) =>
      api.post('/reports/suspicious', formData, {
        headers: { 'Content-Type': 'multipart/form-data' },
        timeout: 120000,
      }),
    // FR-13 — lost / stolen number plate
    createLostPlate: (formData) =>
      api.post('/plates/lost', formData, {
        headers: { 'Content-Type': 'multipart/form-data' },
        timeout: 120000,
      }),
  },
  // FR-15 — public traffic complaints
  complaints: {
    create: (formData) =>
      api.post('/complaints', formData, {
        headers: { 'Content-Type': 'multipart/form-data' },
        timeout: 120000,
      }),
  },
  health: () => api.get('/health'),
};

export default api;
