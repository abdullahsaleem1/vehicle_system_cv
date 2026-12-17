import { useState } from 'react';
import { StyleSheet, View } from 'react-native';
import { useLocalSearchParams, useRouter } from 'expo-router';
import { Icon, Switch, Text } from 'react-native-paper';

import Screen from '../../components/common/Screen';
import FormField from '../../components/common/FormField';
import SelectField from '../../components/common/SelectField';
import { FormSubmitButton } from '../../components/common/PrimaryButton';
import MediaPicker from '../../components/common/MediaPicker';
import LocationCapture from '../../components/common/LocationCapture';
import DocumentPicker from '../../components/common/DocumentPicker';
import StatusBadge from '../../components/common/StatusBadge';
import { InlineError } from '../../components/common/States';
import { useSubmitLostPlateReport, useVehicleStatus } from '../../hooks/queries';
import {
  CITIES,
  ZONES_BY_CITY,
  VEHICLE_STATUS_META,
  palette,
  spacing,
} from '../../constants/colors';
import { normalizePlate, validatePlate } from '../../utils/plate';
import { validateDescription } from '../../utils/validation';
import { appendAssets, appendIfPresent, locationFields } from '../../utils/upload';
import { saveLastPlate } from '../../services/secureStore';

/** What happened to the plate. Determines whether a police case is opened. */
const INCIDENTS = [
  { value: 'PLATE_REMOVED', label: 'The plate was removed / swapped', icon: 'card-text-outline' },
  { value: 'VEHICLE_STOLEN', label: 'The whole vehicle was stolen', icon: 'car-outline' },
  { value: 'PLATE_MISPLACED', label: 'Lost or misplaced, not stolen', icon: 'help-circle-outline' },
  { value: 'PLATE_DAMAGED', label: 'Damaged and no longer readable', icon: 'blur' },
];

export default function LostPlateScreen() {
  const router = useRouter();
  const { plate: initialPlate } = useLocalSearchParams();
  const submit = useSubmitLostPlateReport();

  const [values, setValues] = useState({
    plate: (initialPlate ?? '').toString().toUpperCase(),
    incident: null,
    lastSeenCity: null,
    lastSeenZone: null,
    description: '',
    policeStation: '',
    contactUrgent: true,
  });
  const [lastSeen, setLastSeen] = useState(null);
  const [photos, setPhotos] = useState([]);
  const [document, setDocument] = useState(null);
  const [errors, setErrors] = useState({});
  const [formError, setFormError] = useState(null);

  const setField = (name) => (value) => {
    setValues((v) => ({ ...v, [name]: value }));
    if (errors[name]) setErrors((e) => ({ ...e, [name]: undefined }));
    if (formError) setFormError(null);
  };

  const normalizedPlate = normalizePlate(values.plate);
  const status = useVehicleStatus(normalizedPlate, {
    enabled: Boolean(normalizedPlate) && values.plate.length >= 5,
  });

  const zones = (ZONES_BY_CITY[values.lastSeenCity] ?? []).map((name) => ({
    value: name,
    label: name,
  }));

  const statusMeta = status.isSuccess ? VEHICLE_STATUS_META[status.data?.status] : null;

  const handleSubmit = async () => {
    const nextErrors = {
      plate: validatePlate(values.plate),
      incident: values.incident ? null : 'Tell us what happened to the plate.',
      description: validateDescription(values.description, {
        min: 20,
        label: 'Description',
      }),
      document: document ? null : 'Attach a photo of your registration document.',
    };

    const cleaned = Object.fromEntries(
      Object.entries(nextErrors).filter(([, message]) => message),
    );
    setErrors(cleaned);
    if (Object.keys(cleaned).length) return;

    const form = new FormData();
    appendIfPresent(form, 'plate', normalizedPlate);
    appendIfPresent(form, 'incident', values.incident);
    appendIfPresent(form, 'description', values.description.trim());
    appendIfPresent(form, 'lastSeenCity', values.lastSeenCity);
    appendIfPresent(form, 'lastSeenZone', values.lastSeenZone);
    appendIfPresent(form, 'policeStation', values.policeStation.trim());
    appendIfPresent(form, 'contactUrgent', values.contactUrgent ? 'true' : 'false');

    Object.entries(locationFields(lastSeen)).forEach(([key, value]) =>
      appendIfPresent(form, `lastSeen${key.charAt(0).toUpperCase()}${key.slice(1)}`, value),
    );

    if (document) {
      appendAssets(form, [document], { fieldName: 'ownershipProof', type: 'image/jpeg' });
    }
    appendAssets(form, photos, { fieldName: 'photos', type: 'image/jpeg' });

    try {
      const result = await submit.mutateAsync(form);
      await saveLastPlate(normalizedPlate);

      router.replace({
        pathname: '/(modal)/report-confirmation',
        params: {
          reportId: result?.reportId ?? result?.id ?? '',
          submittedAt: result?.submittedAt ?? '',
          type: 'LOST_PLATE',
          plate: normalizedPlate,
          nextSteps:
            'Your plate is added to the IVVSP watchlist within minutes of this report.|Every camera that reads this plate will raise an alert.|If you already filed a police First Information Report, quote your reference when an officer contacts you.',
        },
      });
    } catch (error) {
      setFormError(
        error?.message ??
          'We could not submit your report. If this is urgent, call the IVVSP helpline.',
      );
    }
  };

  return (
    <Screen scroll>
      <View style={styles.intro}>
        <View style={[styles.introIcon, { backgroundColor: palette.amber100 }]}>
          <Icon source="card-text" size={24} color={palette.amber600} />
        </View>
        <View style={styles.introText}>
          <Text style={styles.introTitle}>Report a lost or stolen plate</Text>
          <Text style={styles.introBody}>
            This places your plate on the national watchlist. If you are in
            immediate danger, dial 15 first.
          </Text>
        </View>
      </View>

      {formError ? <InlineError message={formError} /> : null}

      <Text style={styles.sectionTitle}>The plate</Text>
      <FormField
        label="Number plate"
        value={values.plate}
        onChangeText={(text) => setField('plate')(text.toUpperCase())}
        error={errors.plate}
        placeholder="LHR-1234"
        autoCapitalize="characters"
        autoCorrect={false}
        maxLength={10}
        helperText="The plate as it was issued, even if it has been removed."
        required
        testID="lost-plate-input"
      />

      {statusMeta ? (
        <View style={styles.statusStrip}>
          <StatusBadge variant="vehicle" status={status.data?.status} size="small" />
          <Text style={styles.statusText}>{statusMeta.description}</Text>
        </View>
      ) : null}

      {status.isError ? (
        <Text style={styles.checkingFailed}>
          We could not check this plate right now. Your report will still be submitted.
        </Text>
      ) : null}

      <SelectField
        label="What happened?"
        value={values.incident}
        onValueChange={setField('incident')}
        options={INCIDENTS}
        error={errors.incident}
        required
        testID="lost-incident"
      />

      <Text style={styles.sectionTitle}>Where was it last seen?</Text>
      <SelectField
        label="City"
        value={values.lastSeenCity}
        onValueChange={(value) => {
          setField('lastSeenCity')(value);
          setField('lastSeenZone')(null);
        }}
        options={CITIES.map((c) => ({ value: c.code, label: c.label }))}
        placeholder="Select a city"
        testID="lost-city"
      />

      <SelectField
        label="Zone"
        value={values.lastSeenZone}
        onValueChange={setField('lastSeenZone')}
        options={zones}
        placeholder="Select a zone"
        disabled={!zones.length}
        helperText={zones.length ? undefined : 'Choose a city first.'}
        testID="lost-zone"
      />

      <LocationCapture
        value={lastSeen}
        onChange={setLastSeen}
        label="Attach last-seen location"
        helperText="Optional. The last known position narrows the initial search area."
        testID="lost-location"
      />

      <FormField
        label="Police station or FIR reference"
        value={values.policeStation}
        onChangeText={setField('policeStation')}
        placeholder="e.g. Gulshan PS, FIR 142/2026"
        helperText="Optional. If you have already reported it to the police, include their reference."
        containerStyle={styles.field}
        testID="lost-police-station"
      />

      <Text style={styles.sectionTitle}>Details</Text>
      <FormField
        label="What happened, and when?"
        value={values.description}
        onChangeText={setField('description')}
        error={errors.description}
        placeholder="When and where you last saw the vehicle, what else was in it, whether the keys were with it…"
        helperText="At least 20 characters. This goes straight to the watchlist entry."
        multiline
        numberOfLines={5}
        maxLength={2000}
        required
        containerStyle={styles.field}
        testID="lost-description"
      />

      <View style={styles.switchRow}>
        <View style={styles.switchText}>
          <Text style={styles.switchTitle}>Contact me urgently</Text>
          <Text style={styles.switchBody}>
            Allow IVVSP to call you if a camera spots this plate.
          </Text>
        </View>
        <Switch
          value={values.contactUrgent}
          onValueChange={setField('contactUrgent')}
          color={palette.blue800}
          accessibilityLabel="Allow IVVSP to call me urgently if this plate is spotted"
          testID="lost-contact"
        />
      </View>

      <DocumentPicker
        value={document}
        onChange={setDocument}
        error={errors.document}
        testID="lost-document"
      />

      <MediaPicker
        label="Extra photos (optional)"
        value={photos}
        onChange={setPhotos}
        testID="lost-media"
      />

      <FormSubmitButton
        label="Submit lost plate report"
        icon="shield-alert"
        onPress={handleSubmit}
        loading={submit.isPending}
        disabled={submit.isPending}
        testID="lost-submit"
      />

      <Text style={styles.legal}>
        Filing a false lost-plate report is an offence and may delay action on
        genuine cases.
      </Text>
    </Screen>
  );
}

const styles = StyleSheet.create({
  intro: { flexDirection: 'row', gap: spacing.md, marginBottom: spacing.lg },
  introIcon: {
    width: 44,
    height: 44,
    borderRadius: 22,
    alignItems: 'center',
    justifyContent: 'center',
  },
  introText: { flex: 1 },
  introTitle: { fontSize: 18, fontWeight: '800', color: palette.slate900 },
  introBody: { fontSize: 13, color: palette.slate500, marginTop: 2, lineHeight: 18 },

  statusStrip: {
    flexDirection: 'row',
    alignItems: 'center',
    gap: spacing.sm,
    backgroundColor: palette.slate100,
    borderRadius: 12,
    padding: spacing.md,
    marginBottom: spacing.md,
    flexWrap: 'wrap',
  },
  statusText: {
    flex: 1,
    fontSize: 12,
    color: palette.slate700,
    lineHeight: 17,
    minWidth: 140,
  },
  checkingFailed: {
    fontSize: 12,
    color: palette.amber600,
    marginTop: -spacing.sm,
    marginBottom: spacing.sm,
  },

  sectionTitle: {
    fontSize: 15,
    fontWeight: '800',
    color: palette.slate900,
    marginTop: spacing.md,
    marginBottom: spacing.md,
  },
  field: { marginTop: spacing.xs },

  switchRow: {
    flexDirection: 'row',
    alignItems: 'center',
    gap: spacing.md,
    backgroundColor: palette.white,
    borderRadius: 12,
    borderWidth: 1,
    borderColor: palette.slate200,
    padding: spacing.md,
    marginBottom: spacing.lg,
  },
  switchText: { flex: 1 },
  switchTitle: { fontSize: 14, fontWeight: '700', color: palette.slate900 },
  switchBody: { fontSize: 12, color: palette.slate500, marginTop: 2, lineHeight: 16 },

  legal: {
    fontSize: 11,
    color: palette.slate500,
    lineHeight: 16,
    textAlign: 'center',
    marginTop: spacing.lg,
  },
});
