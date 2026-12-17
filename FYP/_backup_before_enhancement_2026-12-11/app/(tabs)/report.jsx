import { useState } from 'react';
import { StyleSheet, View } from 'react-native';
import { useRouter } from 'expo-router';
import { Icon, SegmentedButtons, Text } from 'react-native-paper';

import Screen from '../../components/common/Screen';
import PrimaryButton from '../../components/common/PrimaryButton';
import StatusBadge from '../../components/common/StatusBadge';
import { EmptyState, ErrorState, LoadingState } from '../../components/common/States';
import { useMyReports } from '../../hooks/queries';
import { formatRelative, humanizeEnum } from '../../utils/format';
import { palette, radius, spacing } from '../../constants/colors';

/**
 * Report hub (FR-12, FR-13, FR-15).
 *
 * Three submission paths that look similar but are handled completely
 * differently by IVVSP, so they are separated up front rather than buried in
 * one form with a "report type" dropdown:
 *
 *   Suspicious vehicle  — a sighting report; evidence + location matter most
 *   Lost / stolen plate — triggers a watchlist entry; ownership proof matters
 *   Traffic complaint   — public log; description or voice note is the evidence
 *
 * A citizen who picks the wrong one loses time, so each card states what it
 * is for and what happens next.
 */
const FLOWS = [
  {
    key: 'suspicious',
    route: '/(modal)/suspicious-report',
    icon: 'shield-alert',
    tone: 'red',
    title: 'Suspicious vehicle',
    body: 'You have seen a vehicle you believe is stolen or is being used in a crime. We log your sighting and alert the nearest patrol.',
    cta: 'Report a sighting',
    requirement: 'Plate and where you saw it',
  },
  {
    key: 'lost',
    route: '/(modal)/lost-plate',
    icon: 'card-text',
    tone: 'amber',
    title: 'Lost or stolen number plate',
    body: 'Your plate has been removed or the whole vehicle taken. We place it on the national watchlist immediately.',
    cta: 'Report a lost plate',
    requirement: 'Plate and proof of ownership',
  },
  {
    key: 'complaint',
    route: '/(modal)/new-complaint',
    icon: 'bullhorn',
    tone: 'blue',
    title: 'Traffic complaint',
    body: 'Reckless driving, illegal parking, a signal violation or a road hazard. Logged publicly and forwarded to the traffic police.',
    cta: 'File a complaint',
    requirement: 'What happened, and where',
  },
];

const TONES = {
  red: { surface: palette.red100, color: palette.red600 },
  amber: { surface: palette.amber100, color: palette.amber600 },
  blue: { surface: palette.blue100, color: palette.blue800 },
};

export default function ReportHubScreen() {
  const router = useRouter();
  const [tab, setTab] = useState('new');

  const reports = useMyReports({ enabled: tab === 'tracking' });
  const list = reports.data?.reports ?? [];

  return (
    <Screen
      scroll
      statusBarStyle="light"
      onRefresh={tab === 'tracking' ? reports.refetch : undefined}
      refreshing={reports.isRefetching && reports.isSuccess}
    >
      <SegmentedButtons
        value={tab}
        onValueChange={setTab}
        buttons={[
          { value: 'new', label: 'Make a report', icon: 'plus-circle-outline' },
          { value: 'tracking', label: 'Track reports', icon: 'clipboard-check-outline' },
        ]}
        style={styles.segmented}
      />

      {tab === 'new' ? (
        <>
          <Text style={styles.lead}>
            Choose the report that matches your situation. Each one goes to a
            different team and takes a different amount of time to action.
          </Text>

          {FLOWS.map((flow) => (
            <FlowCard
              key={flow.key}
              flow={flow}
              onPress={() => router.push(flow.route)}
              testID={`report-hub-${flow.key}`}
            />
          ))}

          <View style={styles.emergencyNote} accessibilityRole="alert">
            <Icon source="phone-alert" size={20} color={palette.red600} />
            <View style={styles.emergencyText}>
              <Text style={styles.emergencyTitle}>Is anyone in immediate danger?</Text>
              <Text style={styles.emergencyBody}>
                Do not use this app. Dial 15 for police or 1122 for an
                ambulance right now, and report afterwards if you can.
              </Text>
            </View>
          </View>
        </>
      ) : (
        <>
          {reports.isPending ? <LoadingState label="Loading your reports…" /> : null}
          {reports.isError ? (
            <ErrorState
              error={reports.error}
              onRetry={reports.refetch}
              retrying={reports.isFetching}
              style={styles.state}
            />
          ) : null}

          {reports.isSuccess && list.length === 0 ? (
            <EmptyState
              icon="clipboard-text-outline"
              title="Nothing filed yet"
              message="Reports you submit will appear here with a reference number and a live status."
              actionLabel="Make a report"
              onAction={() => setTab('new')}
              style={styles.state}
            />
          ) : null}

          {list.map((report) => (
            <TrackingRow key={report.id ?? report.reportId} report={report} />
          ))}
        </>
      )}
    </Screen>
  );
}

function FlowCard({ flow, onPress, testID }) {
  const tone = TONES[flow.tone];

  return (
    <View
      style={[styles.card, { borderLeftColor: tone.color }]}
      accessibilityRole="text"
      accessibilityLabel={`${flow.title}. ${flow.body} Needs: ${flow.requirement}.`}
    >
      <View style={styles.cardHead}>
        <View style={[styles.cardIcon, { backgroundColor: tone.surface }]}>
          <Icon source={flow.icon} size={22} color={tone.color} />
        </View>
        <View style={styles.cardHeadText}>
          <Text style={styles.cardTitle}>{flow.title}</Text>
          <View style={styles.requirement}>
            <Icon source="check-circle-outline" size={13} color={palette.slate500} />
            <Text style={styles.requirementText}>{flow.requirement}</Text>
          </View>
        </View>
      </View>

      <Text style={styles.cardBody}>{flow.body}</Text>

      <PrimaryButton
        label={flow.cta}
        icon="arrow-right"
        mode="outlined"
        compact
        onPress={onPress}
        style={styles.cardAction}
        testID={testID}
      />
    </View>
  );
}

function TrackingRow({ report }) {
  return (
    <View style={styles.trackRow} accessibilityRole="text" accessibilityLabel={`${humanizeEnum(report.type)}, ${report.reportId ?? report.id}, status ${report.status}`}>
      <View style={styles.trackHead}>
        <Text style={styles.trackType}>{humanizeEnum(report.type)}</Text>
        <StatusBadge variant="workflow" status={report.status} size="small" />
      </View>

      <Text style={styles.trackRef} selectable>
        {report.reportId ?? report.id}
      </Text>

      {report.plate ? <Text style={styles.trackMeta}>Plate {report.plate}</Text> : null}
      <Text style={styles.trackMeta}>Filed {formatRelative(report.createdAt)}</Text>

      {report.updatedAt && report.updatedAt !== report.createdAt ? (
        <Text style={styles.trackMeta}>Updated {formatRelative(report.updatedAt)}</Text>
      ) : null}
    </View>
  );
}

const styles = StyleSheet.create({
  segmented: { marginBottom: spacing.lg },
  lead: {
    fontSize: 13,
    color: palette.slate500,
    lineHeight: 19,
    marginBottom: spacing.lg,
  },

  card: {
    backgroundColor: palette.white,
    borderRadius: radius.md,
    borderLeftWidth: 4,
    padding: spacing.md,
    marginBottom: spacing.md,
    borderWidth: 1,
    borderColor: palette.slate200,
  },
  cardHead: { flexDirection: 'row', gap: spacing.md, alignItems: 'center' },
  cardIcon: {
    width: 44,
    height: 44,
    borderRadius: 22,
    alignItems: 'center',
    justifyContent: 'center',
  },
  cardHeadText: { flex: 1 },
  cardTitle: { fontSize: 16, fontWeight: '800', color: palette.slate900 },
  requirement: { flexDirection: 'row', alignItems: 'center', gap: 4, marginTop: 2 },
  requirementText: { fontSize: 11, color: palette.slate500, fontWeight: '600' },
  cardBody: {
    fontSize: 13,
    color: palette.slate700,
    lineHeight: 19,
    marginTop: spacing.sm,
  },
  cardAction: { marginTop: spacing.md },

  emergencyNote: {
    flexDirection: 'row',
    gap: spacing.md,
    backgroundColor: palette.red100,
    borderRadius: radius.md,
    padding: spacing.md,
    marginTop: spacing.sm,
  },
  emergencyText: { flex: 1 },
  emergencyTitle: { fontSize: 13, fontWeight: '800', color: palette.red600 },
  emergencyBody: {
    fontSize: 12,
    color: palette.slate700,
    lineHeight: 17,
    marginTop: 2,
  },

  trackRow: {
    backgroundColor: palette.white,
    borderRadius: radius.md,
    padding: spacing.md,
    borderWidth: 1,
    borderColor: palette.slate200,
    marginBottom: spacing.sm,
  },
  trackHead: {
    flexDirection: 'row',
    alignItems: 'center',
    justifyContent: 'space-between',
    gap: spacing.sm,
  },
  trackType: { fontSize: 15, fontWeight: '700', color: palette.slate900, flex: 1 },
  trackRef: {
    fontSize: 13,
    fontWeight: '700',
    color: palette.blue800,
    fontVariant: ['tabular-nums'],
    marginTop: spacing.xs,
  },
  trackMeta: { fontSize: 12, color: palette.slate500, marginTop: 2 },

  state: { minHeight: 220 },
});
