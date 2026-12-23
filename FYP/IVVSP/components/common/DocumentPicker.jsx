import { useState } from 'react';
import { StyleSheet, View } from 'react-native';
import * as ImagePicker from 'expo-image-picker';
import { Icon } from 'react-native-paper';
import { Text } from '../../i18n/Text';

import PrimaryButton from './PrimaryButton';
import { InlineError } from './States';
import { UPLOAD_LIMITS } from '../../constants/config';
import { palette, radius, spacing } from '../../constants/colors';
import { formatFileSize } from '../../utils/format';
import { partitionAssets } from '../../utils/upload';
import { t } from '../../i18n';

/**
 * Single-document picker (FR-13).
 *
 * Ownership proof is mandatory for a lost-plate report because that report puts
 * a real citizen's plate on a national watchlist — an unverified report is a
 * DoS vector against a specific person's ability to sell their own vehicle.
 *
 * Photos of a registration document are the practical evidence most citizens
 * have, so this accepts an image as well as a PDF.
 */
export default function DocumentPicker({
  label = 'Proof of ownership',
  helperText = 'A photo of the registration document, or the smart card.',
  value,
  onChange,
  error,
  testID,
}) {
  const [busy, setBusy] = useState(false);
  const [failure, setFailure] = useState(null);

  const remaining = Math.max(0, UPLOAD_LIMITS.document.maxCount - (value ? 1 : 0));

  const pick = async (source) => {
    setBusy(true);
    setFailure(null);

    try {
      const permission =
        source === 'camera'
          ? await ImagePicker.requestCameraPermissionsAsync()
          : await ImagePicker.requestMediaLibraryPermissionsAsync();

      if (!permission.granted) {
        setFailure(
          source === 'camera'
            ? 'Camera access is required to photograph your document. You can also choose an existing photo.'
            : 'Photo access is required to attach your document.',
        );
        return;
      }

      const options = {
        mediaTypes: ['images'],
        quality: 0.7,
        exif: false,
      };

      const result =
        source === 'camera'
          ? await ImagePicker.launchCameraAsync(options)
          : await ImagePicker.launchImageLibraryAsync(options);

      if (result.canceled || !result.assets?.length) return;

      const { kept, rejectedReason } = partitionAssets(
        result.assets,
        value ? [value] : [],
        UPLOAD_LIMITS.document,
      );

      // The API accepts exactly one document; keep the newest selection.
      const newest = kept[kept.length - 1];
      if (!newest) {
        setFailure(rejectedReason ?? 'That file could not be attached.');
        return;
      }

      onChange(newest);
      if (rejectedReason) setFailure(rejectedReason);
    } catch (pickerError) {
      setFailure(pickerError?.message ?? 'We could not open the picker.');
    } finally {
      setBusy(false);
    }
  };

  if (value) {
    return (
      <View style={styles.container}>
        <Text style={styles.label}>
          {label} <Text style={styles.required}>*</Text>
        </Text>
        <View style={styles.attached} accessibilityRole="text" accessibilityLabel={`${t('Document attached')}: ${value.fileName ?? ''}`}>
          <View style={styles.attachedIcon}>
            <Icon source="file-image-outline" size={20} color={palette.green600} />
          </View>
          <View style={styles.attachedText}>
            <Text style={styles.attachedTitle} numberOfLines={1}>
              {value.fileName ?? 'Document attached'}
            </Text>
            {value.fileSize ? (
              <Text style={styles.attachedMeta}>{formatFileSize(value.fileSize)}</Text>
            ) : null}
          </View>
          <PrimaryButton
            label="Remove"
            mode="text"
            compact
            onPress={() => onChange(null)}
            style={styles.attachedRemove}
            testID={`${testID}-remove`}
          />
        </View>
        {error ? <InlineError message={error} /> : null}
        {failure ? <InlineError message={failure} /> : null}
      </View>
    );
  }

  return (
    <View style={styles.container}>
      <Text style={styles.label}>
        {label} <Text style={styles.required}>*</Text>
      </Text>
      <View style={styles.actions}>
        <PrimaryButton
          label="Take photo"
          icon="camera"
          mode="outlined"
          compact
          onPress={() => pick('camera')}
          loading={busy}
          disabled={remaining === 0}
          style={styles.action}
          testID={`${testID}-camera`}
        />
        <PrimaryButton
          label="Choose photo"
          icon="image-outline"
          mode="outlined"
          compact
          onPress={() => pick('library')}
          loading={busy}
          disabled={remaining === 0}
          style={styles.action}
          testID={`${testID}-library`}
        />
      </View>
      <Text style={styles.helper}>{helperText}</Text>
      {error ? <InlineError message={error} /> : null}
      {failure ? <InlineError message={failure} /> : null}
    </View>
  );
}

const styles = StyleSheet.create({
  container: { marginBottom: spacing.lg },
  label: { fontSize: 14, fontWeight: '600', color: palette.slate700, marginBottom: spacing.sm },
  required: { color: palette.red600 },
  actions: { flexDirection: 'row', gap: spacing.sm },
  action: { flex: 1, marginTop: 0 },
  helper: { fontSize: 12, color: palette.slate500, marginTop: spacing.sm, lineHeight: 16 },
  attached: {
    flexDirection: 'row',
    alignItems: 'center',
    gap: spacing.md,
    backgroundColor: palette.green100,
    borderRadius: radius.md,
    padding: spacing.md,
  },
  attachedIcon: {
    width: 38,
    height: 38,
    borderRadius: 19,
    backgroundColor: palette.white,
    alignItems: 'center',
    justifyContent: 'center',
  },
  attachedText: { flex: 1 },
  attachedTitle: { fontSize: 14, fontWeight: '700', color: palette.green600 },
  attachedMeta: { fontSize: 12, color: palette.green600, opacity: 0.85 },
  attachedRemove: { marginTop: 0 },
});
