import { useState } from 'react';
import { Pressable, StyleSheet, View } from 'react-native';
import { useLocalSearchParams, useRouter } from 'expo-router';
import { Icon, Text } from 'react-native-paper';

import Screen from '../../components/common/Screen';
import FormField from '../../components/common/FormField';
import SelectField from '../../components/common/SelectField';
import { FormSubmitButton } from '../../components/common/PrimaryButton';
import MediaPicker from '../../components/common/MediaPicker';
import StatusBadge from '../../components/common/StatusBadge';
import { InlineError } from '../../components/common/States';
import { useAddVehicle, useVehicleStatus } from '../../hooks/queries';
import { UPLOAD_LIMITS } from '../../constants/config';
import { VEHICLE_STATUS_META, palette, radius, spacing } from '../../constants/colors';
import { normalizePlate, validatePlate } from '../../utils/plate';
import { validateVehicleYear } from '../../utils/validation';
import { appendAssets, appendIfPresent } from '../../utils/upload';

/**
 * Make options.
 *
 * IVVSP's registry is keyed on plate, not model, so this is a convenience list,
 * not an enumeration — it covers the makes that actually appear in Pakistani
 * registration data. `OTHER` reveals a free-text field, because a citizen whose
 * vehicle is not on this list must still be able to register it; a dropdown
 * with no escape hatch would silently make their vehicle unmonitorable.
 */
const OTHER = '__other__';

const MAKES = [
  'Toyota', 'Honda', 'Suzuki', 'Nissan', 'Yamaha',
  'Kia', 'Hyundai', 'Changan', 'MG', 'Proton', 'Prince',
  'Master', 'Mercedes-Benz', 'BMW', 'Audi', 'Lexus',
  'Isuzu', 'Mitsubishi', 'Daewoo', 'Adam', 'Faw', 'Jeep',
]
  .map((make) => ({ value: make, label: make }))
  .concat({ value: OTHER, label: 'Another make…' });

/** Colours police actually write on a FIR, so reports match registry records. */
const COLOURS = [
  'White', 'Silver', 'Black', 'Grey', 'Red', 'Blue', 'Green', 'Maroon',
  'Beige', 'Gold', 'Brown', 'Orange', 'Yellow', 'Pink',
].map((colour) => ({ value: colour, label: colour }));

/** Chassis numbers are 17 characters on every PK-era vehicle. */
const CHASSIS_RE = /^[A-HJ-NPR-Z0-9]{17}$/;

function validateChassis(raw) {
  const value = (raw ?? '').toString().toUpperCase().replace(/[\s-]/g, '');
  if (!value) return null; // optional — but strongly encouraged
  if (value.length !== 17) return 'A chassis number is exactly 17 characters.';
  if (!CHASSIS_RE.test(value)) {
    return 'A chassis number uses letters and numbers only — I, O and Q are not used.';
  }
  return null;
}

/**
 * Add vehicle for monitoring (FR-14).
 *
 * Registering here turns on ANPR matching for the plate. The plate's current
 * registration status is shown live while the citizen types: monitoring a
 * vehicle that is already flagged as stolen would alert them about their own
 * car every time they drove past a camera, and — more seriously — a plate that
 * belongs to someone else must not be attached to this account.
 *
 * The form deliberately keeps everything except the plate optional. An
 * incomplete record is still useful for matching; a record the citizen could
 * not complete is useless.
 */
export default function AddVehicleScreen() {
  const router = useRouter();
  const { plate: initialPlate } = useLocalSearchParams();
  const addVehicle = useAddVehicle();

  const [values, setValues] = useState({
    plate: (initialPlate ?? '').toString().toUpperCase(),
    make: null,
    makeOther: '',
    model: '',
    year: '',
    colour: null,
    chassisNumber: '',
    nickname: '',
    isPrimary: false,
    acknowledgeFlagged: false,
  });
  const [photos, setPhotos] = useState([]);
  const [errors, setErrors] = useState({});
  const [formError, setFormError] = useState(null);

  const setField = (name) => (value) => {
    setValues((current) => ({ ...current, [name]: value }));
    if (errors[name]) setErrors((current) => ({ ...current, [name]: undefined }));
    if (formError) setFormError(null);
  };

  const normalizedPlate = normalizePlate(values.plate);
  const isOtherMake = values.make === OTHER;

  // Only once the plate parses — a malformed plate would burn a request for a
  // guaranteed 400.
  const status = useVehicleStatus(normalizedPlate, {
    enabled: Boolean(normalizedPlate) && !errors.plate,
  });

  const statusMeta = status.isSuccess ? VEHICLE_STATUS_META[status.data?.status] : null;
  const plateFlagged = Boolean(
    status.data?.status && status.data.status !== 'REGISTERED',
  );

  const handleSubmit = async () => {
    const nextErrors = {
      plate: validatePlate(values.plate),
      year: validateVehicleYear(values.year),
      make: isOtherMake && !values.makeOther.trim() ? 'Enter the make of your vehicle.' : null,
      chassisNumber: validateChassis(values.chassisNumber),
      photo: photos.length ? null : 'Add one photo of the vehicle.',
    };

    const cleaned = Object.fromEntries(
      Object.entries(nextErrors).filter(([, message]) => message),
    );
    setErrors(cleaned);
    if (Object.keys(cleaned).length) return;

    // A flagged plate can still be registered — the citizen may be the owner
    // reporting a stolen car — but they must be told what they are signing up
    // for rather than discovering it from the first alert.
    if (plateFlagged && !values.acknowledgeFlagged) {
      setErrors({
        acknowledgeFlagged:
          'Confirm that you understand this plate is already flagged before monitoring it.',
      });
      return;
    }

    const form = new FormData();
    appendIfPresent(form, 'plate', normalizedPlate);
    appendIfPresent(form, 'make', isOtherMake ? values.makeOther.trim() : values.make);
    appendIfPresent(form, 'model', values.model.trim());
    appendIfPresent(form, 'yearOfManufacture', values.year.trim());
    appendIfPresent(form, 'color', values.colour);
    appendIfPresent(form, 'chassisNumber', values.chassisNumber.trim().toUpperCase());
    appendIfPresent(form, 'nickname', values.nickname.trim());
    appendIfPresent(form, 'isPrimary', values.isPrimary ? 'true' : 'false');
    appendAssets(form, photos, { fieldName: 'photos', type: 'image/jpeg' });

    try {
      const vehicle = await addVehicle.mutateAsync(form);
      router.replace({
        pathname: '/(modal)/vehicle-detections',
        params: {
          vehicleId: vehicle?.vehicle?.id ?? vehicle?.id ?? '',
          plate: normalizedPlate,
          added: 'true',
        },
      });
    } catch (error) {
      setFormError(
        error?.message ?? 'We could not save this vehicle. Please try again in a moment.',
      );
    }
  };

  return (
    <Screen scroll>
      <View style={styles.intro}>
        <View style={styles.introIcon}>
          <Icon source="plus-circle" size={24} color={palette.blue800} />
        </View>
        <View style={styles.introText}>
          <Text style={styles.introTitle}>Monitor a vehicle</Text>
          <Text style={styles.introBody}>
            We will tell you when this plate is read by an IVVSP camera. Only the
            plate is matched — we do not track the vehicle's route beyond the
            sighting we send you.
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
        helperText="Exactly as printed on the number plate."
        required
        testID="add-vehicle-plate"
      />

      {status.isFetching ? (
        <View style={styles.statusStrip}>
          <Icon source="magnify" size={16} color={palette.slate500} />
          <Text style={styles.statusChecking}>Checking this plate…</Text>
        </View>
      ) : null}

      {statusMeta ? (
        <View style={styles.statusStrip}>
          <StatusBadge variant="vehicle" status={status.data?.status} size="small" />
          <Text style={styles.statusText}>{statusMeta.description}</Text>
        </View>
      ) : null}

      {status.isError ? (
        <Text style={styles.checkingFailed}>
          We could not check this plate right now. You can still register it.
        </Text>
      ) : null}

      {plateFlagged ? (
        <View style={styles.warning}>
          <Text style={styles.warningTitle}>This plate is already flagged</Text>
          <Text style={styles.warningBody}>{statusMeta?.description}</Text>
          <Acknowledgement
            checked={values.acknowledgeFlagged}
            onChange={setField('acknowledgeFlagged')}
          />
          {errors.acknowledgeFlagged ? (
            <Text style={styles.ackError}>{errors.acknowledgeFlagged}</Text>
          ) : null}
        </View>
      ) : null}

      <Text style={styles.sectionTitle}>Vehicle details</Text>

      <SelectField
        label="Make"
        value={values.make}
        onValueChange={setField('make')}
        options={MAKES}
        placeholder="Select a make"
        error={errors.make}
        testID="add-vehicle-make"
      />

      {isOtherMake ? (
        <FormField
          label="Make"
          value={values.makeOther}
          onChangeText={setField('makeOther')}
          error={errors.make}
          placeholder="e.g. Daewoo"
          autoCapitalize="words"
          containerStyle={styles.field}
          testID="add-vehicle-make-other"
        />
      ) : null}

      <FormField
        label="Model"
        value={values.model}
        onChangeText={setField('model')}
        placeholder="e.g. Corolla GLi"
        helperText="Optional."
        containerStyle={styles.field}
        testID="add-vehicle-model"
      />

      <FormField
        label="Year of manufacture"
        value={values.year}
        onChangeText={setField('year')}
        error={errors.year}
        placeholder="2021"
        keyboardType="number-pad"
        maxLength={4}
        required
        containerStyle={styles.field}
        testID="add-vehicle-year"
      />

      <SelectField
        label="Colour"
        value={values.colour}
        onValueChange={setField('colour')}
        options={COLOURS}
        placeholder="Select a colour"
        testID="add-vehicle-colour"
      />

      <FormField
        label="Chassis number"
        value={values.chassisNumber}
        onChangeText={(text) => setField('chassisNumber')(text.toUpperCase())}
        error={errors.chassisNumber}
        placeholder="MR0FR22G8K1234567"
        autoCapitalize="characters"
        autoCorrect={false}
        maxLength={17}
        helperText="17 characters, on the vehicle body or on your registration document. Optional, but it removes plate-swapping mistakes."
        containerStyle={styles.field}
        testID="add-vehicle-chassis"
      />

      <FormField
        label="Nickname"
        value={values.nickname}
        onChangeText={setField('nickname')}
        placeholder="e.g. Aamir's City"
        helperText="Optional. Makes a long list easier to scan."
        containerStyle={styles.field}
        testID="add-vehicle-nickname"
      />

      <Pressable
        onPress={() => setField('isPrimary')(!values.isPrimary)}
        style={styles.switchRow}
        accessibilityRole="checkbox"
        accessibilityState={{ checked: values.isPrimary }}
        accessibilityLabel="Make this my primary vehicle"
        testID="add-vehicle-primary"
      >
        <View style={styles.switchText}>
          <Text style={styles.switchTitle}>Make this my primary vehicle</Text>
          <Text style={styles.switchBody}>
            Only one vehicle can be primary at a time.
          </Text>
        </View>
        <Icon
          source={values.isPrimary ? 'checkbox-marked' : 'checkbox-blank-outline'}
          size={24}
          color={values.isPrimary ? palette.blue800 : palette.slate500}
        />
      </Pressable>

      <MediaPicker
        label="Photo of the vehicle"
        value={photos}
        onChange={setPhotos}
        error={errors.photo}
        required
        limit={{ ...UPLOAD_LIMITS.photo, maxCount: 3 }}
        helperText="A clear side view showing the plate. One is enough."
        testID="add-vehicle-photo"
      />

      <FormSubmitButton
        label="Start monitoring"
        icon="shield-check"
        onPress={handleSubmit}
        loading={addVehicle.isPending}
        disabled={addVehicle.isPending}
        testID="add-vehicle-submit"
      />

      <Text style={styles.legal}>
        Monitoring records sightings only. IVVSP retains camera footage under
        its own surveillance policy.
      </Text>
    </Screen>
  );
}

function Acknowledgement({ checked, onChange }) {
  return (
    <Pressable
      onPress={() => onChange(!checked)}
      style={styles.ackRow}
      accessibilityRole="checkbox"
      accessibilityState={{ checked: Boolean(checked) }}
      accessibilityLabel="I understand this plate is flagged and still want to monitor it"
      testID="add-vehicle-ack"
    >
      <Icon
        source={checked ? 'checkbox-marked' : 'checkbox-blank-outline'}
        size={22}
        color={checked ? palette.amber600 : palette.slate500}
      />
      <Text style={styles.ackText}>
        I understand this plate is flagged and still want to monitor it.
      </Text>
    </Pressable>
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
    backgroundColor: palette.blue100,
  },
  introText: { flex: 1 },
  introTitle: { fontSize: 18, fontWeight: '800', color: palette.slate900 },
  introBody: { fontSize: 13, color: palette.slate500, marginTop: 2, lineHeight: 18 },

  sectionTitle: {
    fontSize: 15,
    fontWeight: '800',
    color: palette.slate900,
    marginTop: spacing.md,
    marginBottom: spacing.md,
  },
  field: { marginTop: spacing.xs },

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
  statusChecking: { fontSize: 12, color: palette.slate500 },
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

  warning: {
    backgroundColor: palette.amber100,
    borderRadius: radius.md,
    borderWidth: 1,
    borderColor: palette.amber600,
    padding: spacing.md,
    marginBottom: spacing.md,
  },
  warningTitle: { fontSize: 14, fontWeight: '800', color: palette.amber600 },
  warningBody: { fontSize: 12, color: palette.slate700, marginTop: 2, lineHeight: 17 },
  ackRow: {
    flexDirection: 'row',
    alignItems: 'center',
    gap: spacing.sm,
    marginTop: spacing.md,
  },
  ackText: { flex: 1, fontSize: 13, color: palette.slate900, lineHeight: 18 },
  ackError: { fontSize: 12, color: palette.red600, marginTop: spacing.xs },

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
  // Zero-height pass-through row that makes the whole card tappable without
  // nesting a Pressable around decorative children.
  hiddenTap: { height: 0 },

  legal: {
    fontSize: 11,
    color: palette.slate500,
    lineHeight: 16,
    textAlign: 'center',
    marginTop: spacing.lg,
  },
});