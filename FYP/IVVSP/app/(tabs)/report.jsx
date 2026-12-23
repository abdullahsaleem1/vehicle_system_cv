import { useEffect, useState } from 'react';
import { Pressable, StyleSheet, View } from 'react-native';
import { useLocalSearchParams, useRouter } from 'expo-router';
import { Icon, SegmentedButtons } from 'react-native-paper';
import { Text } from '../../i18n/Text';

import Segments from '../../components/common/Segments';
import Screen from '../../components/common/Screen';
import EmergencyCallout from '../../components/common/EmergencyCallout';
import ReportCard from '../../components/reports/ReportCard';
import { EmptyState, ErrorState, LoadingState } from '../../components/common/States';
import { useMyReports } from '../../hooks/queries';
import { palette, radius, spacing } from '../../constants/colors';
import { forwardIcon, t } from '../../i18n';

/**
 * Report hub (FR-12, FR-13, FR-15).
 *
 * Three submission paths that look similar but are handled completely
 * differently by IVVSP, so they are separated up front rather than buried in
 * one form with a "report type" dropdown:
 *
 *   Suspicious vehicle  — a sighting report; evidence + location matter most
 *   Lost / stolen plate — triggers a watchlist entry; ownership proof matters
 *   Traffic complaint   — description or voice note is the evidence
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
    body: 'Your plate has been removed or the whole vehicle taken. We add it to the IVVSP watchlist once staff confirm your document.',
    cta: 'Report a lost plate',
    requirement: 'Plate and proof of ownership',
  },
  {
    key: 'complaint',
    route: '/(modal)/new-complaint',
    icon: 'bullhorn',
    tone: 'blue',
    title: 'Traffic complaint',
    body: 'Reckless driving, illegal parking, a signal violation or a road hazard. It goes to the staff of your zone and is not published.',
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
  // `?view=tracking` lets Home, the confirmation screen and "See all" land
  // directly on the tracking list instead of the "Make a report" segment.
  const { view } = useLocalSearchParams();
  const [tab, setTab] = useState(view === 'tracking' ? 'tracking' : 'new');

  // Tabs stay mounted, so a later navigation with `view` must still switch.
  useEffect(() => {
    if (view === 'tracking' || view === 'new') setTab(view);
  }, [view]);

  const reports = useMyReports({ enabled: tab === 'tracking' });
  const list = reports.data?.reports ?? [];

  return (
    <Screen
      scroll
      statusBarStyle="light"
      onRefresh={tab === 'tracking' ? reports.refetch : undefined}
      refreshing={reports.isRefetching && reports.isSuccess}
    >
      <Segments
        value={tab}
        onValueChange={setTab}
        buttons={[
          { value: 'new', label: t('Make a report'), icon: 'plus-circle-outline' },
          { value: 'tracking', label: t('Track reports'), icon: 'clipboard-check-outline' },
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

          <EmergencyCallout style={styles.emergency} />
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

          {reports.isSuccess && list.length > 0 ? (
            <Text style={styles.trackingCount}>
              {list.length === 1 ? t('1 report') : t('{count} reports', { count: list.length })}
            </Text>
          ) : null}

          {list.map((report) => (
            <ReportCard key={report.id ?? report.reportId} report={report} />
          ))}
        </>
      )}
    </Screen>
  );
}

function FlowCard({ flow, onPress, testID }) {
  const tone = TONES[flow.tone];

  // The whole card is the tap target. Previously only the small button inside
  // it responded, so tapping the title or icon (what most people try first)
  // did nothing.
  return (
    <Pressable
      onPress={onPress}
      accessibilityRole="button"
      accessibilityLabel={`${t(flow.title)}. ${t(flow.body)} ${t('You need: {things}', { things: t(flow.requirement) })}`}
      style={({ pressed }) => [
        styles.card,
        { borderStartColor: tone.color },
        pressed && styles.cardPressed,
      ]}
      testID={testID}
    >
      <View style={styles.cardHead}>
        <View style={[styles.cardIcon, { backgroundColor: tone.surface }]}>
          <Icon source={flow.icon} size={22} color={tone.color} />
        </View>
        <View style={styles.cardHeadText}>
          <Text style={styles.cardTitle}>{flow.title}</Text>
          <View style={styles.requirement}>
            <Icon source="check-circle-outline" size={13} color={palette.slate500} />
            <Text style={styles.requirementText}>{t('You need: {things}', { things: t(flow.requirement) })}</Text>
          </View>
        </View>
        <Icon source={forwardIcon('chevron')} size={24} color={palette.slate300} />
      </View>

      <Text style={styles.cardBody}>{flow.body}</Text>

      <View style={styles.cardCta}>
        <Text style={[styles.cardCtaText, { color: tone.color }]}>{flow.cta}</Text>
        <Icon source={forwardIcon('arrow')} size={16} color={tone.color} />
      </View>
    </Pressable>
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
    borderStartWidth: 4,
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
  cardPressed: { backgroundColor: palette.slate50 },
  cardCta: { flexDirection: 'row', alignItems: 'center', gap: 4, marginTop: spacing.md },
  cardCtaText: { fontSize: 14, fontWeight: '800' },

  emergency: { marginTop: spacing.sm },

  trackingCount: { fontSize: 12, color: palette.slate500, marginBottom: spacing.sm },
  state: { minHeight: 220 },
});
