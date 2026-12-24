import { useState } from 'react';
import { StyleSheet, View } from 'react-native';
import { useRouter } from 'expo-router';
import { Icon } from 'react-native-paper';
import { Text } from '../../i18n/Text';

import Screen from '../../components/common/Screen';
import { FinePrint, FormIntro, SectionHeading } from '../../components/common/FormParts';
import FormField from '../../components/common/FormField';
import SelectField from '../../components/common/SelectField';
import WhenField, { whenFields } from '../../components/common/WhenField';
import { FormSubmitButton } from '../../components/common/PrimaryButton';
import MediaPicker from '../../components/common/MediaPicker';
import AudioRecorder from '../../components/common/AudioRecorder';
import LocationCapture from '../../components/common/LocationCapture';
import { InlineError } from '../../components/common/States';
import { useSubmitComplaint, useZoneOptions } from '../../hooks/queries';
import {
  CITIES,
  COMPLAINT_CATEGORIES,
  palette,
  spacing,
} from '../../constants/colors';
import { validateDescription } from '../../utils/validation';
import { appendAssets, appendIfPresent, locationFields } from '../../utils/upload';

/**
 * Traffic complaint (FR-15).
 *
 * The distinguishing feature of this flow is that either typed text **or** a
 * voice note counts as the description. A citizen reporting reckless driving
 * from a moving vehicle, or an argument they were part of, is exactly the
 * person least able to type — and a mandatory text box is how those reports
 * never get filed.
 */
export default function NewComplaintScreen() {
  const router = useRouter();
  const submit = useSubmitComplaint();

  const [values, setValues] = useState({
    category: null,
    when: null,
    description: '',
    city: null,
    zone: null,
    landmark: '',
    plate: '',
    vehicleDetails: '',
  });
  const [location, setLocation] = useState(null);
  const [media, setMedia] = useState([]);
  const [audio, setAudio] = useState(null);
  const [errors, setErrors] = useState({});
  const [formError, setFormError] = useState(null);

  const setField = (name) => (value) => {
    setValues((v) => ({ ...v, [name]: value }));
    if (errors[name]) setErrors((e) => ({ ...e, [name]: undefined }));
    if (formError) setFormError(null);
  };

  const zones = useZoneOptions(values.city);

  const handleSubmit = async () => {
    // The voice note substitutes for the text, so the description validator is
    // only enforced when there is no audio attached.
    const nextErrors = {
      category: values.category ? null : 'Choose what kind of complaint this is.',
      when: values.when ? null : 'Choose the closest time.',
      city: values.city ? null : 'Select the city.',
      description: audio
        ? null
        : validateDescription(values.description, {
            min: 15,
            label: 'Description',
          }),
    };

    const cleaned = Object.fromEntries(
      Object.entries(nextErrors).filter(([, message]) => message),
    );
    setErrors(cleaned);
    if (Object.keys(cleaned).length) return;

    const form = new FormData();
    appendIfPresent(form, 'category', values.category);
    appendIfPresent(form, 'description', values.description.trim() || undefined);
    appendIfPresent(form, 'city', values.city);
    appendIfPresent(form, 'zone', values.zone);
    appendIfPresent(form, 'landmark', values.landmark.trim());
    appendIfPresent(form, 'plate', values.plate.trim().toUpperCase() || undefined);
    appendIfPresent(form, 'vehicleDetails', values.vehicleDetails.trim() || undefined);

    Object.entries({ ...whenFields(values.when), ...locationFields(location) }).forEach(([key, value]) =>
      appendIfPresent(form, key, value),
    );

    appendAssets(form, media, { fieldName: 'photos', type: 'image/jpeg' });
    if (audio) {
      appendAssets(form, [audio], { fieldName: 'voiceNote', type: 'audio/mp4' });
    }

    try {
      const result = await submit.mutateAsync(form);

      router.replace({
        pathname: '/(modal)/report-confirmation',
        params: {
          reportId: result?.reportId ?? result?.id ?? '',
          submittedAt: result?.submittedAt ?? '',
          type: 'TRAFFIC_COMPLAINT',
          plate: values.plate.trim().toUpperCase() || undefined,
          nextSteps:
            'Staff in your zone review your complaint.|You get a message at each step.|Follow it any time under Report, Track reports.',
        },
      });
    } catch (error) {
      setFormError(
        error?.message ?? 'We could not submit your complaint. Please try again.',
      );
    }
  };

  return (
    <Screen scroll>
      <FormIntro
        icon="bullhorn"
        title="File a traffic complaint"
        body="Reckless driving, illegal parking, signal violations and road hazards go to the staff of your zone."
      />

      {formError ? <InlineError message={formError} /> : null}

      <SectionHeading step={1} title="Type of complaint" />
      <SelectField
        label="What kind of complaint?"
        value={values.category}
        onValueChange={setField('category')}
        options={COMPLAINT_CATEGORIES.map((c) => ({
          value: c.value,
          label: c.label,
          icon: c.icon,
        }))}
        error={errors.category}
        required
        testID="complaint-category"
      />

      <SectionHeading step={2} title="What happened?" hint="Type it, or record a voice note — either is enough." />
      <FormField
        label="Description"
        value={values.description}
        onChangeText={setField('description')}
        error={errors.description}
        placeholder="What did the driver or rider do, and how did it endanger you or others?"
        helperText={
          audio
            ? 'Optional — a voice note below already covers this.'
            : 'At least 15 characters, unless you attach a voice note.'
        }
        multiline
        numberOfLines={5}
        maxLength={2000}
        required={!audio}
        containerStyle={styles.field}
        testID="complaint-description"
      />

      <AudioRecorder
        value={audio}
        onChange={(next) => {
          setAudio(next);
          if (next && errors.description) setErrors((e) => ({ ...e, description: undefined }));
        }}
        testID="complaint-audio"
      />

      <SectionHeading step={3} title="When and where?" />
      <WhenField value={values.when} onValueChange={setField('when')} error={errors.when} required testID="complaint-when" />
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
        testID="complaint-city"
      />

      <SelectField
        label="Zone"
        value={values.zone}
        onValueChange={setField('zone')}
        options={zones}
        placeholder="Select a zone"
        disabled={!zones.length}
        helperText={zones.length ? undefined : values.city ? 'No IVVSP zones in this city yet.' : 'Choose a city first.'}
        testID="complaint-zone"
      />

      <FormField
        label="Landmark or street"
        value={values.landmark}
        onChangeText={setField('landmark')}
        placeholder="e.g. Shahrah-e-Faisal, near Liaquatabad Flyover"
        helperText="Optional. Staff see this, so do not add your home address."
        containerStyle={styles.field}
        testID="complaint-landmark"
      />

      <LocationCapture
        value={location}
        onChange={setLocation}
        label="Attach my location"
        testID="complaint-location"
      />

      <SectionHeading step={4} title="Vehicle involved" />
      <View style={styles.optionalNote}>
        <Icon source="information-outline" size={15} color={palette.slate500} />
        <Text style={styles.optionalText}>
          Optional. Without a plate, complaints are still accepted but cannot be
          traced to an individual vehicle.
        </Text>
      </View>

      <FormField
        label="Number plate"
        value={values.plate}
        onChangeText={(text) => setField('plate')(text.toUpperCase())}
        placeholder="LHR-1234"
        autoCapitalize="characters"
        autoCorrect={false}
        maxLength={10}
        containerStyle={styles.field}
        testID="complaint-plate"
      />

      <FormField
        label="Vehicle description"
        value={values.vehicleDetails}
        onChangeText={setField('vehicleDetails')}
        placeholder="e.g. white Suzuki hatchback, dark tinted windows"
        maxLength={200}
        containerStyle={styles.field}
        testID="complaint-vehicle"
      />

      <MediaPicker
        label="Photos or video"
        value={media}
        onChange={setMedia}
        allowVideo
        testID="complaint-media"
      />

      <FormSubmitButton
        label="Submit complaint"
        icon="send"
        onPress={handleSubmit}
        loading={submit.isPending}
        disabled={submit.isPending}
        testID="complaint-submit"
      />

      <FinePrint>
        Staff who handle your complaint can read this. Do not include your
        name, CNIC or home address in the description.
      </FinePrint>
    </Screen>
  );
}

const styles = StyleSheet.create({

  field: { marginTop: spacing.xs },

  optionalNote: { flexDirection: 'row', gap: spacing.sm, marginBottom: spacing.md },
  optionalText: { flex: 1, fontSize: 12, color: palette.slate500, lineHeight: 17 },

});
