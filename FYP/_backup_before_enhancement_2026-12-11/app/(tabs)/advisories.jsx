import { useMemo, useState } from 'react';
import { ScrollView, StyleSheet, View } from 'react-native';
import { useRouter } from 'expo-router';
import { Icon, SegmentedButtons, Text } from 'react-native-paper';

import Screen from '../../components/common/Screen';
import StatusBadge from '../../components/common/StatusBadge';
import SelectField from '../../components/common/SelectField';
import PrimaryButton from '../../components/common/PrimaryButton';
import { EmptyState, ErrorState, LoadingState } from '../../components/common/States';
import { useAdvisories, useIncidentSummary, useMyReports } from '../../hooks/queries';
import { CITIES, ZONES_BY_CITY, palette, radius, spacing } from '../../constants/colors';
import { formatRelative, humanizeEnum } from '../../utils/format';

/**
 * Advisories and my reports (FR-11 + the tracking side of FR-12/13/15).
 *
 * Two feeds on one screen, switched by segmented control rather than split
 * across tabs. A citizen who files a report almost always wants to know what
 * is happening in their area afterwards, and making them navigate to find the
 * tracking list is how tracking gets abandoned.
 *
 * Filters are city ? zone, because "Karachi" alone is too coarse to be
 * actionable during an incident.
 */
export default function AdvisoriesScreen() {
  const router = useRouter();
  const [tab, setTab] = useState('advisories');

  const [city, setCity] = useState(CITIES[0].code);
  const [zone, setZone] = useState(null);

  const zones = useMemo(
    () =>
      (ZONES_BY_CITY[city] ?? []).map((name) => ({ value: name, label: name })),
    [city],
  );

  const filters = useMemo(
    () => ({ city, ...(zone ? { zone } : {}) }),
    [city, zone],
  );

  const advisories = useAdvisories(filters, { enabled: tab === 'advisories' });
  const summary = useIncidentSummary(filters, { enabled: tab === 'advisories' });
  const reports = useMyReports({ enabled: tab === 'reports' });

  const advisoryList = advisories.data?.advisories ?? [];
  const reportList = reports.data?.reports ?? [];

  return (
    <Screen scroll>
      <SegmentedButtons
        value={tab}
        onValueChange={setTab}
        buttons={[
          { value: 'advisories', label: 'Advisories', icon: 'bullhorn-outline' },
          { value: 'reports', label: 'My reports', icon: 'clipboard-check-outline' },
        ]}
        style={styles.segmented}
      />

      {tab === 'advisories' ? (
        <>
          <View style={styles.filters}>
            <SelectField
              label="City"
              value={city}
              onValueChange={(value) => {
                setCity(value ?? CITIES[0].code);
                setZone(null);
              }}
              options={CITIES.map((c) => ({ value: c.code, label: c.label }))}
              containerStyle={styles.filterField}
              testID="advisories-city"
            />
            <SelectField
              label="Zone"
              value={zone}
              onValueChange={setZone}
              options={[{ value: null, label: 'All zones' }, ...zones]}
              placeholder="All zones"
              disabled={!zones.length}
              containerStyle={styles.filterField}
              testID="advisories-zone"
            />
          </View>

          {summary.isSuccess && summary.data ? (
            <IncidentSummary summary={summary.data} />
          ) : null}

          {advisories.isPending ? <LoadingState label="Loading advisories…" /> : null}
          {advisories.isError ? (
            <ErrorState
              error={advisories.error}
              onRetry={advisories.refetch}
              retrying={advisories.isFetching}
              style={styles.state}
            />
          ) : null}

          {advisories.isSuccess && advisoryList.length === 0 ? (
            <EmptyState
              icon="check-circle-outline"
              title="No active advisories"
              message={`Nothing is currently reported in this area. We will post alerts here when that changes.`}
              style={styles.state}
            />
          ) : null}

          {advisoryList.map((advisory) => (
            <AdvisoryCard key={advisory.id} advisory={advisory} />
          ))}
        </>
      ) : (
        <>
          <View style={styles.reportsHead}>
            <Text style={styles.reportsTitle}>Reports you have filed</Text>
            <PrimaryButton
              label="New report"
              icon="plus"
              mode="text"
              compact
              onPress={() => router.push('/(tabs)/report')}
              testID="advisories-new-report"
            />
          </View>

          {reports.isPending ? <LoadingState label="Loading your reports…" /> : null}
          {reports.isError ? (
            <ErrorState
              error={reports.error}
              onRetry={reports.refetch}
              retrying={reports.isFetching}
              style={styles.state}
            />
          ) : null}

          {reports.isSuccess && reportList.length === 0 ? (
            <EmptyState
              icon="clipboard-text-outline"
              title="You have not filed any reports"
              message="Report a suspicious vehicle, a stolen number plate or a traffic violation and track its progress here."
              actionLabel="Open report hub"
              onAction={() => router.push('/(tabs)/report')}
              style={styles.state}
            />
          ) : null}

          {reportList.map((report) => (
            <ReportRow key={report.id ?? report.reportId} report={report} />
          ))}
        </>
      )}
    </Screen>
  );
}

function IncidentSummary({ summary }) {
  const total = summary.totalIncidents ?? 0;
  // The API supplies a 0-100 score; without it we fall back to a plain count
  // rather than inventing a severity band the server did not state.
  const level = summary.level ?? null;

  return (
    <View style={styles.summary} accessibilityRole="summary">
      <View style={styles.summaryHead}>
        <Icon
          source={level === 'HIGH' || level === 'CRITICAL' ? 'alert-circle' : 'information'}
          size={20}
          color={
            level === 'HIGH' || level === 'CRITICAL' ? palette.amber600 : palette.blue800
          }
        />
        <Text style={styles.summaryTitle}>
          {summary.zone ?? summary.city ?? 'This area'} · {summary.periodLabel ?? 'Last 30 days'}
        </Text>
      </View>
      <Text style={styles.summaryBody}>
        <Text style={styles.summaryNumber}>{total}</Text> incident{total === 1 ? '' : 's'} recorded.
        {summary.topCategory ? ` Most frequent: ${humanizeEnum(summary.topCategory)}.` : ''}
      </Text>
      {level ? <StatusBadge variant="severity" status={level} size="small" /> : null}
    </View>
  );
}

function AdvisoryCard({ advisory }) {
  return (
    <View style={styles.card} accessibilityRole="text" accessibilityLabel={`${advisory.title}. Severity ${humanizeEnum(advisory.severity)}. ${advisory.body ?? ''}`}>
      <View style={styles.cardHead}>
        <View style={styles.cardHeadText}>
          <Text style={styles.cardTitle}>{advisory.title}</Text>
          <Text style={styles.cardMeta}>
            {humanizeEnum(advisory.category)} · {formatRelative(advisory.publishedAt)}
          </Text>
        </View>
        <StatusBadge variant="severity" status={advisory.severity} size="small" />
      </View>

      {advisory.body ? <Text style={styles.cardBody}>{advisory.body}</Text> : null}

      {advisory.zone || advisory.area ? (
        <View style={styles.cardTag}>
          <Icon source="map-marker-outline" size={14} color={palette.slate500} />
          <Text style={styles.cardTagText}>{advisory.zone ?? advisory.area}</Text>
        </View>
      ) : null}
    </View>
  );
}

function ReportRow({ report }) {
  return (
    <View style={styles.card}>
      <View style={styles.cardHead}>
        <View style={styles.cardHeadText}>
          <Text style={styles.cardTitle}>{humanizeEnum(report.type)}</Text>
          <Text style={styles.cardMeta}>{formatRelative(report.createdAt)}</Text>
        </View>
        <StatusBadge variant="workflow" status={report.status} size="small" />
      </View>

      <View style={styles.referenceRow}>
        <Icon source="barcode" size={15} color={palette.slate500} />
        <Text style={styles.reference} selectable>
          {report.reportId ?? report.id}
        </Text>
      </View>

      {report.plate ? (
        <View style={styles.cardTag}>
          <Icon source="card-text-outline" size={14} color={palette.slate500} />
          <Text style={styles.cardTagText}>{report.plate}</Text>
        </View>
      ) : null}

      {report.description ? (
        <Text style={styles.cardBody} numberOfLines={3}>
          {report.description}
        </Text>
      ) : null}

      {report.reviewerNote ? (
        <View style={styles.noteBox}>
          <Text style={styles.noteLabel}>Update from IVVSP</Text>
          <Text style={styles.noteBody}>{report.reviewerNote}</Text>
        </View>
      ) : null}

      {report.evidence?.length ? (
        <ScrollView
          horizontal
          showsHorizontalScrollIndicator={false}
          contentContainerStyle={styles.evidenceStrip}
        >
          {report.evidence.map((item) => (
            <View key={item.id ?? item.url} style={styles.evidenceTag}>
              <Icon source={evidenceIcon(item.type)} size={13} color={palette.slate500} />
              <Text style={styles.evidenceText}>{humanizeEnum(item.type)}</Text>
            </View>
          ))}
        </ScrollView>
      ) : null}
    </View>
  );
}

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
  segmented: { marginBottom: spacing.lg },
  filters: { flexDirection: 'row', gap: spacing.md },
  filterField: { flex: 1 },

  summary: {
    backgroundColor: palette.white,
    borderRadius: radius.md,
    padding: spacing.md,
    borderWidth: 1,
    borderColor: palette.slate200,
    marginBottom: spacing.lg,
  },
  summaryHead: { flexDirection: 'row', alignItems: 'center', gap: spacing.sm },
  summaryTitle: { fontSize: 14, fontWeight: '700', color: palette.slate900 },
  summaryBody: { fontSize: 13, color: palette.slate500, marginTop: spacing.xs, lineHeight: 19 },
  summaryNumber: { fontSize: 15, fontWeight: '800', color: palette.slate900 },

  card: {
    backgroundColor: palette.white,
    borderRadius: radius.md,
    padding: spacing.md,
    borderWidth: 1,
    borderColor: palette.slate200,
    marginBottom: spacing.sm,
  },
  cardHead: { flexDirection: 'row', alignItems: 'flex-start', gap: spacing.sm },
  cardHeadText: { flex: 1 },
  cardTitle: { fontSize: 15, fontWeight: '700', color: palette.slate900 },
  cardMeta: { fontSize: 12, color: palette.slate500, marginTop: 2 },
  cardBody: { fontSize: 13, color: palette.slate700, lineHeight: 19, marginTop: spacing.sm },
  cardTag: {
    flexDirection: 'row',
    alignItems: 'center',
    gap: 4,
    alignSelf: 'flex-start',
    backgroundColor: palette.slate100,
    borderRadius: radius.sm,
    paddingHorizontal: spacing.sm,
    paddingVertical: 3,
    marginTop: spacing.sm,
  },
  cardTagText: { fontSize: 11, color: palette.slate500, fontWeight: '600' },

  referenceRow: { flexDirection: 'row', alignItems: 'center', gap: 6, marginTop: spacing.sm },
  reference: {
    fontSize: 13,
    fontWeight: '700',
    color: palette.blue800,
    fontVariant: ['tabular-nums'],
  },
  noteBox: {
    backgroundColor: palette.blue50,
    borderRadius: radius.sm,
    padding: spacing.sm,
    marginTop: spacing.sm,
  },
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

  reportsHead: {
    flexDirection: 'row',
    alignItems: 'center',
    justifyContent: 'space-between',
    marginBottom: spacing.xs,
  },
  reportsTitle: { fontSize: 16, fontWeight: '800', color: palette.slate900 },
  state: { minHeight: 200 },
});
