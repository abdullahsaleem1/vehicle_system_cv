import Constants from 'expo-constants';
import { Platform } from 'react-native';

/**
 * Runtime configuration.
 *
 * The API base URL is read from an `EXPO_PUBLIC_API_URL` env var at build
 * time (Expo inlines `EXPO_PUBLIC_*` automatically), falling back to
 * `app.json` -> `expo.extra.apiUrl`, then to a platform-appropriate default.
 *
 * Put your real values in `.env` (git-ignored), NOT here.
 */

/** Android emulators reach the host machine through 10.0.2.2, not localhost. */
const DEFAULT_HOST_BY_PLATFORM = Platform.select({
  android: 'http://10.0.2.2:5000/api',
  ios: 'http://localhost:5000/api',
  default: 'http://localhost:5000/api',
});

const rawBaseUrl =
  process.env.EXPO_PUBLIC_API_URL ??
  Constants.expoConfig?.extra?.apiUrl ??
  DEFAULT_HOST_BY_PLATFORM;

/** Strip any trailing slash so `${baseURL}/auth/login` never doubles up. */
export const API_BASE_URL = String(rawBaseUrl).replace(/\/+$/, '');

/** Absolute URL for a server-served upload path (e.g. `/uploads/…`). */
export function assetUrl(path) {
  if (!path) return null;
  if (/^https?:\/\//i.test(path)) return path;
  const origin = API_BASE_URL.replace(/\/api\/?$/, '');
  return `${origin}${path.startsWith('/') ? path : `/${path}`}`;
}

/** Upload constraints — mirrored by the API; kept here to fail fast on-device. */
export const UPLOAD_LIMITS = {
  photo: { maxCount: 5, maxSizeMb: 10, types: ['image/jpeg', 'image/png'] },
  video: { maxCount: 2, maxSizeMb: 40, types: ['video/mp4'] },
  audio: { maxCount: 1, maxSizeMb: 15, types: ['audio/mp4', 'audio/mpeg', 'audio/aac', 'audio/wav', 'audio/x-wav'] },
  document: { maxCount: 1, maxSizeMb: 10, types: ['image/jpeg', 'image/png', 'application/pdf'] },
};

/** Axios timeout — evidence uploads are slow on 3G, so they get their own. */
export const REQUEST_TIMEOUT_MS = 20000;
export const UPLOAD_TIMEOUT_MS = 120000;

export const APP_NAME = 'IVVSP Citizen';
