import { forwardRef, useEffect, useMemo, useRef, useState } from 'react';
import { Pressable, StyleSheet, View } from 'react-native';
import { useRouter } from 'expo-router';
import { Icon, TextInput } from 'react-native-paper';
import { Text } from '../../i18n/Text';

import Screen from '../../components/common/Screen';
import PrimaryButton from '../../components/common/PrimaryButton';
import { LoadingState, ErrorState, EmptyState } from '../../components/common/States';
import VehicleStatusCard from '../../components/common/VehicleStatusCard';
import ReportCard from '../../components/reports/ReportCard';
import { useMyReports, useNotifications, useVehicleStatus } from '../../hooks/queries';
import { getLastPlate, saveLastPlate } from '../../services/secureStore';
import { useAuthStore } from '../../store/authStore';
import { normalizePlate, validatePlate } from '../../utils/plate';
import { palette, radius, spacing, TILE_SURFACE } from '../../constants/colors';
import { forwardIcon, t } from '../../i18n';

/**
 * Home dashboard (FR-01, FR-10 - FR-15).
 *
 * Three jobs, in priority order for a citizen opening the app:
 *
 *   1. "Is that car OK right now?"      → inline plate check (no navigation)
 *   2. "I need to report something"     → one-tap quick actions
 *   3. "Did my report get actioned?"    → recent reports, linked to tracking
 */
export default function HomeScreen() {
  const router = useRouter();
  const user = useAuthStore((state) => state.user);

  const [plate, setPlate] = useState('');
  const [submittedPlate, setSubmittedPlate] = useState(null);
  const [plateError, setPlateError] = useState(null);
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
  const unread = (useNotifications().data ?? []).filter((n) => !n.read).length;

  const openReports = useMemo(() => reports.data?.reports ?? [], [reports.data]);

  const handleCheck = async () => {
    // Previously an invalid plate made the Check button do nothing at all,
    // with no explanation. Say what is wrong instead.
    const message = validatePlate(plate);
    if (message) {
      setPlateError(message);
      return;
    }
    const normalized = normalizePlate(plate);
    setPlateError(null);

    setSubmittedPlate(normalized);
    setPlate(normalized);
    await saveLastPlate(normalized);
  };

  const openReportHub = () => router.push('/(tabs)/report');
  const openTracking = () =>
    router.push({ pathname: '/(tabs)/report', params: { view: 'tracking' } });

  const displayName = (user?.fullName ?? '').trim();

  return (
    <Screen
      scroll
      onRefresh={() => {
        if (submittedPlate) status.refetch();
        reports.refetch();
      }}
      refreshing={reports.isRefetching || (Boolean(submittedPlate) && status.isRefetching)}
    >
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
        <Pressable
          onPress={() => router.push('/(modal)/notifications')}
          accessibilityRole="button"
          accessibilityLabel={unread ? t('Notifications, {count} unread', { count: unread }) : t('Notifications')}
          hitSlop={8}
          style={styles.bell}
          testID="home-notifications"
        >
          <Icon source={unread ? 'bell-badge' : 'bell-outline'} size={24} color={palette.blue600} />
        </Pressable>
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

      {/* --- Emergency ------------------------------------------------------ */}
      <Pressable
        onPress={() => router.push('/(modal)/sos')}
        accessibilityRole="button"
        accessibilityLabel={`${t('Call for help')}. ${t('Security sees where you are')}`}
        style={({ pressed }) => [styles.sos, pressed && styles.sosPressed]}
        testID="home-sos"
      >
        <View style={styles.sosBadge}><Text style={styles.sosBadgeText}>SOS</Text></View>
        <View style={styles.sosText}>
          <Text style={styles.sosTitle}>Call for help</Text>
          <Text style={styles.sosBody}>Security sees where you are</Text>
        </View>
        <Icon source={forwardIcon('chevron')} size={26} color={palette.white} />
      </Pressable>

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
              if (plateError) setPlateError(null);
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

        {plateError ? (
          <Text style={styles.plateError} accessibilityRole="alert">
            {plateError}
          </Text>
        ) : null}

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
      <Text style={styles.sectionTitle}>Quick actions</Text>
      <View style={styles.actionGrid}>
        <ActionTile
          icon="camera-outline"
          label="Scan a plate"
          tone="blue"
          onPress={() => router.push('/(modal)/plate-scanner')}
          testID="home-action-scan"
        />
        <ActionTile
          icon="card-remove-outline"
          label="Lost / stolen plate"
          tone="amber"
          onPress={() => router.push('/(modal)/lost-plate')}
          testID="home-action-lost-plate"
        />
        <ActionTile
          icon="bullhorn-outline"
          label="Traffic complaint"
          tone="blue"
          onPress={() => router.push('/(modal)/new-complaint')}
          testID="home-action-complaint"
        />
        <ActionTile
          icon="garage-variant"
          label="My vehicles"
          tone="green"
          onPress={() => router.push('/(tabs)/vehicles')}
          testID="home-action-vehicles"
        />
        <ActionTile
          icon="account-clock-outline"
          label="Visitor passes"
          tone="green"
          onPress={() => router.push('/(tabs)/visitors')}
          testID="home-action-visitors"
        />
        <ActionTile
          icon="clipboard-check-outline"
          label="Track my reports"
          tone="blue"
          onPress={openTracking}
          testID="home-action-track"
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
            onPress={openTracking}
            testID="home-see-all-reports"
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
        <ReportCard
          key={report.id ?? report.reportId}
          report={report}
          compact
          onPress={openTracking}
        />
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
      accessibilityLabel={`${t(title)}. ${t(description)}`}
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
      accessibilityLabel={t('Number plate to check')}
      accessibilityHint={t('Enter a Pakistani plate such as LHR-1234, then activate search')}
      testID="home-plate-input"
    />
  );
});

const TONE_COLORS = {
  amber: { surface: palette.amber100, tile: TILE_SURFACE.amber, color: palette.amber700 },
  blue: { surface: palette.blue50, tile: TILE_SURFACE.blue, color: palette.blue800 },
  green: { surface: palette.green100, tile: TILE_SURFACE.green, color: palette.green800 },
};

/**
 * Quick-action tile, laid out two per row.
 *
 * Same visual language as the hero cards (flat tint, glyph on a one-step
 * stronger plate) so the whole screen reads as one system. The earlier version
 * passed these props to PrimaryButton, which ignored them and rendered empty
 * outlined bars with no label.
 */
function ActionTile({ icon, label, tone, onPress, testID }) {
  const colors = TONE_COLORS[tone] ?? TONE_COLORS.blue;

  return (
    <Pressable
      onPress={onPress}
      accessibilityRole="button"
      accessibilityLabel={t(label)}
      style={({ pressed }) => [
        styles.tile,
        { backgroundColor: colors.surface },
        pressed && styles.heroPressed,
      ]}
      testID={testID}
    >
      <View style={[styles.tileIcon, { backgroundColor: colors.tile }]}>
        <Icon source={icon} size={22} color={colors.color} />
      </View>
      <Text style={[styles.tileLabel, { color: colors.color }]} numberOfLines={2}>
        {label}
      </Text>
    </Pressable>
  );
}

const styles = StyleSheet.create({
  sos: {
    flexDirection: 'row', alignItems: 'center', gap: spacing.md, padding: spacing.md, marginBottom: spacing.sm,
    borderRadius: radius.lg, backgroundColor: palette.red600,
  },
  sosPressed: { backgroundColor: palette.red700 },
  sosBadge: { paddingHorizontal: 12, paddingVertical: 10, borderRadius: radius.md, backgroundColor: palette.white },
  sosBadgeText: { fontSize: 18, fontWeight: '900', color: palette.red600, letterSpacing: 1 },
  sosText: { flex: 1 },
  sosTitle: { fontSize: 17, fontWeight: '800', color: palette.white },
  sosBody: { fontSize: 13, color: palette.white },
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
  bell: { padding: spacing.sm },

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
  actionGrid: {
    flexDirection: 'row',
    flexWrap: 'wrap',
    justifyContent: 'space-between',
    rowGap: spacing.sm,
    marginBottom: spacing.xl,
  },
  tile: {
    width: '48.5%',
    borderRadius: radius.lg,
    padding: spacing.md,
    gap: spacing.sm,
    minHeight: 104,
  },
  tileIcon: {
    width: 40,
    height: 40,
    borderRadius: radius.md,
    alignItems: 'center',
    justifyContent: 'center',
  },
  tileLabel: { fontSize: 14, fontWeight: '800', lineHeight: 19 },
  plateError: { fontSize: 12, color: palette.red600, marginTop: spacing.sm, lineHeight: 17 },

  listState: { minHeight: 180 },
});
