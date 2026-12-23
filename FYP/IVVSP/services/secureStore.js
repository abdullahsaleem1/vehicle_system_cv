import * as SecureStore from 'expo-secure-store';
import { Platform } from 'react-native';

/**
 * Secure credential storage (FR-01, NFR-13, NFR-22).
 *
 * JWTs never touch AsyncStorage: on Android they are encrypted with the
 * Keystore via `expo-secure-store`, on iOS they live in the Keychain.
 *
 * NOTE on iOS: Keychain entries survive app uninstall/reinstall for the same
 * bundle ID, so a token can outlive the app. Every read therefore also accepts
 * an explicit "session is stale" reset path in the auth store.
 */

const NAMESPACE = 'ivvsp';

const KEYS = {
  accessToken: `${NAMESPACE}.accessToken`,
  refreshToken: `${NAMESPACE}.refreshToken`,
  user: `${NAMESPACE}.user`,
  lastPlate: `${NAMESPACE}.lastPlate`,
  language: `${NAMESPACE}.language`,
};

/**
 * SecureStore rejects values over roughly 2 KB on some iOS releases.
 * Anything bigger must go to AsyncStorage instead. User profile is small,
 * but guard anyway so a future field addition cannot crash startup.
 */
const SECURE_STORE_VALUE_LIMIT = 1900;

const isWeb = Platform.OS === 'web';

/**
 * Web has no SecureStore. localStorage is the only option there; native
 * platforms never reach this branch.
 */
const webStore = {
  get: (key) => {
    try {
      return Promise.resolve(globalThis.localStorage?.getItem(key) ?? null);
    } catch {
      return Promise.resolve(null);
    }
  },
  set: (key, value) => {
    try {
      globalThis.localStorage?.setItem(key, value);
    } catch {
      /* quota or private mode — auth simply won't persist */
    }
    return Promise.resolve();
  },
  remove: (key) => {
    try {
      globalThis.localStorage?.removeItem(key);
    } catch {
      /* ignore */
    }
    return Promise.resolve();
  },
};

async function read(key) {
  if (isWeb) return webStore.get(key);
  try {
    return await SecureStore.getItemAsync(key);
  } catch {
    // A corrupt or device-migrated entry must not brick the app.
    return null;
  }
}

async function write(key, value) {
  if (isWeb) return webStore.set(key, value);
  try {
    if (value === null || value === undefined) {
      await SecureStore.deleteItemAsync(key);
      return;
    }
    if (value.length > SECURE_STORE_VALUE_LIMIT) {
      throw new Error(
        `Refusing to write ${key}: value exceeds SecureStore's practical size limit.`,
      );
    }
    await SecureStore.setItemAsync(key, value, {
      keychainAccessible: SecureStore.WHEN_UNLOCKED,
    });
  } catch (error) {
    // Surface the failure in dev, degrade gracefully in production.
    if (__DEV__) console.warn(`[secureStore] write failed for ${key}:`, error?.message);
  }
}

async function remove(key) {
  if (isWeb) return webStore.remove(key);
  try {
    await SecureStore.deleteItemAsync(key);
  } catch {
    /* already gone */
  }
}

/** Persist the token pair. Access + refresh are stored separately. */
export async function saveTokens({ accessToken, refreshToken }) {
  if (accessToken) await write(KEYS.accessToken, accessToken);
  if (refreshToken) await write(KEYS.refreshToken, refreshToken);
}

export async function getAccessToken() {
  return read(KEYS.accessToken);
}

export async function getRefreshToken() {
  return read(KEYS.refreshToken);
}

/** Persist the serialised citizen profile for offline session restore. */
export async function saveUser(user) {
  await write(KEYS.user, user ? JSON.stringify(user) : null);
}

export async function getUser() {
  const raw = await read(KEYS.user);
  if (!raw) return null;
  try {
    return JSON.parse(raw);
  } catch {
    await remove(KEYS.user);
    return null;
  }
}

/** Remember the last plate the citizen checked (FR-10 convenience). */
export async function saveLastPlate(plate) {
  await write(KEYS.lastPlate, plate ?? null);
}

export async function getLastPlate() {
  return read(KEYS.lastPlate);
}

/** The chosen language stays after signing out. */
export async function saveLanguage(code) {
  await write(KEYS.language, code);
}

export async function getLanguage() {
  return read(KEYS.language);
}

/** Wipe everything on sign-out. Must be complete — a stale token is a risk. */
export async function clearSession() {
  await Promise.all([
    remove(KEYS.accessToken),
    remove(KEYS.refreshToken),
    remove(KEYS.user),
  ]);
}

/** True when this platform can actually persist credentials. */
export async function isSecureStorageAvailable() {
  if (isWeb) return false;
  try {
    return await SecureStore.isAvailableAsync();
  } catch {
    return false;
  }
}

export const STORAGE_KEYS = KEYS;
