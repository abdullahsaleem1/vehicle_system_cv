import { useState } from 'react';
import { StyleSheet, View } from 'react-native';
import { useLocalSearchParams, useRouter } from 'expo-router';
import { Text } from '../../i18n/Text';

import Screen from '../../components/common/Screen';
import { FinePrint, FormIntro, SectionHeading } from '../../components/common/FormParts';
import FormField from '../../components/common/FormField';
import SelectField from '../../components/common/SelectField';
import WhenField, { whenFields } from '../../components/common/WhenField';
import { FormSubmitButton } from '../../components/common/PrimaryButton';
import MediaPicker from '../../components/common/MediaPicker';
import LocationCapture from '../../components/common/LocationCapture';
import StatusBadge from '../../components/common/StatusBadge';
import VehicleStatusCard from '../../components/common/VehicleStatusCard';
import { InlineError } from '../../components/common/States';
import { useSubmitSuspiciousReport, useVehicleStatus, useZoneOptions } from '../../hooks/queries';
import {
  CITIES,
  VEHICLE_STATUS_META,
  palette,
  radius,
  spacing,
} from '../../constants/colors';
import { normalizePlate, validatePlate } from '../../utils/plate';
import { validateDescription } from '../../utils/validation';
import { appendAssets, appendIfPresent, locationFields } from '../../utils/upload';
import { saveLastPlate } from '../../services/secureStore';

/** Why the citizen is reporting it. Drives which team the API routes to. */
const REASONS = [
  { value: 'BELIEVED_STOLEN', label: 'I think the vehicle is stolen', icon: 'shield-alert' },
  { value: 'DANGEROUS_DRIVING', label: 'Dangerous or reckless driving', icon: 'car-speed-limiter' },
  { value: 'SUSPECTED_FRAUD', label: 'Suspected registration fraud', icon: 'file-alert-outline' },
  { value: 'OVERLOADED', label: 'Grossly overloaded', icon: 'truck-outline' },
  { value: 'OTHER', label: 'Something else', icon: 'dots-horizontal' },
];

/** What the citizen did about it. Matters for how the sighting is weighted. */
const OBSERVATIONS = [
  { value: 'MOVING', label: 'It was moving', icon: 'car-speed-limiter' },
  { value: 'PARKED', label: 'It was parked', icon: 'parking' },
  { value: 'ABANDONED', label: 'It looked abandoned', icon: 'alert-circle-outline' },
  { value: 'FLEEING', label: 'It was fleeing from something', icon: 'run-fast' },
];

export default function SuspiciousReportScreen() {
  const router = useRouter();
  const { plate: initialPlate } = useLocalSearchParams();
  const submit = useSubmitSuspiciousReport();

  const [values, setValues] = useState({
    plate: (initialPlate ?? '').toString().toUpperCase(),
    when: null,
    reason: null,
    observation: null,
    city: null,
    zone: null,
    landmark: '',
    description: '',
  });
  const [location, setLocation] = useState(null);
  const [media, setMedia] = useState([]);
  const [errors, setErrors] = useState({});
  const [formError, setFormError] = useState(null);

  const setField = (name) => (value) => {
    setValues((v) => ({ ...v, [name]: value }));
    if (errors[name]) setErrors((e) => ({ ...e, [name]: undefined }));
    if (formError) setFormError(null);
  };

  // Live status lookup as the citizen types. This is the highest-value
  // feedback in the flow: if the plate is already flagged stolen, the citizen
  // learns before filling in a 200-character description, not after.
  const normalizedPlate = normalizePlate(values.plate);
  const status = useVehicleStatus(normalizedPlate, {
    enabled: Boolean(normalizedPlate) && values.plate.length >= 5,
  });

  const zones = useZoneOptions(values.city);

  const handleSubmit = async () => {
    const nextErrors = {
      plate: validatePlate(values.plate),
      reason: values.reason ? null : 'Select the reason for your report.',
      city: values.city ? null : 'Select the city.',
      description: validateDescription(values.description, {
        min: 20,
        label: 'Description',
      }),
    };

    const cleaned = Object.fromEntries(
      Object.entries(nextErrors).filter(([, message]) => message),
    );
    setErrors(cleaned);
    if (Object.keys(cleaned).length) return;

    const form = new FormData();
    appendIfPresent(form, 'plate', normalizedPlate);
    appendIfPresent(form, 'reason', values.reason);
    appendIfPresent(form, 'observation', values.observation);
    appendIfPresent(form, 'city', values.city);
    appendIfPresent(form, 'zone', values.zone);
    appendIfPresent(form, 'landmark', values.landmark.trim());
    appendIfPresent(form, 'description', values.description.trim());
    Object.entries({ ...whenFields(values.when), ...locationFields(location) }).forEach(([key, value]) =>
      appendIfPresent(form, key, value),
    );
    // Photos and videos go to separate fields, each with its real MIME type.
    // Previously videos were sent as `photos` labelled image/jpeg.
    const isVideo = (asset) =>
      asset?.type === 'video' || (asset?.mimeType ?? '').startsWith('video/');
    appendAssets(form, media.filter((a) => !isVideo(a)), { fieldName: 'photos' });
    appendAssets(form, media.filter(isVideo), { fieldName: 'videos' });

    try {
      const result = await submit.mutateAsync(form);
      await saveLastPlate(normalizedPlate);

      router.replace({
        pathname: '/(modal)/report-confirmation',
        params: {
          reportId: result?.reportId ?? result?.id ?? '',
          submittedAt: result?.submittedAt ?? '',
          type: 'SUSPICIOUS_VEHICLE',
          plate: normalizedPlate,
        },
      });
    } catch (error) {
      setFormError(
        error?.message ?? 'We could not submit your report. Check your connection and try again.',
      );
    }
  };

  const statusMeta = status.isSuccess ? VEHICLE_STATUS_META[status.data?.status] : null;

  return (
    <Screen scroll>
      <FormIntro
        icon="shield-alert"
        tone="red"
        title="Report a suspicious vehicle"
        body="Your sighting goes to the IVVSP control room. Never follow or confront the vehicle."
      />

      <SectionHeading step={1} title="The vehicle" />

      {statusMeta ? (
        <View style={styles.statusStrip}>
          <StatusBadge variant="vehicle" status={status.data?.status} size="small" />
          <Text style={styles.statusText}>{statusMeta.description}</Text>
        </View>
      ) : null}

      {InlineErrorMessage(formError)}

      <FormField
        label="License Plate"
        value={values.plate}
        onChangeText={(text) => setField('plate')(text.toUpperCase())}
        error={errors.plate}
        placeholder="e.g. LHR-1234"
        autoCapitalize="characters"
        autoCorrect={false}
        maxLength={10}
        helperText="The plate exactly as it appears on the vehicle."
        required
        testID="suspicious-plate"
      />

      {/* isFetching, not isPending: in TanStack Query v5 a disabled query is
          "pending" forever, so this line used to show before any plate was typed. */}
      {status.isFetching ? (
        <Text style={styles.checking}>Checking this plate…</Text>
      ) : null}
      {status.isError ? (
        <Text style={styles.checkingFailed}>
          We could not check this plate. Your report will still be submitted.
        </Text>
      ) : null}

      {status.isSuccess ? (
        <View style={styles.statusCard}>
          <VehicleStatusCard
            status={status.data?.status}
            plate={normalizedPlate}
            checkedAt={status.data?.checkedAt}
            compact
          />
        </View>
      ) : null}

      <FormField
        label="Location"
        value={values.landmark}
        onChangeText={setField('landmark')}
        placeholder="e.g. Defence Road, Lahore"
        helperText="Optional. Helps the patrol find the spot if the GPS fix is coarse."
        containerStyle={styles.field}
        testID="suspicious-landmark"
      />

      <FormField
        label="Description"
        value={values.description}
        onChangeText={setField('description')}
        error={errors.description}
        placeholder="Provide details about the suspicious vehicle (Color, make, model, behavior, etc.)"
        helperText="At least 20 characters. Do not put yourself at risk to gather more detail."
        multiline
        numberOfLines={5}
        maxLength={2000}
        required
        containerStyle={styles.field}
        testID="suspicious-description"
      />

      <SectionHeading step={2} title="When, where and why" />

      <WhenField label="When did you see it?" value={values.when} onValueChange={setField('when')} testID="suspicious-when" />

      <SelectField
        label="Reason for the report"
        value={values.reason}
        onValueChange={setField('reason')}
        options={REASONS}
        error={errors.reason}
        required
        testID="suspicious-reason"
      />

      <SelectField
        label="What was the vehicle doing?"
        value={values.observation}
        onValueChange={setField('observation')}
        options={OBSERVATIONS}
        helperText="Optional, but it helps the patrol narrow the search area."
        testID="suspicious-observation"
      />

      <SelectField
        label="City"
        value={values.city}
        onValueChange={(value) => {
          setField('city')(value);
          setField('zone')(null);
        }}
        options={CITIES.map((c) => ({ value: c.code, label: c.label }))}
        error={errors.city}
        required
        testID="suspicious-city"
      />

      <SelectField
        label="Zone"
        value={values.zone}
        onValueChange={setField('zone')}
        options={zones}
        placeholder="Select a zone"
        disabled={!zones.length}
        helperText={zones.length ? undefined : values.city ? 'No IVVSP zones in this city yet.' : 'Choose a city first.'}
        testID="suspicious-zone"
      />

      <LocationCapture
        value={location}
        onChange={(next) => {
          setLocation(next);
          if (formError) setFormError(null);
        }}
        label="Attach my GPS location"
        testID="suspicious-location"
      />

      <SectionHeading step={3} title="Evidence" hint="Optional. Photos help officers confirm the plate." />
      <MediaPicker
        label="Photos of the vehicle or plate"
        value={media}
        onChange={setMedia}
        allowVideo
        testID="suspicious-media"
      />

      <FormSubmitButton
        label="Submit Report"
        icon="send"
        onPress={handleSubmit}
        loading={submit.isPending}
        disabled={submit.isPending}
        testID="suspicious-submit"
      />

      <Text style={styles.footnote}>
        Your report will be reviewed by law enforcement authorities.
      </Text>

      <FinePrint>
        False reports are an offence. By submitting you confirm the information
        above is accurate to the best of your knowledge.
      </FinePrint>
    </Screen>
  );
}

function InlineErrorMessage(message) {
  if (!message) return null;
  return (
    <View style={styles.errorWrap}>
      <InlineError message={message} />
    </View>
  );
}

const styles = StyleSheet.create({
  statusStrip: {
    flexDirection: 'row',
    alignItems: 'center',
    gap: spacing.sm,
    backgroundColor: palette.slate100,
    borderRadius: radius.md,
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
  statusCard: { marginBottom: spacing.md },
  checking: { fontSize: 12, color: palette.slate500, marginTop: -spacing.sm, marginBottom: spacing.sm },
  checkingFailed: {
    fontSize: 12,
    color: palette.amber600,
    marginTop: -spacing.sm,
    marginBottom: spacing.sm,
  },

  field: { marginTop: spacing.xs },
  errorWrap: { marginBottom: spacing.sm },


  footnote: {
    fontSize: 12,
    lineHeight: 18,
    color: palette.slate500,
    textAlign: 'center',
    marginTop: spacing.md,
  },

});
