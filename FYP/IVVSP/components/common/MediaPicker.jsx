import { useState } from 'react';
import { Image, Pressable, ScrollView, StyleSheet, View } from 'react-native';
import * as ImagePicker from 'expo-image-picker';
import { ActivityIndicator, Icon } from 'react-native-paper';
import { Text } from '../../i18n/Text';

import PrimaryButton from './PrimaryButton';
import { InlineError } from './States';
import { UPLOAD_LIMITS } from '../../constants/config';
import { palette, radius, spacing } from '../../constants/colors';
import { partitionAssets } from '../../utils/upload';
import { formatFileSize } from '../../utils/format';
import { t } from '../../i18n';

/**
 * Multi-media evidence picker (FR-12, FR-13, FR-14, FR-15).
 *
 * Wraps `expo-image-picker` rather than exposing it directly, for two reasons:
 *
 *  1. Permission handling. A denial is a normal outcome, not an exception, and
 *     it needs a message that tells the citizen what to do about it rather than
 *     a raw OS string.
 *  2. Budget enforcement. Count and size limits are applied here so an
 *     over-limit batch never costs the citizen 40 MB of mobile data before the
 *     submission is rejected.
 *
 * Photos are downscaled and recompressed before they enter the form. A modern
 * phone camera produces 4-8 MB frames; sending five of those on a 3G
 * connection is the single most common cause of a failed citizen report.
 */
export default function MediaPicker({
  label = 'Add photos',
  helperText,
  value,
  onChange,
  limit = UPLOAD_LIMITS.photo,
  allowVideo = false,
  required = false,
  error,
  testID,
}) {
  const [busy, setBusy] = useState(false);
  const [permissionError, setPermissionError] = useState(null);
  const [limitError, setLimitError] = useState(null);

  const remaining = Math.max(0, limit.maxCount - value.length);

  const handlePick = async (source) => {
    setBusy(true);
    setPermissionError(null);
    setLimitError(null);

    try {
      if (source === 'camera') {
        const permission = await ImagePicker.requestCameraPermissionsAsync();
        if (!permission.granted) {
          setPermissionError(
            'Camera access is required to take a photo. Enable it in Settings, or choose from your gallery.',
          );
          return;
        }
      } else {
        const permission = await ImagePicker.requestMediaLibraryPermissionsAsync();
        if (!permission.granted) {
          setPermissionError(
            'Photo library access is required to attach evidence. Enable it in Settings.',
          );
          return;
        }
      }

      const options = {
        mediaTypes: allowVideo ? ['images', 'videos'] : ['images'],
        allowsMultipleSelection: source === 'library',
        // Cropping and multi-select are mutually exclusive in the picker.
        ...(source === 'library' ? {} : { allowsEditing: false }),
        quality: 0.7,
        exif: false,
        videoMaxDuration: 30,
      };

      const result =
        source === 'camera'
          ? await ImagePicker.launchCameraAsync(options)
          : await ImagePicker.launchImageLibraryAsync(options);

      if (result.canceled || !result.assets?.length) return;

      const prepared = await Promise.all(
        result.assets.map((asset) => prepareAsset(asset, source === 'camera')),
      );

      // When video is offered, accept video types too, and video's larger size
      // cap. Before this, every video was rejected as "not accepted here".
      const effectiveLimit = allowVideo
        ? {
            ...limit,
            maxSizeMb: Math.max(limit.maxSizeMb, UPLOAD_LIMITS.video.maxSizeMb),
            types: [...(limit.types ?? []), ...UPLOAD_LIMITS.video.types],
          }
        : limit;
      const { kept, rejectedReason } = partitionAssets(prepared, value, effectiveLimit);
      onChange(kept);
      if (rejectedReason) setLimitError(rejectedReason);
    } catch (pickerError) {
      setPermissionError(
        pickerError?.message ?? 'We could not open the picker. Please try again.',
      );
    } finally {
      setBusy(false);
    }
  };

  const removeAt = (index) => {
    onChange(value.filter((_, i) => i !== index));
    setLimitError(null);
  };

  return (
    <View style={styles.container}>
      <Text style={styles.label}>
        {label}
        {required ? <Text style={styles.required}> *</Text> : null}
      </Text>

      {value.length > 0 ? (
        <ScrollView
          horizontal
          showsHorizontalScrollIndicator={false}
          contentContainerStyle={styles.strip}
        >
          {value.map((asset, index) => (
            <View key={`${asset.uri}-${index}`} style={styles.thumbWrap}>
              <Image source={{ uri: asset.uri }} style={styles.thumb} />
              {asset.fileSize ? (
                <Text style={styles.thumbSize}>{formatFileSize(asset.fileSize)}</Text>
              ) : null}
              <Pressable
                onPress={() => removeAt(index)}
                hitSlop={8}
                style={styles.remove}
                accessibilityRole="button"
                accessibilityLabel={t('Remove attachment {number} of {count}', { number: index + 1, count: value.length })}
                testID={`${testID}-remove-${index}`}
              >
                <Icon source="close" size={14} color={palette.white} />
              </Pressable>
            </View>
          ))}
        </ScrollView>
      ) : null}

      <View style={styles.actions}>
        <PrimaryButton
          label={value.length ? 'Add more' : 'Take photo'}
          icon="camera"
          mode="outlined"
          compact
          onPress={() => handlePick('camera')}
          disabled={busy || remaining === 0}
          style={styles.action}
          testID={`${testID}-camera`}
        />
        <PrimaryButton
          label="Gallery"
          icon="image-multiple"
          mode="outlined"
          compact
          onPress={() => handlePick('library')}
          disabled={busy || remaining === 0}
          style={styles.action}
          testID={`${testID}-library`}
        />
      </View>

      {busy ? (
        <View style={styles.busy}>
          <ActivityIndicator size="small" color={palette.blue800} />
          <Text style={styles.busyText}>Preparing files…</Text>
        </View>
      ) : null}

      <Text style={styles.helper}>
        {helperText ??
          t(allowVideo ? 'Up to {count} files, {size} MB each, video up to 30 seconds.' : 'Up to {count} files, {size} MB each.',
            { count: limit.maxCount, size: limit.maxSizeMb })}
        {remaining < limit.maxCount ? ` ${t('{count} remaining.', { count: remaining })}` : ''}
      </Text>

      {error ? <InlineError message={error} /> : null}
      {limitError ? <InlineError message={limitError} /> : null}
      {permissionError ? <InlineError message={permissionError} /> : null}
    </View>
  );
}

/**
 * Camera captures come back at full sensor resolution and with EXIF intact;
 * both are stripped here. Library images are already user-curated so they are
 * passed through as-is apart from the picker's own quality setting.
 */
async function prepareAsset(asset, isCameraCapture) {
  if (!isCameraCapture || asset?.type === 'video') {
    return { ...asset, fileSize: asset.fileSize ?? null };
  }

  try {
    const { ImageManipulator, SaveFormat } = await import('expo-image-manipulator');
    const context = ImageManipulator.manipulate(asset.uri).resize({ width: 1600 });
    const rendered = await context.renderAsync();
    const result = await rendered.saveAsync({
      compress: 0.7,
      format: SaveFormat.JPEG,
    });

    return {
      ...asset,
      uri: result.uri,
      width: result.width,
      height: result.height,
      fileName: `${asset.fileName ?? 'capture'}.jpg`,
      mimeType: 'image/jpeg',
      fileSize: result.size ?? null,
    };
  } catch {
    // Downscaling is an optimisation. If it fails, upload the original rather
    // than losing the citizen's evidence.
    return asset;
  }
}

const styles = StyleSheet.create({
  container: { marginBottom: spacing.lg },
  label: {
    fontSize: 14,
    fontWeight: '600',
    color: palette.slate700,
    marginBottom: spacing.sm,
  },
  required: { color: palette.red600 },
  strip: { gap: spacing.sm, paddingVertical: spacing.xs },
  thumbWrap: {
    width: 84,
    height: 84,
    borderRadius: radius.md,
    overflow: 'hidden',
    backgroundColor: palette.slate100,
  },
  thumb: { width: '100%', height: '100%' },
  thumbSize: {
    position: 'absolute',
    left: 0,
    right: 0,
    bottom: 0,
    backgroundColor: 'rgba(11,18,32,0.72)',
    color: palette.white,
    fontSize: 10,
    textAlign: 'center',
    paddingVertical: 2,
  },
  remove: {
    position: 'absolute',
    top: 4,
    end: 4,
    width: 22,
    height: 22,
    borderRadius: 11,
    backgroundColor: 'rgba(11,18,32,0.85)',
    alignItems: 'center',
    justifyContent: 'center',
  },
  actions: { flexDirection: 'row', gap: spacing.sm },
  action: { flex: 1, marginTop: spacing.xs },
  busy: { flexDirection: 'row', alignItems: 'center', gap: spacing.sm, marginTop: spacing.sm },
  busyText: { fontSize: 12, color: palette.slate500 },
  helper: { fontSize: 12, color: palette.slate500, marginTop: spacing.sm, lineHeight: 16 },
});
