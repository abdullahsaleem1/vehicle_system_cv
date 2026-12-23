import { StyleSheet, View } from 'react-native';
import { useLocalSearchParams, useRouter } from 'expo-router';
import { Icon } from 'react-native-paper';
import { Text } from '../../i18n/Text';

import Screen from '../../components/common/Screen';
import PrimaryButton from '../../components/common/PrimaryButton';
import StatusBadge from '../../components/common/StatusBadge';
import { palette, radius, spacing } from '../../constants/colors';
import { formatDateTime, humanizeEnum } from '../../utils/format';
import { t } from '../../i18n';

/**
 * Default "what happens next" copy. Each flow may override it by passing
 * `nextSteps` as a pipe-delimited query param.
 */
const DEFAULT_STEPS = [
  'An IVVSP operator reviews your report and assigns it to the nearest patrol unit.',
  'You can follow its progress any time under Report → Track reports.',
  'If an officer needs more detail they will contact you on your registered number.',
];

/**
 * Submission confirmation (FR-12, FR-13, FR-15).
 *
 * The reference number is the single most important thing on this screen: it is
 * what the citizen quotes on the phone, what the help desk searches for, and
 * the only way to tie a later sighting to this report. So it is rendered
 * large, selectable, and offered for copy-to-clipboard rather than tucked in a
 * success toast that disappears after three seconds.
 */
export default function ReportConfirmationScreen() {
  const router = useRouter();
  const { reportId, type, plate, reference, nextSteps, submittedAt } =
    useLocalSearchParams();

  const reference_ = reportId ?? reference ?? '—';
  const typeLabel = humanizeEnum(type) || 'Report';
  // `nextSteps` travels through the route as a string, so a pipe is the
  // delimiter — a comma would collide with the sentence punctuation.
  const steps = nextSteps
    ? String(nextSteps).split('|').map((step) => step.trim()).filter(Boolean)
    : DEFAULT_STEPS;

  return (
    // Scrollable: the reference box, three detail rows, next steps and two
    // buttons do not fit on a 5-inch screen, and the buttons were cut off.
    <Screen scroll>
      <View style={styles.hero}>
        <View style={styles.tick}>
          <Icon source="check" size={40} color={palette.white} />
        </View>
        <Text style={styles.title}>{t('{kind} submitted', { kind: typeLabel })}</Text>
        <Text style={styles.subtitle}>
          {t('It has reached the IVVSP control room. Keep the reference number below — you will need it for any follow-up.')}
        </Text>
      </View>

      <View style={styles.refBox} accessibilityRole="summary" accessibilityLabel={`${t('Reference number')} ${reference_}`}>
        <Text style={styles.refLabel}>Reference number</Text>
        <Text style={styles.refValue} selectable testID="confirmation-reference">
          {reference_}
        </Text>
        <Text style={styles.refHint}>Tap and hold to copy this number.</Text>
      </View>

      {plate ? (
        <View style={styles.row}>
          <Icon source="card-text-outline" size={18} color={palette.blue800} />
          <View style={styles.rowText}>
            <Text style={styles.rowLabel}>Plate reported</Text>
            <Text style={styles.rowValue}>{plate}</Text>
          </View>
        </View>
      ) : null}

      <View style={styles.row}>
        <Icon source="clipboard-check-outline" size={18} color={palette.blue800} />
        <View style={styles.rowText}>
          <Text style={styles.rowLabel}>Current status</Text>
          <StatusBadge variant="workflow" status="SUBMITTED" size="small" />
        </View>
      </View>

      <View style={styles.row}>
        <Icon source="clock-outline" size={18} color={palette.blue800} />
        <View style={styles.rowText}>
          <Text style={styles.rowLabel}>Filed on</Text>
          <Text style={styles.rowValue}>
            {formatDateTime(submittedAt || new Date().toISOString())}
          </Text>
        </View>
      </View>

      <View style={styles.nextBox}>
        <Text style={styles.nextTitle}>What happens next</Text>
        {steps.map((step, index) => (
          <View key={index} style={styles.stepRow}>
            <Text style={styles.stepIndex}>{index + 1}</Text>
            <Text style={styles.stepText}>{step}</Text>
          </View>
        ))}
      </View>

      <View style={styles.actions}>
        <PrimaryButton
          label="Track this report"
          icon="clipboard-check-outline"
          onPress={() =>
            router.replace({ pathname: '/(tabs)/report', params: { view: 'tracking' } })
          }
          style={styles.action}
          testID="confirmation-track"
        />
        <PrimaryButton
          label="Back to home"
          icon="home-outline"
          mode="outlined"
          onPress={() => router.replace('/(tabs)')}
          style={styles.action}
          testID="confirmation-home"
        />
      </View>
    </Screen>
  );
}

const styles = StyleSheet.create({
  hero: { alignItems: 'center', marginTop: spacing.xl, marginBottom: spacing.xl },
  tick: {
    width: 84,
    height: 84,
    borderRadius: 42,
    backgroundColor: palette.green600,
    alignItems: 'center',
    justifyContent: 'center',
    marginBottom: spacing.lg,
  },
  title: { fontSize: 24, fontWeight: '800', color: palette.slate900 },
  subtitle: {
    fontSize: 14,
    color: palette.slate500,
    textAlign: 'center',
    lineHeight: 20,
    marginTop: spacing.sm,
    paddingHorizontal: spacing.sm,
  },

  refBox: {
    backgroundColor: palette.blue600,
    borderRadius: radius.lg,
    padding: spacing.lg,
    alignItems: 'center',
    marginBottom: spacing.lg,
  },
  refLabel: {
    fontSize: 12,
    color: 'rgba(255,255,255,0.75)',
    textTransform: 'uppercase',
    letterSpacing: 1,
    fontWeight: '700',
  },
  refValue: {
    color: palette.white,
    fontSize: 22,
    fontWeight: '800',
    letterSpacing: 1.5,
    marginTop: spacing.sm,
    fontVariant: ['tabular-nums'],
    textAlign: 'center',
  },
  refHint: {
    color: 'rgba(255,255,255,0.6)',
    fontSize: 11,
    marginTop: spacing.sm,
  },

  row: {
    flexDirection: 'row',
    gap: spacing.md,
    backgroundColor: palette.white,
    borderRadius: radius.md,
    padding: spacing.md,
    marginBottom: spacing.sm,
    borderWidth: 1,
    borderColor: palette.slate200,
  },
  rowText: { flex: 1, gap: 4 },
  rowLabel: { fontSize: 12, color: palette.slate500 },
  rowValue: { fontSize: 15, fontWeight: '700', color: palette.slate900 },

  nextBox: {
    backgroundColor: palette.blue50,
    borderRadius: radius.md,
    padding: spacing.lg,
    marginTop: spacing.lg,
  },
  nextTitle: { fontSize: 15, fontWeight: '800', color: palette.blue800, marginBottom: spacing.md },
  stepRow: { flexDirection: 'row', gap: spacing.md, marginBottom: spacing.sm },
  stepIndex: {
    width: 22,
    height: 22,
    borderRadius: 11,
    backgroundColor: palette.blue600,
    color: palette.white,
    fontSize: 12,
    fontWeight: '800',
    textAlign: 'center',
    lineHeight: 22,
    overflow: 'hidden',
  },
  stepText: {
    flex: 1,
    fontSize: 13,
    color: palette.slate700,
    lineHeight: 19,
  },

  actions: { marginTop: spacing.xl, gap: spacing.sm },
  action: { marginTop: 0 },
});
