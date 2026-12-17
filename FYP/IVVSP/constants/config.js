import Constants from 'expo-constants';
import { Platform } from 'react-native';
import { useAuthStore } from '../store/authStore';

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
  android: 'http://10.0.2.2:8080/api/v1',
  ios: 'http://localhost:8080/api/v1',
  default: 'http://localhost:8080/api/v1',
});

const rawBaseUrl =
  process.env.EXPO_PUBLIC_API_URL ??
  Constants.expoConfig?.extra?.apiUrl ??
  DEFAULT_HOST_BY_PLATFORM;

/** Strip any trailing slash so `${baseURL}/auth/login` never doubles up. */
export const API_BASE_URL = String(rawBaseUrl).replace(/\/+$/, '');

/**
 * Absolute URL for a protected media path (e.g. `/media/...`). The API serves media only with the
 * media token (`?token=`), which opens files and nothing else.
 */
export function assetUrl(path) {
  if (!path) return null;
  const origin = API_BASE_URL.replace(/\/api(\/v\d+)?\/?$/, '');
  const url = /^https?:\/\//i.test(path) ? path : `${origin}${path.startsWith('/') ? path : `/${path}`}`;
  const token = useAuthStore.getState().mediaToken;
  return token && url.startsWith(origin) ? `${url}${url.includes('?') ? '&' : '?'}token=${encodeURIComponent(token)}` : url;
}

/** Upload constraints — mirrored by the API; kept here to fail fast on-device. */
export const UPLOAD_LIMITS = {
  photo: { maxCount: 5, maxSizeMb: 10, types: ['image/jpeg', 'image/png', 'image/heic', 'image/webp'] },
  // iPhones record .mov (video/quicktime); the API accepts both.
  video: { maxCount: 2, maxSizeMb: 40, types: ['video/mp4', 'video/quicktime'] },
  audio: { maxCount: 1, maxSizeMb: 15, types: ['audio/mp4', 'audio/mpeg', 'audio/aac', 'audio/wav', 'audio/x-wav'] },
  document: { maxCount: 1, maxSizeMb: 10, types: ['image/jpeg', 'image/png', 'application/pdf'] },
};

/** Axios timeout — evidence uploads are slow on 3G, so they get their own. */
export const REQUEST_TIMEOUT_MS = 20000;
export const UPLOAD_TIMEOUT_MS = 120000;

export const APP_NAME = 'IVVSP Citizen';
