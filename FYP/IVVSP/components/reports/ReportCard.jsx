import { Pressable, ScrollView, StyleSheet, View } from 'react-native';
import { Icon, Text } from 'react-native-paper';

import StatusBadge from '../common/StatusBadge';
import { palette, radius, spacing } from '../../constants/colors';
import { formatRelative, humanizeEnum } from '../../utils/format';

/**
 * One filed report / complaint (FR-12, FR-13, FR-15 tracking).
 *
 * Previously Home, the Report hub and the Advisories tab each rendered their
 * own version of this row with different fields and spacing. A citizen saw the
 * same report three different ways. This is now the single implementation:
 *
 *   compact  — Home "recent reports": type, reference, age, status
 *   full     — Tracking list: adds plate, description, IVVSP reviewer note,
 *              evidence chips and the "updated" timestamp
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
        <Text style={styles.meta}>Filed {formatRelative(report.createdAt)}</Text>
        {!compact && report.updatedAt && report.updatedAt !== report.createdAt ? (
          <Text style={styles.meta}> · Updated {formatRelative(report.updatedAt)}</Text>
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

      {!compact && report.reviewerNote ? (
        <View style={styles.noteBox}>
          <Icon source="message-reply-text-outline" size={15} color={palette.blue800} />
          <View style={styles.noteText}>
            <Text style={styles.noteLabel}>Update from IVVSP</Text>
            <Text style={styles.noteBody}>{report.reviewerNote}</Text>
          </View>
        </View>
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
    </>
  );

  const label = `${typeLabel}, reference ${reference}, status ${humanizeEnum(report.status)}`;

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
      accessibilityHint="Opens your report tracking list"
      style={({ pressed }) => [styles.card, pressed && styles.pressed]}
      testID={testID}
    >
      {body}
    </Pressable>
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
    marginLeft: 38 + spacing.md,
  },
  meta: { fontSize: 12, color: palette.slate500 },
  plateTag: {
    marginLeft: spacing.sm,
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
  noteBox: {
    flexDirection: 'row',
    gap: spacing.sm,
    backgroundColor: palette.blue50,
    borderRadius: radius.sm,
    padding: spacing.sm,
    marginTop: spacing.sm,
  },
  noteText: { flex: 1 },
  noteLabel: { fontSize: 11, fontWeight: '700', color: palette.blue800 },
  noteBody: { fontSize: 13, color: palette.slate700, marginTop: 2, lineHeight: 18 },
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
