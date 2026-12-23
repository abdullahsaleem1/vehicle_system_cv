import { useState } from 'react';
import { StyleSheet, View } from 'react-native';
import { useRouter } from 'expo-router';
import { Checkbox } from 'react-native-paper';
import { Text } from '../../i18n/Text';

import Screen from '../../components/common/Screen';
import FormField from '../../components/common/FormField';
import SelectField from '../../components/common/SelectField';
import { FormIntro } from '../../components/common/FormParts';
import { FormSubmitButton } from '../../components/common/PrimaryButton';
import { InlineError, LoadingState } from '../../components/common/States';
import { useCreatePass, useMemberships, useSocieties } from '../../hooks/queries';
import { palette, spacing } from '../../constants/colors';
import { validatePlate } from '../../utils/plate';
import { formatDateTime } from '../../utils/format';
import { dateLocale, t, textStart } from '../../i18n';

const HOUR = 3600_000;
const LENGTHS = [[3, '3 hours'], [6, '6 hours'], [12, '12 hours'], [24, '1 day'], [72, '3 days'], [168, '1 week'], [720, '30 days']]
  .map(([value, label]) => ({ value, label }));

function dayOptions() {
  return Array.from({ length: 14 }, (_, i) => {
    const d = new Date();
    d.setDate(d.getDate() + i);
    const label = i === 0 ? t('Today') : i === 1 ? t('Tomorrow') : d.toLocaleDateString(dateLocale(), { weekday: 'long', day: 'numeric', month: 'short' });
    return { value: i, label };
  });
}

function startOf(day, hour) {
  if (hour === 'now') return new Date();
  const d = new Date();
  d.setDate(d.getDate() + day);
  d.setHours(hour, 0, 0, 0);
  return d;
}

/** One visitor, one plate, one period. The gate accepts the plate only in that period. */
export default function InviteVisitorScreen() {
  const router = useRouter();
  const homes = useMemberships();
  const societies = useSocieties();
  const create = useCreatePass();
  const approved = (homes.data ?? []).filter((m) => m.status === 'approved');

  const [name, setName] = useState('');
  const [plate, setPlate] = useState('');
  const [homeId, setHomeId] = useState(null);
  const [day, setDay] = useState(0);
  const [hour, setHour] = useState('now');
  const [length, setLength] = useState(6);
  const [gates, setGates] = useState([]);
  const [errors, setErrors] = useState({});

  if (homes.isPending || societies.isPending) return <Screen><LoadingState label="Loading…" /></Screen>;
  const home = approved.find((m) => m.id === homeId) ?? approved[0];
  if (!home) return <Screen><InlineError message="The society office has to approve you as a resident first." /></Screen>;
  const allGates = (societies.data ?? []).find((s) => s.id === home.societyId)?.gates ?? [];

  const thisHour = new Date().getHours();
  const hours = [
    ...(day === 0 ? [{ value: 'now', label: 'Now' }] : []),
    ...Array.from({ length: 24 }, (_, h) => ({ value: h, label: new Date(2000, 0, 1, h).toLocaleTimeString(dateLocale(), { hour: 'numeric', minute: '2-digit' }) }))
      .filter((o) => day > 0 || o.value > thisHour),
  ];
  const from = startOf(day, hour);
  const until = new Date(from.getTime() + length * HOUR);

  const submit = async () => {
    const next = { name: name.trim().length > 1 ? null : 'Enter your visitor’s name.', plate: validatePlate(plate) };
    setErrors(next);
    if (next.name || next.plate) return;
    try {
      await create.mutateAsync({ societyId: home.societyId, visitorName: name.trim(), plate, gateIds: gates, from, until });
      router.back();
    } catch { /* shown below */ }
  };

  return (
    <Screen scroll>
      <FormIntro icon="account-plus" title="Invite a visitor" body={t('They are expected at {home}, {society}.', { home: home.unit, society: home.societyName })} />
      {create.isError ? <InlineError message={create.error?.message} /> : null}
      {approved.length > 1 ? (
        <SelectField label="Which home?" value={home.id} onValueChange={(v) => { setHomeId(v); setGates([]); }} options={approved.map((m) => ({ value: m.id, label: `${m.unit}, ${m.societyName}` }))} testID="invite-home" />
      ) : null}
      <FormField label="Visitor’s name" required value={name} onChangeText={setName} error={errors.name} maxLength={100} testID="invite-name" />
      <FormField label="Number plate" required value={plate} onChangeText={(text) => setPlate(text.toUpperCase())} error={errors.plate} placeholder="LEA-1234"
        autoCapitalize="characters" autoCorrect={false} maxLength={10} testID="invite-plate" />
      <SelectField label="Day" value={day} onValueChange={(v) => { setDay(v ?? 0); setHour(v ? 9 : 'now'); }} options={dayOptions()} testID="invite-day" />
      <SelectField label="From" value={hour} onValueChange={(v) => setHour(v ?? (day ? 9 : 'now'))} options={hours} testID="invite-hour" />
      <SelectField label="For how long?" value={length} onValueChange={(v) => setLength(v ?? 6)} options={LENGTHS} testID="invite-length" />

      {allGates.length > 1 ? (
        <View style={styles.gates}>
          <Text style={styles.label}>Gates</Text>
          <Text style={styles.hint}>Leave all unticked to allow any gate.</Text>
          {allGates.map((g) => (
            <Checkbox.Item key={g.id} label={g.name} status={gates.includes(g.id) ? 'checked' : 'unchecked'} color={palette.blue600} style={styles.gate} labelStyle={textStart()}
              onPress={() => setGates((v) => (v.includes(g.id) ? v.filter((x) => x !== g.id) : [...v, g.id]))} />
          ))}
        </View>
      ) : null}

      <Text style={styles.summary}>{t('The pass works from {from} to {until}.', { from: formatDateTime(from), until: formatDateTime(until) })}</Text>
      <FormSubmitButton label="Create pass" icon="check" loading={create.isPending} onPress={submit} testID="invite-submit" />
    </Screen>
  );
}

const styles = StyleSheet.create({
  gates: { marginBottom: spacing.md },
  gate: { paddingHorizontal: 0, paddingVertical: 2 },
  label: { fontSize: 13, fontWeight: '600', color: palette.slate700 },
  hint: { fontSize: 12, color: palette.slate500 },
  summary: { fontSize: 14, color: palette.slate900, fontWeight: '600', marginBottom: spacing.sm },
});
