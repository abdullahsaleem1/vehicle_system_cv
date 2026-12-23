import { Platform } from 'react-native';
import { File } from 'expo-file-system';
import { UPLOAD_LIMITS } from '../constants/config';
import { t } from '../i18n';

/**
 * Multipart upload helpers (FR-12, FR-13, FR-14, FR-15).
 *
 * Every submission endpoint takes `multipart/form-data`. React Native's
 * `FormData` needs a `{ uri, name, type }` triple per file — passing an
 * `expo-file-system` `File` object directly is the documented modern path but
 * is still inconsistent on web, so we build the triple explicitly and keep a
 * `File` for size checks.
 */

/**
 * Build one multipart part for a picked asset.
 * `mimeType` falls back to a value derived from the file extension because
 * the picker omits it for some Android gallery providers.
 */
export function toFilePart(asset, { fieldName, type } = {}) {
  const uri = asset?.uri;
  if (!uri) return null;

  const name =
    asset.fileName ||
    uri.split('/').pop() ||
    `${fieldName ?? 'file'}-${Date.now()}.jpg`;

  const mimeType = asset.mimeType ?? guessMimeType(name);

  return {
    fieldName: fieldName ?? 'file',
    value: { uri, name, type: type ?? mimeType },
  };
}

/**
 * Append every asset to `form` under the same field name, which is what
 * multer's `upload.array(...)` expects on the server.
 */
export function appendAssets(form, assets, { fieldName, type } = {}) {
  let appended = 0;
  for (const asset of assets ?? []) {
    const part = toFilePart(asset, { fieldName, type });
    if (!part) continue;
    if (Platform.OS === 'web') {
      // A browser FormData would turn the { uri, name, type } object into the text "[object Object]".
      // Keep it aside; services/api.js reads the blob: URI into a real file when it sends the form.
      form._webFiles = form._webFiles ?? [];
      form._webFiles.push([part.fieldName, part.value]);
    } else {
      form.append(part.fieldName, part.value);
    }
    appended += 1;
  }
  return appended;
}

/**
 * Validate a picked asset against the upload budget before it reaches the
 * network. Returns a human-readable message, or `null` when acceptable.
 *
 * This is a fast-fail guard, not a security control — the API re-validates
 * size and MIME type on receipt.
 */
export function validateAsset(asset, limit = UPLOAD_LIMITS.photo) {
  if (!asset?.uri) return 'The selected file could not be read.';

  const size = asset.fileSize;
  if (typeof size === 'number' && size > limit.maxSizeMb * 1024 * 1024) {
    return t('Each file must be {size} MB or smaller.', { size: limit.maxSizeMb });
  }

  const mimeType = asset.mimeType ?? guessMimeType(asset.fileName ?? asset.uri);
  if (limit.types && mimeType && !limit.types.includes(mimeType)) {
    return 'That file type is not accepted here.';
  }

  return null;
}

/** Filter a newly picked batch down to what is still allowed. */
export function partitionAssets(incoming, existing, limit = UPLOAD_LIMITS.photo) {
  const kept = [...existing];
  const rejected = [];
  let rejectedReason = null;

  for (const asset of incoming ?? []) {
    if (kept.length >= limit.maxCount) {
      rejectedReason = t('You can attach up to {count} files.', { count: limit.maxCount });
      break;
    }
    const message = validateAsset(asset, limit);
    if (message) {
      rejectedReason = message;
      continue;
    }
    kept.push(asset);
  }

  return { kept, rejected, rejectedReason };
}

/**
 * `expo-file-system` reports a real byte count even when the image picker
 * returns `fileSize: undefined` (common for camera captures), so we read the
 * size from disk before uploading.
 */
export function measureBytes(uri) {
  try {
    const file = new File(uri);
    return file.exists ? file.size : null;
  } catch {
    return null;
  }
}

/** Attach a scalar to the form, skipping empty strings so the API can default. */
export function appendIfPresent(form, key, value) {
  if (value === undefined || value === null || value === '') return;
  form.append(key, typeof value === 'object' ? JSON.stringify(value) : String(value));
}

/**
 * GPS coordinates as the API expects them.
 *
 * The citizen's location is attached automatically to every sighting report so
 * the control room does not have to ask for it twice. Returning `null` when
 * permission was refused keeps the submission available rather than blocking
 * it — location is an enrichment, not a prerequisite.
 */
export function locationFields(location) {
  if (!location) return {};
  const fields = {};
  if (Number.isFinite(location.latitude)) fields.latitude = String(location.latitude);
  if (Number.isFinite(location.longitude)) fields.longitude = String(location.longitude);
  if (Number.isFinite(location.accuracy)) fields.accuracy = String(location.accuracy);
  return fields;
}

function guessMimeType(name = '') {
  const extension = name.split('.').pop()?.toLowerCase();
  const map = {
    jpg: 'image/jpeg',
    jpeg: 'image/jpeg',
    png: 'image/png',
    heic: 'image/heic',
    webp: 'image/webp',
    mp4: 'video/mp4',
    mov: 'video/quicktime',
    m4a: 'audio/mp4',
    mpeg: 'audio/mpeg',
    mp3: 'audio/mpeg',
    aac: 'audio/aac',
    wav: 'audio/wav',
    '3gp': 'audio/3gpp',
    amr: 'audio/amr',
    webm: 'audio/webm',
    pdf: 'application/pdf',
  };
  return map[extension] ?? 'application/octet-stream';
}

/**
 * The web build has no native media permission model; keeping this helper
 * lets screens branch once instead of sprinkling `Platform.OS` checks.
 */
export const isWeb = Platform.OS === 'web';
