// Authentication. Two interchangeable implementations behind one API (USE_MOCK_AUTH in config.js):
//  * demo : in-browser users from the data store. Passwords are salted SHA-256 hashes. NO tokens are issued: the demo is a
//           UI walkthrough, not a security boundary.
//  * real : the backend owns everything security-related: password check, OTP, JWT issue/validation, refresh rotation,
//           lockout and logout. The browser only stores the user profile; tokens stay in HttpOnly cookies or in memory.
import { useCallback } from 'react';
import { useNavigate } from 'react-router-dom';
import useAuthStore from '../store/authStore';
import useDataStore from '../store/dataStore';
import { http, ApiError, refreshSession, setSessionExpiredHandler } from './api';
import { resetRealtime } from './realtime';
import { USE_MOCK_AUTH, USE_MOCK_DATA, REQUIRE_OTP, MOCK_OTP, MAX_LOGIN_ATTEMPTS, LOCKOUT_SECONDS, ENDPOINTS } from '../config';
import { toDashUser, sessionFromTokens } from './backend';
import { hashPassword } from '../utils/sha256';
import { DEFAULT_PERMISSIONS, ROLE_BASE } from '../data/constants';

const wait = (ms) => new Promise((r) => setTimeout(r, ms));

// Shape every user the same way, whichever side it came from. Backend field names other than these are TO CONFIRM.
export const normalizeUser = (u) => {
  if (!u || !ROLE_BASE[u.role]) throw new ApiError('Your account has no dashboard role. Contact the super administrator.', { code: 'NO_ROLE' });
  const permissions = u.permissions && typeof u.permissions === 'object' ? u.permissions : DEFAULT_PERMISSIONS[u.role];
  if (!u.permissions && !USE_MOCK_AUTH) console.warn('[auth] backend user has no `permissions`; using the default matrix for', u.role);
  return {
    id: String(u.id ?? u._id), name: u.name || u.fullName || u.email, email: u.email, phone: u.phone || '',
    role: u.role, zoneId: u.zoneId ?? u.zone_id ?? null, active: u.active !== false, permissions: { ...permissions },
    zoneIds: u.zoneIds ?? null, gateIds: u.gateIds ?? null, societyId: u.societyId ?? null, can: u.can || [],
  };
};

// ------------------------------------------------------------------ demo implementation
const attempts = {}; // email -> { n, lockedUntil }
let pending = null;  // user waiting for the OTP step

const demoAuth = {
  login: async ({ email, password }) => {
    await wait(450);
    const key = String(email).trim().toLowerCase();
    const rec = attempts[key] || { n: 0, lockedUntil: 0 };
    if (rec.lockedUntil > Date.now()) {
      const secs = Math.ceil((rec.lockedUntil - Date.now()) / 1000);
      throw new ApiError(`Too many failed attempts. Try again in ${secs}s.`, { code: 'LOCKED', details: { retryAfter: secs } });
    }
    const user = useDataStore.getState().users.find((u) => u.email === key);
    if (!user || user.passHash !== hashPassword(key, password)) {
      rec.n += 1;
      if (rec.n >= MAX_LOGIN_ATTEMPTS) { rec.lockedUntil = Date.now() + LOCKOUT_SECONDS * 1000; rec.n = 0; }
      attempts[key] = rec;
      useDataStore.getState().logEvent('LOGIN_FAILED', key, 'Failed sign-in attempt', null, { id: user?.id || 'unknown', name: user?.name || key, role: user?.role || 'unknown' });
      throw new ApiError('Invalid email or password.', { code: 'INVALID', details: { attemptsLeft: rec.lockedUntil > Date.now() ? 0 : MAX_LOGIN_ATTEMPTS - rec.n, retryAfter: rec.lockedUntil > Date.now() ? LOCKOUT_SECONDS : undefined } });
    }
    if (!user.active) throw new ApiError('This account has been deactivated. Contact your super administrator.', { code: 'INACTIVE' });
    attempts[key] = { n: 0, lockedUntil: 0 };
    pending = user;
    if (REQUIRE_OTP) return { otpRequired: true, phone: user.phone, challengeId: null };
    return demoAuth.verifyOtp({ otp: MOCK_OTP });
  },
  verifyOtp: async ({ otp }) => {
    await wait(300);
    if (!pending) throw new ApiError('Your sign-in session expired. Please start again.', { code: 'EXPIRED' });
    if (otp !== MOCK_OTP) throw new ApiError('Incorrect verification code. Please try again.', { code: 'OTP' });
    const { passHash: _ph, ...safe } = pending; // eslint-disable-line no-unused-vars
    pending = null;
    // permissions are snapshotted at sign-in from the Privacy & Compliance matrix: changes apply from the next sign-in
    const user = normalizeUser({ ...safe, permissions: useDataStore.getState().settings.permissions[safe.role] });
    useDataStore.getState().logEvent('LOGIN', user.email, 'Signed in', user.zoneId, { id: user.id, name: user.name, role: user.role, zoneId: user.zoneId });
    return { user, session: {} };
  },
  resendOtp: async () => { await wait(300); },
  logout: async () => {
    const u = useAuthStore.getState().user;
    if (u) useDataStore.getState().logEvent('LOGOUT', u.email, 'Signed out');
  },
  restoreSession: async () => true,
};

// ------------------------------------------------------------------ backend implementation (IVVSP API)
// POST /auth/login returns tokens, or for staff with two-factor an MfaChallenge { mfa_required, mfa_setup, mfa_token }.
// mfa_setup: the account must add an authenticator app first (/auth/mfa/setup + /auth/mfa/enable), otherwise the
// app's 6-digit code (or a recovery code) goes to /auth/mfa/verify. The challenge token lives only in this module.
let challenge = null;   // { token, setup, name }
const signedIn = (body) => ({ user: normalizeUser(toDashUser(body.user)), session: sessionFromTokens(body) });
const needChallenge = () => {
  if (!challenge) throw new ApiError('Your sign-in session expired. Please start again.', { code: 'EXPIRED' });
  return challenge.token;
};
const expiredToRestart = (err) => {
  if (err?.status === 401) { challenge = null; return new ApiError('This sign-in step timed out. Please sign in again.', { code: 'EXPIRED' }); }
  return err;
};

const realAuth = {
  login: async ({ email, password }) => {
    const body = await http.post(ENDPOINTS.auth.login, { email, password });
    if (body.mfa_required) {
      challenge = { token: body.mfa_token, setup: !!body.mfa_setup, name: body.name };
      return { otpRequired: !body.mfa_setup, mfaSetup: !!body.mfa_setup, name: body.name };
    }
    challenge = null;
    return signedIn(body);
  },
  // First sign-in of an account that needs two-factor: the secret and otpauth link for the QR code
  mfaSetup: async () => {
    try {
      const r = await http.post(ENDPOINTS.auth.mfaSetup, { mfa_token: needChallenge() });
      return { secret: r.secret, uri: r.otpauth_uri, account: r.account };
    } catch (err) { throw expiredToRestart(err); }
  },
  mfaEnable: async ({ code }) => {
    try {
      const r = await http.post(ENDPOINTS.auth.mfaEnable, { mfa_token: needChallenge(), code });
      challenge = null;
      return { recoveryCodes: r.recovery_codes, ...signedIn(r.session) };
    } catch (err) { throw expiredToRestart(err); }
  },
  verifyOtp: async ({ otp }) => {
    try {
      const body = await http.post(ENDPOINTS.auth.mfaVerify, { mfa_token: needChallenge(), code: otp });
      challenge = null;
      return signedIn(body);
    } catch (err) { throw expiredToRestart(err); }
  },
  resendOtp: async () => {},
  logout: async () => {
    const { refreshToken } = useAuthStore.getState();
    await http.post(ENDPOINTS.auth.logout, refreshToken ? { refresh_token: refreshToken } : {});
  },
  // After a page reload the access token (memory only) is gone: refresh with the tab's refresh token, then confirm who is signed in.
  restoreSession: async () => {
    await refreshSession();
    const me = await http.get(ENDPOINTS.auth.me);
    useAuthStore.setState((s) => ({ user: normalizeUser(toDashUser(me)), verified: true, isAuthenticated: true, expiresAt: s.expiresAt }));
    return true;
  },
};

export const authService = USE_MOCK_AUTH ? demoAuth : realAuth;

// Sign out from anywhere (sidebar, header, session expiry, failed refresh).
export const signOutNow = async ({ callServer = true } = {}) => {
  if (callServer) { try { await authService.logout(); } catch (e) { console.warn('[auth] logout request failed', e); } }
  resetRealtime();
  // API mode: drop everything loaded for this user (resetDemo returns the store to its empty starting state)
  if (!USE_MOCK_DATA) useDataStore.getState().resetDemo();
  useAuthStore.getState().clearAuth();
};

export const useSignOut = () => {
  const navigate = useNavigate();
  return useCallback(async ({ silent } = {}) => {
    await signOutNow({ callServer: !silent });
    navigate('/login', { replace: true });
  }, [navigate]);
};

// A failed silent refresh anywhere ends the session.
setSessionExpiredHandler(() => {
  if (!useAuthStore.getState().isAuthenticated) return;
  signOutNow({ callServer: false });
  if (!window.location.pathname.startsWith('/login')) window.location.assign('/login?expired=1');
});

// ------------------------------------------------------------------ own account security (API mode)
export const accountService = {
  forgotPassword: (email) => http.post(ENDPOINTS.auth.forgotPassword, { email }),
  resetPassword: ({ email, code, password }) => http.post(ENDPOINTS.auth.resetPassword, { email, code, new_password: password }),
  // other devices are signed out; this tab continues with the fresh tokens the API returns
  changePassword: async ({ current, next }) => {
    const r = await http.post(ENDPOINTS.auth.changePassword, { current_password: current, new_password: next });
    if (r.session) useAuthStore.getState().setTokens(sessionFromTokens(r.session));
    return r;
  },
  startMfa: async () => {
    const r = await http.post(ENDPOINTS.auth.mfaSetup, {});
    return { secret: r.secret, uri: r.otpauth_uri, account: r.account };
  },
  enableMfa: async (code) => (await http.post(ENDPOINTS.auth.mfaEnable, { code })).recovery_codes,
  disableMfa: ({ password, code }) => http.post(ENDPOINTS.auth.mfaDisable, { password, code }),
  newRecoveryCodes: async (code) => (await http.post(ENDPOINTS.auth.mfaRecovery, { code })).recovery_codes,
  me: () => http.get(ENDPOINTS.auth.me),
};
