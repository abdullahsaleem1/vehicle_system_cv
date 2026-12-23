// ---------------------------------------------------------------------------
// Central switches.
// ---------------------------------------------------------------------------
// VITE_DEMO=1 runs the whole dashboard on the in-browser demo data (src/data, src/store/dataStore.js), with no backend.
// Default: the IVVSP API. Each switch can still be flipped on its own while debugging.
const DEMO = import.meta.env.VITE_DEMO === '1';
export const USE_MOCK_AUTH = DEMO;       // true = demo users in the browser; false = API /auth endpoints
export const USE_MOCK_REALTIME = DEMO;   // true = simulated camera/ANPR engine; false = API WebSocket /ws
export const USE_MOCK_DATA = DEMO;       // true = modules read/write the local demo store; false = REST calls (see ENDPOINTS)
export const REQUIRE_OTP = true;         // demo only: two-factor OTP after password (in API mode the backend decides)
export const MOCK_OTP = '123456';        // demo OTP

// The API runs on port 8080 of the backend laptop. By default the dashboard talks to the same host it was opened
// from, so http://<laptop-ip>:5173 works from any machine on the LAN. Override with VITE_API_URL.
export const API_URL = import.meta.env.VITE_API_URL || `http://${window.location.hostname}:8080/api/v1`;
export const API_TIMEOUT_MS = 15000;

// The IVVSP API issues bearer tokens: the access token is kept in memory only. The refresh token is kept in
// sessionStorage (this tab only, cleared when the tab closes) so a page reload does not sign the user out.
// 'cookie' mode is kept for a cookie-based backend; the IVVSP API does not use it.
export const AUTH_TRANSPORT = import.meta.env.VITE_AUTH_TRANSPORT || 'bearer'; // the IVVSP API issues bearer tokens
export const CSRF_COOKIE = 'XSRF-TOKEN';
export const CSRF_HEADER = 'X-XSRF-TOKEN';

export const SESSION_MINUTES = 60;       // NFR-08: fallback session length when the backend does not send expiresIn
export const ALERT_ESCALATION_MIN = 30;  // UC-04: unacknowledged alerts escalate automatically (demo engine)
export const MAX_LOGIN_ATTEMPTS = 5;     // demo lockout; the backend enforces its own
export const LOCKOUT_SECONDS = 30;
export const HEALTH_REFRESH_SEC = 30;    // NFR-21: health dashboard refresh interval
export const RECONNECT_SEC = 5;          // UC-02: auto-reconnect interval

// ---------------------------------------------------------------------------
// IVVSP API routes (relative to API_URL). Contract: docs/api/openapi.json and docs/api/INTEGRATION.md in the main repo.
// Path params use :name. Pages never use these directly; only src/services does.
// ---------------------------------------------------------------------------
export const ENDPOINTS = {
  auth: {
    login: '/auth/login', refresh: '/auth/refresh', logout: '/auth/logout', me: '/auth/me',
    verifyOtp: '/auth/verify-otp', resendOtp: '/auth/resend-otp',
    mfaSetup: '/auth/mfa/setup', mfaEnable: '/auth/mfa/enable', mfaVerify: '/auth/mfa/verify',
    mfaDisable: '/auth/mfa/disable', mfaRecovery: '/auth/mfa/recovery-codes', changePassword: '/auth/change-password',
    forgotPassword: '/auth/forgot-password', resetPassword: '/auth/reset-password',
  },
  zones: '/zones', zone: '/zones/:id',
  cameras: '/cameras', camera: '/cameras/:id', cameraCheck: '/cameras/:id/check', cameraCheckUrl: '/cameras/check-url',
  cameraPreview: '/cameras/:id/preview', deviceKeys: '/cameras/:id/device-keys', deviceKey: '/cameras/:id/device-keys/:keyId',
  societies: '/societies', society: '/societies/:id', gates: '/gates', gate: '/gates/:id', gatePassages: '/gates/:id/passages',
  gateEvents: '/gate-events', visits: '/visits', visitSummary: '/visits/summary', passes: '/passes', passCancel: '/passes/:id/cancel',
  residents: '/residents', resident: '/residents/:id', roles: '/roles',
  contacts: '/contact-requests', contact: '/contact-requests/:id',
  webhooks: '/webhooks', webhook: '/webhooks/:id', webhookEvents: '/webhooks/events', webhookTest: '/webhooks/:id/test', webhookDeliveries: '/webhooks/:id/deliveries',
  detections: '/detections', describe: '/detections/describe', detectionPlate: '/detections/:id/plate', vehicle: '/vehicles/:plate', similar: '/detections/:id/similar', vehiclePath: '/vehicles/:plate/path',
  reportCameras: '/review/:source/:id/cameras', reportSearch: '/review/:source/:id/incident', deadlines: '/review/deadlines',
  sos: '/sos/:id', sosIncident: '/sos/:id/incident',
  incidents: '/incidents', incident: '/incidents/:id', incidentVehicles: '/incidents/:id/vehicles', incidentCase: '/incidents/:id/case',
  accident: '/safety/accidents/:id', accidentResponse: '/safety/accidents/:id/response', repeatDrivers: '/safety/drivers', driverWarning: '/safety/drivers/:plate/warning', dangerousRoads: '/safety/roads',
  alerts: '/alerts', alertAction: '/alerts/:id/actions',
  cases: '/cases', case: '/cases/:id', caseStatus: '/cases/:id/status', caseAssign: '/cases/:id/assign',
  caseArchive: '/cases/:id/archive', caseNotes: '/cases/:id/notes', caseEvidence: '/cases/:id/evidence', caseLinks: '/cases/:id/links',
  reports: '/review/reports', reportReview: '/review/reports/:id',
  complaints: '/review/complaints', complaintReview: '/review/complaints/:id',
  watchlist: '/watchlist', watchItem: '/watchlist/:id',
  users: '/users', officers: '/users/officers', user: '/users/:id', userPassword: '/users/:id/reset-password', userResetMfa: '/users/:id/reset-mfa', userUnlock: '/users/:id/unlock',
  privacy: '/settings/privacy', purgePreview: '/settings/privacy/purge/preview', purge: '/settings/privacy/purge',
  consents: '/consents',
  auditLogs: '/audit-logs', auditExport: '/audit-logs/export', auditVerify: '/audit-logs/verify', readiness: '/readiness',
  notifications: '/notifications', notificationRead: '/notifications/:id/read', notificationsReadAll: '/notifications/read-all',
  health: '/system/health', stats: '/stats/overview',
};
