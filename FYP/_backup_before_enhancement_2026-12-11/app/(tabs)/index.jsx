import { forwardRef, useEffect, useMemo, useRef, useState } from 'react';
import { Pressable, StyleSheet, View } from 'react-native';
import { useRouter } from 'expo-router';
import { Icon, Text, TextInput } from 'react-native-paper';

import Screen from '../../components/common/Screen';
import StatusBadge from '../../components/common/StatusBadge';
import PrimaryButton from '../../components/common/PrimaryButton';
import { LoadingState, ErrorState, EmptyState } from '../../components/common/States';
import VehicleStatusCard from '../../components/common/VehicleStatusCard';
import { useMyReports, useVehicleStatus } from '../../hooks/queries';
import { getLastPlate, saveLastPlate } from '../../services/secureStore';
import { useAuthStore } from '../../store/authStore';
import { normalizePlate } from '../../utils/plate';
import { formatRelative, humanizeEnum } from '../../utils/format';
import { palette, radius, spacing, TILE_SURFACE } from '../../constants/colors';

/**
 * Home dashboard (FR-01, FR-10 - FR-15).
 *
 * Three jobs, in priority order for a citizen opening the app:
 *
 *   1. "Is my car / that car OK right now?"  ? the Check Vehicle action
 *   2. "Is there anything dangerous near me?" ? latest advisories
 *   3. "Did my report get actioned?"          ? report status list
 *
 * Deliberately NOT on this screen: anything that starts a submission. A
 * mis-tap on a crowded public-transit form should not open a half-filled
 * report form; those live behind the Report tab.
 */
export default function HomeScreen() {
  const router = useRouter();
  const user = useAuthStore((state) => state.user);

  const [plate, setPlate] = useState('');
  const [submittedPlate, setSubmittedPlate] = useState(null);
  const inputRef = useRef(null);

  // Restore the last plate the citizen checked so returning to Home does not
  // mean retyping the plate of the car they are staring at.
  useEffect(() => {
    let cancelled = false;
    (async () => {
      const saved = await getLastPlate();
      if (!cancelled && saved) setPlate(saved);
    })();
    return () => {
      cancelled = true;
    };
  }, []);

  const status = useVehicleStatus(submittedPlate);
  const reports = useMyReports();

  const openReports = useMemo(() => reports.data?.reports ?? [], [reports.data]);

  const handleCheck = async () => {
    const normalized = normalizePlate(plate);
    if (!normalized) return;

    setSubmittedPlate(normalized);
    setPlate(normalized);
    await saveLastPlate(normalized);
  };

  const openReportHub = () => router.push('/(tabs)/report');

  const displayName = (user?.fullName ?? '').trim();

  return (
    <Screen scroll onRefresh={() => { status.refetch(); reports.refetch(); }} refreshing={status.isRefetching}>
      {/* --- Greeting ------------------------------------------------------ */}
      <View style={styles.greeting}>
        <View style={styles.greetingText}>
          <Text style={styles.greetingHello}>Welcome back,</Text>
          <View style={styles.nameRow}>
            <Text style={styles.greetingName} numberOfLines={1}>
              {displayName || 'there'}
            </Text>
            <Text style={styles.roleLabel}>Citizen</Text>
          </View>
        </View>
        <PrimaryButton
          label="Profile"
          icon="account-circle"
          mode="text"
          compact
          onPress={() => router.push('/(modal)/profile')}
          style={styles.profileButton}
          testID="home-profile"
        />
      </View>

      {/* --- Primary actions ----------------------------------------------- */}
      <HeroAction
        icon="car"
        title="Check Vehicle Status"
        description="Verify vehicle information and check for any alerts."
        surface={palette.blue50}
        tile={TILE_SURFACE.blue}
        color={palette.blue600}
        onPress={() => router.push('/(tabs)/check-vehicle')}
        testID="home-action-check"
      />

      <HeroAction
        icon="alert"
        title="Report Suspicious Vehicle"
        description="Help keep your community safe by reporting suspicious vehicles."
        surface={palette.red100}
        tile={TILE_SURFACE.red}
        color={palette.red600}
        onPress={() => router.push('/(modal)/suspicious-report')}
        testID="home-action-suspicious"
      />

      {/* --- FR-10 inline quick check ------------------------------------- */}
      <View style={styles.checkCard}>
        <View style={styles.checkHead}>
          <Icon source="shield-search" size={22} color={palette.blue600} />
          <Text style={styles.checkTitle}>Check a number plate</Text>
        </View>
        <Text style={styles.checkBody}>
          Verify whether a vehicle is registered or has been reported stolen.
        </Text>

        <View style={styles.checkRow}>
          <QuickPlateInput
            ref={inputRef}
            value={plate}
            onChangeText={(text) => {
              setPlate(text.toUpperCase());
              if (status.isSuccess) setSubmittedPlate(null);
            }}
            onSubmitEditing={handleCheck}
          />
          <PrimaryButton
            label="Check"
            icon="magnify"
            onPress={handleCheck}
            disabled={!plate.trim()}
            style={styles.checkButton}
            testID="home-check-submit"
          />
        </View>

        {submittedPlate && status.isPending ? <LoadingState label="Checking plate…" /> : null}

        {submittedPlate && status.isError ? (
          <ErrorState
            error={status.error}
            onRetry={status.refetch}
            retrying={status.isFetching}
            style={styles.inlineState}
          />
        ) : null}

        {submittedPlate && status.isSuccess ? (
          <View style={styles.resultWrap}>
            <VehicleStatusCard
              status={status.data?.status}
              plate={status.data?.plate ?? submittedPlate}
              checkedAt={status.data?.checkedAt}
              compact
            />
            <View style={styles.resultActions}>
              {status.data?.status === 'STOLEN' ? (
                <PrimaryButton
                  label="Report sighting"
                  icon="map-marker-alert-outline"
                  mode="outlined"
                  compact
                  onPress={() =>
                    router.push({
                      pathname: '/(modal)/suspicious-report',
                      params: { plate: status.data?.plate ?? submittedPlate },
                    })
                  }
                  style={styles.resultAction}
                />
              ) : null}
              <PrimaryButton
                label="Scan a plate"
                icon="camera-outline"
                mode="text"
                compact
                onPress={() => router.push('/(modal)/plate-scanner')}
                style={styles.resultAction}
              />
            </View>
          </View>
        ) : null}
      </View>

      {/* --- Quick actions ------------------------------------------------- */}
      <Text style={styles.sectionTitle}>What do you need to do?</Text>
      <View style={styles.actionGrid}>
        <ActionTile
          icon="card-text-outline"
          label="Lost or stolen plate"
          tone="amber"
          onPress={() => router.push('/(modal)/lost-plate')}
          testID="home-action-lost-plate"
        />
        <ActionTile
          icon="car-speed-limiter"
          label="File a traffic complaint"
          tone="blue"
          onPress={() => router.push('/(modal)/new-complaint')}
          testID="home-action-complaint"
        />
        <ActionTile
          icon="garage-variant"
          label="Monitor my vehicle"
          tone="green"
          onPress={() => router.push('/(tabs)/vehicles')}
          testID="home-action-vehicles"
        />
      </View>

      {/* --- Recent reports ------------------------------------------------ */}
      <View style={styles.sectionHeader}>
        <Text style={styles.sectionTitle}>My recent reports</Text>
        {openReports.length > 0 ? (
          <PrimaryButton
            label="See all"
            mode="text"
            compact
            onPress={() => router.push('/(tabs)/advisories')}
          />
        ) : null}
      </View>

      {reports.isPending ? <LoadingState label="Loading your reports…" /> : null}
      {reports.isError ? (
        <ErrorState error={reports.error} onRetry={reports.refetch} style={styles.listState} />
      ) : null}
      {reports.isSuccess && openReports.length === 0 ? (
        <EmptyState
          icon="clipboard-text-outline"
          title="No reports yet"
          message="Anything you report — a suspicious vehicle, a stolen plate, a traffic complaint — will show its status here."
          actionLabel="Make a report"
          onAction={openReportHub}
          style={styles.listState}
        />
      ) : null}

      {openReports.slice(0, 3).map((report) => (
        <View key={report.id ?? report.reportId} style={styles.reportRow}>
          <View style={styles.reportIcon}>
            <Icon
              source={reportTypeIcon(report.type)}
              size={18}
              color={palette.blue600}
            />
          </View>
          <View style={styles.reportBody}>
            <Text style={styles.reportType}>{humanizeEnum(report.type)}</Text>
            <Text style={styles.reportId} numberOfLines={1}>
              {report.reportId ?? report.id}
            </Text>
            <Text style={styles.reportTime}>{formatRelative(report.createdAt)}</Text>
          </View>
          <StatusBadge variant="workflow" status={report.status} size="small" />
        </View>
      ))}
    </Screen>
  );
}

/**
 * One of the two large home actions.
 *
 * The whole card is the tint — there is no white plate and no hairline
 * border — and the glyph stands on a rounded square one step stronger than
 * the card, so the pair reads as two tinted blocks rather than two buttons.
 * The copy sits beside the glyph, which is what makes the two actions read
 * as a pair instead of two unrelated controls.
 */
function HeroAction({ icon, title, description, surface, tile, color, onPress, testID }) {
  return (
    <Pressable
      onPress={onPress}
      accessibilityRole="button"
      accessibilityLabel={`${title}. ${description}`}
      style={({ pressed }) => [
        styles.hero,
        { backgroundColor: surface },
        pressed && styles.heroPressed,
      ]}
      testID={testID}
    >
      <View style={[styles.heroIcon, { backgroundColor: tile }]}>
        <Icon source={icon} size={30} color={color} />
      </View>
      <View style={styles.heroBody}>
        <Text style={styles.heroTitle}>{title}</Text>
        <Text style={styles.heroDescription}>{description}</Text>
      </View>
    </Pressable>
  );
}

/**
 * Inline plate field.
 *
 * Deliberately not `FormField` — the Home check is a two-tap action, and
 * showing validation errors for an optional shortcut would add friction to
 * the most-used control in the app.
 */
const QuickPlateInput = forwardRef(function QuickPlateInput(
  { value, onChangeText, onSubmitEditing },
  ref,
) {
  return (
    <TextInput
      ref={ref}
      mode="outlined"
      value={value}
      onChangeText={onChangeText}
      onSubmitEditing={onSubmitEditing}
      placeholder="LHR-1234"
      placeholderTextColor={palette.slate300}
      autoCapitalize="characters"
      autoCorrect={false}
      returnKeyType="search"
      maxLength={10}
      outlineColor={palette.slate200}
      activeOutlineColor={palette.blue600}
      outlineStyle={styles.plateOutline}
      style={styles.plateInput}
      contentStyle={styles.plateInputContent}
      accessibilityLabel="Number plate to check"
      accessibilityHint="Enter a Pakistani plate such as LHR-1234, then activate search"
      testID="home-plate-input"
    />
  );
});

const TONE_COLORS = {
  red: { icon: 'shield-alert', surface: palette.red100, color: palette.red600 },
  amber: { icon: 'card-text', surface: palette.amber100, color: palette.amber600 },
  blue: { icon: 'car-speed-limiter', surface: palette.blue100, color: palette.blue600 },
  green: { icon: 'garage', surface: palette.green100, color: palette.green600 },
};

function ActionTile({ icon, label, tone, onPress, testID }) {
  const colors = TONE_COLORS[tone] ?? TONE_COLORS.blue;

  return (
    <PrimaryButton
      mode="outlined"
      compact
      onPress={onPress}
      icon={icon}
      style={[styles.tile, { borderColor: colors.color, backgroundColor: colors.surface }]}
      contentStyle={styles.tileContent}
      labelStyle={[styles.tileLabel, { color: colors.color }]}
      textColor={colors.color}
      accessibilityLabel={label}
      testID={testID}
    />
  );
}

function reportTypeIcon(type) {
  switch (type) {
    case 'SUSPICIOUS_VEHICLE':
      return 'shield-alert-outline';
    case 'LOST_PLATE':
      return 'card-text-outline';
    case 'TRAFFIC_COMPLAINT':
      return 'bullhorn-outline';
    default:
      return 'clipboard-text-outline';
  }
}

const styles = StyleSheet.create({
  greeting: {
    flexDirection: 'row',
    alignItems: 'center',
    marginBottom: spacing.lg,
  },
  greetingText: { flex: 1 },
  greetingHello: { fontSize: 14, color: palette.slate500 },
  nameRow: { flexDirection: 'row', alignItems: 'baseline', gap: spacing.sm },
  greetingName: { fontSize: 22, fontWeight: '800', color: palette.slate900, flexShrink: 1 },
  roleLabel: { fontSize: 13, fontWeight: '700', color: palette.slate500 },
  profileButton: { marginTop: 0 },

  hero: {
    flexDirection: 'row',
    alignItems: 'center',
    gap: spacing.md,
    borderRadius: radius.lg,
    padding: spacing.md,
    marginBottom: spacing.sm,
  },
  heroPressed: { opacity: 0.85 },
  heroIcon: {
    width: 56,
    height: 56,
    borderRadius: radius.md,
    alignItems: 'center',
    justifyContent: 'center',
  },
  heroBody: { flex: 1 },
  heroTitle: { fontSize: 16, fontWeight: '800', color: palette.slate900 },
  heroDescription: {
    fontSize: 13,
    color: palette.slate500,
    lineHeight: 19,
    marginTop: 2,
  },

  checkCard: {
    backgroundColor: palette.white,
    borderRadius: radius.lg,
    padding: spacing.lg,
    marginTop: spacing.lg,
    marginBottom: spacing.xl,
    borderWidth: 1,
    borderColor: palette.slate200,
  },
  checkHead: { flexDirection: 'row', alignItems: 'center', gap: spacing.sm },
  checkTitle: { fontSize: 17, fontWeight: '800', color: palette.slate900 },
  checkBody: { fontSize: 13, color: palette.slate500, marginTop: spacing.xs, lineHeight: 18 },
  checkRow: { flexDirection: 'row', alignItems: 'flex-start', gap: spacing.sm, marginTop: spacing.md },
  plateInput: {
    flex: 1,
    backgroundColor: palette.white,
    fontSize: 17,
    fontWeight: '700',
    letterSpacing: 1.5,
  },
  plateInputContent: { height: 48, paddingHorizontal: spacing.md },
  plateOutline: { borderRadius: radius.md },
  checkButton: { marginTop: 0, height: 48, justifyContent: 'center' },
  inlineState: { paddingVertical: spacing.lg },
  resultWrap: { marginTop: spacing.md, gap: spacing.sm },
  resultActions: { flexDirection: 'row', gap: spacing.sm, flexWrap: 'wrap' },
  resultAction: { marginTop: 0, flexGrow: 1 },

  sectionTitle: {
    fontSize: 16,
    fontWeight: '800',
    color: palette.slate900,
    marginBottom: spacing.md,
  },
  sectionHeader: { flexDirection: 'row', alignItems: 'center', justifyContent: 'space-between' },
  actionGrid: { gap: spacing.sm, marginBottom: spacing.xl },
  tile: { borderRadius: radius.md, borderWidth: 1.4 },
  tileContent: { height: 56, justifyContent: 'flex-start' },
  tileLabel: { fontSize: 14, fontWeight: '700', marginLeft: spacing.sm },

  listState: { minHeight: 180 },
  reportRow: {
    flexDirection: 'row',
    alignItems: 'center',
    gap: spacing.md,
    backgroundColor: palette.white,
    borderRadius: radius.md,
    padding: spacing.md,
    marginBottom: spacing.sm,
    borderWidth: 1,
    borderColor: palette.slate200,
  },
  reportIcon: {
    width: 38,
    height: 38,
    borderRadius: 19,
    backgroundColor: palette.blue50,
    alignItems: 'center',
    justifyContent: 'center',
  },
  reportBody: { flex: 1 },
  reportType: { fontSize: 14, fontWeight: '700', color: palette.slate900 },
  reportId: { fontSize: 12, color: palette.slate500, fontVariant: ['tabular-nums'] },
  reportTime: { fontSize: 11, color: palette.slate300, marginTop: 2 },
});
