import { create } from 'zustand';
import * as secureStore from '../services/secureStore';

/**
 * Citizen session state (FR-01).
 *
 * `status` is an explicit enum rather than a boolean. A boolean cannot
 * distinguish "not signed in" from "we haven't read the Keychain yet", and
 * that ambiguity is what makes auth guards flicker on cold start.
 *
 *   idle          — store constructed, nothing read yet
 *   hydrating      — reading tokens from SecureStore
 *   authenticated — valid session
 *   unauthenticated — confirmed signed out
 */
export const AUTH_STATUS = {
  IDLE: 'idle',
  HYDRATING: 'hydrating',
  AUTHENTICATED: 'authenticated',
  UNAUTHENTICATED: 'unauthenticated',
};

export const useAuthStore = create((set, get) => ({
  user: null,
  accessToken: null,
  refreshToken: null,
  mediaToken: null,     // opens images/voice notes only; memory only, renewed with every refresh
  status: AUTH_STATUS.IDLE,

  /** Restore a persisted session. Safe to call more than once. */
  hydrate: async () => {
    if (get().status === AUTH_STATUS.HYDRATING) return;
    set({ status: AUTH_STATUS.HYDRATING });

    try {
      const [accessToken, refreshToken, user] = await Promise.all([
        secureStore.getAccessToken(),
        secureStore.getRefreshToken(),
        secureStore.getUser(),
      ]);

      // A refresh token without an access token (or vice versa) means the
      // pair was torn mid-write — treat as signed out rather than guessing.
      if (accessToken && refreshToken && user) {
        set({
          accessToken,
          refreshToken,
          user,
          status: AUTH_STATUS.AUTHENTICATED,
        });
      } else {
        await secureStore.clearSession();
        set({
          user: null,
          accessToken: null,
          refreshToken: null,
          status: AUTH_STATUS.UNAUTHENTICATED,
        });
      }
    } catch (error) {
      if (__DEV__) console.warn('[auth] hydrate failed:', error?.message);
      set({ status: AUTH_STATUS.UNAUTHENTICATED });
    }
  },

  /** Called after a successful login or OTP verification. */
  setSession: async ({ user, accessToken, refreshToken, mediaToken = null }) => {
    await secureStore.saveTokens({ accessToken, refreshToken });
    await secureStore.saveUser(user);
    set({
      user,
      accessToken,
      refreshToken,
      mediaToken,
      status: AUTH_STATUS.AUTHENTICATED,
    });
  },

  /**
   * Token rotation after a silent refresh. Keeps the current user so the
   * UI does not blank out mid-session.
   */
  setTokens: async ({ accessToken, refreshToken, mediaToken }) => {
    await secureStore.saveTokens({ accessToken, refreshToken });
    set((state) => ({
      accessToken,
      refreshToken: refreshToken ?? state.refreshToken,
      mediaToken: mediaToken ?? state.mediaToken,
    }));
  },

  /** Explicit sign-out. Also called by the API layer when refresh fails. */
  clearSession: async () => {
    await secureStore.clearSession();
    set({
      user: null,
      accessToken: null,
      refreshToken: null,
      mediaToken: null,
      status: AUTH_STATUS.UNAUTHENTICATED,
    });
  },

  /** Update the cached profile without touching tokens (e.g. after profile edit). */
  patchUser: async (patch) => {
    const current = get().user;
    if (!current) return;
    const next = { ...current, ...patch };
    await secureStore.saveUser(next);
    set({ user: next });
  },
}));

/**
 * Non-reactive read, for use inside the Axios interceptors where subscribing
 * to React state would be wrong.
 */
export const authStore = {
  getAccessToken: () => useAuthStore.getState().accessToken,
  getRefreshToken: () => useAuthStore.getState().refreshToken,
  getMediaToken: () => useAuthStore.getState().mediaToken,
  clearSession: () => useAuthStore.getState().clearSession(),
  setTokens: (tokens) => useAuthStore.getState().setTokens(tokens),
};

/** Convenience selector mirroring the old boolean API. */
export const selectIsAuthenticated = (state) =>
  state.status === AUTH_STATUS.AUTHENTICATED;
