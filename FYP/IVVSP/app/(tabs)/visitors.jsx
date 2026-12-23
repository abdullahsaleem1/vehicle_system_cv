import { useState } from 'react';
import { StyleSheet, View } from 'react-native';
import { useRouter } from 'expo-router';
import { Icon } from 'react-native-paper';
import { Text } from '../../i18n/Text';

import Screen from '../../components/common/Screen';
import FormField from '../../components/common/FormField';
import SelectField from '../../components/common/SelectField';
import PrimaryButton from '../../components/common/PrimaryButton';
import { EmptyState, ErrorState, InlineError, LoadingState } from '../../components/common/States';
import { useCancelPass, useJoinSociety, useMemberships, useMyPasses, useSocieties } from '../../hooks/queries';
import { palette, radius, spacing } from '../../constants/colors';
import { formatDateTime } from '../../utils/format';
import { confirmAction } from '../../utils/confirm';
import { t } from '../../i18n';

/**
 * Visitors: a resident tells the gates who is coming.
 *
 * Staff approve each resident first, so this screen has three states: ask to join a society, wait for approval, and
 * the list of passes.
 */
export default function VisitorsScreen() {
  const router = useRouter();
  const homes = useMemberships();
  const list = homes.data ?? [];
  const approved = list.filter((m) => m.status === 'approved');
  const passes = useMyPasses({ enabled: approved.length > 0 });
  const [joining, setJoining] = useState(false);

  if (homes.isPending) return <Screen><LoadingState label="Loading your home…" /></Screen>;
  if (homes.isError) return <Screen><ErrorState error={homes.error} onRetry={homes.refetch} retrying={homes.isFetching} /></Screen>;

  const items = passes.data ?? [];
  const now = Date.now();
  const current = items.filter((p) => p.status === 'active' && new Date(p.validUntil).getTime() > now);
  const past = items.filter((p) => !current.includes(p)).slice(0, 10);

  return (
    <Screen scroll onRefresh={() => { homes.refetch(); if (approved.length) passes.refetch(); }} refreshing={homes.isRefetching || passes.isRefetching}>
      <View style={styles.head}>
        <View style={styles.headText}>
          <Text style={styles.title}>Expected visitors</Text>
          <Text style={styles.subtitle}>The gate recognises the number plate, so your visitor does not wait for a call.</Text>
        </View>
        {approved.length ? (
          <PrimaryButton label="Invite" icon="plus" compact style={styles.invite} onPress={() => router.push('/(modal)/invite-visitor')} testID="visitors-invite" />
        ) : null}
      </View>

      {list.map((m) => <Home key={m.id} home={m} />)}
      {!list.length || joining ? <JoinForm taken={list.filter((m) => m.status !== 'rejected').map((m) => m.societyId)} onDone={() => setJoining(false)} /> : (
        <PrimaryButton label="Add another home" icon="home-plus-outline" mode="text" compact onPress={() => setJoining(true)} style={styles.another} />
      )}

      {approved.length ? (
        <>
          {passes.isPending ? <LoadingState label="Loading passes…" /> : null}
          {passes.isError ? <ErrorState error={passes.error} onRetry={passes.refetch} retrying={passes.isFetching} /> : null}
          {passes.isSuccess && !items.length ? (
            <EmptyState icon="account-clock-outline" title="Nobody expected" message="Invite a visitor and their plate is expected at the gate for the time you choose."
              actionLabel="Invite a visitor" onAction={() => router.push('/(modal)/invite-visitor')} />
          ) : null}
          {current.length ? <Text style={styles.section}>Now and next</Text> : null}
          {current.map((p) => <Pass key={p.id} pass={p} started={new Date(p.validFrom).getTime() <= now} />)}
          {past.length ? <Text style={styles.section}>Earlier</Text> : null}
          {past.map((p) => <Pass key={p.id} pass={p} over />)}
        </>
      ) : null}
    </Screen>
  );
}

const HOME_STATE = {
  approved: ['check-circle', palette.green600, 'Approved resident'],
  pending: ['clock-outline', palette.amber600, 'Waiting for the society office to approve you'],
  rejected: ['close-circle', palette.red600, 'Not approved. Contact the society office, or ask again below.'],
};

function Home({ home }) {
  const [icon, color, text] = HOME_STATE[home.status] ?? HOME_STATE.pending;
  return (
    <View style={styles.home}>
      <Icon source="home-account" size={24} color={palette.blue600} />
      <View style={styles.headText}>
        <Text style={styles.homeTitle}>{home.unit}</Text>
        <Text style={styles.meta}>{home.societyName}</Text>
        <View style={styles.inline}><Icon source={icon} size={14} color={color} /><Text style={[styles.meta, styles.headText]}>{text}</Text></View>
      </View>
    </View>
  );
}

function JoinForm({ taken, onDone }) {
  const societies = useSocieties();
  const join = useJoinSociety();
  const [society, setSociety] = useState(null);
  const [unit, setUnit] = useState('');
  const [errors, setErrors] = useState({});
  const options = (societies.data ?? []).filter((s) => !taken.includes(s.id)).map((s) => ({ value: s.id, label: s.city ? `${s.name}, ${s.city}` : s.name }));

  const send = async () => {
    const next = { society: society ? null : 'Choose your society.', unit: unit.trim() ? null : 'Enter your house or flat.' };
    setErrors(next);
    if (next.society || next.unit) return;
    try {
      await join.mutateAsync({ societyId: society, unit: unit.trim() });
      onDone();
    } catch { /* shown below */ }
  };
  if (societies.isError) return <ErrorState error={societies.error} onRetry={societies.refetch} retrying={societies.isFetching} />;
  return (
    <View style={styles.join}>
      <Text style={styles.homeTitle}>Tell us where you live</Text>
      <Text style={[styles.meta, styles.joinText]}>The society office checks this once. After that you can invite visitors yourself.</Text>
      {join.isError ? <InlineError message={join.error?.message} /> : null}
      <SelectField label="Society" required value={society} onValueChange={setSociety} options={options} error={errors.society}
        placeholder={societies.isPending ? 'Loading…' : 'Choose your society'} testID="join-society" />
      <FormField label="House or flat" required value={unit} onChangeText={setUnit} error={errors.unit} maxLength={100}
        placeholder="House 12, Street 4, Sector A" testID="join-unit" />
      <PrimaryButton label="Ask to join" icon="send" loading={join.isPending} onPress={send} testID="join-submit" />
    </View>
  );
}

function Pass({ pass, started, over }) {
  const cancel = useCancelPass();
  const state = pass.status === 'cancelled' ? t('Cancelled') : over ? t('Finished') : started ? t('Can enter now') : t('Coming up');
  return (
    <View style={[styles.pass, over && styles.over]}>
      <View style={styles.passHead}>
        <Text style={styles.plate}>{pass.plate}</Text>
        <Text style={[styles.state, started && !over && styles.live]}>{state}</Text>
      </View>
      <Text style={styles.homeTitle}>{pass.visitorName}</Text>
      <Text style={styles.meta}>{t('{from} to {until}', { from: formatDateTime(pass.validFrom), until: formatDateTime(pass.validUntil) })}</Text>
      <Text style={styles.meta}>{pass.gateNames.length ? pass.gateNames.join(', ') : t('Any gate')} · {pass.reference}</Text>
      {cancel.isError ? <InlineError message={cancel.error?.message} /> : null}
      {!over ? (
        <PrimaryButton label="Cancel pass" mode="text" tone="danger" compact loading={cancel.isPending} style={styles.cancel} testID={`cancel-${pass.reference}`}
          onPress={() => confirmAction({ title: 'Cancel this pass?', message: t('{name} ({plate}) will no longer be expected at the gate.', { name: pass.visitorName, plate: pass.plate }),
            action: 'Cancel pass', onConfirm: () => cancel.mutate(pass.id) })} />
      ) : null}
    </View>
  );
}

const box = { borderWidth: 1, borderColor: palette.slate200, borderRadius: radius.md, padding: spacing.md, marginBottom: spacing.sm, backgroundColor: palette.white };
const styles = StyleSheet.create({
  head: { flexDirection: 'row', gap: spacing.md, marginBottom: spacing.lg },
  headText: { flex: 1 },
  title: { fontSize: 20, fontWeight: '800', color: palette.slate900 },
  subtitle: { fontSize: 13, color: palette.slate500, marginTop: 2, lineHeight: 18 },
  home: { ...box, flexDirection: 'row', gap: spacing.md, backgroundColor: palette.blue50, borderColor: palette.blue50 },
  homeTitle: { fontSize: 15, fontWeight: '700', color: palette.slate900 },
  meta: { fontSize: 13, color: palette.slate500, lineHeight: 19 },
  inline: { flexDirection: 'row', alignItems: 'center', gap: 4, marginTop: 2 },
  join: { ...box, padding: spacing.lg, marginTop: spacing.sm },
  joinText: { marginBottom: spacing.md },
  invite: { alignSelf: 'flex-start', marginTop: 0 },
  another: { alignSelf: 'flex-start', marginTop: 0 },
  section: { fontSize: 14, fontWeight: '800', color: palette.slate900, marginTop: spacing.lg, marginBottom: spacing.sm },
  pass: box,
  over: { backgroundColor: palette.slate50 },
  passHead: { flexDirection: 'row', justifyContent: 'space-between', alignItems: 'center', marginBottom: spacing.xs },
  plate: { fontSize: 18, fontWeight: '800', letterSpacing: 2, color: palette.slate900 },
  state: { fontSize: 12, fontWeight: '700', color: palette.slate500 },
  live: { color: palette.green700 },
  cancel: { alignSelf: 'flex-start', marginTop: spacing.xs },
});
