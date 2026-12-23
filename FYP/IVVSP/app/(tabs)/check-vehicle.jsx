import { useEffect, useState } from 'react';
import { StyleSheet, View } from 'react-native';
import { useLocalSearchParams, useRouter } from 'expo-router';
import { Icon, TextInput } from 'react-native-paper';
import { Text } from '../../i18n/Text';

import Screen from '../../components/common/Screen';
import FormField from '../../components/common/FormField';
import PrimaryButton from '../../components/common/PrimaryButton';
import VehicleStatusCard from '../../components/common/VehicleStatusCard';
import { ErrorState, LoadingState } from '../../components/common/States';
import { useVehicleStatus } from '../../hooks/queries';
import { getLastPlate, saveLastPlate } from '../../services/secureStore';
import { normalizePlate, validatePlate } from '../../utils/plate';
import { formatDateTime } from '../../utils/format';
import { palette, radius, spacing } from '../../constants/colors';
import { t } from '../../i18n';

/**
 * Vehicle status check (FR-10) — the dedicated tab.
 *
 * The Home screen offers the same check as a two-tap shortcut; this tab exists
 * for the citizen who wants the full registration record, and for the
 * deliberate case of checking a plate other than the one they drive.
 *
 * Validation runs on-device before the request leaves, so a malformed plate
 * never costs a round trip.
 */
export default function CheckVehicleScreen() {
  const router = useRouter();
  // The plate scanner hands a plate back through this route param. Pre-seeding
  // `submitted` (not just the input) means the check runs immediately, which is
  // what the citizen asked for by going through a scanner.
  const { plate: incomingPlate } = useLocalSearchParams();
  const seededPlate = normalizePlate((incomingPlate ?? '').toString());

  const [plate, setPlate] = useState(seededPlate ?? '');
  const [error, setError] = useState(null);
  const [submitted, setSubmitted] = useState(seededPlate);
  const [suggested, setSuggested] = useState(null);

  const status = useVehicleStatus(submitted);

  // Tabs stay mounted, so the `useState` seed above only applies on the FIRST
  // visit. Without this, a plate handed over later by the scanner or from a
  // vehicle card was silently ignored and the old result stayed on screen.
  useEffect(() => {
    if (!seededPlate) return;
    setPlate(seededPlate);
    setSubmitted(seededPlate);
    setError(null);
  }, [seededPlate]);

  // Pre-fill the last plate checked in this install. This is a convenience,
  // not a default submission — nothing is requested until the citizen taps.
  useEffect(() => {
    let cancelled = false;
    (async () => {
      const saved = await getLastPlate();
      if (!cancelled && saved) setSuggested(saved);
    })();
    return () => {
      cancelled = true;
    };
  }, []);

  const handleSubmit = async () => {
    const message = validatePlate(plate);
    if (message) {
      setError(message);
      return;
    }

    const normalized = normalizePlate(plate);
    setError(null);
    setPlate(normalized);
    setSubmitted(normalized);
    await saveLastPlate(normalized);
  };

  const handleClear = () => {
    setPlate('');
    setSubmitted(null);
    setError(null);
  };

  const record = status.data;

  return (
    <Screen
      scroll
      statusBarStyle="light"
      onRefresh={() => status.refetch()}
      refreshing={status.isRefetching && status.isSuccess}
    >
      <FormField
        value={plate}
        onChangeText={(text) => {
          setPlate(text.toUpperCase());
          if (error) setError(null);
          if (status.isSuccess) setSubmitted(null);
        }}
        onSubmitEditing={handleSubmit}
        error={error}
        placeholder="Enter License Plate (e.g. LHR-1234)"
        left={<TextInput.Icon icon={magnifierGlyph} />}
        autoCapitalize="characters"
        autoCorrect={false}
        returnKeyType="search"
        maxLength={10}
        helperText="Letters and numbers only, for example LHR-1234 or KHI-789."
        testID="check-plate-input"
      />

      <PrimaryButton
        label="Check Status"
        icon="magnify"
        onPress={handleSubmit}
        disabled={!plate.trim()}
        style={styles.submit}
        testID="check-submit"
      />

      <View style={styles.shortcutRow}>
        <PrimaryButton
          label="Scan plate"
          icon="camera-outline"
          mode="text"
          compact
          onPress={() => router.push('/(modal)/plate-scanner')}
          style={styles.shortcut}
          testID="check-scan"
        />
        {submitted ? (
          <PrimaryButton
            label="Clear"
            icon="close"
            mode="text"
            compact
            onPress={handleClear}
            style={styles.shortcut}
            testID="check-clear"
          />
        ) : null}
      </View>

      {suggested && plate === '' ? (
        <View style={styles.suggestion}>
          <Text style={styles.suggestionText}>{t('Last checked: {plate}', { plate: suggested })}</Text>
          <PrimaryButton
            label="Use it"
            mode="text"
            compact
            onPress={() => {
              setPlate(suggested);
              setSuggested(null);
            }}
            testID="check-use-suggestion"
          />
        </View>
      ) : null}

      {submitted && status.isPending ? <LoadingState label="Checking plate…" /> : null}

      {submitted && status.isError ? (
        <ErrorState
          error={status.error}
          onRetry={status.refetch}
          retrying={status.isFetching}
          style={styles.state}
        />
      ) : null}

      {submitted && status.isSuccess && record ? (
        <View style={styles.resultSection}>
          <VehicleStatusCard
            status={record.status}
            plate={record.plate ?? submitted}
            checkedAt={record.checkedAt}
            details={buildDetails(record)}
          />

          <View style={styles.resultActions}>
            {record.status === 'STOLEN' ? (
              <PrimaryButton
                label="Report a sighting"
                icon="map-marker-alert-outline"
                mode="contained"
                onPress={() =>
                  router.push({
                    pathname: '/(modal)/suspicious-report',
                    params: { plate: record.plate ?? submitted },
                  })
                }
                style={styles.resultAction}
                testID="check-report-sighting"
              />
            ) : null}
            <PrimaryButton
              label="Check another plate"
              icon="refresh"
              mode={record.status === 'STOLEN' ? 'outlined' : 'contained'}
              onPress={handleClear}
              style={styles.resultAction}
              testID="check-another"
            />
          </View>

          {record.lastSeen ? (
            <View style={styles.lastSeen}>
              <Text style={styles.lastSeenLabel}>Last sighting</Text>
              <Text style={styles.lastSeenValue}>
                {record.lastSeen.location ?? 'Location recorded'} ·{' '}
                {formatDateTime(record.lastSeen.at)}
              </Text>
            </View>
          ) : null}
        </View>
      ) : null}
    </Screen>
  );
}

/**
 * The leading search glyph on the plate field.
 *
 * Paper only accepts `TextInput.Icon` / `TextInput.Affix` in the `left` slot,
 * but the icon slot itself accepts a render function, which is what lets the
 * magnifier be painted in the brand blue instead of the default grey.
 */
function magnifierGlyph() {
  return <Icon source="magnify" size={18} color={palette.blue600} />;
}

/**
 * Flatten whatever the API returns into label/value pairs for the card.
 * Fields that are absent are skipped by `VehicleStatusCard` itself.
 */
function buildDetails(record) {
  return {
    'Vehicle Make': record.make,
    'Vehicle Model': record.model,
    Color: record.color,
    'Last Checked': record.checkedAt ? formatDateTime(record.checkedAt) : undefined,
    Owner: record.ownerName,
    Year: record.yearOfManufacture,
    'Registration expires': record.registrationExpiry
      ? formatDateTime(record.registrationExpiry)
      : undefined,
    'Verified on': record.verifiedAt ? formatDateTime(record.verifiedAt) : undefined,
    'Watchlist reason': record.watchlistReason,
    'Reported stolen on': record.reportedAt ? formatDateTime(record.reportedAt) : undefined,
    'Police station': record.policeStation,
  };
}

const styles = StyleSheet.create({

  submit: { marginTop: 0 },
  shortcutRow: { flexDirection: 'row', justifyContent: 'space-between', marginTop: -spacing.xs },
  shortcut: { marginTop: 0 },
  suggestion: {
    flexDirection: 'row',
    alignItems: 'center',
    justifyContent: 'space-between',
    backgroundColor: palette.blue50,
    borderRadius: radius.md,
    paddingLeft: spacing.md,
    marginTop: spacing.sm,
  },
  suggestionText: { fontSize: 12, color: palette.blue600, fontWeight: '600' },

  state: { minHeight: 200 },
  resultSection: { gap: spacing.md, marginTop: spacing.sm },
  resultActions: { gap: spacing.sm },
  resultAction: { marginTop: 0 },
  lastSeen: {
    backgroundColor: palette.white,
    borderRadius: radius.md,
    padding: spacing.md,
    borderWidth: 1,
    borderColor: palette.slate200,
  },
  lastSeenLabel: { fontSize: 12, color: palette.slate500 },
  lastSeenValue: {
    fontSize: 13,
    fontWeight: '600',
    color: palette.slate900,
    marginTop: 2,
  },
});
