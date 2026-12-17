import { create } from 'zustand';
import { persist } from 'zustand/middleware';
import { SESSION_MINUTES, USE_MOCK_AUTH } from '../config';

// Session state.
//  * Persisted (localStorage): only the user profile, isAuthenticated and expiresAt, so a refresh keeps the UI in place.
//  * Access token: memory only.
//  * Refresh token: this browser tab only (sessionStorage), so a page reload keeps the session and closing the tab ends
//    it. After a reload the session is re-verified with the backend (see authService.restoreSession).
//  * The demo (USE_MOCK_AUTH) issues no tokens at all: it is a UI demonstration, not authentication.
const RT_KEY = 'ivvsp-rt';
const keepRefresh = (token) => {
  try {
    if (token) sessionStorage.setItem(RT_KEY, token);
    else sessionStorage.removeItem(RT_KEY);
  } catch { /* storage disabled: the session then lasts until the page is reloaded */ }
};
const storedRefresh = () => {
  try { return sessionStorage.getItem(RT_KEY); } catch { return null; }
};

const useAuthStore = create(
  persist(
    (set) => ({
      user: null,
      isAuthenticated: false,
      expiresAt: null,
      accessToken: null,
      mediaToken: null,
      refreshToken: storedRefresh(),
      verified: USE_MOCK_AUTH, // real mode: becomes true once the backend has confirmed the session in this tab

      setAuth: (user, { accessToken = null, refreshToken = null, mediaToken = null, expiresIn } = {}) => {
        keepRefresh(refreshToken);
        set({
          user, accessToken, refreshToken, mediaToken, isAuthenticated: true, verified: true,
          expiresAt: Date.now() + (expiresIn ? expiresIn * 1000 : SESSION_MINUTES * 60000),
        });
      },
      setTokens: ({ accessToken, refreshToken, mediaToken, expiresIn }) => {
        if (refreshToken) keepRefresh(refreshToken);
        set((s) => ({
          accessToken: accessToken ?? s.accessToken,
          mediaToken: mediaToken ?? s.mediaToken,
          refreshToken: refreshToken ?? s.refreshToken,
          expiresAt: expiresIn ? Date.now() + expiresIn * 1000 : s.expiresAt,
          verified: true,
        }));
      },
      clearAuth: () => {
        keepRefresh(null);
        set({ user: null, accessToken: null, mediaToken: null, refreshToken: null, isAuthenticated: false, expiresAt: null, verified: USE_MOCK_AUTH });
      },
    }),
    {
      name: 'ivvsp-auth',
      version: 2,
      partialize: (s) => ({ user: s.user, isAuthenticated: s.isAuthenticated, expiresAt: s.expiresAt }),
      migrate: (persisted) => ({ user: persisted?.user ?? null, isAuthenticated: !!persisted?.isAuthenticated, expiresAt: persisted?.expiresAt ?? null }),
    }
  )
);

export default useAuthStore;
