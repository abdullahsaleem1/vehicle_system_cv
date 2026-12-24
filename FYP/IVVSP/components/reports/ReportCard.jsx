import { useState } from 'react';
import { Pressable, ScrollView, StyleSheet, View } from 'react-native';
import { Icon } from 'react-native-paper';
import { Text } from '../../i18n/Text';

import StatusBadge from '../common/StatusBadge';
import PrimaryButton from '../common/PrimaryButton';
import FormField from '../common/FormField';
import ReportTimeline from './ReportTimeline';
import { useReopenReport } from '../../hooks/queries';
import { palette, radius, spacing } from '../../constants/colors';
import { formatDateTime, formatRelative, humanizeEnum } from '../../utils/format';
import { t } from '../../i18n';

/**
 * One filed report / complaint (FR-12, FR-13, FR-15 tracking).
 *
 * Previously Home, the Report hub and the Advisories tab each rendered their
 * own version of this row with different fields and spacing. A citizen saw the
 * same report three different ways. This is now the single implementation:
 *
 *   compact  — Home "recent reports": type, reference, age, status
 *   full     — Tracking list: adds plate, description, evidence chips and
 *              the timeline with staff's messages
 *
 * The reference number is always visible and selectable because it is what the
 * citizen quotes to the help desk.
 */
export default function ReportCard({ report, compact = false, onPress, testID }) {
  const reference = report.reportId ?? report.id;
  const typeLabel = humanizeEnum(report.type) || 'Report';
  const meta = REPORT_TYPE_META[report.type] ?? REPORT_TYPE_META.DEFAULT;

  const body = (
    <>
      <View style={styles.head}>
        <View style={[styles.icon, { backgroundColor: meta.surface }]}>
          <Icon source={meta.icon} size={18} color={meta.color} />
        </View>
        <View style={styles.headText}>
          <Text style={styles.type} numberOfLines={1}>
            {typeLabel}
          </Text>
          <Text style={styles.reference} selectable numberOfLines={1}>
            {reference}
          </Text>
        </View>
        <StatusBadge variant="workflow" status={report.status} size="small" />
      </View>

      <View style={styles.metaRow}>
        <Text style={styles.meta}>{t('Filed {when}', { when: formatRelative(report.createdAt) })}</Text>
        {!compact && report.updatedAt && report.updatedAt !== report.createdAt ? (
          <Text style={styles.meta}> · {t('Updated {when}', { when: formatRelative(report.updatedAt) })}</Text>
        ) : null}
        {report.plate ? (
          <View style={styles.plateTag}>
            <Text style={styles.plateText}>{report.plate}</Text>
          </View>
        ) : null}
      </View>

      {!compact && report.description ? (
        <Text style={styles.description} numberOfLines={3}>
          {report.description}
        </Text>
      ) : null}

      {!compact && report.evidence?.length ? (
        <ScrollView
          horizontal
          showsHorizontalScrollIndicator={false}
          contentContainerStyle={styles.evidenceStrip}
        >
          {report.evidence.map((item, index) => (
            <View key={item.id ?? item.url ?? index} style={styles.evidenceTag}>
              <Icon source={evidenceIcon(item.type)} size={13} color={palette.slate500} />
              <Text style={styles.evidenceText}>{humanizeEnum(item.type)}</Text>
            </View>
          ))}
        </ScrollView>
      ) : null}

      {!compact && report.dueAt && !DONE.includes(report.status) ? (
        <Text style={[styles.due, report.late && styles.late]}>
          {report.late ? t('We promised an answer by {when}. Senior staff have been told.', { when: formatDateTime(report.dueAt) }) : t('Answer promised by {when}', { when: formatDateTime(report.dueAt) })}
        </Text>
      ) : null}
      {!compact ? <ReportTimeline steps={report.timeline} /> : null}
      {!compact && report.canReopen ? <NotSolved report={report} /> : null}
    </>
  );

  const label = `${typeLabel}, ${t('Reference {number}', { number: reference })}, ${t('Status: {status}', { status: humanizeEnum(report.status) })}`;

  if (!onPress) {
    return (
      <View style={styles.card} accessibilityLabel={label} testID={testID}>
        {body}
      </View>
    );
  }

  return (
    <Pressable
      onPress={onPress}
      accessibilityRole="button"
      accessibilityLabel={label}
      accessibilityHint={t('Opens your report tracking list')}
      style={({ pressed }) => [styles.card, pressed && styles.pressed]}
      testID={testID}
    >
      {body}
    </Pressable>
  );
}

const DONE = ['RESOLVED', 'REJECTED'];

/** An answered report that is not solved can be opened again, once. */
function NotSolved({ report }) {
  const reopen = useReopenReport();
  const [message, setMessage] = useState(null);
  if (message === null) return <PrimaryButton label="It is not solved" icon="undo" mode="outlined" compact onPress={() => setMessage('')} testID="report-not-solved" />;
  return (
    <View>
      <FormField label="What is still wrong?" value={message} onChangeText={setMessage} maxLength={1000} multiline numberOfLines={2}
        error={reopen.isError ? reopen.error?.message : undefined} containerStyle={styles.reopen} testID="report-reopen-text" />
      <PrimaryButton label="Open it again" compact loading={reopen.isPending} disabled={message.trim().length < 5}
        onPress={() => reopen.mutate({ report, message: message.trim() })} testID="report-reopen-send" />
    </View>
  );
}

/** Icon + tint per report type, so the three flows are recognisable at a glance. */
export const REPORT_TYPE_META = {
  SUSPICIOUS_VEHICLE: { icon: 'shield-alert-outline', color: palette.red600, surface: palette.red100 },
  LOST_PLATE: { icon: 'card-text-outline', color: palette.amber600, surface: palette.amber100 },
  // Names the API actually returns in /reports/mine.
  SUSPICIOUS_ACTIVITY: { icon: 'shield-alert-outline', color: palette.red600, surface: palette.red100 },
  LOST_STOLEN_PLATE: { icon: 'card-text-outline', color: palette.amber600, surface: palette.amber100 },
  TRAFFIC_COMPLAINT: { icon: 'bullhorn-outline', color: palette.blue600, surface: palette.blue100 },
  DEFAULT: { icon: 'clipboard-text-outline', color: palette.blue600, surface: palette.blue100 },
};

function evidenceIcon(type) {
  switch (type) {
    case 'PHOTO':
      return 'image-outline';
    case 'VIDEO':
      return 'video-outline';
    case 'AUDIO':
      return 'microphone-outline';
    case 'DOCUMENT':
      return 'file-document-outline';
    default:
      return 'paperclip';
  }
}

const styles = StyleSheet.create({
  due: { fontSize: 13, fontWeight: '700', color: palette.slate700, marginTop: spacing.sm },
  late: { color: palette.amber700 },
  reopen: { marginTop: spacing.sm },
  card: {
    backgroundColor: palette.white,
    borderRadius: radius.md,
    padding: spacing.md,
    borderWidth: 1,
    borderColor: palette.slate200,
    marginBottom: spacing.sm,
  },
  pressed: { backgroundColor: palette.slate100 },
  head: { flexDirection: 'row', alignItems: 'center', gap: spacing.md },
  icon: {
    width: 38,
    height: 38,
    borderRadius: 19,
    alignItems: 'center',
    justifyContent: 'center',
  },
  headText: { flex: 1 },
  type: { fontSize: 15, fontWeight: '700', color: palette.slate900 },
  reference: {
    fontSize: 12,
    fontWeight: '700',
    color: palette.blue800,
    fontVariant: ['tabular-nums'],
    marginTop: 1,
  },
  metaRow: {
    flexDirection: 'row',
    alignItems: 'center',
    flexWrap: 'wrap',
    marginTop: spacing.sm,
    marginStart: 38 + spacing.md,
  },
  meta: { fontSize: 12, color: palette.slate500 },
  plateTag: {
    marginStart: spacing.sm,
    backgroundColor: palette.slate100,
    borderRadius: radius.sm,
    paddingHorizontal: spacing.sm,
    paddingVertical: 2,
  },
  plateText: { fontSize: 11, fontWeight: '800', color: palette.slate700, letterSpacing: 1 },
  description: {
    fontSize: 13,
    color: palette.slate700,
    lineHeight: 19,
    marginTop: spacing.sm,
  },
  evidenceStrip: { gap: spacing.sm, paddingTop: spacing.sm },
  evidenceTag: {
    flexDirection: 'row',
    alignItems: 'center',
    gap: 4,
    backgroundColor: palette.slate100,
    borderRadius: radius.sm,
    paddingHorizontal: spacing.sm,
    paddingVertical: 4,
  },
  evidenceText: { fontSize: 11, color: palette.slate500, fontWeight: '600' },
});
