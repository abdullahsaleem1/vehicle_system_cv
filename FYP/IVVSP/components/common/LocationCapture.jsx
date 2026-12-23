import { useCallback, useEffect, useState } from 'react';
import { Pressable, StyleSheet, View } from 'react-native';
import * as Location from 'expo-location';
import { Icon } from 'react-native-paper';
import { Text } from '../../i18n/Text';

import PrimaryButton from './PrimaryButton';
import { InlineError } from './States';
import { palette, radius, spacing } from '../../constants/colors';
import { formatCoordinates } from '../../utils/format';
import { t } from '../../i18n';

/**
 * GPS capture (FR-12, FR-13, FR-15).
 *
 * Location is attached to sighting reports automatically so the control room
 * knows where the vehicle was, but it is never mandatory: a citizen standing
 * in a signal deadspot must still be able to file the report, so a refusal
 * downgrades to a manually typed landmark instead of blocking submission.
 *
 * Accuracy matters more than raw precision here — a fix with 200 m of accuracy
 * is worse than no fix at all for an incident report, so it is surfaced and
 * treated as provisional.
 */
export default function LocationCapture({
  value,
  onChange,
  label = 'Incident location',
  helperText = 'We attach your location so the nearest patrol can be dispatched.',
  error,
  testID,
}) {
  const [capturing, setCapturing] = useState(false);
  const [denied, setDenied] = useState(false);
  const [failure, setFailure] = useState(null);

  const capture = useCallback(async () => {
    setCapturing(true);
    setFailure(null);
    setDenied(false);

    try {
      const permission = await Location.requestForegroundPermissionsAsync();

      if (!permission.granted) {
        setDenied(true);
        return;
      }

      // Balanced accuracy is the right trade-off: high accuracy spins the GPS
      // radio for several seconds and drains battery, which matters when the
      // citizen is on a roadside with limited charge.
      const position = await Location.getCurrentPositionAsync({
        accuracy: Location.Accuracy.Balanced,
      });

      onChange({
        latitude: position.coords.latitude,
        longitude: position.coords.longitude,
        accuracy: position.coords.accuracy,
        capturedAt: position.timestamp,
      });
    } catch (locationError) {
      setFailure(
        locationError?.message ??
          'We could not read your location. Enter the location manually instead.',
      );
    } finally {
      setCapturing(false);
    }
  }, [onChange]);

  // Clear a stale denial the moment the citizen taps "use my location" again,
  // so a retry after changing Settings does not still show the old refusal.
  useEffect(() => {
    if (!denied) return;
    let cancelled = false;
    (async () => {
      const { status } = await Location.getForegroundPermissionsAsync();
      if (!cancelled && status === Location.PermissionStatus.GRANTED) setDenied(false);
    })();
    return () => {
      cancelled = true;
    };
  }, [denied]);

  const coordinates = formatCoordinates(value?.latitude, value?.longitude);
  const poorAccuracy = Number.isFinite(value?.accuracy) && value.accuracy > 100;

  return (
    <View style={styles.container}>
      <Text style={styles.label}>{label}</Text>

      {value ? (
        <View
          style={[styles.readout, poorAccuracy && styles.readoutWarn]}
          accessibilityRole="text"
          accessibilityLabel={`${t('Location captured')}: ${coordinates ?? t('Coordinates unavailable')}`}
        >
          <View style={styles.readoutRow}>
            <Icon
              source={poorAccuracy ? 'crosshairs-question' : 'crosshairs-gps'}
              size={18}
              color={poorAccuracy ? palette.amber600 : palette.green600}
            />
            <Text style={styles.coordinates}>{coordinates ?? 'Coordinates unavailable'}</Text>
          </View>
          {Number.isFinite(value.accuracy) ? (
            <Text style={[styles.accuracy, poorAccuracy && styles.accuracyWarn]}>
              {poorAccuracy
                ? t('Low accuracy (±{metres} m) — add a landmark below.', { metres: Math.round(value.accuracy) })
                : t('Accurate to ±{metres} m', { metres: Math.round(value.accuracy) })}
            </Text>
          ) : null}
          <Pressable
            onPress={() => onChange(null)}
            hitSlop={8}
            style={styles.clearLink}
            accessibilityRole="button"
            accessibilityLabel={t('Remove captured location')}
            testID={`${testID}-clear`}
          >
            <Text style={styles.clearText}>Remove</Text>
          </Pressable>
        </View>
      ) : (
        <View style={styles.readout}>
          <View style={styles.readoutRow}>
            <Icon source="map-marker-off-outline" size={18} color={palette.slate300} />
            <Text style={styles.coordinatesEmpty}>No location attached</Text>
          </View>
          <Text style={styles.accuracy}>
            You can still submit — describe the spot below instead.
          </Text>
        </View>
      )}

      <PrimaryButton
        label={value ? 'Update location' : 'Use my current location'}
        icon="crosshairs-gps"
        mode="outlined"
        compact
        onPress={capture}
        loading={capturing}
        style={styles.button}
        testID={`${testID}-capture`}
      />

      {helperText ? <Text style={styles.helper}>{helperText}</Text> : null}
      {error ? <InlineError message={error} /> : null}
      {failure ? <InlineError message={failure} /> : null}
      {denied ? (
        <InlineError message="Location permission was declined. Enter the location manually, or enable location access for IVVSP in your device Settings." />
      ) : null}
    </View>
  );
}

const styles = StyleSheet.create({
  container: { marginBottom: spacing.lg },
  label: { fontSize: 14, fontWeight: '600', color: palette.slate700, marginBottom: spacing.sm },
  readout: {
    backgroundColor: palette.slate100,
    borderRadius: radius.md,
    padding: spacing.md,
  },
  readoutWarn: { backgroundColor: palette.amber100 },
  readoutRow: { flexDirection: 'row', alignItems: 'center', gap: spacing.sm },
  coordinates: { fontSize: 15, fontWeight: '600', color: palette.slate900 },
  coordinatesEmpty: { fontSize: 14, color: palette.slate500 },
  accuracy: { fontSize: 12, color: palette.slate500, marginTop: spacing.xs },
  accuracyWarn: { color: palette.amber600, fontWeight: '600' },
  clearLink: { alignSelf: 'flex-start', marginTop: spacing.sm },
  clearText: { color: palette.blue800, fontSize: 13, fontWeight: '700' },
  button: { marginTop: spacing.sm },
  helper: { fontSize: 12, color: palette.slate500, marginTop: spacing.sm, lineHeight: 16 },
});
