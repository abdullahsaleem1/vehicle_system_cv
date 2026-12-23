// Central HTTP client for the real backend. Every REST call in the app goes through `http` below.
// Responsibilities: base URL, credentials (cookie or bearer), CSRF header, one silent token refresh on 401,
// and one normalised error shape ({ message, code, status, details }) for every failure, network errors included.
import axios from 'axios';
import useAuthStore from '../store/authStore';
import { API_URL, API_TIMEOUT_MS, AUTH_TRANSPORT, CSRF_COOKIE, CSRF_HEADER, ENDPOINTS } from '../config';
import { sessionFromTokens } from './backend';

export class ApiError extends Error {
  constructor(message, { code = 'ERROR', status = 0, details = {} } = {}) {
    super(message);
    this.name = 'ApiError';
    this.code = code;
    this.status = status;
    this.details = details; // backend extras, e.g. { attemptsLeft } on a failed login
  }
}

const api = axios.create({
  baseURL: API_URL,
  timeout: API_TIMEOUT_MS,
  headers: { 'Content-Type': 'application/json', Accept: 'application/json' },
  withCredentials: AUTH_TRANSPORT === 'cookie',
  xsrfCookieName: CSRF_COOKIE,
  xsrfHeaderName: CSRF_HEADER,
  withXSRFToken: AUTH_TRANSPORT === 'cookie' ? true : undefined,
});

api.interceptors.request.use((config) => {
  if (AUTH_TRANSPORT === 'bearer') {
    const token = useAuthStore.getState().accessToken;
    if (token) config.headers.Authorization = `Bearer ${token}`;
  }
  return config;
});

// Turn any axios failure into an ApiError with a message a user can read.
export const normalizeError = (err) => {
  if (err instanceof ApiError) return err;
  if (err?.code === 'ECONNABORTED') return new ApiError('The server took too long to respond. Please try again.', { code: 'TIMEOUT' });
  if (!err?.response) return new ApiError('Cannot reach the server. Check your connection and try again.', { code: 'NETWORK' });
  const { status, data } = err.response;
  const body = (data && typeof data === 'object') ? data : {};
  const fallback = {
    400: 'The request was not valid.', 401: 'Your session has ended. Please sign in again.', 403: 'You do not have permission to do that.',
    404: 'The requested record was not found.', 409: 'This record was changed by someone else. Refresh and try again.',
    413: 'The file is too large.', 422: 'Some fields are not valid.', 429: 'Too many requests. Please wait and try again.',
  }[status] || (status >= 500 ? 'The server had a problem. Please try again shortly.' : 'Request failed.');
  const { message, error, code, detail, ...rest } = body;
  // IVVSP API errors: {"detail": "text"} or, for validation, {"detail": [{"loc": [...], "msg": "..."}]}
  const detailMsg = typeof detail === 'string' ? detail
    : Array.isArray(detail) && detail[0]?.msg ? `${detail[0].loc?.slice(-1)[0] ? `${detail[0].loc.slice(-1)[0]}: ` : ''}${detail[0].msg}` : null;
  const retryAfter = status === 429 ? Number(err.response.headers?.['retry-after']) || undefined : undefined;
  return new ApiError(message || detailMsg || (typeof error === 'string' ? error : null) || fallback, {
    code: code || (status === 401 ? 'UNAUTHENTICATED' : status === 403 ? 'FORBIDDEN' : status === 429 ? 'LOCKED' : `HTTP_${status}`),
    status, details: retryAfter ? { ...rest, retryAfter } : rest,
  });
};

// ---- silent refresh: one request at a time, then retry the original call once ----
let refreshing = null;
const AUTH_PATHS = Object.values(ENDPOINTS.auth);
let onSessionExpired = () => {};
export const setSessionExpiredHandler = (fn) => { onSessionExpired = fn; };

export const refreshSession = () => {
  if (!refreshing) {
    const { refreshToken } = useAuthStore.getState();
    if (!refreshToken) return Promise.reject(new ApiError('Your session has ended. Please sign in again.', { code: 'UNAUTHENTICATED', status: 401 }));
    refreshing = api.post(ENDPOINTS.auth.refresh, { refresh_token: refreshToken })
      .then((res) => {
        const session = sessionFromTokens(res.data ?? {});
        useAuthStore.getState().setTokens(session);
        return session;
      })
      .finally(() => { refreshing = null; });
  }
  return refreshing;
};

api.interceptors.response.use(
  (res) => res,
  async (err) => {
    const original = err.config || {};
    const isAuthCall = AUTH_PATHS.some((p) => original.url?.endsWith(p));
    if (err.response?.status === 401 && !original._retried && !isAuthCall) {
      original._retried = true;
      try {
        await refreshSession();
        return api(original);
      } catch {
        onSessionExpired();
      }
    }
    return Promise.reject(normalizeError(err));
  }
);

// Fill :params in an endpoint template.
export const path = (template, params = {}) => template.replace(/:(\w+)/g, (_, k) => encodeURIComponent(params[k]));

// Unwrap `{ data: ... }` envelopes (envelope format TO CONFIRM; plain bodies also work).
const unwrap = (res) => (res.data && typeof res.data === 'object' && 'data' in res.data ? res.data.data : res.data);

export const http = {
  get: (url, params) => api.get(url, { params }).then(unwrap),
  file: (url) => api.get(url, { responseType: 'blob', timeout: 0 }).then((res) => res.data),
  post: (url, body, config) => api.post(url, body, config).then(unwrap),
  put: (url, body) => api.put(url, body).then(unwrap),
  patch: (url, body) => api.patch(url, body).then(unwrap),
  del: (url) => api.delete(url).then(unwrap),
  upload: (url, formData, onProgress) => api.post(url, formData, {
    headers: { 'Content-Type': 'multipart/form-data' },
    onUploadProgress: onProgress ? (e) => onProgress(Math.round((e.loaded / (e.total || 1)) * 100)) : undefined,
  }).then(unwrap),
};

export default api;
