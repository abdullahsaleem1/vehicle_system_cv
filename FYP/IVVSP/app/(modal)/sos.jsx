import { useCallback, useEffect, useRef, useState } from 'react';
import { Pressable, StyleSheet, View } from 'react-native';
import * as Location from 'expo-location';
import { Icon } from 'react-native-paper';
import { Text } from '../../i18n/Text';

import Screen from '../../components/common/Screen';
import PrimaryButton from '../../components/common/PrimaryButton';
import EmergencyCallout from '../../components/common/EmergencyCallout';
import { InlineError, LoadingState } from '../../components/common/States';
import { endpoints } from '../../services/api';
import { palette, radius, spacing } from '../../constants/colors';
import { t } from '../../i18n';

const KINDS = [
  { value: 'robbery', label: 'Robbery', icon: 'shield-alert' },
  { value: 'harassment', label: 'Harassment', icon: 'account-alert' },
  { value: 'accident', label: 'Accident', icon: 'car-emergency' },
  { value: 'medical', label: 'Medical', icon: 'ambulance' },
  { value: 'fire', label: 'Fire', icon: 'fire' },
  { value: 'other', label: 'Something else', icon: 'alert' },
];
const COUNTDOWN_S = 3;
const LOCATION_WAIT_MS = 5000;     // a call without a location is better than a call that is not sent
const SEND_LOCATION_MS = 15_000;
const CHECK_MS = 5000;

const wait = (ms) => new Promise((resolve) => { setTimeout(() => resolve(null), ms); });
const toPoint = (position) => (position ? {
  lat: position.coords.latitude, lng: position.coords.longitude, accuracy_m: position.coords.accuracy ?? null,
} : null);

/** Where the phone is, or null. Never throws and never asks twice. */
async function findMe() {
  try {
    const permission = await Location.requestForegroundPermissionsAsync();
    if (!permission.granted) return null;
    return toPoint(await Location.getCurrentPositionAsync({ accuracy: Location.Accuracy.High }));
  } catch {
    return null;
  }
}

/**
 * SOS. One tap on what is happening, three seconds to take it back, and the call goes out.
 *
 * While the call is open this screen keeps sending the location and shows whether someone has answered.
 */
export default function SosScreen() {
  const [call, setCall] = useState(undefined);        // undefined: not known yet; null: no open call
  const [countdown, setCountdown] = useState(null);   // { kind, left }
  const [sending, setSending] = useState(false);
  const [failure, setFailure] = useState(null);
  const locating = useRef(null);

  useEffect(() => {
    locating.current = findMe();                      // starts now, so that it is ready when the citizen taps
    endpoints.sos.open().then((r) => setCall(r.data)).catch(() => setCall(null));
  }, []);

  const send = useCallback(async (kind) => {
    setSending(true);
    setFailure(null);
    try {
      const point = await Promise.race([locating.current ?? findMe(), wait(LOCATION_WAIT_MS)]);
      setCall((await endpoints.sos.call({ kind, point })).data);
    } catch (error) {
      setFailure(error?.message ?? 'The call was not sent. Ring 15.');
    } finally {
      setSending(false);
    }
  }, []);

  useEffect(() => {
    if (!countdown) return undefined;
    const timer = setTimeout(() => {
      if (countdown.left > 1) setCountdown({ ...countdown, left: countdown.left - 1 });
      else { setCountdown(null); send(countdown.kind); }
    }, 1000);
    return () => clearTimeout(timer);
  }, [countdown, send]);

  const id = call && call.status !== 'closed' ? call.id : null;
  useEffect(() => {
    if (!id) return undefined;
    const check = setInterval(() => { endpoints.sos.get(id).then((r) => setCall(r.data)).catch(() => null); }, CHECK_MS);
    const move = async () => {
      const point = await findMe();
      if (point) endpoints.sos.location({ id, point }).catch(() => null);
    };
    const follow = setInterval(move, SEND_LOCATION_MS);
    return () => { clearInterval(check); clearInterval(follow); };
  }, [id]);

  const safe = async () => {
    try { setCall((await endpoints.sos.safe(id)).data); } catch (error) { setFailure(error?.message ?? 'This did not work. Please try again.'); }
  };

  if (call === undefined) return <Screen><LoadingState label="Loading…" /></Screen>;

  if (countdown || sending) {
    return (
      <Screen>
        <View style={styles.center} accessibilityLiveRegion="assertive">
          <View style={styles.circle}><Text style={styles.count}>{countdown ? String(countdown.left) : '…'}</Text></View>
          <Text style={styles.title}>{countdown ? 'Calling security' : 'Sending your call…'}</Text>
          {countdown ? <PrimaryButton label="Cancel" mode="outlined" onPress={() => setCountdown(null)} style={styles.wide} testID="sos-cancel" /> : null}
        </View>
      </Screen>
    );
  }

  if (call) {
    const state = STATES[call.status] ?? STATES.sent;
    return (
      <Screen scroll>
        <View style={[styles.status, { backgroundColor: state.surface }]} accessibilityRole="alert" accessibilityLiveRegion="assertive">
          <Icon source={state.icon} size={44} color={state.color} />
          <Text style={[styles.title, { color: state.color }]}>{state.title}</Text>
          <Text style={styles.body}>{call.status === 'sent' && !call.located ? 'Keep this screen open and your phone on.' : state.body}</Text>
          <Text style={styles.reference}>{t('Reference {number}', { number: call.reference })}</Text>
        </View>
        {call.status !== 'closed' && !call.located ? <Text style={styles.warn}>Your phone gave no location. Tell security where you are when they ring you.</Text> : null}
        {call.status !== 'closed' && !call.covered ? <Text style={styles.warn}>You seem to be outside the area that we cover. Ring 15 first.</Text> : null}
        {failure ? <InlineError message={failure} /> : null}
        {call.status === 'closed' ? <PrimaryButton label="Call again" icon="alert" tone="danger" onPress={() => setCall(null)} />
          : call.safe ? <Text style={styles.body}>You told security that you are safe. They will still check on you.</Text>
            : <PrimaryButton label="I am safe now" icon="check" mode="outlined" onPress={safe} testID="sos-safe" />}
        <EmergencyCallout title="In danger right now?" body="You can ring the police or rescue at any time." style={styles.callout} />
      </Screen>
    );
  }

  return (
    <Screen scroll>
      <Text style={styles.title}>What is happening?</Text>
      <Text style={styles.lead}>Tap one. Security gets your location and your phone number.</Text>
      {failure ? <InlineError message={failure} /> : null}
      <View style={styles.grid}>
        {KINDS.map((kind) => (
          <Pressable key={kind.value} onPress={() => setCountdown({ kind: kind.value, left: COUNTDOWN_S })} accessibilityRole="button"
            accessibilityLabel={t(kind.label)} style={({ pressed }) => [styles.tile, pressed && styles.tilePressed]} testID={`sos-${kind.value}`}>
            <Icon source={kind.icon} size={34} color={palette.red600} />
            <Text style={styles.tileText}>{kind.label}</Text>
          </Pressable>
        ))}
      </View>
      <EmergencyCallout style={styles.callout} title="This does not call the police" body="It reaches the security staff of your town. For the police or an ambulance, ring them as well." />
    </Screen>
  );
}

const STATES = {
  sent: { icon: 'broadcast', title: 'Your call is with security', body: 'They can see where you are. Keep this screen open.', color: palette.red700, surface: palette.red100 },
  unanswered: { icon: 'phone-alert', title: 'Nobody has answered yet', body: 'Ring 15 now. We have told senior staff as well.', color: palette.red700, surface: palette.red100 },
  accepted: { icon: 'shield-check', title: 'Security is on it', body: 'Someone has your call. Keep your phone on, because they may ring you.', color: palette.green800, surface: palette.green100 },
  closed: { icon: 'check-circle', title: 'Your call is closed', body: 'If you still need help, call again.', color: palette.slate700, surface: palette.slate100 },
};

const styles = StyleSheet.create({
  title: { fontSize: 22, fontWeight: '800', color: palette.slate900 },
  lead: { fontSize: 14, color: palette.slate700, marginTop: 4, marginBottom: spacing.md, lineHeight: 20 },
  grid: { flexDirection: 'row', flexWrap: 'wrap', gap: spacing.sm },
  tile: {
    flexBasis: '47%', flexGrow: 1, minHeight: 104, alignItems: 'center', justifyContent: 'center', gap: spacing.sm,
    borderRadius: radius.lg, backgroundColor: palette.red100, borderWidth: 1, borderColor: palette.slate200,
  },
  tilePressed: { borderColor: palette.red600 },
  tileText: { fontSize: 16, fontWeight: '700', color: palette.slate900 },
  center: { flex: 1, alignItems: 'center', justifyContent: 'center', gap: spacing.lg, paddingVertical: spacing.lg },
  circle: { width: 150, height: 150, borderRadius: 75, alignItems: 'center', justifyContent: 'center', backgroundColor: palette.red600 },
  count: { fontSize: 64, fontWeight: '900', color: palette.white },
  wide: { alignSelf: 'stretch' },
  status: { alignItems: 'center', gap: spacing.sm, padding: spacing.lg, borderRadius: radius.lg, marginBottom: spacing.md },
  body: { fontSize: 14, color: palette.slate900, textAlign: 'center', lineHeight: 20 },
  reference: { fontSize: 12, color: palette.slate700 },
  warn: { fontSize: 14, fontWeight: '700', color: palette.amber700, marginBottom: spacing.md, lineHeight: 20 },
  callout: { marginTop: spacing.lg },
});
