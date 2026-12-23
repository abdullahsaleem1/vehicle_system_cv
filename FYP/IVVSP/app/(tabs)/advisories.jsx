import { useMemo, useState } from 'react';
import { Pressable, StyleSheet, View } from 'react-native';
import { useRouter } from 'expo-router';
import { Icon } from 'react-native-paper';
import { Text } from '../../i18n/Text';

import Screen from '../../components/common/Screen';
import StatusBadge from '../../components/common/StatusBadge';
import SelectField from '../../components/common/SelectField';
import { EmptyState, ErrorState, LoadingState } from '../../components/common/States';
import { useAdvisories, useIncidentSummary, useMyReports, useZoneOptions } from '../../hooks/queries';
import { CITIES, SEVERITY_META, palette, radius, spacing } from '../../constants/colors';
import { formatRelative, humanizeEnum } from '../../utils/format';
import { forwardIcon, t } from '../../i18n';

/**
 * Area safety advisories (FR-11).
 *
 * This tab used to carry a second copy of "My reports" behind a segmented
 * control, duplicating the Report tab's tracking list with a different layout.
 * Tracking now lives in exactly one place (Report → Track reports); this tab
 * links there with a single summary row so nothing is lost.
 *
 * Filters are city → zone, because "Karachi" alone is too coarse to be
 * actionable during an incident.
 */
export default function AdvisoriesScreen() {
  const router = useRouter();

  const [city, setCity] = useState(CITIES[0].code);
  const [zone, setZone] = useState(null);

  const zones = useZoneOptions(city);

  const filters = useMemo(() => ({ city, ...(zone ? { zone } : {}) }), [city, zone]);

  const advisories = useAdvisories(filters);
  const summary = useIncidentSummary(filters);
  const reports = useMyReports();

  const advisoryList = advisories.data?.advisories ?? [];
  const reportCount = reports.data?.reports?.length ?? 0;

  const refresh = () => {
    advisories.refetch();
    summary.refetch();
  };

  return (
    <Screen
      scroll
      onRefresh={refresh}
      refreshing={(advisories.isRefetching || summary.isRefetching) && advisories.isSuccess}
    >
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
          options={zones}
          placeholder="All zones"
          disabled={!zones.length}
          containerStyle={styles.filterField}
          testID="advisories-zone"
        />
      </View>

      {summary.isSuccess && summary.data ? <IncidentSummary summary={summary.data} /> : null}

      <Text style={styles.sectionTitle}>Active advisories</Text>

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
          message="Nothing is currently reported in this area. We will post alerts here when that changes."
          style={styles.state}
        />
      ) : null}

      {advisoryList.map((advisory) => (
        <AdvisoryCard key={advisory.id} advisory={advisory} />
      ))}

      <Pressable
        onPress={() => router.push({ pathname: '/(tabs)/report', params: { view: 'tracking' } })}
        accessibilityRole="button"
        accessibilityLabel={`${t('Track my reports')}. ${t('{count} filed', { count: reportCount })}`}
        style={({ pressed }) => [styles.trackLink, pressed && styles.trackLinkPressed]}
        testID="advisories-track-reports"
      >
        <Icon source="clipboard-check-outline" size={20} color={palette.blue600} />
        <View style={styles.trackLinkText}>
          <Text style={styles.trackLinkTitle}>Track my reports</Text>
          <Text style={styles.trackLinkBody}>
            {reports.isSuccess
              ? reportCount === 1 ? t('1 report filed') : t('{count} reports filed', { count: reportCount })
              : 'See the status of everything you have reported'}
          </Text>
        </View>
        <Icon source={forwardIcon('chevron')} size={22} color={palette.slate300} />
      </Pressable>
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
        <Text style={styles.summaryNumber}>{total}</Text> {total === 1 ? 'incident recorded.' : 'incidents recorded.'}
        {summary.topCategory ? ` ${t('Most frequent: {category}.', { category: humanizeEnum(summary.topCategory) })}` : ''}
      </Text>
      {level ? <StatusBadge variant="severity" status={level} size="small" /> : null}
    </View>
  );
}

function AdvisoryCard({ advisory }) {
  return (
    <View
      style={[styles.card, styles.advisoryCard, { borderStartColor: SEVERITY_META[advisory.severity]?.color ?? palette.slate300 }]}
      accessibilityRole="text"
      accessibilityLabel={`${advisory.title}. ${t('Severity {level}.', { level: humanizeEnum(advisory.severity) })} ${advisory.body ?? ''}`}>
      <View style={styles.cardHead}>
        <View style={styles.cardHeadText}>
          <Text style={styles.cardTitle}>{advisory.title}</Text>
          <Text style={styles.cardMeta}>
            {[humanizeEnum(advisory.category), formatRelative(advisory.publishedAt)].filter((part) => part && part !== '—').join(' · ')}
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

const styles = StyleSheet.create({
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

  advisoryCard: { borderStartWidth: 4 },
  sectionTitle: {
    fontSize: 16,
    fontWeight: '800',
    color: palette.slate900,
    marginBottom: spacing.sm,
  },
  trackLink: {
    flexDirection: 'row',
    alignItems: 'center',
    gap: spacing.md,
    backgroundColor: palette.blue50,
    borderRadius: radius.md,
    padding: spacing.md,
    marginTop: spacing.lg,
  },
  trackLinkPressed: { backgroundColor: palette.blue100 },
  trackLinkText: { flex: 1 },
  trackLinkTitle: { fontSize: 14, fontWeight: '800', color: palette.blue800 },
  trackLinkBody: { fontSize: 12, color: palette.slate700, marginTop: 2 },
  state: { minHeight: 200 },
});
