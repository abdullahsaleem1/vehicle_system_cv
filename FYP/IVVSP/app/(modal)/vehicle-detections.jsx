import { useMemo, useState } from 'react';
import { Image, Pressable, StyleSheet, View } from 'react-native';
import { useLocalSearchParams } from 'expo-router';
import { Icon, SegmentedButtons } from 'react-native-paper';
import { Text } from '../../i18n/Text';

import Segments from '../../components/common/Segments';
import Screen from '../../components/common/Screen';
import PrimaryButton from '../../components/common/PrimaryButton';
import { EmptyState, ErrorState, LoadingState } from '../../components/common/States';
import { useVehicleDetections } from '../../hooks/queries';
import { assetUrl } from '../../constants/config';
import { palette, radius, spacing } from '../../constants/colors';
import { formatDateTime, formatRelative, humanizeEnum } from '../../utils/format';
import { t } from '../../i18n';

/**
 * ANPR detection history for one monitored vehicle (FR-14).
 *
 * A sighting is only ever shown to the citizen who registered the plate, and
 * only with the camera's public identifier — the footage itself is not
 * distributed through this app, so the row is evidence of a sighting, not a
 * picture a member of the public can play back.
 *
 * Two views are offered. `Alerts` is the default because a citizen opening
 * this screen after a push notification wants the flagged events, not the full
 * log of routine gate crossings.
 */

/** Matches the API's own default so a first page is never silently truncated. */
const PAGE_SIZE = 25;
export default function VehicleDetectionsScreen() {
  const { vehicleId, plate, added } = useLocalSearchParams();

  const [filter, setFilter] = useState('alerts');

  const detections = useVehicleDetections(
    { vehicleId: vehicleId?.toString(), plate: plate?.toString(), limit: PAGE_SIZE },
    { enabled: Boolean(vehicleId || plate) },
  );

  // Pages accumulate, so flatten once rather than reading `pages[n]` anywhere.
  const pages = detections.data?.pages;
  const all = useMemo(() => (pages ?? []).flatMap((page) => page?.detections ?? []), [pages]);
  const total = pages?.[0]?.total ?? all.length;
  const pendingVerification = Boolean(pages?.[0]?.pendingVerification);

  const visible = useMemo(() => {
    if (filter === 'all') return all;
    if (filter === 'alerts') return all.filter((item) => item.isAlert || item.alertType);
    return all.filter((item) => item.camera?.zone || item.zone);
  }, [all, filter]);

  return (
    <Screen
      scroll
      onRefresh={detections.refetch}
      refreshing={detections.isRefetching && !detections.isFetchingNextPage}
    >
      <View style={styles.plateBand}>
        <View>
          <Text style={styles.plateLabel}>Detections for</Text>
          <Text style={styles.plate}>
            {plate?.toString().toUpperCase() ?? 'this vehicle'}
          </Text>
        </View>
        <View style={styles.totalTag}>
          <Text style={styles.totalValue}>{total}</Text>
          <Text style={styles.totalLabel}>total</Text>
        </View>
      </View>

      {pendingVerification ? (
        <View style={[styles.addedBanner, styles.pendingBanner]} accessibilityRole="alert">
          <Icon source="clock-outline" size={18} color={palette.amber600} />
          <Text style={[styles.addedText, styles.pendingText]}>
            Waiting for verification. An officer is checking your registration document; sightings appear here once it is approved.
          </Text>
        </View>
      ) : added ? (
        <View style={styles.addedBanner} accessibilityRole="alert">
          <Icon source="check-circle" size={18} color={palette.green600} />
          <Text style={styles.addedText}>
            Monitoring is active. We will notify you when this plate is spotted.
          </Text>
        </View>
      ) : null}

      <Segments
        value={filter}
        onValueChange={setFilter}
        style={styles.segmented}
        buttons={[
          { value: 'alerts', label: t('Alerts'), icon: 'bell-alert-outline' },
          { value: 'all', label: t('All sightings'), icon: 'format-list-bulleted' },
          { value: 'zones', label: t('By zone'), icon: 'map-marker-multiple-outline' },
        ]}
      />

      {detections.isPending ? <LoadingState label="Loading detections…" /> : null}

      {detections.isError ? (
        <ErrorState
          error={detections.error}
          onRetry={detections.refetch}
          retrying={detections.isFetching}
          style={styles.state}
        />
      ) : null}

      {detections.isSuccess && visible.length === 0 ? (
        <EmptyState
          icon={filter === 'alerts' ? 'shield-check-outline' : 'map-marker-off-outline'}
          title={filter === 'alerts' ? 'No alerts' : 'No sightings yet'}
          message={
            filter === 'alerts'
              ? 'Nothing flagged on this plate. Routine sightings are under “All sightings”.'
              : 'Once an IVVSP camera reads this plate, the sighting will appear here.'
          }
          actionLabel={filter === 'alerts' ? 'Show all sightings' : undefined}
          onAction={filter === 'alerts' ? () => setFilter('all') : undefined}
          style={styles.state}
        />
      ) : null}

      {filter === 'zones' ? (
        <ZoneBreakdown detections={all} />
      ) : (
        visible.map((item, index) => (
          <DetectionRow key={item.id ?? `${item.detectedAt}-${index}`} detection={item} />
        ))
      )}

      {detections.isSuccess && detections.hasNextPage ? (
        <PrimaryButton
          label="Load older detections"
          icon="chevron-double-down"
          mode="outlined"
          onPress={detections.fetchNextPage}
          loading={detections.isFetchingNextPage}
          disabled={detections.isFetchingNextPage}
          style={styles.more}
          testID="detections-more"
        />
      ) : null}

      <Text style={styles.legal}>
        Detections show where and when a camera read this plate, not who was
        driving. Data older than 90 days is removed automatically.
      </Text>
    </Screen>
  );
}

/**
 * Aggregated per-zone view. Grouping client-side keeps this screen usable even
 * though the API returns a flat, date-ordered page.
 */
function ZoneBreakdown({ detections }) {
  const byZone = detections.reduce((accumulator, item) => {
    const zone = item.camera?.zone ?? item.zone ?? 'Unassigned';
    const entry = accumulator.get(zone) ?? { zone, count: 0, alerts: 0, last: null };
    entry.count += 1;
    if (item.isAlert || item.alertType) entry.alerts += 1;
    if (!entry.last) entry.last = item.detectedAt ?? item.capturedAt ?? null;
    accumulator.set(zone, entry);
    return accumulator;
  }, new Map());

  if (byZone.size === 0) return null;

  const max = Math.max(...[...byZone.values()].map((entry) => entry.count));

  return (
    <View>
      <Text style={styles.groupTitle}>Sightings by zone</Text>
      {[...byZone.values()]
        .sort((a, b) => b.count - a.count)
        .map((entry) => (
          <View key={entry.zone} style={styles.zoneRow}>
            <View style={styles.zoneHead}>
              <Icon source="map-marker-outline" size={14} color={palette.slate500} />
              <Text style={styles.zoneName}>{entry.zone}</Text>
              {entry.alerts > 0 ? (
                <Text style={styles.zoneAlerts}>{t('{count} flagged', { count: entry.alerts })}</Text>
              ) : null}
              <Text style={styles.zoneCount}>{entry.count}</Text>
            </View>
            {/* Width is proportional to the busiest zone, which is the only
                chart this screen needs — an axis would be noise here. */}
            <View style={styles.barTrack}>
              <View
                style={[
                  styles.bar,
                  {
                    width: `${Math.round((entry.count / max) * 100)}%`,
                    backgroundColor: entry.alerts > 0 ? palette.amber600 : palette.blue600,
                  },
                ]}
              />
            </View>
            <Text style={styles.zoneLast}>{t('Most recent {when}', { when: formatRelative(entry.last) })}</Text>
          </View>
        ))}
    </View>
  );
}

function DetectionRow({ detection }) {
  const [expanded, setExpanded] = useState(false);
  const isAlert = Boolean(detection.isAlert || detection.alertType);
  const snapshotUrl = detection.snapshotUrl ?? detection.imageUrl ?? null;
  const capturedAt = detection.detectedAt ?? detection.capturedAt ?? null;

  return (
    <Pressable
      onPress={() => setExpanded((current) => !current)}
      style={[styles.row, isAlert && styles.rowAlert]}
      accessibilityRole="button"
      accessibilityState={{ expanded }}
      accessibilityLabel={[t(isAlert ? 'Flagged sighting' : 'Sighting'), detection.camera?.name ?? detection.cameraName ?? t('IVVSP camera'),
        formatDateTime(capturedAt)].join(', ')}
      testID={`detection-${detection.id ?? capturedAt}`}
    >
      <View style={[styles.rowIcon, { backgroundColor: isAlert ? palette.amber100 : palette.blue50 }]}>
        <Icon
          source={isAlert ? 'alert' : 'map-marker'}
          size={16}
          color={isAlert ? palette.amber600 : palette.blue800}
        />
      </View>

      <View style={styles.rowBody}>
        <View style={styles.rowHead}>
          <Text style={styles.rowTitle} numberOfLines={1}>
            {detection.camera?.name ?? detection.cameraName ?? 'IVVSP camera'}
          </Text>
          {isAlert ? (
            <View style={styles.alertTag}>
              <Text style={styles.alertTagText}>
                {humanizeEnum(detection.alertType ?? 'FLAGGED')}
              </Text>
            </View>
          ) : null}
        </View>

        <Text style={styles.rowMeta}>
          {formatDateTime(capturedAt)}
          {detection.camera?.zone || detection.zone
            ? ` · ${detection.camera?.zone ?? detection.zone}`
            : ''}
        </Text>

        {detection.confidence != null ? (
          <Text style={styles.rowConfidence}>
            {t('Match confidence {percent}%', { percent: Math.round(detection.confidence) })}
          </Text>
        ) : null}

        {expanded ? (
          <View style={styles.expanded}>
            {snapshotUrl ? (
              <Image
                source={{ uri: assetUrl(snapshotUrl) }}
                style={styles.snapshot}
                resizeMode="cover"
                accessibilityLabel={t('Camera snapshot from {camera}', { camera: detection.camera?.name ?? t('the camera') })}
              />
            ) : (
              <Text style={styles.expandedNote}>
                No snapshot is available for this sighting. Footage must be
                requested from IVVSP.
              </Text>
            )}

            {detection.address ? (
              <Text style={styles.expandedNote}>{detection.address}</Text>
            ) : null}

            {detection.speed != null ? (
              <Text style={styles.expandedNote}>
                {t('Recorded speed {speed} km/h', { speed: detection.speed })}
              </Text>
            ) : null}

            <Text style={styles.expandedNote}>
              {t('Reference {number}', { number: detection.reference ?? detection.id ?? '—' })}
            </Text>
          </View>
        ) : null}
      </View>

      <Icon
        source={expanded ? 'chevron-up' : 'chevron-down'}
        size={20}
        color={palette.slate500}
      />
    </Pressable>
  );
}

const styles = StyleSheet.create({
  plateBand: {
    flexDirection: 'row',
    alignItems: 'center',
    justifyContent: 'space-between',
    backgroundColor: palette.blue600,
    borderRadius: radius.md,
    padding: spacing.md,
    marginBottom: spacing.lg,
  },
  plateLabel: { color: 'rgba(255,255,255,0.75)', fontSize: 11, letterSpacing: 0.4 },
  plate: { color: palette.white, fontSize: 22, fontWeight: '800', letterSpacing: 2.5 },
  totalTag: { alignItems: 'flex-end' },
  totalValue: { color: palette.white, fontSize: 20, fontWeight: '800' },
  totalLabel: {
    color: 'rgba(255,255,255,0.75)',
    fontSize: 10,
    textTransform: 'uppercase',
    letterSpacing: 0.5,
  },

  addedBanner: {
    flexDirection: 'row',
    alignItems: 'center',
    gap: spacing.sm,
    backgroundColor: palette.green100,
    borderRadius: radius.md,
    padding: spacing.md,
    marginBottom: spacing.md,
  },
  addedText: { flex: 1, fontSize: 13, color: palette.green600, lineHeight: 18, fontWeight: '600' },
  pendingBanner: { backgroundColor: palette.amber100, borderColor: palette.amber600 },
  pendingText: { color: palette.amber600 },

  segmented: { marginBottom: spacing.lg },

  row: {
    flexDirection: 'row',
    alignItems: 'flex-start',
    gap: spacing.md,
    backgroundColor: palette.white,
    borderRadius: radius.md,
    borderWidth: 1,
    borderColor: palette.slate200,
    padding: spacing.md,
    marginBottom: spacing.sm,
  },
  rowAlert: { borderColor: palette.amber600, borderWidth: 1.5 },
  rowIcon: {
    width: 32,
    height: 32,
    borderRadius: 16,
    alignItems: 'center',
    justifyContent: 'center',
  },
  rowBody: { flex: 1 },
  rowHead: { flexDirection: 'row', alignItems: 'center', gap: spacing.sm },
  rowTitle: { flex: 1, fontSize: 14, fontWeight: '700', color: palette.slate900 },
  alertTag: {
    backgroundColor: palette.amber100,
    borderRadius: radius.pill,
    paddingHorizontal: spacing.sm,
    paddingVertical: 2,
  },
  alertTagText: {
    fontSize: 10,
    fontWeight: '800',
    color: palette.amber600,
    textTransform: 'uppercase',
    letterSpacing: 0.4,
  },
  rowMeta: { fontSize: 12, color: palette.slate500, marginTop: 2 },
  rowConfidence: { fontSize: 11, color: palette.slate500, marginTop: 2 },

  expanded: { marginTop: spacing.sm, gap: spacing.xs },
  snapshot: {
    width: '100%',
    height: 170,
    borderRadius: radius.sm,
    backgroundColor: palette.slate100,
  },
  expandedNote: { fontSize: 12, color: palette.slate700, lineHeight: 17 },

  groupTitle: {
    fontSize: 14,
    fontWeight: '800',
    color: palette.slate900,
    marginBottom: spacing.md,
  },
  zoneRow: { marginBottom: spacing.md },
  zoneHead: { flexDirection: 'row', alignItems: 'center', gap: 4 },
  zoneName: { flex: 1, fontSize: 13, fontWeight: '700', color: palette.slate900 },
  zoneAlerts: { fontSize: 11, color: palette.amber600, fontWeight: '700' },
  zoneCount: { fontSize: 13, fontWeight: '800', color: palette.slate900, minWidth: 26, textAlign: 'center' },
  barTrack: {
    height: 8,
    borderRadius: 4,
    backgroundColor: palette.slate100,
    marginTop: 6,
    overflow: 'hidden',
  },
  bar: { height: 8, borderRadius: 4 },
  zoneLast: { fontSize: 11, color: palette.slate500, marginTop: 4 },

  more: { marginTop: spacing.sm },
  state: { minHeight: 220 },

  legal: {
    fontSize: 11,
    color: palette.slate500,
    lineHeight: 16,
    textAlign: 'center',
    marginTop: spacing.lg,
  },
});