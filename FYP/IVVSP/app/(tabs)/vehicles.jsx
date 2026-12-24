import { StyleSheet, View } from 'react-native';
import { useRouter } from 'expo-router';
import { Icon } from 'react-native-paper';
import { Text } from '../../i18n/Text';

import Screen from '../../components/common/Screen';
import PrimaryButton from '../../components/common/PrimaryButton';
import ProtectionPanel from '../../components/vehicles/ProtectionPanel';
import { EmptyState, ErrorState, LoadingState } from '../../components/common/States';
import { useMyVehicles } from '../../hooks/queries';
import { formatRelative } from '../../utils/format';
import { palette, radius, spacing } from '../../constants/colors';
import { t } from '../../i18n';

/**
 * My vehicles (FR-14).
 *
 * Registering a vehicle here switches on ANPR monitoring for its plate, which
 * means the citizen will see detections wherever IVVSP cameras are deployed.
 * That is a privacy-relevant act, so the screen states it plainly rather than
 * burying it under a "by continuing you agree" line.
 */
export default function VehiclesScreen() {
  const router = useRouter();
  const vehicles = useMyVehicles();

  const list = vehicles.data?.vehicles ?? [];

  return (
    <Screen
      scroll
      onRefresh={vehicles.refetch}
      refreshing={vehicles.isRefetching && vehicles.isSuccess}
    >
      <View style={styles.head}>
        <View style={styles.headText}>
          <Text style={styles.title}>Monitored vehicles</Text>
          <Text style={styles.subtitle}>
            Vehicles on this list are matched automatically against IVVSP camera
            sightings.
          </Text>
        </View>
        <PrimaryButton
          label="Add"
          icon="plus"
          onPress={() => router.push('/(modal)/add-vehicle')}
          compact
          testID="vehicles-add"
        />
      </View>

      {vehicles.isPending ? <LoadingState label="Loading your vehicles…" /> : null}
      {vehicles.isError ? (
        <ErrorState
          error={vehicles.error}
          onRetry={vehicles.refetch}
          retrying={vehicles.isFetching}
          style={styles.state}
        />
      ) : null}

      {vehicles.isSuccess && list.length === 0 ? (
        <EmptyState
          icon="garage-variant"
          title="No vehicles registered"
          message="Add a vehicle to receive an alert whenever its plate is spotted by an IVVSP camera, and to lock it against theft."
          actionLabel="Add a vehicle"
          onAction={() => router.push('/(modal)/add-vehicle')}
          style={styles.state}
        />
      ) : null}

      {list.map((vehicle) => (
        <VehicleCard
          key={vehicle.id}
          vehicle={vehicle}
          onDetections={() =>
            router.push({
              pathname: '/(modal)/vehicle-detections',
              params: { vehicleId: vehicle.id, plate: vehicle.plate },
            })
          }
          onCheck={() =>
            router.push({ pathname: '/(tabs)/check-vehicle', params: { plate: vehicle.plate } })
          }
        />
      ))}

      {list.length > 0 ? <PrivacyNote /> : null}
    </Screen>
  );
}

function VehicleCard({ vehicle, onDetections, onCheck }) {
  const alertCount = vehicle.alertCount ?? 0;

  return (
    <View style={styles.card} accessibilityRole="text" accessibilityLabel={`${vehicle.plate}, ${vehicle.make ?? ''} ${vehicle.model ?? ''}. ${t('{count} alerts.', { count: alertCount })}`}>
      <View style={styles.plateBand}>
        <Text style={styles.plate}>{vehicle.plate}</Text>
        {vehicle.isPrimary ? (
          <View style={styles.primaryTag}>
            <Icon source="star" size={11} color={palette.blue800} />
            <Text style={styles.primaryText}>Primary</Text>
          </View>
        ) : null}
      </View>

      <View style={styles.cardBody}>
        <Text style={styles.vehicleName}>
          {[vehicle.make, vehicle.model].filter(Boolean).join(' ') || 'Vehicle'}
          {vehicle.color ? ` · ${t(vehicle.color)}` : ''}
        </Text>
        <Text style={styles.vehicleMeta}>
          {vehicle.yearOfManufacture ? t('Year {year}', { year: vehicle.yearOfManufacture }) : t('Details not recorded')}
          {vehicle.lastDetectedAt
            ? ` · ${t('Last seen {when}', { when: formatRelative(vehicle.lastDetectedAt) })}`
            : ` · ${t('No sightings yet')}`}
        </Text>

        <View style={styles.statRow}>
          <Stat
            icon="map-marker-multiple-outline"
            value={vehicle.detectionCount ?? 0}
            label="detections"
          />
          <Stat
            icon="bell-alert-outline"
            value={alertCount}
            label="alerts"
            tone={alertCount > 0 ? 'amber' : 'default'}
          />
          <Stat
            icon="shield-check-outline"
            value={vehicle.monitoringStatus === 'ACTIVE' ? 'Active' : (vehicle.monitoringStatus ?? '—')}
            label="monitoring"
            tone={vehicle.monitoringStatus === 'ACTIVE' ? 'green' : 'default'}
          />
        </View>
      </View>

      <ProtectionPanel vehicle={vehicle} />

      <View style={styles.cardActions}>
        <PrimaryButton
          label="Detection history"
          icon="history"
          mode="outlined"
          compact
          onPress={onDetections}
          style={styles.cardAction}
          testID={`vehicles-detections-${vehicle.plate}`}
        />
        <PrimaryButton
          label="Check status"
          icon="magnify"
          mode="text"
          compact
          onPress={onCheck}
          style={styles.cardAction}
          testID={`vehicles-check-${vehicle.plate}`}
        />
      </View>
    </View>
  );
}

function Stat({ icon, value, label, tone = 'default' }) {
  const colors = {
    default: { value: palette.slate900, icon: palette.slate500 },
    amber: { value: palette.amber600, icon: palette.amber600 },
    green: { value: palette.green600, icon: palette.green600 },
  }[tone];

  return (
    <View style={styles.stat}>
      <Icon source={icon} size={16} color={colors.icon} />
      <Text style={[styles.statValue, { color: colors.value }]}>{value}</Text>
      <Text style={styles.statLabel}>{label}</Text>
    </View>
  );
}

function PrivacyNote() {
  return (
    <View style={styles.privacy} accessibilityRole="text">
      <View style={styles.privacyHead}>
        <Icon source="shield-lock-outline" size={18} color={palette.blue800} />
        <Text style={styles.privacyTitle}>How monitoring works</Text>
      </View>
      <Text style={styles.privacyBody}>
        When a monitored plate is read by an IVVSP camera, we record the time,
        camera and location of the sighting. Footage is retained by IVVSP under
        its surveillance policy, not by this app. You can stop monitoring at any
        time by removing the vehicle.
      </Text>
    </View>
  );
}

const styles = StyleSheet.create({
  head: {
    flexDirection: 'row',
    alignItems: 'flex-start',
    gap: spacing.md,
    marginBottom: spacing.lg,
  },
  headText: { flex: 1 },
  title: { fontSize: 20, fontWeight: '800', color: palette.slate900 },
  subtitle: { fontSize: 13, color: palette.slate500, marginTop: 2, lineHeight: 18 },

  card: {
    backgroundColor: palette.white,
    borderRadius: radius.lg,
    borderWidth: 1,
    borderColor: palette.slate200,
    marginBottom: spacing.md,
    overflow: 'hidden',
  },
  plateBand: {
    flexDirection: 'row',
    alignItems: 'center',
    justifyContent: 'space-between',
    backgroundColor: palette.blue600,
    paddingVertical: spacing.sm,
    paddingHorizontal: spacing.md,
  },
  plate: {
    color: palette.white,
    fontSize: 20,
    fontWeight: '800',
    letterSpacing: 2.5,
  },
  primaryTag: {
    flexDirection: 'row',
    alignItems: 'center',
    gap: 3,
    backgroundColor: palette.blue100,
    borderRadius: radius.pill,
    paddingHorizontal: spacing.sm,
    paddingVertical: 3,
  },
  primaryText: { fontSize: 10, fontWeight: '800', color: palette.blue800 },

  cardBody: { padding: spacing.md },
  vehicleName: { fontSize: 15, fontWeight: '700', color: palette.slate900 },
  vehicleMeta: { fontSize: 12, color: palette.slate500, marginTop: 2 },

  statRow: {
    flexDirection: 'row',
    marginTop: spacing.md,
    paddingTop: spacing.md,
    borderTopWidth: 1,
    borderTopColor: palette.slate100,
  },
  stat: { flex: 1, alignItems: 'center', gap: 2 },
  statValue: { fontSize: 15, fontWeight: '800' },
  statLabel: { fontSize: 10, color: palette.slate500, textTransform: 'uppercase', letterSpacing: 0.5 },

  cardActions: {
    flexDirection: 'row',
    gap: spacing.sm,
    paddingHorizontal: spacing.md,
    paddingBottom: spacing.md,
  },
  cardAction: { marginTop: 0, flexGrow: 1 },

  privacy: {
    backgroundColor: palette.blue50,
    borderRadius: radius.md,
    padding: spacing.md,
    marginTop: spacing.sm,
  },
  privacyHead: { flexDirection: 'row', alignItems: 'center', gap: spacing.sm },
  privacyTitle: { fontSize: 13, fontWeight: '700', color: palette.blue800 },
  privacyBody: {
    fontSize: 12,
    color: palette.slate700,
    lineHeight: 18,
    marginTop: spacing.xs,
  },

  state: { minHeight: 220 },
});
